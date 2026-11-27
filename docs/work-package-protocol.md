# Work Package 工作包协议

V0 契约提案。工作包是融合层跨角色和提供者的业务契约。以 `workspaceRef/packageId` 标识任务，以 `revision` 固定不可变执行意图，以 `stateVersion` 进行并发校验。Issue 评论只投影摘要与引用。时间使用 UTC，散列值须携算法，外部引用须有签发者、作用域和可访问性。

| 实体 | 必填内容 |
| --- | --- |
| 标识 | `schemaVersion, workspaceRef, projectRef, issueRef, packageId, revision, predecessorRevision, stateVersion` |
| 意图 | `mode, riskClass, objectiveRef, requirementDigest, acceptance[]`，每条 AC 含稳定 ID、验法和必需证据类型 |
| 仓和基线 | `repos[]` 含 Repo ID、`baseSha`、允许修改路径、验证命令来源、目标分支。多仓交付分别记录 SHA |
| 控制计划 | `steps[]` 含 `stepId, role, prerequisites[], requiredChecks[], ownership, outputLocationRef, forbiddenOperations[], retryPolicyRef`。依赖指向具体工作包、修订/步骤及成功证据类型 |
| 权限 | `policyRef, permissionScope, approvalRefs[], environmentClass, egressPolicyRef`，只保存引用 |
| 执行绑定 | `capabilitySnapshotId, providerBindings[], providerEpoch, runtimeRef, standardsRef`，含提供者、契约版本和所需范围 |
| 资源预算 | `budget` 含最大单步尝试、工作包重派、最大并发、墙钟上限、返工上限、可选 Token 上限及缺失策略 |
| 尝试 | `attemptId, stepId, revision, fencingToken, runRefs[], worktreeRefs[], status, checkpoints[], timestamps` |
| 证据 | `evidenceId, kind, issuer, subject, digest, ref, outcome, observedAt`，subject 绑定包、revision、步骤、尝试以及适用的 commit、构建和环境 |
| 运行指针 | 当前状态、活跃尝试、动作/事件账本指针、阻塞原因与审计时间 |

语义要求如下。

- `schemaVersion` 是契约版本，`revision` 是需求与计划版本，`stateVersion` 是每次权威写入递增的 CAS 版本。主版本不认识时只能展示原数据；小版本的未知附加字段应保留。新增必填字段须升主版本或提供无损迁移。所有编号作用域固定，时间戳不用于判并发胜负。
- 冻结后 AC、范围、路径归属、关键基线或权限语义变更时创建新 revision，记录变更原因、差异、签字和撤销/停止计划。新修订只能在旧写入已终止或已由运行隔离证明安全时获取相同资源。
- 证据的签发者与验证者职责分离。SHA 指 Git 实际 SHA，证据包括检查名、检查发行者和实际状态，保留 PR 检查点和合入 SHA 各自的质量证据。
- Worker 结果使用 `PASS | FAIL | BLOCKED | NEEDS_CONTEXT` 与证据引用。执行入口归约为业务状态，进度和查询异常分别使用执行事件和对账错误。独立判定必须通过可信 Git/CI 或授权验收。缺证、未知来源、过期签字和旧 revision/attempt 均保留历史，但不会推进当前状态。
- 历史 Issue 只读扫描并映射语义门。缺字段经人工确认后形成首个 revision，保留来源和历史链接，不制造旧批准或补写原 Issue。
- 日志与评论仅放脱敏引用，凭据由各执行系统在适用阶段注入。每个证据和批准都有最小读权限。

## Git 与验收绑定

派发前按 Repo 校验基线和规范化的路径范围，处理 glob 交集、重命名、符号链接、生成目录与共享文件归属。路径重叠串行或划明唯一所有者；两个 Worktree 的写入不相交才开放并行。CI 对 diff 做独立路径校验。集成由 Git 平台受控合入，工作树短期保留，确认 Run 终局、远端备份和引用后再回收。

审查/CI 绑定 PR 或 merge-group 候选 SHA。合入后由 Git 读取实得 merge/squash SHA，构建或补验该 SHA。部署回执包含 `repo, mergeSha, artifactDigest, deploymentId, environmentId, leaseId` 或等效隔离证明。Tester 记录测试前后部署版本和验收报告。验收要求 AC、revision、实得 SHA、制品摘要、部署 ID、环境及有权签字全部匹配。仅代码变更的环境或部署字段按政策记录 N/A 及理由。

## 历史模板兼容

| 历史来源 | 读入映射和校验 |
| --- | --- |
| 公司派发六字段 | `scope` 对应目标及写入范围，`owner` 解析为已授权身份，`input_version` 进入修订和基线，`done_when` 进入 AC 和步骤成功条件，`output_location` 与 `forbidden` 分别写入交付引用和禁用操作 |
| 公司证据八字段 | `deploy_id`、`commit_sha`、`env_url`、`test_assets_sha` 进入适用的证据主体，`measure_method`、`baseline`、`raw_evidence`、`execution_model` 保留为可复验元数据。仅在适用条件明确时映射 N/A |
| 公司工作包五态 | PROGRESS 为执行信号，DONE 为待验交付，FAIL 为返工判据，BLOCKED 为缺前置，UNKNOWN 为对账异常。历史 DONE 不直接更新 ACCEPTED |
| 公司门语义 | G0/E0/G1 分别为结构/工程/范围就绪，G2 设计冻结，G3 契约和 T1，G4 实现验证，T2 覆盖，MERGE 合入，G6 部署，G7 环境验证。其他门按该 Starter 和提交版本回读 |
| 开源 Reviewed | 按文档版本、角色、产物和适用阶段确认门义。旧文档中的 G2/G3 存在不同用法，仅有门号时须人工确认 |

历史映射产生新工作包的可审阅导入预案，申请方确认后才获得执行能力。同一证据类型在不同版本的合并/发布门仍需按当前政策复验。

## V1 最小子集

V1 固定 schema、项目与包 ID、初始 revision、stateVersion、Fast Track、授权角色和路径、base SHA、AC、Provider 绑定、当前尝试、Run ID、动作键、预算与 SHA 证据。对实现、独立验证和交付使用同一关联。V2 补齐多修订、并行依赖与完整迁移。项目配置提供 Git/CI/验证/部署与审批引用，最小本地验证可用于合成试点。
