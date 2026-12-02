# 首次真实试点的 macOS 标准用户配置

macOS 标准用户是当前最低成本的可评估方案。它提供独立 UID 与主目录，网络、Git 写入及模型凭据隔离仍须配置和实测。试点使用串行 In Place。

| 顺序 | 环境 | 当前判断 |
| --- | --- | --- |
| 1 | Multica 与 Runtime 原生隔离 | 当前 Daemon 未施加 Seatbelt，Claude Bash 沙箱与 Qoder 工具权限需要真实会话证据 |
| 2 | macOS 专用标准用户 | 首选。另需受管理出站控制、凭据和验收保护 |
| 3 | 非 root 容器 | 先验证两种 CLI 的认证与执行，禁止挂载个人目录、Docker Socket 或真实 Git 写凭据 |
| 4 | 独立虚拟机 | 只提供试点检出和合成测试文件 |
| 5 | 独立执行服务器 | 有现成受管执行机与出站控制时适用 |

[Multica 本地与容器 Daemon](https://multica.ai/docs/daemon-runtimes) · [Claude Code 沙箱](https://code.claude.com/docs/en/sandboxing) · [Qoder CLI 权限](https://docs.qoder.com/cli/permissions)

## 操作步骤

1. 打开 **系统设置 → 用户与群组 → 添加用户**，创建**标准**用户（例如 multica-pilot），避免同步个人 iCloud 或钥匙串。在 **隐私与安全性 → 完全磁盘访问权限**中保持试点 CLI 无新增授权，避免共享个人主目录。协调器、验收入口、权威账本和证据保存在原操作者的非共享目录。 [Apple 创建标准用户](https://support.apple.com/guide/mac-help/mchl3e281fc9/mac)
2. 登录新用户，准备 Git、项目所需 Node.js、Claude Code、Qoder CLI 和受控浏览器。在两个 CLI 中分别交互登录原有获准账户，沿用默认模型。从批准的安装来源按只读方式提供企业全局 Skill，避免复制个人钥匙串、SSH 密钥或整套配置。
3. 在新用户打开现有版本的 Multica Desktop，用同一 Multica 账户登入同一试点 Workspace。Desktop 登录后启动该用户自己的 Daemon。在 **Team → Runtimes** 确认新 Daemon 的 Claude Code 与 Qoder 在线，记录 Daemon 和两个 Runtime ID。旧 Daemon 可保留。 [Desktop 管理 Daemon](https://multica.ai/docs/desktop-app) · [Runtimes 页面](https://multica.ai/docs/tutorial)
4. 在新用户目录内准备干净试点副本，使用获准的只读检出或 Git bundle 恢复基线。核对现有 GitHub origin 与待验收的基线 SHA。副本只授权试点用户写入，不提供 GitHub 推送凭据。给协调器独立只读检出或受保护的证据交换入口。
5. 配置由执行用户无权更改的出站策略，只放行 Multica 与已授权模型服务所需目的地。依赖先在批准环境准备。通过真实合成探测验证被拒出站、Git 写入、外部文件、虚拟凭据、权威状态及验收目录。若标准用户无法配备受管理出站，按上表评估容器或虚拟机。
6. 在现有 Agent 配置中切换到新 Daemon 对应 Runtime。Leader 和 Developer 选 Claude Code，Reviewer 选 Qoder，沿用默认模型。打开现有 Project → **Resources**，把 local directory 改绑到新 Daemon 和副本路径，模式选 **Edit directly / In Place**。平台支持通过现有资源 ID 原地更新。 [配置 Agent](https://multica.ai/docs/agents-create) · [Project Resources](https://multica.ai/docs/project-resources)
7. 回复「试点标准用户已就绪」，附上新 Daemon ID 和项目副本路径。无需提供密码或 Token。随后使用合成数据测试两种真实 Runtime，核对工作目录、文件权限、凭据、出站、Git 写入、企业 Skill 与独立验收入口。通过后直接派发已有 MULTBPEN-1。

专用用户提供文件权限基础。需实测工作目录和 Git 写入权限、模型可用性、两种 Runtime 的企业 Skill 加载，以及执行用户无法写验收入口、权威账本或证据。通过仅解锁首次串行研发，完整 Level B 继续独立验收。

## 试点副本命令

在新标准用户已登录的终端中执行。若 clone 询问用户名或密码，停止并交由操作者准备离线 Git bundle。

```sh
mkdir -p "$HOME/MulticaPilot"
GIT_TERMINAL_PROMPT=0 git -c credential.helper= clone \
  https://github.com/IUExcellently/multica-best-practices-enterprise-stydy-test-demo.git \
  "$HOME/MulticaPilot/enterprise-demo"
git -C "$HOME/MulticaPilot/enterprise-demo" status --short --branch
git -C "$HOME/MulticaPilot/enterprise-demo" rev-parse HEAD
git -C "$HOME/MulticaPilot/enterprise-demo" remote get-url origin
```

记录并核对基线 `8521b4b394a545b78c4b067e829d74298bdb0c8f`。若远端已推进，协调器先核对新旧基线，保留原协作分支与远端设置。已准备标准用户且具备安装权限时，可以沿用机器现有版本的 Desktop 与原工具安装方式，无需升级主机 Multica。
