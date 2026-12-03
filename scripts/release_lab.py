"""Build reviewed release slices and exercise their identities in a private offline lab.

The only executable payload is one reviewed, byte-pinned, pure Python scheduler.
Station dependencies are verified in the protected restore image, never installed.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
import zipfile
from zoneinfo import ZoneInfo

import review_index

FORMAT = "vla-offline-release/1"
LAB_FORMAT = "vla-isolated-release-lab/1"
REPOS = {"xr", "groot", "ti5", "isaaclab"}
SCHEDULER = "xr/scripts/simulation/ar5_operator/model_action_scheduler.py"
SCHEDULER_SHA = "b3e129775562fd03811abfcb4d37cefee05f8329816696f4d89b1e901400e6e8"
MAX_FILE = 1024 * 1024
PRIVATE_NAME = re.compile(r"^(?:\.env(?:\..*)?|auth\.json|credentials?(?:[._-].*)?|.*(?:access|refresh|session)[_-]?tokens?.*|.*private[_-]?key.*|id_(?:rsa|ecdsa|ed25519).*|.*\.(?:pem|p12|key|pfx)|tokens?(?:\.json|\.txt)?|\.git-credentials)$", re.I)
TMP = Path("/tmp")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def read_json(path):
    return json.loads(path.read_bytes())


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def hex_id(value, length=64):
    require(isinstance(value, str) and re.fullmatch(f"[a-f0-9]{{{length}}}", value), "invalid object id")
    return value


def relative(value):
    path = PurePosixPath(value)
    require(path.parts and not path.is_absolute() and ".." not in path.parts and str(path) == value
            and not any(ord(c) < 32 or c == "\\" for c in value), "invalid relative path")
    return path


def ordinary(path):
    require(path.resolve(strict=True) == path and path.is_file(), f"expected an ordinary file: {path.name}")
    return path


def sync_path(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(encoded(obj))
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    os.replace(temp, path)
    sync_path(path.parent)


def initialize():
    root = Path(tempfile.mkdtemp(prefix="vla-release-lab-", dir=TMP))
    for part in ("packages", "versions", "runs"):
        (root / part).mkdir()
    write_json(root / "state.json", {"format": LAB_FORMAT, "active": None, "events": []})
    return root


@contextlib.contextmanager
def locked(root):
    root = root.absolute()
    require(root.parent == TMP and root.name.startswith("vla-release-lab-")
            and root.resolve(strict=True) == root, "select a lab created by init")
    st = root.stat()
    require(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700, "lab owner or mode differs")
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        state = read_json(ordinary(root / "state.json"))
        require(state["format"] == LAB_FORMAT, "lab marker mismatch")
        for part in ("packages", "versions", "runs"):
            path = root / part
            require(path.is_dir() and path.resolve(strict=True) == path, "linked lab component")
        yield root, state
    finally:
        os.close(fd)


def git(repo, *args):
    env = {"PATH": os.defpath, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1"}
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *args], env=env)


def check_bindings(management, bindings):
    require(isinstance(bindings, dict) and bindings, "missing external asset lock")
    for name, spec in bindings.items():
        relative(name)
        path = relative(spec["path"])
        require(path.parts[:3] in (("protection", "20261203", "restore-check"), ("environment", "20261203", "restore")),
                "binding outside verified restore image")
        for part in path.parts:
            require(not PRIVATE_NAME.fullmatch(part) and part.lower() not in {".ssh",".aws",".codex",".gnupg"},
                    "excluded binding name")
        require(file_sha(ordinary(management / path)) == hex_id(spec["sha256"]), "changed external binding " + name)


def source_entries(management, recipe):
    require(recipe["format"] == FORMAT and recipe["components"], "invalid recipe")
    entries, locks = {}, {}
    for key, component in sorted(recipe["components"].items()):
        require(key in REPOS, "unknown managed repository")
        repo = management / "managed-repos" / key
        require(repo.resolve(strict=True) == repo, "linked checkout")
        commit = hex_id(component["commit"], 40)
        require(git(repo, "cat-file", "-t", commit).strip() == b"commit", "unresolved commit")
        locks[key] = commit
        require(component["files"], "empty component selection")
        for name in component["files"]:
            review_index.checked_name(name)
            dest = key + "/" + name
            require(dest not in entries, "duplicate item")
            line = git(repo, "--literal-pathspecs", "ls-tree", "-z", commit, "--", name).removesuffix(b"\0")
            meta, path = line.split(b"\t")
            mode, typ, obj = meta.decode().split()
            require(path.decode() == name and mode in ("100644", "100755") and typ == "blob", "invalid Git member")
            require(int(git(repo, "cat-file", "-s", obj)) <= MAX_FILE, "oversize code")
            raw = git(repo, "cat-file", "blob", obj)
            review_index.inspect(raw)
            entries[dest] = (raw, {"oid": obj, "mode": mode, "sha256": digest(raw)})
    return locks, entries


def build(root, management, recipe):
    check_bindings(management, recipe["bindings"])
    locks, entries = source_entries(management, recipe)
    manifest = {"format": FORMAT, "label": recipe["label"], "commits": locks, "bindings": recipe["bindings"],
                "files": {n: meta for n, (_, meta) in entries.items()}}
    for key in ("source_review", "additional_reviews"):
        if key in recipe:
            review_index.inspect(encoded(recipe[key]))
            manifest[key] = recipe[key]
    with tempfile.TemporaryDirectory(dir=root) as temp:
        tmp = Path(temp) / "release.zip"
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as archive:
            payload = {"manifest.json": encoded(manifest), **{"code/" + n: raw for n, (raw, _) in entries.items()}}
            for name, raw in sorted(payload.items()):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                archive.writestr(info, raw)
        sha = file_sha(tmp)
        dest = root / "packages" / (sha + ".zip")
        if dest.exists():
            require(file_sha(ordinary(dest)) == sha, "existing package damaged")
        else:
            sync_path(tmp)
            os.rename(tmp, dest)
            sync_path(dest.parent)
        return sha


def verify(root, management, sha, *, stage=None, installed=False):
    path = root / "packages" / (hex_id(sha) + ".zip")
    require(file_sha(ordinary(path)) == sha, "package SHA mismatch")
    with zipfile.ZipFile(path) as archive:
        listed = archive.infolist()
        require(len(listed) == len(set(item.filename for item in listed))
                and all(item.file_size <= MAX_FILE and item.compress_type == zipfile.ZIP_STORED for item in listed),
                "unexpected or oversized archive members")
        manifest = json.loads(archive.read("manifest.json"))
        files = manifest["files"]
        require(manifest["format"] == FORMAT and set(archive.namelist()) == {"manifest.json", *("code/"+n for n in files)},
                "unexpected package layout")
        components = {key: {"commit": commit, "files": []} for key, commit in manifest["commits"].items()}
        for name in files:
            component, relpath = name.split("/", 1)
            components[component]["files"].append(relpath)
        _, trusted = source_entries(management, {"format": FORMAT, "components": components})
        require({name: meta for name, (_, meta) in trusted.items()} == files, "Git tree and package manifest differ")
        check_bindings(management, manifest["bindings"])
        slot = root / "versions" / sha
        if installed:
            require(slot.is_dir() and slot.resolve(strict=True) == slot, "version slot missing")
            actual_files = set()
            for f in slot.rglob("*"):
                require(not f.is_symlink(), "link in installed slot")
                if not f.is_dir():
                    actual_files.add(f.relative_to(slot).as_posix())
            require(actual_files == set(files), "installed file set differs")
        for name, spec in sorted(files.items()):
            rel = relative(name)
            review_index.checked_name(name)
            require(rel.parts[0] in manifest["commits"], "unknown component")
            raw = archive.read("code/" + name)
            require(digest(raw) == spec["sha256"], "bad package member")
            mode = {"100644": 0o400, "100755": 0o500}[spec["mode"]]
            if stage is not None:
                dest = stage / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as out:
                    out.write(raw)
                dest.chmod(mode)
            if installed:
                dest = ordinary(slot / rel)
                require(file_sha(dest) == spec["sha256"] and stat.S_IMODE(dest.stat().st_mode) == mode,
                        "deployed file or mode differs: " + name)
    return manifest


def transition(root, state, management, target, previous, operation):
    current = state["active"]
    last = state["events"][-1] if state["events"] else None
    if last and target == current and last["operation"] == operation and last["from"] == previous:
        if current is not None:
            verify(root, management, current, installed=True)
        return last
    require(previous == current, "active version differs from expected previous")
    if operation == "rollback":
        require(last and last["from"] == target, "rollback target is not the previous deployment")
    event = {"id": uuid.uuid4().hex, "at_utc": utc(), "operation": operation, "from": current, "to": target}
    if target is not None:
        dest = root / "versions" / hex_id(target)
        if not dest.exists():
            require(operation == "install", "rollback version slot missing")
            with tempfile.TemporaryDirectory(dir=root) as td:
                stage = Path(td) / "payload"
                stage.mkdir()
                verify(root, management, target, stage=stage)
                for directory, _, names in os.walk(stage, topdown=False):
                    for name in names:
                        sync_path(Path(directory) / name)
                    sync_path(Path(directory))
                stage.rename(dest)
                sync_path(dest.parent)
        manifest = verify(root, management, target, installed=True)
        if target == current:
            return last
        event.update(manifest_sha256=digest(encoded(manifest)), commits=manifest["commits"],
                     bindings_sha256=digest(encoded(manifest["bindings"])), files=len(manifest["files"]))
    else:
        require(operation == "rollback" and current is not None, "can only deactivate by rolling back first deployment")
    state["events"].append(event)
    state["active"] = target
    write_json(root / "state.json", state)
    return event


# The child hashes the exact bytes it compiles. It imports only the reviewed scheduler and Python stdlib.
CHILD = """
from pathlib import Path
import hashlib, importlib.util, json, sys, types
path = Path(sys.argv[1]).resolve(strict=True)
raw = path.read_bytes()
sha = hashlib.sha256(raw).hexdigest()
if sha != sys.argv[2]:
    raise ValueError("scheduler bytes differ")
module = types.ModuleType("vla_reviewed_scheduler")
module.__file__ = str(path)
sys.modules[module.__name__] = module
exec(compile(raw, str(path), "exec"), module.__dict__)
spec = importlib.util.spec_from_file_location("vla_provenance", sys.argv[3])
provenance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provenance)
slot, package, receipt, run, relative_path = sys.argv[4:9]
report = provenance.attest_modules(slot, package, receipt, run, "scheduler",
              {module.__name__: {"path":relative_path,"sha256":sha}})
sidecar = provenance.save_attestation(Path.cwd(),report)
s = module.BlockScheduler(period_s=0.05, rows=16)
rows = [[0.0]*16 for _ in range(16)]
if not s.offer(dict(request_index=1, sim_time_s=0., return_monotonic_ns=1, action_values_rad=rows, row_valid=[True]*16)):
    raise ValueError("block rejected")
a, b = s.choose(0.101), s.choose(0.101)
if (a.reason,a.row_index,b.reason) != ("ready",2,"same_row_already_handled"):
    raise ValueError("scheduler regression")
print(json.dumps(dict(loaded_file=module.__file__, sha256=sha, interpreter=sys.executable, sidecar=sidecar.name,
                      python=sys.version.split()[0], reason=a.reason, row=a.row_index, repeat=b.reason)))
"""


def run_probe(root, state, management, expected, task):
    require(re.fullmatch(r"TASK-[0-9]{8}-[0-9]{3,}", task), "invalid task id")
    run_id = "EXP-" + datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d") + "-" + uuid.uuid4().hex
    out = root / "runs" / run_id
    out.mkdir()
    rec = {"run_id": run_id, "task": task, "expected_package": hex_id(expected), "active_package": state["active"],
           "started_utc": utc(), "status": "started", "test": "stdlib scheduler 101 ms + repeated tick",
           "dataset": "synthetic 16 x 16 zeros and 16 valid flags", "model": None, "hardware": None,
           "tool_sha256": {name:file_sha(Path(__file__).resolve().with_name(name)) for name in
                           ("release_lab.py", "review_index.py", "run_provenance.py")}}
    report = out / "run.json"
    write_json(report, rec)
    try:
        require(expected == state["active"], "stale deployment; experiment refused")
        manifest = verify(root, management, expected, installed=True)
        event = state["events"][-1]
        rec.update(receipt=event["id"], manifest_sha256=event["manifest_sha256"], commits=manifest["commits"],
                   deployed_content_fingerprint=digest(encoded(manifest["files"])), bindings_sha256=event["bindings_sha256"])
        require(manifest["files"][SCHEDULER]["sha256"] == SCHEDULER_SHA, "scheduler not approved for this probe")
        source = root / "versions" / expected / SCHEDULER
        child = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", CHILD, str(source), SCHEDULER_SHA,
                                str(Path(__file__).resolve().with_name("run_provenance.py")), str(root/"versions"/expected),
                                expected, event["id"], run_id, SCHEDULER],
                               cwd=out, env={"PATH": os.defpath}, capture_output=True, text=True, timeout=15)
        rec["child_exit"] = child.returncode
        require(child.returncode == 0, "isolated scheduler test failed")
        rec["observed"] = json.loads(child.stdout)
        rec["observed"]["interpreter_sha256"] = file_sha(Path(rec["observed"]["interpreter"]).resolve(strict=True))
        rec["status"] = "passed"
    except Exception as exc:
        rec.update(status="failed", reason=str(exc))
        raise
    finally:
        rec["ended_utc"] = utc()
        write_json(report, rec)
    return rec


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--management", type=Path, default=Path(__file__).resolve().parents[1])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    for name in ("build","install","verify","probe","rollback"):
        sub = commands.add_parser(name)
        sub.add_argument("lab", type=Path)
        if name == "build":
            sub.add_argument("recipe", type=Path)
        else:
            sub.add_argument("sha", type=lambda value: None if value == "none" else hex_id(value))
        if name in ("install","rollback"):
            sub.add_argument("--from", dest="previous", required=True, help="expected current package SHA, or none")
        if name == "probe":
            sub.add_argument("--task", required=True)
    import station_delivery
    station_delivery.add_commands(commands)
    args = parser.parse_args()
    if args.command.startswith("station-"):
        station_delivery.dispatch(args)
        return
    if args.command == "init":
        print(initialize())
        return
    if args.command in ("install", "verify", "probe"):
        require(args.sha is not None, "supply a package SHA")
    management = args.management.resolve(strict=True)
    with locked(args.lab) as (root, state):
        if args.command == "build":
            print(build(root, management, read_json(args.recipe)))
        elif args.command in ("install","rollback"):
            previous = None if args.previous == "none" else hex_id(args.previous)
            print(encoded(transition(root, state, management, args.sha, previous, args.command)).decode().strip())
        elif args.command == "verify":
            require(state["active"] == args.sha, "active release differs")
            result = verify(root, management, args.sha, installed=True)
            print(encoded({"active":args.sha,"files":len(result["files"]),"receipt":state["events"][-1]["id"],
                           "manifest_sha256":digest(encoded(result))}).decode().strip())
        else:
            print(encoded(run_probe(root, state, management, args.sha, args.task)).decode().strip())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        sys.exit("ERROR: " + str(error))
