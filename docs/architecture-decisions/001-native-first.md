# ADR-001 原生优先与单项 Provider

状态：已确认。

本机内置 CLI 为 0.13.0，Server 构建号未知。原生 Issue、Agent、Squad、Run、唤醒和统计减少自维护面，依赖等待的终结语义和权限证据还需要试点。

采用 Native → Hybrid → Autonomous Fallback → Manual Recovery → Unavailable。Manual Recovery 独立统计。交接依次选择 Direct、Hybrid、Leader 自动中转、结构化自动交接；初始试点可先用 Leader，实测后新包按能力自动选择。将每个工作包固定到提供者绑定与证据快照。整套版本包分叉会增加 Prompt、Skill 和配置维护成本，因此只维护一套业务流程。

代价是每项能力需要范围指纹和独立测试。回退为冻结受影响自动写入并使用已验证的人工操作或入口。
