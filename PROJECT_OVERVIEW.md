# 工程范围与系统链路

研发链分为仿真模型与真机工位两条路径。两者共享 PICO 输入与一部分映射、工位逻辑；机器人执行、相机驱动、状态反馈和验证条件随平台而变。

| 环节 | 已使用的实现与输入输出 | 可查证位置 |
| --- | --- | --- |
| 示教与仿真 | PICO/OpenXR 输入经相对运动映射、坐标变换和工作空间约束，在 MuJoCo B 场景中生成遥操目标；采三视图、状态和控制记录 | [本机 · 仿真知识库](docs/KNOWLEDGE_INDEX.md) · [本机 · XR 工程](REPOSITORIES.md) |
| 仿真训练数据 | B 格式按后续控制周期配对；LeRobot/GR00T 适配将状态、动作和图像送入 loader。11-18 新 B 批次有 28 条训练、6 条验证示教 | [本机 · 训练与 loader 原件](experiments/README.md) |
| 模型与评估 | 官方 N1.5 复现、微调、离线数值评估、仿真动作执行和批量抓放各有独立 run。checkpoint 名、权重文件摘要、服务器训练日志分开登记 | [本机 · 里程碑](MILESTONES.md) · [本机 · 历史缺口](MISSING_EVIDENCE.md) |
| 工位遥操 | 桌面控制台登记工作树、SDK 与工位；单双臂入口分别取得控制资源。双臂读取同源 PICO 输入、各侧执行/回读和检查退出；夹爪各自通过腕口 CAN | [本机 · 实际入口、源码、进程与端口](archive/chatgpt/CHAT-004/CURRENT_ENGINEERING_STATE.md) · [本机 · 受保护版本](BASELINES.md) |
| 真机数据 | 两只腕部 Gemini 305 与固定 D435i 写入 AVI、帧索引及轨迹切片；软件按主机时戳配组。12-02 五次都含左臂轨迹，缺同期右臂监督信号 | [本机 · 逐段检查](archive/chatgpt/CHAT-004/REAL_ROBOT_DATASET_AUDIT.md) |

待验收的工程接口是从真机图像、状态及动作生成可训练样本，以及在真机运行自主策略并按任务验收。实时控制模式 `RtCommandMode` 是机械臂 SDK 接口。模型端 RTC（Real-Time Chunking）的采用、训练产物及现场部署仍需相应源码、配置和运行原件。实验和保护检查均以各自记录的输入范围为准。
