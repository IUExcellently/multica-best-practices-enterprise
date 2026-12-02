# Enterprise 角色装配材料

公司已授权环境从 [公司基线装配](../install-lifecycle.md#公司基线装配与升级) 开始。按实际 ID 复用公司原角色和 Skill，再对 Leader、Squad 与必要 Skill 执行增量升级。以下三角色用于现有 Fast Track 和 Managed 兼容，也可作为公共环境的原生试点入口。

默认请求 Semi-Automatic。只有经核验的原生接口支持创建未绑定 Runtime 的 Agent，才会创建无绑定身份。在 Multica 0.13.0 的本机官方 CLI 与 Desktop 创建流程中，Runtime 是必填项，因此本次选择 Manual。[官方创建说明](https://multica.ai/docs/agents-create)

一次创建以下三个角色。每份文档包含名称、描述、可直接复制的 Instructions、Skills、工具和权限。自动安装读取同一份 Instructions。

- [Enterprise Leader](enterprise-leader.md)
- [Enterprise Developer](enterprise-developer.md)
- [Enterprise Reviewer](enterprise-reviewer.md)

在专用测试 Workspace 打开团队 → Agents → New agent。先按自己的授权选择 Runtime，在 Configure 步骤填写名称、描述和 Instructions，Access 选择 Only me，实际模型显式选择，随后保存 Agent。保持三条独立角色身份。配置时勿分派 Issue、启动 Agent Builder、触发测试对话或接入企业通知。Skill 和 Squad 在回读确认后由装配入口处理。

完成后回复“三个 Agent 已创建并绑定”，确认所处 Workspace 即可。系统按 ID、完整角色指令和真实绑定回读。运行授权还需明确引用获准账户、Daemon 和成本，禁止传送 API Key。

- [Runtime 和模型绑定](runtime-binding-guide.md)
- [Squad 后续组装](squad-setup-guide.md)
- [绑定字段示例](agent-binding.example.json)

## 专业研发小队候选

以实际公司 Starter 角色清单为主。首次专业装配优先复用现有专业身份。候选提供 [装配清单](professional-assembly.json)、[专业 Leader 增量](professional-leader.md)、[Squad Instructions 增量](professional-squad.md) 和 [Skill 挂载](professional-skills.md)。

Standard 按范围启用架构、前后端、Tester 与可独立验收的 Reviewer。Full Lifecycle 从公司专业 Starter 按需选择其余角色。现有通用 Developer 保留 Fast Track；KnowledgeAdmin 保留公司本地按需角色。以下公共 Instructions 用于公司模板不可用且明确选定公共路径的场景。

- [需求](professional-product-manager.md)、[技术架构](professional-architect.md)、[交互设计](professional-designer.md)
- [前端](professional-frontend-developer.md)、[后端](professional-backend-developer.md)、[QA](professional-tester.md)、[DevOps](professional-devops.md)
- [产品审查](professional-product-reviewer.md)、[架构审查](professional-arch-reviewer.md)、[设计审查](professional-design-reviewer.md)、[前端审查](professional-frontend-reviewer.md)、[后端审查](professional-backend-reviewer.md)、[测试审查](professional-test-reviewer.md)

同名 Agent 要按实际 ID、职责、版本、Skill、Runtime、模型、Squad、运行状态和所有权复核后再复用。手动绑定仅用于确需新增的角色。既有绑定继续沿用。

首批四角色的 Desktop 创建、必需 Skill 和 PRD 提交流程见 [七人小队试点装配](standard-pilot-setup.md)。
