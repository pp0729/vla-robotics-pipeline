# 工位切换前的验收单

当前面板、单双臂、采集和 PICO 原服务仍在原路径。管理 Git 的[工位路由清单](STATION_ROUTE_LOCK.json)将本次实查的 97 个普通文件或符号链接与本机私有路径表绑定。行中有 XR 路径及旧基线匹配结果；其余项目以管理 Git 内的 SHA、类型和权限标识受控安装件。登记项目不等于已运行的项目。原始工程、配置位置和源码许可沿用工作站权限。

**现场操作者现在可只读核实。** 从完整管理根执行 `python3 -B scripts/release_lab.py station-preflight --image /`。输出给出实际管理 commit、清单摘要、条目数、每项字节与模式、当前源码归属及已有安装事务。读取采用登记的固定路径；命令不建账本、不访问设备或服务、不创建运行票据。若有人正升级、来源散列不符或指针改动，先查冲突。入口上存在的 shell 参数、临时自定义桌面、环境注入以及系统里未登记的命令仍需由操作者确认。完整本机材料见[路径与迁移清单](../local-audit/final-acceptance/station/FIELD_CHANGESET.md)。

| 用途 | 覆盖的调用链 | 切换前的核验要点 |
|---|---|---|
| 面板及单臂 | 应用菜单 → 控制台 ZIP 入口 → 面板及工程指针 → 当前面板；面板直开有独立单臂 fallback。左/右、仅臂/带爪分支均进入原 bounded。 | 同时核默认 shim 和曾允许的 launcher/Python 环境覆盖，运行票据分 panel、选中侧和该侧 PICO 输入子进程。保留原退出码、限时、速度/空间约束、互斥和返回面板。 |
| 双臂 | 面板的两种双臂分支从注册工程直接选 bounded，双臂脚本 → run_pair。Python spawn 启动左右 worker 和一个独立 PICO reader。 | 双臂父进程、双侧 worker、reader 都应有同一 run 的不同 PID/角色回执；每侧真实日志及退出仍要独立保留。 |
| 采集 | 菜单和用户桌面各一份启动文件，面板网页直达本地采集地址；用户服务、socket、enable 链接、current 链接及独立采集程序。 | 桌面打开可复用服务，也可在没有健康服务时自行作为采集进程。旧服务能应答 health 不能证明它有对应版本。预览/录制共享进程内的 camera_sources 和 recorder；按 episode 回验三视角、帧索引和机器人监督。 |
| 辅助及历史 | 面板分臂方向检查、PICO 保持唤醒服务；独立 Golden 桌面、原始归档、active-copy/work；9 个非当前面板目录、早期独立控制台。 | 方向检查和 PICO 服务各有单独进程角色。历史副本只登记原来字节和入口，保留可回退形式；未经该版专门的运行收据验收，不得混入当前运行。 |

**首笔单臂接管只对一个精确包生效。** 原运行文件和受控模型位置配置须在同一停止窗口事务内处理。首笔配方和完整 ZIP 已随工作站资料保存；从管理根可以在独立目录重建并制订镜像计划。

```bash
set -eu
tool=scripts/release_lab.py
folder=local-audit/final-acceptance/station
lab=$(python3 -B "$tool" init)
pkg=$(python3 -B "$tool" build "$lab" "$folder/first-release/recipe.json")
test "$pkg" = "$(sha256sum "$folder/first-release/release.zip" | cut -d' ' -f1)"
registration=$(sha256sum "$folder/single-enrollment.json" | cut -d' ' -f1)
image=$(python3 -B "$tool" station-image "$lab" "$pkg" --include-routes)
python3 -B "$tool" station-plan "$lab" "$pkg" --image "$image" --enroll-single "$registration"
```

检查 `plan_file` 的两个实际改变和七项受控源码锁；再按[工位原有安装和回滚命令](STATION_DELIVERY.md)在该镜像验证。源/配置旧字节、权限、父提交、已接受收据、整包、管理 Git 中的登记 SHA 或依赖有一项不符会拒绝。假如开发已推进，仅该固定祖先包可在明确首笔登记下作为中间安装；必须能从当前集成提交证明其祖先身份。随后按常规计划装最新包。首笔回滚恢复原源码字节与权限、撤去本次新增配置。每次回退均使用当下的活动事务 ID。退至首笔版本后，以刚生成的回退收据继续回退，可恢复接管前原工位。达到最早保护状态时再次回退会被拒绝；失败 run 会继续保留。

**正式启用前还有一次现场决定。** 本机准备的 8 个文件候选 Diff 只在目标函数已有输入检查、实际 import 之后和设备 I/O 前追加进程取证；已核候选可编译，未安装。这些内容与首笔源码归属接管分开验收。发布负责人须先审代码来源、可写入口和配置、管理 Git 路由清单更新、运行目录权限以及下列进程门的继承。需要迁移的受保护 shell、桌面、服务和采集安装件应在专门的停机窗口按逐项前像另行接入；当前统一工具保持原有保护。[本机候选校验](../local-audit/final-acceptance/station/candidate-fingerprints.json)

1. 操作者选业务，由 `python3 -B scripts/release_lab.py station-run-prepare LAB PKG --image TARGET --receipt ID --run-id EXP-本次编号 --workflow dual` 一次签发整组票。可选 `console`、`left`、`right`、`dual`、`capture`、`pico`、`frame`。工具原子新建 0700 的 run 目录，按需写入 0600 角色票及 PREPARED.json，输出目标、事务、包、管理 commit 和解释器参数。本步骤只备妥票据；进程真正接入需由获准运行入口在启动时使用输出参数并核对实际回执。13 种角色的预期模块见清单的 `roles`。以绝对路径传递 `VLA_RUN_DIRECTORY`，让子解释器能从管理员审查的工具目录加载 `station_routes`。保持 `-B` 和每次特有的 `-X pycache_prefix=<EXP绝对路径>/pycache`。进程调用 `attest_before_io(role)`；缺票、错源、旧事务均须阻止该进程继续。CI/部署时核实 import 解析的取证助手与管理仓相符。
2. 同一次双臂场次需要 supervisor、两侧 worker、reader 四种票。再次返回面板或新开会话生成新 run。继承套接字的服务和桌面客户端可能是不同的 run/PID；以服务自己的实际活动收据核对，并将其会话号写入采集记录。若桌面进程自行提供服务，应按两个角色分别取证。子进程由 multiprocessing spawn 重启解释器，验收实际继承的 Python 参数和缓存根。
3. 得到停机授权后，核对原控制资源释放、操作员在场、现场安全流程和旧入口可恢复，先进行进程与设备身份检查。随后由现场负责人按原规程分别验左、右、双臂及三相机；是否允许有动作由该次现场授权决定。每项保留角色回执、运行日志、操作者反馈及失败。实时跟随、绝对精度、抓放、数采完整性分别验收。
4. 任何一项缺证据时保存失败 run，按原规程停止本次进程，释放资源后恢复旧事务、旧入口和必要服务激活状态，重新运行只读清单检查。历史基线继续分别保留 P07 场次、左右单臂候选和 Golden 归档的证据等级；回退不删除试验或采集目录。

[现有工位基线及实测项目](../BASELINES.md) · [本轮本机实测步骤](../local-audit/final-acceptance/station/replay_enrollment.py)
