# 任务状态机与恢复

每个工作包修订有状态版本，多个 step 各自有尝试状态。工作包聚合只由确定性执行入口基于同一修订的事件和证据推进。平台 Run 或 Issue 状态只作为信号。整体可见状态如下。

| 状态 | 转移条件 |
| --- | --- |
| `DRAFT` | 明确 AC、范围与授权后进入 `READY`。阻塞可进入 `WAITING`；有效变更产生新修订 |
| `READY` | 检查依赖、路径、能力与预算。以 CAS 预留动作后进入 `DISPATCHING`，否则 `WAITING` 或 `BLOCKED` |
| `DISPATCHING` | 确认动作已接受且 Run 已关联进入 `RUNNING`；遇未知结果进入 `RECONCILING` |
| `RUNNING` | 流程仍未完成时按步骤推进；实现证据齐备后进入 `VERIFYING`；临时故障先 `RECONCILING` |
| `VERIFYING` | 检查审查、CI 和当前 SHA，全部已达成且无需环境验收时进入 `ACCEPTED`；需环境验收时进 `AWAITING_ACCEPTANCE`；证据明确 FAIL 按预算返工 |
| `AWAITING_ACCEPTANCE` | 绑定部署证据、环境和必要签字通过后进入 `ACCEPTED`；缺证/漂移进 `BLOCKED` |
| `WAITING` | 等依赖、窗口或有期限的人工输入；入场条件重新核对后回到持久化记录的安全节点 |
| `RECONCILING` | 重读 Multica、Git/CI 和部署实际状态，匹配 Run、动作与 fence。确知完成则归约对应结果，确知未施加且允许重试才回到 `READY`；否则 `BLOCKED` |
| `BLOCKED` | 缺关键能力、权限、预算耗尽或冲突，记录负责人和恢复条件。条件满足且获授权后从安全节点恢复，否则保持或人工终止 |
| `CANCELLING` | 停止新派发，发出一次已授权取消。确认旧写者终止或操作已隔离后，进入 `CANCELLED` / `SUPERSEDED`；不确定进 `RECONCILING` |
| `ACCEPTED` / `CANCELLED` / `SUPERSEDED` / `FAILED` | 终态。FAILED 由确知不可恢复错误或有权人正式结案给出；终态历史只追加。重新开展需新修订 |

## 事件与重试

1. 状态写入前校验 `stateVersion` 和当前 `revision/providerEpoch/attemptId/fencingToken`。有原生事件 ID 时按来源及 ID 去重；否则使用权威对象 ID、原生修订或有向转换、事件种类和关联尝试生成键。不可稳定标识的事件只用于触发回读。乱序按当前证据归约，晚到旧修订只记录。
2. 动作键固定在 workspace/package/revision/step/attempt/操作及目标实体。发前 CAS 原子写入动作预留、意图摘要和状态，落盘后由唯一执行者提交。返回未知或写后崩溃均对账，成功结果先回读并持久化再确认。跨尝试保持稳定的业务副作用键（例如同一合入 SHA/环境的部署操作）。新尝试须证明旧副作用终局或完成防护。
3. 原生唤醒和交接可产生 Run，Worker 的首个变更步骤仍须验证有效执行授权。仅由当前尝试持有路径和动作许可。原生自动重试仍沿用该业务尝试及动作键，重试 Run 回读后追加到该尝试的 runRefs。原生 blocker 前置取消也可唤醒，仅凭企业成功依赖证据才能推进。
4. 建议试点初值每 step 含初次最多三次、整包最多两次可重试重新派发，区别平台内部重试和新尝试。临时故障指数退避加抖动，按剩余时间/预算封顶。需求错误、审批拒绝、CI 业务失败和未知副作用走人工或明确的返工处理，禁止无限轮询。阈值待 V1 试点确认。
5. 重启后扫描 `DISPATCHING/RUNNING/CANCELLING/RECONCILING` 及未决动作。旧写入确认终局、凭据撤销或目录写状态已能物理隔离后，才签发新 fence。fence 用于拒绝旧回传，宿主/CI 能力单独限制旧进程写。
6. 结构化取消与重派须记录原因、原 Run、目标 Runtime、旧工作树交回和保留清单。原生 rerun 的原触发上下文可能已过期，业务恢复根据当前工作包生成新尝试，保留关联并重新执行适用的安全检查。

Issue 投影建议使用 `backlog` 对应待启动，`in_progress` 对应执行中，`in_review` 对应验证/待验收。原生 `done/closed` 的语义由平台保留。仅有权主体更新投影，投影更新触发的事件不得重新派发。
