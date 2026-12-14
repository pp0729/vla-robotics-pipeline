# 工程范围与系统链路

<a id="sim-to-real"></a>
## 复习主线与接口变化

从 [GR00T 复现记录](protection/20261214-simulation/restore-check/research/work-notes/projects/gr00t-n15/validation-record.md) 进入 [PICO 人工抓放](protection/20261214-simulation/CONTROL_VERIFICATION.md)，沿 [原始观测 → 两种转换 → 四批训练清单](protection/20261214-simulation/DATA_VERIFICATION.md) 读到 [11 月新 B 批](experiments/README.md#sim)，再查 [仿真到真机代码谱系](archive/chatgpt/CHAT-003/TELEOP_VERSION_LINEAGE.md) 和下文真实左臂链路。

| 边界 | 11 月 MuJoCo B | 12 月真机 Native |
| --- | --- | --- |
| 遥操 | PICO 位姿、相对映射、双臂 IK、仿真执行器 | 沿用输入和部分映射，接入真机回读与 SDK，后期直接跟随。以启动链判断 IK 是否参与 |
| 观测 | 左腕、右腕、高位 RGB，任务文本，18 维实测铰链角 | 三路 RGB 与文本，未输入实测机器人 state |
| 监督 | 20 Hz 取图，观测周期 k 对应 100 Hz 的 k+1。模型学习补偿前的 14 个绝对臂关节和 2 个绝对夹爪目标 | 15 Hz，基座系法兰平移增量、旋转向量增量与绝对开度比例 |
| 推理与执行 | 16×16，模型页同步等待，左臂执行、右臂保持。服务参数指向新 B checkpoint-20000 | 16×7，真实控制桥接入左臂。Native checkpoint-10000，现场证据按 V8 等版本查阅 |

后续开发从两仓 `refs/vla/integration` 的当前值开任务。读取恢复目录、历史工作树和原 ZIP 只用于比对。更换场景或机器人时先重新核对相机顺序、坐标、时钟、归一化和执行器语义，再核对同一训练批次的服务与权重。

## 2026-12 · 真实左臂链路

示教与时序核查 → 人工复核 → Native 转换 → GR00T N1.5 微调 → 训练集回放 → 三相机预览与任务文本 → 服务预测 → 工位控制桥 → SDK 与腕口 → 新一轮观测。右腕提供输入，动作只针对左臂及左爪。

**AR5 左臂 Native（2026-12-03/04）**。原批 30 条，人工通过原序 1–11、13–29，按原顺序映射为 0–27。12、30 失败保留。28 条共 10,753 组三图，去掉 186 组起始空闲及每条最后一组无后继记录，得到 10,539 行。三视角 RGB（左腕、右腕、固定）加任务文本，不输入机器人实测 state。15 Hz 下目标为 16×7 的 float32 动作块，前三维是基座系法兰平移增量（米），随后是按提交顺序复合的旋转向量增量（弧度），末维为绝对夹爪目标比例 0–1。目标指令不能代替回读。Motion 片段集、Full 的 8 维状态和 15 维动作、仿真 B 的绝对目标各自单列，均不能混用 Native 的统计量、检查点适配器或评估结果。

工位按原 ZIP、面板和受限入口加载左臂控制，模型服务来自训练端的独立部署目录。V8 对接收到的预测使用四步前缀。用户确认至少一次抓取，原始日志无法唯一识别回合或独立证明完整落位。V11 有最后批次实跑，V13 自主预检失败。详见 [代码位置与契约](docs/PIPELINE_EVIDENCE.md) 及 [本机 · 源码证据](archive/chatgpt/CHAT-005/EVIDENCE_MATCH_REPORT.md)。

研发链分为仿真模型与真机工位两条路径。两者共享 PICO 输入与一部分映射、工位逻辑；机器人执行、相机驱动、状态反馈和验证条件随平台而变。

| 环节 | 已使用的实现与输入输出 | 可查证位置 |
| --- | --- | --- |
| 示教与仿真 | PICO/OpenXR 输入经相对运动映射、坐标变换和工作空间约束，在 MuJoCo B 场景中生成遥操目标；采三视图、状态和控制记录 | [本机 · 仿真知识库](docs/KNOWLEDGE_INDEX.md) · [本机 · XR 工程](REPOSITORIES.md) |
| 仿真训练数据 | B 格式按后续控制周期配对；LeRobot/GR00T 适配将状态、动作和图像送入 loader。11-18 新 B 批次有 28 条训练、6 条验证示教 | [本机 · 训练与 loader 原件](experiments/README.md) |
| 模型与评估 | 官方 N1.5 复现、微调、离线数值评估、仿真动作执行和批量抓放各有独立 run。checkpoint 名、权重文件摘要、服务器训练日志分开登记 | [本机 · 里程碑](MILESTONES.md) · [本机 · 历史缺口](MISSING_EVIDENCE.md) |
| 工位遥操 | 桌面控制台登记工作树、SDK 与工位；单双臂入口分别取得控制资源。双臂读取同源 PICO 输入、各侧执行/回读和检查退出；夹爪各自通过腕口 CAN | [本机 · 实际入口、源码、进程与端口](archive/chatgpt/CHAT-004/CURRENT_ENGINEERING_STATE.md) · [本机 · 受保护版本](BASELINES.md) |
| 真机数据 | 两只腕部 Gemini 305 与固定 D435i 写入 AVI、帧索引及轨迹切片；软件按主机时戳配组。12-02 五次都含左臂轨迹，缺同期右臂监督信号 | [本机 · 逐段检查](archive/chatgpt/CHAT-004/REAL_ROBOT_DATASET_AUDIT.md) |

上表为 12 月 3 日上午以前的工作。真实部署仍待完整任务的独立验收。实时控制模式 `RtCommandMode` 是机械臂 SDK 接口。模型端 RTC（Real-Time Chunking）的采用、训练产物及现场部署仍需相应源码、配置和运行原件。实验和保护检查均以各自记录的输入范围为准。
