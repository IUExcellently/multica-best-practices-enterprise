---
name: multica-technical-design
description: 根据已有需求与现有系统完成可验证的技术设计和契约。
---

# multica-technical-design

基于[社区方法](https://github.com/it235/multica-best-practices/blob/1424872e13725bc052c1b9017f877057dba678f4/templates/zh_CN/skills/architect/multica-technical-design/SKILL.md)的试点适配，保留工作步骤，使用项目内工具和当前子 Issue 交接。

1. 读取已批准的 PRD、现有方案与项目规则；确认项目边界、依赖、当前基线及不适用项。已有方案能覆盖的部分直接引用，列出影响验收的未决问题。
2. 给出最小可行方案，登记组件、职责、兼容性、失败路径、数据与权限。接口逐项说明请求、响应、错误码、版本及必要的幂等语义，数据变更记录回退和验证条件。
3. 输出方案版本、需求验收映射、前后端边界、联合验证计划和依赖关系。使用当前项目或子 Issue 的授权资料入口；将结果交给 Leader，按独立审查意见增量修订。

保持现有全局及项目规范；操作限于授权项目和验证环境。此 Skill 不包含外部平台同步、凭据、下载安装脚本或部署授权。
