# 平台识别

## Purpose

让同一项目在多个 Multica 部署、组件失配和不同运行时中辨识可用能力，保留权限、证据、版本和诊断来源，并防止探测改变现有工作区的任务。

## ADDED Requirements

### Requirement: 独立识别环境组件

系统 MUST 独立识别 Desktop、Server、CLI、Daemon、OS/架构、托管方式、Workspace、用户与 Agent 权限、接口、开关、Runtime、全局 Skill 和 MCP。系统 MUST 只用已确认存在的接口或证据，未知值保持 unknown。安装、首次初始化、平台升降级、环境/工作区/权限变更或证据过期 MUST 重探。Server 构建号未知时 MUST 继续以接口、权限、健康与行为判定。

#### Scenario: 组件版本失配
- **WHEN** Desktop 或 CLI 的版本与 Server 或 Daemon 不一致或后者未知
- **THEN** 分别给出组件值和证据，并按实际调用路径验证能力

### Requirement: 以证据决定能力

系统 MUST 结合版本、官方记录、接口、开关、权限、健康、业务语义与必要的行为验证。系统 MUST 优先只读探测，任何有副作用的验证必须有独立项目和作用域授权。

#### Scenario: 接口存在且权限拒绝
- **WHEN** 有 CLI 入口和平台文档但目标身份被拒绝
- **THEN** 诊断保留接口证据，能力记为 permission_denied，写操作停止

#### Scenario: 探测无法确认
- **WHEN** 旧日志与连接信息矛盾或网络不可达
- **THEN** 明示 unknown 或 temporarily_unavailable 的证据并保留旧记录，避免自动写入

#### Scenario: 未知 Server 版本但接口可验证
- **WHEN** Server 版本不明但实际身份有可验证的基础接口
- **THEN** 维持版本 unknown，继续验证行为并按证据评定工作流。

### Requirement: 脱敏诊断

系统 MUST 提供版本、能力提供者、不可用项、原因、兼容风险、证据范围及可选升级收益。诊断 MUST 省略凭据和企业内容。

#### Scenario: 输出诊断
- **WHEN** 操作员查看仅有部分证据的环境
- **THEN** 能看到来源和待验证项，同时看不到原始令牌或非授权对象正文
