"""Review external source, Git patches and ZIP deliveries, then accept by immutable review ID."""
import argparse
import dataclasses
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

import review_index


BRANCHES = {
    "xr": "development/current-reviewed", "groot": "managed/ar5-training",
    "ti5": "managed/t140-configuration", "isaaclab": "dependency/pinned-isaaclab",
}
INTEGRATION = "refs/vla/integration"
LIMIT = 20 * 1024 * 1024
FILE_LIMIT = review_index.LIMIT
MAX_PATHS = 128
ZERO = "0" * 40
ENV = {"PATH": os.defpath, "HOME": "/nonexistent", "LC_ALL": "C", "GIT_CONFIG_GLOBAL": "/dev/null",
       "GIT_CONFIG_NOSYSTEM": "1", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_ATTR_NOSYSTEM": "1",
       "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
       "GIT_AUTHOR_NAME": "VLA Local Review", "GIT_COMMITTER_NAME": "VLA Local Review",
       "GIT_AUTHOR_EMAIL": "vla-review@localhost", "GIT_COMMITTER_EMAIL": "vla-review@localhost"}
BLOCKED = {".gitattributes", ".gitmodules", ".gitconfig", ".gitignore", ".lfsconfig",
           ".github", ".gitlab", ".gitlab-ci.yml", ".githooks", ".vscode", ".idea", ".hooks", ".hg", ".svn"}
SUFFIXES = {".py",".sh",".bash",".md",".txt",".json",".yaml",".yml",".toml",".cfg",".ini",
            ".cpp",".cc",".c",".h",".hpp",".cmake",".xml",".urdf",".js",".ts",".html",".css",".csv",".tsv"}
PATCH_SUFFIXES = {".diff", ".patch"}


class Rejected(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Rejected(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def file_bytes(path, limit):
    require(path.absolute().resolve(strict=True) == path.absolute(), "source file or parent is a symlink")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_size <= limit, "not a regular bounded file")
        data = f.read(limit + 1)
        require(len(data) == st.st_size, "input changed or exceeds limit")
        return data


def name_check(name):
    require(isinstance(name, str) and 0 < len(name.encode()) <= 384, "invalid or overlong path")
    review_index.checked_name(name)
    review_index.inspect(name.encode())
    parts = PurePosixPath(name).parts
    require(len(parts) <= 20 and all(len(part.encode()) <= 180 for part in parts), "path too deep/long")
    require(name == unicodedata.normalize("NFC", name) and ":" not in name and
            not any(part.casefold() in BLOCKED or part.startswith(".") for part in parts), "dot/config or ambiguous path")
    require(Path(name).suffix.lower() in SUFFIXES or parts[-1] in ("CMakeLists.txt","Makefile","LICENSE"),
            "not an admitted source, document, test or config example")


def validate_manifest(doc):
    require(isinstance(doc, dict) and set(doc) == {"schema","project","task","base_commit","changes"},
            "manifest keys: schema, project, task, base_commit, changes")
    require(doc["schema"] == "vla-update/1" and doc["project"] in BRANCHES, "unknown schema/project")
    require(isinstance(doc["task"], str) and re.fullmatch(r"TASK-[0-9]{8}-[0-9]{3,}", doc["task"]), "invalid task id")
    require(isinstance(doc["base_commit"], str) and re.fullmatch(r"[0-9a-f]{40}", doc["base_commit"]), "full base commit required")
    rows = doc["changes"]
    require(isinstance(rows,list) and 1 <= len(rows) <= MAX_PATHS, "invalid change count")
    seen = set()
    for r in rows:
        require(isinstance(r,dict) and {"path","before_sha256","after_sha256"} <= set(r)
                and not set(r) - {"path","before_sha256","after_sha256","mode"}, "invalid change keys")
        name_check(r["path"])
        key = r["path"].casefold()
        require(key not in seen, "duplicate target path")
        seen.add(key)
        for k in ("before_sha256","after_sha256"):
            require(r[k] is None or (isinstance(r[k],str) and re.fullmatch(r"[0-9a-f]{64}",r[k])),
                    "before/after SHA must be an actual digest or null")
        require(r["before_sha256"] is not None or r["after_sha256"] is not None, "empty change")
        require("mode" not in r or r["mode"] in ("100644","100755"), "unsupported mode")
        require(not any(str(p).casefold() in seen for p in PurePosixPath(key).parents), "overlapping tree paths")
    require(not any(str(parent) in seen for entry in seen for parent in PurePosixPath(entry).parents),
            "file/directory collision")
    return doc


def git(repo, *args, data=None, expected=(0,)):
    cmd = ["git","--no-optional-locks","-c","core.hooksPath=/dev/null","-c","core.fsmonitor=false",
           "-c","core.autocrlf=false","-c","core.attributesFile=/dev/null","-c","gc.auto=0",
           "-c","core.quotePath=false","-c","commit.gpgSign=false","-C",str(repo),*map(str,args)]
    ret = subprocess.run(cmd, input=data, env=ENV, capture_output=True)
    if ret.returncode not in expected:
        raise Rejected("Git operation refused: " + " ".join(str(x) for x in args[:2]) +
                       " (exit " + str(ret.returncode) + ")")
    return ret


def repository(management, project):
    management = Path(management).resolve(strict=True)
    require(project in BRANCHES, "unknown repository id")
    root = management / "managed-repos" / project
    require(root.resolve(strict=True) == root and (root/".git").is_dir() and not (root/".git").is_symlink(),
            "use an independent managed repository")
    require(Path(git(root,"rev-parse","--show-toplevel").stdout.decode().strip()) == root, "incorrect repository root")
    return root


def ref_value(repo, ref):
    result = git(repo, "rev-parse", "--verify", "--quiet", ref, expected=(0,1))
    return result.stdout.decode().strip() or None


def ancestor(repo, old, new):
    return git(repo,"merge-base","--is-ancestor",old,new,expected=(0,1)).returncode == 0


def source_head(management, project):
    root = repository(management, project)
    dev = "refs/heads/" + BRANCHES[project]
    dev_oid, integration = ref_value(root, dev), ref_value(root, INTEGRATION)
    require(dev_oid, "missing registered development ref " + dev)
    if not integration or ancestor(root,integration,dev_oid):
        base = dev_oid
    elif ancestor(root,dev_oid,integration):
        base = integration
    else:
        raise Rejected("diverged registered development and integration refs; review an explicit reconciliation")
    return {"project":project, "base_commit":base, "development_ref":dev, "development_commit":dev_oid,
            "integration_ref":INTEGRATION, "integration_commit":integration}


def archive_entries(raw):
    archive = zipfile.ZipFile(io.BytesIO(raw))
    entries = {}
    folded = set()
    infos = archive.infolist()
    require(0 < len(infos) <= MAX_PATHS*2+4, "invalid ZIP member count")
    total = 0
    for item in infos:
        name = item.filename
        require(item.orig_filename == name, "NUL in ZIP member")
        normalized = name.removesuffix("/")
        path = PurePosixPath(normalized)
        require(path.parts and str(path) == normalized and not path.is_absolute() and ".." not in path.parts and
                not any(ord(c)<32 or c in "\\:" for c in name) and len(name.encode()) <= 420 and
                all(len(part.encode()) <= 180 for part in path.parts), "unsafe ZIP member name")
        key = normalized.casefold()
        require(key not in folded, "duplicate ZIP member")
        folded.add(key)
        kind = stat.S_IFMT(item.external_attr >> 16)
        require(not item.flag_bits & 1 and item.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
                and kind in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG), "link/special/encrypted ZIP member")
        total += item.file_size
        require(total <= LIMIT and item.file_size <= (LIMIT if name == "update.patch" else FILE_LIMIT)
                and item.file_size <= max(4096,item.compress_size * 150), "ZIP expansion limit")
        if not item.is_dir():
            entries[name] = item
    return archive, entries


@dataclasses.dataclass
class Delivery:
    kind: str
    raw: bytes
    manifest_bytes: bytes
    source_commit: str | None = None
    zip_members: dict | None = None

    def derive(self):
        manifest = validate_manifest(parse(self.manifest_bytes))
        if self.kind == "scoped-zip":
            files = plain_zip_files(self.raw)
            require(isinstance(self.zip_members,dict) and set(files)==set(self.zip_members),
                    "original ZIP members differ from review")
            rows = {row["path"]:row for row in manifest["changes"]}
            payload = {}
            targets = set()
            for member, data in files.items():
                binding = self.zip_members[member]
                target = binding["path"]
                name_check(target)
                require(target.casefold() not in targets and sha(data)==binding["after_sha256"],
                        "ambiguous target or ZIP member SHA changed")
                targets.add(target.casefold())
                if binding["before_sha256"] != binding["after_sha256"]:
                    require(rows.get(target)==binding, "ZIP member differs from change manifest")
                    payload[target] = data
            require(set(rows)==set(payload), "ZIP changed targets differ from manifest")
            return manifest,None,payload
        if self.kind == "zip":
            ar, entries = archive_entries(self.raw)
            with ar:
                if "UPDATE.json" in entries:
                    require(ar.read(entries["UPDATE.json"]) == self.manifest_bytes, "sidecar and embedded manifest differ")
                payload = set(entries) - {"UPDATE.json"}
                if payload == {"update.patch"}:
                    return manifest, ar.read(entries["update.patch"]), {}
                wanted = {"files/"+r["path"] for r in manifest["changes"] if r["after_sha256"] is not None}
                require(payload == wanted, "ZIP payload differs from declared files; use files/<repo-relative-path>")
                return manifest,None,{n[6:]:ar.read(entries[n]) for n in sorted(payload)}
        if self.kind in ("patch","local"):
            return manifest,self.raw,{}
        require(self.kind=="file" and len(manifest["changes"])==1 and manifest["changes"][0]["after_sha256"] is not None,
                "single-source receipt must declare exactly one writable target")
        return manifest,None,{manifest["changes"][0]["path"]:self.raw}


def read_delivery(path, sidecar):
    path = path.absolute()
    ext = checked_input(path)
    kind = "zip" if ext==".zip" else ("patch" if ext in PATCH_SUFFIXES else "file")
    raw = file_bytes(path,LIMIT if kind!="file" else FILE_LIMIT)
    manifest = None
    if kind=="zip":
        ar,entries=archive_entries(raw)
        with ar:
            if "UPDATE.json" in entries:
                manifest = ar.read(entries["UPDATE.json"])
    implicit = Path(str(path)+".manifest.json")
    if sidecar or (manifest is None and implicit.is_file()):
        side = (sidecar or implicit).absolute()
        require(side.suffix.lower()==".json" and not any(review_index.DENIED_NAMES.search(n)
                or n.casefold() in {".aws",".codex",".ssh",".gnupg"} for n in side.parts), "excluded sidecar filename/path")
        other = file_bytes(side,FILE_LIMIT)
        require(manifest is None or manifest==other, "contradictory manifests")
        manifest=other
    require(manifest is not None, "no manifest; inspect the delivery and explicitly bind its repository, base and target preimages")
    return Delivery(kind,raw,manifest)


def scratch_repo(root, path):
    git(path,"init","--quiet","--template=")
    (path/".git/objects/info/alternates").write_text(str(root/".git/objects")+"\n")


def tree_item(repo, rev, path):
    line = git(repo,"--literal-pathspecs","ls-tree","-z",rev,"--",path).stdout
    if not line:
        return None,None
    meta, name=line.removesuffix(b"\0").split(b"\t",1)
    mode,kind,oid=meta.decode().split()
    require(name.decode()==path and kind=="blob" and mode in ("100644","100755"),"not a regular source: "+path)
    require(int(git(repo,"cat-file","-s",oid).stdout)<=FILE_LIMIT, "prior/post image too large: "+path)
    raw=git(repo,"cat-file","blob",oid).stdout
    review_index.inspect(raw)
    return mode,raw


def check_patch(raw, rows):
    review_index.inspect(raw)
    allowed={"diff --git a/"+r["path"]+" b/"+r["path"]:r for r in rows}
    encountered=set()
    current=None
    for line in raw.decode().splitlines():
        if line.startswith("diff --git "):
            require(line in allowed and line not in encountered,"patch path outside manifest or rename/copy")
            encountered.add(line)
            current=allowed[line]
            hunk=False
            markers=set()
        elif current is None:
            require(not line,"patch preamble unsupported; provide ordinary git diff")
        elif line.startswith("@@ "):
            require(markers=={"---","+++"}, "missing validated patch headers")
            hunk=True
        elif hunk:
            require(line.startswith((" ","+","-","\\ No newline at end of file")), "unexpected patch hunk syntax")
        elif line.startswith(("--- ","+++ ")):
            mark,val=line[:3],line[4:].rstrip("\t")
            before=mark=="---"
            prefix="a/" if before else "b/"
            expected="/dev/null" if current["before_sha256" if before else "after_sha256"] is None else prefix+current["path"]
            require(val==expected and mark not in markers,"patch header disagrees with declared target")
            markers.add(mark)
        else:
            require(re.fullmatch(r"(?:index [0-9a-f]+\.\.[0-9a-f]+(?: 100(?:644|755))?|(?:new file mode|deleted file mode|old mode|new mode) 100(?:644|755))",line),
                    "unsupported metadata in patch")
    require(encountered==set(allowed), "patch files differ from manifest")


def write_entry(repo,path,mode,raw):
    if raw is None:
        line="0 "+ZERO+"\t"+path
    else:
        review_index.inspect(raw)
        require(len(raw)<=FILE_LIMIT, "new image exceeds review limit")
        oid=git(repo,"hash-object","-w","--stdin",data=raw).stdout.decode().strip()
        line=mode+" "+oid+"\t"+path
    git(repo,"update-index","-z","--index-info",data=line.encode()+b"\0")


def render(repo, base, tree):
    return git(repo,"diff","--no-ext-diff","--no-textconv","--no-renames","--full-index",
               "--src-prefix=a/","--dst-prefix=b/",base,tree).stdout


def verify_worktree(root, rows):
    names=[r["path"] for r in rows]
    for name in names:
        entry=root/name
        if os.path.lexists(entry) and not git(root,"--literal-pathspecs","ls-files","-z","--",name).stdout:
            raise Rejected("target already exists as untracked or ignored working data: "+name)
    result=git(root,"--literal-pathspecs","status","--porcelain=v1","-z","--untracked-files=all","--",*names).stdout
    if result:
        paths=[line[3:].decode(errors="replace") for line in result.rstrip(b"\0").split(b"\0")]
        raise Rejected("target path has existing uncommitted or untracked work: "+", ".join(paths))


def assemble(management, delivery, scratch, *, check_head=True):
    doc,patch,payload=delivery.derive()
    root=repository(management,doc["project"])
    head=source_head(management,doc["project"])
    base=doc["base_commit"]
    rows=doc["changes"]
    all_inputs = list(delivery.zip_members.values()) if delivery.kind=="scoped-zip" else rows
    if check_head:
        if head["base_commit"]!=base:
            changed=[]
            for row in rows:
                _,data=tree_item(root,head["base_commit"],row["path"])
                if (sha(data) if data is not None else None)!=row["before_sha256"]:
                    changed.append(row["path"])
            raise Rejected(f"stale base {base}; current {head['base_commit']}; changed preimages: "+(", ".join(changed) or "none in declared paths; rebase and resubmit"))
        verify_worktree(root,all_inputs)
    scratch_repo(root,scratch)
    git(scratch,"read-tree",base)
    if delivery.kind=="scoped-zip":
        for binding in all_inputs:
            if binding["before_sha256"]==binding["after_sha256"]:
                _, old = tree_item(scratch,base,binding["path"])
                require(old is not None and sha(old)==binding["before_sha256"],
                        "unchanged ZIP context differs from baseline")
    for row in rows:
        path=row["path"]
        # Detect replacing a directory or placing a child under an existing regular file/link.
        for parent in PurePosixPath(path).parents:
            if str(parent)!=".":
                hit=git(scratch,"--literal-pathspecs","ls-tree",base,"--",str(parent)).stdout
                require(not hit or hit.startswith(b"040000 tree "),"non-directory ancestor: "+str(parent))
        mode,old=tree_item(scratch,base,path)
        require((sha(old) if old is not None else None)==row["before_sha256"],"base file SHA mismatch: "+path)
        if patch is None:
            new=payload.get(path)
            require((sha(new) if new is not None else None)==row["after_sha256"],"delivery file SHA mismatch: "+path)
            write_entry(scratch,path,row.get("mode",mode or "100644"),new)
    if patch is not None:
        check_patch(patch,rows)
        failed=git(scratch,"apply","--cached","--check","--whitespace=nowarn","-",data=patch,expected=(0,1,128))
        require(failed.returncode==0,"patch context conflict against locked baseline; claimed targets: "+", ".join(r["path"] for r in rows))
        git(scratch,"apply","--cached","--whitespace=nowarn","-",data=patch)
    tree=git(scratch,"write-tree").stdout.decode().strip()
    touched=git(scratch,"diff","--no-ext-diff","--no-textconv","--no-renames","--name-only","-z",base,tree).stdout
    require(set(touched.decode().strip("\0").split("\0"))=={r["path"] for r in rows},"empty, undeclared or ineffective file change")
    for row in rows:
        mode,raw=tree_item(scratch,tree,row["path"])
        oldmode,_=tree_item(scratch,base,row["path"])
        require((sha(raw) if raw is not None else None)==row["after_sha256"], "produced file SHA mismatch: "+row["path"])
        if raw is not None:
            require(mode==row.get("mode",oldmode or "100644"),"unexpected file mode: "+row["path"])
    difference=render(scratch,base,tree)
    # Both before and after blobs were screened; also screen the actual review output.
    review_index.inspect(difference)
    profile={"schema":"vla-review/1","project":doc["project"],"task":doc["task"],"parent":base,"tree":tree,
             "kind":delivery.kind,"delivery_sha256":sha(delivery.raw),"manifest_sha256":sha(delivery.manifest_bytes),
             "diff_sha256":sha(difference),"source_commit":delivery.source_commit,"changes":rows}
    if delivery.kind=="scoped-zip":
        profile["zip_members"]=delivery.zip_members
    if delivery.source_commit:
        require(git(scratch,"rev-parse",delivery.source_commit+"^{tree}").stdout.decode().strip()==tree,"local source tree differs")
    return head,profile,difference


def web_scope(management, profile):
    if profile["kind"] == "local":
        return None
    path = management/"local-audit"/"web-tasks"/profile["task"]/"SCOPE.json"
    if not path.exists():
        require(profile["kind"]!="scoped-zip","missing issued scope for ZIP binding")
        return None
    raw=file_bytes(path,FILE_LIMIT)
    scope=parse(raw)
    require(scope["schema"]=="vla-web-scope/1" and scope["task"]==profile["task"] and
            scope["project"]==profile["project"] and scope["base_commit"]==profile["parent"],"web task scope/project/base mismatch")
    inputs = profile["zip_members"].values() if profile["kind"]=="scoped-zip" else profile["changes"]
    require(all(r["path"] in scope["files"] and scope["files"][r["path"]]==r["before_sha256"]
                for r in inputs), "external package exceeds approved web task file scope")
    return sha(raw)


def audit_root(management):
    root=management/"local-audit"/"external-updates"
    require(root.resolve()==root, "linked private review root")
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    return root


def write_bytes(path, raw):
    with path.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())


def save_stale_comparison(management, delivery, root):
    """Attach an advisory comparison when the submitted historical base still exists locally."""
    manifest,_,_=delivery.derive()
    project=manifest["project"]
    head=source_head(management,project)
    base=manifest["base_commit"]
    if base==head["base_commit"]:
        return None
    repo=repository(management,project)
    if git(repo,"cat-file","-e",base+"^{commit}",expected=(0,1,128)).returncode:
        return None
    with tempfile.TemporaryDirectory(prefix="vla-conflict-view-") as td:
        _,profile,diff=assemble(management,delivery,Path(td),check_head=False)
    comparisons=[]
    for row in manifest["changes"]:
        mode,data=tree_item(repo,head["base_commit"],row["path"])
        today=sha(data) if data is not None else None
        comparisons.append({"path":row["path"],"submitted_preimage":row["before_sha256"],
                            "current_sha256":today,"current_mode":mode,"preimage_changed":today!=row["before_sha256"]})
    card={"schema":"vla-stale-review/1","project":project,"task":manifest["task"],"submitted_base":base,
          "current_base":head["base_commit"],"delivery_sha256":profile["delivery_sha256"],
          "historical_diff_sha256":sha(diff),"comparison":comparisons}
    identifier=sha(canonical(card))
    out=root/"conflicts"
    require(out.resolve()==out,"linked conflict audit root")
    out.mkdir(mode=0o700,exist_ok=True)
    dest=out/identifier
    with tempfile.TemporaryDirectory(dir=out,prefix=".pending-") as td:
        temp=Path(td)/"card"
        temp.mkdir()
        write_bytes(temp/"CONFLICT.json",canonical(card))
        write_bytes(temp/"PROPOSED-ON-SUBMITTED-BASE.patch",diff)
        if not dest.exists():
            try:
                temp.rename(dest)
            except OSError:
                require(dest.is_dir(),"concurrent conflict publication")
    return dest


def save_review(management, delivery):
    root=audit_root(management)
    with tempfile.TemporaryDirectory(prefix="vla-update-review-") as temp:
        try:
            head,profile,difference=assemble(management,delivery,Path(temp))
        except Rejected as exc:
            if str(exc).startswith("stale base "):
                comparison=save_stale_comparison(management,delivery,root)
                if comparison:
                    raise Rejected(str(exc)+"; comparison: "+str(comparison)) from None
            raise
    profile["web_scope_sha256"]=web_scope(management,profile)
    review_id=sha(canonical(profile))
    target=root/review_id
    with tempfile.TemporaryDirectory(dir=root,prefix=".review-") as td:
        out=Path(td)/"output"
        out.mkdir()
        for name, raw in {"DELIVERY":delivery.raw,"UPDATE.json":delivery.manifest_bytes,
                          "REVIEW.json":canonical(profile),"REVIEW.patch":difference}.items():
            write_bytes(out/name,raw)
        if target.exists():
            require(target.resolve()==target and all(file_bytes(target/n,max(LIMIT*3, s.stat().st_size))==s.read_bytes()
                    for s in out.iterdir() for n in [s.name]), "review directory changed")
        else:
            try:
                out.rename(target)
            except OSError:
                require(target.is_dir() and file_bytes(target/"REVIEW.json",FILE_LIMIT)==canonical(profile),
                        "concurrent review collision")
    return {"review_sha256":review_id,"project":head["project"],"base_commit":head["base_commit"],
            "result_tree":profile["tree"],"report_directory":str(target),"diff":str(target/"REVIEW.patch")}


def local_delivery(management, project, task, commit):
    require(re.fullmatch(r"[0-9a-f]{40}",commit),"provide full local commit")
    root=repository(management,project)
    base=source_head(management,project)["base_commit"]
    require(git(root,"rev-list","--parents","-1",commit).stdout.decode().split()==[commit,base],
            "Codex commit must have exactly the current official base as its single parent")
    names=git(root,"diff","--no-renames","--name-only","-z",base,commit).stdout.decode().rstrip("\0").split("\0")
    require(1<=len(names)<=MAX_PATHS,"invalid local change count")
    rows=[]
    for path in names:
        name_check(path)
        mode1,old=tree_item(root,base,path)
        mode2,new=tree_item(root,commit,path)
        row={"path":path,"before_sha256":sha(old) if old is not None else None,
             "after_sha256":sha(new) if new is not None else None}
        if mode2 and mode2 != (mode1 or "100644"):
            row["mode"]=mode2
        rows.append(row)
    manifest={"schema":"vla-update/1","task":task,"project":project,"base_commit":base,"changes":rows}
    return Delivery("local",render(root,base,commit),canonical(manifest),commit)


def receipt_dir(management, review_id):
    require(re.fullmatch(r"[0-9a-f]{64}",review_id), "invalid review ID")
    folder=audit_root(management)/review_id
    require(folder.is_dir() and folder.resolve()==folder, "missing review directory")
    return folder


def accept(management, review_id, approval):
    require(approval==review_id,"manual approval must name the exact reviewed digest")
    folder=receipt_dir(management,review_id)
    profile=parse(file_bytes(folder/"REVIEW.json",FILE_LIMIT))
    require(sha(canonical(profile))==review_id,"review data changed")
    delivery=Delivery(profile["kind"],file_bytes(folder/"DELIVERY",LIMIT),
                      file_bytes(folder/"UPDATE.json",FILE_LIMIT),profile["source_commit"],profile.get("zip_members"))
    require(sha(delivery.raw)==profile["delivery_sha256"] and sha(delivery.manifest_bytes)==profile["manifest_sha256"]
            and sha(file_bytes(folder/"REVIEW.patch",LIMIT*3))==profile["diff_sha256"],"reviewed artifacts changed")
    require(web_scope(management,profile)==profile["web_scope_sha256"],"web scope changed since review")
    root=repository(management,profile["project"])
    ref="refs/heads/review/"+profile["task"]
    lock=os.open(folder,os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX)
        previous=folder/"ACCEPTED.json"
        pending=folder/"ACCEPTING.json"
        for path in (previous,pending):
            if path.exists():
                saved=parse(file_bytes(path,FILE_LIMIT))
                target=ref_value(root,ref)
                if target == saved["commit"]:
                    parents=git(root,"rev-list","--parents","-1",target).stdout.decode().split()
                    require(saved["review_sha256"]==review_id and saved["parent"]==profile["parent"]
                            and saved["tree"]==profile["tree"] and parents==[target,profile["parent"]]
                            and git(root,"rev-parse",target+"^{tree}").stdout.decode().strip()==profile["tree"],
                            "accepted receipt and Git object disagree")
                    if path==pending:
                        os.replace(pending,previous)
                    return saved
                require(path!=previous, "registered review branch changed")
        require(ref_value(root,ref) is None,"task already accepted from a different review")
        with tempfile.TemporaryDirectory(prefix="vla-update-accept-") as td:
            scratch=Path(td)
            head,fresh,diff=assemble(management,delivery,scratch)
            fresh["web_scope_sha256"]=web_scope(management,fresh)
            require(fresh==profile and sha(diff)==profile["diff_sha256"],"new review required")
            base=head["base_commit"]
            if delivery.source_commit:
                commit=delivery.source_commit
            else:
                message=f"{profile['task']} reviewed external update\n\nVLA-Review: {review_id}\n"
                commit=git(scratch,"commit-tree",profile["tree"],"-p",base,data=message.encode()).stdout.decode().strip()
                pack=git(scratch,"pack-objects","--stdout","--revs",data=f"{commit}\n^{base}\n".encode()).stdout
                git(root,"index-pack","--stdin","--fix-thin",data=pack)
            require(git(root,"rev-parse",commit+"^{tree}").stdout.decode().strip()==profile["tree"],"accepted object mismatch")
            saved={"schema":"vla-accepted/1","task":profile["task"],"project":profile["project"],"commit":commit,
                   "parent":base,"tree":profile["tree"],"changes":profile["changes"],"review_sha256":review_id,
                   "integration_ref":INTEGRATION,"review_ref":ref,"delivery_sha256":profile["delivery_sha256"]}
            tmp=folder/(".pending-"+os.urandom(8).hex())
            write_bytes(tmp,canonical(saved))
            os.replace(tmp,pending)
            inputs = list(profile["zip_members"].values()) if profile["kind"]=="scoped-zip" else profile["changes"]
            verify_worktree(root,inputs)
            require(web_scope(management,profile)==profile["web_scope_sha256"],"web scope changed during approval")
            transaction=(f"start\nverify {head['development_ref']} {head['development_commit']}\n"
                         f"create {ref} {commit}\nupdate {INTEGRATION} {commit} {head['integration_commit'] or ZERO}\n"
                         "prepare\ncommit\n")
            git(root,"update-ref","-m","approved "+profile["task"],"--stdin",data=transaction.encode())
            os.replace(pending,previous)
            return saved
    finally:
        os.close(lock)


def checked_input(path, *, allow_zip=True):
    path = path.absolute()
    validate_dirs = {".aws", ".codex", ".ssh", ".gnupg", ".agents"}
    require(not any(review_index.DENIED_NAMES.search(n) or n.casefold() in validate_dirs for n in path.parts[:-1]),
            "excluded incoming directory")
    ext = path.suffix.lower()
    require(not re.search(r"(?:credentials?|(?:access|session|refresh)[_-]?tokens?|^tokens?(?:[._-]|$)|private[-_]?key|recovery[-_]?codes|^auth(?:[._-]|$))",path.name,re.I),
            "excluded incoming filename")
    review_index.inspect(path.name.encode())
    if ext==".zip":
        require(allow_zip,"bind accepts a single source or unified patch; explicitly map ZIP members")
    elif ext in PATCH_SUFFIXES:
        require(not review_index.DENIED_NAMES.search(path.name), "excluded patch name")
    else:
        name_check(path.name)
    return ext


def issued_scope(management, task, declared_base):
    require(re.fullmatch(r"TASK-[0-9]{8}-[0-9]{3,}",task),"invalid task id")
    scope_path=management/"local-audit"/"web-tasks"/task/"SCOPE.json"
    require(scope_path.is_file(),"no issued scope for this web task")
    scope=parse(file_bytes(scope_path,FILE_LIMIT))
    require(scope["schema"]=="vla-web-scope/1" and scope["task"]==task and isinstance(scope["files"],dict),
            "invalid web scope")
    project=scope["project"]
    head=source_head(management,project)
    base=scope["base_commit"]
    require(re.fullmatch(r"[0-9a-f]{40}",declared_base) and declared_base==base,
            "declared conversation base differs from issued scope; do not guess a baseline")
    require(base==head["base_commit"],"issued scope is stale; issue a new scope against current source")
    return scope


def bind_delivery(management, task, path, declared_base, target=None):
    scope=issued_scope(management,task,declared_base)
    base,project,allowed=scope["base_commit"],scope["project"],scope["files"]
    ext=checked_input(path,allow_zip=False)
    patch=ext in PATCH_SUFFIXES
    raw=file_bytes(path.absolute(),LIMIT if patch else FILE_LIMIT)
    review_index.inspect(raw)
    if patch:
        require(target is None, "patch carries target paths; omit --target")
        headers={"diff --git a/"+p+" b/"+p:p for p in allowed}
        blocks={}
        current=None
        for line in raw.decode().splitlines():
            if line.startswith("diff --git "):
                require(line in headers, "patch path outside issued scope")
                current=headers[line]
                require(current not in blocks,"duplicate path in patch")
                blocks[current]=[]
            elif current is not None:
                blocks[current].append(line)
        require(blocks and len(blocks)<=MAX_PATHS,"missing scoped Git diff file headers")
        targets=list(blocks)
    else:
        if target is None:
            choices=[p for p in allowed if Path(p).name==path.name]
            if len(choices)==1:
                target=choices[0]
            elif len(allowed)==1:
                target=next(iter(allowed))
        require(target in allowed, "set --target to one exact path in the issued scope")
        targets=[target]
    root=repository(management,project)
    rows=[]
    with tempfile.TemporaryDirectory(prefix="vla-bind-") as td:
        scratch=Path(td)
        scratch_repo(root,scratch)
        git(scratch,"read-tree",base)
        prior_modes={}
        for name in targets:
            name_check(name)
            mode,old=tree_item(scratch,base,name)
            before=sha(old) if old is not None else None
            require(before==allowed[name],"scope preimage differs from locked Git object: "+name)
            prior_modes[name]=mode
            deleted=patch and ("+++ /dev/null" in blocks[name] or any(
                    line.startswith("deleted file mode ") for line in blocks[name]))
            rows.append({"path":name,"before_sha256":before,"after_sha256":None if deleted else sha(raw)})
        if patch:
            check_patch(raw,rows)
            ok=git(scratch,"apply","--cached","--check","--whitespace=nowarn","-",data=raw,expected=(0,1,128))
            require(ok.returncode==0, "patch context conflict against issued scope baseline")
            git(scratch,"apply","--cached","--whitespace=nowarn","-",data=raw)
            tree=git(scratch,"write-tree").stdout.decode().strip()
            for row in rows:
                mode,after=tree_item(scratch,tree,row["path"])
                row["after_sha256"]=sha(after) if after is not None else None
                if mode is not None and mode!=(prior_modes[row["path"]] or "100644"):
                    row["mode"]=mode
    doc={"schema":"vla-update/1","task":task,"project":project,"base_commit":base,"changes":rows}
    return Delivery("patch" if patch else "file",raw,canonical(validate_manifest(doc)))


def plain_zip_files(raw, *, names_only=False):
    archive,entries=archive_entries(raw)
    with archive:
        require(0<len(entries)<=MAX_PATHS, "invalid source ZIP file count")
        require(all(PurePosixPath(name).name.casefold()!="update.json" for name in entries),
                "embedded UPDATE.json requires manifest review")
        containers=set()
        for name in entries:
            name_check(name)
            containers.update(str(p) for p in PurePosixPath(name).parents if str(p)!=".")
        require(not ({name.casefold() for name in entries} & {p.casefold() for p in containers}),
                "file/directory collision in ZIP")
        require(len({p.casefold() for p in containers})==len(containers),"ambiguous ZIP directory spelling")
        for item in archive.infolist():
            if item.is_dir():
                require(item.file_size==0 and item.filename[:-1] in containers,
                        "unmapped or nonempty ZIP directory entry")
            review_index.inspect(item.comment)
        review_index.inspect(archive.comment)
        if names_only:
            return sorted(entries)
        files={}
        for name,item in entries.items():
            data=archive.read(item)
            review_index.inspect(data)
            files[name]=data
        return files


def zip_targets(names, arguments, allowed):
    explicit={}
    for argument in arguments:
        member,sep,target=argument.partition("=")
        require(sep and member in names and target in allowed and member not in explicit,
                "invalid, repeated or outside-scope --map; use member=repository/path")
        explicit[member]=target
    split=[name.partition("/") for name in names]
    wrapper=all(slash for _,slash,_ in split) and len({first for first,_,_ in split})==1
    mapped={}
    for name in names:
        if name in explicit:
            target=explicit[name]
        else:
            candidates={name}
            if wrapper:
                candidates.add(name.partition("/")[2])
            matches=candidates.intersection(allowed)
            require(len(matches)==1, "unmapped or ambiguous ZIP member; specify an in-scope --map for "+name)
            target=matches.pop()
        name_check(target)
        mapped[name]=target
    require(len({p.casefold() for p in mapped.values()})==len(mapped),
            "multiple ZIP members mapped to the same target")
    return mapped


def bind_zip(management, task, path, declared_base, arguments):
    scope=issued_scope(management,task,declared_base)
    require(checked_input(path)==".zip","bind-zip needs an ordinary source ZIP")
    require(not os.path.lexists(str(path)+".manifest.json"),
            "adjacent manifest exists; use manifest review")
    raw=file_bytes(path.absolute(),LIMIT)
    names=plain_zip_files(raw,names_only=True)
    targets=zip_targets(names,arguments,scope["files"])
    root=repository(management,scope["project"])
    files=plain_zip_files(raw)
    bindings={}
    for name in names:
        target=targets[name]
        _,old=tree_item(root,declared_base,target)
        before=sha(old) if old is not None else None
        require(before==scope["files"][target], "scope preimage differs from locked Git object: "+target)
        bindings[name]={"path":target,"before_sha256":before,"after_sha256":sha(files[name])}
    changes=sorted((r for r in bindings.values() if r["before_sha256"]!=r["after_sha256"]),
                   key=lambda r:r["path"])
    require(changes,"source ZIP contains no effective changes")
    doc={"schema":"vla-update/1","task":task,"project":scope["project"],"base_commit":declared_base,"changes":changes}
    return Delivery("scoped-zip",raw,canonical(validate_manifest(doc)),zip_members=bindings)


def remember_name(result, path):
    name=path.name
    require(len(name.encode())<=255 and all(ord(c)>=32 for c in name),"invalid source basename")
    orig=Path(result["report_directory"])/"origins"
    require(orig.resolve()==orig,"linked origin index")
    orig.mkdir(mode=0o700,exist_ok=True)
    note=canonical({"basename":name,"review_sha256":result["review_sha256"]})
    dst=orig/(sha(note)+".json")
    if not dst.exists():
        try:
            write_bytes(dst,note)
        except FileExistsError:
            pass
    return result


def project_hints(management, members):
    """Match package path suffixes against registered commit trees without reading blobs."""
    hints={}
    candidates=set()
    prefixes={"scripts","src","source","gr00t","configs","tests","examples","managed-panel","docs"}
    for name in members:
        parts=PurePosixPath(name).parts
        for i,part in enumerate(parts[:-1]):
            if part in prefixes:
                path="/".join(parts[i:])
                try:
                    name_check(path)
                except ValueError:
                    continue
                candidates.add(path)
                break
    if not candidates:
        return hints
    for key in BRANCHES:
        try:
            repo=repository(management,key)
            rev=source_head(management,key)["base_commit"]
        except (OSError,ValueError):
            continue
        data=git(repo,"--literal-pathspecs","ls-tree","--name-only","-z",rev,"--",*sorted(candidates)).stdout
        matches=sorted(set(data.decode().rstrip("\0").split("\0")) & candidates)
        if matches:
            hints[key]=matches
    return hints


def inspect_delivery(path,management):
    ext=checked_input(path)
    if ext==".zip":
        require(not any(review_index.DENIED_NAMES.search(n) or n.casefold() in {".aws",".codex",".ssh",".gnupg"}
                        for n in path.absolute().parts[:-1]),"excluded incoming directory")
        require(not re.search(r"(?:credentials?|tokens?|private[-_]?key|recovery[-_]?codes)",path.stem,re.I),
                "excluded incoming ZIP name")
        raw=file_bytes(path.absolute(),LIMIT)
        ar,entries=archive_entries(raw)
        with ar:
            embedded="UPDATE.json" in entries
            result={"delivery_sha256":sha(raw),"members":sorted(entries),
                    "status":"explicit-binding-required" if not embedded else "manifest-present"}
            result["path_matches_only"]=project_hints(management,entries)
            if embedded:
                doc=validate_manifest(parse(ar.read(entries["UPDATE.json"])))
                result.update(project=doc["project"],base_commit=doc["base_commit"],task=doc["task"])
            return result
    require(ext in PATCH_SUFFIXES or ext in SUFFIXES, "unsupported file format")
    parts=path.absolute().parts
    require(not any(review_index.DENIED_NAMES.search(n) or n.casefold() in {".aws",".codex",".ssh",".gnupg"}
                    for n in parts), "excluded incoming path")
    if ext not in PATCH_SUFFIXES:
        name_check(path.name)
    raw=file_bytes(path.absolute(),LIMIT if ext in PATCH_SUFFIXES else FILE_LIMIT)
    review_index.inspect(raw)
    return {"delivery_sha256":sha(raw),"name":path.name,"status":"explicit-sidecar-required"}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--management",type=Path,default=Path(__file__).resolve().parents[1])
    subs=parser.add_subparsers(dest="command",required=True)
    for op in ("inspect","review"):
        cmd=subs.add_parser(op)
        cmd.add_argument("delivery",type=Path)
        if op=="review":
            cmd.add_argument("--manifest",type=Path)
    cmd=subs.add_parser("head")
    cmd.add_argument("project",choices=BRANCHES)
    cmd=subs.add_parser("bind")
    cmd.add_argument("task")
    cmd.add_argument("delivery",type=Path)
    cmd.add_argument("--target")
    cmd.add_argument("--declared-base",required=True,help="full base ID stated by the supplier")
    cmd=subs.add_parser("bind-zip",help="bind every member of an ordinary source ZIP to an issued web task")
    cmd.add_argument("task")
    cmd.add_argument("delivery",type=Path)
    cmd.add_argument("--declared-base",required=True,help="full base ID stated by the supplier")
    cmd.add_argument("--map",action="append",default=[],metavar="MEMBER=TARGET",
                     help="explicit source member to repository path; repeat for ambiguous or renamed members")
    cmd=subs.add_parser("review-local")
    cmd.add_argument("project",choices=BRANCHES)
    cmd.add_argument("task")
    cmd.add_argument("commit")
    cmd=subs.add_parser("accept")
    cmd.add_argument("review_sha256")
    cmd.add_argument("--approve",required=True)
    args=parser.parse_args()
    root=args.management.resolve(strict=True)
    if args.command=="inspect":
        result=inspect_delivery(args.delivery,root)
    elif args.command=="review":
        result=remember_name(save_review(root,read_delivery(args.delivery,args.manifest)),args.delivery)
    elif args.command=="bind":
        result=remember_name(save_review(root,bind_delivery(root,args.task,args.delivery,args.declared_base,args.target)),args.delivery)
    elif args.command=="bind-zip":
        delivery=bind_zip(root,args.task,args.delivery,args.declared_base,args.map)
        result=remember_name(save_review(root,delivery),args.delivery)
    elif args.command=="review-local":
        result=save_review(root,local_delivery(root,args.project,args.task,args.commit))
    elif args.command=="head":
        result=source_head(root,args.project)
    else:
        result=accept(root,args.review_sha256,args.approve)
    print(canonical(result).decode().strip())


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,zipfile.BadZipFile,RuntimeError) as exc:
        # Sensitive content, original Git stderr, and rejected source lines are never printed.
        print("REJECT "+(str(exc) if isinstance(exc,Rejected) else type(exc).__name__+
                         (": "+str(exc) if type(exc)==ValueError else "")),file=sys.stderr)
        sys.exit(1)
