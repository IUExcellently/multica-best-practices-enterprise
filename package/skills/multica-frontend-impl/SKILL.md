---
name: multica-frontend-impl
description: 在确认的交互和 API 契约内实施前端，留下真实自测与候选证据。
---

# multica-frontend-impl

基于[社区方法](https://github.com/it235/multica-best-practices/blob/1424872e13725bc052c1b9017f877057dba678f4/templates/zh_CN/skills/frontend/multica-frontend-impl/SKILL.md)的试点适配，保留工作步骤，使用项目内工具和当前子 Issue 交接。

1. 前置读取交互、组件、验收和 API 契约。核对真实路径、错误状态、键盘交互和适用响应式场景，复用现有组件及请求约定。
2. 用小步可验证的方式调整获准路径。页面检查覆盖加载、空数据、成功、失败及适用的可访问性，实际运行适用的项目检查和浏览器测试。
3. 回传允许路径、实际差异、命令和退出状态。标记 Mock 与真实 API 的结果。接口不一致时将契约偏差交给 Leader，放行后按授权形成候选本地 SHA。

保持现有全局及项目规范；操作限于授权项目和验证环境。此 Skill 不包含外部平台同步、凭据、下载安装脚本或部署授权。
