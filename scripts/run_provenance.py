"""Collect a child process's loaded module origins against an immutable launch contract.

Call after imports and before producing samples. A supervisor must already have
validated the package, receipt, external dependencies and immutable version slot.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
from datetime import datetime, timezone


def attest_modules(slot, package_sha, receipt_id, run_id, role, expected, *, input_digests=None):
    """expected maps import names to {path: slot-relative path, sha256: file digest}."""
    root = Path(slot).absolute()
    if root.resolve(strict=True) != root or not root.is_dir() or not re.fullmatch("[0-9a-f]{64}", package_sha):
        raise ValueError("invalid version slot or package")
    if not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", item) for item in (receipt_id, run_id, role)):
        raise ValueError("invalid receipt, run or child role")
    if not expected:
        raise ValueError("declare at least one required module")
    observed = {}
    for name, row in sorted(expected.items()):
        rel = PurePosixPath(row["path"])
        if not rel.parts or rel.is_absolute() or ".." in rel.parts or not re.fullmatch("[0-9a-f]{64}", row["sha256"]):
            raise ValueError("invalid module contract")
        module = sys.modules.get(name)
        origin = getattr(module, "__file__", None)
        if not origin or not Path(origin).is_absolute() or Path(origin).resolve(strict=True) != root / rel:
            raise ValueError("unexpected loaded module origin: " + name)
        with (root / rel).open("rb") as stream:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            actual = digest.hexdigest()
        if actual != row["sha256"]:
            raise ValueError("loaded module's file differs: " + name)
        observed[name] = {"origin": str(root / rel), "sha256": actual}
    inputs = dict(input_digests or {})
    if not all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", k) and re.fullmatch("[0-9a-f]{64}", v) for k,v in inputs.items()):
        raise ValueError("input identity must use a label and a SHA-256")
    return {"schema":"vla-process-origin/1","measurement":"module-origin-and-file-at-observation","at_utc":datetime.now(timezone.utc).isoformat(),
            "run_id":run_id,"role":role,"pid":os.getpid(),"package":package_sha,"installation_receipt":receipt_id,
            "slot":str(root),"interpreter":sys.executable,"modules":observed,"input_digests":inputs}


def save_attestation(run_directory, report):
    """Keep one receipt per process and role in the run's existing local directory."""
    out = Path(run_directory).absolute()
    if out.resolve(strict=True) != out or not out.is_dir() or not re.fullmatch("[A-Za-z0-9_.-]{1,100}", report["role"]):
        raise ValueError("invalid local run directory or role")
    if out.name != report["run_id"] or report["pid"] != os.getpid():
        raise ValueError("receipt and run/issuer differ")
    dest = out / f"process-{report['role']}-{os.getpid()}.json"
    with tempfile.NamedTemporaryFile(dir=out, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write((json.dumps(report, sort_keys=True, ensure_ascii=False) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            os.link(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return dest
