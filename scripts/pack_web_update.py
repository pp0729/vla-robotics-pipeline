"""Create a standard update ZIP in the web workspace from an issued scope and finished files."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import unicodedata
import zipfile


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


PACKAGE_LIMIT = 20 * 1024 * 1024
FILE_LIMIT = 1024 * 1024


def validate_scope_paths(paths):
    paths = list(paths)
    if not 1 <= len(paths) <= 128:
        raise ValueError("scope must contain 1 to 128 paths")
    seen = set()
    for name in paths:
        if not isinstance(name, str) or len(name.encode()) > 384:
            raise ValueError("invalid scope path length")
        rel = PurePosixPath(name)
        if (not rel.parts or rel.is_absolute() or str(rel) != name or ".." in rel.parts
                or any(ord(c)<32 or c in "\\:" for c in name) or len(rel.parts)>20
                or any(len(part.encode())>180 or part.startswith(".") for part in rel.parts)
                or unicodedata.normalize("NFC",name)!=name):
            raise ValueError("invalid source path in scope")
        key = name.casefold()
        if key in seen:
            raise ValueError("duplicate or case-colliding scope paths")
        seen.add(key)
    if any(str(parent) in seen for name in seen for parent in PurePosixPath(name).parents):
        raise ValueError("file and parent directory collide in scope")


def assemble(scope_file, result_root, output, deletions):
    scope = json.loads(scope_file.read_bytes())
    if scope["schema"] != "vla-web-scope/1" or not re.fullmatch("[a-f0-9]{40}", scope["base_commit"]):
        raise ValueError("invalid task scope")
    validate_scope_paths(scope["files"])
    if any(v is not None and (not isinstance(v,str) or not re.fullmatch("[0-9a-f]{64}",v)) for v in scope["files"].values()):
        raise ValueError("invalid scope preimage SHA")
    root = result_root.resolve(strict=True)
    if not root.is_dir() or output.resolve().is_relative_to(root):
        raise ValueError("place the ZIP outside result/")
    found = {}
    total = 0
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if path.is_symlink() or (not path.is_dir() and not path.is_file()):
            raise ValueError("links or special files are not accepted")
        if path.is_dir():
            continue
        if name not in scope["files"] or path.stat().st_size > FILE_LIMIT:
            raise ValueError("file outside issued scope or size limit: " + name)
        raw = path.read_bytes()
        total += len(raw) if scope["files"][name] != sha(raw) else 0
        if len(raw) > FILE_LIMIT or total > PACKAGE_LIMIT:
            raise ValueError("changed source bytes exceed the importer size limit")
        raw.decode("utf-8")
        if b"\0" in raw:
            raise ValueError("binary file")
        found[name] = raw
    deleted = set(deletions)
    if len(deleted) != len(deletions) or deleted & found.keys():
        raise ValueError("duplicate deletion or replacement")
    changes = []
    members = {}
    for name in sorted(deleted | found.keys()):
        rel = PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts or str(rel) != name or "\\" in name:
            raise ValueError("invalid path")
        before = scope["files"][name]
        after = None if name in deleted else sha(found[name])
        if name in deleted and before is None:
            raise ValueError("cannot delete an absent file")
        if before == after:
            continue
        changes.append({"path":name, "before_sha256":before, "after_sha256":after})
        if after is not None:
            members["files/" + name] = found[name]
    if not changes:
        raise ValueError("no changes")
    manifest = {k:scope[k] for k in ("project", "task", "base_commit")}
    manifest.update(schema="vla-update/1", changes=changes)
    members["UPDATE.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    if not output.parent.is_dir() or output.parent.resolve(strict=True) != output.parent.absolute():
        raise ValueError("choose an existing real output directory")
    if output.is_symlink() or output.exists():
        raise FileExistsError("output already exists")
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with zipfile.ZipFile(temp, "w") as archive:
            for name, raw in sorted(members.items()):
                info = zipfile.ZipInfo(name, (1980,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, raw)
        if temp.stat().st_size > PACKAGE_LIMIT:
            raise ValueError("complete ZIP exceeds the 20 MiB importer limit")
        with temp.open("rb") as completed:
            os.fsync(completed.fileno())
        os.link(temp, output)
    finally:
        temp.unlink(missing_ok=True)
    print(json.dumps({"file":output.name, "sha256":sha(output.read_bytes()), "changed_paths":len(changes)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", type=Path)
    parser.add_argument("result", type=Path, help="only completed replacement files, with target-relative paths")
    parser.add_argument("output", type=Path)
    parser.add_argument("--delete", action="append", default=[], metavar="PATH")
    args = parser.parse_args()
    try:
        assemble(args.scope, args.result, args.output, args.delete)
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit("ERROR: " + str(error))
