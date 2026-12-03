# 从受审 Git 更新到工位运行收据

网页包和本地 Codex 变更先经过同一工程的代码审查。构建器从正式 Git commit 取字节，生成带清单的发布 ZIP。收到的附件、开发库 checkout 和已安装的工作树是三个不同的位置。工位继续使用原启动路径，更新器将获准发布的文件按清单投影到已注册的位置。完整模板、原机指纹和试验收据只在授权工位访问。[上一阶段的发布工具](RELEASE_WORKFLOW.md) · [原有启动器与工位迁移边界](../local-audit/phase5/STATION_MIGRATION.md) · [本机受控工位配置](../local-audit/web-workflow/station/profile.json)

## 已接管的范围

- 工位适配支持 XR 工程的普通已审源码、受管面板源码，以及本机 GR00T 源码。XR 的 `managed-panel/` 投影到当前登记的安装面板。Ti5、IsaacLab、服务器部署路径、厂商 SDK、工位配置及新建项目目录需要另行定义并审查各自的安装配置。
- 更新器验证当前正式集成来源、包内 Git blob 和执行位、上一部署源码点、工位旧文件 SHA。所有从上次源码点变化的路径都须由包覆盖或是 Git 中明确删除的文件。新增普通文件可落在已有父目录，删除以旧 SHA 锁定。包声明的网页审查号、工程、任务、父提交、树及逐项变化须与本机接收收据和 Git diff 一致。一个包同时引用另一项目的受审更新时，工具依该项目的精确 review/TASK 引用查找原始接收记录，复核 REVIEW 的 SHA、原附件与差异、父提交和树，并把所有已核审查号登记在 verified_reviews。联合发布的新配方可用 additional_reviews 将所有副工程的审查详情锁进 ZIP；显式锁项不全或错绑时会拒绝。
- 每次计划、安装及确认都复核登记的 20 个工位入口和 91 个外部资产锁，包括 73 件场景资源、SDK、PICO、左右工位、采集和解释器。还核对双层面板/项目位置指针和采集 `current` 的链接文字。受保护的入口只允许以相同字节和权限参加校验；要变更启动器或真实工位参数时，应在独立迁移任务中更新本机配置。
- 版本状态给出实际已映射的文件集合和磁盘指纹。该收据覆盖列明的文件、入口和锁项。实际子进程自行登记已加载模块。数据集、真实标定、权重分片及模型输出另凭各自的受控摘要接入实验记录。

## 先在独立恢复目录检查一次

在完整管理目录执行。把 `lab`、`pkg` 设为已经用 `release_lab.py build` 建成的本地发布目录与整包 SHA。网页导入提交的配方还需含 `source_review`。正规网页任务工具会从真实接收收据填写该字段。临时恢复目录内的设备文件和启动程序只参与静态校验。

```bash
set -eu
tool=scripts/release_lab.py
: "${lab:?请先设置已构建发布包的私有目录}" "${pkg:?请设置受审发布包的 SHA-256}"
image=$(python3 -B "$tool" station-image "$lab" "$pkg")
plan_json=$(python3 -B "$tool" station-plan "$lab" "$pkg" --image "$image")
plan=$(printf '%s' "$plan_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["plan_sha256"])')
printf '%s\n' "$plan_json"
```

打开 `plan_file` 检查目标根、每个源码到落盘路径的映射、权限、旧／新 SHA、增加与删除、绑定、前一收据及包 SHA。计划包含恢复目录的真实路径和 inode；换目标必须重新生成并审核。以下命令在上述独立恢复目录进行安装与回退。

```bash
receipt_json=$(python3 -B "$tool" station-apply "$lab" "$plan" --image "$image" --maintenance-window CONFIRMED)
receipt=$(printf '%s' "$receipt_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
python3 -B "$tool" station-status "$lab" --image "$image"
python3 -B "$tool" station-rollback "$lab" "$receipt" --image "$image" --maintenance-window CONFIRMED
```

真实部署必须由有权限的人在确认停机、全部相关会话退出并且可回退的维护窗口执行。目标显式选 `--image /`，管理根也必须是原登记位置。应在该目标重新生成计划并检查真实磁盘差异。工具在所有改写操作期间持有原左右控制锁，并确认采集 service 和 socket 均已 inactive；会拒绝仍从已登记工作树运行的 Python 进程。检查不自动停止任何服务。不同工位的设备占用、后台程序、启动器的环境覆盖以及维护期无人另起进程，仍需授权操作人确认。更新器不启动硬件、训练或采集，现场验收另行记录。

持久账本在 `local-audit/web-workflow/station-runtime/`，演练时在独立镜像的 `.release-control/`。单写锁和前态比较保护并发操作。变更前保存前后字节对象，原子替换每个普通文件，完整复验后才提交整笔安装收据。多文件就地安装期间读取者必须停用。若中断，全部后续操作会指出 pending；在原维护窗口用 `station-recover "$lab" --image "$image" --maintenance-window CONFIRMED`。未提交事务恢复前态；其间若有别的写入导致陌生 SHA，会保留现场待核。同一已完成计划重复执行返回原收据。

## 将运行子进程与本次安装绑定

取得当前 `station-apply` 或恢复已登记版本后的 `station-rollback` 收据。为本次实验生成唯一 run ID，使用已部署且属于该发布物的模块。下面的命令假设该包包含 XR 的 `task_text.py`，进程以 `ar5_operator.task_text` 名称导入它。

```bash
python3 -B "$tool" station-ticket "$lab" "$pkg" --image "$image" \
  --receipt "$receipt" --run-id "$run_id" --role data-converter \
  --module ar5_operator.task_text=xr/scripts/simulation/ar5_operator/task_text.py
```

在授权运行目录中创建与 `run_id` 同名的新目录并保存输出 ticket。启动新 Python 子进程时加 `-B -X pycache_prefix=<本次绝对run目录>/pycache`，此缓存目录须为空或尚未创建。旧代码生成的原目录 pyc 因而不会参与导入。服务或转换程序在**实际导入模块后、产生第一条样本前**调用下面的接口。启动时将受审工具目录加入 Python 导入位置。子进程核对当前活动事务、目标文件集合、模块来源及在盘 SHA、Linux 进程开始时刻与激活时间；同一系统启动中接近到无法区分先后的时钟 tick 也会拒绝。

```python
from station_delivery import attest_ticket

sidecar = attest_ticket(management_path, ticket, run_directory, input_digests=input_sha256)
```

回执沿用 `vla-process-origin/1`，另带源码组合、发布清单及依赖指纹。它证明受核进程看到的文件与出处。需要证明与执行完全相同的源码字节时，使用第五阶段已验证的“读取、哈希、编译同一份缓冲区”方式。无法接入回执的旧进程保持“已安装、该运行待确认”。原现场启动器的进程登记需要在后续获准的接入窗口启用。本期真实验证使用独立恢复镜像中的只含任务文字的项目模块。[离线工位收据与复演](../local-audit/web-workflow/station/VERIFICATION.md)
