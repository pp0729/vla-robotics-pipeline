"""Review explicit working files or the exact new Git index blobs; print no matching text."""
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys


LIMIT = 1024 * 1024
DENIED_DIRECTORIES = {
    '.aws', '.agents', '.codex', '.gnupg', '.git', '.ssh', 'archive', 'datasets', 'logs', 'node_modules',
    'protection', 'managed-repos', 'local-audit', 'site-packages', 'weights', '__pycache__',
}
DENIED_NAMES = re.compile(r'(?:^\.env(?:$|\.)|^(?:\.netrc|\.npmrc|\.pypirc|\.git-credentials|id_rsa|id_ecdsa|id_ed25519|credentials?(?:[._-].*)?|tokens?(?:\.(?:json|txt))?|secrets?\.(?:json|env|ya?ml)|auth\.json)$|(?:recovery[-_]codes|(?:access|refresh|session)[_-]?token|private[-_]key)|\.(?:avi|mp4|mov|pcapng?|bag|parquet|zip|gz|tar|zst|7z|bin|so|deb|whl|pt|pth|safetensors|ckpt|bundle|pack|stl|step|pem|pfx|p12|key|kdbx)$)',re.I)
RULES = {
    'private-key': re.compile(rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----'),
    'token-format': re.compile(rb'(?<![a-zA-Z0-9_])(?:gh[pousr]_[A-Za-z0-9]{26,}|github_pat_[A-Za-z0-9_]{40,}|hf_[A-Za-z0-9]{30,}|sk-(?:proj-)?[A-Za-z0-9_-]{32,}|(?:AKIA|ASIA)[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{20,})'),
    'embedded-url-credential': re.compile(rb'(?i)(?:https?|ssh)://[^\s/@:]+:[^\s/@]+@'),
    'bearer-or-jwt': re.compile(rb'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}|\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}'),
    'assigned-secret': re.compile(rb'''(?im)["']?\b(?:password|passwd|api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|session[_-]?token)["']?\s*[:=]\s*["'][^\s"'${}<>()]{8,}["']'''),
    'private-address': re.compile(rb'(?<![.0-9])(?:192\.168\.|10\.|172\.(?:1[6-9]|2[0-9]|3[01])\.)(?:[0-9]{1,3}\.){1,2}[0-9]{1,3}(?![.0-9])'),
    'workstation-home': re.compile(rb'/(?:home|Users)/[A-Za-z0-9][\w.-]+/'),
}


def git(root, *args):
    return subprocess.check_output(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-C', os.fspath(root), *args])


def checked_name(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or '..' in path.parts or str(path)!=name
            or any(ord(c)<32 or c=='\\' for c in name)):
        raise ValueError('invalid relative path')
    if set(part.lower() for part in path.parts)&DENIED_DIRECTORIES or any(DENIED_NAMES.search(part) for part in path.parts):
        raise ValueError('excluded asset class or sensitive name')


def inspect(raw):
    if b'\0' in raw:
        raise ValueError('binary data')
    raw.decode('utf-8')
    for reason, pattern in RULES.items():
        if pattern.search(raw):
            raise ValueError(reason)


def load_list(path):
    names = [s for s in path.read_text(encoding='utf-8').splitlines() if s and not s.startswith('#')]
    if not names or len(names)!=len(set(names)):
        raise ValueError('empty or duplicate path list')
    return names


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--working-list', type=Path, help='Pre-add check, one reviewed relative file per line')
    p.add_argument('--allowlist', type=Path, help='Reject additions/modifications outside these paths')
    args=p.parse_args()
    root=Path(os.fsdecode(git(args.repo,'rev-parse','--show-toplevel')).strip()).resolve(strict=True)
    allowed=set(load_list(args.allowlist)) if args.allowlist else None
    if args.working_list:
        names=load_list(args.working_list)
    else:
        data=git(root,'diff','--cached','--no-renames','--name-only','--diff-filter=ACMRT','-z')
        names=[os.fsdecode(x) for x in data.split(b'\0') if x]
    failed=0
    total=0
    for name in sorted(names):
        try:
            checked_name(name)
            if allowed is not None and name not in allowed:
                raise ValueError('outside current allowlist')
            if args.working_list:
                f=root/name
                if f.resolve(strict=True)!=f or not stat.S_ISREG(f.lstat().st_mode):
                    raise ValueError('symlink or special file')
                if f.stat().st_size>LIMIT:
                    raise ValueError('size exceeds 1 MiB')
                raw=f.read_bytes()
            else:
                result=git(root,'--literal-pathspecs','ls-files','--stage','-z','--',name).rstrip(b'\0')
                mode,oid,stage=result.split(b'\t',1)[0].split()
                if mode not in (b'100644',b'100755') or stage!=b'0':
                    raise ValueError('non-regular file or unresolved stage')
                if int(git(root,'cat-file','-s',oid))>LIMIT:
                    raise ValueError('size exceeds 1 MiB')
                raw=git(root,'cat-file','blob',oid)
            inspect(raw)
            print(f'{hashlib.sha256(raw).hexdigest()}\t{len(raw)}\t{name}')
            total+=len(raw)
        except (ValueError,OSError,subprocess.CalledProcessError) as exc:
            reason='non-UTF-8' if isinstance(exc, UnicodeError) else str(exc)
            print(f'REJECT {name!r}: {reason}',file=sys.stderr)
            failed+=1
    print(f'checked={len(names)} bytes_accepted={total} rejected={failed}',file=sys.stderr)
    return bool(failed)


if __name__=='__main__':
    sys.exit(main())
