# 安装和初始化生命周期

## Purpose

以单一可分发入口初始化企业研发能力，安全复用既有资源，允许诊断与修复部分失败，并为受控升级、卸载与不同平台的安装方式建立一致行为。

## ADDED Requirements

### Requirement: 探测、计划与回读

系统 MUST 定义 install、initialize、diagnose、validate、update、repair 和 uninstall 逻辑操作。装配前 MUST 探测版本、Runtime、已有资源及企业 Skill，生成新增、修改、复用、冲突、缺失、计划摘要与来源。实际写入须独立授权。

#### Scenario: 已有同名资源
- **WHEN** 已有同名但归属不同的 Agent 或 Skill
- **THEN** 计划标记冲突并保护既有资源，dry-run 无写入。

### Requirement: 幂等、所有权与部分失败

系统 MUST 持久化稳定资源 ID、版本与所有权、回读结果，最小差异更新已拥有或已获授权管理的资源。未知写入先对账。卸载 MUST 保护用户自建资源、项目代码与全局规则。

#### Scenario: 装配中断后重复初始化
- **WHEN** 部分操作已执行但一次初始化失败
- **THEN** 回读并复用已登记结果，仅执行已确认缺失且获准的差异。

### Requirement: 安装入口能力验证

系统 MUST 验证单一 Desktop Skill 能否完成初始化与回读。缺必要入口时采用受控本地脚本和已验证 CLI/API，并明确记录途径和权限。

#### Scenario: Skill 无法发起受保护装配
- **WHEN** Desktop Skill 缺少已授权装配工具
- **THEN** 输出解释与可验证替代方式，保持工作区原状。

### Requirement: 流程模式与等待用户绑定

系统 MUST 默认 Semi-Automatic；没有经确认的未绑定创建权限或接口时回退 Manual，并提供三个独立角色材料。Automatic MUST 明确获得对应角色、Runtime、模型、账户、Daemon 及费用授权。初始化等待状态必须持久化。

#### Scenario: 创建 Agent 必须指定 Runtime
- **WHEN** 平台无法创建未绑定 Agent
- **THEN** 呈现 Manual、保留既有资源和试点阶段，用户手动选择模型后按真实数据回读。

### Requirement: 同工作区的多项目复用

Enterprise SHALL 允许不同 Project 复用同一 Workspace 内经核对的 Agent、Squad 和 Skill。每次任务 SHALL 根据父 Issue 回读 Project 和获准资源，独立绑定项目目录、Daemon、执行模式、基线、工作包和验收证据。

#### Scenario: 现有资源可复用

- **WHEN** 操作员为同一 Workspace 的另一个 Project 配置已批准的 Squad、Agent 和 Skill ID
- **THEN** 系统回读其归属和角色，不重复创建资源，并将工作包、状态和证据写入目标 Project 的独立作用域

#### Scenario: 反馈属于其他项目

- **WHEN** 当前父 Issue、Project 资源、实际目录或 Run 证据无法与批准的项目上下文匹配
- **THEN** 系统 SHALL 阻塞当前执行，并保留原配置和已有资源
