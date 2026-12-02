# 智能体角色和三档研发模式

原则是角色按任务启用、权限按最小职责授予。一个项目预配 Leader、实际领域 Worker 和独立审查/验收责任。Tester、PM、Architect、Designer、Security Reviewer、DevOps 随工作包要求启用。独立责任由不同主体承担，CI 自动作业拥有独立凭据和签发身份。

| 角色 | 主要输入与交付 | 权限边界 |
| --- | --- | --- |
| Leader | AC、风险、资源与能力快照 → 选档、路线、依赖、升级、行动意图 | 读状态/证据及受控入口；不批准自身例外，通常不改业务代码 |
| 开发 Worker（FE/BE/全栈） | 受控工作包、基线和写入范围 → 变更、点检、交付 SHA | 只写授权 worktree/path 和分支；不合入、部署或自签 |
| Reviewer（默认综合） | 当前差异、AC、可信检查 → 分级问题与结论 | 只读业务产物和回证；与实现主体独立 |
| Tester/QA | AC、环境及目标构建 → 测试映射、回归和验收报告 | 验证身份，授权测试环境和用例，不携生产凭据 |
| PM / Architect / Designer | 需求歧义、接口/兼容、交互要求 → 决策、设计和约束 | 按需启用，使用项目已有产物；无运行控制权限 |
| 专项安全 / 领域 Reviewer | 权限、数据、架构等高风险边界 → 独立结论与复验 | 使用批准的最小读面，检查结果映射 AC 和 SHA |
| DevOps / 发布责任人 | CI、目标环境、联审条件 → 执行计划、回读证据 | Agent 可准备计划；受保护执行由隔离 CI 身份和授权人控制 |
| 业务验收/人工接管 | 冲突、风险、政策要求 → 有作用域的签字或处置 | 人类权限、有效期和审批记录独立于 Agent |
| 知识管理员 | 有效且获准的多仓知识来源 → 版本化索引 | V4 按需启用，单仓默认关闭 |

| 模式 | 选择条件 | 最低门与角色 |
| --- | --- | --- |
| Fast Track | 影响局部、AC 明确、可快速回滚、无接口/权限/数据/发布风险 | Leader、单 Worker、独立 Reviewer/验证责任。就绪核对、可信 CI 或适用测试、独立验证、交付证据 |
| Standard | 普通前后端功能、跨模块、一般 API 影响或多个角色，兼容风险可控 | Leader、相应 Worker、独立 Reviewer、按需 Tester/PM/Architect。接口/AC 确认、合入 CI、适用回归 |
| Full Lifecycle | 生产、迁移、敏感数据、跨系统、广泛重构、权限改变，或未知风险持续 | 有关 PM/Architect/Designer、开发、独立 Reviewer/QA、安全审查、发布责任人。设计与风险签字、环境/部署证据和终验 |

沿用公司分诊的任务类型、风险等级、影响面与 Playbook 四维，再用业务影响、技术复杂度和外部依赖判断风险。加入开源的 Required/N/A 标记。N/A 仅可用于可选角色/门，记录理由与证据。风险升高、依赖变动或旧假设不成立时重新定档，提升约束立即生效，降档需有证据和相应批准。Fast Track 的低风险本身不能绕过必须 CI 和责任分离。

Managed 由现有 Work Package 固定责任。Native 由公司 Starter 与父子 Issue 确定责任，阶段推进以 Multica 权威回读为准。角色职责与平台版本解耦，当前规范通过全局 `himate-development-standards` 入口解析。

V1 实现 Fast Track 的最小真实链路：需求确认 → Leader 自动分诊 → Developer → 独立验证 → 交付。Standard 与 Full Lifecycle 在 V1 提供契约、模式选择和模板基础，V2 完善执行。Leader 保留全局计划、成功依赖、异常升级与最终协调；常规交接按 [Provider 顺序](provider-architecture.md) 自动选择，需求变更、架构决策、任务冲突和关键异常回 Leader。安全审批与业务验收按项目政策执行。

角色与 Runtime、模型、账户及 Daemon 解耦。完整角色定义是 docs/agent-setup 中的规范源，自动装配与用户复制共用同一 Prompt。

## 原生专业研发候选

正式角色来源为公司新版实际 Starter。Leader、产品、架构、设计、前后端、Tester、DevOps、通用 Reviewer 和六类专审沿用公司职责。KnowledgeAdmin 由公司环境按需装配。原三角色继续支持 Fast Track 考核和受管兼容。通用 Reviewer 可承担具备资格且独立的审查。跨端验收绑定前端和后端候选及同一环境，记录作者自测、独立审查、实际联调和回归。

角色 Instructions 定义职责，独立 Skill 定义方法，Squad 定义阶段和交接。知识维护、安全专项和全栈合并角色按试点缺口另行评估，当前不为同等职责新增实例。详见 [可复制角色材料](agent-setup/README.md)、[动态派发 Skill](../package/skills/enterprise-native-dispatch/SKILL.md) 和 [质量证据 Skill](../package/skills/enterprise-delivery-evidence/SKILL.md)。
