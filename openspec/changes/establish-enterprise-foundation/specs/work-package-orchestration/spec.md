# 工作包编排

## Purpose

用统一可追溯的工作包连接任务目标、角色、版本、批准和证据，确保来自多个运行时与提供者的事件能安全推进、重试、取消和恢复。

## ADDED Requirements

### Requirement: 决策与执行分离

Leader MUST 记录选档、角色、依赖和行动意图。执行入口 MUST 核对当前版本、前置证据、授权和预算。系统 MUST 支持 Fast Track、Standard 与 Full Lifecycle，只启用需求所需的角色与可选门。

#### Scenario: 低风险局部变更与高风险任务
- **WHEN** 两个任务分别是低风险局部样式和需要数据迁移的改动
- **THEN** 依据风险选择模式，前者保留独立验证，后者要求明确的授权和迁移门

### Requirement: 冻结工作包版本

工作包 MUST 含稳定标识、schema 版本、revision、状态版本、角色、路径、目标及证据约束。冻结后的关键变更 MUST 新建修订并废止旧权限。未知主版本 MUST 保持只读。

#### Scenario: 旧修订回传
- **WHEN** 需求升版后旧尝试提交了成功报告
- **THEN** 报告存历史，且当前修订和资源的有效所有权保持正确

### Requirement: 有效事件与动作幂等

系统 MUST 区分事件去重和动作去重，原子记录状态与动作预留，按当前 revision、attempt、fence 和 Provider 绑定校验回传。系统 MUST 对同一业务副作用使用跨重试有效的防重键。

#### Scenario: 重复通知与临时超时
- **WHEN** 多个来源重复触发派发且第一次响应超时
- **THEN** 只允许已有意图进入对账，不能施加第二份派发

### Requirement: 有限恢复与人工接管

系统 MUST 恢复未决动作和旧 Run 关联，先确认终局或隔离旧写者，才准重派。系统 MUST 限制重试次数与时间，并记录人工接管和取消结果。

#### Scenario: Leader 或 Daemon 重启
- **WHEN** 动作完成前或接受响应前发生重启
- **THEN** 依据权威回读恢复到正确状态，无法确认时阻塞，旧尝试不得推进

### Requirement: 并行路径所有权

系统 MUST 校验 Repo、基线、隔离工作树与路径归属。冲突路径 MUST 串行或明确唯一所有者，合入前 MUST 校验实际差异。

#### Scenario: 两个工作包同时申请同一文件
- **WHEN** 同一仓库的有效路径范围相交
- **THEN** 只授权一个写者，集成者可审计授权与提交

### Requirement: V1 最小 Fast Track 纵向闭环

在已授权的低风险合成任务中，系统 MUST 实现 Leader 分诊、自动调度 Developer、触发独立验证、有限返工与生成交付证据。V1 MUST 具备项目隔离的原子状态、最小 CAS 与动作防重，V2 完善修订、并发工作流和多 Worker 并行。

#### Scenario: 需求到交付无常规人工推动
- **WHEN** 用户提交 AC 明确且权限与独立验证齐备的局部改动
- **THEN** 自动执行、验收并生成当前 SHA 证据；验证失败时按预算返工或停止。

### Requirement: 项目执行预算和停止

项目 MUST 可配置默认每 Step 含首次最多三次，整包除初次外最多两次重派，以及时间、并发、返工和可选 Token 预算。系统 MUST 支持全局停止、项目停止与单任务取消，并屏蔽循环委派。

#### Scenario: 运行中项目停止
- **WHEN** 项目停止或任务取消已生效且迟到事件尝试派发
- **THEN** 停止新动作并回读在途，关闭事件不生成新 Run。

### Requirement: 原生 Issue 分配接入真实工作包

已启用的试点 Project SHALL 支持一次性后台入口接管分配给其 Enterprise Leader 的原始需求父 Issue。接管前 MUST 核验 Project、负责人、审批、隔离条件和既有父 Run，保留主动停止、取消和幂等。

#### Scenario: Desktop 分配 Backlog 任务

- **WHEN** 获准的 Backlog 父 Issue 分配给 Enterprise Leader，且父 Issue 没有普通 Run
- **THEN** 后台协调器自动创建一个受管工作包和受管 Leader Run，并续跑后续生命周期

#### Scenario: 普通 Run 已存在

- **WHEN** 原生父 Run 尚未结束，或没有可信的初始化信号或逐任务恢复证据
- **THEN** 协调器等待或要求对账，禁止重复派发

#### Scenario: 从原生父 Run 接管

- **WHEN** 人工分配启动了原生父 Run，Leader 发布经过谱系核验的初始化信号并结束
- **THEN** 协调器核验安全条件和仓库基线后创建唯一工作包，并重用已确认的派发记录

#### Scenario: 恢复旧版 Leader 的缺字段回证

- **WHEN** 旧父 Run 已结束，且逐任务恢复批准与需求、Run、候选基线和副作用对账匹配
- **THEN** 协调器可接管该父 Issue，并保持受管 binding 验证

### Requirement: 原生低风险研发入口

Enterprise SHALL 提供显式归属的 Native Workflow，以 Project 中的原始需求 Issue、Multica 子任务、分配、评论及原生唤醒协调最小研发闭环。Managed Workflow 的授权、工作包及隔离要求 MUST 保持原有作用域。

#### Scenario: 已标记的原生试点

- **WHEN** 获准的 Native 父 Issue 分配给 Leader 或其 Squad
- **THEN** Leader 依据实际资料作业，受管入口拒绝接管同一 Issue，原生运行证据与 Level B 分别记录
