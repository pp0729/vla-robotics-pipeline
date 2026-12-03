"""Reserve a local task number and write the existing task template exactly once."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('title')
    parser.add_argument('--log-dir',type=Path,default=Path(__file__).resolve().parents[1]/'work-logs')
    args=parser.parse_args()
    title=args.title.strip()
    if not title or any(ord(ch)<32 for ch in title):
        parser.error('use a non-empty single-line task title')
    folder=args.log_dir.resolve(strict=True)
    template=(folder/'TEMPLATE.md').read_text(encoding='utf-8')
    body=template.partition('\n')[2]
    prefix='TASK-'+datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d')+'-'
    regex=re.compile(re.escape(prefix)+r'(\d{3,})\.md')
    existing=[int(match[1]) for p in folder.glob(prefix+'*.md') if (match:=regex.fullmatch(p.name))]
    number=max(existing,default=0)+1
    os.umask(0o077)
    while True:
        key=f'{prefix}{number:03d}'
        path=folder/(key+'.md')
        try:
            with path.open('x',encoding='utf-8') as out:
                out.write(f'# {key} · {title}\n'+body)
        except FileExistsError:
            number+=1
            continue
        print(key)
        return


if __name__=='__main__':
    main()
