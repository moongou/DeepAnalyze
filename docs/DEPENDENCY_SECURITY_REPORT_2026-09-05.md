# 依赖漏洞处理报告（2026-09-05 基线，09-06 完成）

本地修复已完成：以 GitHub 实际读取的 922 条开放 Dependabot 告警为基线，逐条对照最终依赖版本及受影响区间，剩余命中为 **0**。两个前端的 npm audit、核心 Python 完整解析结果及 Jupyter 锁文件的 pip-audit 均为 **0 已知漏洞**。

**这不是 GitHub 已关闭告警或线上已修复的声明。** 本次未提交、推送或部署；GitHub 关闭结果须默认分支更新后重扫确认，现有服务器环境也须另行更新。回归验证存在下述未通过项，不能宣称所有功能验证通过。

## 处理口径与结果

仓库：`moongou/DeepAnalyze`。修复前工作区干净，恢复锚点为 `9e2186eb344a260214a4e015e66014a309cb1bbb`。

| 处理方式 | critical | high | medium | low | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 升级至受影响范围之外 | 11 | 179 | 202 | 57 | 449 |
| 移除不再需要的训练组件 | 20 | 199 | 166 | 59 | 444 |
| 移除闲置依赖或刷新锁文件后依赖退出 | 2 | 18 | 9 | 0 | 29 |
| 合计 | 33 | 396 | 377 | 116 | 922 |

告警条数不是独立漏洞数量：同一 GHSA 在不同项目、npm/pnpm 锁文件中会重复出现。本次没有 dismiss 告警、添加忽略规则或手工编造锁文件版本/哈希。

| 来源 | 原告警 | 本地剩余 |
| --- | ---: | ---: |
| SkyRL 四份清单/锁文件 | 444 | 0（组件退出） |
| 当前前端 package-lock / pnpm-lock | 61 / 85 | 0 / 0 |
| 备份前端 package-lock / pnpm-lock | 57 / 85 | 0 / 0 |
| Jupyter uv.lock | 153 | 0 |
| requirements_python.txt | 37 | 0 |

逐条证据见 [922 条处理明细](dependency-security-2026-09-05/dependabot-assessment.csv)，含告警编号、GHSA、原受影响范围、修复版本字段、当前版本、处理分类及 GitHub 链接。npm 使用 semver 比较；Python 使用 PEP 440 比较；同一包存在多个版本时全部检查。上游补丁字段为空时仍按受影响区间核验，而非直接认定无法处理。

## 实际改动与功能边界

1. **当前前端**：Next.js 14 → 15.5.25；备份前端保持 16 系列，更新到 16.3.4。jsPDF 更新到修复线，并为 DOMPurify、fflate、nanoid、PostCSS、lodash、browserslist 添加安全版本约束，重新生成 npm/pnpm 锁文件。Next 自动更新了 `next-env.d.ts`。没有修改业务组件、页面或接口。
2. **Python**：更新 cryptography、Click、idna、lxml、Pillow、python-multipart、setuptools、soupsieve、Starlette、urllib3 等；移除不再需要的本地模型依赖。FastAPI 保持原固定版本，通过解析和接口测试验证与新版 Starlette 的组合。
3. **Jupyter**：定向更新有漏洞依赖；FastMCP 升至 3 系列修复线。为 OpenAI、Jupyter、pandas 等保留主版本边界，避免无关主版本漂移；锁文件由 uv 重新解析生成。
4. **训练组件**：按用户“不训练、不拥有自有模型”的要求移除 SkyRL、ms-swift、词表修改工具及三个训练脚本，共 1,212 个已跟踪文件。删除前逐个验证与 HEAD 一致，未删除用户未跟踪文件。当前 Web/API 无导入引用，ECS 部署原本就排除 `deepanalyze/`。README 清理训练安装和失效链接，保留上游历史说明。
5. **WeasyPrint**：项目无实际导入，内置 PDF 导出使用 ReportLab/fpdf2，模型提示明确禁止调用 WeasyPrint。移除闲置依赖，并删除 `scripts/install_report_export_deps.sh` 中会重新安装 `weasyprint==66.0` 的语句，防止部署重新引入旧漏洞。未改 PDF 生成逻辑。

独立 pip-audit 额外发现原 922 条基线之外的 **Click**（PYSEC-2026-2132）和 **jaraco.context**（CVE-2026-23949）问题，也已修复：核心 Click 8.3.3；Jupyter Click 8.5.0、jaraco.context 6.1.2。

## 验证结果与限制

| 验证 | 结果 |
| --- | --- |
| 两个前端生产构建 | 均成功 |
| 两个前端最新 npm audit | 均 0 已知漏洞 |
| 核心 Python 3.12 完整解析 | 107 个包，成功；pip-audit 0 漏洞、0 跳过 |
| 通用与固定 Python 清单合并安装口径 | 109 个包，解析成功；pip-audit 0 漏洞、0 跳过 |
| Jupyter 最终锁文件审计 | 200 个注册表依赖，pip-audit 0 漏洞、0 跳过 |
| Jupyter 隔离安装 | `uv sync --locked` 成功；当前平台安装 194 个包，依赖检查通过 |
| Python 回归 | **204 通过**：认证/上传、离线知识库、解析/检索/订正、HaiSee 交接、PDF 排版 |
| PDF 实际生成 | 在没有 WeasyPrint 的环境中生成带中文、表格和目录的 PDF，并用 PDFium 重新打开成功 |
| FastMCP 兼容性冒烟 | 项目 `mcp_tools` 导入成功；内存服务调用和 `CallToolResult` 到项目文本格式转换成功 |
| 浏览器回归 | **22 通过、3 失败**，原因见下 |
| 独立 TypeScript 检查 | 未通过，3 处 HeadersInit 类型错误，见下 |
| Shell 语法及 diff 空白检查 | 通过 |

Python 回归使用 `/tmp` 内的独立 Python 3.12 环境及最终安全约束安装的 Web/PDF 依赖；不是在旧环境中测试后冒充新版验证。没有运行完整外部模型分析、真实业务数据库联调、R 系统依赖安装、Linux 容器构建或线上部署验证。Jupyter 冒烟不替代完整交互式 Notebook 联调。

浏览器测试在独立 4001 端口的 Next development 模式、已安装的 Chrome 下执行，未改项目测试断言。首轮遇浏览器缺失；随后发现测试页面在生产模式主动返回 404，改按项目原定 development 模式验证。最终三个失败是：

- `business-knowledge.spec.ts:188` 期待两个页签，但 HEAD 原始代码已经存在第三个“当前可用数据知识”页签，属于测试预期落后。
- `business-knowledge.spec.ts:249` 测试用 `TRADE` 检索表名也为 `TRADE` 的记录，却期待“英文字段名”分类；原组件逻辑优先匹配表名，实际显示“数据表名”。该断言未验证到其声称覆盖的字段分页路径。
- `haisee-handoff.spec.ts:5` 直接访问本机 `8200` 后端创建交接时 `ECONNRESET`，尚未进入页面验证。没有改动该后端服务以绕过失败。

类型检查错误位于 `CurrentDatabaseKnowledgePanel.tsx:108、139、168` 的认证请求头。相关业务源码本次未修改；本次未安装旧锁环境做完整对照，故不将所有类型错误断言为与升级无关。项目原有 `next.config.mjs:17-22` 跳过 lint 和类型错误，因此构建成功不能替代这些检查。

审计与测试记录见 [证据目录](dependency-security-2026-09-05/README.md)。

## 单列建议（未混入本次功能修改）

| 优先级 | 观察及依据 | 建议闭环 |
| --- | --- | --- |
| P1 | 构建忽略类型/lint，独立 tsc 实际失败：`demo/chat/frontend/next.config.mjs:17-22` | 先修认证请求头类型，再设置独立必过的 typecheck；不要直接关闭忽略开关导致发布突然失败。 |
| P1 | 当前知识面板 `authHeaders` 在 `useMemo(..., [])` 中只捕获一次 token：`CurrentDatabaseKnowledgePanel.tsx:98-101` | 账户切换或 token 更新时可能继续带旧认证信息，造成请求失败；单独增加切换测试，再使请求随当前认证状态更新。 |
| P1 | 两条知识库测试未覆盖当前 UI，HaiSee 测试依赖已有 8200 服务 | 更新 fixture/预期，给联调测试提供明确的后端启动及健康检查，确保失败代表产品回归。 |
| P2 | `start.sh:82-87` 仍默认选择 MLX/GPU，与只调用外部模型的定位不一致 | 后续单独确认后把默认启动配置改为远程模式；本次不改既有启动行为。当前可显式使用 `bash start.sh --backend cpu`。 |
| P2 | 主/备份前端均保留 npm、pnpm 两套锁，历史锁明显漂移 | 确定主包管理器；若必须双锁，在 CI 验证一致性。备份版本考虑用 Git 标签保存，避免重复维护依赖。 |
| P2 | 当前没有 `.github/workflows/` 依赖安全门禁；部分依赖仍为无上限或 `latest` | 增加定期依赖审计及锁文件安装检查，升级通过回归后再合并，防止再次积累。 |

## 尚需发布阶段完成的事项

- 本地改动尚未提交、推送、合并或部署。默认分支更新后，重新读取 [仓库 Dependabot 告警](https://github.com/moongou/DeepAnalyze/security/dependabot)，才能报告 GitHub 实际关闭条数。
- 移除 requirements 中的包不会自动卸载既有虚拟环境中的旧包。部署时优先干净环境/镜像，并对最终安装环境复查；本次没有卸载本机或 ECS 的现有软件。
- 当前存在回归未通过项，发布前应按上文分别修正测试/类型问题并完成真实后端联调；线上验收继续遵循 AGENTS.md 中的 release、内网健康和公网入口检查。

## 依据

- [GitHub Dependabot Alerts REST API](https://docs.github.com/en/rest/dependabot/alerts)：使用分页读取开放告警，获取基线及受影响版本范围。
- [Next.js 15 官方升级指南](https://nextjs.org/docs/app/guides/upgrading/version-15)：检查异步请求 API、路由及缓存相关变化；当前前端未使用需要迁移的动态请求 API。
- [uv 锁定与同步文档](https://docs.astral.sh/uv/concepts/projects/sync/)：由解析器更新锁文件，并执行锁定安装验证。
- [WeasyPrint GHSA-jhhc-3hcp-qhm5](https://github.com/advisories/GHSA-jhhc-3hcp-qhm5)：公告尚无补丁字段；本项目通过移除未使用组件处理，未掩盖告警。
