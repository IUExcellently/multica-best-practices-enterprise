# Multica Enterprise V2

统一初始化 Skill 和离线安装包候选版本为 `2.1.0-rc.3`。使用同一入口进行公司资产盘点、只读发现、安装、升级、修复、回滚和配置健康检查。实际装配需经逐项授权。 [初始化与五套 Starter](docs/install-lifecycle.md#统一初始化-skill) · [运行时兼容矩阵](docs/runtime-compatibility.md) · [变更日志](CHANGELOG.md)

在 Multica 提交普通需求和 Figma URL 或 File Key + Node ID，分配给 Leader。前端完成后，Leader 核对真实设计读取、候选 SHA 和浏览器自测，再自动派发独立 UI 走查。QA 核查实际 CSS，默认报告后等待修复确认，明确授权的局部问题可自动返工。 [Figma 流程与 Runtime 兼容性](docs/figma-workflow.md) · [专项走查报告模板](package/skills/figma-ui-inspection/SKILL.md#走查报告模板)

开发分支提供默认关闭的独立飞书通知与人工确认扩展。可先用统一初始化器只读检查 Notification Assistant 和 Skill 装配。受控 Python 程序使用通知助手 Runtime 的环境变量，真实飞书接入须通过人工阶段授权。 [飞书扩展](docs/feishu-integration.md)

公司版是 Native 研发架构及装配基线。通过本地公司仓复用原有 Agent、Skill、Starter 和安装入口，按需增加 Enterprise 的原生派发、有限恢复和同版本成品交付。公共仓包含角色适配材料、获准的社区 Skill 与自主实现。公司指令和内部工具配置由公司授权环境提供。 [融合矩阵](docs/fusion-decision-matrix.md)

## 研发运行模式

- **Native Workflow** 是普通研发优先入口。用户在获准的 Native 专用 Project 提交普通 Issue 和资料并分配现有 Leader 或 Squad。Leader 选择公司 Starter、组织阶段和独立验证，平台原生事件负责衔接。共用入口继续支持历史标记。
- **Managed Workflow** 用于需要严格授权、独立证据、宿主隔离和 Level B 的任务。保留 Coordinator、工作包、状态账本和门禁。两个模式独立取证，既有受管任务不会因原生试点而改道。

详见 [原生研发流程](docs/native-workflow.md)。

本项目是基于 Multica 的 AI 多智能体自主软件研发协作框架。Multica 承载 Issue、Agent、Squad 和 Run。角色与 Skill 定义研发职责，独立的受管能力提供版本、授权及证据约束。当前 V1 合成本地 MVP 已验收，V1.5 同时保留本地契约和真实试点记录。

## V1 本地 MVP

可运行源码、双语模板、候选 Skill、安装验证和测试已在本仓实现。
从[本地运行与验收](docs/v1-mvp.md)开始。本地合成结果与真实 Multica 试点分开验收。

## 审阅入口

| 审阅内容 | 入口 |
| --- | --- |
| 平台现状与原生能力 | [能力矩阵](docs/platform-capability-matrix.md)、[平台探测](docs/platform-detection.md)、[版本兼容](docs/version-compatibility-matrix.md) |
| 三版融合与角色边界 | [逐文件决策](docs/fusion-decision-matrix.md)、[角色设计](docs/agent-role-design.md) |
| 核心控制与合入验收 | [目标架构](docs/target-architecture.md)、[工作包](docs/work-package-protocol.md)、[状态机](docs/task-state-machine.md)、[权限](docs/security-and-permissions.md) |
| 跨版本长期约束 | [注册表](docs/capability-registry.md)、[提供者](docs/provider-architecture.md)、[安全降级](docs/fallback-strategy.md)、[升级迁移](docs/provider-migration.md) |
| 运行验证与实施 | [运行时](docs/runtime-compatibility.md)、[基准方案](docs/benchmark-plan.md)、[兼容测试](docs/compatibility-testing.md)、[路线与 V1 文件](docs/implementation-roadmap.md)、[验收与确认事项](docs/acceptance-criteria.md) |
| 开发前确认 | [架构决策记录](docs/architecture-decisions/README.md)、[提案](openspec/changes/establish-enterprise-foundation/proposal.md)、[设计](openspec/changes/establish-enterprise-foundation/design.md)、[实施任务](openspec/changes/establish-enterprise-foundation/tasks.md) |

## 目录与 V1.5 入口

- `scripts/enterprise/` 提供合成 CLI 和独立的 `live_cli` 接入口。
- `config/`、`schemas/` 和 `templates/` 保存配置示例、协议和双语角色。
- `package/enterprise/` 保存 Skill、来源清单及小队模板。
- `tests/` 与 `scripts/checks/` 保存隔离夹具、契约及回归质量门。
- `docs/` 与 `openspec/` 保存实施、验收、兼容性和任务记录。

[V1.5 本地构建、真实试点指南及授权清单](docs/v1.5-pilot.md)。Level B 由实际目标试点另行验收。

[三角色创建材料与 Runtime 绑定](docs/agent-setup/README.md)。首次装配默认 Semi-Automatic，平台要求创建时绑定 Runtime 则回退 Manual。

## 专业研发资产融合

在 Enterprise 仓根目录使用已获准的本地公司仓。初始化器支持五套 Starter、完整资源池和自选角色，保留原指令、Skill 传递依赖及可导入的受 Git 跟踪支持文件。现有七角色小队使用明确的 ID 映射进行增量预演。

```sh
python3 -B -m scripts.enterprise.initializer catalog \
  --company-repo /path/to/company-multica-checkout \
  --output /path/to/private/catalog.json
python3 -B -m scripts.checks.v1
```

公司资产覆盖以本地 Git 快照为依据。rc.3 固化作用域明确的原生完成和 Figma 裁决，并核查派发目标的 Runtime 是否在线。线上装配、角色实际加载及新版完整链路需分别验收。MULTBPEN-2 和 MULTBPEN-6 保留为历史 Fast Track 运行基线。

- [专业研发小队、角色 Instructions 和 Skill 装配](docs/agent-setup/README.md)
- [增量装配、升级及回滚](docs/install-lifecycle.md#公司基线装配与升级)
- [资产融合决策及业务试点](docs/fusion-decision-matrix.md)
- [OpenSpec 专业小队变更](openspec/changes/fuse-professional-agent-assets/proposal.md)
