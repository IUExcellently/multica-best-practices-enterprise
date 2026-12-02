# Runtime、模型与账户

三个角色均可使用已授权的 Codex、Claude Code 或 Kiro。推荐先选在线、权限符合且有批准的执行环境，按角色选择能理解并严格输出结构化结果的模型。Developer 还需代码编辑和独立试点测试权限；Reviewer 保持只读。混合组合仅是验收场景。

Manual 由用户在 Desktop 创建并绑定。Semi-Automatic 仅在未绑定创建经过真实验证时创建 Agent，然后持久化 waiting_for_user。Automatic 是显式选项，必须事先批准角色、Runtime、模型、提供商、账户引用、Daemon 和成本，不能作为首次安装默认。

回读使用 `live_cli binding-plan`。系统按既定角色 Prompt/授权 Agent ID 核对 Workspace、Access、Runtime 在线状态和明确模型。Role 状态区分未创建、等待绑定、离线和冲突。缺失企业 Skill 仅报告，不修改现有全局目录。实际加载须首个获准 Run 验证。

用户以后在 Desktop 改绑同一 Agent 后，应重新回读并刷新对应授权。新工作包采用已验证新绑定；已发送的在途 Run 用原绑定回读。尚未发送的旧绑定步骤在不一致时阻塞，由授权人决定是否恢复。
