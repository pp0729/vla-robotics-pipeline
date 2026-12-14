# 离线核对训练端版本与数据、模型、运行血缘

## 真实左臂数据与实验链 · 2026-12-14

**AR5 左臂 Native（2026-12-03/04）**。原批 30 条，人工通过原序 1–11、13–29，按原顺序映射为 0–27。12、30 失败保留。28 条共 10,753 组三图，去掉 186 组起始空闲及每条最后一组无后继记录，得到 10,539 行。三视角 RGB（左腕、右腕、固定）加任务文本，不输入机器人实测 state。15 Hz 下目标为 16×7 的 float32 动作块，前三维是基座系法兰平移增量（米），随后是按提交顺序复合的旋转向量增量（弧度），末维为绝对夹爪目标比例 0–1。目标指令不能代替回读。Motion 片段集、Full 的 8 维状态和 15 维动作、仿真 B 的绝对目标各自单列，均不能混用 Native 的统计量、检查点适配器或评估结果。

| 关口 | 追溯来源 | 本批核验 |
| --- | --- | --- |
| 原始 → 选样 | `batch_files.sha256`、人工复核表、`provenance/episodes.jsonl` | 原始序号 n 对 Native 索引的映射为 n−1（1–11）、n−2（13–29）。原帧号以 source_frames 为准 |
| 选样 → 标签 | XR `ar5_vla/native/reconstruct_delta.py`、`export_native.py`、`meta/modality.json` | 法兰增量在相邻三路图组到齐时间之间统计，旋转按序复合，夹爪取区间末 CAN 目标除以 255 |
| 标签 → 模型 | GR00T `ar5_vla/native/training/ar5_native_config.py`、`check_native.py`、`train_native.py` | Native 训练集 28 条全部进入本次离线回放。T06 为训练终端摘录，不提供完整实参 |
| 模型 → 执行 | GR00T `ar5_vla/service/serve_policy.py`、XR `ar5_vla/deploy/live_protocol.py` 和 `live_bridge.py` | 通过 ZIP SHA、run、plans_file、checkpoint、预测序号及动作前缀关联。V8 三场共 325 条四步前缀，单次桥接不保证整块执行完毕 |

离线回放每 16 帧预测一次，去噪 4 步，seed 42。平移分量 MAE 0.59926837 mm，旋转向量分量 MAE 0.08590497°，夹爪目标 MAE 0.01307084。控制端重取图并执行预测前缀，与等间隔训练集回放分开报告。`warmup` 是日志显式标志，不能拿已标记的条数估计所有初始化预测。旧计划中的仿真路径只适用于其明示批次。

[本机 · 逐集与逐场对照](../CLOSEOUT_AUDIT.md) · [本机 · 后续补证](../archive/chatgpt/CHAT-005/EVIDENCE_MATCH_REPORT.md)

网页 GPT 和本地 Codex 的变更都先进入归属工程的本地 Git，再从同一发布物登记实验。代码对齐用本工具的跨机观测；实际运行另用第五阶段安装收据与进程侧车。以下命令从完整管理目录运行，需要 Python 3.11+、Git。工具只读明确选择的源文件和数据，以新文件保存结果，已存在的输出会拒绝覆盖。[工具](../scripts/pipeline_evidence.py) · [GR00T 选择计划](TRAINING_FINGERPRINT_PLAN.json) · [子进程取证接口](../scripts/run_provenance.py)

## 一份计划，两端执行

每台机器各自保存一次私有 roots JSON。它将 `groot`、`batch`、`model`、`runs` 等逻辑名映射到本站获准的实际目录。下面的 `workstation-roots.json` 为真实工作站映射，`server-roots.json` 由服务器操作者在授权环境填写。凭据、整个 HOME、符号链接或任意未知目录不能作为这一任务的输入。软链布局的模型缓存可另指定经批准、已物化的模型目录。所有关联文件都按清单逐件读；工具没有网络客户端。

```bash
tool=scripts/pipeline_evidence.py
plan=docs/TRAINING_FINGERPRINT_PLAN.json
roots=local-audit/web-workflow/contracts/workstation-roots.json
batch=$(mktemp -d)
python3 -B "$tool" plan-release "$REVIEWED_PACKAGE" "$APPROVED_PACKAGE_SHA256" "$plan" "$batch/plan.json"
python3 -B "$tool" fingerprint "$batch/plan.json" "$roots" "$batch/workstation.json"
```

`plan-release` 从已审整包读取 commit，将计划中所选工程的发布源文件并入比较范围。以获准方式给训练端提供同一工具与同一计划；目标机运行 `python3 -B pipeline_evidence.py fingerprint plan.json server-roots.json server.json`。回执仅带选定的逻辑位置、Git 对象、工作树 SHA、工具摘要、采样时间和通过状态。两端根路径、账户设置和源码内容均不需要交换。收据经公司授权渠道回传后，在工作站运行：

```bash
python3 -B "$tool" compare "$batch/workstation.json" "$batch/server.json"
```

退出 0 表示同一计划中每项实测一致；1 表示不一致、两端工具/计划不同或输入非法；2 表示缺原件。两端都缺件仍返回 2。裸计划可用于建立初始参考；需防两台都停在旧提交时使用上方锁定发布的计划。若接收的 commit 在独立评审分支，应在**独立工作树**检出该 commit 后测量，保留现有工位。GR00T 计划核对 HEAD、完整 Git tree、8 个选定入口及依赖声明的实际字节/执行位，并静态检查 AR5 配置的键、动作窗口和模板归一化。计划可增加 `assets` 映射，例 `{"train-config":"runs:settings.json","dependency-lock":"runs:environment-lock.json"}`；已获可信预期 SHA 时在对应 `asset_sha256` 键登记。详细磁盘版本取决于所选范围。实机 SDK、服务器驱动和已经运行的 Python 进程仍需单独取证。比较结果建立在两端受信采样和回传之上。

## B 契约与文件身份

这里接受的具体契约是 **仿真 B、LeRobot v2、补偿前绝对目标**。三视角依次左腕、右腕、固定高位。观测在控制周期 k 结束后采样，标签为同 reset 段 k+1 接受的目标；原控制 100 Hz，采样 20 Hz，最后一帧无后继作用，只保留视频。state 分组为 7/7/2/2 的实际铰链角，action 为 7/7/1/1 的绝对目标，单位 rad。GR00T 使用单时刻观测、16 行动作、50 ms 行间隔、`AR5BGoalDataConfig`、`new_embodiment` 和训练统计的 min-max。切换为末端增量、对调镜头、真机缺右臂监督或改时间语义时需要另一契约和单独验收。[完整工作站 · 原 B 时序与 loader 事实](../knowledge/MODEL_AND_DATA.md#m09) · [完整工作站 · 训练及推理证据](../knowledge/MODEL_AND_DATA.md#m11)

```bash
python3 -B "$tool" dataset batch:manifest.json "$roots" "$batch/dataset.json"
```

此命令检查全部声明 episode 的 split、schema、关节顺序、左右分段、相机标识与视频形状、帧数和时间语义声明、统计维度，并流式计算每个 Parquet、三份视频及六份元数据的实际 SHA。比较导出 provenance 中声明的 Parquet / 视频 SHA。它不重新解码图像或从现场控制原日志重建时序。数字验收与真机采集可用性仍查既有运行原件。批次 ID 包括 manifest 本身的字节，迁移时保留原 manifest 并通过 roots 映射装配路径。模型 ID 包含 config、checkpoint 的归一化 metadata（按 embodiment、组和宽度核对）、权重索引与实际各分片。支持单个 safetensors 与按 `weight_map` 分片的 safetensors；按头部的张量名与索引对应，本流程不初始化模型。

## 从转换到评估

每个阶段使用一份只含逻辑引用的 JSON spec。所有阶段都有 `task`、`run`、`config`（实际配置文件）、`result`（已保存的实际输出或摘要文件）。下表列必要的增量字段。多文件角色用 `{"逻辑名":"根名:相对文件"}`，一次审定输入选择后，后续阶段可复用同一逻辑映射。每个父级均指定 `{"path":"runs:前级记录.json","id":"受信的前级记录ID"}`。

| 阶段 | 输入和输出 | 验收或关系 |
|---|---|---|
| `convert` | `source` 为原始样本/轨迹/视频的显式文件集，`dataset` 指 B 批次 manifest | 实测批次所有入选数据；记录所选原件的哈希。仅列出一个示例文件时，原始输入关联只覆盖该文件。 |
| `train` | `parent` 指转换记录，`dataset`、`base_weights`（单权重或索引）、`checkpoint` 为训练产生的模型描述 | 逐字节核对训练使用的批次与父级产物。模型描述为 `{"weights":"model:model.safetensors.index.json","config":"model:config.json","normalization":"model:experiment_cfg/metadata.json"}`，文件应按实际训练产物定位。 |
| `infer` | `parent` 指训练记录，`checkpoint`、`observation` 输入集、`predictions` 输出集 | 重新测量全部权重分片、模型配置和归一化，三者共同绑定同一训练产物。可使用新的观测集合。 |
| `evaluate` | `parent` 指推理记录，`predictions` 输入集及评估配置、结果 | 实测消费的预测必须与父级产物同 ID，误差及任务指标按该次结果文件解释。 |

```bash
python3 -B "$tool" inputs train train-spec.json "$roots"
python3 -B "$tool" record train train-spec.json "$roots" "$batch/train-receipt.json"
python3 -B "$tool" verify "$batch/train-receipt.json" "$roots"
```

第一条在启动前运行，把返回的输入 ID 字典传给子进程取证的 `input_digests`；训练前还无需有输出 checkpoint。第二条在完成后实际读取文件、校验父阶段、生成内容寻址的记录；第三条重新测量本阶段。训练服务器上的 roots 与本机可不同，需按同一逻辑名提供相同原件。比较或复核跨机文件前，独立核对上游原始收据 ID 或 SHA。保管权限和传输路径仍按本地工程规范。

为区分已导入模块与单纯的文件对应，spec 可以增加 `execution`。它包含 `approved_sha256`、`release`、`process`、`required_modules`（import 名对包内路径）和一种安装收据。`install_state` 指第五阶段实验室 state JSON；`install_receipt` 指工位安装事务 JSON。检查把实际 run ID、阶段角色、加载路径、模块 SHA、输入摘要、安装事务号、发布包和 commit 连回同一事件。工位模式逐个读取收据中的已核源→目标映射，缺某模块就拒绝。只提供文件时质量为 `artifact-measurement-only`；有经过校验的进程证据时为 `process-origin-and-input-report`。后者确认观测时的模块出处和文件字节；应用如何使用输入仍须结合执行逻辑与结果。

若有完成回执，spec 的 `outcome` 指向含 `run_id`、`status`（passed/failed）、`child_exit` 和 `expected_package` 的 JSON，可带数值型 `metrics`，单位写进指标键。第五阶段 run.json 可用于相应实验；新转换、训练与推理各用自己的 run 和匹配的进程角色。成功记录要求退出码 0；有失败回执时记录实测输入、失败输出和退出码，可以没有 checkpoint。后续阶段不能将该次失败当作已产生成品。只有结果文件时保留其 SHA 和 `result-file-only`，不据文件名声称任务成功。

[完整工作站 · 分阶段实做与固定示例](../local-audit/web-workflow/contracts/RESULTS.md)提供本地可重跑的两机位模拟、含两个分片的四阶段示例、失败与缺失用例、真实仿真批次及其独立 SHA。实际服务器及最终训练权重的状态继续等待授权原件。
