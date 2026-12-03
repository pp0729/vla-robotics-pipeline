# 从网页 GPT 或本地 Codex 开发，到同一份运行收据

无论谁写代码，源码的正式入口都是管理目录的 `managed-repos/<project>`。原工作站工程、已安装面板和训练服务器分别是消费端。更新附件放到 `incoming/updates/`，审查完成后才在正式仓形成引用。发布工具从 Git 对象重新取字节。日常只需投件一次。[项目上下文](../PROJECT_CONTEXT.md) · [GPT 提示词](GPT_DEVELOPMENT_PROMPT.md) · [原有工程与分支登记](GIT_PROJECTS.md)

日常可让本地 Codex 完成签发、收件、试装及结项。[一页操作指南](GPT_DAILY.md)

以下命令从管理目录运行，要求 Bash、Git 和 Python 3.11+。辅助函数从命令的 JSON 输出取一个字段，便于复用工具实际生成的编号。

```bash
cd ~/projects/vla-robotics-pipeline
set -euo pipefail
umask 077
json_field() { python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
intake=scripts/external_update.py
web=scripts/web_task.py
tool=scripts/release_lab.py
```

## 网页端开窗与收件

1. 选工程 `xr`、`groot`、`ti5` 或 `isaaclab`。单个任务只绑定一个工程和一份已审基线。跨 XR 与 GR00T 的数据契约变更分别签发源码任务，再用同一契约和联合实验关联。工程 ID、40 位 commit 与文件原像一起定位工程；旧 ZIP 的路径匹配只提供候选。
2. 选最少的允许修改路径。已有文件使用 `--path`，新建文件使用 `--new`，可以重复传入。默认上下文给出路径与 SHA；只有已获准向目标网页账户披露的选定源码，才追加 `--include-source`。工具本身只创建本机文件。
3. 保存输出的任务 ID、完整 commit 和 `context_zip`。打开新聊天时使用这一轮上下文与模板。明确本轮目标、验收、允许文件、运行约束。若缺调用方，先确认能否补发最小源码。范围或基线需要变化时签发新的任务包。[可直接复制的提示词](GPT_DEVELOPMENT_PROMPT.md)

```bash
project=xr
python3 -B "$intake" head "$project"
issued=$(python3 -B "$web" start "$project" '审查示教任务文字的处理' \
  --path scripts/simulation/ar5_operator/task_text.py)
printf '%s\n' "$issued"
task=$(printf '%s' "$issued" | json_field task)
base=$(printf '%s' "$issued" | json_field base_commit)
```

有 Python 的网页环境将实际修改的完整文件按目标路径存到 `result/`，用任务包里的 `python3 pack_web_update.py SCOPE.json result UPDATE.zip` 生成回件。删除在已获准范围内显式传 `--delete 路径`。请保留网页给出的基线、修改说明、真实测试或未测项，并把下载的原件保留原名。对同名下载使用独立任务子目录，例如 `incoming/updates/$task/`。不要在工位目录解压或运行附件里的安装器。

## 审查 ZIP、补丁或完整源码

标准 ZIP 内应有 `UPDATE.json`，载荷为 `files/<仓库相对路径>` 或单一 `update.patch`。单文件或普通 Git unified diff 有完整清单时，随附 `<完整文件名>.manifest.json`，也可给 `review` 传 `--manifest 已核清单.json`。清单含工程、任务、完整基线及每项前后 SHA-256。删除的后像、新建的前像记 JSON null。

```bash
delivery="incoming/updates/$task/UPDATE.zip"
python3 -B "$intake" inspect "$delivery"
review=$(python3 -B "$intake" review "$delivery")
printf '%s\n' "$review"
```

若网页只能交一份完整源码或标准 Git 补丁，本机可代算逐文件 SHA。**必须从作者交付说明读取声明的 40 位基线**，与已签发 `SCOPE.json` 和当前正式代码同时比较。下面替代上段的 `review=` 命令。旧件没有来源声明时只做 `inspect`，联系原作者或凭原始档案查证。写入当前 HEAD 充作旧件基线会掩盖版本分歧。

```bash
: "${declared_base:?请设置网页作者在交付中声明的完整基线}"
delivery="incoming/updates/$task/task_text.py"
review=$(python3 -B "$intake" bind "$task" "$delivery" --declared-base "$declared_base" \
  --target scripts/simulation/ar5_operator/task_text.py)
```

裸补丁保留 `diff --git a/... b/...` 文件头，使用同一 `bind`，省略 `--target`。全文件覆盖在前后版本都可解析时仍可能改变旧逻辑，需对照真实 Diff 及相关调用方。无清单的旧版纯源码 ZIP 先只读看成员。若原窗口能证明目标工程、任务范围和完整基线，可用下面的 `bind-zip` 建立受控映射。规则支持仓库相对路径与单层包装目录；需要人工消歧时，对相关成员逐项加 `--map 成员=仓库相对路径`。每个成员都要能归到已签发任务，允许包内附带该范围的未改上下文。工具保留未改的原 ZIP 字节、文件 SHA 和成员映射。含安装器、未知附件、未声明文件、无法确认基线的历史交付保持只读调查状态。多文件补丁的创建／删除和全部目标均需落在签发范围。

```bash
# 仅在已查明旧包原始基线与成员含义时，替代上一条 review/bind
delivery="incoming/updates/$task/legacy-source.zip"
python3 -B "$intake" inspect "$delivery"
review=$(python3 -B "$intake" bind-zip "$task" "$delivery" --declared-base "$declared_base" \
  --map 'old-folder/task_text.py=scripts/simulation/ar5_operator/task_text.py')
```

```bash
rid=$(printf '%s' "$review" | json_field review_sha256)
report=$(printf '%s' "$review" | json_field report_directory)
less "$report/REVIEW.patch"
python3 -m json.tool "$report/REVIEW.json"
```

核对原件摘要、任务和版本、增删路径、每个目标的前后 SHA、测试及影响。导入器不执行附件。需要测试时，在隔离的批准环境运行经审代码，保留命令和真实结果。人工审查通过后再执行：

```bash
receipt=$(python3 -B "$intake" accept "$rid" --approve "$rid")
printf '%s\n' "$receipt"
commit=$(printf '%s' "$receipt" | json_field commit)
git -C "managed-repos/$project" show --stat "$commit"
python3 -B "$intake" head "$project"
```

同一仓库中追加 `refs/heads/review/<任务号>` 和 `refs/vla/integration`，原 checkout 的 HEAD、index、已有修改保持原位。重复核准同一个审核号返回已有收据；同一基线的两个不同任务只有一个能原子推进集成引用。后续任务经 `head` 查询正式版本。验收与版本关联可从 `local-audit/external-updates/<审核号>/ACCEPTED.json` 找起。

## 本地 Codex 的改动如何加入同一链路

从当前正式 commit 新建独立 worktree，不动现场。沿用任务日志与测试流程。下面假定 `task` 是一个尚未批准其他更新的有效任务号，`work` 使用新的本地目录。

```bash
base=$(python3 -B "$intake" head "$project" | json_field base_commit)
repo="$(pwd -P)/managed-repos/$project"
work="$(mktemp -d)/source"
git -C "$repo" worktree add -b "dev/$task" "$work" "$base"
```

在 `$work` 修改、测试后，按实际文件逐项暂存并审阅，创建以 `$base` 为唯一父提交的普通任务提交。下面的审核沿用完全相同的 `REVIEW.patch → accept → release`。接受时保留该 Codex 提交的原 OID 和作者。一个任务若积累多次实验提交，可保留实验分支并在新工作树整理一个可审查的单父提交。

```bash
submitted=$(git -C "$work" rev-parse HEAD)
review=$(python3 -B "$intake" review-local "$project" "$task" "$submitted")
rid=$(printf '%s' "$review" | json_field review_sha256)
less "$(printf '%s' "$review" | json_field diff)"
python3 -B "$intake" accept "$rid" --approve "$rid"
```

## 构建、独立工位镜像及实际部署

`release` 从正式 Git 及其原审查凭证构建发布 ZIP；收到的网页 ZIP 一直保留为输入证据。默认工位映射支持本机 XR 与 GR00T，Ti5/IsaacLab 可用另行审查的 `--profile` 做离线发布。真实工位尚未登记的目标需要单独确定安装映射。真实运行入口、SDK、工位配置和厂商模型的受控绑定继续生效。

```bash
lab=$(python3 -B "$tool" init)
release=$(python3 -B "$web" release "$rid" --lab "$lab")
pkg=$(printf '%s' "$release" | json_field package_sha256)
released=$(printf '%s' "$release" | json_field release_record)
image=$(python3 -B "$tool" station-image "$lab" "$pkg")
planned=$(python3 -B "$tool" station-plan "$lab" "$pkg" --image "$image")
plan=$(printf '%s' "$planned" | json_field plan_sha256)
python3 -m json.tool "$(printf '%s' "$planned" | json_field plan_file)"
```

若 XR 与 GR00T 的改动需要一同部署，分别完成两个工程的评审，保留各自的 RID。把上面单仓的 `release=...` 一行换成下列命令，然后照常执行 `pkg=...`、`station-image` 和 `station-plan`。两仓共用登记的 91 项依赖锁。成包清单携带两个项目的提交和受审改动，返回 JSON 的 `reviews` 与 `commits` 可用于交接。任一仓已有较新正式提交时，先在该仓当前基线上复核本次任务。

```bash
release=$(python3 -B "$web" release "$xr_rid" --with-review "$groot_rid" --lab "$lab")
```

先审目标根和每条实际写入。下列命令的 `$image` 是刚生成的隔离镜像。在该镜像完成落盘及回读，实验需要时保存进程票据，最后回滚。生产工位部署应在获准的停机维护窗口重新针对真实目标制订、审阅计划；镜像计划和真实工位计划不可互换。本阶段未在真实工位执行该写入。[工位部署、进程验真与回滚](STATION_DELIVERY.md)

```bash
transaction=$(python3 -B "$tool" station-apply "$lab" "$plan" --image "$image" --maintenance-window CONFIRMED)
installed=$(printf '%s' "$transaction" | json_field id)
python3 -B "$tool" station-status "$lab" --image "$image"
# 在回滚前完成相应离线实验并保留其进程回执
python3 -B "$tool" station-rollback "$lab" "$installed" --image "$image" --maintenance-window CONFIRMED
```

## 训练服务器和实验结果如何回连

一份发布可在工作站生成跨机检查计划。对 GR00T 发布，用 `pipeline_evidence.py plan-release` 把受审发布 SHA 和提交并入训练指纹计划。工作站和服务器分别对同一计划执行 `fingerprint`。服务器的 roots 文件由获准操作者映射本机路径。用 `compare` 比对两端收据；一端缺失、两端均缺失或两端版本不一致，都不能记为训练端已就绪。若正式提交位于新评审分支，在独立工作树中测该提交，原运行工程继续留在其原位置。服务器的实际状态需要来自该服务器的回执。[两端可运行的具体命令](PIPELINE_EVIDENCE.md)

转换、训练、推理、评估分别记录自己的 run ID、输入数据或权重/分片、契约、配置及结果 SHA。用 `inputs` 在启动前计算输入摘要，子进程经 `station-ticket` 与 `attest_ticket` 证明正确安装的模块路径及文件字节，再用 `record` 和 `verify` 关联当前产物、退出结果与父阶段。只有磁盘资料时登记制品测量；需要进程或现场结论时核对对应回执。B 仿真的三视角/18 维状态、下一控制周期 16 维动作等约定有专门证据；真机缺右臂监督等问题需另行验收。[数据契约、分片及失败实验的记录格式](PIPELINE_EVIDENCE.md) · [既有受控实验入口](../experiments/README.md)

## 旧包、冲突和重试

| 观察到的拒绝 | 保留与处理 |
|---|---|
| 基线过时，即使选中文件没变 | 获取当前 `head`、新任务包和新任务号。已知历史基线的完整规范回件可在 `local-audit/external-updates/conflicts/` 查看旧提交上的真实 Diff 与当前各路径 SHA。让作者基于新版重做；原件和两次来源分别保存。 |
| 补丁上下文、前像或目标工位字节不符 | 逐项检查提交内文件、实际工位旧文件、未进入管理库的配置。保留差异，重新评审目标或恢复正确基线。 |
| reviewer 已接受另一个包，抑或正式开发与集成引用已分叉 | 保留两条 Git 历史，先在独立分支做显式协调并重新审查，再推进正式来源。通过额外复制源码目录无法解决提交祖先关系。 |
| 工位有未结束的安装事务、模块仍指旧路径或服务器缺证据 | 按工位收据的恢复流程完成或回退，重新生成计划；用新进程与新 run ID 取票登记。训练端缺原件时记录待补，保留失败。 |
