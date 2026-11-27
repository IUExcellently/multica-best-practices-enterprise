# V1 本地 MVP 使用与验收

从融合仓根目录运行。支持 Python 3.10+ 与 Git 所在的 POSIX 本地环境，仅使用 Python 标准库。配置模板是合成项目，外部 Git、CI、生产部署、迁移与外发入口保持禁用。源文件与行为参考见 `package/enterprise/sources.json`。

```sh
pilot_state="$(mktemp -d)"
python3 -B -m scripts.enterprise --state-dir "$pilot_state" diagnose
python3 -B -m scripts.enterprise --state-dir "$pilot_state" initialize
python3 -B -m scripts.enterprise --state-dir "$pilot_state" initialize --apply
python3 -B -m scripts.enterprise --state-dir "$pilot_state" validate
python3 -B -m scripts.enterprise --state-dir "$pilot_state" run tests/fixtures/pilot/requirement.json
python3 -B -m scripts.checks.v1
```

`install`、`initialize` 默认预演，显式加 `--apply` 只写本地合成安装账本。若先做人审预演，可再用 `--approve-plan <planDigest>` 绑定预演结果。也可用 `sh package/enterprise/install.sh --state-dir "$pilot_state"` 查看安装计划。package/enterprise 下的 Skill 是候选，未执行 Desktop 导入。用 `python3 -B -m scripts.enterprise.package_bundle <新ZIP路径>` 打包。解压后从候选包根目录运行同一入口。

## 执行载体与清理

`run` 启动一次本地有界观察进程，派发与角色回执先分别持久化。也可将 `submit` 和 `observe <packageId>` 分开运行。重启后一条相同的 observe 命令继续对账。测试的 `--external-worker` 模式可将固定 Developer、Reviewer 放入各自的 `synthetic-worker` 调用。观察锁保证单项目一个有效观察者，工作锁保护执行槽，文件锁及原子替换保护权威状态，角色回证经校验后才能推进。默认执行预算 120 秒、30 次有效观察、单 Step 三次尝试、整包两次重派、最多两次返工和一个本地执行槽。退避最多 60 秒，观察预算跨进程保存。没有自启守护进程，观察进程退出后需由受控本地调用恢复；真实平台常驻唤醒载体待试点实测。

`stop` 停止项目，`stop --global` 停止同状态根下所有项目，`resume` 恢复指定范围，`cancel <packageId>` 取消单包。已开始的短时夹具步骤可能结束，其迟到回证不会自动通过。临时验证用例退出时自动清理；命令行试点先停并保留有用回证，确认状态根系本次新建且无其他项目后再删除该专用目录。update、repair、uninstall 在 V1 提供计划和资源所有权预检。真实资源回滚须沿已批准动作清单逐项回读。

## 证据等级与限制

本地角色是固定合成任务执行器，Leader 进行结构化分诊，Developer 只能改项目夹具，Reviewer 在独立子进程中从受控代码路径读取实际 Git SHA。角色和判据独立，子进程同属于本机用户。此证据不覆盖任意业务代码、真实模型推理、操作系统多身份隔离和真实 Git 分支强门。真实 Runtime 版本探测、项目规范内容摘要及工具可用性不会自动证明凭据或 Skill 实际加载。已配置硬 Token 预算但无法实测计量时会阻止启动。

真实 Multica 入口只读探测与帮助结果用于确认候选。原生指派适配器仅接收作用域绑定授权及实测引用，V1 本地命令没有创建该授权或真实写入的路径。合成 Native、Hybrid 与 Fallback 使用独立本地 Run 账本。正式启用前确认工作区、目标资源、角色身份、能力实测、未知结果对账、时间窗及清理权限，并分别验证三个核心 Runtime 的实际运行与强制边界。[试点授权清单](benchmark-plan.md#真实平台单项授权)

## POC 执行报告

统一质量门使用 `python3 -B -m scripts.checks.v1`，含源码 AST、JSON/Schema、敏感模式、双语元数据与单元/契约/集成测试。OpenSpec 使用 `openspec-cn validate establish-enterprise-foundation --type change --strict --no-interactive`。

| POC | 本次执行结果 | 真实环境 |
| --- | --- | --- |
| 01 | 本地 CLI 从安装到 Fast Track ACCEPTED，独立子进程回证与 Git HEAD 一致 | 授权 Multica 待执行 |
| 02 | Standard 前后端依赖、独立 Reviewer 与 Full Lifecycle 发布责任的计划契约通过。可用 plan 查看 | Standard 完整执行在 V2 |
| 03 | Mock 原生优先，以及原生终态配合独立成功门通过 | 真实 Blockers 待授权 |
| 04 | 合成平台缺 Blockers 自动推进。跨进程观察、慢任务耗尽、重启、取消、临时读失败、旧 SHA 防护通过 | 旧版或功能关闭试点待授权 |
| 05 | 本地发前中断、受理后回执丢失和无法对账分别通过。无重复有效派发 | 真实网络/接口语义待授权 |
| 06 | Mock 新任务选择更新后的能力，已有包保留绑定 | 真实迁移在 V3 |
| 07 | CLI 只读发现 Codex 0.142.5、Claude Code 2.1.310、Kiro 3.3.0。认证、R01/R02/R03/R04/R06/R08 的实际 Run 未执行 | 三项分别待授权与隔离配置 |
| 08 | 合成 Skill 标记实际读取后绑定摘要；项目 AGENTS.md、CLAUDE.md 和项目 Skill 由独立判卷核对保持一致 | 真实企业规则加载待授权 |
| 09 | 本地预演零写入、部分失败、同名异主、重复初始化通过 | 真实安装与资源回读待授权 |
| 10 | 本地拒绝越权、失败返工上限、并发 CAS、取消和停机通过 | 真实角色/宿主强隔离待授权 |
