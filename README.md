# 双臂机器人 VLA 项目

## 从仿真到真机

| 选择主线 | 复习与查证 | 复现或继续开发 |
| --- | --- | --- |
| **仿真 VLA** | [本机 · 九项验收与保存位置](protection/20261214-simulation/RESTORE_VERIFICATION.md) · [示教和四批训练集](protection/20261214-simulation/DATA_VERIFICATION.md) · [PICO 与 15 场抓放](protection/20261214-simulation/CONTROL_VERIFICATION.md) | [独立目录复算第一条示教](REPRODUCTION_GUIDE.md#sim-check) · [训练、服务和实验](experiments/README.md#sim) |
| **真机 VLA** | [Native 输入输出](docs/PIPELINE_EVIDENCE.md) · [本机 · 30 条质检至 28 条训练](CLOSEOUT_AUDIT.md#episodes) · [V8 现场证据和版本](BASELINES.md) | [部署版本与恢复](protection/20261214-closeout/RESTORE_VERIFICATION.md) · [工位接入边界](docs/STATION_ACCEPTANCE.md) |
| **Sim-to-Real** | [同一条主线的接口变化](PROJECT_OVERVIEW.md#sim-to-real) · [真机遥操继承](archive/chatgpt/CHAT-003/TELEOP_VERSION_LINEAGE.md) · [26 篇原笔记](knowledge/NOTES_MAP.md) | [代码归属](docs/GIT_PROJECTS.md) · [新任务](docs/GPT_DAILY.md) · [本机 · 训练端缺件](MISSING_EVIDENCE.md) |

仿真已用备份独立复算 34 条示教。15 场左臂自主抓放是历史仿真结果。真机 V8 有至少一次抓取反馈。两套训练权重均待服务器取证。详细证据和恢复树限本机或授权副本查阅。

## 12 月真机 VLA 归档入口

**左臂 Native 已有 28 条示教转换、微调终端摘录、训练集回放和真机执行记录。V8 至少一次抓取成功，完整入管及人工介入情况待核。** V11 有最后一批运行记录，V13 是最新交付，自主预检失败。新开发使用正式集成引用，工位未切换。

| 要查什么 | 入口 |
| --- | --- |
| 正式源码、三个标签、版本边界 | [两仓登记](docs/GIT_PROJECTS.md) · [下一次开窗](PROJECT_CONTEXT.md) · [真机契约](docs/PIPELINE_EVIDENCE.md) |
| 原包、现场证据与每版源码 | [本机 · CHAT-005](archive/chatgpt/CHAT-005/IMPORT_MANIFEST.md) · [本机 · V1–V13](protection/20261214-git/VERSION_MAP.tsv) · [本机 · 代码逐项归属](protection/20261214-git/SOURCE_MAP.tsv) |
| 数据、恢复及剩余工作 | [本机 · 原增量核查](CLOSEOUT_AUDIT.md) · [本机 · 保护与复验](protection/20261214-closeout/RESTORE_VERIFICATION.md) · [本机 · 训练端补证](REPRODUCTION_GUIDE.md) · [本机 · 任务记录](work-logs/TASK-20261214-001.md) |

下文 12 月 3 日阶段性结论按当时的调查范围阅读。

覆盖 GR00T N1.5、PICO 与 MuJoCo 仿真、LeRobot 转换、模型评估、珞石 AR5 真机遥操及三视角采集。2026-12-03 已建立正式本地 Git 管理。标有“本机”的入口需要完整工位或授权恢复副本。

日常网页研发从[一页操作指南](docs/GPT_DAILY.md)开始。真实工位的入口、回退与现场验收见[工位切换清单](docs/STATION_ACCEPTANCE.md)；授权训练端采样和版本对照见[服务器交接](docs/SERVER_HANDOFF.md)。[本机 · 本次验收与独立审查材料](local-audit/final-acceptance/RESULTS.md)

## 开始一次网页 GPT 或本地 Codex 研发

| 手头的任务 | 入口 |
|---|---|
| 开新的 GPT 聊天，指定工程、目标和批准的文件 | [统一项目上下文](PROJECT_CONTEXT.md) · [可复制提示词](docs/GPT_DEVELOPMENT_PROMPT.md) |
| 收到源码、补丁或 ZIP，或要接收本地任务提交 | [从签发到审查、提交与发布](docs/WEB_DEVELOPMENT.md) |
| 核实一个版本是否真正部署、运行或已经回滚 | [工位发布和进程版本核验](docs/STATION_DELIVERY.md) · [本机 · 离线验收原件](local-audit/web-workflow/VALIDATION.md) |
| 核对训练服务器的代码；追溯转换、训练、推理及评估 | [两端指纹与实验血缘](docs/PIPELINE_EVIDENCE.md) |

## 第五阶段常用入口

| 我想做的事 | 从这里开始 |
|---|---|
| 画出整个系统，沿数据流和控制流读源码 | [本机 · 架构图](knowledge/MODEL_AND_DATA.md#m01) · [本机 · 15 个模块](knowledge/README.md) · [本机 · 个人读码与自测](knowledge/STUDY_ROUTE.md) |
| 从症状追到代码与现场证据 | [本机 · 16 个故障案例](knowledge/CASES.md) · [本机 · 119 个问题的学习索引](knowledge/ISSUES.md) · [本机 · 26 篇既有笔记映射](knowledge/NOTES_MAP.md) |
| 查研发历史、代码版本、实验及成果 | [本机 · 时间线](DEVELOPMENT_TIMELINE.md) · [代码版本](docs/GIT_PROJECTS.md) · [本机 · 实验](experiments/README.md) · [本机 · 里程碑](MILESTONES.md) |
| 开始研发、验证发布或恢复 | [日常 Git](docs/DAILY_GIT.md) · [开发到运行的流程](docs/RELEASE_WORKFLOW.md) · [本机 · 离线验证收据](local-audit/phase5/VERIFICATION.md) · [本机 · 完整工程复现](REPRODUCTION_GUIDE.md) |

站内技术章节含内部源码与现场证据，归入受控资产。可迁移的管理 Git 保存[章节及校验目录](docs/LEARNING_SOURCES.tsv)，完整工作站保留原材料。

## 普通 Git 检出即可使用

| 用途 | 入口 |
| --- | --- |
| 看当前能力和验收范围 | [项目状态](PROJECT_STATUS.md) · [系统范围](PROJECT_OVERVIEW.md) · [变更记录](CHANGELOG.md) |
| 查独立研发副本和受审提交 | [工程、分支与标签](docs/GIT_PROJECTS.md) · [资产位置](docs/LOCATIONS.tsv) |
| 开始下一次修改 | [日常 Git 指南与完整示例](docs/DAILY_GIT.md) · [协作规范](AGENTS.md) · [任务模板](work-logs/TEMPLATE.md) · [实验模板](experiments/TEMPLATE.md) |
| 查哪些文件能提交、查历史编号 | [资产分层](docs/ASSET_LAYERS.md) · [管理仓库逐文件清单](docs/MANAGEMENT_FILES.txt) · [去标识的历史编号目录](docs/HISTORY_CATALOG.tsv) |
| 规划独立介质保全 | [备份、验真和恢复](docs/MEDIA_BACKUP_PLAN.md) |

## 本机或授权存储恢复后可使用

下列相对路径相对于**完整管理目录**。从 Git 单独克隆时需按[位置表](docs/LOCATIONS.tsv)接回相应资产。

| 用途 | 受控入口 |
| --- | --- |
| 核对本轮提交、Diff 与实测容量 | [管理初始提交和清单](local-audit/phase4/MANAGEMENT_COMMIT.md) · [XR 逐文件审查](local-audit/phase4/xr/) · [其他工程审查](local-audit/phase4/repos/) · [最终容量实测](local-audit/phase4/media/CAPACITY_FINAL.json) · [排除和大文件审查](local-audit/phase4/ASSET_REVIEW.md) |
| 查看和恢复 BL 对象 | [基线与部署保护对象](BASELINES.md) · [基线文件](BASELINE_MANIFEST.md) · [备份实物](BACKUP_MANIFEST.md) · [恢复检查](RESTORE_VERIFICATION.md) · [复现指南](REPRODUCTION_GUIDE.md) · [运行环境](environment/RUNTIME_ENVIRONMENT.md) |
| 检索研发历史 | [时间线](DEVELOPMENT_TIMELINE.md) · [问题](ISSUE_INDEX.md) · [版本](VERSION_HISTORY.md) · [决策](DECISION_LOG.md) · [里程碑](MILESTONES.md) · [待补](MISSING_EVIDENCE.md) |
| 追到会话、附件或证据 | [证据索引](EVIDENCE_MANIFEST.md) · [编号映射](SOURCE_ID_MAP.tsv) · [五窗原卷](archive/chatgpt/INDEX.md) · [跨窗关系](archive/chatgpt/CROSS_CHAT_INDEX.md) |
| 查源码、技术手册或实验 | [本机工程登记](REPOSITORIES.md) · [26 篇原知识库](docs/KNOWLEDGE_INDEX.md) · [实验入口](experiments/README.md) · [342 个运行目录](experiments/RUN_INDEX.tsv) |
| 原始盘点 | [资产清单](ASSET_INVENTORY.md) · [Git 状态](GIT_STATUS_REPORT.md) · [历史调查](HISTORY_RECOVERY_REPORT.md) · [风险](RISK_REPORT.md) · [当时计划](NEXT_ACTIONS.md) |

全局目录登记 372 项研发事件、119 个技术问题、191 项版本或代码变更、1,739 个证据号。真实抓放、离线验证和阶段保护按各自证据验收。可迁移的索引只保留编号、记录类型、来源数及查询位置。
