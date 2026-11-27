# ADR-001 原生优先与单项 Provider

状态：提议。

本机内置 CLI 为 0.13.0，Server 构建号未知。原生 Issue、Agent、Squad、Run、唤醒和统计减少自维护面，依赖等待的终结语义和权限证据还需要试点。

采用同一契约下的 Native、Hybrid、Fallback 和 Unavailable。Native 通过目标范围验证后优先，Hybrid 只补业务缺口。Leader 路由作为首个候选，direct 在经验证无重复派发时再启用。将每个工作包固定到提供者绑定与证据快照。整套版本包分叉会增加 Prompt、Skill 和配置维护成本，因此只维护一套业务流程。

代价是每项能力需要范围指纹和独立测试。回退为冻结受影响自动写入并使用已验证的人工操作或入口。
