"""Verify the recorded runtime, optionally restore into a new private directory."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tarfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def safe_path(name):
    path = PurePosixPath(name)
    require(name == str(path) and not path.is_absolute() and path.parts and '..' not in path.parts, 'Invalid member path')
    return path


def load_records(manifest):
    records = {}
    with manifest.open(encoding='utf-8') as src:
        for row in csv.DictReader(src, delimiter='\t'):
            path = safe_path(row['path'])
            require(path not in records and row['type'] in ('file','link'), 'Unexpected manifest entry')
            records[path] = row
    link_paths = {p for p,row in records.items() if row['type']=='link'}
    require(not any(set(p.parents)&link_paths for p in records), 'Link as parent')
    return records


def restore(archive, target, records):
    target.mkdir(mode=0o700, exist_ok=False)
    seen = set()
    links = []
    with subprocess.Popen(['zstd','-qdc','--',str(archive)], stdout=subprocess.PIPE) as proc:
        try:
            with tarfile.open(fileobj=proc.stdout, mode='r|') as tar:
                for info in tar:
                    name = safe_path(info.name)
                    require(name in records and name not in seen, 'Unexpected or duplicate member')
                    seen.add(name)
                    row = records[name]
                    path = target/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if row['type']=='link':
                        link = info.linkname
                        require(info.issym() and link==row['link_target'] and not Path(link).is_absolute(), 'Wrong link')
                        require((path.parent/link).resolve().is_relative_to(target), 'Link outside restore')
                        links.append((path,link))
                        continue
                    require(info.isreg() and info.size==int(row['bytes']), 'Invalid file')
                    with path.open('xb') as out:
                        shutil.copyfileobj(tar.extractfile(info), out)
                    path.chmod(int(row['mode'],8)&0o777)
            while proc.stdout.read(1024*1024):
                pass
            require(proc.wait()==0 and seen==records.keys(),'Incomplete archive')
        except BaseException:
            proc.kill()
            raise
    for path, link in links:
        os.symlink(link,path)


def verify_tree(target, records):
    actual = set()
    for directory, dirs, files in os.walk(target):
        for entry in dirs+files:
            path = Path(directory)/entry
            if path.is_symlink() or not path.is_dir():
                actual.add(PurePosixPath(path.relative_to(target)))
    require(actual==records.keys(), 'Restored file set differs')
    for name, row in records.items():
        path = target/name
        if row['type']=='link':
            require(path.is_symlink() and path.exists() and path.resolve().is_relative_to(target),str(name))
            raw = os.readlink(path)
            require(raw==row['link_target'] and hashlib.sha256(os.fsencode(raw)).hexdigest()==row['sha256'],str(name))
        else:
            require(not path.is_symlink() and stat.S_ISREG(path.stat().st_mode),str(name))
            require(digest(path)==row['sha256'] and path.stat().st_size==int(row['bytes']) and stat.S_IMODE(path.stat().st_mode)==int(row['mode'],8),str(name))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence_dir',type=Path)
    parser.add_argument('--restore-to',type=Path, help='New directory whose parent already exists')
    args=parser.parse_args()
    os.umask(0o077)
    src=args.evidence_dir.resolve(strict=True)
    checks={}
    for line in (src/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1)
        require(len(safe_path(name).parts)==1 and name not in checks and digest(src/name)==expected,name)
        checks[name]=expected
    archive=src/'xrobo-mujoco.runtime.tar.zst'
    require({'runtime-files.tsv','result.json',archive.name}<=checks.keys(),'Incomplete checksum list')
    records=load_records(src/'runtime-files.tsv')
    result=json.loads((src/'result.json').read_text())
    require(len(records)==result['paths'] and checks[archive.name]==result['archive_sha'],'Metadata mismatch')
    target=src/'restore/xrobo-mujoco'
    if args.restore_to:
        target=args.restore_to.absolute()
        require(not target.is_symlink() and target.parent.exists(),'Invalid destination')
        target=target.parent.resolve(strict=True)/target.name
        restore(archive,target,records)
    verify_tree(target,records)
    print(f'PASS {len(records)} runtime files and links in {target}')


if __name__=='__main__':
    main()
