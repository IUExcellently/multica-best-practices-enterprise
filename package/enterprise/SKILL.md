---
name: multica-enterprise
description: 选择公司 Starter，接收 Multica 研发需求并核验 Native 或 Managed 交付。
---

# Multica Enterprise

## Native Workflow

由已有权限的成员在 Native 专用 Project 创建普通根 Issue，提交原始需求、PRD、验收和附件并分配 Leader。可信 Project/Squad 隔离和受管归属先于正文判断。共用入口沿用首行 `<!-- enterprise-workflow:native -->`、项目授权与父 Issue 回读。角色复用 Multica 原生子任务、负责人、评论和内置父任务唤醒。已授权的原生任务覆盖设计、开发、独立审查、适用联调、功能测试、有限返工、回归、同 SHA 成品说明与独立复核。模型、账户和 Runtime 沿用用户选择。宿主隔离及 Level B 单独取证。

公司版使用当前已授权的本地角色、Skill 和 Starter，按需加载 `enterprise-native-dispatch` 与 `enterprise-delivery-evidence` 作为调度和验收补充。原三角色 Fast Track 保留为兼容入口。安装时先只读回读、核对实际 ID、指令版本和 Skill 依赖，再补齐缺失项，新增角色由用户手动绑定 Runtime 和模型。项目权限与 Global Skill 继续由用户和现有配置决定。

## Managed Workflow

先识别当前入口。人工直接分配给 Leader 的已关联 Project 父 Issue 可提交原始需求。Leader 只向当前父 Issue 发布初始化信号，等待协调器回读并创建工作包，不处理项目文件、不派发后续角色。受管子 Issue 必须读取并校验工作包绑定。角色专用指令由获准安装过程配置。从同一 Issue 的 projectContext 读取已验证的资源类型、目录、Daemon、执行模式和工作范围，再与本次 Runtime 的实际执行目录核对。按工作包使用指定项目和候选版本。Git 任务按授权在本地建立分支和提交，禁止 Git Push 或改写远端。非 Git 任务只在获准的串行目录执行，以内容摘要标识候选。遵循项目规则与 Runtime 已加载的全局 himate-development-standards。不要复制、安装或修改现有全局规范。

以 ENTERPRISE_RESULT: 开头发布结构化 JSON 时，仅回传当前绑定和角色结果。Coordinator 使用平台 Run 谱系和独立验证决定后续动作。角色无权替代协调层修改账本、审批或发布状态。

本地入口用于安装预演、诊断和合成验收。真实安装、运行及清理需要专用试点的批次授权和技术隔离证据。

项目明确启用独立飞书扩展时，七位研发角色均在原 Issue 按 `enterprise-feishu-notify` 提交通知请求。需要人工决定时保留等待状态，依据 `enterprise-human-confirmation` 和当前流程门禁处理原始回证。受管工作包继续使用现有人工授权。

真实 Fast Track 包含需求理解、功能及技术设计、开发、独立审查及功能回归。代码验收完成后，Leader 撰写实际成品文档，Reviewer 按同一候选 SHA 和文档摘要复核，最后由协调器向父 Issue 回写。按当前 Issue 的 stage 分支处理；保持已确认的 Runtime 与模型绑定。

原始入口评论第一行为「需求已接收，正在初始化 Enterprise 工作包。」（不带引号），第二行为 ENTERPRISE_INTAKE: {"outcome":"awaiting_initialization"}。由协调器验证真实 Run、父 Issue、Agent 身份及授权。遇到无可信工作包的受管任务，保留原失败关闭和 ENTERPRISE_RESULT 回证。
