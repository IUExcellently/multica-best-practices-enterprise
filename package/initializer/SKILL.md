---
name: multica-enterprise-initialize
description: 使用本地获准的公司 Starter，为 Multica 首次装配、升级、修复及回滚生成计划并校验结果。
---

# Multica Enterprise 初始化

从本 Skill 的安装工具目录执行 `python3 -B -m scripts.enterprise.initializer`。若 Runtime 只挂载指令，请从经完整性校验的离线包目录使用同一个入口。用户先选公司 Starter、现有 Multica profile 和工作区。只有存在唯一候选时自动选择；有多个环境时使用用户确认的 Workspace 与 Project ID。

1. `discover --snapshot <私有快照>` 只读核查版本、角色、Skill、Squad、Runtime、Project 及任务状态。多个环境时加 `--profile`、`--workspace` 和 `--project`。
2. `preview --operation install|upgrade|repair --snapshot <私有快照> --company-repo <获准本地仓> --starter <场景> --plan <新文件>` 从公司版复用 Agent、Skill、依赖和 Squad。已有身份差异使用逐项确认的 `--mapping`。以 ID、内容和绑定回读为准，名称命中只用于发现。
3. `materials --plan <计划> --directory <私有目录>` 导出缺失角色的完整 Instructions 和 Skill 建议。新角色由用户创建，并手动选择 Runtime、模型和账户。已有绑定沿用。
4. 用户一次确认本批精确动作后，`apply --plan <计划> --approval <逐项授权> --state-dir <私有记录目录>` 才应用。每项写入前重查作用域、归属、绑定与任务状态，完成后回读。结果未知时对账并暂停后续写入。
5. 再次 `discover`，执行 `health --snapshot <新快照> --plan <计划>`。按需补齐手工创建、导入后的挂载和小队成员。配置健康与真实运行分开记录。
6. 使用 `rollback-plan` 或 `uninstall-plan` 从原计划与装配记录生成反向计划。只恢复已确认的改动，受其他项目使用或仍有任务的资源保留。反向计划同样按精确 ID、摘要和用户授权执行。

使用 `catalog --company-repo <公司仓> --company-revision <完整 SHA> --output <私有文件>` 核对五套 Starter、全量角色、Skill 依赖及支持文件。`preview --resource-pool` 预演全量资源池，用 `--role` 选择独立专业角色，包括 KnowledgeAdmin。创建由用户选择 Runtime、模型、账户及 Daemon。回读真实 Agent ID 后，使用同一计划入口批量预演后续 Skill 挂载。

预演根据确认的 `conflictDecisions` 合成 Native 规则。完成唤醒先核对实际版本与能力。原生能力已验证时仅走原生，明确不支持时才考虑已验证且另获授权的预登记机制。高保真设计使用官方 Remote MCP/OAuth，Chrome DevTools MCP 核查实际页面。公司 PAT 仅在适用且独立授权的场景使用，OAuth 失败时走原认证恢复。已有 Agent/Squad 指令存在差异时，获准后再生成精确变更。`dispatch` 使用最新快照核对 Project、Squad、Agent、指令、Skill 和 Runtime 在线状态，随后按原生防重规则执行。

RC 增量维护先确认有关任务和 Run 已结束、业务验收门禁已解除、相关资源的改动已获准，再按同一个入口预演。收集目标角色指令、Skill 内容和绑定、Squad 成员、Runtime 等升级前回读。用同 ID 核对升级后回执。现有公司 Starter 及 Bootstrap 继续提供首装资产和依赖入口。

选用公司常规研发、专业研发、缺陷修复、重构或调查 Starter。初始化只装配研发资源。新 Project 关联本地代码目录或 Git 后可复用已有 Squad，逐个核验项目上下文和执行权限。

前端专业能力按需使用 `figma --snapshot <快照> --agent <前端角色ID>` 回读真实绑定。可交付该 Run 的私有能力回证和独立获准 Skill 源，批准缺项后按 Runtime 原生机制装配。保留官方 OAuth 的用户交互。基础安装和普通研发继续按原流程。

由现有 QA 承担专项 UI 走查时，在公司 Starter 的 `tester` 增量中预演公开的 `figma-ui-inspection`，核对目标 Workspace 同名资源和当前挂载。精确确认导入、挂载和角色指令后使用原生接口应用。保留已认证的 MCP、外部前端 Skill 及当前 Runtime，专项的实际走查回证单独验收。

私有快照、公司指令、支持文件、授权和记录必须置于 Git 工作树之外的私有目录。使用已有 Multica 登录，不要求用户提供账户凭据。专业 Skill 使用各自独立版本。受管任务继续使用既有权威和门禁。

可选飞书扩展通过 `feishu --snapshot <私有快照> --agent <实际ID> --plan <仓外计划>` 只读核对通知助手、指令摘要和两项 Skill。创建、绑定与申请装配按阶段授权。真实凭据、发送、长连接和生产规则另按安全门禁配置。
