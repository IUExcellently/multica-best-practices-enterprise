# V0–V4 实施路线与回滚

每期独立验收并保留上一阶段已验证的运行路径。阶段入口由批准、验证结论与项目隔离条件决定。开发只在本融合仓实施，实际业务平台试点通过另行授权发布。

| 阶段 | 范围与依赖 | 验收出口 | 回滚 |
| --- | --- | --- | --- |
| V0 平台基线与设计 | 本机与公开证据、两版审计、基准/兼容测试设计、待确认 OpenSpec | 只读证据可追溯、设计可评审、OpenSpec 严格校验；无授权测试记录为待验证 | 将设计目录移出或退到已确认文档版本，两个原始仓无需回滚 |
| V1 权限和入口 | 用户确认 OpenSpec。最小公司基线、工具修复、凭据边界、试点硬检查、只读诊断 | 双语入口 AST/mock；无批准的迁移、外发、部署均拒绝；受保护融合仓真实 CI 阻断；所选 Runtime 在编辑业务代码前通过 R02、R03、R06 | 停用新增入口、撤销试点身份，恢复前一安全策略，保留禁用高风险操作的兜底 |
| V2 工作包与协作 | V1 已验。工作包/版本、状态写入与幂等、三档、单项目 Worktree 与责任并行、最小可用 Provider | B01–B03 及 B05/B06 关键断言通过；影子比对权威记录；路径冲突阻塞，旧版本拒收 | 冻结新入单，已有包按绑定对账。新工作回到串行人工，有效历史与动作键保留 |
| V3 恢复与质量 | V2 已验。故障恢复、独立审查/QA、业务 CI/合入 SHA、部署/环境回证、异常接管 | B04/B07–B10 与兼容矩阵关键写入通过；旧证据、未知结果、未授权部署零误放行 | 停止自动重派与发布，留强制检查和隔离，环境按已验证制品恢复，数据事故由专责处理 |
| V4 成本与复用 | V3 受控试点。统计覆盖、预算、运行时扩展、多项目与可观测性 | 预算有效且计量不足可诊断；核心三 Runtime 有明确结果；项目间无读/写越界，扩展有单独兼容证明 | 停用扩展、退回单项目和人工预算，保留原生统计与核心工作包记录 |

## V1 待批准的文件落点

下表是融合目录未来文件，原仓只作为来源。`templates/{zh_CN,en_US}` 表示已采用模板的两个语言目录。首次进入 V1 先引入清单所需的最小依赖，保护原仓、业务项目指令和正在运行的任务。公共 API 和数据库协议无计划变更。CI 厂商、保护规则位置及权限待确认。

| 相对路径 | 修改目的与验收 |
| --- | --- |
| `scripts/multica-sync/install.py`、`bootstrap_squad.py`、`sync_agent_env.py`（同目录） | 复用预演、回读和最小差异。默认禁明文导出，指定目标及身份，写失败中止并生成可复查列表。mock 测跨工作区拒绝、部分失败与私有输出 |
| `scripts/multica-sync/{agent-env.example.json,env.local.example,README.md}` | 样例仅占位和最小权限，消除默认生产/外发入口。扫描无真实值、无错误默认 |
| `templates/{zh_CN,en_US}/skills/platform/multica-platform-local-deploy/config.yaml` 与同 Skill 的 `scripts/deploy.py`、`scripts/lib/{lease,config}.py` | 迁移默认 block，目标强制隔离或持租约。缺审批、共享冲突和未知配置均拒绝。采用现有检查器及假部署后端验证 |
| `templates/{zh_CN,en_US}/skills/platform/multica-platform-feishu-docs/SKILL.md` 与同 Skill 的 `scripts/{upload_file,manage_node}.py` | 发布前能力检查、受限暂存、ACL/密级实际读回。失败写隔离证据并阻断传播 |
| `templates/{zh_CN,en_US}/skills/platform/multica-platform-feishu-notify/SKILL.md`、同 Skill 的 `scripts/notify.py` | 默认关闭外部发送。V1 验授权/目标校验和无批准零发送，持久化防重在 V3 接上 |
| `templates/{zh_CN,en_US}/skills/tester/multica-test-t1-design/scripts/fetch_all.py`、`templates/{zh_CN,en_US}/skills/tester/multica-test-t3-api-automation/scripts/validate.py` | 使用公司版可解析入口并复核本地 Skill resolver 与样例。在无网络环境 mock 获取/缺依赖/权限结果 |
| `templates/{zh_CN,en_US}/skills/devops/multica-artifact-cicd-sync/scripts/{trigger_cicd,resolve_skills}.py` | 沿用公司可解析版本，验证均能解析已选平台及工具；入口缺批准/目标环境不明时拒绝触发 |
| `templates/{zh_CN,en_US}/skills/leader/multica-verification/SKILL.md` 和同 Skill 的 `scripts/preflight_g7.py` | 标明 G7 预检的证据边界，保留公司自测，验证不可代替 CI 权威结论 |
| `templates/{zh_CN,en_US}/MULTICA.md`、`templates/{zh_CN,en_US}/agents/{leader,devops}.md` | 明确全局 Skill 引用、冲突处理与最小权限，V1 只改权限与工具入口引用；验证未复制企业规范 |
| `scripts/checks/run_all.py` 与拟新增 `scripts/checks/check_python_entrypoints.py` | 保留原检查，增加已采纳的双语入口 AST/import mock。一个人为失效样本必须使检查失败 |
| 拟新增 `scripts/enterprise/diagnose-platform`（逻辑入口，后缀随实现评审） | 只读探测、环境指纹、unknown 及脱敏摘要，验证对无 CLI/混版有输出且无写调用 |
| 拟新增融合仓 CI 门禁配置（实际路径待定，如选 GitHub Actions 则 `.github/workflows/template-checks.yml`） | 调用现有自检入口并注册 required check。故障 PR 应被拒，Git 平台保护规则单独取证 |

本机 V0 复核 Git 跟踪 Python 源文件的 AST。开源失败为中英 T1、T3 各一份，以及中文 DevOps 的 `resolve_skills.py` 与 `trigger_cicd.py`，共 6/51。公司 0/140 AST 失败。AST 通过说明可解析，实际 resolver、装配、发布和调用仍待独立验证。
