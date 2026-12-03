"""Bind registered legacy entrypoints to management Git, installed XR Git and observed process modules."""
import json
import os
from pathlib import Path
import stat

import release_lab as release

LOCK = "docs/STATION_ROUTE_LOCK.json"
PATHS = Path("local-audit/final-acceptance/station/route-paths.json")


def registered_paths(management):
    commit = release.git(management,"rev-parse","HEAD").decode().strip()
    # Match the executable helpers as well as the route data to this management version.
    # Read these Git blobs, never the contents of accounts or environment variables.
    import sys
    for name in ("station_routes", "station_delivery", "release_lab", "run_provenance"):
        file = release.ordinary(management/"scripts"/(name+".py"))
        mod = sys.modules.get(name)
        if mod:
            release.require(Path(mod.__file__).resolve(strict=True)==file,"unexpected management import: " + name)
        expected = release.git(management,"cat-file","blob",commit+":scripts/"+name+".py")
        release.require(release.file_sha(file)==release.digest(expected),"management helper differs from Git: "+name)
    lock_bytes = release.git(management,"cat-file","blob",commit+":"+LOCK)
    lock = json.loads(lock_bytes)
    release.require(lock["schema"]=="vla-route-lock/1", "unknown station route schema")
    mapping = release.ordinary(management/PATHS).read_bytes()
    release.require(release.digest(mapping)==lock["private_map_sha256"], "route path map does not match management Git")
    paths = json.loads(mapping)
    release.require(set(paths)==set(lock["rows"]), "incomplete route path map")
    return commit, lock, lock_bytes, paths


def seed_restore_routes(management, image):
    """Explicitly copy only route-locked baseline bytes into a new private restore image."""
    import shutil
    from station_delivery import RESTORE
    _, lock, _, paths = registered_paths(management)
    for key, name in paths.items():
        rel = release.relative(name)
        row = lock["rows"][key]
        target = image / rel
        if os.path.lexists(target):
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        release.require(target.parent.resolve(strict=True)==target.parent,"linked restore target")
        for source in (management / RESTORE / rel, Path("/") / rel):
            if not os.path.lexists(source) or source.parent.resolve(strict=True)!=source.parent:
                continue
            if row["kind"]=="link":
                if source.is_symlink() and release.digest(os.fsencode(os.readlink(source)))==row["sha256"]:
                    target.symlink_to(os.readlink(source))
                    break
            elif source.is_file() and not source.is_symlink() and release.file_sha(release.ordinary(source))==row["sha256"]:
                shutil.copy2(source,target)
                target.chmod(row["mode"])
                break
        else:
            raise ValueError("registered baseline is unavailable for image: " + key)


def inspect(management, root, state, role=None):
    from station_delivery import git_file
    commit, lock, lock_bytes, paths = registered_paths(management)
    aliases = lock["roles"].get(role) if role else None
    release.require(role is None or aliases, "unregistered process role")
    keys = sorted(set(aliases.values()) if aliases else paths.keys())
    observed = {}
    for key in keys:
        row, rel = lock["rows"][key], release.relative(paths[key])
        target = root / rel
        release.require(target.parent.resolve(strict=True)==target.parent, "linked route parent: " + key)
        mode = stat.S_IMODE(target.lstat().st_mode)
        if row["kind"]=="link":
            release.require(target.is_symlink(),"expected route symlink: " + key)
            actual = release.digest(os.fsencode(os.readlink(target)))
        else:
            actual = release.file_sha(release.ordinary(target))
        chosen = state["paths"].get(str(rel))
        expected = chosen if chosen else row
        release.require(actual == expected["sha256"] and mode == expected["mode"], "route bytes or mode differ: " + key)
        attested_git = None
        if row.get("xr_path") and (row["matches_initial_git"] or chosen):
            git = git_file(management/"managed-repos/xr",state["commits"]["xr"],row["xr_path"])
            # A rollback may restore bytes excluded from the original Git tree.
            if git:
                release.require(git["sha256"] == actual and git["executable"] == bool(mode & 0o111),
                                "route differs from active XR source: " + key)
                attested_git = state["commits"]["xr"]
            else:
                release.require(not row["matches_initial_git"] and actual==row["sha256"],"missing registered XR source")
        observed[key] = {"sha256":actual,"mode":mode,"kind":row["kind"],"class":row["class"],"xr_commit":attested_git}
    return {"management_commit":commit,"route_lock_sha256":release.digest(lock_bytes),"route_count":len(keys),
            "scope":"disk and Git identities","observed":observed}, {
                name:{"path":paths[key],"sha256":observed[key]["sha256"]} for name,key in (aliases or {}).items()}


def attest_before_io(role):
    """Candidate entrypoint hook. The station operator supplies a new private run directory and tickets."""
    from station_delivery import attest_ticket

    directory = Path(os.environ["VLA_RUN_DIRECTORY"])
    release.require(directory.is_absolute() and directory.resolve(strict=True)==directory
                    and directory.stat().st_uid==os.getuid() and stat.S_IMODE(directory.stat().st_mode)==0o700,
                    "missing or unsafe registered run directory")
    release.require(role.isascii() and all(c.isalnum() or c=="-" for c in role), "invalid station role")
    ticket = release.read_json(release.ordinary(directory/(role+".ticket.json")))
    release.require(ticket["registered_route"]==role and ticket["role"]==role and ticket["run_id"]==directory.name,
                    "route and run ticket differ")
    # The helper's installed path, not a string delivered by the task/attachment, selects management.
    return attest_ticket(Path(__file__).resolve().parents[1],ticket,directory)
