# 管理项目变更

## 2026-12-14 · TASK-20261214-002 仿真链路恢复与专项验收

- [本机 · 仿真验收](protection/20261214-simulation/RESTORE_VERIFICATION.md)复用原工程、Git 和环境卷，补齐受控数据、控制日志、交接件与本地转换环境。
- 补入仿真、真机与迁移三个导航入口。独立复算最后 34 条仿真转换，逐场读取历史回放，保留权重、评估及当时运行树的证据边界。

## 2026-12-14 · TASK-20261214-001 真机资产正式纳管

- 导入 CHAT-005，原始版本补齐至 V1–V13，补入训练终端、V8 操作者反馈和 V13 预检失败。原证据与事后重建分开保留。
- 延续两仓集成引用，登记 77 种 Python 内容和单独的候选日志补丁。正式维护 29 个 Python 文件。见 [Git 版本及边界](docs/GIT_PROJECTS.md)。
- 独立恢复数据、部署源码、现场日志、旧卷依赖和 Git 对象。[本机 · 验收](RESTORE_VERIFICATION.md)。未切换工位，未连接服务器，完整抓放和权重仍待补证。

## 2026-12-03 · 单臂源码归属与工位、训练端接入准备

- 在正式 XR 集成引用登记单臂通用源码。保留现场原件、独立配置、Git 父树和等价检查。[本机 · 来源与验收](local-audit/final-acceptance/adoption/ADOPTION.md)
- 给网页任务增加直接收件、核准、镜像试装回退和结项入口；登记工位新旧入口、现场验收顺序和服务器离线对照程序。[日常操作](docs/GPT_DAILY.md) · [本机 · 独立审查实物](local-audit/final-acceptance/RESULTS.md)

## 2026-12-03 · 网页 GPT 与本地 Codex 共同研发

- 开窗时生成带准确代码版本、获准路径和文件哈希的上下文包，外部源码、补丁、ZIP 和本地提交统一受审。[用户指南](docs/WEB_DEVELOPMENT.md)
- 扩展已有发布工具，关联受审 Git 提交、工位计划、安装事务、进程回执及回滚。新增训练端离线对照和分阶段数据/模型收据。[验证原件](local-audit/web-workflow/VALIDATION.md) · [本次任务](work-logs/TASK-20261203-004.md)

## 2026-12-03 · 第五阶段研发闭环与技术学习

- 增加不可变发布配方、进程内来源记录和可复演的安装/回滚试验。[流程](docs/RELEASE_WORKFLOW.md) · [本机 · 实验收据](local-audit/phase5/VERIFICATION.md)
- 建立 15 个模块的阅读入口、91 项原问题的传播链索引和 26 篇原笔记映射，附个人读码及答辩作业。[本机 · 技术学习](knowledge/README.md) · [本机 · 任务记录](work-logs/TASK-20261203-003.md)

## 2026-12-03 · 第四阶段本地 Git 管理

- 管理仓库以显式清单建立首个本地提交。逐文件 SHA 和提交审计写在本机 `local-audit/phase4/MANAGEMENT_COMMIT.md`。可用 `git rev-list --max-parents=0 main` 独立定位初始提交。
- 研发分支与版本标签建立在独立管理副本，现用工程保留原有状态。[Git · 版本登记](docs/GIT_PROJECTS.md)
- 新增分层清单、资产位置目录、审查脚本、任务编号工具与独立介质计划。本轮验证本地工件与恢复方法。见[本机 · 第四阶段任务](work-logs/TASK-20261203-002.md)。

## 2026-12-03 · 第三阶段本地工程保护与档案整合

- 为 C035/C041、两次独立单臂候选、P07 成功场次及当前工作区登记五个保护对象。源码、未提交差异、未跟踪运行文件、外部依赖、现场日志和 Git 对象已有受控副本。[本机 · 基线入口](BASELINES.md)
- 从保护卷在新目录恢复工程和用户态运行环境，进行了无设备的字节、Git、资源和语法检查。[本机 · 工程检查](RESTORE_VERIFICATION.md) · [本机 · 环境检查](environment/RUNTIME_ENVIRONMENT.md)
- 将四窗独立事件、前期仿真/训练、Git 对象和后续现场场次纳入全局编号。历史发布或安装、操作者反馈、离线复测和真实运动分级引用。[本机 · 时间线](DEVELOPMENT_TIMELINE.md) · [本机 · 版本](VERSION_HISTORY.md) · [本机 · 证据](EVIDENCE_MANIFEST.md)
- 建立本地管理仓库、研发导航和增量日志规则，索引既有 26 篇 work-notes。本阶段没有研发仓库提交、远程配置变更、推送或真机操作。

[本机 · 第三阶段任务](work-logs/TASK-20261203-001.md)
