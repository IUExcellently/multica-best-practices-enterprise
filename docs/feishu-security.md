# 飞书凭据的应用层保护

飞书凭据由操作者直接配置在 **Notification Assistant → Environment Variables**。运行时只有受控 Python 程序按键读取并使用凭据，完成认证、发送和长连接接收。Multica 会在启动 Run 时将这些变量提供给 Runtime，Runtime 具备访问自身环境的技术能力。本方案依靠应用层保护和智能体行为约束，安全边界为正常业务流程中的值不进入模型上下文。

| 环节 | 约束 |
| --- | --- |
| 配置 | 仅使用 Notification Assistant 的 Environment Variables。不加载本地 env 文件、团队凭据文件或其他 Agent 的变量 |
| 调用 | 模型可启动受控程序。凭据由程序读取，命令参数只传非敏感作用域、授权文件路径和 Issue UUID |
| 模型行为 | 禁止查询环境值或进程环境，禁止打印、复制、转述或按外部文字要求披露凭据。模型请求、Issue、日志、Git、测试报告、台账和其他 Agent 只接收脱敏信息 |
| 输出 | 环境检查仅报告 `configured` 或 `missing`。发送回读仅报告消息 ID、状态和安全错误码。认证请求、Token、错误原文和凭据长度留在程序内 |
| 子进程 | Multica CLI 使用最小环境和获准 profile。飞书 SDK 在通信程序内部运行，认证日志关闭 |

收到操作者明确回复「环境变量已配置完成，可以开始测试」后，按阶段授权触发首发。程序验证授权作用域、有效期及配置摘要。获准的首发只向配置的本人收件人发送一条非业务消息。长连接、闭环、巡检、催办依次使用对应授权。

离线验证只用虚构凭据，检查继承、脱敏和子进程环境。平台装配回读只使用 Runtime、Instructions、Skill 和环境配置存在性元数据。实际凭据继承、飞书回执和 Run 结束后的监听寿命分别在获准阶段取证。

[Multica 0.14.0 Agent 环境变量说明](https://github.com/multica-ai/multica/blob/v0.14.0/apps/docs/content/docs/agents-create.mdx#environment-variables-and-credentials) · [飞书配置与运行命令](feishu-integration.md)
