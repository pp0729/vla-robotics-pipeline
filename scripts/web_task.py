"""Issue an explicit, current web task packet and build releases from approved import receipts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import external_update
import pack_web_update
import release_lab
import review_index


PROJECTS = ("xr", "groot", "ti5", "isaaclab")
SCRIPT_DIR = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(repo, *args):
    return release_lab.git(repo, *args)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def as_json(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def private_store(root, *parts):
    path = root
    for part in parts:
        path = path / part
        require(not path.is_symlink(), "unexpected link in local task storage")
        path.mkdir(mode=0o700, exist_ok=True)
        require(path.is_dir() and path.resolve(strict=True) == path, "invalid local task storage")
    return path


def check_task(task):
    require(re.fullmatch(r"TASK-\d{8}-\d{3,}",task), "invalid TASK id")
    return task


def outgoing_name(name):
    external_update.name_check(name)
    require(not any(x in name.casefold() for x in ("credential", "password", "private_key", "secret", "token.json")),
            "excluded file name")


def read_blob(repo, commit, path):
    external_update.name_check(path)
    row = git(repo, "--literal-pathspecs", "ls-tree", "-z", commit, "--", path)
    if not row:
        return None
    attributes, actual = row.removesuffix(b"\0").split(b"\t", 1)
    mode, kind, oid = attributes.decode().split()
    require(actual.decode() == path and mode in ("100644","100755") and kind == "blob", "select a regular Git blob")
    require(int(git(repo,"cat-file","-s",oid)) <= review_index.LIMIT, "source exceeds per-file review limit")
    raw = git(repo,"cat-file","blob",oid)
    review_index.inspect(raw)
    return raw


def source_head(root, project):
    value = external_update.source_head(root, project)["base_commit"]
    require(re.fullmatch("[a-f0-9]{40}",value), "unresolved approved base")
    return value


def start(root, args):
    title = args.title.strip()
    require(0 < len(title) <= 300 and not any(ord(c) < 32 for c in title), "invalid task title")
    review_index.inspect(title.encode())
    paths = args.path + args.new
    require(len(paths)==len(set(paths)) and 0 < len(paths) <= 100, "choose 1 to 100 distinct paths")
    base = source_head(root,args.project)
    repo = root / "managed-repos" / args.project
    # Some registered runtime entrypoints are held solely in the protected volume.
    # They are absent from Git by design and cannot be proposed as new source files.
    if args.new:
        from station_delivery import PROFILE, layout

        if (root / PROFILE).is_file():
            station = layout(root)
            station_root = station["roots"].get(args.project)
            if station_root:
                registered = {row["path"] for row in station["entrypoints"].values()}
                for name in args.new:
                    outgoing_name(name)
                    source_root = station_root
                    relative = name
                    if args.project == "xr" and name.startswith("managed-panel/"):
                        source_root = station["roots"]["panel"]
                        relative = name.removeprefix("managed-panel/")
                    require(str(Path(source_root) / relative) not in registered,
                            "registered runtime entrypoint; review its protected source for adoption before using --new: " + name)
    members = {}
    hashes = {}
    pack_web_update.validate_scope_paths(paths)
    for name in paths:
        outgoing_name(name)
        for parent in Path(name).parents:
            if str(parent) != ".":
                existing = git(repo, "--literal-pathspecs", "ls-tree", "-z", base, "--", str(parent))
                require(not existing or existing.startswith(b"040000 tree "), "parent is not a directory: "+str(parent))
        raw = read_blob(repo,base,name)
        require((raw is None) == (name in args.new), "path existence differs; use --path or --new explicitly: " + name)
        hashes[name] = digest(raw) if raw is not None else None
        if raw is not None and args.include_source:
            members["base/" + name] = raw
    for name in ("PROJECT_CONTEXT.md","PROJECT_STATUS.md","docs/GPT_DEVELOPMENT_PROMPT.md","scripts/pack_web_update.py"):
        path = root / name
        require(path.resolve(strict=True) == path and path.stat().st_size <= review_index.LIMIT, "invalid packet input")
        raw = path.read_bytes()
        review_index.inspect(raw)
        members[Path(name).name] = raw
    if args.task:
        task = check_task(args.task)
        log = root / "work-logs" / (task + ".md")
        require(log.is_file() and log.resolve(strict=True)==log, "existing task log unavailable")
    else:
        task = subprocess.check_output([sys.executable,"-B",str(SCRIPT_DIR/"new_task.py"),"--log-dir",
                                        str(root/"work-logs"),title],text=True).strip()
        check_task(task)
    scope = {"schema":"vla-web-scope/1","task":task,"project":args.project,"base_commit":base,"files":hashes}
    members["SCOPE.json"] = as_json(scope)
    state = {"schema":"vla-web-context/1","target":args.project,"authority":{},"scope_sha256":digest(members["SCOPE.json"]),
             "deployment":"not observed by packet generator","training_server":"requires fresh server fingerprint"}
    for project in PROJECTS:
        if (root/"managed-repos"/project/".git").is_dir():
            try:
                state["authority"][project] = external_update.source_head(root,project)
            except ValueError:
                if project==args.project:
                    raise
                state["authority"][project] = {"status":"needs reconciliation"}
        else:
            state["authority"][project] = {"status":"not available in this checkout"}
    if (root/".git").exists():
        state["management_commit"] = git(root,"rev-parse","HEAD").decode().strip()
    members["STATE.json"] = as_json(state)
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    task_status = git(repo, "status", "--porcelain=v1","-z","--untracked-files=normal")
    display = [f"# {task} · {title}", "", f"签发 {timestamp}。目标工程 `{args.project}`，本任务正式基线 `{base}`。",
               f"签发时目标受管工作树有未提交项：{'有，未纳入本包' if task_status else '无'}。范围以 SCOPE.json 为准。",
               "PROJECT_CONTEXT.md 是跨任务说明；PROJECT_STATUS.md 是签发时的状态快照。其他聊天窗口的旧包须重核基线。",
               "base/ 中出现的文件是显式选择的受审原文；未附原文的已有路径请向用户索取获准的最小代码片段。",
               "修改完成后用 pack_web_update.py 按 SCOPE.json 生成回件。实际试验结果和未知项分别标明。"]
    members["TASK.md"] = ("\n".join(display)+"\n").encode()
    parent = private_store(root,"local-audit","web-tasks")
    dest = parent / task
    require(not os.path.lexists(dest), "task already issued; use its recorded packet, or open a new task for a changed base/scope")
    with tempfile.TemporaryDirectory(dir=parent) as td:
        folder=Path(td)/"packet"
        folder.mkdir()
        (folder/"SCOPE.json").write_bytes(members["SCOPE.json"])
        with zipfile.ZipFile(folder/"CONTEXT.zip","x",compression=zipfile.ZIP_DEFLATED) as out:
            for name,raw in sorted(members.items()):
                out.writestr(name,raw)
        require(source_head(root,args.project)==base, "base advanced while issuing; retry with a new packet")
        packet_sha = release_lab.file_sha(folder/"CONTEXT.zip")
        (folder/"ISSUED.json").write_bytes(as_json({"task":task,"zip_sha256":packet_sha,"issued_utc":timestamp,
            "includes_selected_source":args.include_source,"members":{k:digest(v) for k,v in members.items()}}))
        folder.rename(dest)
    return {"task":task,"project":args.project,"base_commit":base,"context_zip":str(dest/"CONTEXT.zip"),
            "sha256":packet_sha,"source_files":len([k for k in members if k.startswith("base/")])}


def reviewed_recipe(root, rid, profile_path=None):
    require(re.fullmatch("[0-9a-f]{64}",rid), "supply an accepted review digest")
    receipt = root/"local-audit"/"external-updates"/rid/"ACCEPTED.json"
    require(receipt.resolve(strict=True)==receipt, "unexpected receipt path")
    entry = json.loads(receipt.read_bytes())
    directory = receipt.parent
    original = external_update.parse(external_update.file_bytes(directory/"REVIEW.json",review_index.LIMIT))
    require(digest(external_update.canonical(original)) == rid and original["schema"]=="vla-review/1"
            and entry["schema"]=="vla-accepted/1","accepted receipt has no matching original review")
    for key in ("project","task","parent","tree","changes","delivery_sha256"):
        require(entry[key] == original[key],"accepted receipt differs from original review: "+key)
    for filename,field,limit in (("DELIVERY","delivery_sha256",external_update.LIMIT),
                                 ("UPDATE.json","manifest_sha256",review_index.LIMIT),
                                 ("REVIEW.patch","diff_sha256",external_update.LIMIT*3)):
        raw=external_update.file_bytes(directory/filename,limit)
        require(digest(raw)==original[field],"review artifact fingerprint differs: "+filename)
    project = entry["project"]
    task = check_task(entry["task"])
    require(project in PROJECTS and entry["review_sha256"]==rid, "receipt identity differs")
    require(entry["review_ref"]=="refs/heads/review/"+task and entry["integration_ref"]==external_update.INTEGRATION,
            "accepted receipt reference mapping differs")
    parent, commit, tree = (entry[x] for x in ("parent","commit","tree"))
    for oid in (parent,commit,tree):
        require(re.fullmatch("[0-9a-f]{40}",oid), "invalid receipt oid")
    repo = root/"managed-repos"/project
    require(source_head(root,project)==commit, "accepted revision is stale; review current source before releasing")
    require(git(repo,"rev-list","--parents","-1",commit).decode().split()==[commit,parent],"Git parent differs")
    require(git(repo,"rev-parse",commit+"^{tree}").decode().strip()==tree,"Git tree differs")
    require(git(repo,"rev-parse","refs/heads/review/"+task).decode().strip()==commit,"accepted task ref differs")
    changed=set(os.fsdecode(x) for x in git(repo,"diff-tree","--no-commit-id","--no-renames","--name-only","-r","-z",parent,commit).split(b"\0") if x)
    changes=entry["changes"]
    require(changed=={e["path"] for e in changes} and len(changed)==len(changes), "receipt and commit changed paths differ")
    for item in changes:
        for rev,field in [(parent,"before_sha256"),(commit,"after_sha256")]:
            raw=read_blob(repo,rev,item["path"])
            require((None if raw is None else digest(raw))==item[field],"receipt and committed bytes differ")
    if profile_path:
        recipe=json.loads(profile_path.read_bytes())
        require("additional_reviews" not in recipe,"supply additional accepted changes via --with-review")
    else:
        # Default station release accumulates all paths touched since enrolment.
        # This covers skipped publishes, including a file later reverted to its original bytes.
        from station_delivery import layout, RESTORE
        profile=layout(root)
        initial=profile["initial_commits"].get(project)
        require(initial, "no station mapping; supply a reviewed offline release profile")
        git(repo,"merge-base","--is-ancestor",initial,commit)
        before=git(repo,"rev-list",initial+".."+commit).decode().splitlines()
        touched=set()
        for oid in before:
            lines=git(repo,"diff-tree","--root","--first-parent","--no-commit-id","--no-renames","--name-only","-r","-z",oid)
            touched.update(os.fsdecode(x) for x in lines.split(b"\0") if x)
        guards={"xr":"scripts/simulation/ar5_operator/model_action_scheduler.py","groot":"gr00t/model/policy.py"}
        picked={guards[project]}
        for path in touched:
            external_update.name_check(path)
            if read_blob(repo,commit,path) is not None:
                picked.add(path)
        bindings={k:{"path":(RESTORE/v["path"]).as_posix(),"sha256":v["sha256"]} for k,v in profile["bindings"].items()}
        recipe={"format":release_lab.FORMAT,"components":{project:{"commit":parent,"files":sorted(picked)}},"bindings":bindings}
    require(recipe["format"]==release_lab.FORMAT,"invalid release profile")
    component=recipe["components"].setdefault(project,{"commit":parent,"files":[]})
    prior=component["commit"]
    require(re.fullmatch("[0-9a-f]{40}",prior),"invalid profile commit")
    names=set(component["files"])
    # A previous profile may precede the review. It may only be reused if all
    # previously selected files match the new review's parent, including mode.
    if prior!=parent:
        for name in names:
            external_update.name_check(name)
            old=git(repo,"--literal-pathspecs","ls-tree","-z",prior,"--",name)
            before=git(repo,"--literal-pathspecs","ls-tree","-z",parent,"--",name)
            require(old==before and old,"profile drift at reviewed parent: " + name)
    for item in changes:
        if item["after_sha256"] is None:
            names.discard(item["path"])
        else:
            names.add(item["path"])
    require(names,"last remaining component file removed; define replacement deployment scope")
    component.update(commit=commit,files=sorted(names))
    recipe["label"]=task+"-"+project
    recipe["source_review"]={"schema":"vla-accepted-update/1","review_sha256":rid,"task":task,
        "project":project,"parent":parent,"commit":commit,"tree":tree,
        "changes":[{k:e[k] for k in ("path","before_sha256","after_sha256")} for e in changes]}
    return recipe


def release(root, args):
    rid = args.review
    secondary = getattr(args, "with_review", None)
    require(not secondary or rid != secondary, "duplicate review; select two different projects")
    recipe = reviewed_recipe(root, rid, args.profile)
    primary = recipe["source_review"]
    reviews = {primary["project"]: primary}
    if secondary:
        other = reviewed_recipe(root, secondary)
        proof = other["source_review"]
        project = proof["project"]
        require(project not in reviews, "both accepted reviews target the same project")
        require(recipe["bindings"] == other["bindings"], "project dependency locks differ")
        require(set(recipe["components"]) <= {primary["project"], project}, "joint release profile includes an unreviewed project")
        recipe["components"][project] = other["components"][project]
        recipe["additional_reviews"] = {project: proof}
        recipe["label"] += "+" + proof["task"] + "-" + project
        reviews[project] = proof
    for project, proof in reviews.items():
        require(source_head(root,project)==proof["commit"],"approved head changed before building: " + project)
    with release_lab.locked(args.lab) as (lab,_):
        pkg=release_lab.build(lab,root,recipe)
        for project, proof in reviews.items():
            require(source_head(root,project)==proof["commit"],"approved head changed while building: " + project)
        archive=lab/"packages"/(pkg+".zip")
        with zipfile.ZipFile(archive) as z:
            packed=json.loads(z.read("manifest.json"))
        require(packed.get("source_review")==primary and packed.get("additional_reviews")==recipe.get("additional_reviews"),
                "source reviews were not bound into release manifest")
    parent_folder=private_store(root,"local-audit","web-releases",rid)
    dest=parent_folder/pkg
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=parent_folder) as td:
            stage=Path(td)/"saved"
            stage.mkdir()
            (stage/"recipe.json").write_bytes(as_json(recipe))
            # Save bytes once so a source review can be traced even after the lab has been removed.
            with (stage/"release.zip").open("xb") as f:
                with archive.open("rb") as src:
                    shutil.copyfileobj(src,f)
            require(release_lab.file_sha(stage/"release.zip")==pkg,"changed archive while recording")
            try:
                stage.rename(dest)
            except OSError:
                if not dest.is_dir():
                    raise
    require(dest.resolve(strict=True)==dest and (dest/"recipe.json").read_bytes()==as_json(recipe) and
            release_lab.file_sha(dest/"release.zip")==pkg,"existing release receipt differs")
    return {"review_sha256":rid,"commit":primary["commit"],"package_sha256":pkg,"release_record":str(dest),"lab":str(lab),
            "reviews":{p:r["review_sha256"] for p,r in reviews.items()},"commits":packed["commits"]}


def task_folder(root, task):
    folder = root/"local-audit"/"web-tasks"/check_task(task)
    require(folder.resolve(strict=True) == folder, "invalid issued task directory")
    scope = external_update.parse(external_update.file_bytes(folder/"SCOPE.json", review_index.LIMIT))
    issued = external_update.parse(external_update.file_bytes(folder/"ISSUED.json", review_index.LIMIT))
    require(scope["task"] == task and issued["task"] == task and
            release_lab.file_sha(folder/"SCOPE.json") == issued["members"]["SCOPE.json"], "issued task scope drift")
    return folder, scope


def save_event(folder, record):
    raw = as_json(record)
    dest = private_store(folder, "activity")/(digest(raw)+".json")
    with tempfile.NamedTemporaryFile(dir=dest.parent) as temp:
        temp.write(raw)
        temp.flush()
        os.fsync(temp.fileno())
        try:
            os.link(temp.name, dest)
        except FileExistsError:
            require(external_update.file_bytes(dest, len(raw)) == raw, "activity record differs")
    return str(dest)


def receive(root, args):
    folder, scope = task_folder(root, args.task)
    path = args.delivery.absolute()
    kind = external_update.checked_input(path)
    if args.declared_base:
        if kind == ".zip":
            require(args.target is None, "use --map for a legacy ZIP")
            delivery = external_update.bind_zip(root, args.task, path, args.declared_base, args.map)
        else:
            require(not args.map, "use --target for a single file")
            delivery = external_update.bind_delivery(root, args.task, path, args.declared_base, args.target)
    else:
        require(not args.map and not args.target, "unmanifested delivery needs the author's --declared-base")
        delivery = external_update.read_delivery(path, None)
    manifest = external_update.parse(delivery.manifest_bytes)
    require(manifest["task"] == args.task and manifest["project"] == scope["project"]
            and manifest["base_commit"] == scope["base_commit"], "delivery and issued task differ")
    result = external_update.remember_name(external_update.save_review(root, delivery), path)
    result["activity"] = save_event(folder, {"action":"review","task":args.task,"review":result["review_sha256"],
                                               "delivery":digest(delivery.raw),"diff":result["diff"]})
    return result


def approve(root, args):
    directory = external_update.receipt_dir(root,args.review)
    review = external_update.parse(external_update.file_bytes(directory/"REVIEW.json", review_index.LIMIT))
    require(digest(external_update.canonical(review)) == args.review, "original review drift")
    task = check_task(review["task"])
    folder = None
    if review.get("web_scope_sha256") or (root/"local-audit/web-tasks"/task).exists():
        folder, scope = task_folder(root,task)
        require(scope["project"] == review["project"] and scope["base_commit"] == review["parent"],
                "review and issued task differ")
    entry = external_update.accept(root, args.review, args.review)
    if folder:
        save_event(folder, {"action":"accept","task":entry["task"],"review":args.review,"commit":entry["commit"]})
    if args.code_only:
        return entry
    args.lab = release_lab.initialize()
    args.profile = None
    try:
        result = release(root, args)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        if folder:
            save_event(folder, {"action":"build-failed","task":task,"review":args.review,"commit":entry["commit"],
                                "error_type":type(error).__name__})
        raise ValueError(f"Git accepted {entry['commit']}; no successful build. Retry approve {args.review}. Cause: {error}") from error
    if folder:
        save_event(folder, {"action":"build","task":entry["task"],"review":args.review,**result})
    return result


def trial(root, args):
    # Always allocate a new offline station image. The daily command accepts no live root.
    rid = release_lab.hex_id(args.review)
    directory = external_update.receipt_dir(root, rid)
    receipt = external_update.parse(external_update.file_bytes(directory/"ACCEPTED.json", review_index.LIMIT))
    task = check_task(receipt["task"])
    if (root/"local-audit/web-tasks"/task).is_dir():
        folder, _ = task_folder(root, task)
    else:
        folder = private_store(root, "local-audit", "web-releases", rid)
    args.lab = release_lab.initialize()
    args.profile = None
    package = release(root, args)
    pkg = package["package_sha256"]
    def station(action, *options, as_json=True):
        cmd = [sys.executable, "-B", str(SCRIPT_DIR/"release_lab.py"), "--management", str(root),
               "station-"+action, str(args.lab), *map(str, options)]
        raw = subprocess.check_output(cmd, text=True)
        return json.loads(raw) if as_json else raw.strip()

    options = ["--include-routes"] if args.prepare_run else []
    image = Path(station("image", pkg, *options, as_json=False))
    require(image.parent == Path("/tmp") and image.name.startswith("vla-station-image-"), "expected offline image")
    role = {"action":"trial","task":task,"review":rid,"package":pkg,"image":str(image),"lab":str(args.lab)}
    save_event(folder, {**role,"step":"created"})
    flags = ["--image", image]
    enrollment = args.enroll_single
    if enrollment == "registered":
        lock_path = "docs/STATION_ROUTE_LOCK.json"
        # Select only the receipt digest committed to the management repository.
        lock = json.loads(git(root, "show", "HEAD:" + lock_path))
        enrollment = release_lab.hex_id(lock["single_enrollment_sha256"])
    maintenance = [*flags,"--maintenance-window","CONFIRMED"]
    predecessor = None
    if enrollment:
        from station_delivery import ENROLL_DIR
        registration = root/ENROLL_DIR/"single-enrollment.json"
        require(release_lab.file_sha(release_lab.ordinary(registration)) == enrollment, "enrollment digest differs")
        first_pkg = release_lab.hex_id(release_lab.read_json(registration)["enrollment_package_sha256"])
        if first_pkg != pkg:
            # The first transaction must use the exact archived adoption, even after further Git changes.
            archived = release_lab.ordinary(registration.parent/"first-release/release.zip")
            require(release_lab.file_sha(archived) == first_pkg, "first enrollment ZIP drift")
            with archived.open("rb") as src, (args.lab/"packages"/(first_pkg+".zip")).open("xb") as dst:
                shutil.copyfileobj(src,dst)
            first_plan = station("plan", first_pkg, *flags, "--enroll-single",enrollment)
            predecessor = station("apply",first_plan["plan_sha256"],*maintenance)
            save_event(folder, {**role,"step":"enrolled-predecessor","package":first_pkg,"install_receipt":predecessor["id"]})
            enrollment = None
    enroll = ["--enroll-single", enrollment] if enrollment else []
    plan = station("plan", pkg, *flags, *enroll)
    event = station("apply", plan["plan_sha256"], *maintenance)
    save_event(folder, {**role,"step":"installed","install_receipt":event["id"]})
    run_setup = None
    try:
        if args.prepare_run:
            run_setup = station("run-prepare",pkg,*flags,"--receipt",event["id"],"--run-id",
                                "EXP-"+event["id"],"--workflow",args.prepare_run)
        observed = station("status", *flags)
        require(observed["receipt"] == event["id"], "installed receipt differs")
    finally:
        rollback = station("rollback", event["id"], *maintenance)
    restored = station("status", *flags)
    require(restored["receipt"] == rollback["id"], "rollback receipt differs")
    result = {**role, "step":"rolled-back", "plan":plan, "installed":event, "disk_readback":observed,
              "rollback":rollback, "restored_readback":restored, "enrolled_predecessor":predecessor,"prepared_roles":run_setup, "robot_execution":"not requested"}
    return {"task":task, "package":pkg, "image":str(image), "install":event["id"], "rollback":rollback["id"],
            "record":save_event(folder,result)}


def finish(root, args):
    folder, scope = task_folder(root, args.task)
    require(args.note.strip() and len(args.note)<=2000, "supply a brief result or reason")
    review_index.inspect(args.note.encode())
    items = []
    for path in sorted((folder/"activity").glob("*.json")):
        raw = external_update.file_bytes(path,review_index.LIMIT)
        require(path.stem == digest(raw), "task activity checksum differs")
        event = json.loads(raw)
        require(event["task"] == args.task, "mixed task records")
        items.append({"action":event["action"],"step":event.get("step"),"review":event.get("review"),
                      "commit":event.get("commit"),"package":event.get("package",event.get("package_sha256")),
                      "sha256":path.stem,"record":str(path.relative_to(root))})
    require(args.outcome != "reviewed" or any(r["action"]=="accept" for r in items), "no accepted revision in task record")
    value = {"schema":"vla-task-close/1","task":args.task,"project":scope["project"],"base":scope["base_commit"],
             "outcome":args.outcome,"operator_note":args.note,"activity":items,
             "field_acceptance":"requires independently linked real run evidence"}
    raw = as_json(value)
    # Keep each closure, including later corrections. The work log points to content-addressed records.
    area = private_store(folder,"closures")
    dest = area/(digest(raw)+".json")
    try:
        with tempfile.NamedTemporaryFile(dir=area) as temp:
            temp.write(raw);temp.flush();os.fsync(temp.fileno());os.link(temp.name,dest)
    except FileExistsError:
        require(external_update.file_bytes(dest,review_index.LIMIT)==raw,"closure drift")
    log = root/"work-logs"/(args.task+".md")
    require(log.resolve(strict=True)==log,"linked work log")
    pointer = ("\n- "+args.outcome+" · ["+dest.stem[:12]+"](../"+dest.relative_to(root).as_posix()+")\n").encode()
    import fcntl
    with log.open("r+b") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        if pointer not in stream.read():
            stream.write(pointer)
            stream.flush()
            os.fsync(stream.fileno())
    return {"task":args.task,"record":str(dest),"work_log":str(log),"events":len(items)}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--management",type=Path,default=SCRIPT_DIR.parent)
    sub=parser.add_subparsers(dest="cmd",required=True)
    start_cmd=sub.add_parser("start")
    start_cmd.add_argument("project",choices=PROJECTS)
    start_cmd.add_argument("title")
    start_cmd.add_argument("--path",action="append",default=[],help="existing approved source path")
    start_cmd.add_argument("--new",action="append",default=[],help="explicit new path")
    start_cmd.add_argument("--task",help="reuse an existing unissued task log")
    start_cmd.add_argument("--include-source",action="store_true",help="include only explicitly selected, authorized source contents")
    build_cmd=sub.add_parser("release")
    build_cmd.add_argument("review")
    build_cmd.add_argument("--with-review",help="include a second accepted project with the same registered dependency locks")
    build_cmd.add_argument("--profile",type=Path,help="override the registered station delta with a reviewed release profile")
    build_cmd.add_argument("--lab",type=Path,required=True)
    incoming=sub.add_parser("receive",help="review a returned file for an issued task")
    incoming.add_argument("task")
    incoming.add_argument("delivery",type=Path)
    incoming.add_argument("--declared-base",help="author's full commit for a plain ZIP, source or patch")
    incoming.add_argument("--target")
    incoming.add_argument("--map",action="append",default=[])
    ok=sub.add_parser("approve",help="accept the named review and build locally")
    ok.add_argument("review")
    ok.add_argument("--with-review",help="another already accepted project review")
    ok.add_argument("--code-only",action="store_true",help="accept Git source without building a release")
    sim=sub.add_parser("trial",help="install, verify and roll back a newly allocated offline station image")
    sim.add_argument("review")
    sim.add_argument("--with-review")
    sim.add_argument("--prepare-run", choices=("console","left","right","dual","capture","pico","frame"),
                     help="prepare the full offline ticket set for a workflow before rollback")
    sim.add_argument("--enroll-single",help="reviewed enrollment digest, for its initial migration only")
    close=sub.add_parser("finish",help="attach the task result and observed receipts to its work log")
    close.add_argument("task")
    close.add_argument("--outcome",required=True,choices=("reviewed","blocked","cancelled"))
    close.add_argument("--note",required=True)
    args=parser.parse_args()
    root=args.management.resolve(strict=True)
    actions={"start":start,"receive":receive,"approve":approve,"release":release,"trial":trial,"finish":finish}
    result=actions[args.cmd](root,args)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,zipfile.BadZipFile) as error:
        sys.exit("ERROR: "+str(error))
