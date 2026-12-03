# 独立飞书通知与人工确认

自建应用负责飞书双向通道。Notification Assistant 的 Runtime 启动 Enterprise Python 程序，负责消息与决定台账。Multica 原生接口负责 Issue、评论、Mention 和 Run。现有通知助手和已装配的 Skill 可原位复用。

## 创建和装配

1. 在现有 Workspace 的 **Agents → New agent** 选择现有在线 Runtime。按 [创建材料](agent-setup/notification-assistant.md) 填写名称、Description 和完整 Instructions。模型需要可靠地理解结构化协议、核对作用域及输出简短回执，账户、模型和 Daemon 由你选择。 [Multica 0.14.0 创建说明](https://github.com/multica-ai/multica/blob/v0.14.0/apps/docs/content/docs/agents-create.mdx)
2. 用既有 `initializer discover` 保存私有快照，运行 `python3 -B -m scripts.enterprise.initializer feishu --snapshot <快照> --agent <实际ID> --plan <仓外计划>`。确认唯一同名匹配、完整 Instructions 摘要和在线 Runtime，再决定是否应用两项 Skill。应用、回读和反向计划使用统一初始化器既有入口。
3. 新导入 Skill 后刷新快照并重跑预演。匹配现有 ID、摘要和挂载后，基础装配完成。人工审核通知助手的可读 Issue、评论和 Run 权限。由你确认专用通知收件箱 Issue 与无业务副作用的闭环验收 Issue。

## 环境变量和暂停点

在 **Notification Assistant → Environment Variables** 配置并保留飞书凭据。Multica 在 Run 启动时将配置注入 Runtime。受控 Python 程序从自身环境读取必要字段，并在程序内部管理 Token。模型仅接收 `configured`、`missing` 或脱敏业务结果。 [Multica 环境变量说明](https://github.com/multica-ai/multica/blob/v0.14.0/apps/docs/content/docs/agents-create.mdx#environment-variables-and-credentials) · [应用层保护](feishu-security.md)

| Agent 环境变量 | 用途 |
| --- | --- |
| `LARK_APP_ID`、`LARK_APP_SECRET` | Python 程序内部认证和官方长连接 |
| `LARK_OPEN_ID`、`LARK_USER_ID` | 当前应用下的唯一授权收件人，后者可选 |
| `LARK_NETWORK_MODE`、`LARK_REQUEST_TIMEOUT` | 按授权选择直连或系统代理，限定 HTTP 超时并保留 TLS 验证 |
| `FEISHU_NOTIFY_ENABLED`、`FEISHU_LISTENER_ENABLED`、`FEISHU_CONFIRMATION_ENABLED`、`FEISHU_NUDGE_ENABLED` | 按阶段开启实际通知、监听、人工确认和催办。首发只需阶段授权 |
| `FEISHU_POLL_SECONDS`、`FEISHU_FALLBACK_SECONDS` | 默认每 15 分钟巡检，30 分钟检查缺失回执 |
| `FEISHU_NUDGE_AFTER_HOURS`、`FEISHU_CONFIRMATION_TTL_HOURS` | 默认 24 小时唯一催办、72 小时有效期 |

填写时可参考 [环境变量占位示例](../config/feishu.example.env) 和 [作用域示例](../config/feishu.example.json)。已有配置可继续使用。完成配置后，由操作者回复「环境变量已配置完成，可以开始测试」。收到该确认前保持真实通信暂停。

## 阶段与飞书应用

| 阶段 | 验收与硬门禁 |
| --- | --- |
| D 首发 | 通知助手 Runtime 内的 Python 确认授权后只给操作者本人发一条非业务测试消息，记录实际 `message_id` |
| E 入站 | D 确认后开启官方长连接。回复「连接测试」，核对消息双重 ID、身份、持久化和通知助手的实际接收 |
| F 闭环 | E 确认后在专用 Issue 验证有效决定、原 Issue 回写、Leader 唯一通知入口及实际后继 Run |
| G 异常 | 对重复、无权、版本变更、未知回执、重启、催办和静默状态取证 |
| H 正式 | 完成现场验收后，凭独立授权开启正式通知规则与催办 |

在飞书开放平台使用企业自建应用并启用机器人能力。申请应用身份发送消息权限 `im:message:send_as_bot`，并申请“获取用户发给机器人的单聊消息”权限。以该应用下核验过的 `open_id` 为准，首阶段无需群聊、通讯录或邮箱查找权限。Multica 成员列表的 `id` 用于成员关系核对，`user_id` 用于站内 Member Mention。 [发送消息权限](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/create) · [单聊接收事件](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive)

到阶段 E 再进入 **事件与回调 → 事件配置**，选择长连接并订阅 `im.message.receive_v1`。若控制台要求先建立长连接，从获准的服务启动并返回控制台保存事件，再按租户流程发布版本并向自己开放应用。WS 连接由官方 Python SDK 管理，无需公网地址。 [长连接订阅流程](https://open.feishu.cn/document/ukTMukTMukTM/uYDNxYjL2QTM24iN0EjN/event-subscription-configure-)

## 通知和决定协议

在原根 Issue 提交两个连续的行。首行为 `ENTERPRISE_NOTIFY_V1 ` 加 JSON，第二行为 `[@Notification Assistant](mention://agent/<实际 UUID>)`。来源以评论的作者、Issue、Workspace、Project 和关联实际 Run 为准。

| 字段 | 规则 |
| --- | --- |
| `type` | `clarification`、`plan`、`visual-repair`、`acceptance`、`blocked` |
| `phase` | 实际研发阶段的稳定键。Leader 可用 `ENTERPRISE_NOTIFY_REVOKE_V1 <phase>` 撤销该阶段 |
| `flow` | `native` 或 `managed` |
| `basis` | 对当前原 Issue 正文字符串计算 `scripts.enterprise.contract.digest` |
| `version` | 澄清 `requirement`，方案 `requirement, proposal`，视觉 `requirement, candidate, inspection`，验收 `candidate, document, qa, review`。候选使用 Git SHA，其余使用 SHA-256。阻塞通知用空对象 |
| `options` | 澄清和方案的肯定动作是 `approve, option1, option2, option3`，各项以 `decision` 指向已公开给用户的约定选项。视觉可以使用 `fix_all, fix_p2`，每项包含问题 ID 到等级的 `findings` 和精确相对 `paths`。验收动作是 `accept`，拒绝及退回为 `reject, revise`，这三种动作的 scope 都为空对象。阻塞通知用空 options |

通知使用固定模板与批准的项目链接，只传达状态、动作及范围摘要。详情在原 Issue 查阅。可回复 `CFM-<16位标识> 选1`，或回复相应通知的明确动作。无编号的同意只在已核验父消息关联或唯一事项时处理。可回复「待确认」「阻塞」。附加自然语言原因请在原 Issue 补充。

每个项目使用独立、私有的原子状态文件。它分别记录通知、入站事件、决定和原生写入。飞书同 UUID 的平台防重窗口为一小时。越过发送边界的未知结果保留未决状态，认证阶段明确尚未发送的临时失败可有限重试。巡检登记缺漏，站内通知使用获准的 Member。确认超期保持未决。 [发送接口与 UUID](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/create)

受控服务通过专用收件箱通知 Assistant。通过校验的 Native 决定在原 Issue 回写，并使用同一条评论 @ Leader。Leader 校验实际候选、当前门禁和确认编号，再使用既有研发防重。只有 `delivered_comment_ids` 和后继子任务的原生启动记录满足要求时，才回执实际接收或恢复。Managed 原人工门禁继续生效。 [Multica 原生 Mention](https://github.com/multica-ai/multica/blob/main/apps/docs/content/docs/mentioning-agents.mdx)

## 启动、停止和升级

### 首发与主动发送

收到人工确认后，操作者在仓外建立当前用户可读写的非敏感配置及授权文件，文件权限为 `0600`，状态目录为 `0700`。首发配置只含实际 `workspace`、`project`、`assistant` 三个 UUID。授权包含 `stage: "send-test"`、`operatorConfirmation`、配置 JSON 的 `scripts.enterprise.contract.digest` 摘要 `configDigest`、带时区的 `notBefore` 和 `expiresAt`。可选 `testMessage` 指定一行获准的非业务正文，最多 255 个字符。凭据仍由 Agent Environment Variables 提供。

从 Notification Assistant 的 Run 执行以下命令。将路径换成当次授权中指定的路径，Python 直接继承 Runtime 环境。

```sh
cd /absolute/path/to/enterprise
python3 -B -m scripts.enterprise.feishu send-test \
  --config /absolute/path/to/send-scope.json \
  --approval /absolute/path/to/send-approval.json \
  --state-dir /absolute/path/to/feishu-state
```

脚本只报告环境变量存在性、脱敏错误和实际消息回执。遇到未知发送结果先对账，沿用首发记录、状态目录和稳定发送键。首发通过后，获准的单次业务发送使用 `notify --issue <实际原始 Issue UUID>`、完整的无凭据配置、`notify` 阶段授权和 `FEISHU_NOTIFY_ENABLED=1`。它核对来源 Issue 和 Run，只对这个 Issue 处理结构化通知。

### 长连接、停止和升级

当前 Qoder 的 Multica Skill 交付路径为 Run 工作目录下的 `.qoder/skills/enterprise-feishu-notify`。运行 `scripts/runtime_check.py prepare` 可在当前环境的个人 venv 安装固定 SDK，并验证事件注册及 TLS。首发和第二阶段的 Python 支持文件在 Skill 的 `runtime/` 下，使用实际加载路径启动。

第二阶段验收使用 `scripts.enterprise.feishu.trial` 和独立的限时授权。启动 Issue 与专用收件箱分开，避免同一 Issue 上的 Agent 自我提及被平台抑制。程序只接受本轮两条获准私聊，在专用收件箱发布一次带真实事件关联的原生 Mention。只有收到 Notification Assistant 在对应原生 Run 中的关联码回复，才向飞书发消息。回执证据包括事件、消息、触发评论、回复 Run 和飞书回执 ID。

首发通过且获得下一阶段授权后，在同一 Runtime 的 Python 环境准备官方 `lark-oapi`，以 `serve --stage listener-test` 启动前台监听并验证单聊事件。监听与首发使用相同项目、助手、应用、收件人及状态目录。闭环和正式运行分别使用 `closure-test` 或 `live` 授权。原生回写还需要 `scope`、`nativeBehaviorRef`、获准 Multica profile 和已核验评论作者。将 `managedState` 关联当前项目的实时权威状态。

先用无凭据的寿命探针验证 Run 结束后的子进程存活情况，再决定常驻方式。如果 Runtime 会回收子进程，则记录实际退出行为并评估同账户下已有的服务管理能力。若重启需要再次注入凭据，则提交实际限制和最小方案供操作者确认。启动命令、服务配置和日志均只传非敏感信息。

使用 `health` 回读工作进程时间和已核实阶段。通过 Ctrl+C 或 SIGTERM 停止监听。升级或重启前保留状态目录并对账未回执动作。授权到期或撤销后停止发送。
