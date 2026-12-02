# Multica Enterprise 融合基础

## Why

公司版已有工作包、授权和交付规则，开源版能降低常规任务流程成本。不同 Multica 部署的能力和权限有差异，需要用统一契约复用原生协作，同时让工作包状态、强制门和运行结果可验证、可恢复。

## What Changes

- 定位为 Multica 企业级多智能体软件研发增强框架，融合经过来源准入的实践、角色裁剪与独立验证。
- 增加环境探测、能力注册、单项 Provider 选择、安全降级、状态权威和迁移规范。
- 增加工作包、修订、动作幂等、三档模式、Worktree 路径归属与可恢复执行。
- 建立由 Git、CI、环境和人类批准共同支撑的交付证据链，复用全局企业规范。
- 定义 V1–V4 实施与回滚阶段，以目标环境证明平台与 Runtime 兼容。

## Capabilities

### New Capabilities

- `platform-detection`：识别版本、有效身份、能力和证据范围。
- `capability-providers`：注册表、原生优先、混合/兜底、降级与迁移。
- `work-package-orchestration`：决策和执行分离、修订、编排、幂等和恢复。
- `delivery-assurance`：隔离、权限、证据与硬门。
- `runtime-and-compatibility`：运行时、既有 Skill 和版本兼容验收。
- `installation-lifecycle`：可分发入口、安全装配与资源归属。

### Modified Capabilities

当前为独立新融合目录，主规范为空。

## Impact

V0 产出设计和验证计划。V1 实施 Fast Track 自主闭环、最小状态及自主兜底、安装初始化与三核心 Runtime 基础验证。V2–V4 完善自主协作、企业可靠性与规模化。两个原始仓作为证据和选材来源。暂无新增公共 API、数据库 schema、消息队列或独立调度服务的选型。用户确认之后才启动 V1。

真实接入新增 Manual、Semi-Automatic 和显式授权的 Automatic 装配，Runtime、模型与账户由用户决定。
