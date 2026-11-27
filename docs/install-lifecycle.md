# Enterprise Skill 安装与初始化生命周期

发布载体候选为可分发的 Enterprise Skill 或安装包，包含入口说明、锁定版本的清单、最小脚本与校验器。下表中的名称是逻辑操作。Multica 官方说明提供 Skill 导入及 CLI 基础能力的证据。V1 在独立授权范围验证 Desktop 单一 Skill 能否完成初始化、权限提示、装配和回读；能力不足时采用明确的本地安装脚本搭配已验证 CLI/API，由用户以受限身份运行。[Multica Skills](https://multica.ai/docs/skills) · [固定版本 CLI 指南](https://github.com/multica-ai/multica/blob/v0.13.0/CLI_AND_DAEMON.md)

| 操作 | 计划、执行与回读 |
| --- | --- |
| install | 校验可验证的来源、版本、许可和摘要。默认 dry-run；获准后安装入口及项目专用文件。拒绝未知包与覆盖已有配置 |
| initialize | 自动探测 Multica、Runtime、企业 Skill 和已有 Agent/Squad/Skill，按项目配置生成新增、修改、复用、冲突与缺失清单。批准绑定工作区、身份、动作和计划摘要，应用后回读与健康检查，随后可接收需求 |
| diagnose | 只读输出组件、作用域、权限、兼容等级、上下文与缺失原因。敏感信息仅以引用保留 |
| validate | 检查实际 ID、权限、配置摘要、Skill 实际加载与工作包契约。Mock、真实读和授权写分开报告 |
| update | 核验版本与来源变更、受影响范围及绑定，最小差异更新自有或明确授权管理的资源；保护在途工作包，回读健康后才启用 |
| repair | 逐项对账差异和部分失败，确认未施加才重试，支持按已验证的代偿/回滚计划恢复 |
| uninstall | 停止新活动并对账。按授权范围停止或撤销本项目拥有的资源。保留用户自建 Agent、任务、项目代码、全局规范和其他项目资源；共享资源移除项目引用即可 |

资源账本按 `workspace/project/installationId/logicalResourceId` 索引实际 ID、版本、来源、管理权、依赖、期望摘要和上次回读值。按实际 ID 和稳定目的标识匹配，同名异主冲突待决。应用前重检差异，先持久化动作和快照，逐项执行与回读。未知写入暂停对账；部分失败保留已知结果，回滚仅限经授权且有已验证逆操作的差异。重复初始化不得产生同名重复资源。故障、权限拒绝、所有权冲突或孤儿记录均可在诊断中看到。

V1 重点为 install、initialize、diagnose、validate 的最小闭环与失败/修复计划。update、repair、uninstall 的写入能力随各阶段和试点授权实现。全局规范发现与项目冲突处理遵循[运行时契约](runtime-compatibility.md)。项目初始化提供 Git、CI、验证器、部署环境与审批引用，默认无生产能力。
