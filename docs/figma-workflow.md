# Figma 设计驱动的 Native 研发

用户在 Multica 提交原始需求、PRD、Figma 节点或链接和相关资料，按项目现有方式交给 Leader。Leader 从任务、父任务及获准附件识别设计意图，在原生子任务交接文件、节点、Frame、页面、目标视口、交互、验收及来源。可用资料直接作为设计基准。前端开发、独立 QA 和 Reviewer 仍由公司 Starter 的实际角色承担。

## 外部 Skill 与平台能力

外部 `figma-ui-restore` 提供 Codex/Git 安装、Kiro GitHub Power、QoderWork 独立目录、平台路由与视觉自检。其原有工作方式先识别小程序、H5 或 Web PC 后台，再读取公共和平台细则、核对实施范围、开发、自检及截图复验。源码提供 MCP 建议配置、浏览器模板和视觉差异修复方法。独立 QA 与官方 Remote MCP 装配由本项目衔接。

| Runtime | 依赖装配与认证 | 真正可用的判断 |
| --- | --- | --- |
| Codex | 原生 Remote MCP，缺项可在获准 Run 宿主执行原生 `mcp add`，认证使用客户端 OAuth。Skill 可装配到其约定的个人技能目录。 | 当前 Codex 连接查询已通过。目标 Multica Run 的注入和节点访问待独立证明。 |
| Claude Code | 原生 HTTP MCP，使用本机私有项目作用域。会话内使用 `/mcp` 完成 OAuth。获准后可安装同一 Skill 入口及规则。 | 目标 Run 的设置可见性、OAuth、Skill 和浏览器均需回读。 |
| Kiro | 优先复用官方 Figma Power 和独立 Skill 的 GitHub Power 入口。IDE、CLI 与云会话有各自认证边界。 | 当前目标 Run 需要验证 Power 或 Skill 的实际挂载与 Figma OAuth。不写入 OAuth 客户端凭据。 |
| Qoder | 保留扩展路由。QoderWork 的 Skill 目录及 Qoder CLI 的通用 MCP 能力分别确认。 | 缺目标 Run 通过官方 Figma OAuth 的证据时，该能力不可用。 |

Figma Remote MCP 地址为 `https://mcp.figma.com/mcp`。已有官方配置和有效认证直接复用。同名冲突在当前 Runtime 内保留并报告。需要授权时按原生 OAuth 流程继续，认证后回到同一子任务。 [Figma 官方 Remote MCP](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/) · [Claude Code MCP](https://code.claude.com/docs/en/mcp) · [Kiro OAuth](https://kiro.dev/docs/mcp/configuration/) · [Qoder CLI MCP](https://docs.qoder.com/cli/mcp-reference)

## 初始化与运行回读

```sh
python3 -B -m scripts.enterprise.initializer figma \
  --snapshot <工作区私有快照> --agent <前端Agent-ID> \
  --evidence <实际Run的私有能力回证> --skill-source <获准独立Skill仓>
```

证据含 `binding`、`authority=multica-run`、Runtime 版本和 Run 证据引用。绑定包括 Workspace、Project、Agent、Runtime 类型与 ID、Daemon、执行环境和 Run ID。初始化器与工作区快照对账。再分项记录已安装、已配置、已认证、已连接、工具可见、已加载、已触发、浏览器及目标读取。有获准节点才提供节点验证回证。环境工具会话的连接结果只用于该会话。

在实际 Run 宿主另行批准预演中的缺项，使用 `--approval` 及明确的 `--runtime-directory`。授权须绑定 `planDigest`、`binding`、`hostFingerprint`、选定动作和过期时间。补齐时使用批准的本地 Git 快照及其支持文件，保留已有同名目录。MCP 通过 Runtime 原生命令配置，OAuth 保持客户端交互。执行后重新回读原 Issue，必要时按同一子任务的既有恢复规则刷新 Runtime 会话。

## 运行与独立验收

Leader 在 `native-plan` 的内部事实提交已读 `designSources`，包含 `kind`、`text` 和已确认的页面、视口及验收上下文。文件与节点缺失或歧义时暂停对应前端步骤。普通任务按原流程执行。Frontend Developer 自动查找 Skill，保留设计前核对报告，已获批准的任务实施范围可直接作为该范围确认。遇到项目规则冲突、重大设计口径变化或真正扩大范围时，按原项目规则处理。

前端通过官方 MCP 获取目标节点、设计上下文和截图，依照项目规则与 `himate-development-standards` 的实际加载结果复用组件和 token。完成业务代码、交互、响应式与截图自测。用 `figma-readiness` 的实际回证关联 Skill、官方 MCP、OAuth、设计节点与浏览器。目标项目的页面或预览无法真实渲染时，保留未验证状态。

QA 在同一候选自行打开页面并截图，采用官方 MCP 设计基准，或获准且能核对版本的静态基准。视觉回证包括独立 Agent、候选 SHA、设计摘要、基准来源与摘要、运行环境、功能检查引用、各页面节点与视口实际截图，以及差异和状态。保留用户已确认的设计差异及确认引用。Reviewer 核对实现、组件复用、维护性、最终 SHA 和 QA 证据。 [Figma 读取工具](https://developers.figma.com/docs/figma-mcp-server/tools-and-prompts/)

视觉缺陷走现有两轮返工机制。新候选重新执行受影响的独立审查、截图、视觉与功能回归。Leader 可用 `python3 -B -m scripts.enterprise figma-delivery <内部证据文件>` 生成基准、页面节点映射、截图、差异和功能证据段落，与实施说明、组件复用、限制和最终结论一起进入现有成品文档。文档复核及交付前再校验独立 QA 与最终 SHA。

## 专项 UI 走查和候选回读

- Leader 从 Issue 标题、描述、PRD、已成功读取的附件、父任务、补充评论和获准项目引用定位设计。结合 Figma 坐标、语义及实际前端范围分流。没有明确设计驱动意图的任务照常研发。缺 File Key 或 Node ID 时先查获准上下文，无法唯一定位才询问。
- 复用原生子任务和完成唤醒。按页面或 Frame、依赖和文件互斥组织高保真前端任务，传递已知范围和设计基准。开发完成后回读实际加载 Skill、官方节点源数据和截图、Git SHA、浏览器自测、路由、视口和代码变更。核对全部证据后才派专项 QA。防重基于父 Issue、候选 SHA、节点集合及走查阶段。新候选重新取证，未知写入先对账。
- QA 自动加载独立的 [figma-ui-inspection 与九节报告模板](../package/skills/figma-ui-inspection/SKILL.md#走查报告模板)。逐项核对实际 DOM、Computed Style、布局尺寸和截图，记录实际元素、属性覆盖及限制。开发人员的自测结论作为输入，QA 自行验证同版候选，保持业务代码只读。
- 默认先在父 Issue 回写报告并等待修复范围确认。已有明确授权时，局部发现按证据自动分配前端；公共组件、全局样式或主题、设计冲突及业务范围变化单独确认。最多两轮；每轮在新 SHA 上、用同设计基准与浏览器条件复验旧问题、受影响页面、新差异和功能。Reviewer 核对最终 SHA、报告、授权、回归及单份实际成品文档。

### 内部回证

- 前端阶段回证使用 `developmentEvidence`，同时单独回读权威 `terminalRunId`。专项阶段从已核验子任务传入 `verifiedDevelopment`、`frontendActorId` 及 `frontendRunId`。证据关联实际 Run 的绑定与 `figmaEvidence`、Skill 使用轨迹、候选 SHA、设计摘要、基准引用和摘要、变更路径、启动与运行页、自测、目标截图、已知差异及待核实项。开发 Run 必须各目标实际读取源数据和设计截图。
- QA 继续使用现有 `visualEvidence`，每张 `captures` 增加 `computedStyleRef`、`elementInventoryRef` 和 `counts`，报告增加 `inspection`。回证字段以走查模板及 `figma_inspection.py` 为准，证据引用来自实际工具、报告和授权位置。重新走查时交接 `previousInspection` 记录原候选、基准、环境和打开的问题，`inspection.regression` 给出视觉、功能和已复核问题清单。
- `visualRepairApproval` 仅由 Leader 按有权用户的原始授权或父 Issue 确认生成。应绑定当前 `candidateSha`、`designDigest` 和 `authorizationRef`。`auto` 仅覆盖局部且无需确认的发现，`confirmed` 必须提供逐项 `findingRefs`。未授权的发现继续待确认。用户无需手填内部回证。

现有 Managed 归属和安全门禁继续生效。离线测试用于验证识别、方案、防重和证据门禁，真实 Figma 节点、页面截图和独立验收以获准 Project 的实际 Run 为准。
