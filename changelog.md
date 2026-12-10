# Changelog

## [2.1.0] - 2026-12-11

- 新增表目录与数据表检索、表业务描述；内网 MCP 服务打包为安装包与 Docker 镜像（修订版 mcp.8）

### 新增与改进
- **表目录与数据表检索**（`demo/chat/table_catalog.py`、`table_catalog_service.py`、`table_catalog_helper.py`，说明见 `docs/TABLE_CATALOG.md`）：账户已保存数据源的全部表名与字段名建成账户级索引（`configs/<账户>/table_catalog/`，默认只对 MaxCompute 启用）。分析时先按问题里的字段名在全部表中初判候选表（名额按表名家族轮流分配），每张用一条小查询核对后再展开；上下文分“找表规则 → 概览 → 候选表 → 重点表字段 → 推断的关联键”几级，各有独立预算，不再被 5200 字符截断。模型的代码里可以直接调用 `search_tables`、`describe_table`、`related_tables`、`search_knowledge`（也挂在 `agent_utils` 下），只读索引文件、不连数据库、不取业务数据。系统设置 › 数据字典新增“数据表检索”：`并且`、`或者`、括号、`-词`、`表:`、`字段:`、`释义:` 的写法与模型找表时一致，每页 50 / 200 / 500 张。SQL 回显、MCP `query_data` 和“数据库设置”的样例一律列出全部字段，只按宽度调整行数；MCP `query_data` 默认 1000 行、上限可配置（默认 2 万），分析时注入的离线知识由 8 条 / 2400 字符提高到 20 条 / 6000 字符。
- **表业务描述**（`demo/chat/table_descriptions/`，说明见 `docs/TABLE_DESCRIPTIONS.md`）：上传 Word、Excel、CSV、文本、Markdown、HTML、OFD 文件或粘贴文字，由账户保存的“解析模型”（没有时用分析模型）整理成每张表的业务名、粒度、口径、注意事项与字段释义，每条都带资料里的逐字引文和出处。单文件 25 MiB、12 万字符，每批 20 个，每块 6000 字符；每次调用 120 秒、不自动重试，模型首次失败即停下这一批，其余可以重试。校验由代码完成：表名、字段名须在资料原文里逐字出现，每张表至少一条逐字引文并据此定位出处，否则不入库。整理结果先是“待确认”（直接参与分析），确认后为“已确认”且不会被再次整理覆盖；与物理表只在完整名称相等、或去掉 Project/Schema 前缀后唯一相等时自动对应，其余由人手动关联。分析时只读取令牌账户、且已对应到所选数据源物理表的描述：别名与描述进入表目录的检索与排序，`describe_table` 输出完整描述，另有一段独立的「表业务描述」（默认 6 张、每张 2000 字符、合计 8000 字符，`DEEPANALYZE_TABLE_DESCRIPTION_CHARS`），并在分析历史里记录 `table_descriptions_prepared`。按约定不做 PDF 识别，也不接收旧版 `.doc`。
- **内网 MCP 服务**（`mcp_service/`、`packaging/`，说明见 `docs/MCP_SERVICE.md` 与 `docs/MCP_切换操作手册.md`）：面向麒麟 V10 / 鲲鹏 920 / arm64 离线环境，把原应用的分析链以 MCP（Streamable HTTP）提供——整体委托的 `start_analysis`、`get_analysis_status`、`get_analysis_result`、`get_analysis_artifact`、`cancel_analysis`、`list_analyses`，以及只读的 `list_data_sources`、`list_tables`、`describe_table`、`query_data`、`search_business_knowledge`。带管理页（大模型、数据源、业务知识含表业务描述、访问令牌、MCP 测试台、运行记录、服务设置），提供原生安装包（自带解释器与依赖，可由 systemd 托管，升级后健康检查不通过自动回到上一版本）和 Docker 镜像两种形态，端口与数据目录可配置；原应用的功能不因 MCP 服务而改变。表描述的管理接口 `/admin/api/descriptions/*` 在进程内转交应用的 `/api/table-descriptions/*`，校验、限额和错误文字只在应用里有一份。ECS 部署脚本不再上传 MCP 服务的目录与本机构建产物。

### 验证与限制
- 单测：表目录 39 项、表描述 48 项，MCP 服务 48 项、管理页 21 项；应用全量回归 1343 通过（3 项失败与改动前相同：`test_assurance_store` 的快照过期用例、`test_business_knowledge_cli` 的两个 Docker 用例）。前端相关 e2e 4 个文件 31 项在隔离副本的生产构建上一次通过。真实模型对照（同一问题）：带表描述时 SQL 按口径筛选与折算，合计 8,647,745,945.12 元、前 5 名与基准逐项一致；不带表描述时没有状态条件、只合计人民币行，相差二十多倍。
- MCP 交付物 `2.1.0+mcp.8`（安装包 714 MB、镜像包 856 MB）在构建机上的 8 组演练全部通过：原生安装含真实链路 67 项、systemd 托管 54 项、带入旧版配置 56 项与含真实链路 66 项、Docker 20.10.6 的 87 项与 88 项、Docker 24.0.9 与 27.5.1 各 87 项；最终镜像的环境自检 39 项、五个自检脚本、表描述的管理接口与工具 20 项、管理页 11 项通过。数字与用时见 `docs/MCP_SERVICE.md`。
- **未在麒麟实机验收**：批量读取表结构是否可用、两万张表建索引与核对用小查询的耗时、`MAX_PT` 能否使用、目标机内存（索引约 171 MB，极端情况约 459 MB）、内网解析模型输出 JSON 的稳定性、LibreOffice 转换 `.et`，都要实机确认；本机验证用的是只有 9 张表的模拟 MaxCompute。
- 没有处理的既有问题：PNG 产物通不过任务验收（图表与 PDF 任务因此受阻）、提示词里带 MaxCompute 的 AccessKey ID、表目录第二阶段界面（上下文按钮仍取字母序前 300 张表、没有索引补齐的进度）、找不到表时扫文件系统。关系型数据源默认不启用表目录。

---


## [2.0.52] - 2026-10-21

### 新增与改进
- **分析任务执行账本**：新增 `analysis_execution_api.py` / `analysis_task_runtime.py`，分析主链以令牌账户私有 `configs/<owner>/task_execution/` 账本保存计划、要求、状态与服务端证据；TaskTree 叶任务明确独立 `requirements`，TaskProgress 逐项推进；`completed` 与 `acceptance_verified` 区分基础执行与完整交付，最终答复前重核已完成任务的产物哈希，停止/恢复以运行编号隔离迟到结果（协议见 `docs/ANALYSIS_TASK_EXECUTION.md`）。
- **Python 代码可读性**：新增 `python_readability.py` 与 `execution_code_archive.py`——模型执行代码原文按字节归档于私有 `task_execution_code/`；Black 25.1.0 仅生成行宽 100 的展示副本（限 64KiB/5 秒，AST 与稳定性校验，失败回原文）。前端 `useFormattedCode` / `code-display-format.ts` 展示排版副本，执行、编辑与报错定位始终对应原文，不因排版重跑模型。
- **天网战法协作**：入口 `?settings=tactics` 仅在已登录后直达战法页；新增 `POST /api/tactics/compose`（同源 `/v1/tactics/compose`）以认证账户既有解析模型做一次有界草案生成——限 20 份来源、单正文 10 万字符、总材料 20 万字符、HTTP 体 600KiB、每账户每分钟 4 次；只返回可编辑 Markdown 与结构/引用检查，不落库、不执行 SQL/代码、不自动发布（详见 `docs/TACTICS_COMPOSE.md`）。
- **启停中央化**：根目录与 `demo/chat/` 的 start/stop 脚本改为 exec 中央 `stack_runner.py` / `local_service.py`，固定 UI 4000 / API 8200 / 文件 8100；`start --backend cpu` 显式模式（MLX/auto/未知参数退出码 64，不静默更换模式）；`scripts/dev-dashboard-service.json` 同步更新，废除旧 CHILD 绕过与 PID/端口/cwd 停止 helper 的日常入口。
- 前端 e2e 新增 task-readability 套件（独立 Playwright 配置，`DEEPANALYZE_NEXT_DIST_DIR` 隔离构建目录）；依赖新增 `black==25.1.0`（仅本地展示排版用途）；更新错误经验库页面记录与统计。

### 验证与限制
- 新增单元测试覆盖 analysis execution / task runtime / code archive / readability / tactics compose / execution exit status；任务树协议测试同步更新。
- compose 与任务账本均为增量链路，不改变主体分析路径；2026-10-20 统一验收中真实模型调用与真实账户导入均为 0。
- 本次未执行 Docker 离线打包，未生成镜像包，也未进行麒麟 ARM64 实机验收。

---

## [2.0.51] - 2026-10-18

### 新增与改进
- 数据库设置的类型列表可独立纵向滚动；ODPS / MaxCompute 紧随 PostgreSQL，单选圆圈在明暗主题下更清晰。
- 案件轮询及任务操作显式关闭自有 SQLite 连接，并在用户目录枚举临时失败后继续下一轮调度。
- 本机启动与停止脚本按项目归属检查进程；根目录脚本接入开发面板服务配置，避免误停其他项目进程。
- 错误经验库新增记录并更新统计；项目运维说明补充 SQLite 连接释放排查提示。

### 验证与限制
- SQLite 连接回归测试 4 项、前端 TypeScript 检查、Python 编译与 shell 语法检查通过。
- npm 官方仓库审计报告 5 项现有前端依赖告警（2 项高、2 项中、1 项低）；本次未调整依赖版本。
- 本次未执行 Docker 离线打包或麒麟 ARM64 实机验收。

---

## [2.0.50] - 2026-10-08

### 新增与改进
- `demo/chat/start.sh`：启动时为回环地址（localhost/127.0.0.1/::1）导出 `NO_PROXY`/`no_proxy` 旁路，本机模型与 LLM 端点在任何 VPN/系统代理状态下都不再被代理劫持；进程清理收敛为仅匹配本项目 `backend.py` 绝对路径，废除会误杀其他项目 dev server 的宽泛 `pkill` 模式（`npm.*dev`、`node.*vite`、`react-scripts` 等），本项目残留实例由端口检查（8100/8200/FRONTEND_PORT）负责终止。
- `demo/chat/stop.sh`：同样的清理范围收敛——仅按 `$SCRIPT_DIR` 路径精确匹配 `backend.py`，保留 `mlx_lm.server`/`vllm`（本机无其他项目使用）；前端 npm/next 进程不携带项目路径，统一经 PID 文件与前端端口释放终止。
- 更新错误经验库页面 `demo/chat/yutu_zhanyilu.html`：新增第 181 条错误记录（matplotlib 字体注册相关 TypeError），统计更新为错误记录 181、失败观测 241。

### 验证与限制
- 脚本改动为 shell 层进程管理与代理环境处理，未触碰后端/前端应用代码与分析链路；宽泛 `pkill` 模式在两个脚本中零残留。
- 本次未执行 Docker 离线打包，未生成镜像包，也未进行麒麟 ARM64 实机验收。

---

## [2.0.49] - 2026-10-06

### 新增与改进
- 新增通用数据分析方法论提示词模块 `demo/chat/analysis_methodology.py`：在 `bot_stream()` 中以**独立 system 消息**增量注入，含工作主线九步（目标锚定→连接验证→数据探查→质量剖析→维度/指标设计→查询计算→验证推理→洞察综合→报告交付）、十二条铁律、节点自检七问与目标锚定五要素，中英双语随 `analysis_language` 切换。
- 新增方法论模块单元测试 `demo/chat/test_analysis_methodology.py`；在《智能体提示词_工作方法_技能总览》登记注入点与职责。
- 本机工作空间术语改为更易理解的表述：「选择可写目录」→「设定工作空间」（接收分析产出，也可取用其中资料），「选择目录文件」→「指定资料目录」（只读取资料供分析，原文件不会被修改）；同步对话框说明、未连接态提示、错误引导、刷新提示、无障碍标签与 e2e 用例引用。
- 更新错误经验库页面 `demo/chat/yutu_zhanyilu.html` 的统计与记录。

### 验证与限制
- 术语改动为纯界面文案与 e2e 标签同步，未改动导入、写回与快照同步逻辑；全仓旧词零残留。
- 方法论提示词为纯增量注入，不改变既有分析流程、任务树与报告链路；构建失败仅跳过注入，不影响主流程；模块单元测试 6 项通过。
- 本次未执行 Docker 离线打包，未生成镜像包，也未进行麒麟 ARM64 实机验收。

---
## [2.0.48] - 2026-09-17

### 新增
- 中间面板新增 `+` 角色切换入口，可在“只是聊天”与“执行分析”之间切换；进入系统或开启全新分析默认恢复数据分析智能体。
- “只是聊天”独立复用已配置模型，可解释系统状态、已保存数据库结构、确认字典与离线知识，不执行SQL、Python、任务树或知识写入。
- 新增本机工作空间连接：通过浏览器授权目录勾选导入资料，分析产物以独立快照自动写回本机目录；普通HTTP或浏览器不支持时保留手动上传/下载回退。
- 工作空间导入保留相对目录、原始文件与文字旁车，限制文件数量、大小与类型，并隔离账户、会话和迟到写入，适配内网Docker执行副本模式。
- 聊天重试保留角色语义；结构化流错误显式展示，不再把失败流当作成功完成。

### 验证与限制
- 普通聊天、工作空间、确认字典、离线知识与战法相关后端回归362项通过；知识管理前端回归30项通过；TypeScript检查通过。
- 按发布时要求未执行Docker离线打包，因此未生成镜像包，也未进行麒麟ARM64实机验收；2项依赖真实镜像的打包检查未作为本次发布门槛。
- File System Access自动保存需受信HTTPS或localhost、浏览器支持且页面保持打开；刷新后需重新授权目录。

---
## [2.0.47] - 2026-09-08

### 新增与改进
- 重构已确认数据字典：以真实数据库结构为准融合离线业务含义，支持分层查看和字段检索。
- 新增战法生成与管理：文章学习、目录编辑、审核启用、来源追溯及跨平台备份恢复。
- 扩展战法学习至常见Office、OFD、HTML与文本格式；EID提供需本地授权组件的转换适配接口。
- 用户菜单新增“关于”：显示作者moongou、正式版本号、最后更新日期与版权声明。
- 加固离线包校验和旧容器备份诊断，增加传输压缩包、macOS附属文件处理及可选执行镜像导出。
- 同步正式版本与在用前端package/lock版本；新增离线字典、战法和多格式读取构建检查。
- 修复旧容器缺少关键数据目录仍继续升级的问题：备份明确失败，避免新版本使用空数据目录。

### 验证与限制
- 战法及字典后端96项、前端12项回归通过；新增解析模块覆盖率90%。
- 本机DOC/RTF实际转换、多格式备份恢复及“关于”浏览器交互通过。
- EID专有组件与麒麟Linux ARM64实机尚未验收。

---

## [2.0.46] - 2026-09-07

### 变更
- 版本号递增至 v2.0.46
- 变更文件: 0 staged, 2 modified, 0 untracked
- 推送时间: 2026-09-07 12:07:34

---

## [2.0.45] - 2026-09-07

### 变更
- 版本号递增至 v2.0.45
- 变更文件: 0 staged, 11 modified, 13 untracked
- 推送时间: 2026-09-07 11:30:32

---

## [2.0.44] - 2026-09-07

### 变更
- 版本号递增至 v2.0.44
- 变更文件: 0 staged, 13 modified, 8 untracked
- 推送时间: 2026-09-07 10:08:13

---

## [2.0.43] - 2026-09-07

### 变更
- 版本号递增至 v2.0.43
- 变更文件: 0 staged, 28 modified, 34 untracked
- 推送时间: 2026-09-07 06:54:26

---

## [2.0.32] - 2026-09-06

### 变更
- 版本号递增至 v2.0.32
- 变更文件: 0 staged, 9 modified, 0 untracked
- 推送时间: 2026-09-06 11:04:38

---

## [2.0.31] - 2026-09-06

### 变更
- 版本号递增至 v2.0.31
- 变更文件: 0 staged, 1239 modified, 11 untracked
- 推送时间: 2026-09-06 01:11:38

---

## [2.0.30] - 2026-09-05

### 变更
- 版本号递增至 v2.0.30
- 变更文件: 0 staged, 11 modified, 4 untracked
- 推送时间: 2026-09-05 18:07:31

---

## [2.0.28] - 2026-09-02

### 变更
- 版本号递增至 v2.0.28
- 变更文件: 0 staged, 7 modified, 0 untracked
- 推送时间: 2026-09-02 17:39:03

---

## [2.0.27] - 2026-09-02

### 变更
- 版本号递增至 v2.0.27
- 变更文件: 0 staged, 25 modified, 2 untracked
- 推送时间: 2026-09-02 17:05:09

---

## [2.0.26] - 2026-08-30

### 变更
- 版本号递增至 v2.0.26
- 变更文件: 0 staged, 18 modified, 7 untracked
- 推送时间: 2026-08-30 09:13:53

---

## [2.0.25] - 2026-08-29

### 变更
- 版本号递增至 v2.0.25
- 变更文件: 0 staged, 22 modified, 1 untracked
- 推送时间: 2026-08-29 08:30:09

---

## [2.0.24] - 2026-08-28

### 变更
- 版本号递增至 v2.0.24
- 变更文件: 0 staged, 11 modified, 33 untracked
- 推送时间: 2026-08-28 23:55:59

---

## v2.0.23 - 2026-08-16

### Added (v2.0.23)

- Added HaiSee 一次性交接（Handoff）：新增 `demo/chat/haisee_handoff.py` 后端交接接口，前端通过同源代理 `/v1/integrations/haisee/handoffs` 读取并消费交接令牌；新增 `e2e/haisee-handoff.spec.ts` 端到端测试与 `test_haisee_handoff.py` 单测。
- Added Docker 部署方案：新增 `docker/build_image.sh`、`docker/deploy.sh`、`docker/deploy.env.example` 与 `docker/DEPLOYMENT_GUIDE.md`，支持一键构建并部署容器化版本。
- Added `AGENTS.md` 项目指南，记录 ECS 部署、验证清单与 HaiSee 交接约定。

### Changed (v2.0.23)

- Changed 三栏工作台（three-panel-interface）与 useAuth 鉴权流程，支持带 `haisee_handoff` 查询参数启动时自动登录并消费交接令牌。
- Changed `yutu_zhanyilu.html` 大幅更新工作流布局与交互。
- Changed `docker/README.md` 重写为容器化部署说明。

### Fixed (v2.0.23)

- Fixed HaiSee 交接流程：先以内建账号自动登录验证，成功后才清空旧会话并填入提示词与消费令牌，避免会话状态错乱。

## v2.0.23 - 2026-06-30

### Added (v2.0.23)

- Added 数据源记忆（Data Source Memory）：把分析对话中对齐过的业务口径/指标定义结构化绑定到数据源，下次同一账号在同一数据源提问时在 plan 阶段自动加载，任务结束自动沉淀。
- Added 找案 Excel 批量导入与目录批量导入接口，支持从本地文件批量沉淀案件线索。
- Added 找案自主生成（autonomous/generate）接口，支持基于已有案件画像自动派生相似线索任务。
- Added 案件结构化要素抽取：案件号、案发时间、所属海关、违法行为、违法类型、报关单号、申报/实际 HS 编码，并写入案件画像与推送 Prompt。
- Added 案件路由线索生成、案件数据特征推断、本地文档监测分析方向匹配等辅助方法。

### Changed (v2.0.23)

- Changed 模型提供商预设：Ollama 云端标签改为「Ollama（云端）」并可直接连接 ollama.com，SiliconFlow 默认模型调整为 Qwen3-32B，移除独立的 DeepSeek 预设条目。
- Changed 找案面板大幅扩展案件要素展示与导入流程，CaseFindingSettingsPanel 新增 Excel/目录导入与自主生成入口。
- Changed 识案 Prompt 生成逻辑，案件核心要素与分析视角更紧密地基于案件违法行为与违法类型生成。

### Fixed (v2.0.23)

- Fixed Ollama 云端连通测试失败：`fetch_model_names` 原先会把配置中不存在于远端的默认模型名强行插入列表，导致连通测试用不存在的模型名调用 `chat/completions` 失败；现在只在模型真实存在时排前，并在 `selected_model` 回退到第一个可用模型。

## v2.0.22 - 2026-05-26

### Changed (v2.0.22)

- Changed remote-case active selection resolution so the right detail pane always resolves from the same candidate set rendered in the current left pane (source/screening), preventing cross-list fallback drift.

### Fixed (v2.0.22)

- Fixed a major screening-stage mismatch where clicking a left target case could still show another case on the right because `activeRemoteItem` was resolved from full `remotePreviewItems` instead of the currently displayed list.
- Fixed a similar reliability issue in source-stage filtering where an out-of-scope `activeRemoteItemId` could survive filter changes and keep right-pane details stale.

## v2.0.21 - 2026-05-25

### Added (v2.0.21)

- Added case-finding task metadata for stable case fingerprints, preserved case detail lines, extracted violation/operation methods, and case-specific similarity-search angles.
- Added screening and ingest-stage surfaces that keep structured case facts, key violation methods, and behavior-based similar-enterprise search angles visible before pushing tasks to 找案。

### Changed (v2.0.21)

- Changed 识案 Prompt generation so the common `分析思路方法核心骨架` is always followed by case-specific analysis angles derived from the reference case behavior and violation method.
- Changed queued-task objectives to emphasize finding enterprises with similar behavior patterns and violation methods, rather than only matching the same subject.

### Fixed (v2.0.21)

- Fixed false “此案已经在队列中” warnings caused by treating existing local `case_items` records as queued tasks; duplicate checks now use actual task fingerprints.
- Fixed re-ingest behavior for cases already in the local case pool but missing 找案 tasks, allowing draft tasks to be generated again after prior tasks are cleared.

## v2.0.20 - 2026-05-25

### Added (v2.0.20)

- Added a richer default `分析思路方法核心骨架` for case-finding prompts, covering task translation, priority violation-axis selection, subject profiling, behavior fingerprints, wide recall, SQL/structured verification, small-sample validation, price/quantity checks, route checks, relationship expansion, data-quality breakpoints, and evidence-tiered output.
- Added action-level `专题视角权重` persistence so topic weighting is configured in `行动设置` and reused consistently by 识案、队列任务和 Prompt 预览。

### Changed (v2.0.20)

- Changed `推送前 Prompt 预览` into a read-only three-block review surface showing only `专题视角权重`、`案情核心要素`、`分析思路方法核心骨架`.
- Changed all user-facing skeleton naming from `共通分析骨架` to `分析思路方法核心骨架`, keeping editing, saving, and selection inside `行动设置`.

### Fixed (v2.0.20)

- Fixed saved legacy default skeletons continuing to override the improved default by migrating old `默认共通分析骨架` content to the new method skeleton during frontend and backend normalization.

## v2.0.19 - 2026-05-24

### Added (v2.0.19)

- Added reusable named `共通分析骨架` configuration to `行动设置` and the Prompt preview flow, allowing operators to save, recall, edit, and apply shared analysis skeletons across cases.
- Added `全部推入队列` and per-case `推入此案` controls in the `识案` stage, with duplicate-push warnings so cases already in the target queue are not re-added silently.
- Added `清空已完成` under `找案`, backed by a new completed-task cleanup API that removes only completed case-finding analysis projects.

### Changed (v2.0.19)

- Changed case query refresh behavior to preserve in-progress dropdown selections such as 直属海关 and 案件性质 when the workbench reloads overview/config state.
- Changed the Prompt preview from a final text-output inspection surface into a settings surface focused on `本案核心要素` and `共通分析骨架`, removing the redundant generated-result textarea and direct push button.
- Changed `识案` wording and controls so queue preparation is distinct from execution; automated execution remains a `找案` action.

### Fixed (v2.0.19)

- Fixed the legacy standalone `定期拉取其他项目案件` placeholder by removing it from default config and filtering historical empty `scheduled-fetch` sources during normalization.
- Fixed sluggish newly added case-source selection by making the whole source card selectable and immediately focusing the new source after creation.
- Fixed queued/running task re-enqueue attempts so repeated queue pushes now return a clear business error instead of resetting an already queued task.

## v2.0.18 - 2026-05-22

### Added (v2.0.18)

- Added enqueue-time opportunistic dispatch in the case-finding backend so pushed tasks can attempt immediate execution without waiting for the periodic queue polling loop.
- Added queue-level `analysis_timeout_seconds` normalization and runtime application, allowing automated analysis timeout behavior to be configured from action settings and environment fallback.
- Added explicit per-user queue-loop exception isolation and safe fallback user enumeration, preventing one user/config failure from stalling queue progression for others.

### Changed (v2.0.18)

- Changed re-enqueue semantics to clear stale execution artifacts (`result_summary`, `delivery_dir`, `artifacts`, `started_at`) so queued tasks no longer show previous-run outputs before new execution begins.
- Changed case-finding queue slot calculation to derive active load from database `running` task records instead of only in-memory worker handles, improving restart consistency.
- Changed case-finding enqueue API and frontend workbench request payloads to carry `session_id`, enabling homepage runtime-analysis trace views to follow background queue-triggered runs.

### Fixed (v2.0.18)

- Fixed queue tasks occasionally remaining in `queued` state after backend restarts due to runner-state drift, by unifying dispatch logic and DB-backed running-state accounting.
- Fixed stale report metadata appearing immediately after task push/requeue in `飓风行动` progress views.
- Fixed gaps where background queue-triggered analysis runs were harder to correlate with homepage analysis history because session linkage was not propagated end-to-end.

## v2.0.17 - 2026-05-21

### Added (v2.0.17)

- Added ready-only marketplace catalog handling so the private-environment Tools and Skills lists expose only fully integrated capabilities and mark those entries installed, enabled, and locally connected by default.
- Added 1/2/3-month range controls and y-axis tick labels to the login management `用户活动趋势` chart, with horizontally scrollable grouped bars for longer activity windows.
- Added session persistence for the `飓风行动工作台`, preserving remote query results, selected cases, filters, workflow step, manual case text, analysis-plan selections, and progress filters after closing and reopening the workbench.
- Added task-status filter chips to `分析进度`, allowing operators to isolate pending, queued, running, completed, and failed case-finding tasks.
- Added an independent `原始参考案件` section at the beginning of generated case-finding reports so downstream deliverables explicitly trace the analysis back to the reference case.

### Changed (v2.0.17)

- Changed the login activity chart title from `用户时间使用图` to `用户活动趋势`, changed successful-login bars from green to orange, and adjusted the analysis series color for stronger contrast.
- Changed the `飓风行动` action settings dialog to a wider workbench layout while preserving its height, giving source connectors, queue policy, and report strategy controls more room.
- Changed the push-before-analysis Prompt preview into a larger two-pane review surface with a wider final-Prompt text area.
- Changed `auto_queue` and `full_auto` case-finding modes to force queue enablement, auto-enqueue, and no manual approval so pushed queue tasks can enter automated analysis and report export according to action settings.
- Changed queued task wording from generic queue language to `已入队、待分析` across backend task progress and the workbench UI.

### Fixed (v2.0.17)

- Fixed `选择案源` multi-select filters that could remain stuck open by replacing the native details dropdown behavior with a controlled closable panel, outside-click handling, Escape handling, and an explicit completion action.
- Fixed marketplace catalog leakage of partial or not-ready capabilities during private-environment preparation by filtering incomplete tool and skill entries before they reach the UI.
- Fixed case-finding report context gaps by embedding the original reference case title, case number, source, severity, and summary near the top of generated reports.

## v2.0.16 - 2026-05-21

### Added (v2.0.16)

- Added a dedicated `行动设置` dialog in the `飓风行动` workbench, collecting shared execution policy, remote case API endpoint settings, external single-case push entrypoint configuration, queue concurrency, delivery directories, report formats, save mode, packaging mode, cleanup mode, and automation switches in one public strategy surface.
- Added named action-setting schemes so operators can save the current `行动设置` with a user-provided方案名称, or close the dialog without persisting draft changes and return directly to the workbench.
- Added local floating flash notifications for refresh/save/copy/push/import operations, replacing persistent status banners for success feedback such as `以案找案配置已保存` while preserving durable inline messages for errors and empty-result guidance.
- Added a workflow-level dynamic action bar directly below `01 选择案源 / 02 形成目标任务 / 03 导入落地 / 04 核查推进`, so the available actions change with the active stage instead of being scattered through each content panel.
- Added per-target `直接推送下一环节` actions for remote target tasks and generated local tasks, plus batch push controls for selected remote targets and selected local task records.

### Changed (v2.0.16)

- Changed the outer `飓风行动` dialog title back to `飓风行动工作台`, and moved `筛案、读案、识案、破案` into the workbench body as the larger primary page signal.
- Changed the workbench intro copy to focus only on the functional flow: case-source querying, target-task formation, local landing, and downstream verification/push.
- Changed the active workflow-step visual state to use deeper colored backgrounds, stronger rings, white active text, and a clearer `当前` badge so the selected step is easier to recognize at a glance.
- Changed `选择案源` into a full-width query-first page: remote API URL is no longer edited inside the source page, query fields use the available width, and the lower area now shows case titles on the left and the selected case details on the right.
- Changed remote-case checkbox selection to live inside `选择案源`, keeping selection, current-result filtering, selected-only filtering, tag filtering, and case detail reading in the same stage.
- Changed remote search behavior so an empty query result stays on `选择案源` and shows `没有符合条件的案件`, instead of jumping to the next workflow step with an empty screening surface.
- Changed `筛选查案` into `形成目标任务`; this stage now presents brief target-case information on the left and the decomposed, push-ready Prompt on the right.
- Changed `导入落地` so selected target tasks are shown as a clear landing list, while bulk import and bulk downstream push live in the stage action bar and per-item downstream push lives on each target row.
- Changed `核查推进` task handling so the local task list supports both batch queue push and per-task direct downstream push, making the final workflow stage align with the same single/batch action model.

### Fixed (v2.0.16)

- Fixed the confusing split between source selection and screening by preventing query results and selection actions from being separated across different workflow pages.
- Fixed persistent success notices that remained in the workbench after refresh/save/copy/push operations, reducing visual clutter during repeated operator workflows.
- Fixed the overly pale selected-step state that made the active `01/02/03/04` stage difficult to distinguish in dense workbench layouts.
- Fixed empty remote search results incorrectly advancing the workflow into the next stage even though there was no case to review, select, import, or push.
- Fixed scattered case actions such as `查看全文`, `推送当前案情`, `直接导入已勾选`, and next-step controls by consolidating primary actions into the workflow action bar and keeping row-level direct push where it belongs.

## v2.0.15 - 2026-05-21

### Added (v2.0.15)

- Added a built-in `MaxCompute / ODPS Analyst` marketplace skill, registered across the demo catalog, API marketplace service, and workflow runtime so it can be displayed, installed by default, enabled/disabled, and executed like other first-party skills.
- Added Alibaba Cloud official MaxCompute methodology packaging inside the new ODPS skill, including structured source references plus scenario-aware guidance for SQL pushdown, MCQA interactive fallback, Logview diagnostics, and controlled `ResultSet` / `InstanceTunnel` extraction.
- Added per-user 14-day `activity_timeline` payload generation in the demo chat backend so login management can display successful logins, failed logins, and analysis runs on the same time axis.
- Added an interactive grouped bar chart in `登录管理` for the selected user, together with row selection state so operators can inspect one user's recent activity trend directly below the table.
- Added active database-type green-dot indicators in `系统设置 -> 数据库设置`, driven by the currently selected saved connections so the UI reflects which source families are live even when multiple databases are enabled at once.
- Added an explicit `多数据库与文件协同规则` guidance block in database settings to explain how multiple saved database sources and uploaded files are combined in the current analysis workflow.
- Added local screening controls in `飓风行动`, including keyword filtering, selected-only mode, tag quick filters, and bulk selection over the current filtered remote-case result set.

### Changed (v2.0.15)

- Changed marketplace information architecture from the old mixed `Tool Market / Skill Market / Installed` model into a two-level structure: primary `Tools / Skills`, secondary `Available / Installed`, and synchronized the demo E2E page plus Playwright spec to the new labels.
- Changed default-skill status updates in the demo backend so marketplace enable/disable actions first backfill missing API install state when needed, instead of assuming that demo-side default installation automatically created an API runtime install record.
- Changed database connection wording from `MaxCompute / ODPS` to `ODPS / MaxCompute` across system settings, the standalone database dialog, and frontend validation messaging; field labels now consistently show `ODPS Endpoint 地址` and `ODPS Project 名称`.
- Changed analysis-history controls into a denser operator-focused layout by moving the run statistics beside the refresh/save buttons and compressing the six setting cards into a lower-height single-row control strip.
- Changed the analysis-history detail pane to use a stable always-visible vertical scroll slot, reducing layout jitter when detailed events overflow.
- Changed the global switch unchecked-state styling to a darker gray track with clearer thumb contrast so disabled/off controls are visually obvious across all settings panels.
- Changed the `飓风行动` top-level dialog title to `筛案、读案、识案、破案`, while the inner page header now behaves as a workbench description instead of repeating the same title block inside the content area.
- Changed the `飓风行动` screening flow so selecting a checkbox no longer force-jumps the operator into the next step; screening can now continue in place while selections accumulate.
- Changed remote case cards in screening to make selection more explicit with `勾选此案 / 已勾选` affordances, filtered bulk actions, and direct import/push actions closer to the list workflow.

### Fixed (v2.0.15)

- Fixed the user-facing `技能状态更新失败` error when disabling or re-enabling `Gov-style PDF Exporter` by registering the skill in the API marketplace catalog, seeding it as a default install, and providing a workflow-runtime builtin so API-side status transitions succeed.
- Fixed a catalog/runtime mismatch where built-in marketplace skills could exist in the demo chat catalog but not be recognized by the API marketplace layer, leading to broken lifecycle operations for default-installed skills.
- Fixed the absence of time-series data in login management that previously prevented any meaningful per-user temporal visualization beyond static table aggregates.
- Fixed analysis-history readability issues caused by overly tall configuration cards and less accessible control placement.
- Fixed shallow unchecked switch contrast that made `off` states too faint in settings-heavy views.
- Fixed the `飓风行动` screening usability problem where the lower work area was awkward to operate because multi-select actions immediately redirected the operator away from the screening context.
- Fixed ODPS connection discoverability by putting the `ODPS` label first, surfacing active-type status dots, and clarifying that DataWorks remains an integration/orchestration path rather than the direct SQL execution target.

## v2.0.14 - 2026-05-21

### Added (v2.0.14)

- Added provider-preserving database connection support for GBase 8a, Aliyun RDS, PolarDB, AnalyticDB/ADS, DataWorks, and extended MaxCompute/ODPS connection properties in the demo chat stack.
- Added DataWorks OpenAPI integration scaffolding for connection testing, project context snapshots, and future lineage-backed schema graph enrichment.
- Added large-database data-lineage metadata, including business-domain grouping, table-kind classification, importance scoring, render limits, and frontend domain filtering/search.
- Added private/intranet deployment, offline dependency, MaxCompute/DataWorks methodology, and intellectual-property guidance in `docs/DATABASE_CONNECTIVITY_PRIVATE_DEPLOYMENT_GUIDE.md`.

### Changed (v2.0.14)

- Changed MaxCompute/ODPS SQL execution and runtime prompting to enforce SQL-first extraction, support async `run_sql()` workflows, and prefer Python/R only after SQL has reduced result sets.
- Changed DOCX table-of-contents generation from manual directory rows to a Word/WPS-updatable TOC field and changed PDF exports to include clickable TOC links plus reader-side outline bookmarks.
- Changed database configuration dialogs and saved connection handling to preserve provider identity, region/endpoint fields, and multiline connection/JDBC properties.
- Changed login/introduction intellectual-property copy to use an author-and-maintainer notice while preserving the authorization phone number.

### Fixed (v2.0.14)

- Fixed cross-layer database type normalization gaps between the main demo chat backend, case-finding service, frontend hooks, and saved connection restore paths.
- Fixed large schema graph behavior so production-scale databases are summarized and filtered instead of forcing all nodes and row counts into a single render pass.

## v2.0.13 - 2026-05-21

### Added (v2.0.13)

- Added reproducible TOC validation assets and helper scripts under `demo/chat` to verify DOCX/PDF table-of-contents generation behavior in both enabled and disabled modes.
- Added operational documentation for local Docker image packaging/migration and bundled runtime handoff scripts for local delivery workflow.

### Changed (v2.0.13)

- Changed demo chat backend/database integration paths to finalize MaxCompute/ODPS-centric database normalization, schema/context extraction, and execution branching alongside optional ClickHouse/MongoDB compatibility.
- Changed report export pipeline internals for DOCX/PDF so heading extraction and TOC assembly behave consistently across markdown block variants.
- Changed frontend database settings dialogs/hooks to align MaxCompute-specific field semantics and provider normalization behavior with backend handling.

### Fixed (v2.0.13)

- Fixed inconsistent database-type resolution between backend service layers by synchronizing alias/canonical-type behavior.
- Fixed TOC generation edge handling for reports with sparse or mixed heading structures.

## v2.0.12 - 2026-05-21

### Added (v2.0.12)

- Added MaxCompute/ODPS as the primary database backend with comprehensive PyODPS integration: includes native ODPS client builder, schema context snapshot generation (with 300-table limit), ChartDB-compatible schema graph export, and SQL execution with full-table scan hints.
- Added Aliyun RDS/PolarDB/ADS as transparent database type aliases for seamless MySQL/PostgreSQL/SQL Server connectivity through existing SQLAlchemy endpoints.
- Added optional ClickHouse and MongoDB database support with PyODPS-style non-SQLAlchemy integration paths, including dedicated connection builders and type guards.
- Added automatic Table of Contents (TOC) generation for DOCX and PDF reports: DOCX TOC includes hierarchical indentation by heading level, PDF TOC includes color-coded heading levels (dark/medium/light blue) placed after cover page.
- Added `add_table_of_contents` parameter (default=True) to `generate_docx()` and `generate_pdf()` functions for flexible TOC control.
- Added comprehensive TABLE_OF_CONTENTS_GUIDE.md documentation covering API usage, implementation details, performance metrics, and integration points.

### Changed (v2.0.12)

- Changed database type normalization to support 30+ alias entries mapping regional/variant provider names (odps, mc, maxcompute, clickhouse, mongodb) to 8 canonical database types.
- Changed database connection form in SystemSettingsDialog and DatabaseDialog to show MaxCompute-specific field labels (Endpoint URL, Project Name, Access Key ID/Secret) with port field hidden for ODPS type.
- Changed backend database context loading to use PyODPS-native paths for MaxCompute schema enumeration instead of attempting SQLAlchemy mapping.
- Changed TOC extraction to support both `headingN` and `hN` markdown block type formats for improved compatibility across report generation pipelines.

### Fixed (v2.0.12)

- Fixed database type resolution in case_finding_service.py to align with expanded `_normalize_db_type()` logic in backend.py, ensuring Aliyun aliases and MaxCompute variants resolve consistently across the platform.
- Fixed form validation for MaxCompute connections by disabling "刷新数据库列表" button for ODPS/MaxCompute type (data-source discovery not supported on remote projection).
- Fixed TOC generation edge case where markdown blocks with no headings would skip TOC insertion gracefully instead of raising errors.

## v2.0.11 - 2026-05-19

### Added (v2.0.11)

- Added an extensible external-knowledge connector matrix in `系统设置 -> 知识库`, covering Dify resource-mode selection and discovery plus ready-to-configure templates for RagFlow, FastGPT, Flowise, Qdrant, Milvus, Weaviate, pgvector, Elasticsearch, Generic HTTP, and MCP connectors.
- Added configuration-snapshot deletion controls and API wiring so operators can remove stale saved settings directly from the login-activity/config-snapshot panel.
- Added a local CPU-oriented Docker packaging path for the real `demo/chat` web stack, including a dedicated container entrypoint that starts the backend API, workspace file server, and frontend together on Docker Desktop-friendly defaults without bundling existing local config history, SQLite records, or generated `雨途斩棘录` HTML state.

### Changed (v2.0.11)

- Changed knowledge-settings serialization and loading to treat Onyx, Dify, and all extension connectors as one normalized connector payload with shared test-status and discovery-state handling.
- Changed the chat runtime experience so streamed `Analyze`, `Code`, `Execute`, and `File` sections surface in the conversation immediately instead of waiting for a delayed smoothing pass, and removed the redundant in-chat runtime progress card.

### Fixed (v2.0.11)

- Fixed repeated `将当前数据库生成上下文` actions creating duplicate database-context files by making session database context loading idempotent for the same database fingerprint and reusing the existing generated snapshot.
- Fixed Dify and knowledge-connector settings coverage across the frontend and backend so discovery endpoints, snapshot deletion, and case-finding connector endpoints all share the same public config surface.
- Fixed legacy `datetime.utcnow()` usage in the touched backend paths by switching release/runtime timestamps to timezone-aware UTC generation.
- Fixed manual case-analysis JSON normalization so aliased or partially structured model outputs can be coerced back into the expected schema before downstream use.

## v2.0.10 - 2026-05-17

### Added (v2.0.10)

- Added a queue-driven execution pipeline for `飓风行动` tasks, including persisted stage/progress/completion metadata, task worker pickup, delivery artifact tracking, and configurable report/project save modes tied to the operator's chosen delivery directory.
- Added a richer `飓风行动` monitoring surface in the case-finding settings panel with completion-rate stats, task progress cards, batch checkbox enqueue, report-format selection, and explicit completion cleanup controls.
- Added focused regression coverage for case-finding pipeline execution so ingest, enqueue, completion, artifact export, and timestamped report naming are now validated by pytest.

### Changed (v2.0.10)

- Changed shared report export defaults so generated report filenames now use the required `YYYYMMDDHHMM + 分析主题` convention instead of generic stems when callers do not supply an explicit output filename.
- Changed case-finding output-path resolution to respect user-provided absolute delivery/report directories, allowing generated plans and deliverables to land in real operator-managed folders instead of being forced back under the workspace tree.

### Fixed (v2.0.10)

- Fixed the gap where `飓风行动` tasks could be generated but not actually progress through an internal worker lifecycle with durable completion flags, artifacts, and failure state visibility.
- Fixed report naming inconsistency across export entry points so downstream Markdown/PDF/DOCX/PPTX generation now shares one timestamp-prefixed filename policy when using default names.

## v2.0.9 - 2026-05-17

### Added (v2.0.9)

- Added role-aware model recommendations in `系统设置 -> 模型设置`: after fetching provider model names, the UI now produces a ranked recommended list for `分析模型`, `向量模型`, and `解析模型`, and each recommendation can be applied directly with one click.
- Added a new `知识产权/品牌规避` enhancement lens in `飓风行动` prompt blueprints and backend prompt synthesis so explicit IP/brand-related infringement patterns can be surfaced as a first-class investigation focus.

### Changed (v2.0.9)

- Changed model-name selection from a flat “all discovered models are equal” experience into a role-sensitive workflow that prioritizes likely chat/reasoning models for analysis, embedding families for vector retrieval, and multimodal/OCR-capable models for parsing.
- Changed case-analysis prompt goals and methods to treat explicit illegal techniques such as low-price declaration, regulatory-certificate evasion, and intellectual-property/brand disguise as priority analytical axes when they are present in the case text.
- Changed similar-enterprise guidance to prohibit exact-match thinking on goods, price, HS code, and port; prompts now explicitly require broad recall using category similarity, price bands, HS prefixes, certificate clues, brand keywords, temporal rhythm, and relationship-network features before evidence-stage narrowing.

### Fixed (v2.0.9)

- Fixed the bias where operators were previously shown only a raw provider model list, which made it too easy to choose a model family unsuitable for the current role (for example using a chat model for vectors or an embedding model for parsing).

## v2.0.8 - 2026-05-17

### Added (v2.0.8)

- Added a pre-push prompt preview dialog in `飓风行动` so operators can inspect the shared analytical backbone, active topic candidates, and the exact final handoff prompt before sending a case into the homepage analysis composer.
- Added adjustable topic-weight controls for the five enhancement lenses (`价格/税基`, `原产地/路线`, `许可证/准入`, `归类/税号`, `贸易方式/链路`), with local persistence so each operator can tune how strongly each lens influences candidate ranking.

### Changed (v2.0.8)

- Changed both remote-case and local-case handoff actions to use the same blueprint-driven prompt pipeline, ensuring preview content and the actually pushed prompt stay identical under the current weight configuration.
- Changed case ingest on both the frontend and backend to carry `prompt_theme_weights`, so generated analysis prompts, downstream hypotheses, and saved case context now reflect the operator's current topic-emphasis choices instead of a fixed keyword-only heuristic.
- Changed backend topic reinforcement from static keyword-trigger paragraphs to scored candidates with normalized weights, priority ranking, and evidence strings aligned to the frontend preview model.

### Fixed (v2.0.8)

- Fixed the mismatch risk where a case could preview one prompt shape on the client but be stored or regenerated on the backend with a different topic emphasis because weights were not previously synchronized.

## v2.0.7 - 2026-05-17

### Added (v2.0.7)

- Added an auto-growing homepage analysis composer that expands with pasted or pushed case text up to 70% of the chat pane height, while still allowing manual collapse to the bottom rail.
- Added a manual resize handle for the homepage analysis composer so operators can drag the input area taller or shorter and restore adaptive sizing on demand.

### Changed (v2.0.7)

- Changed the case handoff prompt architecture in `飓风行动` from a single generic brief into a layered structure of shared analytical backbone, common deep-dive requirements, and dynamic topic-specific reinforcement.
- Changed case-analysis prompts to preserve cross-case common requirements such as illegal-subject feature mining, behavior-pattern extraction, data-detail anomaly inspection, and logical-consistency checks, instead of switching to rigid per-topic templates.
- Changed topic enhancement in case prompts to work as optional candidate lenses (for example price/tax-base, origin/remedy, license/admission, HS classification, trade-mode paths) that can be applied or ignored based on the case evidence.

### Fixed (v2.0.7)

- Fixed the risk that topic-oriented prompts could become over-rigid and suppress the broader investigative thinking needed to uncover subject-level patterns, hidden relationships, and data-level contradiction points.

## v2.0.6 - 2026-05-17

### Added (v2.0.6)

- Added single-case and batch deduplication in `飓风行动` workbench imports, comparing newly fetched remote cases against the already-imported pool by case number (or title + publish date fallback) and skipping duplicates with an explicit user notice.
- Added a mount-time and reload-triggered effect that seeds the dedup fingerprint set from `/v1/case-finding/items` so duplicate detection survives page reloads.

### Changed (v2.0.6)

- Changed the four hero stat cards on `飓风行动` to a denser two-row layout (icon + label on row 1; large number and right-aligned qualifier baseline-aligned on row 2).
- Changed the four workflow cards (`选择案源 / 筛选查案 / 导入落地 / 核查推进`) to a single horizontal row with distinct soft pastel palettes (sky / amber / emerald / violet), each with idle / active / done variants.
- Changed the `飓风行动` workbench from a split left/right grid into a single full-width column, so the active step always occupies the entire workbench width.
- Changed the case full-text reader dialog to a 2/3-viewport size (`66vw × 66vh`) for better readability inside large dialog hosts.
- Changed the "push to next step" prompt builder to emit a short Chinese analysis directive focused on similar-entity mining (top-N ranked similar enterprises with similarity score, hit fields, and inferred reasons), hypothesis/counter-hypothesis paths, and evidence-grounded conclusions, instead of dumping the full case text.
- Changed the wording in the screening step title from `筛选看案` to `筛选查案` for consistency with the requested vocabulary.

### Fixed (v2.0.6)

- Fixed inconsistent button names by unifying `全文阅读` to `查看全文` across the remote preview and analysis local-case sections.

## v2.0.5 - 2026-05-17

### Added (v2.0.5)

- Added a standalone `飓风行动` entry on the homepage toolbar so the case-finding workbench is now launched directly beside language selection instead of being buried in system settings.

### Changed (v2.0.5)

- Changed the homepage action labels from `保存快照 / 项目中心 / 报告类型` to `保存 / 打开 / 生成`, while keeping the compact icon treatment consistent with the `语言` button.
- Changed the case-finding hero area to the new `筛案、读案、识案、破案` framing with a condensed one-line description, compact right-side metrics, and a denser two-row workflow card layout.
- Changed workflow navigation in the case-finding workbench so clicking `选择案源 / 筛选看案 / 导入落地 / 核查推进` now switches the entire content area instead of only changing emphasis.
- Changed source selection into channel-style cards for `远端案件池` and `人工录入案情`, keeping the downstream content fully separated by channel.

### Fixed (v2.0.5)

- Fixed duplicated case-finding entry points by removing the old system-settings tab and eliminating repeated `打开录入窗口` exposure inside the workbench.
- Fixed ambiguous automation controls by clarifying the relationship between the automation master switch and execution mode in the `执行策略` panel.

## v2.0.4 - 2026-05-16

### Added (v2.0.4)

- Added a reusable `customs-admin-cases-fetch` connector preset in case-finding, preconfigured for `Customs-Admin-Cases` deep-read API intake (`item_path=items`, batched pull mode, and profile-aware field normalization).
- Added connector-level query/display field hints so operators can quickly understand which fields are best for retrieval and detail rendering when wiring external case pools.
- Added a one-click handoff action in case detail view to push the selected case as the next-stage analysis text source directly into the main composer workflow.
- Added automatic connector self-healing on case-finding config load/save: missing preset connectors are now injected and persisted so historical user configs no longer hide required data sources.
- Added per-connector request-parameter controls in the case-finding panel for Customs fetches (keyword/customs/type/nature/tags/raw-text/page size), enabling operator-side pull scoping without code changes.

### Changed (v2.0.4)

- Changed remote fetch normalization to map Customs-specific fields (`case_id`, `case_type`, `case_nature`, `customs_level1/2`, `quick_tags`, `raw_text_excerpt`, `attachment_urls`) into stable case-finding payload fields (`title`, `summary`, `content`, `case_no`, `source_url`, entities).
- Changed case search to include structured payload and analysis JSON content, so category/customs/tag-oriented queries can be matched without adding new database columns.
- Changed case list/detail rendering to surface Customs-oriented context (category, customs level, quick tags, publish date, attachment count) for faster operator triage and downstream selection.
- Changed fetch runtime behavior to auto-sync remote schema contracts for `customs-admin-cases-v1`, updating connector query/display fields and request defaults from the provider schema endpoint before pulling.

### Fixed (v2.0.4)

- Fixed weak cross-project field compatibility where imported Customs cases could degrade into generic summaries without reliable case number/content mapping for downstream analysis.

## v2.0.3 - 2026-05-15

### Added (v2.0.3)

- Added cross-project case-source connector operations in the case-finding flow, including webhook push guidance for external AI assistants, configurable remote fetch settings, manual connector execution, and stored runtime status for each connector.
- Added a searchable case-reading entry under case-finding so operators can query stored cases and inspect detailed entities, source-backed field evidence, similarity candidates, generated hypotheses, generated tasks, and raw structured payloads in one view.

### Changed (v2.0.3)

- Changed manual case analysis, downstream prompts, and generated task plans to stay anchored to the currently selected business data sources and confirmed data-dictionary meanings instead of emitting generic objectives detached from available fields.
- Changed case-finding persistence so each ingested case now stores grounded analysis context, source-context constraints, similarity results, and connector metadata for later review and replay.
- Changed remote fetch connectors to support single-item or batched intake with configurable request method, auth mode, header/token fields, response item-path extraction, and background polling intervals.

### Fixed (v2.0.3)

- Fixed case-finding objective generation drifting away from connected data-source fields by restricting generated analysis directions to tables and columns actually discoverable in the selected sources.
- Fixed the lack of a stable external-project handoff contract by defining a reusable webhook payload shape with optional shared-token validation for one-by-one case pushes.

## v2.0.2 - 2026-05-14

### Added (v2.0.2)

- Added a super-admin login activity panel in system settings, including login statistics, recent activity search/sort, CSV export, and snapshot operations backed by the stored auth token.
- Added a local markdown2pdf compatibility shim plus focused PDF formatting tests so generated analysis code can keep calling legacy markdown2pdf-style APIs without crashing.

### Changed (v2.0.2)

- Changed superuser checks in auth, knowledge, Yutu, and login-management entry points to use one shared username-role resolver instead of hard-coded single-user comparisons.
- Changed frontend dev/prod rewrites to proxy /v1, /workspace, /workspace-files, /proxy, and /health through the configured backend targets, reducing localhost/path drift between local and deployed environments.
- Changed ECS deployment sync to exclude generated local state such as demo/chat/deepanalyze.db, demo/chat/yutu_zhanyilu.html, and temporary markdown2pdf validation output from release uploads.

### Fixed (v2.0.2)

- Fixed generated report/export flows that imported markdown2pdf from agent_utils by bridging them to the built-in PDF renderer instead of failing with import or runtime compatibility errors.
- Fixed PDF/report normalization so quoted guidance blocks, numbered task items, and branded footer cleanup render more consistently in exported documents.
- Fixed analysis runtime sidebar stage labeling so completed runs now surface the final answer stage instead of leaving stale intermediate stages visible.
- Fixed ECS release verification and HTTPS ingress so workspace-files and /proxy are checked through the backend route, and remote provider payload normalization now preserves valid selected_id values.

## v2.0.1 - 2026-05-14

### Added (v2.0.1)

- Added XLSX as a first-class report export type across the chat export pipeline and frontend report-type picker, with server-side Excel generation and generated-file download support.
- Added optional MongoDB-backed manual-case document archival for case-finding intake, with Docker Compose provisioning and runtime environment variables for the document store.

### Changed (v2.0.1)

- Changed case-finding manual intake so ingest requests carry the full structured analysis result plus the currently selected business database sources, allowing downstream tasks to stay anchored to the operator's active data source context.
- Changed manual case analysis prompt generation after ingest to focus on enterprise-level document extraction, feature computation, and Top-N similar enterprise screening instead of long generic text summaries.
- Changed case-finding task and hypothesis generation to produce enterprise-document comparison objectives, prioritized similarity candidates, and more execution-oriented task plans for enterprises and customs declaration data.

### Fixed (v2.0.1)

- Fixed configuration snapshot saves failing with a server-side NameError by replacing the undefined timestamp helper in the snapshot persistence path.
- Fixed manual case ingest so document-store unavailability or missing external business database connections no longer break the primary intake flow; the case is still stored and task prompts are still generated with graceful fallback status.

## v2.0.0 - 2026-05-13

### Added (v2.0.0)

- Added a three-role model configuration flow in demo/chat system settings so analysis, vector, and parsing models can be configured, tested, and persisted independently.
- Added configuration snapshot save/load support beside login management, allowing operators to preserve and restore the current system configuration set.
- Added manual case-text intake under the case-finding settings page, including structured case-element extraction, feature-summary generation, and one-click task prompt handoff into the chat input area.

### Changed (v2.0.0)

- Changed manual case analysis prompt generation to produce a shorter, task-oriented prefill that keeps the downstream chat composer usable instead of flooding the input area with long source excerpts.
- Changed the chat composer to cap auto-filled manual-analysis content height and use internal scrolling so the send action remains visible when generated tasks are still moderately long.
- Changed case-finding manual analysis requests to carry role-specific model providers from the frontend, keeping the backend aligned with the operator's current three-role model setup.

### Fixed (v2.0.0)

- Fixed model connectivity tests so vector providers use embeddings checks while parsing and analysis providers use chat-completion checks, restoring valid health verification for independently configured role models.
- Fixed manual case analysis failures when the configured vector model is embedding-only by automatically falling back through parsing and analysis roles instead of forcing chat parsing through the vector endpoint.
- Fixed intermittent repeat manual-case parsing failures by hardening the backend role-resolution chain to retry request-scoped and saved role providers, then perform a saved-only retry pass for transient upstream model errors before returning a failure.

## v1.1.37 - 2026-05-11

### Changed (v1.1.37)

- Changed the ECS 8420 ingress so `/workspace-files/` now proxies through the FastAPI backend instead of relying on the separate legacy file-port side server, removing the public dependency on whichever internal file port happened to be selected during release.
- Changed the ECS 8420 ingress to forward the root-level `/proxy` endpoint to FastAPI as well, keeping text-file previews on the same public backend base that the frontend already uses in production.
- Changed ECS release verification to probe the backend workspace-files route before declaring a release healthy, so broken file preview/download ingress no longer slips through a deploy that otherwise passes `/health` and frontend checks.

### Fixed (v1.1.37)

- Fixed ECS workspace file preview and download failures that returned `502 Bad Gateway` when the background `http.server` thread never bound the remapped file port, leaving nginx with a dead upstream for generated Markdown, PDF, image, and text artifacts.

## v1.1.36 - 2026-05-10

### Changed (v1.1.36)

- Changed ECS deployment pacing to insert an initial quiet period before the first release-status probe, reduce steady-state SSH polling frequency, and back off for longer after connectivity loss so fragile hosts are not hammered during restart or recovery windows.
- Changed deployment wrappers to collapse repeated remote `deploy.env` reads into a single SSH query and removed redundant SSH prewarm work from the HTTPS wrapper, further reducing connection churn during one deploy run.

### Fixed (v1.1.36)

- Fixed SSH and rsync retry wrappers that could log a misleading `exit 0` on failed attempts because they captured the shell `if` compound status instead of the underlying command exit code.

## v1.1.35 - 2026-05-10

### Changed (v1.1.35)

- Changed marketplace tool runtime request normalization to accept the InfiniSynapse online-style nested `params` payload and common aliases like `output`, `input_path`, and `source_path`, so local tool execution matches the online tool contract instead of relying on flattened ad hoc fields.
- Changed report markdown finalization to rewrite slug-style English report headings into Chinese business titles, remove inherited `报告生成时间` / `分析工具` tail lines, and append the new branded closing lines in a consistent order before export.
- Changed PDF rendering to normalize cover generation dates to Chinese date format, drop stale footer text from source Markdown before layout, and append the branded two-line closing block while preserving the report-cover logo draw path.
- Changed ECS deployment scripts to prewarm and reuse a shared SSH control connection with retry/keepalive wrappers, reducing repeated banner-exchange handshakes that can trigger ECS `sshd MaxStartups` failures during VS Code-driven deploys.

### Fixed (v1.1.35)

- Fixed marketplace `markdown2pdf` failures such as `[Marketplace Error]: markdown2pdf requires markdown/content or path` when the caller supplied online-style nested `params` or passed Markdown file paths through `input` / `path` instead of already-flattened local arguments.
- Fixed report cover-note summaries that could leak runtime recovery prompts like empty-response continuation instructions instead of restating the user's actual analytical objective.
- Fixed PDF/report titles that could fall back to English slug names like `report_gd_gx_import_analysis` when the source file stem was used as the export title.
- Fixed generated report endings that still carried the old `分析工具：DeepAnalyze 海关风险分析系统` line instead of the requested `海关分析系统：观雨听风知天下` plus Chinese generation date footer.
- Fixed direct built-in PDF exports and marketplace markdown-to-PDF conversions so the uploaded report cover logo is consistently rendered through the normal export path.

## v1.1.34 - 2026-05-10

### Changed (v1.1.34)

- Changed demo/chat workspace file URL generation to prefer the deployed public file base URL when present, so ECS file-port remapping no longer leaks localhost links into generated context/report artifacts.
- Changed frontend workspace preview and download handling to normalize legacy localhost file URLs, public `/workspace-files` URLs, and missing `generated/` segments through one shared resolver before opening, proxying, or downloading files.

### Fixed (v1.1.34)

- Fixed ECS database-context Markdown preview/download failures where generated files could point to `http://localhost:<remapped-port>/...` and become unreachable from the browser after file-port remapping.
- Fixed related workspace file entry points including right-click download, inline related-file previews, and Markdown embedded links/images so they follow the configured public file base instead of historical local file-service addresses.

## v1.1.33 - 2026-05-10

### Added (v1.1.33)

- Added SQL dialect normalization layer in `execute_sql_for_analysis()` that expands SELECT aliases to raw expressions in GROUP BY clauses, enabling cross-database compatibility between PostgreSQL and MySQL without rewriting user queries.
- Added markdown2pdf runtime shim integrated into code execution environment so markdown-to-PDF conversions via subprocess calls fallback gracefully to the built-in ReportLab renderer instead of failing on external tool unavailability.
- Added report cover logo positioning with automatic aspect-ratio preservation; logo now renders in the upper-right corner at 1/6 of document width for branded封面 without breaking layout constraints.

### Changed (v1.1.33)

- Changed default report titles from English "Analysis Report" to Chinese "分析报告" across all export functions (PDF, DOCX, PPTX) to match system localization strategy.
- Changed report filename inference logic to derive title from Markdown H1 headers and user-provided goals, falling back to Chinese defaults instead of generic "Auto_Report_*" or English patterns.
- Changed system prompts to include explicit hard constraints requiring graph/chart generation in analysis outputs, preventing text-only reports and ensuring visual evidence support in findings.
- Changed report cover metadata formatting to preserve explicit line breaks in objective descriptions and task lists instead of collapsing into single paragraphs, improving cover page readability.
- Changed marketplace runtime dispatch to prioritize workspace-local Python utilities before external CLI tools, reducing deployment-environment dependencies and improving cross-platform reliability.

### Fixed (v1.1.33)

- Fixed PostgreSQL "column must appear in the GROUP BY clause or be used in an aggregate function" errors by normalizing GROUP BY aliases to their underlying SELECT expressions before database execution.
- Fixed markdown2pdf command-not-found failures that previously crashed PDF export pipelines by wiring subprocess calls to workspace-integrated fallback renderer.
- Fixed Chinese text collapsing and report filename encoding issues by normalizing title extraction and Unicode path handling in export functions.

## v1.1.32 - 2026-05-10

### Added (v1.1.32)

- Added explicit Ollama local and Ollama cloud provider presets in demo/chat system settings so operators can distinguish workstation and ECS/cloud model routes directly from the provider list.
- Added a dedicated "上下文" output category in the left workspace panel for generated database context snapshots and data-knowledge exploration documents.

### Changed (v1.1.32)

- Changed database knowledge refresh so connected-database context generation now persists full table, field, comment, and relationship knowledge as reusable session/context documents instead of stopping at a shallow schema summary.
- Changed the report export pipeline to prefer the validated formal Markdown report when regenerating downstream PDF output, keeping the exported report aligned with the best generated analysis body.
- Changed marketplace-backed Markdown/PDF export handling to route supported format-conversion tools through the built-in report export path instead of depending on ad hoc runtime PDF stacks.
- Changed ECS release defaults to enforce a cloud model gateway, avoid shipping local weight artifacts, and purge stale local model directories on the server during release.
- Changed demo/chat report Markdown normalization so the metadata header lines for report generation time, data source, analysis time range, and analysis object now preserve explicit line breaks instead of collapsing into one paragraph in the UI preview.
- Changed the left workspace output category controls from the previous 2x2 card layout into a compact single-row tab strip and added a dedicated "上下文" category for context-oriented artifacts.
- Changed workspace generated-file categorization so database context snapshots and Data Exploration SKILL documents are routed into the new context category instead of mixing with generic reports.

### Fixed (v1.1.32)

- Fixed temporary generated Python execution scripts that could fail with split-string literal syntax errors by adding pre-execution syntax checking and targeted repair before runtime execution.
- Fixed report export/runtime failures for marketplace markdown-to-PDF style tools by wiring them to the platform's stable internal report renderer.
- Fixed the report first-section display readability regression where single-line Markdown metadata blocks were rendered as one fused paragraph.

## v1.1.31 - 2026-05-09

### Added (v1.1.31)

- Added a runtime SQL-first guard for connected database sessions so the first executable database access must be a read-only SQL block that materializes compact results before Python/R analysis.
- Added `tabulate` to project dependency manifests so DataFrame Markdown/table output can be treated as a pre-provisioned reporting dependency instead of an ad hoc install during analysis.

### Changed (v1.1.31)

- Changed PDF and DOCX report image resolution to search relative to both the report output directory and the session root, preventing `generated/generated/...` path duplication and improving chart insertion robustness.
- Changed PDF Markdown table rendering to wrap cell text with ReportLab paragraphs, repeat header rows, and keep long Chinese table content inside page bounds.
- Changed the report cover note builder to summarize the user objective, selected data source, TaskTree selections, and 风调雨顺 additions in the requested first-page structure.
- Changed Python plotting bootstrap injection to register only verified project fonts instead of scanning system font directories on every code block.
- Changed the main UI step navigator to recognize streaming/incomplete analysis tags immediately, auto-follow the current step, mark completed steps green, and mark the current running step red.
- Changed the rain status badge to use a narrower rain graphic and larger label text, and moved the expanded left-panel collapse button to the right of the workspace clear button.

### Fixed (v1.1.31)

- Fixed final report extraction so the service completion line “分析完成，最终报告已生成。” is stripped from exported report body content.

## v1.1.30 - 2026-05-09

### Added (v1.1.30)

- Added a System Settings “以案找案” page for external case-source intake, local case storage, hypothesis generation, task queue visibility, output configuration, and manual push simulation.
- Added demo/chat case-finding APIs under `/v1/case-finding/*` with local SQLite persistence for case items, generated hypotheses, queued analysis tasks, and generated Markdown task plans.

### Changed (v1.1.30)

- Changed the analysis-history detail header so the selected `session_*` name sits beside the “详细信息” status header instead of consuming a separate content row.
- Changed analysis-history run metadata chips into a compact truncating grid so mode, strategy, model, data source, report type, language, and provider fit into one or two rows.
- Confirmed the `docs/` Markdown diagnostics are clean after batch normalization review.

### Fixed (v1.1.30)

- Fixed analysis-history detail overflow pressure by reducing header height and making the summary block scrollable, leaving more vertical room for the event detail list.

## v1.1.29 - 2026-05-09

### Added (v1.1.29)

- Added an independent installable skill, `Customs-risk-analysis-skill`, with a dedicated main module at `API/local_skills/customs_risk_analysis_skill.py` that consolidates customs risk analysis methods for pricing anomalies, HS classification checks, regulatory certificate compliance, penetrative relationship analysis, and evidence-chain delivery.
- Added automatic default install seeding for `customs-risk-analysis-skill` in the marketplace service so local environments boot with this core domain skill already available.
- Added a local marketplace external executor bridge endpoint at `/v1/marketplace/external-executor/dispatch` to provide a deterministic default HTTP executor target for external-reference skills.
- Added a top-level `VERSION` file pinned to `1.1.29` for release tracking and deployment scripting.

### Changed (v1.1.29)

- Changed marketplace bootstrap behavior to backfill `external_executor` defaults for installed `builtin:external_skill_reference` skills when missing, so integrations can move from metadata-only toward runnable status without manual per-skill edits.
- Changed demo/chat skill market catalog and integration specs to include and surface `customs-risk-analysis-skill` as a ready, platform-loadable capability.
- Changed API version constants to `1.1.29` (`API/config.py`, `API/__init__.py`) to match this release cut.

## v1.1.28 - 2026-05-09

### Added (v1.1.28)

- Added a live “青雨入卷 / 观雨正循迹推演” run-state badge in the main header so active analysis sessions surface immediate runtime feedback without opening the history drawer.

### Changed (v1.1.28)

- Changed the demo/chat report-generation prompts and fallback report assembler to prefer dynamic, evidence-backed, non-template professional reports with explicit reasoning, assumptions, chart placement, and conclusion boundaries.
- Changed the analysis-history settings page into a denser operator layout with inline tracking toggles, session-focused detail panes, and scrollable grouped event views instead of a long flat settings-and-events stack.
- Changed the in-app product handbook sidebar to use grouped section headings and to switch into the two-column navigation layout earlier on common-width windows.
- Changed ECS release defaults to publish the demo/chat frontend and backend in CPU-only remote-API mode, including matching build-time and runtime provider defaults for the deployed site.

### Fixed (v1.1.28)

- Fixed knowledge-card and data-profile entry gating so they stay disabled until operators either validate a database connection or provide uploaded knowledge or data artifacts.
- Fixed the data-profile generation path to stop building database fallback payloads when the current database configuration has not actually passed connectivity validation.

## v1.1.27 - 2026-05-09

### Added (v1.1.27)

- Added a page-sized “智能体介绍” product atlas dialog that now opens with the same page-like footprint as System Settings and includes a navigable table of contents, per-section page numbers, visual workflow diagrams, capability maps, usage guidance, deployment notes, and operational cautions.

### Changed (v1.1.27)

- Changed the in-app agent introduction from a short role summary into a comprehensive product handbook covering current DeepAnalyze features, strengths, workspace structure, recommended usage path, and validated local/ECS deployment practices.

## v1.1.26 - 2026-05-09

### Added (v1.1.26)

- Added a root `AGENTS.md` with project-wide ECS deployment guidance so future models default to the validated `demo/chat` deployment target, required verification gates, and known ingress pitfalls.

### Changed (v1.1.26)

- Changed `docs/ECS_DEPLOYMENT_GUIDE.md` to document the actual detached ECS release flow, long-running `pending` diagnosis, root-path `404` nginx recovery, and a compact future-model deployment checklist.

## v1.1.25 - 2026-05-09

### Changed (v1.1.25)

- Changed ECS deployment SSH handling to reuse multiplexed control connections, extend the detached release polling window, and report poll-time SSH dropouts explicitly instead of treating them as endless pending states.
- Changed the detached ECS release flow to seed frontend dependencies from the largest prior release cache with a matching `package-lock.json`, reducing repeated full `npm ci` work on the server.

### Fixed (v1.1.25)

- Fixed detached ECS release status tracking so successful and failed runs always write a final state instead of leaving the status file stuck at `running`.
- Fixed the ECS frontend systemd unit to launch Next.js with absolute `node` and `next` paths, avoiding PATH-dependent `status=127` startup failures.
- Fixed the live 8420 ingress cutover by reapplying the full nginx route split so `/` serves the frontend login page while `/health`, `/api`, `/v1`, and `/workspace-files` continue routing to the correct backend services.

## v1.1.24 - 2026-05-08

### Changed (v1.1.24)

- Changed demo/chat Execute rendering so marketplace-backed tool and skill runs now surface a visible "工具/技能调用记录" summary in the chat area, including tool or skill id, action or run metadata, and generated outputs or artifacts.
- Changed the system settings database tab to match the new SQL preview workflow, exposing "预览结果样本" before execution and renaming the final action to "推送为分析数据源".

### Fixed (v1.1.24)

- Fixed the demo/chat SQL preview API to call the correct shared read-only SQL validator, restoring bounded result previews for `/api/db/execute`.
- Fixed report-export dependency drift by removing the conflicting `fpdf2` pin and aligning the shared install helper with the validated `fpdf2` and `weasyprint` versions used on ECS.
- Fixed the HTTPS 8420 nginx updater so it no longer injects duplicate `ssl_protocols` directives and now cleans stale duplicate TLS lines from the existing DeepAnalyze ingress block before reload.

## v1.1.23 - 2026-05-08

### Changed (v1.1.23)

- Changed marketplace download, documentation, and homepage links to resolve against the moongou fork instead of the upstream repository, and exposed override environment variables for the marketplace repo URL and branch.
- Changed project-facing documentation, clone commands, badges, and GitHub references so user-visible repository links now point to moongou/DeepAnalyze.
- Changed CPU-only startup defaults to use a remote API preset instead of a local model preset, making the first-run experience consistent with the local-model restrictions in CPU mode.
- Changed the demo/chat greeting flow to use one unified welcome-message generator across initial load, clear chat, and new-session entry points.
- Changed ECS deployment guidance to cover HTTPS 8420 recovery, certificate-path overrides, and the combined deploy-plus-HTTPS workflow.

### Fixed (v1.1.23)

- Fixed demo/chat startup regression caused by a missing JSON loader helper in the local backend initialization path.
- Fixed pre-login knowledge-base, Yutu, and workspace background requests so the login screen no longer emits unnecessary destructive error noise before a user signs in.
- Fixed database SQL execution wiring in demo/chat so operators can preview bounded result samples before pushing a query result set as an analysis data source.
- Fixed report-export dependency drift by installing `fpdf2`, `weasyprint`, and required OS packages through a shared deployment helper used both locally and on ECS.
- Fixed ECS HTTPS remediation robustness by validating certificate paths, enforcing TLSv1.2/TLSv1.3, and failing fast when port 8420 is still owned by a non-nginx process.

## v1.1.22 - 2026-05-07

### Added (v1.1.22)

- Added a third local startup hardware option, ONLY CPU, to the root startup flow so operators can boot demo/chat without enabling any local MLX or vLLM model process.
- Added ECS service-management coverage for `start` and `health` commands in `scripts/ecs_service.sh`, plus matching deployment output guidance.
- Added deployment and operations documentation: `docs/ECS_DEPLOYMENT_GUIDE.md`, `docs/LOCAL_SERVICE_MANAGEMENT.md`, and `docs/v1_1_22_FEATURES.md`.

### Changed (v1.1.22)

- Changed frontend startup behavior so CPU-only mode blocks local model usage, filters local presets out of system settings, and requires a valid remote model configuration before analysis can start.
- Changed the login dialog data source to show only the most recent five known users while keeping the existing login UI structure unchanged.
- Changed the authenticated user listing backend to return the latest five users in recency order and to remain available before login so the login dialog can populate reliably.

### Fixed (v1.1.22)

- Fixed the missing CPU-only startup path after prior UI/script rollbacks by wiring CPU mode back through the startup scripts and the frontend model gate.
- Fixed ECS recovery documentation drift by aligning operational commands with the actual local SSH wrapper scripts.

## v1.1.20 - 2026-05-07

### Added (v1.1.20)

- Added a populated Tool Market and Skill Market entry under demo/chat system settings, mirroring the InfiniSynapse tool-market structure instead of leaving the page as an empty shell.
- Added marketplace ingestion from the repository skill registry so demo/chat now surfaces built-in and community skills already present in `API/workspace/_skill_marketplace.json`.

### Changed (v1.1.20)

- Changed marketplace link generation from a single fallback URL to item-level links, so each tool or skill now exposes a concrete per-item target instead of pointing every card to the same generic page.
- Changed custom skill registration defaults so download, documentation, and homepage fields start blank and blank values remain blank after saving.

### Fixed (v1.1.20)

- Fixed the new marketplace page behaving like a placeholder architecture by wiring it to real tool entries, real skill entries, and stable installed-state grouping.

## v1.1.19 - 2026-05-07

### Fixed (v1.1.19)

- Fixed the landing-page report type and analysis language selectors so they open reliably by normalizing shared Radix trigger refs in the frontend dialog and button primitives.
- Fixed exported report bodies leaking fallback execution boilerplate, and now suppress server-side fallback wording from the final正文 output.
- Fixed the left workspace panel browsing experience by keeping vertical scrolling available while removing the frontend exposure of the internal converted directory.

### Changed (v1.1.19)

- Added csv, xlsx, and json data-dictionary import support across the settings dialog, frontend config routing, and backend data-dictionary import API.
- Reworked report writing and PDF export into a more formal Chinese government-document style structure, including "观雨出口 智能分析报告" branding, structured sections, and cleaner page headers and footers.
- Replaced the file tree below the upload area with four category cards for reports, charts, data results, and other materials, each opening a dedicated preview/download file list.

## v1.1.18 - 2026-05-06

### Changed (v1.1.18)

- Reworked the data-dictionary workflow from popup confirmation to asynchronous knowledge-base understanding. Analysis no longer stops to ask users to confirm field semantics mid-run.
- Updated the settings-page data-dictionary module into an AI-understanding knowledge base with data source, table, field, code explanation, and editable AI-understanding definitions.
- Frontend now stores AI-generated data-dictionary understanding directly into the local knowledge base and routes users to Settings > Data Dictionary for review and editing.
- Backend prompt assembly now instructs the model to use knowledge-base data-dictionary understanding as semantic ground truth and explicitly forbids interrupting analysis for DataDictionary confirmation.

## v1.1.17 - 2026-05-06

### Fixed (v1.1.17)

- Fixed critical data source consistency issue where users who did not select any database sources were still implicitly analyzed against a single configured database due to automatic fallback logic. Now both frontend and backend strictly honor user's explicit source selection without fallback.
- Fixed frontend data source file filtering to exclude hidden system metadata files (`.encoding_map.json`, `.venv/`, etc.) and only count genuine data files (CSV, TSV, JSON, JSONL, XLSX, Parquet, etc.) in left-panel source count display.
- Fixed frontend data source display area layout to match input box height (min-h-120px) for consistent visual alignment.

### Changed (v1.1.17)

- Removed unnecessary hint text "发送分析前请先确认数据库或文件数据源，避免分析过程无法落地。" from data source panel as it was redundant with UI constraints.
- Frontend data source selection now correctly prevents single-database implicit explicitness flag, ensuring `source_selection_explicit` is only set by explicit user confirmation.
- Backend database context injection and SQL-first prompt generation now only activate when user has explicitly selected at least one database source, not when merely configured without selection.

## v1.1.16 - 2026-05-06

### Added (v1.1.16)

- Added layered analysis-history presentation in demo/chat so recent runs can be inspected as grouped stage/round event clusters instead of a flat event wall.
- Added compatibility support in `demo/chat/agent_utils.py` for structured report-export calls using `report_content`, `output_filename`, and `output_dir`, while preserving the legacy Markdown export signatures.

### Changed (v1.1.16)

- Changed the runtime analysis sidebar to emphasize grouped process flow and live stage progression for the current session.
- Changed local MLX startup defaults in `start.sh` and `demo/chat/start.sh` to prefer the FP16 model directory when available.

### Fixed (v1.1.16)

- Fixed OpenAI-compatible follow-up rounds that could return repeated empty completions after code or SQL execution by normalizing internal `execute` history into user-facing continuation prompts before the next LLM request.
- Fixed generated artifact tracking so workspace helper symlinks such as `.lib/libRblas.dylib` no longer resolve into false downloadable outputs like `libR.dylib`.
- Fixed report-export TypeErrors during autonomous analysis when the model invoked `generate_report_pdf` with structured payload arguments instead of the legacy positional Markdown signature.

## v1.1.15 - 2026-05-05

### Added (v1.1.15)

- Added `scripts/ecs_enable_https_8420.sh` to automatically enable and maintain HTTPS ingress on `https://rainforgrain.top:8420`, proxying to the current effective DeepAnalyze API port on ECS.
- Added `scripts/deploy_ecs_with_https.sh` as a one-command wrapper that performs deployment and then runs HTTPS 8420 upgrade in sequence.

### Changed (v1.1.15)

- HTTPS upgrader now supports idempotent updates: it reuses marker blocks in nginx config, updates `proxy_pass` target when effective API port changes, and ensures `8420/tcp` firewall allowance.
- When `frps` still occupies 8420, upgrader stops/disables it before reloading nginx to guarantee TLS endpoint takeover.

## v1.1.14 - 2026-05-05

### Added (v1.1.14)

- Added ECS deployment automation scripts for one-command release from local workspace to remote host: `scripts/deploy_ecs.sh`, `scripts/ecs_service.sh`, and `scripts/deploy.ecs.env.example`.
- Added remote release flow with systemd service management (`deepanalyze-api`), shared virtual environment reuse, dependency installation, and post-deploy health check.
- Added deployment hardening for Linux servers by filtering platform-incompatible dependencies (`mlx*`, `rpy2*`) and ensuring auth runtime dependencies (`PyJWT`, `bcrypt`) are installed.

### Changed (v1.1.14)

- Deployment now supports automatic port conflict fallback when requested ports are occupied on ECS, and reports effective runtime API/file ports.
- Default remote deployment profile keeps the requested project port at `8420` while safely remapping internal bind ports when host conflicts exist.

## v1.1.13 - 2026-05-05

### Fixed (v1.1.13)

- Fixed "报告类型" and "语言" 选择器按钮在溢出受限的 Header 中被裁剪无法展开的问题，将原生绝对定位下拉菜单替换为基于 Radix UI Portal 的 Popover 组件。
- Fixed 三栏布局在分析发送后因高度未约束导致面板扩张崩坏的问题，为 ResizablePanelGroup 添加 `h-full min-h-0` 约束并移除 Header 的 `overflow-hidden`。
- Fixed 数据探查报告重复生成问题：前端检测工作区已有 `Data_Exploration_SKILL_*.md` 文件时提示复用；后端扫描 `generated/` 目录，已存在时以 `skipped: true` 提前返回。
- Fixed DatabaseRelationshipDialog 刷新按钮居中对齐。

### Changed (v1.1.13)

- `demo/chat/start.sh` 启动时自动清理前端 `.next` 缓存以防止构建产物损坏导致的服务启动失败，可通过环境变量 `DEEPANALYZE_FRONTEND_CLEAN_CACHE=0` 关闭。

## v1.1.12 - 2026-05-05

### Added (v1.1.12)

- Added a read-only database schema inspection endpoint at `/v1/database/schema`, returning table, column, primary-key, and foreign-key metadata for SQL-first planning without requiring users to hand-author schema context.
- Added `/v1/admin/cleanup-status` so operators can inspect periodic/manual thread cleanup health, last run time, error state, run count, and cleanup configuration.
- Added a shared API SQL safety module for single-statement read-only validation so database SQL generation and execution share the same policy boundary.

### Changed (v1.1.12)

- Refactored API database connection handling through shared engine construction while preserving driver-aware timeouts and special-character-safe SQLAlchemy URLs.

## v1.1.11 - 2026-05-05

### Fixed (v1.1.11)

- Fixed the API database SQL generation endpoint by using the model gateway synchronous client API instead of a missing client method.

### Changed (v1.1.11)

- Hardened the API database execution endpoint with single-statement read-only SQL validation, bounded result fetching, driver-aware connection timeouts, and SQLAlchemy URL construction for credentials containing special characters.
- Changed model gateway registry persistence to write through a temporary file and atomically replace the registry JSON, reducing partial-write risk during provider/model updates.
- Added periodic expired-thread cleanup on API server startup so temporary threads and workspaces are reclaimed without relying only on manual admin cleanup.

## v1.1.10 - 2026-05-05

### Added (v1.1.10)

- Added a SQL-first execution path for demo/chat analysis so connected database tasks can start with read-only SQL extraction before Python/R deep analysis.
- Added a safe SQL runner that accepts `<Code>```sql ...```</Code>` blocks, restricts execution to single-statement read-only queries, materializes returned rows to `workspace/generated/`, and records SQL execution events in analysis history.
- Added an R runner path for `<Code>```r ...```</Code>` blocks via `Rscript`, enabling statistical analysis steps alongside Python and SQL when the local R runtime is available.
- Added runtime analysis sidebar labels and stall thresholds for SQL取数 and R分析 stages.

### Changed (v1.1.10)

- Changed the agent runtime prompt to explicitly advertise Python/SQL/R executable blocks and require SQL-first extraction plans for non-trivial connected-database analysis tasks.

## v1.1.9 - 2026-05-05

### Added (v1.1.9)

- Added detailed per-session analysis history recording for demo/chat, including prompt assembly, round starts, LLM request/stream progress, code execution, report fallback, and final completion status, with persistent run/event storage for postmortem diagnosis.
- Added a new analysis history entry in system settings so users can configure logging granularity, browse recent analysis runs, and inspect step-by-step event details for robustness, performance, quality, and reasoning review.
- Added a runtime analysis-process sidebar in the main chat workspace so the current run's step events are visible during execution instead of only after opening system settings, with per-stage timing ranking plus stage-specific stall rules for LLM, code execution, database context loading, report assembly, and prompt preparation.

### Changed (v1.1.9)

- Changed the database relationship visualization entry name from “表关系可视化” to “数据脉络”.
- Changed the 数据脉络 entry from the system settings database tab to the main workspace action row, pairing it horizontally with “沉淀数据探查”.
- Changed the 数据脉络 window to a page-like workspace matching the system settings pane width, with draggable table cards and multiple layout modes (relationship-first, schema-grouped, grid) for easier relationship observation.
- Changed the main workspace data entry area into a unified ingress panel with differentiated “沉淀数据探查” and “展示数据脉络” actions, stronger hover/press feedback, and a redesigned upload drop zone.

## v1.1.8 - 2026-05-04

### Added (v1.1.8)

- Added a ChartDB-inspired database schema relationship visualization flow, including backend table/field/foreign-key graph extraction and a frontend topology dialog for browsing tables, columns, primary keys, row counts, and join paths.
- Added a data exploration report action above the workspace upload area that profiles selected database sources and uploaded workspace files, then generates an independent `Data_Exploration_SKILL_*.md` document for follow-up analysis.

### Changed (v1.1.8)

- Changed the workspace upload area layout to reserve a dedicated technology-styled data exploration action zone above the root upload drop target.

## v1.1.7 - 2026-05-04

### Added (v1.1.7)

- Added saved database connection management in the system settings database tab, including grouped display by database type, apply-to-current-form actions, per-source analysis toggles, and delete confirmation.
- Added per-user persistence for expanded/collapsed database connection groups so each user keeps their preferred settings layout across refreshes.

### Changed (v1.1.7)

- Changed saved database connection IDs and labels to include the database username for non-SQLite sources, allowing multiple accounts on the same database instance to coexist without overwriting one another.
- Changed the root startup banner to use the “观雨” visual identity and centered “AI-powered Customs Risk Analysis Expert” subtitle across startup modes.

### Fixed (v1.1.7)

- Fixed first-login data source confirmation by passing the confirmed database source IDs directly into the outgoing chat request instead of relying on immediately updated React state.
- Fixed saved database connection deletion state so selected analysis sources and persisted UI selection are cleaned up after removal.

## v1.1.6 - 2026-05-04

### Added (v1.1.6)

- Added compact layered system-prompt assembly with explicit budget controls for prompt modules and user data sections.
- Added user-level database knowledge base persistence (`database_knowledge_base.json`) for imported table/column snapshots.
- Added query-aware database knowledge retrieval context (top relevant tables/columns) instead of injecting full snapshots into each round.
- Added DB context-load response metadata `knowledge_summary` and `loaded_at` for frontend status display.
- Added database settings UI display for knowledge summary and latest knowledge-base update time.

### Changed (v1.1.6)

- Changed chat prompt construction to use compact core rules + selective modules (`strategy`, `mode`, `language`, `report`, `DB source`) with size trimming.
- Changed session database context usage from full inline payloads to summary + retrieval snippets to reduce token pressure.
- Changed frontend `useDatabase` state flow to persist and expose knowledge summary/update timestamp after context import.
- Changed repository hygiene by ignoring local `.hintrc` workspace hints to avoid non-runtime config noise in git status.

### Fixed (v1.1.6)

- Fixed context-length instability risk by capping system prompt and `# Data` payload size before model requests.
- Fixed DB knowledge timeline visibility gap in settings by surfacing last update time from backend.
- Fixed a backend identifier quoting syntax issue to keep Python compile checks passing after prompt refactor.

## v1.1.5 - 2026-05-03

### Added (v1.1.5)

- Added a new language selector button next to the report-type control in the main frontend header, with options for `中文（简体）` and `English`.
- Added end-to-end `analysis_language` request propagation from frontend to backend for both chat analysis (`/chat/completions`) and report export (`/export/report`).
- Added backend language normalization and high-priority language-control prompt injection to enforce user-selected language across analysis reasoning, interactive task guidance, and report narrative output.

### Changed (v1.1.5)

- Changed interactive TaskTree selection dialog copy to support localized UI text based on selected analysis language.
- Changed interactive-mode task confirmation message payload to match selected language before continuing analysis.
- Changed export report defaults to be language-aware (`Report`/`报告`) and to include `analysis_language` in export response metadata.

### Fixed (v1.1.5)

- Fixed language inconsistency risk where report type and interaction flow could not explicitly constrain analysis/report language when users expected English output.

## v1.1.4 - 2026-05-03

### Added (v1.1.4)

- Added configurable built-in superuser credentials via `DEEPANALYZE_SUPERUSER_USERNAME`, `DEEPANALYZE_SUPERUSER_PASSWORD`, and `DEEPANALYZE_SUPERUSER_PASSWORD_HASH`.
- Added model-provider selection persistence with `selected_id` across backend config APIs and frontend local storage.

### Changed (v1.1.4)

- Changed superuser authorization checks to use unified helper logic instead of hardcoded username comparisons across Yutu governance endpoints.
- Changed frontend model-provider management to maintain a provider library, preserve selected provider ordering, and support robust fallback normalization.
- Changed root startup script UX with backend profile banner, safer warning confirmations, richer GPU runtime detection output, and `--backend=<value>` argument compatibility.

### Fixed (v1.1.4)

- Fixed superuser login flow to require password verification instead of unconditional bypass for the built-in account.
- Fixed SQL generation request payload construction in DB UI to reuse normalized payload fields and prevent invalid requests.

## v1.1.3 - 2026-05-03

### Added (v1.1.3)

- Added local model server autostart for demo chat when default endpoint points to localhost, including readiness checks and startup timeout controls.
- Added model lifecycle cleanup for demo chat stop flow, including model PID tracking and model-port release.

### Changed (v1.1.3)

- Changed MLX startup profile to use absolute local model directory as request model name to avoid remote repository fallback on OpenAI-compatible calls.
- Changed backend model-provider normalization to auto-resolve local MLX model aliases (e.g. `DeepAnalyze-8B-MLX-4bit`) to repository-local absolute paths.
- Changed demo chat stop script to run from its own directory for reliable PID/log path resolution regardless of caller working directory.

### Fixed (v1.1.3)

- Fixed startup-time analysis failure path that previously returned 502/404 due to missing model process or mismatched MLX model identifiers.

## v1.1.2 - 2026-05-03

### Added (v1.1.2)

- Added methodology enforcement layer for demo chat agent to integrate CRISP-DM, iterative validation loops, quality controls, and business-value-oriented delivery.
- Added API-side methodology enforcement prompt to guarantee full-flow guardrails even when custom system messages are supplied.

### Changed (v1.1.2)

- Changed system-prompt assembly so methodology constraints are appended as an enhancement layer instead of replacing existing agent rules.
- Changed message preparation in API utilities to auto-inject methodology guardrails when absent.

### Documentation (v1.1.2)

- Updated changelog with methodology-first execution hardening for analyst behavior consistency.

## v1.1.1 - 2026-05-03

### Added (v1.1.1)

- Added unified startup backend selection for MLX (Apple Silicon) and GPU profiles at project entrypoint.
- Added startup-time profile propagation for default provider/model settings across backend and frontend.
- Added lightweight retry with short backoff for transient OpenAI-compatible chat completion failures.

### Changed (v1.1.1)

- Changed demo chat default model provider initialization to support environment-driven compute profiles.
- Changed structured tag parsing and rendering pipeline to be case-insensitive for robust multi-model compatibility.
- Changed workspace cleanup/delete endpoint mapping to dedicated routes to avoid method mismatch regressions.

### Documentation (v1.1.1)

- Updated version history to include compute-profile startup and analysis-loop stability improvements.

## v1.1.0 - 2026-04-29

### Added (v1.1.0)

- Added layered analytics API and service stack, including dataset registration, quality checks, and multi-depth analysis jobs.
- Added model gateway with provider and model-catalog management APIs for multi-model routing.
- Added skill marketplace APIs and runtime integration with policy-first governance.
- Added analysis workflow lifecycle APIs with plan-confirm-execute, secondary confirmation, and resume support.
- Added release governance APIs and service for offline evaluation, online metrics, and release gate decisions.
- Added governance audit persistence in SQLite for skill runs and policy decisions.
- Added startup path hardening in API bootstrap logic.
- Added dependency source configuration document for DIF/OYX multi-source fallback.

### Changed (v1.1.0)

- Updated API version from 1.0.0 to 1.1.0.
- Improved dependency recovery to support ordered multi-source pip fallback (DIF/OYX/镜像源/自定义 JSON 配置)。
- Improved runtime stability by lazy-loading yutu helpers to avoid startup side effects.
- Improved local HTTP file-server resilience with reusable threaded server and graceful bind-error handling.
- Improved runtime configurability for ports, timeouts, and CORS via environment variables.
- Improved database connection robustness in chat backend and DB UI integration flow.

### Documentation (v1.1.0)

- Updated API English and Chinese README sections for analytics, model gateway, and admin endpoints.
- Added platform & ecosystem implementation checklist baseline.
- Added AGENT multi-model integration operation guide.
