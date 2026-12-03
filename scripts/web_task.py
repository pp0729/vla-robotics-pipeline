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
    args=parser.parse_args()
    root=args.management.resolve(strict=True)
    result=start(root,args) if args.cmd=="start" else release(root,args)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,zipfile.BadZipFile) as error:
        sys.exit("ERROR: "+str(error))
