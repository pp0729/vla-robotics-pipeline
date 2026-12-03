#!/usr/bin/env python3
"""Size, seal, write and verify an explicitly scoped local VLA snapshot (Linux)."""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path, PurePosixPath

class SnapshotError(ValueError):
    pass

def require(ok, detail):
    if not ok:
        raise SnapshotError(str(detail))

def member(value):
    p = PurePosixPath(value)
    require(p.parts and str(p) == value and (not p.is_absolute()) and ('..' not in p.parts) and (not any((ord(c) < 32 for c in value))), 'Invalid relative path')
    return p

def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')
CREDENTIAL_TEXT = re.compile(b'(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{26,}|github_pat_[A-Za-z0-9_]{45,}|hf_[A-Za-z0-9]{30,}|sk-(?:proj-)?[A-Za-z0-9_-]{32,}|AKIA[0-9A-Z]{16})|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|https?://[^/\\s:@]{1,80}:[^/\\s@]{3,150}@')
TEXT = {'.md', '.tsv', '.json', '.jsonl', '.yaml', '.yml', '.env', '.toml', '.conf', '.ini', '.log', '.txt', '.sh', '.py', '.js', '.service', '.desktop', '.patch'}

def sha_file(path, output=None, expected=None, screen=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), 'rb') as f:
        before = os.fstat(f.fileno())
        require(stat.S_ISREG(before.st_mode), 'Not a regular file: ' + str(path))
        if expected:
            require((before.st_size, before.st_mtime_ns) == (expected['bytes'], expected['mtime_ns']), 'Source changed: ' + str(path))
        sha = hashlib.sha256()
        tail = b''
        for chunk in iter(lambda: f.read(4 * 1024 ** 2), b''):
            if screen and CREDENTIAL_TEXT.search(tail + chunk):
                raise SnapshotError('Credential indicator: quarantine the source entry; no value printed: ' + str(path))
            if screen:
                tail = chunk[-512:]
            sha.update(chunk)
            if output is not None:
                output.write(chunk)
        after = os.fstat(f.fileno())
        require((before.st_size, before.st_mtime_ns, before.st_ino) == (after.st_size, after.st_mtime_ns, after.st_ino), 'File changed while reading: ' + str(path))
        return sha.hexdigest()
# Known credential names are rejected before opening any candidate file.
D_LIKE = re.compile('^(?:\\.aws|\\.ssh|\\.gnupg|\\.codex|\\.agents|\\.netrc|\\.npmrc|\\.pypirc|\\.git-credentials|\\.env(?:\\..*)?|auth\\.json|(?:aau_)?token(?:s?\\.(?:json|txt))?|notes\\.txt|笔记\\.txt(?:\\.save)?|github-recovery-codes\\.txt|credentials?(?:[._-].*)?|secrets?\\.(?:json|env|ini|ya?ml)|(?:access|session|refresh|auth|api)[_.-]?tokens?(?:[._-].*)?|id_(?:rsa|ed25519|ecdsa)(?:\\.pub)?|.*\\.(?:p12|pfx|key|jks|pem))$', re.I)

def lexical_source(value):
    p = Path(value)
    require(p.is_absolute() and '..' not in p.parts and (p != Path('/')) and (p != Path.home()), 'Choose a specific approved absolute asset path')
    require(not any((D_LIKE.fullmatch(x) for x in p.parts)), 'Denied source name (not opened)')
    require(p.parent.resolve(strict=True) == p.parent, 'Source parent contains a link or is missing: ' + str(p))
    return p

def load_scope(path, profile):
    ranks = {'core': 0, 'research': 1, 'reference': 2}
    with path.open(encoding='utf-8') as f:
        lines = list(csv.DictReader(f, delimiter='\t'))
    roots = []
    excluded = set()
    for row in lines:
        name = str(member(row['member']))
        if row['profile'] == 'omit':
            excluded.add(name)
            continue
        require(row['profile'] in ranks, 'Unknown scope profile')
        if ranks[row['profile']] <= ranks[profile]:
            roots.append((name, lexical_source(row['source'])))
    require(roots, 'Empty scope')
    presented = sorted((n + '/' for n, _ in roots))
    require(not any((b.startswith(a) for a, b in zip(presented, presented[1:]))), 'Overlapping snapshot paths')
    return (roots, excluded)

def inventory(scope, profile, with_metadata=False):
    roots, excluded = load_scope(scope, profile)
    records = []
    stats = {}
    inodes = set()
    blocked = []
    for alias, src in roots:
        count = 0
        logical = 0
        allocated = 0
        stack = [(alias, src)]
        while stack:
            name, p = stack.pop()
            if name in excluded:
                continue
            if D_LIKE.fullmatch(p.name):
                blocked.append(name)
                continue
            s = p.lstat()
            if stat.S_ISDIR(s.st_mode):
                children = sorted(p.iterdir(), reverse=True)
                if with_metadata and not children:
                    records.append({'name':name, 'src':str(p), 'type':'empty_dir','bytes':0,'mode':s.st_mode & 0o777,'mtime_ns':s.st_mtime_ns})
                stack.extend((name + '/' + n.name, n) for n in children)
                continue
            require(stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode), 'Unsupported special file (add explicit omit): ' + name)
            typ = 'link' if stat.S_ISLNK(s.st_mode) else 'file'
            count += 1
            logical += s.st_size
            ino = (s.st_dev, s.st_ino)
            if ino not in inodes:
                allocated += s.st_blocks * 512
                inodes.add(ino)
            if with_metadata:
                row = {'name': name, 'src': str(p), 'type': typ, 'bytes': s.st_size, 'mode': s.st_mode & 0o777, 'mtime_ns': s.st_mtime_ns}
                if typ == 'link':
                    row['target'] = os.readlink(p)
                records.append(row)
        stats[alias] = {'paths': count, 'bytes': logical, 'allocated_unique_bytes': allocated}
    return (records, stats, blocked)

def owned_new_file(path, data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def read_seal(path):
    data = json.loads(path.read_bytes())
    require(data['format'] == 'vla-private-source-list/1', 'Unrecognized source list')
    check_rows(data['files'])
    return data

def check_rows(rows, hashed=True):
    require(rows, 'Empty manifest')
    seen = set()
    for r in rows:
        name = member(r['name'])
        require(name not in seen and r['type'] in ('file', 'link', 'empty_dir'), 'Duplicate path or invalid type')
        seen.add(name)
        require((not hashed or re.fullmatch('[0-9a-f]{64}', r['sha256'])) and isinstance(r['bytes'], int) and (r['bytes'] >= 0) and isinstance(r['mode'], int) and (0 <= r['mode'] <= 0o777), 'Invalid file metadata')
        if hashed and r['type'] == 'link':
            require(hashlib.sha256(os.fsencode(r['target'])).hexdigest() == r['sha256'], 'Invalid link digest')
    require(not any((p in seen for f in seen for p in f.parents)), 'A file/link is also a parent')
    import posixpath
    directories = {str(parent) for entry in seen for parent in entry.parents}
    links = {str(member(r['name'])): r['target'] for r in rows if r['type'] == 'link'}
    for name in links:
        parts = list(PurePosixPath(name).parts)
        done = []
        visited = set()
        while parts:
            item = parts.pop(0)
            if item == '..':
                require(done, 'Symlink escapes snapshot: ' + name)
                done.pop()
                continue
            if item == '.':
                continue
            key = '/'.join([*done, item])
            if key not in links:
                done.append(item)
                continue
            tx = links[key]
            require(key not in visited and tx and (not posixpath.isabs(tx)), 'External or cyclic link: ' + name)
            visited.add(key)
            parts = list(PurePosixPath(tx).parts) + parts
        terminal = '/'.join(done)
        require(terminal in directories or PurePosixPath(terminal) in seen, 'Link target absent from selection: ' + name)

def physical_disks(device):
    sysnode = Path('/sys/dev/block') / f'{os.major(device)}:{os.minor(device)}'
    require(sysnode.exists(), 'Cannot establish block-device identity; abort media write')

    def walk(p):
        p = p.resolve(strict=True)
        if (p / 'partition').exists():
            return walk(p.parent)
        depend = list((p / 'slaves').glob('*'))
        if depend:
            return set().union(*(walk(d) for d in depend))
        require(not str(p).startswith('/sys/devices/virtual/') and (p / 'dev').is_file(), 'Physical backing is unresolved: ' + p.name)
        return {(p / 'dev').read_text().strip()}
    return walk(sysnode)

def write_snapshot(seal, target, mount=None):
    source_list = read_seal(seal)
    records = source_list['files']
    target = target.absolute()
    par = target.parent.resolve(strict=True)
    require(par == target.parent and (not target.is_symlink()), 'Choose a real parent and a new directory')
    source_paths = [Path(s) for s in source_list['roots']]
    require(not any((target.is_relative_to(src) or src.is_relative_to(target) for src in source_paths)), 'Choose a snapshot directory outside every source root')
    if mount is not None:
        mount = mount.absolute()
        require(mount.resolve(strict=True) == mount and mount.is_mount() and (target.parent == mount), 'Target must be a new direct child of the mounted independent medium')
        destset = physical_disks(mount.stat().st_dev)
        devices = {Path(r['src']).lstat().st_dev for r in records}
        devices.add(seal.stat().st_dev)
        for dev in devices:
            require(not destset & physical_disks(dev), 'Source and target share a physical disk; abort')
    for r in records:
        p = lexical_source(r['src'])
        require(any(p.is_relative_to(src) for src in source_paths), 'Invalid sealed source')
        require(not p.is_relative_to(target) and target != p, 'Snapshot overlaps source')
    sizes = {r['sha256']: r['bytes'] for r in records if r['type'] == 'file'}
    require(shutil.disk_usage(par).free >= sum(sizes.values()) + len(records) * 4096 + 1048576, 'Insufficient free capacity')
    target.mkdir(mode=0o700, exist_ok=False)
    objs = target / 'objects'
    objs.mkdir()
    written = set()
    for r in records:
        p = Path(r['src'])
        hx = r['sha256']
        if r['type']=='empty_dir':
            require(not p.is_symlink() and p.is_dir() and not any(p.iterdir()), 'Source directory changed')
            continue
        if r['type'] == 'link':
            require(p.is_symlink() and os.readlink(p) == r['target'], 'Source link changed: ' + str(p))
            continue
        if hx in written:
            require(sha_file(p, expected=r) == hx, 'Duplicate source changed: ' + str(p))
            continue
        with (objs / hx).open('xb') as out:
            require(sha_file(p, out, r) == hx, 'Source changed since seal: ' + str(p))
            out.flush()
            os.fsync(out.fileno())
        written.add(hx)
    clean = [{k: v for k, v in r.items() if k != 'src'} for r in records]
    blob = encoded({'format': 'vla-media/1', 'files': clean})
    owned_new_file(target / 'manifest.json', blob)
    manifest_sha = hashlib.sha256(blob).hexdigest()
    verify(target, manifest_sha)
    owned_new_file(target / 'COMPLETE', (manifest_sha + '\n').encode())
    print('VERIFIED_MANIFEST_SHA256', manifest_sha)

def verify(at, anchor):
    require(re.fullmatch('[0-9a-f]{64}', anchor), 'Provide the trusted source manifest digest')
    require(not at.is_symlink() and (not (at / 'manifest.json').is_symlink()) and (not (at / 'objects').is_symlink()), 'Unexpected linked snapshot directory')
    blob = (at / 'manifest.json').read_bytes()
    require(hashlib.sha256(blob).hexdigest() == anchor, 'Manifest digest mismatch')
    doc = json.loads(blob)
    require(doc.get('format') == 'vla-media/1', 'Invalid format')
    rows = doc['files']
    check_rows(rows)
    hashes = {r['sha256']: r['bytes'] for r in rows if r['type'] == 'file'}
    objs = at / 'objects'
    require({p.name for p in objs.iterdir()} == set(hashes), 'Object set differs')
    for hx, size in hashes.items():
        p = objs / hx
        require(p.lstat().st_size == size and sha_file(p) == hx, 'Bad content object: ' + hx)
    return rows

def read_complete(at, anchor):
    marker = at / 'COMPLETE'
    require(not marker.is_symlink() and marker.is_file() and (marker.read_text() == anchor + '\n'), 'Incomplete or wrong snapshot')
    return verify(at, anchor)

def restore(at, anchor, dest):
    rows = read_complete(at, anchor)
    dest = dest.absolute()
    require(dest.parent.resolve(strict=True) == dest.parent and (not dest.is_relative_to(at.resolve())) and (not dest.is_symlink()), 'Invalid recovery directory')
    for r in rows:
        if r['type'] == 'link':
            p = dest / r['name']
            require(not Path(r['target']).is_absolute() and (p.parent / r['target']).resolve().is_relative_to(dest), 'Unsafe symbolic link: ' + r['name'])
    dest.mkdir(mode=0o700, exist_ok=False)
    for r in rows:
        if r['type'] == 'link':
            continue
        p = dest / r['name']
        p.parent.mkdir(parents=True, exist_ok=True)
        if r['type']=='empty_dir':
            p.mkdir(mode=r['mode'])
            continue
        with p.open('xb') as f:
            require(sha_file(at / 'objects' / r['sha256'], f) == r['sha256'], 'Object changed during restore')
        os.chmod(p, r['mode'])
        os.utime(p, ns=(r['mtime_ns'], r['mtime_ns']))
        require(sha_file(p) == r['sha256'], 'Restored file mismatch')
    for r in rows:
        if r['type'] == 'link':
            p = dest / r['name']
            p.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(r['target'], p)
    for r in rows:
        if r['type'] == 'link':
            p = dest / r['name']
            require(p.resolve().is_relative_to(dest) and os.readlink(p) == r['target'], 'Link chain escaped target')
    print('RESTORED', len(rows))

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name in ('size', 'plan'):
        p = sub.add_parser(name)
        p.add_argument('scope', type=Path)
        p.add_argument('--profile', choices=['core', 'research', 'reference'], default='core')
        if name == 'plan':
            p.add_argument('review_list', type=Path)
    p = sub.add_parser('seal')
    p.add_argument('review_list', type=Path)
    p.add_argument('local_seal', type=Path)
    for name in ('write-media', 'stage-server'):
        p = sub.add_parser(name)
        p.add_argument('local_seal', type=Path)
        p.add_argument('new_snapshot', type=Path)
        if name == 'write-media':
            p.add_argument('--mount', required=True, type=Path)
    for name in ('verify', 'restore'):
        p = sub.add_parser(name)
        p.add_argument('snapshot', type=Path)
        p.add_argument('trusted_sha256')
        if name == 'restore':
            p.add_argument('new_destination', type=Path)
    a = parser.parse_args()
    if a.cmd in ('size', 'plan'):
        rows, s, blocked = inventory(a.scope, a.profile, a.cmd == 'plan')
        print(json.dumps({'roots': s, 'total_bytes': sum((i['bytes'] for i in s.values())), 'excluded_by_name_count': len(blocked)}, ensure_ascii=False, indent=2))
        if a.cmd == 'plan':
            check_rows(rows, hashed=False)
            roots = [str(src) for _, src in load_scope(a.scope, a.profile)[0]]
            require(not any((a.review_list.absolute().is_relative_to(Path(p)) for p in roots)), 'Keep private review list outside source roots')
            owned_new_file(a.review_list, encoded({'format': 'vla-private-selection/1', 'roots': roots, 'files': rows, 'excluded_by_name': blocked}))
            print('REVIEW', len(rows), 'paths before sealing')
    elif a.cmd == 'seal':
        plan = json.loads(a.review_list.read_bytes())
        require(plan['format'] == 'vla-private-selection/1', 'Unrecognized selection')
        roots = [lexical_source(z) for z in plan['roots']]
        rows = plan['files']
        check_rows(rows, hashed=False)
        require(not any((a.local_seal.absolute().is_relative_to(r) for r in roots)), 'Keep private seal outside all sources')
        for r in rows:
            name = member(r['name'])
            p = lexical_source(r['src'])
            require(any((p.is_relative_to(root) for root in roots)), 'Unexpected approved source')
            s = p.lstat()
            require(not any((D_LIKE.fullmatch(n) for n in name.parts)), 'Denied source')
            size = 0 if r['type']=='empty_dir' else s.st_size
            require((size, s.st_mtime_ns, s.st_mode & 0o777) == (r['bytes'], r['mtime_ns'], r['mode']), 'Selection changed: ' + str(p))
            if r['type']=='empty_dir':
                require(not p.is_symlink() and p.is_dir() and not any(p.iterdir()), 'Directory changed')
                r['sha256'] = hashlib.sha256(b'').hexdigest()
            elif r['type'] == 'link':
                require(p.is_symlink() and r['target'] == os.readlink(p), 'Link changed')
                r['sha256'] = hashlib.sha256(os.fsencode(r['target'])).hexdigest()
            else:
                r['sha256'] = sha_file(p, expected=r, screen=p.suffix.lower() in TEXT or p.name in ('config', 'packed-refs'))
        check_rows(rows)
        owned_new_file(a.local_seal, encoded({'format': 'vla-private-source-list/1', 'roots': [str(r) for r in roots], 'files': rows}))
        print('SEALED', len(rows))
    elif a.cmd in ('write-media', 'stage-server'):
        write_snapshot(a.local_seal, a.new_snapshot, getattr(a, 'mount', None))
    elif a.cmd == 'verify':
        read_complete(a.snapshot, a.trusted_sha256)
        print('VERIFIED')
    else:
        restore(a.snapshot, a.trusted_sha256, a.new_destination)
if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        sys.exit('ERROR: ' + str(exc))
