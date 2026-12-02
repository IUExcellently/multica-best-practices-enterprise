# 融合基础设计

## Context

本机 Desktop 和内置 CLI 为 0.13.0，Daemon 注册在线，托管 Server 精确版本未知。平台的任务依赖与唤醒可以减少调度工作。终结依赖包括取消，企业推进需要可信成功证据。运行身份需要外部隔离和 Git/CI 强门。细节见 [能力矩阵](../../../docs/platform-capability-matrix.md)。

## Goals / Non-Goals

在单一平台协作主链上建立可运行的企业控制面。按能力探测，保留同一套 Prompt 和工作流，确保历史任务可读、旧证据不能晋级。V0 交付设计与 OpenSpec，不运行试点写入。后续按 [路线图](../../../docs/implementation-roadmap.md) 分期验收。

## Decisions

1. 原生 Multica 拥有平台对象与 Run 调度。融合层拥有工作包修订和动作，Git/CI、部署系统拥有关联证据。避免替代调度器的多套执行来源。[Provider 架构](../../../docs/provider-architecture.md)
2. 环境指纹和实测契约决定单项 Provider，版本只提供探测线索。一套工作流程可混用已验证的各类提供者。原生缺失时以经验证的自主兜底补足。人工接管独立计量及验收。[注册表](../../../docs/capability-registry.md) · [降级](../../../docs/fallback-strategy.md)
3. 状态与动作预留必须有同一原子提交和 CAS 语义。V1 持久化最小原子状态及动作，V2 验证单项目单协调写者文件方案；跨主机需求或可靠性不满足才提出新选型。[工作包](../../../docs/work-package-protocol.md) · [状态机](../../../docs/task-state-machine.md)
4. Leader 输出意图，执行入口复判状态、权限、依赖与方案。初始试点可用 Leader。普通交接自动选择 Direct、Hybrid、Leader 自动中转、结构化自动交接；风险与关键异常回 Leader。[角色](../../../docs/agent-role-design.md)
5. 通过宿主、Git 和 CI 控制分权、目录、出站与高风险行动。独立验证绑定当前 SHA、真实部署和证据。按现有全局规范来源加载，使用未污染的业务规则。[权限](../../../docs/security-and-permissions.md) · [运行时](../../../docs/runtime-compatibility.md)

## Risks / Trade-offs

- 能力发现与实际权限可能漂移。区分版本、接口、健康和权限；过期写入证据触发复核。
- 交接、提及及依赖唤醒可能叠加。一个主动触发所有者；启动时逐项校验和跨尝试副作用去重。
- 进程中断可能留下未知操作。查权威终局、有界对账、释放旧写者后迁移，否则待人工。
- Runtime Skill 送达不等同于读取。合成项目用实际 Run 和项目规则不变性独立验收。

## Migration Plan

依 V0→V4 各阶段入口和退出条件推进。原始版本作为参照，选取公司版最小基线。开启写入前以影子模式对照，故障时停止自动入口、保留强门与账本，恢复到已验证绑定或人工运转。详见[提供者迁移](../../../docs/provider-migration.md)。

## Open Questions

已确认 D1–D6。真实写入试点、身份、权限与私有来源的剩余事项见[验收与确认](../../../docs/acceptance-criteria.md)。环境及厂商相关工作在确认后开展。当前设计未绑定它们的地址、身份或服务版本。

V1 交付自动 Fast Track、最小安装初始化和核心 Runtime 基础验证。项目提供 Git、CI、部署与审批引用。独立本地验证与 Mock 可作为本地证据，正式强门须现场验证。[生命周期](../../../docs/install-lifecycle.md) · [V1 试点](../../../docs/benchmark-plan.md#v1-独立合成试点)

首次装配使用 Semi-Automatic。未绑定创建不支持时回退 Manual，保留阶段及资源权属。通过角色 Prompt 与真实 Agent ID 校验用户配置。完成账户、环境和模型授权后才装配并放行运行；已发送 Run 固定原绑定。
