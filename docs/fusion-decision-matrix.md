# 逐文件融合决策

C 为公司版 `694fb9b`，O 为开源版 `1424872`。路径按原仓根目录列出，`T` 代表 `templates/zh_CN`。实施时同步已采用的英文同名模板，验收以同语义为准。证据编号来自本地[完整审计证据索引](../../../../../Desktop/multica-best-practices-analysis/16-evidence-index.md)，先前离线结果只用于定位问题。低成本指单脚本/模板可独立验证，中指跨角色或适配器协作，高指跨权威状态、恢复或平台权限验证。此表列的是融合仓选材。

| 模块 / 原文件 | 决策与证据 | 成本 / 风险 | 验收 / 阶段 |
| --- | --- | --- | --- |
| C+O `T/agents/leader.md`、O `docs/zh_CN/FLOW.md`；C `T/skills/shared/multica-worker-contract/references/triage-and-backlog.md` | 融合。沿用公司四维分诊，加入开源 Required/N/A 与裁剪；Leader 只批准意图，执行入口校验。C04、C15、O04、O07 | 中；复杂任务误选轻模式 | B01–B03 模式可解释，未经授权不能派发；V2 |
| C `T/skills/shared/multica-worker-contract/SKILL.md` 及 `references/worker-contract.md`、C `T/squad/software-development/issue.md` | 保留公司。提取简报、批准令牌、证据、失败语义到结构化工作包，旧 Issue 双读并待人工确认。C12–C14 | 高；旧证据误继承 | 旧 Issue 可只读，版本或权限不明不能启动；B06、B10；V2 |
| C `T/squad/software-development/squad.md`、C `T/squad/software-development-professional/squad.md`、O `T/squad/software-development-reviewed/squad.md` | 重新设计。公司流程语义和开源裁剪合入单一状态机，使用原生事件作为线索，消除应用层重复注册。C05、C06、O05、O06、R06 | 高；默认交接与显式唤醒重叠 | 二次/乱序回传不重复派发，重启后可追踪；B04–B08；V2/V3 |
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
| C `T/skills/shared/multica-thermos/SKILL.md` 与 O Reviewed 小队的固定多重门 | 删除默认链路的重复派发与重复门号说明。保留高风险按需深审用途及旧门映射。C36、C45、O05、R05、R13 | 低；过早删除必要审查 | 一次主审和规范化 Findings，历史门可回读；V2/V3 |
| C `T/agents/knowledge-admin.md`、`T/skills/shared/multica-knowledge-graph/SKILL.md`、`T/skills/platform/multica-platform-graphify/SKILL.md`、`T/skills/shared/multica-worker-contract/references/risk-model.md` | 暂缓实施。跨仓图谱、动态智能体池与高级风险模型由实际需求触发。C32–C34、C46、C47 | 高；知识陈旧、隐私与调用成本 | 只有获得来源/模型授权、有效期和测得收益才启动；V4 |

## 实施边界

- 证据取自同 Git 快照的[本地审计](../../../../../Desktop/multica-best-practices-analysis/README.md)，开源发布副本以[公开报告](https://github.com/IUExcellently/multica-best-practices-analysis)核对报告身份。迁移中的旧编号以项目和模板版本为键建立语义映射。
- 公司版核心契约和实现按条目引入。开源侧首次只移植裁剪、独立验证与已选适配契约。平台兼容修复与真实供应端认证分开测试。
