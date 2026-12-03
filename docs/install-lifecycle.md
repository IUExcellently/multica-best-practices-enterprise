# Enterprise Skill 安装与初始化生命周期

发布载体候选为可分发的 Enterprise Skill 或安装包，包含入口说明、锁定版本的清单、最小脚本与校验器。下表中的名称是逻辑操作。Multica 官方说明提供 Skill 导入及 CLI 基础能力的证据。V1 在独立授权范围验证 Desktop 单一 Skill 能否完成初始化、权限提示、装配和回读；能力不足时采用明确的本地安装脚本搭配已验证 CLI/API，由用户以受限身份运行。[Multica Skills](https://multica.ai/docs/skills) · [固定版本 CLI 指南](https://github.com/multica-ai/multica/blob/v0.13.0/CLI_AND_DAEMON.md)

| 操作 | 计划、执行与回读 |
| --- | --- |
| install | 校验可验证的来源、版本、许可和摘要。默认 dry-run；获准后安装入口及项目专用文件。拒绝未知包与覆盖已有配置 |
| initialize | 自动探测 Multica、Runtime、企业 Skill 和已有 Agent/Squad/Skill，按项目配置生成新增、修改、复用、冲突与缺失清单。批准绑定工作区、身份、动作和计划摘要，应用后回读与健康检查，随后可接收需求 |
| diagnose | 只读输出组件、作用域、权限、兼容等级、上下文与缺失原因。敏感信息仅以引用保留 |
| validate | 检查实际 ID、权限、配置摘要、Skill 实际加载与工作包契约。Mock、真实读和授权写分开报告 |
| update | 核验版本与来源变更、受影响范围及绑定，最小差异更新自有或明确授权管理的资源；保护在途工作包，回读健康后才启用 |
| repair | 逐项对账差异和部分失败，确认未施加才重试，支持按已验证的代偿/回滚计划恢复 |
| uninstall | 停止新活动并对账。按授权范围停止或撤销本项目拥有的资源。保留用户自建 Agent、任务、项目代码、全局规范和其他项目资源；共享资源移除项目引用即可 |

资源账本按 `workspace/project/installationId/logicalResourceId` 索引实际 ID、版本、来源、管理权、依赖、期望摘要和上次回读值。按实际 ID 和稳定目的标识匹配，同名异主冲突待决。应用前重检差异，先持久化动作和快照，逐项执行与回读。未知写入暂停对账；部分失败保留已知结果，回滚仅限经授权且有已验证逆操作的差异。重复初始化不得产生同名重复资源。故障、权限拒绝、所有权冲突或孤儿记录均可在诊断中看到。

V1 重点为 install、initialize、diagnose、validate 的最小闭环与失败/修复计划。update、repair、uninstall 的写入能力随各阶段和试点授权实现。全局规范发现与项目冲突处理遵循[运行时契约](runtime-compatibility.md)。项目初始化提供 Git、CI、验证器、部署环境与审批引用，默认无生产能力。

首次装配默认 Semi-Automatic，仅在可验证的未绑定创建能力成立时进行。否则回退 Manual，生成角色材料、暂停并保留初始化进度。Automatic 须显式授权。用户改绑后回读同一 Agent，已发送在途 Run 保留原绑定。

## 公司基线装配与升级

1. 在授权环境保留干净的公司工作树。使用 `python3 -B -m scripts.enterprise.company_assembly --company-repo /path/to/company-multica-checkout --starter software-development` 选择公司 Starter。可加 `--company-revision <完整SHA>` 锁定快照，重复 `--role` 裁剪成员，Leader 始终保留。原公司 `install.py` 提供交互选择，`bootstrap_squad.py --validate-only --config <Starter 配置>` 可验证依赖，仍作为公司资产的离线自检入口。
2. 用已有项目配置加 `--platform-config <文件>` 只读发现当前 Workspace 的 Agent、Skill 和 Squad 候选，也可使用获准的 Desktop 核对。名称匹配只用于发现。核对精确 ID、既有绑定、成员及所有权后，将精简库存传给 `--inventory <文件>`。省略库存时结果标为 `discover`。库存中的空映射表示已确认没有匹配项。精简数据留在本地私有目录，进入预演的模型字段只有 `bound` 布尔值。
3. 审阅 `planDigest`、`overlayAction`、`missingBindings` 和 `membership`。相同摘要直接复用。已有资产有内容差异或成员 ID 不一致时，逐项确认实际归属与应用范围。公司 bootstrap 的同名更新及统一 Runtime 选项不直接用于已有小队升级。保留待升级对象现有指令与关系的私有快照。
4. 对已选定的 Native Leader 或 Squad，可在仓外的 `0700` 目录用 `--instructions-target leader|squad --write-instructions <新文件>` 生成公司原指令与 Enterprise 增量。只创建 `0600` 新文件，预演摘要用于核对生成内容。公司小队的实例角色映射和授权由操作员回读确认。为既有 Managed Leader 保留原受管指令与绑定。共用项目沿用历史分流标记。
5. 从本仓用 `scripts.enterprise.package_bundle` 构建 Enterprise 主 Skill 和所需独立 Skill。使用公司授权安装入口导入缺失的原始公司 Skill 或支持文件。逐项补齐未存在的 Agent、Skill 绑定和成员关系。用户选择新增 Agent 的 Runtime、模型及账户。相同 Workspace 在其他 Project 复用已核验资产，并单独登记研发范围。
6. 应用后回读 ID、摘要、挂载、角色权限、项目与用户绑定，再次预演确认无待处理差异。部分失败只以权威回读确认的改动作数。回滚时恢复本次修改前的确切指令及关联，仅移除本次新增且确认无其他使用方的绑定。卸载优先撤销该项目的企业扩展关联。使用既有的 [三角色安装](agent-setup/README.md) 继续支持历史 Fast Track 与 Managed。

库存结构为 `{"agents":{"<角色>":{"id":"<UUID>","sha256":"<摘要>","bound":true,"skills":["<Skill 名>"]}},"skills":{"<Skill 名>":{"id":"<UUID>","sha256":"<摘要>"}},"squad":{"id":"<UUID>","sha256":"<摘要>","members":{"<角色>":"<UUID>"}}}`。无 Squad 时填 `null`。角色与 Squad 的基线摘要为 `text` 指令块去除首尾空白后的 UTF-8 SHA-256。合成指令使用生成文件的 SHA-256。Skill 摘要按公司 Git 追踪的相对文件及各文件 SHA-256 构建有序 JSON 后计算，单文件 Enterprise Skill 只含根 `SKILL.md`。用于原样复用的摘要应来自实际回读或已经核对的版本证据。

底层预演和合成指令继续可用。端到端装配使用下文统一入口。 [专业装配策略](agent-setup/squad-setup-guide.md)

## 统一初始化 Skill

从仓根构建 `python3 -B -m scripts.enterprise.package_bundle <新.zip> --initializer`，再对该归档执行同一模块的 `--verify`。导入根 `SKILL.md` 的 `multica-enterprise-initialize`。已安装的运行期 `multica-enterprise` 和各专业 Skill 各自维护。Skill 脚本未被 Runtime 挂载时，使用经校验的离线包目录。命令简写为 `python3 -B -m scripts.enterprise.initializer`，也可使用 `sh package/enterprise/install.sh --company`。

| 场景 | 命令与处理 |
| --- | --- |
| 发现 | `discover --snapshot <新快照>`。有多个上下文时加 `--profile`、`--workspace`、`--project`。选择只读查询现有会话。 |
| 公司资产盘点 | `catalog --company-repo <本地公司仓> --company-revision <完整 SHA> --output <私有目录/清单.json>`。列出五套 Starter、全部角色、Skill 闭包、支持文件和 SHA。正文中的 Skill 引用可用于依赖审阅，挂载以 Starter 配置和声明依赖为准。 |
| 首次安装 | `preview --operation install --snapshot <快照> --company-repo <本地公司仓> --starter <Starter> --plan <新计划>`。缺角色用 `materials` 导出完整指令，用户创建并手动绑定 Runtime、模型与账户。现有 Agent 或 Skill 的内容改动走升级流程。 |
| 全量资源池和自选角色 | 将 `--starter` 换为 `--resource-pool`。省略 `--role` 预演全部公司 Agent 和 Skill。重复 `--role` 选择角色和所需依赖，如 `--role knowledge-admin`。资源池阶段独立筹备角色和 Skill。 |
| 升级与修复 | 在相同预演入口选择 `--operation upgrade` 或 `repair`，并传入经确认的 `--mapping`。对关联错误、同名内容差异、禁用挂载、活动任务及共享资源分别出具缺口与最小差异。 |
| 应用与回读 | `apply --plan <计划> --approval <授权文件> --state-dir <私有目录>`。授权绑定 Workspace、Project、CLI 文件、计划摘要、明确动作和有效期。完成后重新发现，再运行 `health --snapshot <新快照> --plan <计划>`。 |
| 回滚与卸载 | `rollback-plan` 或 `uninstall-plan --plan <原计划> --state-dir <原目录> --output <新计划>`，按已确认的动作逆序生成反向计划，再经确认应用。保留用户原有资源和被引用对象，保留历史 Issue。 |
| 派发核对 | `dispatch --snapshot <新快照> --plan <装配计划> --facts <Native 分诊事实>`。资源池计划补充 `--squad <获准 UUID>`。核对父 Issue、Project、Squad 和角色后返回各阶段的精确 `expectedActorId` 或阻塞原因。后续沿用原生派发及防重。 |

私有映射可包含 `agents`、`skills` 的逻辑名到 UUID 字典、`squad` UUID、拟新建的 `squadName`，以及保持原指令的 `preserveInstructions`。映射只说明意向，快照和平台重新回读提供证据。同一 Workspace 复用 Agent 与 Skill，某一 Project 的健康检查仍要求独立的 Project 关联。通用指令中使用可信项目上下文，业务代码路径仍由项目资源提供。

既有非基线指令需比较原文。用户同意某个已映射角色的差异后，以 `acceptInstructionDiff` 列出该角色。已有小队原文差异通过映射中的 `acceptSquadDiff: true` 决定。公司完成唤醒与 Enterprise 父子 Issue 推进产生重叠，公司的 Figma PAT 路径也有独立授权要求。`contractConflicts` 保存影响和来源。用户同意 Native 融合规则后，在 `conflictDecisions` 中把已决定的键 `completion-wakeup` 或 `figma-provider` 设为 `enterprise-native`，重新预演并审核具体动作。使用公司原流程的环境继续使用其原始 Starter 及 Bootstrap。

私有授权文件字段为 `scope`、`planDigest`、`cliSha256`、`actionIds` 和带时区的 `expiresAt`。涉及公司内容还需要 `privateAssetsApproved: true`。快照、计划、授权和记录均在 Git 仓外用户拥有的 0700 目录中保存，文件权限 0600。公司专有资料的目标 Workspace 须符合公司授权。

CLI 使用原生增量操作。Skill 正文更新使用平台 revision 条件；带改动支持文件、被引用的 Skill 和共享或有待处理任务的 Agent 由预演保留。Agent 和 Squad 指令更新目前只有更新前后精确回读，无服务端条件写入，维护窗口须避免同期手工编辑。失去回执后只回读，未确认前暂停后续步骤。

### V2.1 RC 维护入口

1. 校验 `2.1.0-rc.1` 初始化 Skill ZIP 及完整离线包的完整性，保留安装前平台回读及旧归档。
2. 当前项目的相关 Run 全部结束、用户完成业务验收且批准明确动作后，再重新发现并预演升级。确认维护窗口、实际 ID、旧 revision、绑定和引用方。已有资源与公司 Starter 继续复用。
3. RC 只需要审核 Leader、Reviewer、Squad、派发与交付 Skill 以及初始化器的局部增量。共享 Skill、支持文件变化和并用中的实例依既有预检保留或单独提交经授权的维护方案。正式应用后回读新内容、ID、不变的绑定及实际版本，保存回执。
4. 运行验收由操作员提交普通 Figma Issue。核验实际 Run 的 Skill、Figma 官方 MCP、截图、一次有效阶段推进、同版 QA 和最终文档摘要。离线包校验与平台验收各自记录。
5. 回滚时按确认的动作反向执行，核验当前内容和 revision 后恢复已有资源的原配置。不触碰历史任务及用户验收状态。

新增角色采用手工绑定。首次导入 Skill、创建新 Squad 后，用实际 ID 再回读和生成绑定、成员及指令差异。对已经明确的资源可在一个授权批次中运行多项已批准动作。配置健康与平台导入、实际运行分别记录。

当前已检查的 Multica CLI 0.13.0 要求创建 Agent 时提供 Runtime ID，创建材料由 `materials` 生成。由用户选择 Runtime、模型、账户与 Daemon，重新回读后可批量装配已授权的 Skill，无需逐项进入 Agent 页面。支持文件或共享 Skill 存在差异时保留既有 revision，先核查影响、消费者和可用的原生条件更新，再单独裁决。独立的 `himate-development-standards` 和 `figma-ui-restore` 在实际 Runtime 中按职责发现和加载。

rc.3 按已确认的同作用域版本证据选择唯一完成事件渠道，平台明确缺失原生能力时才考虑经授权的公司兼容方式。高保真默认走官方 Remote MCP/OAuth，Chrome DevTools MCP 用于实际页面核查。公司 PAT 路径须有独立场景授权，OAuth 失败沿原认证路径恢复。角色创建后以完整指令摘要和精确身份匹配，确认 Runtime 在线，回读 Skill 与成员关系后再进入可派发状态。

## 公司五套 Starter

| Starter | 适用场景 | 角色配置与复用 |
| --- | --- | --- |
| `software-development` | 常规需求，默认 Standard | 9 个角色，Leader、PM、Architect、Designer、前端、后端、Tester、DevOps、通用 Reviewer。已有资料时只选必要角色。 |
| `software-development-professional` | 跨端、架构复杂或需专审，映射 Full Lifecycle | 14 个角色，复用前 8 个生产和统筹角色，使用产品、架构、设计、前端、后端和测试专审。 |
| `bug-fix` | 定界清楚的缺陷，与 Fast Track 兼容 | 5 个角色，Leader、前端、后端、Tester、Reviewer。按影响面选实际修复者，保留独立回归。升档时选普通或专业 Starter。 |
| `refactor` | 重构、兼容迁移与回退 | 7 个角色，Leader、Architect、前后端、Tester、Reviewer、DevOps。保留行为与验证基线，按风险映射 Standard 或 Full Lifecycle。 |
| `investigate` | 先取证再决策的排查 | 4 个角色，Leader、前后端、Tester。按范围只读取证，复用同一批 Agent。 |

必需 Skill 由公司 Starter 和每个已选角色的传递依赖确定，预演逐项列出来源、摘要及状态。观察、知识库、部署或其它平台工具按任务与授权使用。KnowledgeAdmin 从公司角色库按需加入。第二套 Starter 按已有角色 ID 和有效挂载复用，Project 上下文和证据分别记录。
