# 独立介质备份与离线恢复

## 2026-12-14 仿真补卷后的当前范围

请使用 [本机 · 新范围](../protection/20261214-simulation/MEDIA_SCOPE.tsv) 和 [本机 · 增量容量](../protection/20261214-simulation/CAPACITY.json)。沿用上一版源，另排除新增的工程恢复区和环境恢复树。核心档已含仿真保护件。research 档保留未压缩日志原目录，便于后续新增文件一并入卷，容量中会同时计算已压缩的保护件。旧容量为本次补卷前的记录。外部传输量仍为 0 B。

## 2026-12-14 真机补卷时的范围（历史）

本轮容量以 [本机 · 新白名单](../protection/20261214-git/MEDIA_SCOPE.tsv) 和 [本机 · 容量收据](../protection/20261214-git/CAPACITY.json) 为准。沿用原三档，排除这次已经验证、可重新展开的两个 `restore-check` 目录。core 包含两代工程、原环境、五窗、数据和三份 Git 保护件。权重及训练服务器资产待授权和核验后单列。下文旧清单用于对照。首次转存应选页首最新白名单，写盘前对静止来源重新执行 plan、seal，向授权的独立介质写入后再做 verify 和恢复抽查。

仅需确认已批准的独立物理介质挂载点、备份档位及 B/C 类资料权限。远程 Git 另需三个受控项目目标地址与可发引用范围，检查完整对象历史、现有远程和目标分支后才安排首次传输。完整受控 Bundle 和保护卷不随代码上传。

本机工程和保护卷共用故障域。独立备份应在另一块物理磁盘或公司授权的独立服务器上完成校验，将清单指纹留在另一处受控位置。本阶段外部写入 **0 B**。克隆管理仓库能取得工具；现场路径、容量明细和收据随受控副本保存。[现场容量](../local-audit/phase4/media/CAPACITY_FINAL.json) · [分项与缺口](../local-audit/phase4/media/CAPACITY_REPORT.md) · [源白名单](../local-audit/phase4/media/SOURCE_SCOPE.tsv) · [快照工具](../scripts/media_snapshot.py)

| 档位 | 一代快照覆盖范围 |
|---|---|
| core | 管理仓库含 Git、四份管理副本含 refs 和对象、完整审计与项目索引、聊天档案、工程及 Conda 原卷、校验收据、工作笔记。三个可再生的展开副本见白名单 omit 行 |
| research | core 加 XR 示教、仿真、实机及失败日志，GR00T 示例、结果，选定的历史原件、工具与模型 |
| reference | research 加 78 个本地 TI5 权重文件和参考数据原 ZIP、解包目录 |

三档逐层包含。每代使用收据中的 `sizing_bytes_incl_20pct_and_overhead` 选盘。数值含逐条元数据预算与 20% 余量，保留两代至少按两倍计算。单代按 SHA-256 去重存储，多代相互独立。未取回的训练权重和未来采集增长需另外留空间。

## 审核并生成本地校验清单

在管理仓库中使用 Bash、Linux、Python 3.9+、Git。选择采集、代码修改和 Git refs 均静止的时间窗。审阅白名单并核对新增的文件、Git 历史、压缩包内容及存储授权。禁止加入整个用户目录、未经筛查的迁移包或账户目录。文本检测能识别常见特征，压缩包和 Git pack 的逐字节校验只能证明内容一致。发现目录或引用有新增、变更时，另建批次重新审核。

```bash
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
scope=protection/20261214-simulation/MEDIA_SCOPE.tsv
tool=scripts/media_snapshot.py
batch=$(mktemp -d "${TMPDIR:-/tmp}/vla-media.XXXXXXXX")
python3 -B "$tool" plan "$scope" "$batch/review.json" --profile reference
python3 -B - "$batch/review.json" <<'PY'
import json, sys
from collections import Counter
from pathlib import Path
review = json.loads(Path(sys.argv[1]).read_bytes())
print(Counter((r['name'].split('/')[0], r['type']) for r in review['files']))
print("Name exclusions", len(review['excluded_by_name']))
Path(sys.argv[1]).with_name('paths.txt').write_text(''.join(r['name']+'\n' for r in review['files']))
PY
less "$batch/paths.txt"
```

范围确认后，执行 `python3 -B "$tool" seal "$batch/review.json" "$batch/local-seal.json"`。程序在打开文件前拒绝已知的凭据文件名，对候选文本检测敏感标记，对获准材料计算 SHA-256。出现敏感标记时仅报告路径，重新审查并调整来源后开启新批次。

## 独立移动磁盘

使用获准保存 B/C 类资料的加密介质，将 MOUNT 设为实际挂载点。检查设备层级和剩余空间。程序识别底层物理磁盘，身份不明时停止。快照必须落在挂载点下尚不存在的新目录。

```bash
: "${MOUNT:?请先设置已核准的独立盘挂载点}"
findmnt --target "$MOUNT"
lsblk -o NAME,PKNAME,TYPE,SIZE,MOUNTPOINTS
df -B1 "$MOUNT"
snap="$MOUNT/${batch##*/}"
python3 -B "$tool" write-media "$batch/local-seal.json" "$snap" --mount "$MOUNT" | tee "$batch/receipt.txt"
trusted_sha=$(awk '$1=="VERIFIED_MANIFEST_SHA256" {print $2}' "$batch/receipt.txt")
[[ "$trusted_sha" =~ ^[0-9a-f]{64}$ ]]
python3 -B "$tool" verify "$snap" "$trusted_sha"
```

在独立受控收据中登记卷标、批次、清单 SHA、验证时间和结果。重新挂载后以该收据复验。中断时保留失败目录，新批次使用新目录。

## 公司授权服务器

管理员确认存储位置、故障域、授权类别、容量、主机公钥和访问控制后，再执行下列 Bash 示例。示例采用已存在的服务器专用父目录 `/srv/vla-backups`。本地暂存目录必须位于全部来源之外，有足够空间。请使用已验证的 SSH 主机别名，凭据由系统管理。

```bash
: "${STAGE_PARENT:?请设置已获准且空间足够的本地暂存父目录}"
: "${HOST_ALIAS:?请先设置公司已授权的 SSH 主机别名}"
[[ "$HOST_ALIAS" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]
stage="$STAGE_PARENT/${batch##*/}"
python3 -B "$tool" stage-server "$batch/local-seal.json" "$stage" | tee "$batch/receipt.txt"
trusted_sha=$(awk '$1=="VERIFIED_MANIFEST_SHA256" {print $2}' "$batch/receipt.txt")
[[ "$trusted_sha" =~ ^[0-9a-f]{64}$ ]]
python3 -B "$tool" verify "$stage" "$trusted_sha"
transport=(ssh -o BatchMode=yes -o StrictHostKeyChecking=yes)
remote_dir=$("${transport[@]}" "$HOST_ALIAS" 'umask 077; mktemp -d /srv/vla-backups/vla.XXXXXXXX')
[[ "$remote_dir" =~ ^/srv/vla-backups/vla\.[A-Za-z0-9]+$ ]]
rsync -a --ignore-existing --exclude=/COMPLETE -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes' "$stage/" "$HOST_ALIAS:$remote_dir/"
rsync -a --ignore-existing -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes' "$stage/COMPLETE" "$HOST_ALIAS:$remote_dir/"
"${transport[@]}" "$HOST_ALIAS" python3 -I -B - verify "$remote_dir" "$trusted_sha" < "$tool"
```

最后一步在服务器读取每个对象，输出 VERIFIED 后登记异机备份完成。需要恢复时，可从该授权快照读回全新的本地目录并复验，本机亦可使用已校验的本地介质。上述外部操作本阶段均未执行。

## 静态恢复

从可信副本取得工具，从独立收据取得指纹，选择全新的目标目录。`snap` 为刚挂载的介质快照或已从授权服务器取回的快照。此格式保存普通文件字节、权限位、文件修改时间、内部相对符号链接和空目录。ACL、所有者、扩展属性及硬链接拓扑不属于该格式的元数据。历史工程及环境卷内部保留其原封装。

```bash
: "${RESTORE_PARENT:?请设置获准的独立恢复父目录}"
dest="$RESTORE_PARENT/${batch##*/}-recovered"
python3 -B "$tool" verify "$snap" "$trusted_sha"
python3 -B "$tool" restore "$snap" "$trusted_sha" "$dest"
for repo in management management/managed-repos/{xr,groot,ti5,isaaclab}; do
    git --no-optional-locks -C "$dest/$repo" fsck --full
    git --no-optional-locks -C "$dest/$repo" show-ref --head
done
```

比较各仓库 HEAD 和历史标签与本地 Git 收据。工程及 Conda 原卷的静态展开按管理目录内 `RESTORE_VERIFICATION.md` 和环境收据执行，须使用新的恢复目录。新工位上的 SDK、硬件及服务配置以各基线依赖记录为准。

IsaacLab 有五个上游 Docker 环境示例命中保守文件名规则，副本内的 Git 对象保留。以下补回命令仅作用于全新恢复树，逐一校验 Git blob 编号。研究档和参考档另有两个旧日志绝对链接，可依受控映射重连到本次恢复出的模型目录。[链接原值与映射](../local-audit/phase4/media/LINK_EXCEPTIONS.tsv)

```bash
python3 -B - "$dest" <<'PY'
import csv, json, os, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve(strict=True)
local = root/'management/local-audit/phase4/media'
receipt = json.loads((local/'CAPACITY_FINAL.json').read_bytes())
repo = root/'management/managed-repos/isaaclab'
for name in receipt['denied_known_upstream_names']:
    rel = Path(name).relative_to('management/managed-repos/isaaclab')
    assert str(rel).startswith(('docker/', 'tools/template/')) and rel.name.startswith('.env.')
    dst = repo/rel
    assert dst.parent.resolve(strict=True).is_relative_to(repo)
    blob = subprocess.check_output(['git', '-C', str(repo), 'show', 'HEAD:'+rel.as_posix()])
    dst.parent.mkdir(parents=True,exist_ok=True)
    with dst.open('xb') as f:
        f.write(blob)
    obj = subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD:'+rel.as_posix()]).strip()
    assert obj == subprocess.check_output(['git','-C',str(repo),'hash-object','--',str(dst)]).strip()
if (root/'height-check-models').is_dir():
    for row in csv.DictReader((local/'LINK_EXCEPTIONS.tsv').open(), delimiter='\t'):
        dst = root/row['old_member']
        target = (root/row['restored_target']).resolve(strict=True)
        assert dst.parent.resolve(strict=True).is_relative_to(root) and target.is_relative_to(root)
        assert (dst.parent/row['relative_relink']).resolve(strict=True) == target
        os.symlink(row['relative_relink'], dst)
PY
```

记录恢复出的文件数、Git 检查、历史卷验证、仍缺的外部依赖和授权范围。整个流程可以离线静态执行。
