---
name: multica-backend-impl
description: 沿用现有后端契约，实现业务逻辑和自测并形成候选证据。
---

# multica-backend-impl

基于[社区方法](https://github.com/it235/multica-best-practices/blob/1424872e13725bc052c1b9017f877057dba678f4/templates/zh_CN/skills/backend/multica-backend-impl/SKILL.md)的试点适配，保留工作步骤，使用项目内工具和当前子 Issue 交接。

1. 先读已确认设计、API 契约及项目的服务、权限、验证和错误处理模式。标记预期变更范围、接口验收与兼容约束。
2. 用项目既有测试验证正常、边界和异常路径。按现有代码模式实现并运行实际单元或服务测试，记录执行命令；授权环境不可用时记录可验证的阻塞。
3. 回传接口、字段、数据结构、变更范围和本地 SHA；真实服务可以启动时提供批准的环境及版本，交给 Leader 和 QA 核对。涉及迁移或外部操作必须另获授权。

保持现有全局及项目规范；操作限于授权项目和验证环境。此 Skill 不包含外部平台同步、凭据、下载安装脚本或部署授权。
