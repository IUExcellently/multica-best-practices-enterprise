## ADDED Requirements

### Requirement: Figma 可选设计交接与独立走查

Leader MUST 从原始需求、父 Issue 或获准附件识别 Figma 设计任务。前端 MUST 自动选择独立 Skill，并用目标 Run 的官方 MCP、OAuth、工具与目标节点回证核验就绪状态。

#### Scenario: 已授权设计依据及多个视口

- **WHEN** 父需求或附件提供明确的 Figma 节点、页面和验收视口
- **THEN** 复用该设计。前端与独立 QA 各自取得适用证据，成品交付关联候选 SHA 和实际回归。

#### Scenario: 缺少认证或可追溯基准

- **WHEN** 目标 Runtime 未证实 Figma OAuth 或 QA 无获准可追溯基准
- **THEN** 保留对应阶段阻塞。认证恢复时复用原子任务。已有受管授权继续生效。

### Requirement: 高保真开发后的独立专项走查

Leader MUST 以明确的 UI 实现意图和获准、可定位的设计节点分流。输入包含实际读取的 Issue、标题、PRD、父任务、附件、补充评论和项目设计引用。专项走查 MUST 由实际前端交付、真实 Skill 与官方节点读取、可运行页面、浏览器自测及候选 SHA 触发。现有 Native 完成事件与去重机制 MUST 复用。

#### Scenario: 已有专项任务或前端证据不完整

- **WHEN** 同一父任务、候选、节点和阶段已有走查子任务，或前端未取得真实设计和开发证据
- **THEN** 复用或对账已有任务，证据不足时保留阻塞。普通任务继续沿用常规质量检查。

#### Scenario: 独立实际 CSS 证据和修复授权

- **WHEN** QA 对真实候选进行逐项视觉检查
- **THEN** 以实际 Computed Style、布局及截图记录覆盖、差异、待核实和未检查项。QA 保持业务代码只读。默认等待修复确认，明确授权的局部问题可自动返工；共享或超范围问题要逐项确认。

#### Scenario: 新候选回归与成品版本

- **WHEN** 授权缺陷修复产生新 SHA
- **THEN** 用原基准及同浏览器条件复核问题、最新截图及功能回归，最多自动返工两轮。独立 Reviewer 只接受最终 SHA 的报告、证据和成品文档。

### Requirement: 公司资产本地装配

Enterprise MUST 按已授权公司仓的 Git 快照读取真实 Starter、角色和 Skill 依赖。公开核心 MUST 仅分发通用增量与有分发权的社区资产。

#### Scenario: 现有公司小队升级

- **WHEN** 操作员提供目标 Starter、来源及已核验资产库存
- **THEN** 预演 MUST 逐项报告复用、差异、缺失和成员冲突，保留既有绑定，新增角色由用户手动绑定。

#### Scenario: 私有合成指令

- **WHEN** 操作员要求合成私有 Leader 或 Squad 的增量指令
- **THEN** 系统 MUST 验证来源及摘要，仅创建仓外受限新文件。同一路径的已有内容 MUST 保留。

### Requirement: 可回读和可追溯的装配应用

初始化器 MUST 在应用前核对目标 Workspace、Project、计划摘要、CLI 摘要、明确动作和授权有效期。每项应用 MUST 重新回读资源及运行态。结果未知 MUST 持久化为待确认，后续应用时只对账。

#### Scenario: 失去写入回执

- **WHEN** 一项已批准动作越过发送边界但缺回执
- **THEN** 同一动作 MUST 先回读目标状态，确认后记录完成。结果仍不明时暂停，禁止自动重发。

#### Scenario: 反向恢复涉及共享资源

- **WHEN** 反向计划触及已被其他 Agent 或 Project 继续使用的资源、外部编辑或在途任务
- **THEN** 初始化器 MUST 保留资源并报告冲突，模型、账户及已有任务不受影响。

### Requirement: 按实际角色分配专业任务

Leader MUST 按需求、风险、验收和实际授权角色选择流程及分工。平台身份、技能、Runtime 与模型绑定 MUST 在复用前回读，用户 MUST 有权决定新增及绑定。

#### Scenario: 完整契约与已启用专业角色

- **WHEN** 普通前后端需求已有确认的接口契约及合格专业角色
- **THEN** 复用该契约，按依赖派发最少必要角色，保留独立验收。

#### Scenario: 原生配置遇到受管任务

- **WHEN** 任务拥有有效受管归属或 binding
- **THEN** 使用既有受管入口和门禁，专业候选不得改写状态权威。

#### Scenario: 专用原生项目接收普通 Issue

- **WHEN** 权威 Project 与 Squad 已明确为 Native 专用且未启用受管接管，成员直接分配已获准的根 Issue
- **THEN** Leader MUST 接收原始需求及可访问附件并核验资料。共用入口 MUST 继续按既有显式原生标记和授权分流。

### Requirement: 版本化交接与有限恢复

Leader MUST 回读已有任务与 Run 并对账。Native 优先复用内置父任务唤醒。未知副作用、权限拒绝和并发歧义 MUST 阻塞后续写入。

#### Scenario: 认证失效及同任务恢复

- **WHEN** Reviewer 的认证已由用户恢复且旧 Run 已结束
- **THEN** 核对候选版本和活跃任务，按预算恢复同一子任务。

#### Scenario: 重复回读和候选失效

- **WHEN** 权威回读出现重复任务、未确认写入、失效 SHA 或非独立身份
- **THEN** Leader MUST 暂停后续写入，按现有 Issue 与 Run 核对再推进。

#### Scenario: 开发 Run 结束但缺阶段交付

- **WHEN** 已确认旧 Run 终结、原工作树可安全恢复且没有重复活动 Run
- **THEN** 已验证的 Native 恢复入口 MUST 仅续跑同一子任务一次。已存在同版有效自测和候选时应复用并闭合原子任务。

### Requirement: 独立复核真实交付

适用的联调 MUST 在授权测试环境执行真实前后端。质量证据和成品说明 MUST 关联实际候选版本并经独立复核。

#### Scenario: 只有 Mock 或旧候选证据

- **WHEN** 跨端功能只有 Mock 结果或旧 SHA 的验证
- **THEN** 保持验收待验证，记录缺失真实联调和回归证据。

### Requirement: 全量公司资产与受控装配

初始化器 MUST 使用已授权且可核验的公司 Git 快照，保留原始 Agent Instructions、Starter 小队与 Issue 模板、专业 Skill 依赖和适用支持文件。公开候选只分发框架和可公开资产。私有材料、计划和回读 MUST 留在受控目录。

#### Scenario: 选择公司 Starter 或全量资源池

- **WHEN** 用户选择公司 Starter、完整资源池或指定专业角色
- **THEN** 生成选定角色与传递依赖的装配清单。按需角色可独立筹备，已有身份及绑定由平台回读验证。

#### Scenario: 公司合同与原生增强产生冲突

- **WHEN** 原始协作规则与 Native 完成唤醒策略或 Figma 访问方式有冲突
- **THEN** 出具原始出处、实际影响和可选解决路径。冲突步骤在相应裁决及授权前保持阻塞。

#### Scenario: 专业角色参与原生阶段

- **WHEN** Leader 已确认 Native 父任务及依赖，需要分配某个专业角色
- **THEN** 使用已确认的同项目 Squad 成员、角色指令、Runtime 和 Skill 装配回读核对精确 Agent ID。无法证明时暂停该阶段。
