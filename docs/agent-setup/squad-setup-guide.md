# Squad 装配与所有权

三个角色完成绑定后先执行只读 `binding-plan` 与 `plan-install`。校验真实身份、角色模板、私有访问与绑模型结果，之后由已批准装配计划按差异导入 Skill、追加必要绑定并创建或复用 Squad。匹配以获准的平台 ID 和完整角色 Prompt 为准，同名本身不足以接管。

索引记录真实 Agent、Skill 与 Squad ID、归属、初始化进度和批准摘要，用户创建的角色登记为 approved-reuse。恢复时只执行剩余步骤。清理预演区分用户拥有与装配拥有的资源，保护用户角色及试点核心记录。

模型运行只在安装健康、实际项目和仓库绑定、作用域权限及账户与预算确认后放行。

## 公司专业小队增量装配

以公司实际 Starter 为输入，按 [增量预演](../install-lifecycle.md#公司基线装配与升级) 加载 [专业清单](professional-assembly.json) 和 [独立 Skills](professional-skills.md)。基础三角色可继续使用 `binding-plan` 与 `plan-install`。按项目和实际 Agent ID 整理复用、新增、缺失与冲突。记录 Desktop、CLI、Daemon 和 Server 各自版本，未知保留 unknown。

对照当前已批准 ID、Prompt 摘要、Skill ID/版本、Runtime/模型绑定、成员身份和账户引用。计划摘要与实际结果一致才应用。先保存回滚用的现有 Instructions 和关联 ID。只追加已批准的角色和 Skill，按 ID 重新读回，重复安装仅核对已有相同绑定。发现同名不同内容、忙碌、未知身份或多归属冲突时暂停。平台缺少安全的增量命令时由操作员在 Desktop 对获准差异逐项操作。

候选 Leader 适用范围与 Managed 核验应一起预演。绑定了明确 Agent ID 时，本地安装核验可接受精确候选 Instructions；自动发现仍匹配原模板，权限和 Runtime 回读仍执行。确认授权、预演和实际工作区回读后再改现有 Leader。可先装配独立 Skill 预演，无需执行真实业务。回滚恢复已有指令和本轮新增关联，保留所有任务、原 Skill 及资源身份。
