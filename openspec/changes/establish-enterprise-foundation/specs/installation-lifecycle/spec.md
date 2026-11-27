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
