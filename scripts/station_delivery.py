"""Map a verified Git release to the registered workstation during an approved, stopped window."""
import contextlib
import fcntl
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import sys
import time
import uuid
import zipfile

import release_lab as release
from review_index import checked_name

PROFILE = Path("local-audit/web-workflow/station/profile.json")
RESTORE = Path("protection/20261203/restore-check/host")
STATE = "vla-station-ledger/1"
ENROLL_DIR = Path("local-audit/final-acceptance/station")
SINGLE = "xr/scripts/simulation/teleop_ar5.py"
SITE_RESOURCE = "configs/ar5_local_resources.json"
SITE_SOURCE = "controlled/ar5_local_resources.json"
require = release.require


def local(root, name):
    rel = release.relative(name)
    for part in rel.parts:
        require(not release.PRIVATE_NAME.fullmatch(part) and part.lower() not in
                {".git", ".ssh", ".aws", ".codex", ".gnupg", ".agents"}, "excluded host path")
    f = root / rel
    require(f.parent.resolve() == f.parent and not f.is_symlink(), "linked station path " + name)
    return f


def snapshot(path):
    if not path.exists():
        return None
    release.ordinary(path)
    require(path.stat().st_nlink == 1, "hard-linked deployment target")
    mode = stat.S_IMODE(path.stat().st_mode)
    require(not (mode & 0o7000), "special access bits on target")
    return {"sha256": release.file_sha(path), "mode": mode}


def layout(management):
    profile = release.read_json(release.ordinary(management / PROFILE))
    require(profile["format"] == "vla-disk-station/1" and len(profile["entrypoints"]) == 20
            and len(profile["bindings"]) >= 91, "incomplete trusted station profile")
    return profile


def root_for(image):
    root = image.absolute()
    if root != Path("/"):
        require(root.parent == Path("/tmp") and root.name.startswith("vla-station-image-")
                and root.resolve(strict=True) == root and root.stat().st_uid == os.getuid()
                and stat.S_IMODE(root.stat().st_mode) == 0o700
                and release.ordinary(root / ".offline-image").read_text() == STATE, "unregistered restore image")
    return root


@contextlib.contextmanager
def stopped_window(root, profile):
    # Hold exactly the two locks already used by the bounded runner and paired controller.
    with contextlib.ExitStack() as held:
        locks = root / "tmp"
        for name in ("ar5_test_serial.lock", "ar5_right_serial.lock"):
            fd = os.open(locks / name, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            held.callback(os.close,fd)
            require(stat.S_ISREG(os.fstat(fd).st_mode) and os.fstat(fd).st_uid == os.getuid(),
                    "unexpected controller lock file")
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if root == Path("/"):
            for unit in ("ar5-three-camera-capture.service","ar5-three-camera-capture.socket"):
                result = subprocess.run(["systemctl","--user","show","--property=ActiveState","--value",unit],
                                        capture_output=True, text=True, timeout=10)
                require(result.returncode == 0 and result.stdout.strip() == "inactive", "capture unit not confirmed inactive: " + unit)
            trees = [root / value for value in profile["roots"].values()]
            trees.append((root / profile["capture_link"]["path"]).resolve(strict=True))
            for proc in Path("/proc").iterdir():
                if not proc.name.isdigit():
                    continue
                try:
                    if proc.stat().st_uid != os.getuid() or not (proc / "comm").read_text().startswith("python"):
                        continue
                    cwd = (proc / "cwd").resolve(strict=True)
                    require(not any(cwd.is_relative_to(tree) for tree in trees), "Python process still uses a managed runtime directory")
                except (FileNotFoundError, ProcessLookupError):
                    continue
        yield


def initial(profile):
    return {"format": STATE, "receipt": None, "commits": dict(profile["initial_commits"]), "paths": {}}


@contextlib.contextmanager
def ledger(management, image):
    root = root_for(image)
    if root == Path("/"):
        require(management == (Path.home()/"projects/vla-robotics-pipeline").resolve(strict=True),
                "live deployment requires the registered local management root")
    base = management / "local-audit/web-workflow/station-runtime" if root == Path("/") else root / ".release-control"
    require(base.parent.resolve(strict=True) == base.parent, "linked ledger parent")
    base.mkdir(mode=0o700, exist_ok=True)
    require(base.resolve(strict=True) == base and base.stat().st_uid == os.getuid()
            and stat.S_IMODE(base.stat().st_mode) == 0o700, "unexpected station ledger owner/mode")
    fd = os.open(base, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for folder in ("plans", "receipts", "objects"):
            d = base / folder
            d.mkdir(mode=0o700, exist_ok=True)
            require(d.resolve(strict=True) == d, "linked ledger directory")
        profile = layout(management)
        state = release.read_json(release.ordinary(base/"state.json")) if (base/"state.json").exists() else initial(profile)
        require(state["format"] == STATE, "unexpected ledger")
        yield root, base, profile, state
    finally:
        os.close(fd)


def reference(profile, name):
    component, sub = name.split("/", 1)
    checked_name(sub)
    require(component in ("xr", "groot") and not any(p.startswith(".") for p in Path(sub).parts),
            "unsupported project or hidden source")
    root = profile["roots"][component]
    if component == "xr" and sub.startswith("managed-panel/"):
        root, sub = profile["roots"]["panel"], sub.split("/", 1)[1]
    require(not sub.endswith((".desktop", ".service", ".socket")), "use a launcher migration")
    require(sub.split("/")[0] not in ("configs","third_party","assets","logs","weights","datasets","web-secrets"),
            "use a separately approved asset/config migration")
    require(Path(sub).suffix.lower() in {".py", ".sh", ".md", ".toml", ".txt", ".yaml", ".yml", ".json", ".js", ".css", ".html"},
            "unsupported station source type")
    return (Path(root) / release.relative(sub)).as_posix()


def check_station(root, profile, state):
    expected = {}
    for row in [*profile["bindings"].values(), *profile["entrypoints"].values()]:
        expected[row["path"]] = row["sha256"]
    for path, saved in state["paths"].items():
        dest = local(root, path)
        require(snapshot(dest) == saved, "installed path drift: " + path)
        if path in expected:
            require(saved is not None, "missing registered launcher")
            expected[path] = saved["sha256"]
    for path, sha in expected.items():
        require(release.file_sha(release.ordinary(local(root, path))) == sha, "entrypoint/asset drift: " + path)
    link = profile["capture_link"]
    # The legacy capture launcher uses this existing link; the updater never writes it.
    symlink = root / release.relative(link["path"])
    require(symlink.parent.resolve(strict=True) == symlink.parent and symlink.is_symlink()
            and os.readlink(symlink) == link["target"], "capture launcher points to another release")
    release.ordinary(symlink.resolve(strict=True) / "capture_app.py")
    for role, target in (("panel-pointer","panel"), ("project-pointer","xr")):
        actual = local(root, profile["entrypoints"][role]["path"]).read_text()
        require(actual.strip() == "/" + profile["roots"][target], "registration mismatch: " + role)
    return {"pinned_roles":len(profile["entrypoints"]),"external_bindings":len(profile["bindings"]),
            "receipt":state["receipt"], "commits":state["commits"], "mapped_files":len(state["paths"]),
            "disk_fingerprint":release.digest(release.encoded({"entries":expected,"deployed":state["paths"],"capture_link":link}))}


def changed(repo, before, after):
    rows = release.git(repo, "diff","--no-renames","--name-only","-z", before, after).split(b"\0")
    return [row.decode() for row in rows if row]


def git_file(repo, commit, name):
    line = release.git(repo, "--literal-pathspecs","ls-tree","-z",commit,"--",name).rstrip(b"\0")
    if not line:
        return None
    meta, stored = line.split(b"\t",1)
    mode, kind, blob = meta.decode().split()
    require(kind == "blob" and stored.decode() == name and mode in ("100644","100755"), "unsupported source object")
    require(int(release.git(repo,"cat-file","-s",blob)) <= release.MAX_FILE, "source exceeds reviewed limit")
    return {"sha256":release.digest(release.git(repo,"cat-file","blob",blob)), "executable":mode == "100755"}


def verify_review(management, src):
    rid = release.hex_id(src["review_sha256"])
    folder = management/"local-audit/external-updates"/rid
    reviewed = release.read_json(release.ordinary(folder/"REVIEW.json"))
    require(release.digest(release.encoded(reviewed)) == rid, "immutable review digest differs")
    for name, key in (("DELIVERY","delivery_sha256"),("UPDATE.json","manifest_sha256"),("REVIEW.patch","diff_sha256")):
        require(release.file_sha(release.ordinary(folder/name)) == reviewed[key], "reviewed local artifact drift")
    proof = release.read_json(release.ordinary(folder/"ACCEPTED.json"))
    require(reviewed.get("source_commit") in (None, src["commit"]), "reviewed local source commit differs")
    require(proof["schema"]=="vla-accepted/1" and all(reviewed[k] == proof[k] for k in
            ("project","task","parent","tree","changes","delivery_sha256")), "original review and acceptance receipt disagree")
    require(proof["review_ref"] == "refs/heads/review/" + proof["task"] and
            release.git(management/"managed-repos"/src["project"],"rev-parse","--verify",proof["review_ref"]).decode().strip() == src["commit"],
            "formal review ref differs from receipt")
    require(all(proof[k] == src[k] for k in ("project","task","parent","commit","tree","review_sha256")),
            "source receipt disagrees with package")
    keys = ("path","before_sha256","after_sha256")
    approved = [{key:row[key] for key in keys} for row in proof["changes"]]
    require(sorted(approved,key=lambda row:row["path"]) == sorted(src["changes"],key=lambda row:row["path"]),
            "release differs from accepted source paths")
    repo = management / "managed-repos" / src["project"]
    commit = src["commit"]
    require(release.git(repo,"rev-parse",commit+"^").decode().strip()==src["parent"] and
            release.git(repo,"rev-parse",commit+"^{tree}").decode().strip()==src["tree"], "accepted Git ancestry differs")
    rows = []
    for sub in changed(repo, src["parent"], commit):
        checked_name(sub)
        old, new = git_file(repo,src["parent"],sub), git_file(repo,commit,sub)
        rows.append({"path":sub,"before_sha256":old and old["sha256"],"after_sha256":new and new["sha256"]})
    require(sorted(rows,key=lambda r:r["path"]) == sorted(src["changes"],key=lambda r:r["path"]), "accepted change set differs")


def source_gate(management, manifest, first_single=None):
    from external_update import source_head
    primary = manifest.get("source_review")
    if primary:
        require(primary["schema"]=="vla-accepted-update/1" and primary["commit"]==manifest["commits"].get(primary["project"]),
                "inconsistent primary review")
    declared = manifest.get("additional_reviews", {})
    require(isinstance(declared,dict) and set(declared) <= manifest["commits"].keys(), "unexpected additional review project")
    require(not declared or primary and primary["project"] not in declared, "additional review overlaps or lacks primary")
    for key, src in declared.items():
        require(src["schema"]=="vla-accepted-update/1" and src["project"]==key and src["commit"]==manifest["commits"][key],
                "additional review does not match pinned project/commit")
    reviews = {}
    for project, commit in sorted(manifest["commits"].items()):
        current = source_head(management,project)["base_commit"]
        repo = management/"managed-repos"/project
        if first_single and project == "xr" and commit == first_single:
            release.git(repo,"merge-base","--is-ancestor",commit,current)
        else:
            require(current == commit, "candidate is not the current integration commit for " + project)
        refs = release.git(repo,"for-each-ref","--format=%(refname) %(objectname)","refs/heads/review/TASK-*").decode().splitlines()
        tasks = {row.split()[0].rsplit("/",1)[-1] for row in refs if row.split()[1] == commit}
        resolved = {}
        supplied = primary if primary and primary["project"]==project else declared.get(project)
        if supplied:
            verify_review(management,supplied)
            resolved[supplied["task"]] = supplied["review_sha256"]
        elif "additional_reviews" in manifest and tasks:
            raise ValueError("explicit release omits a required additional project review: " + project)
        remaining = tasks - resolved.keys()
        if remaining:
            require(primary, "external commit needs an explicit source review")
            registry = management/"local-audit/external-updates"
            for entry in sorted(registry.glob("*/ACCEPTED.json")):
                if not re.fullmatch("[0-9a-f]{64}",entry.parent.name):
                    continue
                proof = release.read_json(release.ordinary(entry))
                if proof.get("project") != project or proof.get("commit") != commit or proof.get("task") not in remaining:
                    continue
                require(proof["review_sha256"]==entry.parent.name and proof["task"] not in resolved,
                        "ambiguous or swapped additional review")
                src = dict(proof)
                src["changes"] = [{k:row[k] for k in ("path","before_sha256","after_sha256")} for row in proof["changes"]]
                verify_review(management,src)
                resolved[proof["task"]] = entry.parent.name
        require(set(resolved) == tasks, "project review refs and verified receipts differ: " + project)
        if resolved:
            reviews[project] = resolved
    return reviews


def planned_names(management, profile, manifest, state):
    names = set(manifest["files"])
    for component, after in manifest["commits"].items():
        require(component in profile["initial_commits"], "project has no workstation mapping: " + component)
        before = state["commits"][component]
        repo = management / "managed-repos" / component
        release.git(repo,"merge-base","--is-ancestor",before,after)
        for sub in changed(repo, before, after):
            name = component + "/" + sub
            reference(profile, name)
            require(name in names or git_file(repo,after,sub) is None, "release omits changed path: " + name)
            names.add(name)
    return sorted(names)


def target_mode(prior, spec):
    mode = 0o644 if prior is None else prior["mode"]
    if spec["mode"] == "100755":
        return mode | ((mode & 0o444) >> 2)
    return mode & ~0o111


def single_enrollment(management, root, profile, state, manifest, digest, package):
    """Validate the single bounded first transition from protected legacy bytes to reviewed Git."""
    from station_routes import LOCK
    pinned = release.git(management,"cat-file","blob","HEAD:" + LOCK)
    import json
    require(json.loads(pinned)["single_enrollment_sha256"] == digest, "different single-source registration in management Git")
    # No path, destination, expected preimage, or command comes from the update ZIP.
    record_path = release.ordinary(management / ENROLL_DIR / "single-enrollment.json")
    require(release.file_sha(record_path) == release.hex_id(digest), "different single-source enrollment registration")
    record = release.read_json(record_path)
    require(record["schema"] == "vla-single-enrollment/1", "unknown enrollment schema")
    require(package == record["enrollment_package_sha256"] and manifest["commits"] == {"xr":record["commit"]}
            and manifest["source_review"]["review_sha256"] == record["review_sha256"],
            "first enrollment requires the exact archived XR-only field release")
    repo = management / "managed-repos/xr"
    source = SINGLE.split("/", 1)[1]
    path = reference(profile, SINGLE)
    old = record["source_before"]
    reg = profile["entrypoints"]["single"]
    require(reg["path"] == path and reg["sha256"] == old["sha256"]
            and snapshot(local(root, path)) == old
            and git_file(repo, state["commits"]["xr"], source) is None,
            "single source differs from protected preimage or already enrolled")
    reviewed = {"project":"xr", "commit":record["commit"], "review_sha256":record["review_sha256"]}
    proof = release.read_json(release.ordinary(management/"local-audit/external-updates"/release.hex_id(record["review_sha256"])/"ACCEPTED.json"))
    require(all(proof[k] == v for k,v in reviewed.items()), "single adoption review mismatch")
    verify_review(management, proof)
    release.git(repo,"merge-base","--is-ancestor",record["commit"],manifest["commits"]["xr"])
    received = git_file(repo,record["commit"],source)
    require(received == {"sha256":record["source_after_sha256"],"executable":False}
            and manifest["files"][SINGLE]["sha256"] == received["sha256"]
            and manifest["files"][SINGLE]["mode"] == "100644",
            "first adoption requires the same reviewed source bytes")
    cfg = release.ordinary(management / ENROLL_DIR / "ar5_local_resources.json")
    require(release.file_sha(cfg) == release.hex_id(record["config_sha256"]), "controlled config drift")
    config_target = local(root, str(Path(profile["roots"]["xr"])/SITE_RESOURCE))
    require(config_target.parent.is_dir() and not config_target.exists(), "controlled config must be new at enrollment")
    return record


def plan(lab, sha, management, root, profile, state, enrollment=None):
    manifest = release.verify(lab,management,sha)
    adoption = single_enrollment(management,root,profile,state,manifest,enrollment,sha) if enrollment else None
    reviews = source_gate(management,manifest,adoption["commit"] if adoption else None)
    for name, spec in manifest["bindings"].items():
        binding = profile["bindings"].get(name)
        require(binding and spec["path"] == (RESTORE/binding["path"]).as_posix() and spec["sha256"] == binding["sha256"],
                "unmapped or divergent release binding " + name)
    status = check_station(root,profile,state)
    protected = {v["path"] for v in profile["bindings"].values()}
    protected.update(v["path"] for k,v in profile["entrypoints"].items() if k not in {"panel-app","dual"})
    cfg_path = (Path(profile["roots"]["xr"]) / SITE_RESOURCE).as_posix()
    changes = {}
    for name in planned_names(management,profile,manifest,state):
        path = reference(profile,name)
        require(path not in changes, "duplicate station target: " + name)
        f = local(root,path)
        require(f.parent.is_dir(), "new directory requires separately reviewed mapping: " + name)
        old = snapshot(f)
        component, sub = name.split("/",1)
        anchor = git_file(management/"managed-repos"/component, state["commits"][component], sub)
        if name == SINGLE and adoption:
            anchor = {"sha256":adoption["source_before"]["sha256"],"executable":False}
        require((old and old["sha256"]) == (anchor and anchor["sha256"]), "runtime differs from source preimage: " + name)
        if old:
            require(bool(old["mode"] & 0o111) == anchor["executable"], "target executable bit differs: " + name)
        spec = manifest["files"].get(name)
        post = None if spec is None else {"sha256":spec["sha256"], "mode":target_mode(old,spec)}
        # After the first transaction, normal Git releases can update only the adopted source.
        # The local config remains pinned in the ledger. Removal of the entrypoint remains denied.
        single_admitted = (name == SINGLE and post is not None
                           and (adoption or (state["paths"].get(cfg_path) and state["paths"].get(path) == old)))
        if path in protected and not single_admitted:
            require(post == old and old is not None, "protected runtime binding can only be verified: " + name)
        changes[path] = {"source":name, "before":old,"after":post}
    if adoption:
        for sub, digest in adoption["runtime_dependencies"].items():
            checked_name(sub)
            require(sub.startswith("scripts/") and sub.endswith(".py"), "unexpected controlled runtime dependency")
            target = reference(profile, "xr/" + sub)
            actual = snapshot(local(root,target))
            require(target not in changes and actual and actual["sha256"] == release.hex_id(digest),
                    "controlled dependency differs: " + sub)
            changes[target] = {"source":"controlled-dependency/" + sub, "before":actual,"after":actual}
        require(cfg_path not in changes, "config overlaps code")
        changes[cfg_path] = {"source":SITE_SOURCE,"before":None,"after":{"sha256":adoption["config_sha256"],"mode":0o600}}
    st = root.stat()
    return {**({"single_enrollment_sha256":enrollment} if adoption else {}), "schema":"vla-station-plan/1","root":str(root),"identity":[st.st_dev,st.st_ino],
            "disk_before":status["disk_fingerprint"],"previous_receipt":state["receipt"],"package":sha,
            "commits":manifest["commits"],"source_review":manifest.get("source_review"),"verified_reviews":reviews,
            "manifest_sha256":release.digest(release.encoded(manifest)),
            "bindings_sha256":release.digest(release.encoded(manifest["bindings"])),
            "profile_sha256":release.digest(release.encoded(profile)),"changes":changes}


def save_object(base, data, sha):
    require(release.digest(data)==sha, "bad transaction object")
    dest = base/"objects"/sha
    if dest.exists():
        require(release.file_sha(release.ordinary(dest))==sha, "damaged recovery object")
        return
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
        temp = Path(f.name)
    os.replace(temp,dest)
    release.sync_path(dest.parent)


def replace(root, base, path, old, new):
    f = local(root,path)
    current = snapshot(f)
    require(current == old, "concurrent or unmanaged edit: " + path)
    if old == new:
        return
    if new is None:
        f.unlink()
    else:
        src = release.ordinary(base/"objects"/release.hex_id(new["sha256"]))
        require(release.file_sha(src) == new["sha256"], "damaged recovery content")
        with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as out:
            tmp = Path(out.name)
            try:
                with src.open("rb") as stream:
                    shutil.copyfileobj(stream,out)
                out.flush()
                os.fchmod(out.fileno(),new["mode"])
                os.fsync(out.fileno())
                os.replace(tmp,f)
            finally:
                tmp.unlink(missing_ok=True)
    release.sync_path(f.parent)
    require(snapshot(f) == new, "post-write mismatch")


def commit_transaction(root, base, profile, state, event, new_commits, updated_paths):
    ident = event["id"]
    newstate = {"format":STATE,"receipt":ident,"commits":new_commits,"paths":updated_paths}
    journal = base/"pending.json"
    require(not journal.exists(), "unfinished transaction; recover first")
    release.write_json(journal, {"before":state,"after":newstate,"event":event})
    for path, row in event["changes"].items():
        replace(root,base,path,row["before"],row["after"])
    observed = check_station(root,profile,newstate)
    event["verified_disk"] = observed["disk_fingerprint"]
    event["activation"] = {"boot":Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                           "boottime_ns":time.clock_gettime_ns(time.CLOCK_BOOTTIME)}
    release.write_json(base/"receipts"/(ident+".json"),event)
    release.write_json(base/"state.json",newstate)
    journal.unlink()
    release.sync_path(base)
    return event


def apply(lab, management, root, base, profile, state, plan_id):
    registered = release.read_json(release.ordinary(base/"plans"/(release.hex_id(plan_id)+".json")))
    require(release.digest(release.encoded(registered)) == plan_id, "audited plan changed")
    if state["receipt"]:
        prev = release.read_json(release.ordinary(base/"receipts"/(state["receipt"]+".json")))
        if prev.get("plan_sha256")==plan_id and prev["operation"]=="apply":
            check_station(root,profile,state)
            return prev
    require(registered==plan(lab,registered["package"],management,root,profile,state,registered.get("single_enrollment_sha256")), "audited inputs or predecessor changed")
    paths = dict(state["paths"])
    with zipfile.ZipFile(lab/"packages"/(registered["package"]+".zip")) as archive:
        for path, row in registered["changes"].items():
            if row["before"]:
                save_object(base,local(root,path).read_bytes(),row["before"]["sha256"])
            if row["after"]:
                if row["source"] == SITE_SOURCE and registered.get("single_enrollment_sha256"):
                    payload = release.ordinary(management / ENROLL_DIR / "ar5_local_resources.json").read_bytes()
                elif row["source"].startswith("controlled-dependency/") and row["after"] == row["before"] and registered.get("single_enrollment_sha256"):
                    payload = local(root,path).read_bytes()
                else:
                    payload = archive.read("code/" + row["source"])
                save_object(base,payload,row["after"]["sha256"])
            paths[path]=row["after"]
    event = {"schema":"vla-field-transaction/1","id":uuid.uuid4().hex,"utc":release.utc(),"operation":"apply","plan_sha256":plan_id,
             "to":registered["package"],"root":str(root),"slots":{k:str(root/v) for k,v in profile["roots"].items()},
             **{k:registered[k] for k in ("previous_receipt","package","source_review","verified_reviews","commits","changes","manifest_sha256","bindings_sha256","profile_sha256")},
             **({"single_enrollment_sha256":registered["single_enrollment_sha256"]} if "single_enrollment_sha256" in registered else {}),
             "old_state":state}
    return commit_transaction(root,base,profile,state,event,{**state["commits"],**registered["commits"]},paths)


def rollback(root,base,profile,state,wanted):
    check_station(root,profile,state)
    require(state["receipt"] == wanted and wanted and len(wanted)==32 and all(c in "0123456789abcdef" for c in wanted),
            "selected receipt is not the active transaction")
    old = release.read_json(release.ordinary(base/"receipts"/(wanted+".json")))
    # A prior rollback has its own audit ID. Its logical installed version is the
    # original transaction it restored; follow only the active receipt's chain.
    visited = {wanted}
    while old["operation"] == "rollback":
        previous = old["restored_receipt"]
        require(previous and re.fullmatch("[0-9a-f]{32}",previous) and previous not in visited,
                "already at the pre-adapter station, or corrupted rollback history")
        visited.add(previous)
        old = release.read_json(release.ordinary(base/"receipts"/(previous+".json")))
        require(old["id"] == previous, "restored receipt identity mismatch")
    require(old["operation"] == "apply","rollback targets an installation")
    changes = {path:{**row,"before":row["after"],"after":row["before"]} for path,row in old["changes"].items()}
    event = {"id":uuid.uuid4().hex,"utc":release.utc(),"operation":"rollback","previous_receipt":wanted,
             "undo":old["id"],"changes":changes,"restored_receipt":old["old_state"]["receipt"],"old_state":state}
    # Keep restored files in the readback set even when this was the first deployment.
    return commit_transaction(root,base,profile,state,event,old["old_state"]["commits"],
                              {**state["paths"], **old["old_state"]["paths"], **{path:r["after"] for path,r in changes.items()}})


def recover(root,base,profile,state):
    journal = base/"pending.json"
    pending = release.read_json(release.ordinary(journal))
    require(state == pending["before"] or state == pending["after"],"ledger no longer matches interrupted transaction")
    event = pending["event"]
    if state == pending["before"]:
        for path,row in event["changes"].items():
            require(snapshot(local(root,path)) in (row["before"],row["after"]), "foreign edit; preserving partial installation: " + path)
        for path,row in reversed(list(event["changes"].items())):
            cur = snapshot(local(root,path))
            if cur != row["before"]:
                replace(root,base,path,cur,row["before"])
        disposition = "restored-predecessor"
    else:
        disposition = "completed-already-committed-state"
    status = check_station(root,profile,state)
    result = {"id":event["id"],"utc":release.utc(),"result":disposition,"disk":status}
    release.write_json(base/"receipts"/(event["id"]+"-recovery.json"),result)
    journal.unlink()
    release.sync_path(base)
    return result


def new_image(lab,sha,management, *, include_routes=False):
    profile = layout(management)
    manifest = release.verify(lab,management,sha)
    state = initial(profile)
    root = Path(tempfile.mkdtemp(prefix="vla-station-image-",dir="/tmp"))
    by_path={r["path"]:r["sha256"] for r in [*profile["entrypoints"].values(),*profile["bindings"].values()]}
    for path, expected in by_path.items():
        src = release.ordinary(management/RESTORE/path)
        require(release.file_sha(src)==expected,"protected image differs: "+path)
        dest = local(root,path)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,dest)
    link = profile["capture_link"]
    dest = local(root,link["path"])
    dest.symlink_to(link["target"])
    for name in planned_names(management,profile,manifest,state):
        path=reference(profile,name)
        dest=local(root,path)
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.is_file():
            continue
        component,sub=name.split("/",1)
        repo=management/"managed-repos"/component
        initial_commit=state["commits"][component]
        source=git_file(repo,initial_commit,sub)
        if source:
            protected = management/RESTORE/path
            if protected.exists():
                shutil.copy2(release.ordinary(protected),dest)
            else:
                dest.write_bytes(release.git(repo,"cat-file","blob",initial_commit+":"+sub))
                dest.chmod(0o755 if source["executable"] else 0o644)
    # Populate only registered controlled source dependencies from verified restore bytes.
    enrollment_file = management / ENROLL_DIR / "single-enrollment.json"
    if SINGLE in manifest["files"] and enrollment_file.is_file():
        registration = release.read_json(release.ordinary(enrollment_file))
        for sub, digest in registration["runtime_dependencies"].items():
            checked_name(sub)
            require(sub.startswith("scripts/") and sub.endswith(".py"), "unexpected controlled runtime dependency")
            rel = reference(profile, "xr/" + sub)
            src = release.ordinary(management / RESTORE / rel)
            require(release.file_sha(src) == release.hex_id(digest), "restored controlled source differs: " + sub)
            target = local(root,rel)
            target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():
                shutil.copy2(src,target)
    (root/"tmp").mkdir()
    (root/".offline-image").write_text(STATE)
    if include_routes:
        from station_routes import inspect, seed_restore_routes
        seed_restore_routes(management,root)
        inspect(management,root,state)
    check_station(root,profile,state)
    return root


def ticket_for(root, base, profile, state, sha, receipt, run_id, role, aliases, registered_route=None, management=None):
    check_station(root,profile,state)
    require(receipt and state["receipt"] == receipt and re.fullmatch("[0-9a-f]{32}",receipt),
            "running transaction differs from requested receipt")
    require(all(re.fullmatch("[A-Za-z0-9_.-]{1,100}", item) for item in (run_id,role)),"invalid run or role")
    event = release.read_json(release.ordinary(base/"receipts"/(receipt+".json")))
    activation = event["activation"]
    visited = {receipt}
    while event["operation"] == "rollback":
        prior = event["restored_receipt"]
        require(prior is not None and prior not in visited, "missing pre-adapter receipt or cycle")
        visited.add(prior)
        event = release.read_json(release.ordinary(base/"receipts"/(prior+".json")))
    require(event["operation"]=="apply" and event["package"]==sha, "wrong package for active station")
    files = {row["source"]:(path,row["after"]) for path,row in event["changes"].items() if row["after"]}
    expected = {}
    for alias,source in aliases.items():
        require(all(part.isidentifier() for part in alias.split(".")) and source in files, "module outside this installation")
        path, meta = files[source]
        expected[alias] = {"path":path,"sha256":meta["sha256"]}
    route_field = {}
    if registered_route:
        from station_routes import inspect
        require(registered_route == role and not aliases, "registered ticket requires its exact role and module set")
        route, expected = inspect(management,root,state,role)
        route_field = {"registered_route":role,"route_management_commit":route["management_commit"],
                       "route_lock_sha256":route["route_lock_sha256"]}
    require(expected,"missing module roles")
    return {**route_field,"schema":"vla-station-ticket/1","slot":str(root),"package":sha,"receipt":receipt,"run_id":run_id,
            "role":role,"aliases":aliases,"expected":expected,"commits":event["commits"],"activation":activation,
            "manifest_sha256":event["manifest_sha256"],"bindings_sha256":event["bindings_sha256"]}


def attest_ticket(management, ticket, run_directory, input_digests=None):
    """Call in the launched process after imports, before publishing samples."""
    from run_provenance import attest_modules, save_attestation
    with ledger(Path(management).resolve(strict=True), Path(ticket["slot"])) as (root,base,profile,state):
        require(not (base/"pending.json").exists(),"installation in progress")
        expected = ticket_for(root,base,profile,state,ticket["package"],ticket["receipt"],ticket["run_id"],
                              ticket["role"],ticket["aliases"],ticket.get("registered_route"),Path(management))
        require(expected==ticket,"runtime ticket differs from the current installation")
        run_directory = Path(run_directory).absolute()
        cache = run_directory / "pycache"
        require(sys.dont_write_bytecode and sys.pycache_prefix == str(cache) and not cache.is_symlink()
                and (not cache.exists() or (cache.is_dir() and not any(cache.iterdir()))),
                "launch with -B -X pycache_prefix=<new-run-directory>/pycache")
        activation = ticket["activation"]
        if Path("/proc/sys/kernel/random/boot_id").read_text().strip() == activation["boot"]:
            # Linux /proc/self/stat field 22 counts ticks since boot. Reject a shared tick.
            start_ticks = int(Path("/proc/self/stat").read_text().rsplit(")",1)[1].split()[19])
            require(start_ticks * 1_000_000_000 > activation["boottime_ns"] * os.sysconf("SC_CLK_TCK"),
                    "process predates activation; launch a fresh process in the new release")
        report=attest_modules(root,ticket["package"],ticket["receipt"],ticket["run_id"],ticket["role"],
                              ticket["expected"],input_digests=input_digests)
        report.update(commits=ticket["commits"],manifest_sha256=ticket["manifest_sha256"],bindings_sha256=ticket["bindings_sha256"])
        if ticket.get("registered_route"):
            report.update(registered_route=ticket["registered_route"],route_management_commit=ticket["route_management_commit"],
                          route_lock_sha256=ticket["route_lock_sha256"])
        return save_attestation(run_directory,report)


RUN_GROUPS = {
    "left":("left-single","left-input"), "right":("right-single","right-input"),
    "dual":("dual-supervisor","dual-input","dual-left","dual-right"),
    "capture":("capture-client","capture-service"), "frame":("frame-check",),
    "pico":("pico-support",),
}
RUN_GROUPS["console"] = ("panel", *RUN_GROUPS["left"], *RUN_GROUPS["right"], *RUN_GROUPS["dual"], "frame-check")


def prepare_run(management, root, base, profile, state, sha, receipt, run_id, workflow):
    """Write an entire process-role ticket set atomically. Never start an application."""
    require(re.fullmatch(r"EXP-[A-Za-z0-9_.-]{1,90}",run_id), "choose a new EXP run identifier")
    parent = base/"runs"
    parent.mkdir(mode=0o700,exist_ok=True)
    require(parent.resolve(strict=True)==parent and parent.stat().st_uid==os.getuid()
            and stat.S_IMODE(parent.stat().st_mode)==0o700,"unsafe run parent")
    dest = parent/run_id
    require(not os.path.lexists(dest),"run identifier already reserved")
    roles = RUN_GROUPS[workflow]
    with tempfile.TemporaryDirectory(dir=parent) as work:
        stage = Path(work)/"run"
        stage.mkdir(mode=0o700)
        manager_commit = None
        for role in roles:
            ticket = ticket_for(root,base,profile,state,sha,receipt,run_id,role,{},role,management)
            require(manager_commit is None or manager_commit == ticket["route_management_commit"],"management commit moved")
            manager_commit = ticket["route_management_commit"]
            release.write_json(stage/(role+".ticket.json"),ticket)
        spec = {"schema":"vla-prepared-run/1","run_id":run_id,"workflow":workflow,"roles":list(roles),
                "package":sha,"installation_receipt":receipt,"management_commit":manager_commit,
                "run_directory":str(dest),"VLA_RUN_DIRECTORY":str(dest),
                "reviewed_management_import_directory":str(management/"scripts"),
                "python_options":["-B","-X","pycache_prefix="+str(dest/"pycache")],
                "station_root":str(root),"state":"prepared; no process or device started"}
        release.write_json(stage/"PREPARED.json",spec)
        release.sync_path(stage)
        stage.rename(dest)
        release.sync_path(parent)
    return spec


def add_commands(commands):
    check = commands.add_parser("station-preflight",help="read actual registered paths and Git identities without creating any station ledger")
    check.add_argument("--image",type=Path,required=True)
    for action in ("image","plan","apply","status","rollback","recover","ticket","run-prepare"):
        sub = commands.add_parser("station-"+action)
        sub.add_argument("lab",type=Path)
        if action in {"image","plan","ticket","run-prepare"}:
            sub.add_argument("sha",type=release.hex_id)
        if action=="image":
            sub.add_argument("--include-routes",action="store_true",help="materialize every registered baseline for offline launch preparation")
        if action=="plan":
            sub.add_argument("--enroll-single",type=release.hex_id,help="explicit digest of the measured protected-to-Git registration")
        if action=="apply":
            sub.add_argument("plan_id",type=release.hex_id)
        if action=="rollback":
            sub.add_argument("receipt")
        if action in {"ticket","run-prepare"}:
            sub.add_argument("--receipt",required=True)
            sub.add_argument("--run-id",required=True)
        if action=="run-prepare":
            sub.add_argument("--workflow",choices=sorted(RUN_GROUPS),required=True)
        if action=="ticket":
            sub.add_argument("--role",required=True)
            selection = sub.add_mutually_exclusive_group(required=True)
            selection.add_argument("--module",action="append",help="import.name=component/path.py")
            selection.add_argument("--registered-route",action="store_true",help="verify all registered module origins for this role")
        if action!="image":
            sub.add_argument("--image",type=Path,required=True,help="explicit / for approved live host or isolated image root")
        if action in {"apply","rollback","recover"}:
            sub.add_argument("--maintenance-window",choices=["CONFIRMED"],required=True,
                             help="operator has exclusive stopped maintenance authority; no live processes may launch")


def dispatch(args):
    management = args.management.resolve(strict=True)
    if args.command == "station-preflight":
        from station_routes import inspect
        root = root_for(args.image)
        profile = layout(management)
        base = management/"local-audit/web-workflow/station-runtime" if root==Path("/") else root/".release-control"
        require(base.resolve()==base and not (base/"pending.json").exists(),"linked or pending station ledger")
        f = base/"state.json"
        state = release.read_json(release.ordinary(f)) if f.exists() else initial(profile)
        before = check_station(root,profile,state)
        report, _ = inspect(management,root,state)
        require(state == (release.read_json(release.ordinary(f)) if f.exists() else initial(profile))
                and not (base/"pending.json").exists() and before == check_station(root,profile,state),
                "station changed during read-only preflight")
        print(release.encoded({**report,"station":before}).decode().strip())
        return
    with release.locked(args.lab) as (lab,_):
        if args.command == "station-image":
            print(new_image(lab,args.sha,management,include_routes=args.include_routes))
            return
        with ledger(management,args.image) as (root,base,profile,state):
            if args.command == "station-recover":
                with stopped_window(root,profile):
                    result = recover(root,base,profile,state)
            else:
                require(not (base/"pending.json").exists(), "pending deployment; run station-recover in the stopped window")
                if args.command == "station-plan":
                    result = plan(lab,args.sha,management,root,profile,state,args.enroll_single)
                    plan_id = release.digest(release.encoded(result))
                    release.write_json(base/"plans"/(plan_id+".json"),result)
                    result = {"plan_sha256":plan_id,"plan_file":str(base/"plans"/(plan_id+".json")),"root":str(root),
                              "package":args.sha,"changed_count":sum(r["before"]!=r["after"] for r in result["changes"].values())}
                elif args.command == "station-run-prepare":
                    result = prepare_run(management,root,base,profile,state,args.sha,args.receipt,args.run_id,args.workflow)
                elif args.command == "station-ticket":
                    pairs=[item.split("=",1) for item in args.module or []]
                    require(all(len(pair)==2 for pair in pairs),"module syntax is name=component/path")
                    aliases=dict(pairs)
                    require(len(aliases)==len(pairs),"duplicate module role")
                    result=ticket_for(root,base,profile,state,args.sha,args.receipt,args.run_id,args.role,aliases,args.role if args.registered_route else None,management)
                elif args.command == "station-apply":
                    with stopped_window(root,profile):
                        result = apply(lab,management,root,base,profile,state,args.plan_id)
                elif args.command == "station-rollback":
                    with stopped_window(root,profile):
                        result = rollback(root,base,profile,state,args.receipt)
                else:
                    result = check_station(root,profile,state)
            print(release.encoded(result).decode().strip())
