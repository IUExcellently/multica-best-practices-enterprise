# 公司基线逐文件融合决策

C 为公司版，O 为社区版，E 为 Enterprise。每项资产先核验公司现有实现与能否满足需求，其次评估社区优化和 Enterprise 增强。原有文件级索引及 Agent、Skill、Squad 矩阵在仓外追加 V2 核验、差异、决策和来源。路径按原仓根目录列出，`T` 代表 `templates/zh_CN`。

| 本地快照 | 分支及 HEAD | 开发前工作树 | 资产版本 |
| --- | --- | --- | --- |
| 公司 | `master` · `694fb9b` | 干净 | 日志版本 `v0.0.134`，16 Agent / 37 Skill / 5 Starter |
| 社区 | `main` · `1424872e13725bc052c1b9017f877057dba678f4` | 干净 | 日志版本 `v0.0.17`，15 Agent / 29 Skill / 3 Starter |
| Enterprise | `main` · `ebd1520651ce6b01e24d578dc2b091fd61e8e45c` | 36 个已跟踪修改、75 个未跟踪文件 | `1.0.0-local` / `1.5.0-candidate`，已有三角色及专业候选 |

Keep 保留公司实现。Adapt 较小适配。Merge 合并实际互补能力。Extend 保留原能力并增量补齐。Optional 按需启用。Deprecated 退出默认路径且保留兼容。Replace 需要替代证据，本轮没有替换公司角色体系或 Starter。两份参考仓根许可为 MIT。公司专有资产的发布依公司授权，私有装配按实际审批留在授权环境。公开分发的社区 Skill 与原始许可逐项登记。 [来源账](../package/enterprise/sources.json)

| 模块 / 原文件 | 决策与证据 | 成本 / 风险 | 验收 / 阶段 |
| --- | --- | --- | --- |
| C+O `T/agents/leader.md`、O `docs/zh_CN/FLOW.md`；C `T/skills/shared/multica-worker-contract/references/triage-and-backlog.md` | 融合。沿用公司四维分诊，加入开源 Required/N/A 与裁剪；Leader 只批准意图，执行入口校验。C04、C15、O04、O07 | 中；复杂任务误选轻模式 | B01–B03 模式可解释，未经授权不能派发；V2 |
| C `T/skills/shared/multica-worker-contract/SKILL.md` 及 `references/worker-contract.md`、C `T/squad/software-development/issue.md` | 保留公司。提取简报、批准令牌、证据、失败语义到结构化工作包，旧 Issue 双读并待人工确认。C12–C14 | 高；旧证据误继承 | 旧 Issue 可只读，版本或权限不明不能启动；B06、B10；V2 |
| C `T/squad/software-development/squad.md`、C `T/squad/software-development-professional/squad.md`、O `T/squad/software-development-reviewed/squad.md` | Extend。保留公司各自 Starter 与 G0/E0、G1–G8。采用社区可裁剪与独立验收，原生父子 Issue 和内置唤醒承担常规交接。Managed 继续使用已有状态机。C05、C06、O05、O06、R06 | 高，同一完成事件的双唤醒可能重复执行 | 本地重复回读、未明写入和依赖未通过检查，在线并发与 B04–B08 待验证 |
| C `T/squad/bug-fix/squad.md` 与 `T/skills/shared/multica-bugfix-playbook/SKILL.md`、O `T/squad/bug-fix/squad.md` | 融合。公司缺陷取证和关联规则，开源最小复现和独立回归链。O09、C01、C09 | 中；高风险缺陷被轻量放行 | 独立复验，不明风险升级 Standard；V2 |
| C `T/squad/investigate/squad.md`、`T/squad/refactor/squad.md` | 保留公司。调查为只读工作包，重构保留行为基线和回滚约束。C01、C10、C11 | 低至中；调查误写 | 调查角色无写凭据，重构行为基线可复验；B03；V2 |
| C `T/agents/{product-manager,architect,designer}.md`、`T/skills/product-manager/multica-pm-decision-closure/SKILL.md`，O `docs/zh_CN/FLOW.md` | 融合。保留确认决策与 AC 追溯，按任务就绪度派角色。C17、C30、O07 | 中；决策责任混淆 | 缺确认决策必须等待，已就绪任务只读现有 AC；V2 |
| C `T/agents/{frontend-developer,backend-developer}.md` 及 `T/skills/{frontend/multica-frontend-impl,backend/multica-backend-impl}/SKILL.md` | 保留公司。域内能力保留，企业规范改走全局 Skill 引用。C01、C21 | 中；业务指令冲突 | 同 repo/SHA、路径无交叉，技能读取有证据。V1 只处理入口，V2 才授权并行 |
| C `T/agents/reviewer.md`、`T/agents/{arch,backend,design,frontend,product,test}-reviewer.md`、`T/skills/reviewer/multica-review-security/SKILL.md`，O `docs/zh_CN/gates-and-evidence.md` | 融合。默认独立综合审查，保留专业规则按风险加载，复用开源独立判定。C35、C45、O10 | 中；审查重叠或失去独立性 | 实现者无法签自己的门，一个 Findings 集可追溯到 SHA；V3 |
| C `T/skills/{leader/multica-verification,tester/multica-test-orchestration,tester/multica-test-t2-coverage}/SKILL.md` 及 `T/skills/leader/multica-verification/scripts/preflight_g7.py` | 融合。保留 T2 和 G7 预检，采用开源硬门原则，由可信 CI 复判。C17–C20、C49、O10 | 高；报告形态过检便被当 PASS | 错 SHA、CI 失败、环境漂移均阻塞；B07、B10；V1 入口 V3 强制 |
| O `T/skills/tester/multica-test-t1-design/scripts/fetch_all.py`、`T/skills/tester/multica-test-t3-api-automation/scripts/validate.py`、`T/skills/devops/multica-artifact-cicd-sync/scripts/{trigger_cicd,resolve_skills}.py` | 引入开源测试/适配契约；修复或选用公司健康对应入口，移植前 AST/实际解析器校验。O16–O19、T02 | 低；开源双语六个文件解析失败 | 双语入口 parse、mock 调用和错误码通过；V1 |
| C `T/MULTICA.md`、O `T/MULTICA.md` | 融合。项目声明保留公司能力与 CI 输入，补开源多仓/平台映射和角色路径归属。C21、O13、O21、R11 | 中；模板覆盖已存在规则 | 接入仅登记/引用，worktree 及项目指南哈希前后一致；V1/V2 |
| C `T/skills/platform/multica-platform-local-deploy/config.yaml`、`scripts/deploy.py`、`scripts/lib/{lease,deploy_flow}.py`（该 Skill 内），C `T/agents/devops.md` | 保留公司可用适配。默认迁移阻断、租约或真隔离，CI 执行受保护动作。C22–C25、R01、R08 | 高；回滚仅到旧服务版本 | 无授权拒绝，双任务锁与版本证据通过；V1 限权，V3 证据闭环 |
| C `T/skills/platform/multica-platform-feishu-docs/SKILL.md` 与 `scripts/{upload_file,manage_node}.py`（该 Skill 内） | 重新设计发布边界。验证受限暂存、ACL/密级与回执后发布引用。C29、R02 | 中；失败后已有可见对象 | 合成敏感文档密级失败，外部不可读并有隔离回执；V1 |
| C `T/skills/platform/multica-platform-feishu-notify/scripts/notify.py` 与该 Skill 的 `SKILL.md` | 保留公司卡片语义，重新设计外发防重。Multica Inbox 优先。C26–C28、R07 | 中；超时已送、重复通知 | 每收件人和提醒键有一份可核回执，超时重查；V1 默认关闭、V3 才启 |
| O `docs/zh_CN/platform-collaboration.md`、O `T/skills/platform/multica-platform-{jira,confluence,jenkins,knowledge-base}/SKILL.md`，C 的 Apifox、Figma 各同名 Skill | 引入开源平台适配分层。选择一项业务需要的适配器验证，标准接点为产物 URI/外部动作回执。O12、O18、C29 | 中；生态耦合、无授权调用 | 未启用集成时核心流程可运行；授权边界测试通过再启，V1 仅修受选入口，V4 按需 |
| C `scripts/multica-sync/{install,bootstrap_squad,clone_squad,sync_agents,sync_agent_env,sync_skills,multica_client}.py` 与 O 同名预演、克隆路径 | 保留公司并吸收最小手工装配、精确 dry-run。回读、阶段止损、禁明文默认。C37–C40、O14、O15、R12 | 中；部分写入或凭据落盘 | mock 故障无越界写，第二次 dry-run 差异准确；V1 |
| C `scripts/checks/run_all.py`、`scripts/checks/{check_skill_contract,check_i18n_parity}.py` 与 C 手工合并约束 | 保留公司自检，加入入口解析并接入融合仓 CI，和业务仓质量门分别验收。C03、C41–C43、T02 | 中；CI 配置草案未受保护 | 故意破坏契约的融合仓 PR 无法合入；V1 |
| C `T/skills/shared/multica-thermos/SKILL.md` 与 O Reviewed 小队的固定多重门 | Optional。保留缺陷和高风险场景的公司深审。按 Starter 裁剪重复质量角色，同一完成事件的第二套唤醒退出默认路径。C36、C45、O05、R05、R13 | 低，按需深审保留独立责任 | 主审与规范化 Findings，历史门可回读 |
| C `T/agents/knowledge-admin.md`、`T/skills/shared/multica-knowledge-graph/SKILL.md`、`T/skills/platform/multica-platform-graphify/SKILL.md`、`T/skills/shared/multica-worker-contract/references/risk-model.md` | 暂缓实施。跨仓图谱、动态智能体池与高级风险模型由实际需求触发。C32–C34、C46、C47 | 高；知识陈旧、隐私与调用成本 | 只有获得来源/模型授权、有效期和测得收益才启动；V4 |

## 实施边界

- 证据取自同 Git 快照的本地审计，开源发布副本以[公开报告](https://github.com/IUExcellently/multica-best-practices-analysis)核对报告身份。迁移中的旧编号以项目和模板版本为键建立语义映射。
- 公司版核心契约和实现按条目引入。开源侧首次只移植裁剪、独立验证与已选适配契约。平台兼容修复与真实供应端认证分开测试。

引入脚本或模板以 [来源准入](security-and-permissions.md#公共核心与私有适配准入) 为前提。V1 刚需为初始化、安全、Fast Track 及独立验证，部署与外发适配随试点必要性单独决定；保留原矩阵的复用候选。

## 专业智能体融合结果

三份源码按本地审计基线读取。以下数量以中文模板为角色定义，英文版为同一模板的翻译。专业候选独立于现有三个真实 Agent。

| 来源 | 已有 Agent | 已有 Skill | Squad/Starter |
| --- | ---: | ---: | ---: |
| 社区审计快照 `1424872` | 15 | 29 | 3 |
| 公司审计快照 | 16 | 37 | 5 |
| Enterprise 融合前 | 3 | 1 | 1 套安装模板 |
| Enterprise 本轮候选 | 13 个专业角色材料，1 个现有 Leader 候选 | 2 个独立 Enterprise Skill，1 个开源 Skill 原样复用 | 1 套专业 Native 候选 |

公司原始 16 角色中，Leader、ProductManager、Architect、Designer、FrontendDev、BackendDev、Tester、DevOps、Reviewer 和六类专业 Reviewer 随实际 Starter 复用。KnowledgeAdmin 保留公司按需入口。原 Enterprise Leader 与 Reviewer 对应公司同职责，通用 Developer 继续支持 Fast Track 兼容。公共专业模板保留为可选适配，对应公司的角色 ID 与职责。 [社区固定版本](https://github.com/it235/multica-best-practices/tree/1424872e13725bc052c1b9017f877057dba678f4/templates/zh_CN)

| 资产 | 决策及验收 |
| --- | --- |
| 公司 `agents/leader.md`、Starter 与工作契约 + 社区交付物裁剪 + Enterprise Native | Merge。保留公司实际分诊、阶段和角色，增量加入原生回读、幂等建议、恢复及成品闭合。共用平台 Agent 升级须核验原受管绑定。 |
| 公司 `agents/{product-manager,architect,designer,frontend-developer,backend-developer,tester,devops}.md` | Keep。直接按本地 Starter 引用原角色和 Skill。现有公共模板提供独立角色适配。QA 仍需真实联调，DevOps 在 Enterprise 项目先核验权限和实际回执。 |
| 公司 `agents/*-reviewer.md` | Keep。按域或影响面启用，使用独立身份。企业专项审查按实际授权和风险加载。 |
| 社区 `skills/reviewer/multica-review-backend/SKILL.md` | Optional。公共路径继续携带原文和 MIT 许可。公司路径优先用公司对应 Skill。 |
| 社区 `skills/leader/multica-verification/SKILL.md`、`skills/tester/multica-test-orchestration/SKILL.md` 和公司同类实践 | Merge。通用验证、测试路由和阶段闭合用独立方法表达，沿用项目已有工具、候选 SHA 和 Multica 实际运行证据。 |
| 社区 `squad/software-development*/squad.md`、`squad/bug-fix/squad.md` 和公司专业队模板 | Merge。保留轻量、可裁剪与专项评审。Native 直接用平台子任务及内置唤醒；Managed 继续承担强门、授权和需要确定性的动作。 |
| 全栈合并角色、独立 Security Reviewer、Knowledge Maintainer | 后端与前端已有独立角色，常规任务用对应专长。专项安全检查使用已批准的专项审查能力；只有出现独立岗位缺口才新建。 |

## V2 验收与证据

| 验收 | 本次事实与入口 |
| --- | --- |
| 公司基线、角色、Skill、Squad | 装配器读取公司 Git 快照与 Starter 实际角色、Skill 依赖和支持文件。中英文五套预演均通过，常规 9 角色、专业 14、缺陷 5、重构 7、调查 4。公司总计 37 个 Skill，按选定角色加载。 [装配清单](agent-setup/professional-assembly.json) |
| 公司增强与社区补充 | 扩展原生父子任务、依赖回读、有限恢复、同版证据和私有合成指令。社区补充最小角色和 Required/N/A 裁剪、独立证据以及五项公开 Skill 的复用或适配。 [来源账](../package/enterprise/sources.json) |
| 历史兼容与重复建设 | MULTBPEN-2/6 保留历史结果，三角色和 Managed 继续可用，既有专业 Leader 指令摘要通过精确兼容核验。旧三人装配退出公司专业默认路径；相同阶段双重唤醒退出默认策略。 [Native 流程](native-workflow.md) |
| 普通需求、PRD 及全流程 | 专用 Native 项目直接接收原始 Issue 和可读取的资料。计划、独立审查、联调、两轮返工和成品闭合有框架契约；真实专业选择、附件 Runtime 读取、前后端联调与回归仍待目标环境验收。 [V2 契约](../tests/contracts/test_enterprise_v2.py) |
| 安装升级与 Runtime | 先按实际 ID 和摘要发现、复用、查看差异，再按确认范围人工应用，可回读校验和按快照回滚。Codex、Claude Code、Kiro 为核心目标，Qoder 作为扩展。 [装配与回滚](install-lifecycle.md#公司基线装配与升级) |
| 已实测及限制 | 历史实测覆盖原生唤醒、三人开发、审查、返工与成品文件。当前 V2 实测限定在本地真实源码预演、打包及合成契约。认证自动恢复、在线防重与并发、服务端鉴权、宿主隔离、完整无人运行及 Level B 仍待验收。 [验收标准](acceptance-criteria.md) |
