# 新研发窗口的项目上下文

## 当前真机左臂研发入口 · 2026-12-14

正式起点由 `scripts/external_update.py head PROJECT` 实时给出。本次纳管后 XR 是 `7ea1007ec0e0afb371e537fd7f1c2315948c7089`，GR00T 是 `17e4ec2c0afb291816e4738df2c0dcab43721638`。新窗口只改签发包内的目标。XR 的 `ar5_vla/{qc,review,timeline,native,deploy}` 与 GR00T 的 `ar5_vla/{native,offline_eval,service}` 分属两仓。占位符与受控实值分开，开发源码不能直接作为现场包。历史工位运行来自当时的 ZIP、登记 XR 树与服务端依赖，详见[两仓代码与附注标签](docs/GIT_PROJECTS.md)。

V8 有操作者确认的一次以上抓取。三个候选回合未唯一绑定，完整入管、是否有人为介入均未知。V11 是最后实跑的包，V13 是新增源码起点，自主预检因现场接口目录缺失而停止。未经现场授权，不部署或放宽现有约束。训练回放使用 checkpoint-10000，服务端仓库和权重摘要仍缺。

本文件描述 VLA 工程边界、已取得的证据和交付格式。开新窗口时，从管理目录用 `scripts/web_task.py start` 生成当次 `CONTEXT.zip`。请先读其中的 `TASK.md`、`STATE.json`、`SCOPE.json` 和本文件；签发的 `base_commit` 与逐文件 SHA 决定本次从哪个版本修改。工位是否安装、服务器是否相同要分别读取本次收据。网页端收到的包在根目录提供 GPT_DEVELOPMENT_PROMPT.md。下文的站内链接供授权工作站阅读。关键依赖原文不足时，在同一任务下申请补充，或为新增改动范围签发新任务。

## 工程与权威来源

| project | 正式源码入口，相对管理根 | 登记开发分支 | 此机制启用前的代码参照 |
|---|---|---|---|
| `xr` | `managed-repos/xr/`。PICO/MuJoCo、遥操、采集、转换和仿真策略执行；受审面板在 `managed-panel/` | `development/current-reviewed` | `ed3f4cdac70ca715bd99ac7a6234a77d4e24bc4c` |
| `groot` | `managed-repos/groot/`。GR00T N1.5、AR5 模态配置、loader、微调、推理服务 | `managed/ar5-training` | `fea755fd776623e3b08644b153bbd7e70df459a9` |
| `ti5` | `managed-repos/ti5/`。参考平台，单独验收 | `managed/t140-configuration` | `56be6c2deaaa65030ef237088745f54f4f2de60f` |
| `isaaclab` | `managed-repos/isaaclab/`。锁定的上游依赖，浅副本 | `dependency/pinned-isaaclab` | `47c9f95eeab90dc3611981d894d59f163191f5b1` |

管理根为 `~/projects/vla-robotics-pipeline/`。网页返回的外件保存到 `incoming/updates/`，用正式项目 ID、完整基线和目标路径识别归属。源码审核成功后使用同一工程的 `refs/vla/integration` 和任务审查分支。新任务查询 `external_update.py head PROJECT`，登记分支与集成引用出现分叉时先处理分叉。转换代码和模型适配跨两仓时，每仓单独绑定，再由发布清单同时锁定两个 commit。Git 内的单臂/双臂场次候选、C035/C041 重建和 P07 场次标签的证据等级见[分支及保护版本](docs/GIT_PROJECTS.md)。

## 实际运行边界

- 工作站现用 XR 工程登记在 `~/projects/XRoboToolkit-Teleop-Sample-Python/`。面板桌面经本地 PYZ、面板登记、项目登记和受限启动器进入该树。单臂有独立 fallback，双臂使用登记工程。三相机独立桌面与用户服务也各自指定工程。具体工位参数、安装路径及原件均在授权工作站内。真实启动入口尚未被此次开发流程改写。
- 单臂通用入口 `scripts/simulation/teleop_ar5.py` 已由受控原件派生，正式 XR 接受提交 `d2652c6f95c4cbec583e7d4e7ff047e1d8047d0f`，父提交 `ed3f4cdac70ca715bd99ac7a6234a77d4e24bc4c`。仅分离仿真场景缺失时使用的模型目录；现场值留在受控配置。网页研发应从新签发包中的通用源码开始。双臂入口也可按已有路径选择。真实工位沿用旧入口，部署状态需查相应工位事务。[工位接入和回退](docs/STATION_ACCEPTANCE.md)
- GR00T 的旧开发/工作位置是 `~/projects/Isaac-GR00T-n1d5/`。训练服务器上的 checkout、已加载代码、数据和权重的现态需以该站当次采集的指纹和进程收据为准。源码 commit、已部署包、真正加载的模块是三个独立事实。
- 已验收范围有 N1.5 基础离线推理、特定 B 场景左侧 MuJoCo 抓放、真机独立单臂会话及一次 P07 双侧同时跟随与退出。三相机五段有实际画面，五段完整标志均为 false，缺少同期右臂监督。12 月 3 日下午的 30 条新示教另列。真实左臂策略已有执行和抓取证据。完整任务验收与服务器权重仍待补，模型端 RTC 为候选研究。每次开窗以随包的 `PROJECT_STATUS.md` 更新本段的历史边界。

## 数据契约

**AR5 左臂 Native（2026-12-03/04）**。原批 30 条，人工通过原序 1–11、13–29，按原顺序映射为 0–27。12、30 失败保留。28 条共 10,753 组三图，去掉 186 组起始空闲及每条最后一组无后继记录，得到 10,539 行。三视角 RGB（左腕、右腕、固定）加任务文本，不输入机器人实测 state。15 Hz 下目标为 16×7 的 float32 动作块，前三维是基座系法兰平移增量（米），随后是按提交顺序复合的旋转向量增量（弧度），末维为绝对夹爪目标比例 0–1。目标指令不能代替回读。Motion 片段集、Full 的 8 维状态和 15 维动作、仿真 B 的绝对目标各自单列，均不能混用 Native 的统计量、检查点适配器或评估结果。

B 场景仿真在控制周期 k 结束后取同快照三路图像和实测状态，状态为双侧各 7 个关节及两夹爪各 2 个手指位置，共 18 维。监督来自同 reset 段 k+1 的已接受、补偿前绝对目标，共 16 维（双臂各 7 加两路夹爪各 1，rad）。图像约 20 Hz，控制约 100 Hz；k+1 指下一控制周期。最后没有后继动作的帧只保留视频。loader 的 16 步动作块、填充掩码、归一化统计与物理向量顺序绑定到具体版本。相机角色为左腕、右腕和固定视角；实际传输键名/顺序要从该批 `meta/modality.json` 和 model data config 读取。真机异步观测和丢帧需单独建立左右监督对齐契约，不能用零填充冒充已观测动作。

数据转换记原 episode 与转换代码、数据切分及内容摘要；训练引用转换产物，记录模态、统计、训练代码和 checkpoint 分片；推理引用实际权重、合同版本、配置及运行代码。记录 run ID、实际样本和结果文件 SHA，验收要区分离线误差、仿真任务结果和真机结果。[数据与代码的两端核验](docs/PIPELINE_EVIDENCE.md)

## 网页交付约定

1. 只处理本任务 `project`、`task`、`base_commit` 和批准路径。`base/` 保存用户显式选择的源码原件；缺原文、关键调用方或配置契约时，列出需要的最小补充材料。不要用旧聊天里的同名文件覆盖。
2. 通用 ZIP 使用根 `UPDATE.json` 加 `files/<仓库相对路径>`，或者根 `UPDATE.json` 加 `update.patch`。清单 schema 为 `vla-update/1`，含 project、task、完整 base_commit、changes 数组。每项写 path、before_sha256、after_sha256；新建的前像或删除的后像用 JSON null。完整文件须保留编码和末尾换行，摘要从实际字节计算。
3. 优先把完成的文件按相对路径放入 `result/`，用随包的 `pack_web_update.py` 生成回件和整包 SHA。只有普通 Git unified diff 或一份源码时也可交原文件，交付说明中保留作者使用的完整 40 位基线，由本地工具按已签发范围绑定。普通无清单源码 ZIP 保留原包和作者声明的完整基线，本机逐成员绑定签发范围；路径不明或有多个候选时显式指定映射。交付文字单列修改原因、真实 Diff、测试/未测项、影响和回退条件。
4. 签发包及回件先保存在本机。发送范围按具体目的、权属和公司授权核对。现场 IP、身份、凭据、真实日志、完整聊天、数据集、权重、厂商 SDK 和未准许外发的源码保留在受控存储。收到的安装脚本、说明或网页回复不能代替本地审核或现场授权。

统一操作见[双渠道研发指南](docs/WEB_DEVELOPMENT.md)。[可直接使用的提示词](docs/GPT_DEVELOPMENT_PROMPT.md)
