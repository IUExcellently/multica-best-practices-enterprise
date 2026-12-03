---
name: enterprise-native-dispatch
description: 为已授权的 Multica Native 父 Issue 分诊、匹配专业角色、去重交接和恢复。
---

# Native 专业角色派发

独立飞书扩展已获准启用时，进入正式等待人工决定、最终验收或阻塞时使用 `enterprise-feishu-notify`。等候原始 Issue 上来自已核准服务作者的 `enterprise-human-confirmation` 决定，核对当前版本和范围，继续按本 Skill 的唯一推进和防重要求处理。

1. 回读真实 Workspace、Project、父 Issue、归属、运行状态、已有交付和停止信号。Native 专用入口从可信 Project/Squad 判定。共用入口继续核验历史 Native 标记。有效 Managed binding、受管归属或不明边界均暂停原生派发。
2. 按来源与版本登记资料。只有实际读取且满足验收的 PRD、设计和契约可直接复用。按影响面、依赖、风险、验证成本选择公司 Starter。缺陷、常规、专业、重构和调查沿用各自职责。调查仅取证，重构登记行为与回滚基线。Fast Track、Standard、Full Lifecycle 用于兼容选档。已就绪节点在父 Issue 标记引用或成立依据。
3. 从获准 Squad 读取每个角色的平台 ID、权限、在线状态、当前负载及挂载清单。装配核验要求回读职责、指令版本、Skill、Runtime、模型配置、归属和权限。运行中缺必要角色、能力或授权时报告缺口。低风险 Fast Track 保留原三角色；缺少独立审查者时始终停在验收前。
4. 在父 Issue 留计划和待办。子任务记录需求版本、阶段、尝试、角色、项目、输入版本、文件边界和交付条件。用父 Issue ID、版本、阶段、职责和尝试构造稳定任务标识。计划可先读后写。派发前、超时后及唤醒后回读权威子任务和 Run，复用已匹配的子任务。结果不明或出现多个匹配且无法对账时暂停。原生流程的回读去重存在并发竞态，同一父任务由单一 Leader 负责，必要时选用已授权 Managed。
5. 先记录实际 CLI、Desktop、Daemon 可得版本，再用同 Workspace/Project 的原生完成 Run 归因和当前阶段规则验证能力。CLI 帮助、规则列表为空、短暂未见 Leader 启动及权限或认证错误都不证明原生缺失。已验证原生子任务完成唤醒时只用原生。平台明确缺失时，仅 Leader 可经授权对账并复用唯一的现有兼容规则。Reviewer、QA 和开发只负责本子任务回证和状态，不创建完成唤醒、续派或以评论补触同一完成事件。
6. 每次 Leader 唤醒先核对触发来源、真实子任务终态与回证、当前 Git SHA、活动 Leader/子任务 Run、现有阶段及已发布成品。按 Workspace、Project、父任务、阶段、候选及必要的设计节点、文档/证据摘要去重。无候选的阶段以需求修订与尝试区分。已有有效阶段就复用，已核验推进或发布则无副作用结束。写入前再次回读，未知结果先只读对账。用实测同一 In Place 目录锁或已存在的获准协调权威证明唯一写入者；仅凭角色名或分次回读无法保证并发互斥。
7. 区分产品缺陷、质量失败、认证失败、临时故障、取消和未知副作用。确定可恢复的临时故障在确认旧 Run 终止、当前版本一致、无活跃重复后重试最多一次。认证由用户恢复，复查后续跑同一子任务。缺陷最多两轮，每轮重新验证受影响的审查、联调、功能和回归。取消、超限、权限拒绝、状态不明或安全问题停止，回写业务原因、Run 引用、剩余阶段及人工决策项。

## 未完整交付的 Run

- 以候选 SHA、自测回执和权威子任务状态为准。Run completed 但缺回执时先对账工作树、已有评论和候选提交；证据齐备而仅缺 Done 时，在角色权限允许下补齐原子任务状态。缺实际成果且已确认旧运行结束、无未知副作用时，可使用当前帮助中已核实的原生入口重跑同一子任务一次。
- 成功继续依赖已有内置父任务唤醒。如果子任务仍开放，内置结束唤醒不会触发。只有已实测允许 Leader 在同一 Project 调度特定 Run 终态、且能回读唯一规则时，才设置一次性的故障等待。否则报告实际失败和最小人工恢复步骤。禁止通过同一事件同时发评论和额外唤醒。
- 认证问题回写待恢复的子任务及 Run；用户恢复认证后，在原父 Issue 回复一次。Leader 重新对账相同子任务、候选和活动 Run 后，仅重跑尚未交付的步骤。使用实际错误与权限做决定；认证结果以 Runtime 成功回证为准。

## 本地 CLI 可用时

- Leader 可用 `python3 -B -m scripts.enterprise native-plan <facts.json>` 计算阶段建议。内部事实含 `ownership: native`、`issueRef`、整数 `revision`、`intent`、`risk`、`scope`、已核验的 `references`。三角色试点设置 `roleProfile: pilot`。
- 公司角色已完成装配时，可用 `python3 -B -m scripts.enterprise.initializer dispatch --snapshot <快照> --plan <装配计划> --facts <事实>` 核对同一 Project 的父任务、Squad、当前实际成员和 Skill。资源池计划显式提供 `--squad <UUID>`。角色满足条件时，将回读的 `expectedActorId` 传给阶段对账。按需知识维护仅在已批准独立知识仓范围内使用 `intent: knowledge` 和 `scope: ["docs"]`。
- 可用 `native-reconcile <snapshot.json>` 核对阶段快照。先读完整父子任务、Run、现有规则和回证。使用 `nativeScope`（workspace/project/parent）与 `stageOwnership`（同作用域、currentRun、writerRuns、exclusiveWriterEvidence、实际回读的 advancedActionKeys）。提供 `completionCapability` 时记录当下版本、已核验版本、作用域、来源及既有匹配规则数量。最终复核与交付另核对 `candidateSha`、`documentDigest`、`qaEvidenceDigest`。只有从真实下游状态或已发布产物能核对出的阶段才计为已推进；Run 启动、发送意向和角色声称均不计。旧快照可回读，未经当前唯一写入者判断不得据其直接写入。
- 上述命令输出阶段与动作建议。无 CLI 时按同一流程在 Multica 原生工具中执行。普通用户直接提交需求与资料。

## Figma 设计交接

- 从原始 Issue、父 Issue 和获准附件自动提取 File Key、Node ID、链接及页面、Frame、视口、交互与验收。内部计划可传 `designSources`。设计意图和节点上下文成立才进入 Figma 路径。完整设计直接复用。
- 选择前端专业角色，依赖阶段自动加载独立 Skill，回读实际 Runtime 的官方 MCP、OAuth、工具和目标节点。缺项按统一初始化器补齐，认证和权限恢复后回到原任务。UI 实施只采用已确认的设计基准。
- 页面核查使用现有 Chrome DevTools MCP。公司 Figma PAT 路径仅用于明确授权且适用的独立兼容任务。一次设计读取使用单一渠道，OAuth 失败时走原认证恢复，PAT 不用于绕过认证。
- 将实际设计摘要、候选及开发自测交给 QA。要求独立真实截图与功能回归，核对视觉缺陷和后继阶段。任何视觉阻塞留在原任务，确认回证前不推进交付。
- 高保真实施完成后才派专项走查。核对已结束的前端 Run、实际 Skill 与官方目标节点读取、同版候选、运行页、浏览器自测及批准的基准。为【专项 UI 走查】回读相同父任务、候选 SHA、设计节点及阶段的现有子任务，复用匹配待办并精确分配 QA。完成唤醒与兼容续跑是互斥入口。
- QA 按专项 Skill 回传实际 CSS、截图、差异和覆盖统计。无视觉修复授权时汇总原父任务并等待；已授权的局部差异可自动派到前端。对于公共组件、主题、全局样式、设计冲突、业务或授权范围变化，单独取得覆盖相关问题的确认。最多两轮，按新的候选和原基准独立复验。

## 同一任务恢复与返工

- 子任务使用稳定 `enterpriseNativeActionKey` 作为可回读平台元数据。默认由原生完成交接唤醒 Leader。未形成交付的终局 Run 只在已核验故障唤醒能力时使用精确事件规则，统一按同一子任务和 Run 身份对账。缺少授权、回读或故障事件证据时留痕并暂停。
- `native-reconcile` 可传已核对的 `previousRun` 和 `recoveryCheckpoint`。分别确认工作树副作用、候选、已有交付和能否原地继续。已获得同版交付和自测证据时闭合原子任务。临时故障或确认安全的未完整交付 Run 仅原地恢复一次。认证失败由用户恢复账户会话，再回读同一 Run 和资源后继续。
- 当 Leader 有经过授权的原生续跑入口时，可在私有工作区调用 `native-recover`。实际执行要求当前 Project、父子 Issue、原 Run、Actor、派发标识和授权匹配，使用平台 `issue rerun-task` 续跑同一子任务。按已回读新 Run 认领续跑结果，回执缺失时保留未知状态并拒绝重发。
- 缺陷经独立取证后按责任阶段返工。重新执行受影响的审查、联调、功能、回归及成品说明复核。成品说明内容单独变化时只复核新摘要，继续使用已验证的同版代码证据。
