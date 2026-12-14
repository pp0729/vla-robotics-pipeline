# 本地独立研发 Git 副本

## 2026-12-14 · CHAT-005 原件与正式代码

本次保留原开发分支和原运行树，两个仓库均通过既有 `review-local` 和 `accept` 衔接 `refs/vla/integration`。下一任务由 `python3 -B scripts/external_update.py head xr` 或 `head groot` 返回的 `base_commit` 决定起点。普通目录中的旧 HEAD 继续保留。网页工作从新签发包开始，不再修改 Downloads 或 releases 下的副本。

| 仓库 | 正式集成提交和单父提交 | 收录范围 |
| --- | --- | --- |
| XR | `7ea1007ec0e0afb371e537fd7f1c2315948c7089` ← `d2652c6f95c4cbec583e7d4e7ff047e1d8047d0f` | `ar5_vla/{qc,review,timeline,native,deploy}` 共 23 个 Python 文件，工位侧选最新 V13 交付作为开发起点 |
| GR00T | `17e4ec2c0afb291816e4738df2c0dcab43721638` ← `fea755fd776623e3b08644b153bbd7e70df459a9` | `ar5_vla/{native,offline_eval,service}` 共 6 个 Python 文件，服务脚本跨 13 包共用 |

两仓各有 `review/TASK-20261214-001`。增量提交一律使用实际审查日。附注标签指向**事后重建的代码视图**，历史链顺序以交付物证据和版本号组织，不推断原作者的 Git 父子关系。集成提交从正式父树单独纳入选定文件，不合入历史试错分支。两仓热路径的最新代码与重建末端同路径同字节，另外增加受控装配说明。

| 版本及证据等级 | 两库同名附注标签 | XR 重建提交 |
| --- | --- | --- |
| V8 · 至少一次抓取，三场候选 | `field-associated/chat005-v8-grasp-code` | `8b65972ebf1f18fac264ad0ff77b731356c4144e` |
| V11 · 7 场实跑 | `field-associated/chat005-v11-run-code` | `a9676bf4dbe38c97fffcb29f601d84790071b84b` |
| V13 · 最新交付，自主预检失败 | `candidate/chat005-v13-code` | `d1cba9a3f7c112fc7c3a8985a6281f32c285c764` |

三个 GR00T 附注标签共同指向 `a08870f4646272c3dec09d82e87bc64df486f2de`。XR 其他十版用 `reconstruction/chat005-vN`（N 取实际版本整数），另保留 Motion、Full、Native 重建点。GR00T 保留 Full 与 Native 重建点。`candidate/chat005-log-fix-not-installed` 对应归档中的日志补丁，只应用在 XR 隔离索引，未进入集成或实机。

工作站 17 包共 116 个直接 Python 成员，62 种字节（XR 51、GR00T 11）。V4/V10/V12 新增 12 种，嵌套 ZIP 另有 3 种，合计 77 种（XR 66、GR00T 11）。全部映射到 Git，当前维护其中 29 种。38 种原字节直接相同，38 种把设备、主机或批次等值换为位置明确的 `__AR5_*__` 源码占位符，1 种历史 Motion 脚本仅做空白规范化。原件一律按原 SHA 保全。受管代码供审查、继续开发，含占位符的源码须与受控材料在独立目录结合后再验收，不可直接拿到现场运行。

[本机 · 逐成员映射](../protection/20261214-git/SOURCE_MAP.tsv) · [本机 · 版本及现场映射](../protection/20261214-git/VERSION_MAP.tsv) · [本机 · 全部重建与集成提交](../protection/20261214-git/COMMITS.tsv) · [本机 · 恢复结果](../RESTORE_VERIFICATION.md)

## 12 月 3 日初始纳管记录

`station:managed-repos/` 是完整本地管理目录中的路径。此表可随管理 Git 迁移；需要独立副本或授权备份才能读取列出的对象。所有新提交和附注标签在本次审查时创建；提交树表达受审源码，原始运行日期、工位参数和现场验收沿用对应基线及证据号。

| 副本及分支 | 实际 HEAD | 历史和本期变化 |
| --- | --- | --- |
| `station:managed-repos/xr/` · `development/current-reviewed` | `ed3f4cdac70ca715bd99ac7a6234a77d4e24bc4c` | 继承 XR 的 101 个原提交，新建 5 个审查提交；运行必需但含工位信息的文件在受控卷。 |
| `station:managed-repos/groot/` · `managed/ar5-training` | `fea755fd776623e3b08644b153bbd7e70df459a9` | 继承 12 个原提交；被忽略的两份源码前版与提交内原件相同，复用既有 commit。 |
| `station:managed-repos/ti5/` · `managed/t140-configuration` | `56be6c2deaaa65030ef237088745f54f4f2de60f` | 继承 8 个原提交。原工作树有可复核的两行 USD 缓存配置改动，形成独立候选提交。 |
| `station:managed-repos/isaaclab/` · `dependency/pinned-isaaclab` | `47c9f95eeab90dc3611981d894d59f163191f5b1` | TI5 上游依赖，保留实际依赖的原提交和 1,988 个树路径，独立仓库为浅快照；完整历史留在上游原仓。 |

## 分支、标签和证据等级

| 对象 | 标签 | 对应的实际 commit | 如何解读 |
| --- | --- | --- | --- |
| xr | `reconstruction/c035-release-code` | `072391db0cf1bbaaf68099b79bb075b46cba25d9` | C035 发行件的 5 个目标中，4 个完整通过源码入库审查；受控内容按 SHA 回指。 |
| xr | `reconstruction/c041-golden-code` | `d62aa87f057b65fb970cde55d15e0059fc7e39a1` | C041 是事后 Golden 封存件，本标签指向其源码子集；170 项原包仍在保护卷。 |
| xr | `candidate/20261202-left-code` | `74eee8d84fcba1df0a56c4d44e99ed251aadb656` | 左独立单臂候选，绑定 B-1202-L 的参数和会话。 |
| xr | `candidate/20261202-right-code` | `74eee8d84fcba1df0a56c4d44e99ed251aadb656` | 右独立单臂候选，绑定 B-1202-R 的参数和会话。与左候选同一代码 commit。 |
| xr | `field-associated/p07-dual-code` | `f6bcf7310680390d0cd9a5598f1bcc08da6867a5` | B-P07 的六个已装目标中五个纳入代码提交；另一目标按受控原件校验。实机证据限该次双侧跟随和退出。 |
| xr | `baseline/current-reviewed-code` | `ed3f4cdac70ca715bd99ac7a6234a77d4e24bc4c` | B-WORK 的代码视图。147 个未跟踪路径中 86 个纳入、61 个留在保护卷。README 的可迁移文本替换 10 处绝对主目录。 |
| groot | `review/groot-ar5-training-20261203` | `fea755fd776623e3b08644b153bbd7e70df459a9` | 已核工程源码，最终训练权重另管。 |
| ti5 | `review/ti5-inherited-20261203` | `3520e96e23ee22a7cd58db20b8058232f0a0087b` | 改动前的真实上游继承点。 |
| ti5 | `review/ti5-usd-cache-candidate-20261203` | `56be6c2deaaa65030ef237088745f54f4f2de60f` | 改动后的候选；本轮没有启动 Isaac 或训练。 |
| isaaclab | `dependency/isaaclab-pinned-20261203` | `47c9f95eeab90dc3611981d894d59f163191f5b1` | 精确依赖提交，保留浅历史边界。 |

XR 的 C035→C041 是档案重建分支；单臂共享候选→P07→当前受审代码为另一条支线。原有分支、日期和源码实物仍可对照，独立库无远程目标。可用以下只读命令检查标签附注、两个 tag 的具体差异。

```bash
git -C managed-repos/xr log --graph --decorate --oneline --all
git -C managed-repos/xr show --no-patch candidate/20261202-left-code
git -C managed-repos/xr diff --stat candidate/20261202-left-code field-associated/p07-dual-code
git -C managed-repos/ti5 diff review/ti5-inherited-20261203 review/ti5-usd-cache-candidate-20261203
git -C managed-repos/groot show --stat --oneline HEAD
git -C managed-repos/isaaclab rev-parse --is-shallow-repository
```

## 还原运行所需资料

73 个场景资源、厂商 SDK、PICO 和两侧工位/夹爪/相机配置、启动器、安装事务及现场日志保存在 B/C 层。源码剔除了含内部工位详情的整件，无法单独由代码标签重建可运行工位；完整静态恢复从第三阶段保护卷开始。原上游已提交的 461 条模型与附属路径保留历史对象身份，管理副本及备份仍属受控材料。GR00T/TI5 的既有 Git LFS 指针及本机已取得的对象在各副本分别登记。

本机详细证据在 `station:local-audit/phase4/xr/` 和 `station:local-audit/phase4/repos/`。可查逐路径归类、Git log、refs、提交的真实 Diff、LFS、依赖、继承历史例外和静态验证。其他未建独立开发 Git 的厂商 SDK、旧面板与部署工具按工位资产目录管理。
