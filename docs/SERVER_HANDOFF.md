# 训练服务器接入与服务器端版本核验

## 本次真实左臂 Native 实验

以 [本机 · 训练端最小核查](../REPRODUCTION_GUIDE.md) 列明的实验、数据集和检查点为目标。服务器曾从独立部署目录加载 `serve_policy.py`，适配模块位于 Native 数据目录的 `training/`。管理副本已经归属到 GR00T 的 `ar5_vla/{native,service,offline_eval}`，不能拿这次重建提交代填历史 HEAD。下面交易流程和原仿真文件计划仍用于各自范围。

**首次开通只取证。** 在工作站生成指纹计划和可信 SHA，由授权服务器操作者在本站运行同一版工具。当前已经验证隔离副本的更新与回退路径。实际服务器当前的工作树、已运行进程、权重和空闲资源需该机器的回执。[历史实址和证据等级（受控）](../local-audit/final-acceptance/server/SERVER_LOCATIONS.md)

| 工作 | 实际源码接口 | 首次核查的对象 |
|---|---|---|
| 示教转换 | XR 的 `scripts/misc/export_ar5_b_lerobot.py`、`export_ar5_b_precomp_targets.py` 与 `check_ar5_b_n15_loader.py` | 历史仿真 B 在工作站转换，服务器消费导出的批次。若计划在服务器转换，同时为 XR 登记已有授权 checkout、原 episode 和标注。 |
| 微调 | GR00T 的 `scripts/gr00t_finetune.py`、`gr00t/experiment/ar5/data_config.py`、`gr00t/data/dataset.py` 和 `gr00t/utils/video.py`；通用包装器为 `scripts/finetune_ar5_batch.sh` | 核对实际解释器、依赖版本、批次、分区、基础模型和归一化。历史正式 argv 另有原件。 |
| 推理 | GR00T 的 `scripts/inference_service.py` 与 `gr00t/model/policy.py` | 锁 checkpoint 的 config、metadata、索引和全部权重分片；旧服务进程另取实际加载证据。 |
| 评估 | GR00T 的 `scripts/eval_policy.py` 与 `gr00t/utils/eval.py` | 登记验证集及样本数、模型、预测、指标、退出结果。历史六条留出逐条回执待补。 |

## 给 Codex 的三句话

1. “给本次训练任务生成服务器核查包，仅含 GR00T；告诉我交接 SHA 和服务器要运行的一条 observe 命令。” 如果转换也在服务器，选择两个工程。
2. “这是授权服务器返回的 `code.json`、`compare.json` 和 `inventory.json`。核对它们与本次签发包的关系，列出缺项。” 已留出任务和角色可复用日常研发指南的同一编号。
3. “把已通过审查的发布制品准备成训练服务器的候选版本，保留前一目录。给授权操作者 stage 命令与回退点。” 用户并不需要在两个目录之间手工复制源码。

## 首次只读取证

从完整管理根执行以下命令。输出目录必须全新。GR00T-only 配置符合本项目历史分工；省略 `--project groot` 会核 XR 与 GR00T 两仓。本机生成的参考取自当次正式集成 commit 的独立检出。

```bash
python3 -B scripts/server_handoff.py prepare --project groot --out "$NEW_PACKET"
```

经公司授权的渠道交付 `NEW_PACKET` 与同版本 `server_handoff.py`、`pipeline_evidence.py`、`run_provenance.py`，另行确认工具来源和工作站打印的交接 SHA。工具总在服务器管理方信任的位置调用。`roots.json` 为本机逻辑映射，例如 GR00T 单仓只需 `{"groot":"/authorized/repos/groot"}`。真实历史路径示例见受控文件，两仓模式另填 `xr`。工作站准备工具使用 Python 3.11+；服务器静态核查与进程回执支持已测试的 Python 3.10 及 Git，用流式 SHA-256 读文件，历史训练解释器由 inventory 单独测量。服务器操作者运行：

```bash
python3 -B "$TOOLS/server_handoff.py" observe "$PACKET" "$TRUSTED_SHA" "$ROOTS" --out "$NEW_RECEIPT"
```

需核对实际资产时，在同一命令末尾加 `--inventory "$SITE_INVENTORY"`。可选字段为 `python`（已知环境解释器绝对路径，或含 executable、required 的对象）、`batch`（例如 `batch:manifest.json`）、`base_weights`、`checkpoint`。checkpoint 含 weights、config、normalization 三个逻辑位置。批次与模型检查复用现有数据契约，流式读取大文件，应安排合适的磁盘 I/O 窗口。单文件模型选实际 .safetensors，分片模型选实际 .safetensors.index.json。原缓存若含软链接，显式映射获准物化的普通文件目录；缺文件写入回执。工具只读指定输入；新增结果写在所选独立输出目录。它既不导入业务模块也不启动设备、CUDA、训练或推理服务。

`code.json` 含两端同一可信计划、完整 commit/tree、入选文件和执行位；`compare.json` 给出逐项比较。`inventory.json` 的 measured 表示读取了指定内容，可以把批次 ID 与受信历史 ID 对照。模型首次采样如无既有可信 SHA，仅能建立当前观测，尚不能认证为历史权重。python 仅给路径时输出包版本和缺项，表示环境已测；需校验角色依赖时用 `{"executable":"/authorized/env/bin/python","required":{"torch":null,"av":null}}`。null 表示必须安装，字符串表示需匹配完整版本，缺少必需包返回 2，版本冲突返回 1。退出 0 表示所请求检查通过；1 表示不匹配或输入无效；2 表示缺原件。在工作站用 `python3 -B scripts/pipeline_evidence.py compare "$PACKET/reference.json" "$NEW_RECEIPT/code.json"` 复核返回结果。跨机资产转移仍由获授权人员负责。

## 受审制品到新版本目录

GPT/Codex 完成同一套源码审查与 `web_task.py release` 后，在工作站准备交接包：

```bash
python3 -B scripts/server_handoff.py prepare --project groot \
  --release "$APPROVED_ZIP" --sha256 "$APPROVED_RELEASE_SHA" --out "$NEW_PACKET"
```

工具复核发布 SHA、正式引用和接受收据。仅为选定且本次有变更的工程生成“父提交到受审提交”的增量 Git Bundle，同时锁定所选角色的代码指纹与工具 SHA。不会自动发送数据。首次同步需在服务器有经过批准的父提交；缺少仓库时保留 missing，由资产负责人提供已授权的基础副本并独立验出父提交后再继续。授权范围不要默认包括全部 Git 历史。跨过多次发布时按父提交次序应用已保存的交接包。若缺中间工件，先从受控备份恢复其经审批的前件，或重新核准较新的基础副本。

服务器的以下动作只在获准后执行，`NEW_SLOT` 应位于作业源目录之外：

```bash
python3 -B "$TOOLS/server_handoff.py" stage "$PACKET" "$TRUSTED_SHA" "$ROOTS" --out "$NEW_SLOT"
```

它在新目录从站内可信仓库建独立检出、移除克隆默认远端、验证 bundle 前件与目标、复用两端指纹比较，全部通过才生成 `install-state.json`、`roots.json` 和最终 `READY.json`。中途失败的目录没有 READY；保留用于排查，重试另起新目录。没有数据传输、修改原 checkout 或切换现有作业的命令。每次新作业显式在选定 slot 的对应仓库启动，在任务日志登记 `READY.json` 的 SHA、包号和解释器，并将 PYTHONPATH 绑定到该仓。实际消费数据、权重和结果按既有 `pipeline_evidence.py inputs / record / verify` 登记。[实验输入、执行及结果](PIPELINE_EVIDENCE.md)

**回退点为前一已验目录及其收据。** 新作业改选原 slot，先对原签发包执行 observe。已有作业按自己的原路径和收据继续运行；服务重启和调度器入口切换须另经现场授权。没有实际进程证据时，结果等级保留为磁盘源码或工件校验。历史服务器曾有 editable install 指向旧树。作业接入时，在实际导入需核验模块后、产生第一个样本前调用下方接口。每个训练 rank 或服务子进程独立登记，少一份则该进程来源待核。模块别名取自该进程的 sys.modules；必需模块应进入受审 release 的 files 清单，位于发行路径外的未接管模块须独立绑定。运行 ID 对应已有新实验目录。使用 `python -B -X pycache_prefix=本次新建空缓存目录`，并确认真实解释器和 argv。

```python
from server_handoff import attest

process_file = attest(packet_directory, trusted_handoff_sha, slot_directory,
                      experiment_directory, "train", required_modules, input_digests)
```

`attest` 在运行进程中重新比较选定源码与发布基线，核对真实模块来源与 SHA，复用已有进程收据。启动前的 `pipeline_evidence.py inputs` 产生 input_digests。将服务端生成的 `install-state.json` 与进程回执放入受控实验目录，在原有 stage spec 的 `execution.install_state` 和 `execution.process` 分别引用它们，并给出受审发布包、包 SHA、required_modules。工作站持有原包即可用 `record / verify` 做阶段关联；进程原始 slot 字符串随收据保留。已有脚本或旧进程尚未接入时，READY 只证明落盘。实际训练、推理和评估的进程钩子接入及 GPU 结果仍需服务器确认。

[实际离线演练的逐项结果](../local-audit/final-acceptance/server/CHECKS.json) · [训练端代码范围](SERVER_FINGERPRINT_PLAN.json)
