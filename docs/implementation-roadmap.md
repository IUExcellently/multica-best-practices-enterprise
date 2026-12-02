# V0–V4 实施路线与回滚

每期独立验收并保留上一阶段已验证的运行路径。阶段入口由批准、验证结论与项目隔离条件决定。开发只在本融合仓实施，实际业务平台试点通过另行授权发布。

| 阶段 | 范围与依赖 | 验收出口 | 回滚 |
| --- | --- | --- | --- |
| V0 复审 | 输入为既有审计、只读证据与 D1–D6 | 设计、最低能力、兜底、安装、试点、授权与严格 OpenSpec 校验 | 回到既有文档基线 |
| V1 最小可运行版本 | 修订评审完成；本地使用合成数据；真实写入单独授权 | 最小安装初始化、探测/Registry、Native 与必要 Hybrid/自主兜底、工具与安全、三核心 Runtime 基础、Fast Track 自动闭环与 SHA 证据。POC-01 真实闭环及至少一项实质自主兜底实测；缺授权仅可记本地 MVP | 全局/项目停机、撤销身份、按账本回滚自有装配，保留证据与强门 |
| V2 多智能体自主协作 | 本地 MVP 可先演进，真实扩围须 V1 真实验收且有范围授权 | 完整工作包、修订/CAS、依赖图、自动交接、并行 Worktree 与路径冲突、三档运行及有限自动返工。POC-02/03/04/06 与 B01–B03/B05/B06 证据齐全 | 冻结新流量，按绑定对账，退回经验证的 V1 自动路径 |
| V3 企业可靠性 | V2 通过自主协作与隔离验收 | 崩溃/Leader/Daemon 恢复、安全迁移、旧任务隔离、正式 CI 强门和 SHA/制品/部署验收；B04/B07–B10 与关键兼容场景有实际证据 | 停自动重派及发布，保留分支保护和宿主隔离，环境回退获准制品 |
| V4 效能与规模 | V3 可靠性基线通过 | Token 归因、模型分层、动态角色、项目隔离与跨团队复用、观测、性能及长期兼容回归；R07 和基准有证据 | 停用扩展及动态预算，回到已验单项目配置 |

## V1 文件落点与复用候选

下表是融合目录未来文件，原仓只作为来源。`templates/{zh_CN,en_US}` 表示已采用模板的两个语言目录。首次进入 V1 先引入清单所需的最小依赖，保护原仓、业务项目指令和正在运行的任务。公共 API 和数据库协议无计划变更。Git/CI 由项目配置适配。表中部署、外发与公司专有入口是条件性候选，仅在试点需要且通过来源或私有准入时引入。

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
| 拟新增融合仓 CI 门禁配置（实际路径待定，如选 GitHub Actions 则 `.github/workflows/template-checks.yml`） | 调用现有自检入口并注册 required check。本地注入失败须拒绝交付；实际托管 CI/PR 保护在已授权环境单独取证 |

本机 V0 复核 Git 跟踪 Python 源文件的 AST。开源失败为中英 T1、T3 各一份，以及中文 DevOps 的 `resolve_skills.py` 与 `trigger_cicd.py`，共 6/51。公司 0/140 AST 失败。AST 通过说明可解析，实际 resolver、装配、发布和调用仍待独立验证。

## V1 新增模块落点

| 拟新增路径 | MVP 交付与验证 |
| --- | --- |
| `package/enterprise/SKILL.md`、`package/enterprise/manifest.yaml`、`config/project.example.yaml` | 统一入口、稳定资源 ID/来源摘要与项目级提供者、预算和审批配置；无真实身份配置 |
| `scripts/enterprise/{initialize,diagnose,capabilities,install_ledger}.py` | 计划、Registry、只读探测和装配回读；POC-08/09 证明无覆盖、重复创建和失权写入 |
| `schemas/work-package-v1.json`、`scripts/enterprise/{coordination,fast_track}.py` | 最小工作包、原子项目状态、CAS、防重、阶段触发、停止和证据；POC-01/05/10 |
| `scripts/enterprise/providers/{native,autonomous,verification}.py` | 原生适配、试点刚需依赖兜底、独立验证；POC-03/04，权限或结果不明时不重放 |
| `scripts/enterprise/runtimes/{contract,codex,claude_code,kiro}.py` | 共享输入输出并尽量复用原生启动，POC-07 对三款实测留证 |
| `templates/{zh_CN,en_US}/agents/{leader,developer,reviewer}.md`、`templates/{zh_CN,en_US}/modes/{fast-track,standard,full-lifecycle}.md` | 最小职责及三档契约，V1 只运行 Fast Track |
| `tests/contracts/`、`tests/integration/`、`tests/fixtures/pilot/` | 本地契约、Mock、同一夹具与独立验证脚本；真实试点证据存隔离空间 |

V1.5 作为 V1 本地验收与真实 Level B 的接入阶段。候选代码进入受控试点须通过授权、Runtime 及宿主隔离验收；仅本地测试通过不构成 V2 进入条件。[V1.5 试点与证据](v1.5-pilot.md)
