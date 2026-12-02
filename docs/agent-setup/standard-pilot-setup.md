# 七人小队的首次 Standard 试点

## 创建与绑定

当前 Multica 创建 Agent 时要求在线 Runtime。进入同一 Workspace 的 **Agents → New agent**，每次由用户选择当前 Mac 上的 Runtime、模型及已授权账号。填入以下名称和描述，复制相应文件中 `完整 Instructions` 的整个代码块。Access 设为 **Only me**，不运行 Builder 或首个任务。若填写工具权限，采用对应文件说明及当前试点约束。

| 名称与 Instructions | 描述 | 必需 Skill | 可选能力 |
| --- | --- | --- | --- |
| [Enterprise Architect](professional-architect.md) | 技术方案、API 和数据契约、依赖及影响分析 | `multica-technical-design` | 已批准的本地契约工具 |
| [Enterprise Frontend Developer](professional-frontend-developer.md) | 页面、组件、交互、接口对接及本地自测 | `multica-frontend-impl` | 项目浏览器或可访问性检查 |
| [Enterprise Backend Developer](professional-backend-developer.md) | API、业务逻辑、数据处理及本地自测 | `multica-backend-impl` | 项目 API 契约和单元测试工具 |
| [Enterprise QA](professional-tester.md) | 独立真实联调、异常、功能与回归 | `multica-test-t1-design`、`enterprise-delivery-evidence` | 项目实际覆盖率、API 和浏览器工具 |

各角色文件给出完整 Instructions、推荐模型能力、工具权限及固定版本来源。当前工作树适用时，由 Runtime 原生加载全局 `himate-development-standards` 并记录证据。无需将企业规则安装为 Workspace Skill。

保存后可回复“四位已创建并绑定”，由装配复查按 Agent ID 核对同一 Workspace、精确 Instructions、私有权限和实际绑定，并将四个 Agent 加入 **Enterprise Development Squad**。若通过 Desktop 完成最后一步，进入 **Squads → Enterprise Development Squad → Members**，追加这四位，并在 Agent 详情检查上述 Skills。现有 Leader、Developer、Reviewer 和 Leader 交接模式保留。确认 Squad 已列出七个成员，再分派 PRD。

## 提交下一份 PRD

1. 在获准的既有 Project 创建一个新父 Issue。正文首行是 `<!-- enterprise-workflow:native -->`。
2. 写清目标、验收项、允许改动范围、可用的本地联调环境及数据边界。附 PRD、设计稿和接口文档。已有可读资料直接复用。
3. 将 Issue 设为 Todo，并分配给现有 Enterprise Leader。通过 Squad 分配也由现有 Leader 接收。Backlog 只保存归属。
4. 观察父 Issue 下按职责出现的子任务。验收时查看同候选的开发、真实前后端联调、独立审查、回归和成品文档。若账户过期，恢复原账户后只在父 Issue 回复一次，供 Leader 对账已有子任务及 Run。

第二次真实执行前仍需回读四角色 Runtime 的技能发现和适用工具。技术门禁、宿主隔离和完整 Level B 仍以单独实测为准。

## 已装配状态

- 2026-11-30 原生回读确认现有 Leader 已升级到 `1.6-professional-candidate`，Squad 已采用专业指令并保留 Leader 交接和现有三个成员。
- 主 Skill `multica-enterprise` 为 revision 6。Leader 增量绑定派发与验收，Reviewer 增量绑定验收和开源后端审查。Developer 保持主 Skill 和原指令。三者原 Runtime、模型配置及权限读回一致。
- 七个独立 Skill 已导入并逐项读回。两个 Enterprise Skill 为 revision 1；五个 MIT Skill 附原许可证，平台在导入时过滤 ZIP 根目录 LICENSE，已通过受版本约束的文件接口补写并回读 `references/LICENSE.md`，现为 revision 2。
- 四个新实例已加入原 Squad。七位成员及其角色已回读。Architect、Frontend Developer、Backend Developer 和 QA 均沿用用户选择的 Claude Code 及同一在线 Daemon，专业 Skill 已逐位回读。前端 Agent 的显示名称移除了误带的 Markdown 井号，保留原 Agent ID。第二次真实研发尚未开始。
