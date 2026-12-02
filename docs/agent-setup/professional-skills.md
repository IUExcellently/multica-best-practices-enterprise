# 专业 Skill 挂载清单

公司装配优先按 Starter 实际声明导入角色所需 Skill 和传递依赖，区分内容、编排、平台和审查。装配预演展示完整配套文件的摘要及差异。角色只在授权范围调用平台 Skill，挂载本身不授予外发或部署。Enterprise 主 Skill 提供入口，两项独立增强负责原生派发与成品证据。下表记录公共回退路径与增强的挂载策略。

| 角色 | 计划挂载 | 使用条件 |
| --- | --- | --- |
| Leader | `multica-enterprise`、`enterprise-native-dispatch`、`enterprise-delivery-evidence` | 后两项为本轮独立候选，既有 Managed 安装仍用主 Skill |
| Product Manager | `multica-pm-requirement-spec` | 只用需求澄清及规格能力，已有完备 PRD 直接引用。发布适配器独立审批 |
| Architect | `multica-technical-design` | 验证设计输入、接口与数据约束；外部产物发布适配器按需 |
| UI/UX Designer | `multica-design-ui-impl` | 选经授权的本地设计产物路径；Figma 独立授权 |
| Frontend Developer | `multica-frontend-impl` | 按已核验接口和交互设计实施，外部产物同步默认关闭 |
| Backend Developer | `multica-backend-impl` | 输出真实契约、测试与候选 SHA，私有 API 平台不随模板装配 |
| QA | `multica-test-t1-design`、按需 T2 与 T3、`enterprise-delivery-evidence` | T3 本地或经批准测试环境执行；API 及浏览器凭据由平台已授权环境提供 |
| Reviewer | `enterprise-delivery-evidence`、按领域选 `multica-review-*` | 审查角色必须独立；按已实际验证的项目工具复跑 |
| DevOps | 项目现有 CI 入口；需要时评估 `multica-artifact-cicd-sync` | 默认只读核对 CI 工件、日志和版本，执行部署需另行批准 |
| 企业规范 | Runtime 的 `himate-development-standards` | 角色走现有项目识别和规则路由，记录实际加载的规则与冲突 |

全局规范入口实际先定位登记工作树，再按任务描述、路径和分类解析核心、优先级及领域规则。对应工作树未命中时走当前项目规范并记录结果。Runtime 暴露的发现清单、入口执行输出和适用规范相对路径可作证据。文件存在与实际加载分别记录。遇到实质冲突，报告冲突来源、适用范围和影响并暂停相应工作。

开源 Skill 索引及许可见 [固定版本 Skill 目录](https://github.com/it235/multica-best-practices/tree/1424872e13725bc052c1b9017f877057dba678f4/templates/zh_CN/skills) 与 [MIT 许可](https://github.com/it235/multica-best-practices/blob/1424872e13725bc052c1b9017f877057dba678f4/LICENSE)。

候选可用现有离线构建入口分别打包，生成以根 `SKILL.md` 为入口的 Multica 导入 ZIP。记录命令返回的归档摘要，并以相同摘要批准和核对导入。主 Skill 仍使用 `--skill`。

```sh
python3 -B -m scripts.enterprise.package_bundle /tmp/enterprise-native-dispatch.zip --professional-skill enterprise-native-dispatch
python3 -B -m scripts.enterprise.package_bundle /tmp/enterprise-delivery-evidence.zip --professional-skill enterprise-delivery-evidence
```

开源 `multica-review-backend` 已按固定版本原样收录，在真实后端审查任务中将现有契约和版本证据用于该检查清单。该 Skill 本身不写业务代码。适用的 Enterprise 验收仍要求真实联调和实际 SHA。分别打包时加入上游 MIT 许可。

```sh
python3 -B -m scripts.enterprise.package_bundle /tmp/multica-review-backend.zip --professional-skill multica-review-backend
```

首批装配用的 `multica-technical-design`、`multica-frontend-impl`、`multica-backend-impl`、`multica-test-t1-design` 是对应开源方法的试点适配，保留原许可证、项目内工作方法与可追溯结果。归档只含 Skill 和 LICENSE，平台发布、远程同步和采集脚本留在独立授权范围。每项来源见 `package/enterprise/sources.json`。
