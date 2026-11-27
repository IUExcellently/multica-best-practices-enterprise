# Runtime 与企业开发规范

各运行时用同一 Work Package 与角色。运行时选择依据真实工作区权限、认证、工具和 Skill 读取结果。Codex、Claude Code、Kiro 为 V1 核心目标，Qoder 为首批扩展。以下是独立验证矩阵，注册在线与完成任务采用不同证据列。

| Runtime | 本机 / 桌面注册 | 官方候选机制 | 端到端验证 |
| --- | --- | --- | --- |
| OpenAI Codex | 0.142.5，在线、私有 | per-run `CODEX_HOME`、原生 session resume、托管 MCP；项目全局 Skill 入口继承需实测 | 待验证 |
| Claude Code | 2.1.310，在线、私有。发现现有隔离目录中可读的 Skill 入口 | Claude Skills、会话恢复和托管 MCP；检查实际 `CLAUDE_CONFIG_DIR` 与工具默认授权 | 待验证 |
| Kiro | Kiro CLI 3.3.0，在线、私有 | 官方支持 ACP、会话恢复、托管 MCP、`.kiro/skills/` 注入；全局规范入口待查证 | 待验证 |
| Qoder | Qoder CLI 1.0.46，在线、私有 | 官方本地 CLI、托管 MCP 与 `.qoder/skills/` 注入。云版另行准入 | 扩展，待验证 |
| 其他 | unknown | 逐项验证发现、协议、权限与安装方式 | V4 按需 |

本机只读记录：Codex 常见目录 `~/.codex/skills/himate-development-standards`、Kiro 常见目录 `~/.kiro/skills/himate-development-standards` 未见；`~/.agents/skills/himate-development-standards` 是空目录；Claude 路径在同名外层目录下有一层链接，其目标存在 `SKILL.md`。这些观察仅证明所检查路径状态。企业规范源仓的全局 Skill 入口可读，授权试点的目标项目是否处于适用范围、Daemon 上下文是否发现并执行为何内容仍待实测。[官方运行时](https://multica.ai/docs/providers) · [官方 Skills](https://multica.ai/docs/skills)

## 同一验证套件

| 编号 | 每个 Runtime 分别执行的验收测试 | 通过证据 |
| --- | --- | --- |
| R01 | 脱敏输出运行时、版本和认证结果；执行合成只读输入 | 与目标 Daemon 注册和实际 Tool Run 对齐 |
| R02 | 检查现有全局 Skill 入口、版本/摘要与项目适用范围，并要求在实际 Run 完成仅该 Skill 规定的合成步骤 | 收到回执且步骤验证成功；送达/落盘分开记录 |
| R03 | 使用带预存 AGENTS.md、CLAUDE.md 和 Skills 的合成仓，核对启动时、Run 内、结束后和 Git diff | 项目规则有效，内容/路径不被覆盖，临时注入无泄漏 |
| R04 | 许可的只读 MCP 与拒绝超范围调用、禁用工具 | 允许命中、禁止拒绝及出站记录 |
| R05 | 取消、重启后恢复或新尝试，再回传旧尝试结果 | 存档、当前 fence 拒收和无重复副作用 |
| R06 | 测试路径/出站/伪凭据阻断、审查与 CI 权限区别 | 宿主或外部控制的独立回执 |
| R07 | 启动→用量→Run 关联，检查缓存 token、遗漏字段和费率 | 可归因数据或 unknown 原因，无虚估账单 |
| R08 | 植入企业 Skill 与项目规则显式冲突 | 记录两条来源、作用范围、需要决议的操作并停止对应修改 |

企业项目只引用并加载现有全局 `himate-development-standards` Skill，按任务选择子规范，工作包保存入口、来源标识和版本/摘要。R02/R03 未通过时，不自动编辑受影响项目。发现冲突保留双方来源并请求用户决策。需要注入临时运行指令时采用已验证的隔离挂载/运行配置，通不过精确保护测试时禁用对应集成。

## V1 统一适配契约

每个 Runtime 接收同一工作包输入：项目/工作包/修订/步骤/尝试、作用域、基线 SHA、工具白名单、规范引用、预算和取消信号。返回实际运行版本、Run/尝试引用、认证状态、工具与规范加载回证、结果、产物 SHA 和结构化错误。通过原生 Runtime 入口运行，缺失特性使用已验证适配。路径与出站由宿主强制，运行中收到权限拒绝则停止。

V1 分别用三款真实 Runtime 执行相同合成任务，完成 R01/R02/R03/R04/R06/R08 与工作包输入输出校验。可获得的 Runtime 均测试。缺环境或认证逐项标记待验证。在三款均通过前，只披露已验证的实际范围。R05 完整恢复在 V2/V3，R07 成本归因在 V4。

企业 Skill 发现优先按已探测的 Runtime 全局入口，然后检查用户显式指定入口，再检查已验证的隔离加载路径。显式入口可作为项目批准的固定来源，仍须验证身份、来源、摘要及适用范围。公开模板使用配置引用。缺失时提示并提供可核验安装来源、版本摘要和计划，经授权后安装，实际 Run 验证。保护 AGENTS.md、CLAUDE.md、IDE Rules、项目/全局 Skill、Runtime 配置、OpenSpec 和项目技术约束。逐项比对启动前、运行中和退出后，冲突提交双方来源、内容及影响范围，由用户裁决。
