# Capability Registry

注册表记录同一有效环境中一项能力的证据、可用性与已选提供者。作用域由租户/Workspace、项目（如适用）、部署/Daemon/Runtime 指纹、执行身份、权限策略指纹及能力契约版本确定。每次探测生成不可变快照，保留上一个诊断快照和活跃任务引用。缺少范围身份时不能选择该范围的写提供者。

| 字段 | 类型与规则 |
| --- | --- |
| `capabilityId` | 稳定字符串，如 `issue.assign`、`dependency.wait`、`quality.verify` |
| `availability` | `available`、`partial`、`unavailable`、`permission_denied`、`temporarily_unavailable`、`unknown` |
| `nativeSupported` / `nativeVerified` | 前者 true/false/unknown。后者布尔值，必须具备目标范围与操作的证据；按读/写/语义分别建项，父项只汇总 |
| `fallbackAvailable` | true/false/unknown。具备配置、权限且通过统一契约时才为 true |
| `selectedProvider` | `{kind,id,version,contractVersion}`；kind 为 native/hybrid/autonomous_fallback/unavailable。Manual Recovery 使用独立 recovery 字段 |
| `requiredPermissions` | 能力作用域所需最小权限、执行主体类型和批准类别。存权限名或断言，不存令牌 |
| `versionConstraints` | Desktop/Server/CLI/Daemon/Runtime 各自约束、来源和适用条件。已知门槛用于筛选探测 |
| `verificationEvidence` | 来源、动作、级别 E1–E4、结果、范围指纹、可脱敏回读的证据 ID、有效期。对写入须有同配置契约验证及目标权限证据 |
| `lastCheckedAt` / `degradationReason` | UTC 时间与结构化原因（如 `feature_disabled`、`scope_mismatch`、`unknown_remote_outcome`） |
| `snapshotId` / `scopeFingerprint` | 供工作包固定证据和重探。诊断可显示适用范围概要 |
| `facets` | 接口存在、开关状态、权限、健康、业务语义各自证据，保留每个原始判断 |

原生与已选提供者的健康独立记录。例：`dependency.wait` 的原生接口关闭时，原生 facet 为 unavailable，登记是否有已验证的自主依赖图。仅有人工处置时记录接管路径与自动化不可用原因。权限拒绝、暂不可用和未知各自保留，可用性只覆盖当前已声明的契约范围。

## 变更与可见性

- 注册表是能力诊断事实。工作包/动作记录持有固定的 Provider 绑定及证据快照 ID。新快照不会覆盖旧绑定。
- 查询失败与上次有证据的结果同时诊断。对有副作用的操作，过期的权限/健康/验证证据不能当作当前可用。只读诊断可标记 stale 展示上次记录。
- V1 生成试点快照，同时持久化最小工作包与动作防重状态。V2 若经确认采用单写者文件存储，可共用同一隔离目录，但能力快照与动作和状态各有独立语义。
- 导出展示按访问权限裁剪的版本、选中提供者、缺失和降级原因、证据状态、升级可带来的具体收益。脱敏摘要不含 Issue 内容、证据正文或密钥。

附记最低底层能力、支持级别、验证层次、自动处理次数和人工接管次数。人工接管计操作者、批准与原因，单列验收。
