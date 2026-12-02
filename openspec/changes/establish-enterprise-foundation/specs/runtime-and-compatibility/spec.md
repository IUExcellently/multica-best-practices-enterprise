# 运行时与兼容验收

## Purpose

为 Codex、Claude Code、Kiro 和未来扩展建立独立、可追溯的运行验证，并用统一业务契约验证版本失配、提供者降级、故障恢复与回滚。

## ADDED Requirements

### Requirement: 运行时独立验证

V1 MUST 提供 Codex、Claude Code、Kiro 的统一适配与独立基础实测目标，Qoder 为首批扩展。每个可用核心 Runtime 在 V1 实测发现、认证、合成任务、工具、Skill、项目保护、作用域、拒绝和工作包输入输出。缺条件的标记待验。Runtime MUST 分别验证实际运行、权限、MCP、会话恢复、用量和全局 Skill 的实际读取。注册在线 MUST 只记为注册证据。

#### Scenario: Runtime 注册在线但未有 Run
- **WHEN** 桌面端显示 Runtime 在线而尚未执行授权场景
- **THEN** 端到端兼容性保持待验证

### Requirement: 复用企业规范并保护业务配置

系统 MUST 通过既有全局 himate-development-standards 入口加载适用规则，按 Runtime 支持的全局入口、用户显式配置和已验证隔离方式发现来源，保护项目/全局规则、IDE Rules、Runtime 配置和 OpenSpec。Skill 缺失须给可验证来源和安装计划，批准后再安装并以真实 Run 验证。检测到规范冲突 MUST 暂停对应变更并请求用户决议。

#### Scenario: 公司规范与项目指令冲突
- **WHEN** 现有项目规则和企业 Skill 给出两条不可同时满足的指令
- **THEN** 保留双方来源并停止对应修改，等待有权用户确认

### Requirement: 跨版本兼容测试

系统 MUST 对各 Provider 使用同一业务契约，覆盖完整、缺失、部分、未知、失配、开关、权限、故障、升级和降级、在途切换、重复事件及状态冲突。兼容标记 MUST 引用实测证明。

#### Scenario: 只有模拟结果
- **WHEN** 适配器在 mock 测试通过但未在实际目标版本验证
- **THEN** 记录模拟为通过，目标部署兼容仍待验证

### Requirement: 可复现三版本基准

测试 MUST 对齐任务文本、代码/数据初始版本、验收和尽可能一致的模型配置，并记录成功、时间、用量、Agent 调用、人工介入、返工、测试、恢复、副作用和交付质量。未执行测试 MUST 标记待验证。

#### Scenario: 有版本缺失用量或测试未执行
- **WHEN** 候选试验无可用数据或尚未运行
- **THEN** 明示 unknown 或待验证，并保留原因

### Requirement: 用户自主绑定与在途回读

系统 MUST 以真实 Agent 与 Workspace ID、角色 Prompt、实际模型配置和 Runtime 读面校验绑定。未获明确模型、账户和预算授权时 MUST 阻止调用。绑定变化仅可用于经过复验的新任务，在途 Run MUST 保留原绑定。

#### Scenario: 用户在 Run 已发送后修改模型
- **WHEN** Agent 当前模型与旧 Run 的绑定不同
- **THEN** 回读按发送时的绑定验证，新的派发只使用经重新验证且已批准的绑定。

### Requirement: 项目资源及 Git 执行边界

Enterprise SHALL 识别 GitHub 仓库、无 Git 的本地目录、无远端的本地 Git 仓库和带远端的本地 Git 仓库。系统 SHALL 优先验证 Multica 原生 Worktree，非 Git 目录仅按授权串行 In Place。仓库归属校验 SHALL 独立于 Git 写权限。

#### Scenario: 试点使用带远端的 Worktree

- **WHEN** GitHub 或本地资源、Daemon、仓库地址、Worktree 元数据和文件范围与授权相符
- **THEN** 系统允许本地分支、提交和独立候选 SHA 验收；资源关联不会授予 Push 或远端配置修改权限

#### Scenario: 模型和宿主边界缺少证据

- **WHEN** 用户选择继承当前 Runtime 默认模型，或者合成隔离探针已通过但实际 Daemon 子进程边界未验证
- **THEN** 系统只记录可核对的默认配置，不猜测模型名称；未验证的真实隔离或费用预算仍阻止 Run
