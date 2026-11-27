# 能力提供者

## Purpose

同一套角色模板通过稳定能力契约适配不同版本与配置，复用已验证的 Multica 原生功能，并约束兜底选择、状态迁移和不确定动作的恢复。

## ADDED Requirements

### Requirement: 可追溯能力注册

系统 MUST 保存 capabilityId、availability、nativeSupported、nativeVerified、fallbackAvailable、selectedProvider、requiredPermissions、versionConstraints、verificationEvidence、lastCheckedAt 和 degradationReason。availability MUST 区分 available、partial、unavailable、permission_denied、temporarily_unavailable 和 unknown。

#### Scenario: 故障、未知和缺失分开
- **WHEN** 三个环境分别出现临时故障、未测试和确定缺失
- **THEN** 分别呈现相应状态，保留作用域、当前绑定与证据

### Requirement: 按能力自动选择提供者

系统 MUST 优先选择已验证且满足契约的 Native，其次 Hybrid、Autonomous Fallback、Manual Recovery 和 Unavailable。自主兜底 MUST 自行执行，人工接管独立统计与验收。Hybrid MUST 保留原生对象并只增强不足语义。同一业务角色 MUST 使用统一调用与结果语义，用户可以用同一 Skill 和工作流。

#### Scenario: 原生依赖仅提供终结等待
- **WHEN** 平台会在前置任务取消后自动唤醒且企业步骤要求成功证据
- **THEN** 使用满足企业证据约束的 Hybrid，并复用原生依赖与唤醒

### Requirement: 安全降级与未知结果对账

权限不足 MUST 禁止身份或路径绕过。暂时不可用、结果未知、已受理在途、权威冲突或所有权未释放时系统 MUST 先对账，不得重复执行有副作用的操作。质量门 MUST 保持待决，权限和数据保护 MUST 失败关闭。

#### Scenario: 写请求超时后远端结果未知
- **WHEN** Native 操作超时且无法证明远端未施加
- **THEN** 保留动作键、停止重复操作和替代提供者写入，升级对账或人工

### Requirement: 唯一状态权威

Multica、融合层、Git/CI、部署和人工审批来源 MUST 对各自字段拥有唯一权威。Hybrid MUST 声明同步方向、冲突处理、幂等和恢复。每项阶段推进 MUST 有唯一主动触发来源。

#### Scenario: 原生字段与投影冲突
- **WHEN** 收到不同于工作包预期的平台人工更新
- **THEN** 暂停受影响写入，保留双方事实并依据权威对账

### Requirement: 提供者安全迁移

系统 MUST 在升降级后重探并验证新提供者。新包可用新绑定，在途包 MUST 保持旧绑定或在安全点经批准迁移。迁移和回滚 MUST 保留外部引用、状态、依赖、事件与幂等记录。

#### Scenario: 升级期间仍有未决派发
- **WHEN** 新原生能力可用但旧提供者已有未决操作
- **THEN** 已运行工作包保留绑定，新工作可使用已验证的新能力，直至安全迁移

### Requirement: 最低能力与支持等级

系统 MUST 验证授权任务入口、可识别执行入口、可读状态及结果关联、文件和运行环境权限及独立质量验证。系统 MUST 输出完整原生自动、增强后完整、部分自动、人工辅助或不支持，并给出原因。

#### Scenario: 缺原生 Blockers
- **WHEN** 缺原生依赖，基础状态读面、成功回证与派发入口有效
- **THEN** 已验证的自主依赖规则自动推进；读面不足则记录具体阻塞。人工接管不计为自动推进。

### Requirement: 交接择优与有界观察

系统 MUST 依次选择已验证 Direct、Hybrid、Leader 自动中转、结构化自动交接，最后接管或阻塞。需求变更、架构决策、冲突或关键异常 MUST 回 Leader。受限轮询 MUST 有间隔、退避、上限、游标、API 预算与停止开关。

#### Scenario: 同一试点启用 Direct
- **WHEN** Direct 在目标作用域通过同契约且不影响在途包
- **THEN** 新工作包自动优先 Direct，保持成功依赖、权限和独立检查，在途绑定照旧。
