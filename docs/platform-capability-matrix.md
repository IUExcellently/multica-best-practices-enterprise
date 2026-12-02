# Multica 平台能力矩阵

2026-11-27，Asia/Shanghai。分类按子能力填写，原生读面与写入行为分别给结论。证据级别 E1 为官方资料，E2 为本机安装包或命令帮助，E3 为实际工作区只读观察，E4 为授权环境行为验证。E3 的已验证范围以相应操作为限。V0 无 E4 证据。

| 组件 | 当前实况 | 边界 |
| --- | --- | --- |
| Desktop | macOS Bundle 版本及构建号均为 `0.13.0` | 已安装，本次桌面端可读 |
| Server | 桌面端登录到官方托管端并显示工作区数据，精确版本 `unknown` | 未见可靠构建号接口或管理员回执 |
| CLI | Desktop 内置 `0.13.0`，提交 `35b54a374`，系统 PATH 未找到独立 `multica` | 可调用内置二进制读取帮助 |
| Daemon | 桌面 Runtimes 中本机 Daemon 在线，报告 CLI 0.13.0；本地 Daemon 日志有 0.13.0 启动版本 | 当前 Daemon 独立构建号 `unknown`，UI 版本字段标为 CLI |
| Runtime | Desktop 注册在线且显示私有：Codex 0.142.5、Claude Code 2.1.310、Kiro 3.3.0、Qoder 1.0.46，分别与本机版本命令一致 | 此次未启动测试 Run |
| 宿主与配置 | macOS 27.2 arm64，Desktop 命名 profile 指向官方服务 | 服务侧开关、有效业务权限与 MCP 能力仍需逐项探测 |

| 能力 | 分类及证据 | 复用、补足与待验操作 |
| --- | --- | --- |
| Agent 管理 | 原生支持且已验证（E3 目录可读）；原生支持但尚未验证（E2 创建、更新、权限） | 复用实体与访问配置；验最小身份 CRUD、归档及拒绝 |
| Squad 管理 | 原生支持且已验证（E3 小队列表）；原生支持但尚未验证（E2 成员管理、角色变更） | 复用 roster 和 Leader；验成员可见性与管理权限 |
| Issue 创建与分配 | 原生支持但尚未验证（E1/E2，`issue create/assign`） | 保留平台 Issue；验 Backlog、权限、分配副作用和查重 |
| Issue Blockers / 任务依赖 | 原生支持但尚未验证（E1/E2，`--blocked-by` 与 `--blocked`）；成功依赖需要额外工程组件 | 验阻断、去环、取消前置及迟到回传；用验收证据判成功 |
| 自动唤醒 | 原生支持但尚未验证（E1/E2，`issue wakeup` 与依赖唤醒） | 验单次、过滤、离线与多因触发；融合层只受理合规动作 |
| Squad 交接 | 原生支持但尚未验证（E1/E2，`--handoff-mode leader/direct`） | 复用 Leader 路由；验 direct 与默认唤醒是否叠加、失败回流 |
| 事件通知 | 原生支持但尚未验证（E1/E2，Inbox、Wakeup，`inbox list`）；外部通知可通过现有 Skill 实现 | 原生 Inbox 优先；授权后才启飞书，跨通道发送去重另做 |
| Run 生命周期 | 原生支持但尚未验证（E1/E2，`issue runs` 等） | 复用排队、历史和错误；验状态、Runtime 绑定、Run 归属 |
| 任务取消与恢复 | 原生支持但尚未验证（E1/E2，`cancel-task/rerun-task`）；跨任务业务恢复需要额外工程组件 | 验取消及重试，补旧任务隔离、对账和状态恢复；rerun 有独立语义 |
| Git Worktree | 原生支持但尚未验证（E1/E2，local resource `--execution-mode worktree`）；缺失时可通过脚本或 MCP 扩展 | 首选平台 worktree；补路径所有权、分支回收与同 SHA 校验 |
| 项目资源隔离 | 原生支持但尚未验证（E1/E2，project resource 与运行目录）；强隔离需要额外工程组件 | 复用绑定/工作目录；凭据、文件和出站隔离由宿主落实 |
| 运行时权限 | 原生支持且已验证（E3 Runtime 显示私有）；原生支持但尚未验证（有效 ACL/拒绝）；需要额外工程组件（宿主） | 复用访问与运行令牌；实测操作权限和运行进程边界 |
| Skills | 原生支持且已验证（E3 Workspace Skills 目录）；原生支持但尚未验证（注入与执行） | 复用原生分发、名册和回执；验全局规范真实读取和隔离 |
| 审批控制 | 原生支持但尚未验证（普通操作界面确认）；企业审批需要额外工程组件 | 生产/迁移/外发的原生强审批证据不足；交 Git/CI/人工授权 |
| 成本及运行统计 | 原生支持且已验证（E3 UI 有运行时间、次数、Token/费用维度及未上报提示）；实际 Token 完整性当前不可行或证据不足 | 复用统计，不上报记缺失；跨工作包预算与限额由融合层计量 |
| 平台探测和 Provider 路由 | 可通过脚本或 MCP 扩展 | 首选一次性诊断脚本与轻适配器，达到可靠性要求后才自动派发 |

## 0.13.0 与当前安装的差异

Desktop 与内置 CLI 同为 0.13.0，已确认对应版本有 Issue Blockers/依赖唤醒和 Squad 直属交接入口。对照 0.12.1 的发布资料时，这两项按 0.13.0 官方发布记录评估，较早部署与回移植变种仍需探测。当前 Server 精确版本未知，故无法判定完整部署是否与 0.13.0 标签同构。原生 blocker 的终结包含取消或移除，直接提及及回复可能绕过分配等待，企业成功证据是独立条件。

## 取证方式

- 安装版本取自 `Info.plist`、内置 CLI `--version` 和各工具 `--version`。CLI 帮助在本机只读执行。默认 profile 和 Desktop profile 的 CLI 状态观察均返回 stopped，进程检查受执行沙箱限制，且命名 profile 的工作区只读请求退出 2。活动 Daemon 以桌面 Runtimes 实际读取为准。
- 桌面端只读查看 Agent 列表、Squad 列表、Skills 目录、Runtime 详情与 Analytics。统计页面可见现有 Run 未上报用量的提示。内部对象 ID、账号、日志正文和统计数值未入文档。
- [0.13.0 发布](https://github.com/multica-ai/multica/releases/tag/v0.13.0) · [0.12.1 发布](https://github.com/multica-ai/multica/releases/tag/v0.12.1) · [官方更新日志](https://multica.ai/changelog) · [固定版本 CLI 指南](https://github.com/multica-ai/multica/blob/v0.13.0/CLI_AND_DAEMON.md)
- [Issue 与依赖](https://multica.ai/docs/issues) · [分配](https://multica.ai/docs/assigning-issues) · [Squad](https://multica.ai/docs/squads) · [唤醒](https://multica.ai/docs/issue-wakeups) · [Inbox](https://multica.ai/docs/inbox)
- [Runs](https://multica.ai/docs/tasks) · [项目资源](https://multica.ai/docs/project-resources) · [Daemon](https://multica.ai/docs/daemon-runtimes) · [Skills](https://multica.ai/docs/skills) · [安全模型](https://multica.ai/docs/security-model) · [统计](https://multica.ai/docs/analytics)

复审沿用 V0 取证等级。官网及帮助可证明 Direct 和 Skills 导入候选入口。单一 Desktop Skill 能否完成装配仍待验证。[自主实施矩阵](fallback-strategy.md) · [安装生命周期](install-lifecycle.md)

## V1 本地实施证据

当前实现的探测脚本能读取 Desktop、内置 CLI 及 Runtime 版本。Daemon 的 CLI 默认 profile 返回 stopped，精确版本和 Server 构建号未知；旧桌面会话的历史观察仍按 E3 保存，不外推到这个 profile。CLI 帮助只证明候选子命令，目标权限/健康和实际行为未知时真实 Registry 不开放写入。

合成环境已验证原生优先、Hybrid 原生终态加成功门、自主依赖门、独立 Reviewer、断点回读和 Git 隔离。真正的 Blockers、授权装配、三核心 Runtime 实际加载以及正式 CI 仍需独立验证。[V1 证据与用法](v1-mvp.md)

V1.5 本机 CLI Help 已核对工作区/服务作用域参数、Issue scoped list/read/write、Run 与完整评论读面、Agent/Squad/Skill 装配入口及原生 Blockers 参数。CLI 入口的存在与 LIVE 行为分别记录。[V1.5 验收矩阵](v1.5-pilot.md#live-01-至-live-10)

V2 的只读 `diagnose` 另外报告 Agent 和 Squad 发现、Agent 创建、Squad 成员装配、Skill 导入和挂载、Issue 创建与状态回写、项目资源查询的 CLI 语法证据。保留 Desktop、CLI、Daemon、Core Runtime 与 Qoder 发现。原生、Hybrid 和自主兜底仍由作用域内的正向行为证据选择，CLI 帮助及版本号不会授予安装或写入能力。缺已验证依赖时，Native 通过权威回读串行推进；Managed 继续由现有 Provider 决定。

V2.1 初始化器回读目标 Workspace 的真实资产、Skill revision、绑定、Project 及 Run。新增 Agent/Squad 指令更新、Skill revision 更新、挂载恢复和成员撤销的语法探测。每个写动作仍由精确计划与一次性授权和权威回读闭合。CLI 的 Server 未报告版本时留为 unknown，Daemon 使用实际桌面 profile 的状态。
