# Multica Enterprise 融合版本

本项目是基于 Multica 的企业级多智能体自动化软件研发能力增强框架。正常、低风险、已授权的需求进入自主派发、交接、审查、测试、返工和交付。当前交付为 V0 复审与 V1 实施设计。公司定制版提供工作包、授权、证据及实施工具的基础，开源版提供流程裁剪、平台适配与独立验证方法。Multica 承载 Issue、Agent、Squad 和 Run，融合层控制工作包版本、派发条件、证据与权限。

## V1 本地 MVP

可运行源码、双语模板、候选 Skill、安装验证和测试已在本仓实现。
从[本地运行与验收](docs/v1-mvp.md)开始。本地合成结果与真实 Multica 试点分开验收。

## 审阅入口

| 审阅内容 | 入口 |
| --- | --- |
| 平台现状与原生能力 | [能力矩阵](docs/platform-capability-matrix.md)、[平台探测](docs/platform-detection.md)、[版本兼容](docs/version-compatibility-matrix.md) |
| 两版融合与角色边界 | [逐文件决策](docs/fusion-decision-matrix.md)、[角色设计](docs/agent-role-design.md) |
| 核心控制与合入验收 | [目标架构](docs/target-architecture.md)、[工作包](docs/work-package-protocol.md)、[状态机](docs/task-state-machine.md)、[权限](docs/security-and-permissions.md) |
| 跨版本长期约束 | [注册表](docs/capability-registry.md)、[提供者](docs/provider-architecture.md)、[安全降级](docs/fallback-strategy.md)、[升级迁移](docs/provider-migration.md) |
| 运行验证与实施 | [运行时](docs/runtime-compatibility.md)、[基准方案](docs/benchmark-plan.md)、[兼容测试](docs/compatibility-testing.md)、[路线与 V1 文件](docs/implementation-roadmap.md)、[验收与确认事项](docs/acceptance-criteria.md) |
| 开发前确认 | [架构决策记录](docs/architecture-decisions/README.md)、[提案](openspec/changes/establish-enterprise-foundation/proposal.md)、[设计](openspec/changes/establish-enterprise-foundation/design.md)、[实施任务](openspec/changes/establish-enterprise-foundation/tasks.md) |

## 本地目录

```text
multica-best-practices-enterprise/
├── README.md
├── docs/
│   └── architecture-decisions/
└── openspec/
    ├── config.yaml
    ├── specs/
    └── changes/establish-enterprise-foundation/
        ├── proposal.md
        ├── design.md
        ├── tasks.md
        └── specs/
```

V1 确认后按需引入公司版同路径的 `templates/{zh_CN,en_US}/`、`scripts/multica-sync/`、`scripts/checks/`，以及融合仓专用 CI 入口。V1 计划在 `schemas/` 落工作包契约、在 `scripts/enterprise/` 放最小执行入口与提供者，实际语言和存储随验证结果定。运行状态和测试产物放在经授权的项目隔离空间。两原始仓各自保留。

2026-11-27 的证据覆盖桌面端、内置 CLI、Daemon 连接及已注册 Runtime。Server 精确构建号与授权测试项目仍待取得。受控写入、故障注入和三版本基准均待验证。本轮仅交付设计，真实平台写入需另行授权。

安装设计见[生命周期](docs/install-lifecycle.md)，试点与授权见[试点方案](docs/benchmark-plan.md#v1-独立合成试点)。
