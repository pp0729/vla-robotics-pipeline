"""Offline identity checks for selected source trees, AR5 B datasets, checkpoints and runs."""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

SCHEMA = "ar5_b_n1p5_lerobot_v2_precomp_target"
CAMERAS = ("cam_left_wrist", "cam_right_wrist", "cam_high")
PARTS = ("left_arm", "right_arm", "left_hand", "right_hand")
PREVIOUS = {"train": "convert", "infer": "train", "evaluate": "infer"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}")
HEX = re.compile(r"[0-9a-f]{64}")
DENY = re.compile(r"(?i)(^\.|(^|[._-])(tokens?|credentials?|secrets?|passwd|password|keyring|recovery[-_]codes|private[-_]key|auth)([._-]|$)|^id_(rsa|ed25519|ecdsa)|\.(key|pem|p12|pfx|kdbx)$)")
MAX_JSON = 32 * 1024 * 1024
CONTRACT = {"dataset_schema":SCHEMA,"cameras":list(CAMERAS),"state":[7,7,2,2],"action":[7,7,1,1],
            "observation":"post_physics","action_label":"next_100Hz_control_cycle_accepted_goal_precompensation",
            "observation_hz":20,"action_rows_per_chunk":16,"action_period_ms":50,"units":"absolute_radians",
            "data_config":"AR5BGoalDataConfig","embodiment":"new_embodiment","normalization":"min_max"}
READ_STAMPS = {}


def stamp(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def recheck():
    for path, expected in READ_STAMPS.items():
        need(stamp(path.lstat()) == expected, "input changed before receipt was sealed")



class Missing(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(value):
    need(isinstance(value, str) and ID.fullmatch(value), "invalid logical identifier")
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def identity(value):
    return sha(canonical(value))


def pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def safe_parts(path):
    need(not any(DENY.search(part) for part in path.parts if part not in (".local",".config",".cache",".release-control")), "credential-like or hidden path denied")
    need(not any(ord(char) < 32 or char == "\\" for char in str(path)), "invalid path characters")


def relative(name):
    path = PurePosixPath(name)
    need(path.parts and str(path) == name and not path.is_absolute() and ".." not in path.parts, "invalid relative path")
    safe_parts(path)
    return path


def regular(path):
    path = Path(path).absolute()
    safe_parts(path)
    need(path.resolve(strict=False) == path, "symbolic link or noncanonical path denied")
    if not path.exists():
        raise Missing("file absent: " + path.name)
    need(stat.S_ISREG(path.lstat().st_mode), "expected an ordinary file")
    return path


def read_file(path, *, as_json=False):
    path = regular(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        st = os.fstat(stream.fileno())
        need(stat.S_ISREG(st.st_mode), "file type changed")
        if as_json:
            need(st.st_size <= MAX_JSON, "JSON exceeds limit")
            raw = stream.read(MAX_JSON + 1)
            need(len(raw) == st.st_size, "JSON length changed")
            data = json.loads(raw, object_pairs_hook=pairs)
        else:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            data = digest.hexdigest()
        after = path.lstat()
        need((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size) ==
             (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_ctime_ns, after.st_size), "file changed during read")
        need(READ_STAMPS.setdefault(path, stamp(st)) == stamp(st), "input changed between reads")
        return data


def load(path):
    return read_file(path, as_json=True)


def output(path, data):
    dest = Path(path).absolute()
    safe_parts(dest)
    recheck()
    need(dest.parent.resolve(strict=True) == dest.parent, "linked output parent")
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as temporary:
        tmp = Path(temporary.name)
        try:
            temporary.write(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n")
            temporary.flush()
            os.fsync(temporary.fileno())
            os.link(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)


class Scope:
    def __init__(self, source):
        self.roots = {}
        for name, value in source.items():
            root = Path(value)
            identifier(name)
            safe_parts(root)
            need(root.is_absolute() and root != Path.home() and len(root.parts) >= 3 and
                 root.resolve(strict=False) == root and root.parts[1] not in ("proc","sys","dev","etc"),
                 "choose a scoped real data or project directory")
            self.roots[name] = root

    def path(self, value):
        alias, sep, name = value.partition(":")
        need(sep and identifier(alias) in self.roots, "undeclared root")
        return self.roots[alias] / relative(name)


def git(repo, *args):
    environment = {"PATH": os.defpath, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"}
    run = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(repo), *args],
                         env=environment, capture_output=True)
    need(run.returncode == 0, "unable to read Git object in declared checkout")
    return run.stdout


def repo_state(repo, names):
    need(isinstance(names, list) and names and len(names) == len(set(names)), "expected unique selected source paths")
    if not repo.is_dir():
        raise Missing("checkout absent")
    need(Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel")).strip()) == repo, "expected checkout root")
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    tree = git(repo, "rev-parse", head + "^{tree}").decode().strip()
    files = {}
    for name in sorted(names):
        f = repo / relative(name)
        listing = git(repo, "ls-tree", "-z", head, "--", name)
        if not listing:
            raise Missing("selected path absent in commit: " + name)
        header, actual = listing.removesuffix(b"\0").split(b"\t", 1)
        mode, kind, oid = header.decode().split()
        need(os.fsdecode(actual) == name and kind == "blob" and mode in ("100644", "100755"), "not a regular Git source")
        need(int(git(repo, "cat-file", "-s", oid)) <= 16 * 1024 * 1024, "large code file; declare an asset for it")
        work_sha = read_file(f)
        git_sha = sha(git(repo, "cat-file", "blob", oid))
        need(work_sha == git_sha and bool(f.stat().st_mode & 0o111) == (mode == "100755"),
             "selected worktree file differs from HEAD: " + name)
        files[name] = {"blob":oid, "sha256":work_sha, "mode":mode}
    need(head == git(repo, "rev-parse", "HEAD").decode().strip(), "HEAD changed during measurement")
    return {"commit":head, "tree":tree, "files":files}


def ar5_adapter(repo, measured):
    """Read class declarations from the measured Git objects without importing model code."""
    def class_nodes(path):
        oid = measured["files"][path]["blob"]
        module = ast.parse(git(repo,"cat-file","blob",oid))
        return {node.name:node for node in module.body if isinstance(node,ast.ClassDef)}
    configs = class_nodes("gr00t/experiment/ar5/data_config.py")
    base = configs["AR5BDataConfig"]
    goal = configs["AR5BGoalDataConfig"]
    need([ast.unparse(n) for n in goal.bases] == ["AR5BDataConfig"], "goal adapter inheritance changed")
    assignments = {node.targets[0].id:node.value for node in base.body
                   if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)}
    expected = {"video_keys":["video."+cam for cam in CAMERAS], "state_keys":["state."+s for s in PARTS],
                "action_keys":["action."+s for s in PARTS],"language_keys":["annotation.human.action.task_description"],
                "observation_indices":[0]}
    for name, values in expected.items():
        need(ast.literal_eval(assignments[name]) == values, "GR00T adapter contract differs: "+name)
    expression = assignments["action_indices"]
    if isinstance(expression,ast.List):
        horizon = ast.literal_eval(expression)
    else:
        need(ast.unparse(expression) == "list(range(16))", "unreviewed action horizon expression")
        horizon = list(range(16))
    need(horizon == list(range(16)), "unexpected action time indices")
    template = class_nodes("gr00t/experiment/data_config.py")["UnitreeG1DataConfig"]
    groups = set()
    for node in ast.walk(template):
        if isinstance(node,ast.keyword) and node.arg == "normalization_modes" and isinstance(node.value,ast.DictComp):
            comp = node.value
            if isinstance(comp.value,ast.Constant) and comp.value.value == "min_max":
                groups.add(ast.unparse(comp.generators[0].iter))
    need({"self.state_keys","self.action_keys"} <= groups, "normalization declarations changed")
    return {"assessment":"static-declaration-check","adapter":"AR5BGoalDataConfig","action_indices":horizon,
            "observations":expected,"normalization":"min_max"}


def fingerprint(plan, scope):
    need(plan.get("schema") == "vla-fingerprint-plan/1" and plan["repos"], "expected nonempty repository plan")
    need(set(plan.get("commits",{})) <= set(plan["repos"]) and
         set(plan.get("asset_sha256",{})) <= set(plan.get("assets",{})) and
         ("ar5_adapter_repo" not in plan or plan["ar5_adapter_repo"] in plan["repos"]), "unmapped pinned inputs")
    observations = {}
    jobs = [("repo/" + identifier(k), repo_state, (scope.roots.get(k), v)) for k, v in plan["repos"].items()]
    jobs += [("asset/" + identifier(k), read_file, (scope.path(v),)) for k, v in plan.get("assets", {}).items()]
    for name, function, args in jobs:
        try:
            if args[0] is None:
                raise Missing("root mapping absent")
            value = function(*args)
            kind, key = name.split("/", 1)
            if kind == "repo" and key == plan.get("ar5_adapter_repo"):
                value["contract"] = ar5_adapter(scope.roots[key],value)
            if kind == "repo" and key in plan.get("commits", {}):
                need(value["commit"] == plan["commits"][key], "HEAD differs from approved release")
            if kind == "asset" and key in plan.get("asset_sha256", {}):
                need(value == plan["asset_sha256"][key], "asset differs from approved digest")
            observations[name] = {"status":"measured", "value":value}
        except (Missing, FileNotFoundError):
            observations[name] = {"status":"missing"}
        except ValueError as exc:
            observations[name] = {"status":"invalid", "reason":str(exc)}
    return {"schema":"vla-offline-fingerprint/1","plan_sha256":identity(plan),"observations":observations,
            "measured_utc":datetime.now(timezone.utc).isoformat(),"tool_sha256":read_file(Path(__file__).resolve())}


def compare(local, remote):
    need(local["schema"] == remote["schema"] == "vla-offline-fingerprint/1", "bad fingerprint format")
    need(local["tool_sha256"] == remote["tool_sha256"], "measurement tool versions differ")
    need(local["plan_sha256"] == remote["plan_sha256"], "different selection plans")
    need(local["observations"] and local["observations"].keys() == remote["observations"].keys(), "observation sets differ")
    result = {}
    for key, left in local["observations"].items():
        right = remote["observations"][key]
        kinds = (left["status"], right["status"])
        if "invalid" in kinds:
            verdict = "mismatch"
        elif "missing" in kinds:
            verdict = "missing"
        elif kinds == ("measured","measured"):
            verdict = "match" if left["value"] == right["value"] else "mismatch"
        else:
            raise ValueError("invalid observation status")
        result[key] = verdict
    return result


def check_episode(directory, row):
    info = load(directory / "meta/info.json")
    mod = load(directory / "meta/modality.json")
    provenance = load(directory / "provenance.json")
    stats = load(directory / "meta/stats.json")
    names = info["features"]["observation.state"]["names"]
    action_names = info["features"]["action"]["names"]
    need(provenance["schema"] == SCHEMA and provenance["camera_order"] == list(CAMERAS), "wrong B schema/camera order")
    need(info["fps"] == provenance["sample_rate_hz"] == 20 and provenance["control_rate_hz"] == 100 and
         provenance["first_future_cycle_pairing_verified"] is True and "frame_i.cycle_index+1" in provenance["temporal_alignment"],
         "wrong control/observation alignment")
    need(info["robot_type"] == "AR5OmniPickerSim" and info["codebase_version"] == "v2.0" and
         info["total_episodes"] == 1 and info["total_videos"] == 3 and
         info["total_frames"] == row["effective_rows"] == provenance["export_frames"] and
         row["video_frames"] == provenance["source_frames"] == row["effective_rows"] + 1,
         "unexpected episode counts or platform")
    need(action_names == names[:14] + ["left_omni_accepted_target_rad","right_omni_accepted_target_rad"] and
         names == provenance["state_joint_names"] and action_names == provenance["action_goal_names"] and
         len(set(names)) == len(names) == 18, "wrong goal and state channels")
    need(names[-4:] == [side+"_omni_"+finger+"_hinge" for side in ("left","right") for finger in ("narrow","wide")],
         "finger hinge order differs")
    for start, side in ((0,"L"),(7,"R")):
        for index, joint in enumerate(names[start:start+7], 1):
            need(re.fullmatch(r".*"+side+r"[-_].*_joint_"+str(index),joint), "arm identity or joint order differs")
    for section, field, bounds in [("action","action",[0,7,14,15,16]),("state","observation.state",[0,7,14,16,18])]:
        need(info["features"][field]["shape"] == [bounds[-1]] and info["features"][field]["dtype"] == "float64",
             "unexpected numeric width/type")
        for key, start, stop in zip(PARTS, bounds, bounds[1:]):
            item = mod[section][key]
            need(item["original_key"] == field and item["absolute"] is True and (item["start"],item["end"]) == (start,stop),
                 "unexpected left/right arm/hand slices")
        for name in ("min","max"):
            values = stats[field][name]
            need(len(values) == bounds[-1] and all(math.isfinite(v) for v in values), "invalid dataset statistics")
        need(all(lo <= hi for lo, hi in zip(stats[field]["min"], stats[field]["max"])), "reversed numeric range")
    need(mod["annotation"]["human.action.task_description"]["original_key"] == "annotation.human.action.task_description",
         "task language key differs")
    files = ["meta/info.json","meta/modality.json","meta/stats.json","meta/tasks.jsonl","meta/episodes.jsonl","provenance.json"]
    parquet = "data/chunk-000/episode_000000.parquet"
    files.append(parquet)
    video_hashes = {}
    for camera in CAMERAS:
        key = "observation.images." + camera
        need(mod["video"][camera]["original_key"] == key and info["features"][key]["shape"] == [480,640,3] and
             info["features"][key]["video_info"]["video.fps"] == 20, "camera shape, source or frame rate differs")
        path = "videos/chunk-000/" + key + "/episode_000000.mp4"
        files.append(path)
        video_hashes[path] = provenance["copied_video_sha256"][camera]
    measured = {name: read_file(directory / name) for name in files}
    need(measured[parquet] == row["parquet_sha256"] == provenance["new_parquet_sha256"], "Parquet digest differs")
    need(all(measured[k] == v for k,v in video_hashes.items()), "video digest differs")
    return measured


def dataset(scope, reference):
    path = scope.path(reference)
    rows = load(path)
    need(isinstance(rows, list) and rows, "expected nonempty B batch manifest")
    members = {}
    splits = {}
    episode_names = set()
    for row in rows:
        episode = identifier(row["episode"])
        dataset_path = str(relative(row["dataset"]))
        need(episode not in episode_names and dataset_path not in members, "duplicate episode or dataset")
        episode_names.add(episode)
        need(row["split"] in ("train","validation"), "unknown dataset split")
        members[dataset_path] = check_episode(path.parent / dataset_path, row)
        splits[episode] = row["split"]
    need(set(splits.values()) == {"train","validation"}, "batch must identify train and validation")
    return {"manifest":read_file(path), "files":members, "splits":splits}


def tensor_names(path):
    with regular(path).open("rb") as stream:
        size = int.from_bytes(stream.read(8), "little")
        need(2 <= size <= MAX_JSON and 8 + size <= path.stat().st_size, "invalid safetensors header")
        header = json.loads(stream.read(size), object_pairs_hook=pairs)
        names = set(header) - {"__metadata__"}
        need(names, "empty safetensors file")
        length = path.stat().st_size - 8 - size
        for key in names:
            begin, end = header[key]["data_offsets"]
            need(isinstance(begin,int) and isinstance(end,int) and 0 <= begin <= end <= length, "invalid tensor storage extent")
        return names


def weight_files(scope, reference):
    path = scope.path(reference)
    if path.name.endswith(".safetensors.index.json"):
        weights = load(path)["weight_map"]
        need(isinstance(weights, dict) and weights, "empty weight index")
        shards = sorted(set(weights.values()))
        need(all(relative(name).suffix == ".safetensors" for name in shards), "unexpected indexed shard type")
        files = {name:read_file(path.parent / name) for name in shards}
        for shard in shards:
            need(tensor_names(path.parent / shard) == {k for k,v in weights.items() if v == shard},
                 "tensor index does not describe shard contents")
        files[path.name] = read_file(path)
    else:
        need(path.suffix == ".safetensors", "expected safetensors or its index")
        files = {path.name:read_file(path)}
        tensor_names(path)
    return files


def checkpoint(scope, model):
    weights = weight_files(scope, model["weights"])
    config = read_file(scope.path(model["config"]))
    metadata_path = scope.path(model["normalization"])
    metadata = load(metadata_path)
    meta = metadata.get("new_embodiment", {})
    need(meta.get("embodiment_tag") == "new_embodiment" and meta.get("statistics"), "AR5 normalization metadata missing")
    need(set(meta["modalities"]["video"]) == set(CAMERAS), "checkpoint cameras differ")
    for section, lengths in [("state",(7,7,2,2)),("action",(7,7,1,1))]:
        for key, width in zip(PARTS,lengths):
            shape = meta["modalities"][section][key]
            need(shape["absolute"] is True and shape["shape"] == [width], "checkpoint modality contract differs")
            stats = meta["statistics"][section][key]
            need(all(len(stats[n]) == width and all(math.isfinite(v) for v in stats[n]) for n in ("min","max")),
                 "checkpoint statistics do not fit AR5 groups")
            need(all(lo <= hi for lo,hi in zip(stats["min"], stats["max"])), "checkpoint statistics range reversed")
    return {"weights":weights,"config":config,"normalization":read_file(metadata_path)}


def artifact_lock(stage, spec, scope, *, inputs_only=False):
    config = read_file(scope.path(spec["config"]))
    result = {"config":config}
    required_inputs = {"convert":"source", "infer":"observation", "evaluate":"predictions"}
    if stage in required_inputs:
        key = required_inputs[stage]
        # Explicit file sets also support raw multi-camera episodes or observation bundles.
        members = spec[key]
        need(isinstance(members,dict) and members, "declare every selected input file")
        result[key] = {identifier(k):read_file(scope.path(v)) for k,v in members.items()}
    if stage == "train" or (stage == "convert" and not inputs_only):
        result["dataset"] = dataset(scope, spec["dataset"])
    if stage == "train":
        result["base_weights"] = weight_files(scope, spec["base_weights"])
    if stage == "infer" or (stage == "train" and not inputs_only):
        result["checkpoint"] = checkpoint(scope, spec["checkpoint"])
    if not inputs_only:
        result["result"] = read_file(scope.path(spec["result"]))
        if stage == "infer":
            members = spec["predictions"]
            need(isinstance(members,dict) and members, "declare predicted outputs")
            result["predictions"] = {identifier(k):read_file(scope.path(v)) for k,v in members.items()}
    return result


def ids(artifacts):
    return {key: value if isinstance(value,str) else identity(value) for key,value in artifacts.items()}


def receipt(record):
    need(record["schema"] == "vla-stage-evidence/1" and record["id"] == identity(record["body"]),
         "stage receipt digest mismatch")
    return record["body"]


def manifest_of(path, trusted):
    need(HEX.fullmatch(trusted) and read_file(path) == trusted, "package differs from approved digest")
    with zipfile.ZipFile(path) as archive:
        matches = [entry for entry in archive.infolist() if entry.filename == "manifest.json"]
        need(len(matches) == 1 and matches[0].file_size <= MAX_JSON, "invalid package manifest")
        manifest = json.loads(archive.read(matches[0]), object_pairs_hook=pairs)
    need(manifest["format"] == "vla-offline-release/1", "unrecognized release package")
    return manifest


def runtime(scope, spec, run, stage, input_ids):
    package_path = regular(scope.path(spec["release"]))
    package_sha = spec["approved_sha256"]
    manifest = manifest_of(package_path, package_sha)
    process_path = scope.path(spec["process"])
    process = load(process_path)
    need(manifest.get("format") == "vla-offline-release/1" and process["schema"] == "vla-process-origin/1" and
         process["measurement"] == "module-origin-and-file-at-observation" and process["package"] == package_sha and
         process["run_id"] == run and process["role"] == stage and process["input_digests"] == input_ids,
         "process/run/package/observed input lock mismatch")
    slot = PurePosixPath(process["slot"])
    need(slot.is_absolute() and spec["required_modules"], "missing expected modules/slot")
    need(("install_state" in spec) != ("install_receipt" in spec), "select exactly one installation receipt source")
    if "install_state" in spec:
        history = load(scope.path(spec["install_state"]))["events"]
        matching = [event for event in history if event["id"] == process["installation_receipt"]]
        need(len(matching) == 1, "installation receipt missing or ambiguous")
        event = matching[0]
        locations = {name: (slot / relative(rel)).as_posix() for name,rel in spec["required_modules"].items()}
    else:
        event_path = scope.path(spec["install_receipt"])
        event = load(event_path)
        need(event["id"] == process["installation_receipt"], "field installation event does not match process receipt")
        visited = {event["id"]}
        while event.get("operation") == "rollback":
            previous = event.get("restored_receipt")
            need(isinstance(previous,str) and re.fullmatch(r"[0-9a-f]{32}",previous) and previous not in visited,
                 "rollback lacks a prior unique applied receipt")
            visited.add(previous)
            event = load(event_path.parent / (previous + ".json"))
            need(event["id"] == previous, "restored receipt identity mismatch")
        need(event["schema"] == "vla-field-transaction/1" and event["operation"] == "apply","invalid field transaction")
        for label in ("commits","manifest_sha256","bindings_sha256"):
            need(process[label] == event[label], "station ticket attestation differs: " + label)
        root = PurePosixPath(event["root"])
        need(root.is_absolute() and slot == root, "field process slot differs from installed image")
        locations = {}
        for name, source in spec["required_modules"].items():
            targets = [dest for dest,change in event["changes"].items()
                       if change.get("source") == source and change.get("after") and
                       change["after"]["sha256"] == manifest["files"][source]["sha256"]]
            need(len(targets) == 1, "field receipt lacks unique observed module target")
            locations[name] = (root / relative(targets[0])).as_posix()
    need(event["to"] == package_sha and event["commits"] == manifest["commits"] and
         event["manifest_sha256"] == sha(canonical(manifest)+b"\n"), "installation event disagrees with release manifest")
    for name, rel in spec["required_modules"].items():
        declared = manifest["files"][str(relative(rel))]
        observed = process["modules"][name]
        need(HEX.fullmatch(observed["sha256"]) and observed["sha256"] == declared["sha256"] and
             observed["origin"] == locations[name], "loaded module disagrees with release or slot")
    return {"quality":"process-origin-and-input-report","package":package_sha,"commits":manifest["commits"],
            "receipt":process["installation_receipt"],"applied_receipt":event["id"],"install_event_sha256":identity(event),"process_sha256":read_file(process_path),
            "module_hashes":{k:process["modules"][k]["sha256"] for k in spec["required_modules"]}}


def stage_record(stage, spec, scope):
    identifier(spec["run"])
    identifier(spec["task"])
    outcome = {"quality":"result-file-only"}
    failed = False
    if spec.get("outcome"):
        completion_path = scope.path(spec["outcome"])
        completion = load(completion_path)
        need(completion["run_id"] == spec["run"] and completion["status"] in ("passed","failed"), "wrong run completion")
        if spec.get("execution"):
            need(completion["expected_package"] == spec["execution"]["approved_sha256"], "completion references other package")
        failed = completion["status"] == "failed"
        code = completion.get("child_exit")
        need(code is None or type(code) is int, "invalid child exit code")
        need(failed or code == 0, "successful result lacks child exit 0")
        metrics = completion.get("metrics", {})
        need(isinstance(metrics,dict) and all(ID.fullmatch(key) and type(v) in (int,float) and math.isfinite(v)
                                              for key,v in metrics.items()), "metrics must be numeric quantities")
        outcome = {"quality":"run-id-bound-completion","status":completion["status"],"exit":code,
                   "metrics":metrics,"sha256":read_file(completion_path)}
    artifacts = artifact_lock(stage, spec, scope, inputs_only=failed)
    if failed:
        artifacts["result"] = read_file(scope.path(spec["result"]))
    all_ids = ids(artifacts)
    input_names = {"convert":("source","config"), "train":("dataset","config","base_weights"),
                   "infer":("checkpoint","config","observation"), "evaluate":("predictions","config")}
    input_ids = {n:all_ids[n] for n in input_names[stage]}
    parent_id = None
    if stage in PREVIOUS:
        parent = load(scope.path(spec["parent"]["path"]))
        previous = receipt(parent)
        need(previous["outcome"].get("status") != "failed", "failed predecessor cannot supply downstream outputs")
        need(parent["id"] == spec["parent"]["id"] and previous["stage"] == PREVIOUS[stage], "wrong predecessor")
        shared = {"train":"dataset", "infer":"checkpoint", "evaluate":"predictions"}[stage]
        need(previous["artifact_ids"][shared] == all_ids[shared], "actual consumed " + shared + " differs from predecessor")
        parent_id = parent["id"]
    run_evidence = (runtime(scope, spec["execution"], spec["run"], stage, input_ids)
                    if spec.get("execution") else {"quality":"artifact-measurement-only"})
    body = {"stage":stage, "contract":CONTRACT, "spec":spec, "artifact_ids":all_ids, "artifacts":artifacts,
            "parent":parent_id, "execution":run_evidence, "outcome":outcome}
    return {"schema":"vla-stage-evidence/1","id":identity(body),"body":body}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command",required=True)
    promote = sub.add_parser("plan-release")
    promote.add_argument("release", type=Path)
    promote.add_argument("approved_sha256")
    promote.add_argument("plan", type=Path)
    promote.add_argument("output", type=Path)
    for action,names in {"fingerprint":["plan","roots","output"], "compare":["reference","observed"],
                         "record":["stage","spec","roots","output"], "inputs":["stage","spec","roots"],
                         "verify":["record","roots"], "dataset":["reference","roots","output"]}.items():
        command = sub.add_parser(action)
        for name in names:
            if name == "stage":
                command.add_argument(name,choices=["convert","train","infer","evaluate"])
            elif name == "reference" and action == "dataset":
                command.add_argument(name)
            else:
                command.add_argument(name,type=Path)
    args = parser.parse_args()
    READ_STAMPS.clear()
    if args.command == "plan-release":
        plan = load(args.plan)
        manifest = manifest_of(regular(args.release),args.approved_sha256)
        need(plan["schema"] == "vla-fingerprint-plan/1" and plan["repos"], "empty plan")
        plan["release_sha256"] = args.approved_sha256
        plan["commits"] = {key:manifest["commits"][key] for key in plan["repos"]}
        for key, paths in plan["repos"].items():
            selected = [name.split("/",1)[1] for name in manifest["files"] if name.startswith(key+"/")]
            need(selected, "release does not include repository " + key)
            plan["repos"][key] = sorted(set(paths) | set(selected))
        output(args.output,plan)
        print(identity(plan))
        return 0
    if args.command == "compare":
        differences = compare(load(args.reference),load(args.observed))
        print(json.dumps(differences, sort_keys=True))
        return 1 if "mismatch" in differences.values() else 2 if "missing" in differences.values() else 0
    scope = Scope(load(args.roots))
    if args.command == "dataset":
        measured = dataset(scope, args.reference)
        result = {"schema":"vla-measured-ar5-b-batch/1","contract":CONTRACT,"dataset_id":identity(measured),"artifacts":measured}
        output(args.output,result)
        print(result["dataset_id"])
        return 0
    if args.command == "fingerprint":
        result = fingerprint(load(args.plan),scope)
        output(args.output,result)
        statuses = [v["status"] for v in result["observations"].values()]
        print(identity(result))
        return 1 if "invalid" in statuses else 2 if "missing" in statuses else 0
    if args.command == "verify":
        provided = load(args.record)
        body = receipt(provided)
        need(stage_record(body["stage"],body["spec"],scope) == provided, "measured files or execution have changed")
        recheck()
        print(provided["id"])
    elif args.command == "inputs":
        input_lock = ids(artifact_lock(args.stage,load(args.spec),scope,inputs_only=True))
        recheck()
        print(json.dumps(input_lock,sort_keys=True))
    else:
        record = stage_record(args.stage, load(args.spec), scope)
        output(args.output,record)
        print(record["id"],record["body"]["execution"]["quality"])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Missing, FileNotFoundError) as error:
        print("MISSING:",error,file=sys.stderr)
        raise SystemExit(2)
    except (ValueError, KeyError, SyntaxError, TypeError, OSError, zipfile.BadZipFile) as error:
        print("REFUSED:",error,file=sys.stderr)
        raise SystemExit(1)
