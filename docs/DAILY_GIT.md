# 日常 Git 操作

日常有两个工作位置。**管理仓库**保存可迁移的规则和索引，`work-logs/` 保存本机原始记录。**独立研发副本**保存被审查的代码。真实安装、参数和现场日志按基线与 EVD 号关联。实际机柜、PICO 或相机不参与下面操作。

## 从任务到提交

从完整管理目录开始，在同一终端保留变量。使用工具解析登记分支与已接受集成引用，以下命令对同一精确提交开任务。其他副本的起始分支见 [Git 工程登记](GIT_PROJECTS.md)。

```bash
mgmt=$(pwd -P)
repo="$mgmt/managed-repos/xr"
base=$(python3 -B "$mgmt/scripts/external_update.py" head xr | python3 -c 'import json,sys; print(json.load(sys.stdin)["base_commit"])')
task=$(python3 -B "$mgmt/scripts/new_task.py" '填写具体目标')
git -C "$repo" status --short --branch
git -C "$repo" rev-parse HEAD
git -C "$repo" branch --show-current
```

在任务文件中写下 HEAD、源基线号、现场配置指纹和已有未提交文件。先用 `git -C "$repo" diff --stat` 和 `git -C "$repo" diff --cached --stat` 区分已有工作树与暂存修改。干净且独立的副本可运行 `git -C "$repo" switch -c "dev/$task" "$base"`。已有未提交修改时先保留当前人工作的上下文，用 `git -C "$repo" worktree add -b "dev/$task" "../work-$task" "$base"` 建独立工作树；后续将 `repo` 设为新工作树的绝对路径。要接续既有任务先核该分支的归属和 HEAD。不要在正在运行的工位树执行这些命令。

修改后把实际相对路径逐行写进任务的 `paths.txt`，只列已审文件。审前/暂存后的次序如下，例中修改的是一个文件。

```bash
paths="$mgmt/work-logs/$task.paths.txt"
printf '%s\n' scripts/inspect_capture_summary.py > "$paths"
python3 -B "$mgmt/scripts/review_index.py" --repo "$repo" --working-list "$paths"
git -C "$repo" add -- scripts/inspect_capture_summary.py
git -C "$repo" diff --cached --check
git -C "$repo" diff --cached --stat
git -C "$repo" diff --cached -- scripts/inspect_capture_summary.py
python3 -B "$mgmt/scripts/review_index.py" --repo "$repo" --allowlist "$paths"
```

`paths` 是刚建立的受控清单的绝对路径。把实际测试命令、输出/退出码、失败与重试写回本机任务日志，补上现象、原因、影响范围及现场反馈。重要问题更新 `ISSUE_INDEX.md`，有实验则用 `experiments/TEMPLATE.md` 新增记录并在 `experiments/README.md` 加入口，有新技术事件/证据再分配编号。按需要更新状态和变更记录。工作区原本有脏改动时，任务开始前的受控快照用于区分本次 Diff。对待删文件另查 `git diff --cached --diff-filter=D --name-status`。

首次在独立副本提交前，用 `git -C "$repo" var GIT_AUTHOR_IDENT` 确认作者身份。需要设置时，在该副本用 `git -C "$repo" config --local user.name "你的署名"` 和 `git -C "$repo" config --local user.email "你的授权邮箱"` 写入自己的身份。

经人工审阅再 `git -C "$repo" commit -m "$task 组件：具体改变"`，用 `git -C "$repo" show --stat --oneline HEAD` 和 `git -C "$repo" status --short` 复核。记录实际 commit。只有相应能力通过验收且项目允许时才用 `git -C "$repo" tag -a 'stable/能力/日期-r1' -m '验收范围、会话和证据编号'`；静态通过可用 `review/` 或任务记录，保留已有标签。

任务提交形成后，用 `python3 -B "$mgmt/scripts/external_update.py" review-local xr "$task" "$(git -C "$repo" rev-parse HEAD)"` 生成审核目录，检查报告、Diff 和实际测试，再按该审查号执行 accept。新的网页任务与本地任务都将读到被接受的提交。[双渠道实例与冲突处置](WEB_DEVELOPMENT.md)

## 完整演练：离线检查一个采集摘要字段

从管理项目根执行下方整个代码块。它在新的私有目录里复制 Git 副本和任务模板，使用两份人工构造的摘要。练习的任务号仅在练习目录有效。全部读写在临时副本，适合第一次手工走一遍。

```bash
set -eu
umask 077
mgmt=$(pwd -P)
practice=$(mktemp -d "${TMPDIR:-/tmp}/vla-git-example.XXXXXXXX")
mkdir "$practice/work-logs" "$practice/experiments" "$practice/issues"
cp "$mgmt/work-logs/TEMPLATE.md" "$practice/work-logs/"
task=$(python3 -B "$mgmt/scripts/new_task.py" --log-dir "$practice/work-logs" '离线检查采集完整标志')
git -c protocol.file.allow=always clone -q --no-local -- "$mgmt/managed-repos/xr" "$practice/xr"
repo="$practice/xr"
git -C "$repo" remote remove origin
git -C "$repo" config --local user.name 'Offline Git Exercise'
git -C "$repo" config --local user.email 'practice@localhost'
git -C "$repo" config --local commit.gpgSign false
git -C "$repo" config --local tag.gpgSign false
git -C "$repo" config --local core.hooksPath /dev/null
base=$(git -C "$repo" rev-parse HEAD)
test -z "$(git -C "$repo" status --porcelain)"
git -C "$repo" switch -q -c "dev/$task"
test ! -e "$repo/scripts/inspect_capture_summary.py"
cat > "$repo/scripts/inspect_capture_summary.py" <<'PYCODE'
import json
import sys
from pathlib import Path

summary = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
complete = summary.get("image_capture_complete") is True
print("complete" if complete else "incomplete or unknown")
sys.exit(0 if complete else 2)
PYCODE
printf '%s\n' '{"image_capture_complete":true}' > "$practice/complete.json"
printf '%s\n' '{"image_capture_complete":false}' > "$practice/incomplete.json"
python3 -B "$repo/scripts/inspect_capture_summary.py" "$practice/complete.json"
rc=0
python3 -B "$repo/scripts/inspect_capture_summary.py" "$practice/incomplete.json" || rc=$?
test "$rc" -eq 2
paths="$practice/paths.txt"
printf '%s\n' scripts/inspect_capture_summary.py > "$paths"
python3 -B "$mgmt/scripts/review_index.py" --repo "$repo" --working-list "$paths"
git -C "$repo" add -- scripts/inspect_capture_summary.py
git -C "$repo" diff --cached --check
python3 -B "$mgmt/scripts/review_index.py" --repo "$repo" --allowlist "$paths"
git -C "$repo" diff --cached --binary > "$practice/task.patch"
git -C "$repo" diff --cached --stat
git -C "$repo" commit -q -m "$task 检查示教摘要的完整标志"
commit=$(git -C "$repo" rev-parse HEAD)
git -C "$repo" tag -a "example/offline/$task" -m '两个合成摘要已检查；只覆盖离线字段校验'
printf '%s\n' "$task | 缺完整标志或值为 false 时保留不完整状态，示例已测" > "$practice/issues/INDEX.txt"
printf '%s\n' "$task | 合成输入 true: exit 0，false: exit 2 | $commit | 无现场试验" > "$practice/experiments/INDEX.txt"
printf '
基线 %s。改动 scripts/inspect_capture_summary.py，差异见 task.patch。合成 true/false 的退出码分别 0/2。现场反馈：未运行。提交 %s。索引见 issues/、experiments/。
' "$base" "$commit" >> "$practice/work-logs/$task.md"
git -C "$repo" log -1 --oneline
test "$(git -C "$repo" rev-parse "example/offline/$task^{commit}")" = "$commit"
test -z "$(git -C "$repo" status --porcelain)"
printf 'PASS %s baseline=%s commit=%s directory=%s\n' "$task" "$base" "$commit" "$practice"
```

练习只判断 `image_capture_complete` 布尔值。可训练性还要按图像、状态与动作、时序及任务标签分别验收。本次实际演练的始末提交、Diff 和退出结果在完整管理目录的 `local-audit/phase4/example/`。
