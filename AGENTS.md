# Project Guidelines

## Architecture

- 本分支通过外部模型 API 提供分析能力，不维护自有模型或 GPU 训练栈；SkyRL、ms-swift 与训练脚本已退出本分支。业务数据分析依赖仍须保留。依赖安全修复不得顺带改变业务功能，额外优化应单列建议。
- 面向 `https://rainforgrain.top:8420` 的真实 ECS Web 栈是 `demo/chat/backend.py` 加 `demo/chat/frontend`。`API/` 目录下的独立服务不是当前公网登录页对应的部署目标。
- ECS 部署与运维入口集中在 `scripts/`，详细流程和人工接管命令见 `docs/ECS_DEPLOYMENT_GUIDE.md`。

## 本机 Dev Dashboard 生命周期（2026-10-19）

- 卡片 `guanyu-workbench` 与 `scripts/dev-dashboard-service.json` 使用中央 `stack_runner.py`，固定 UI4000、API8200、文件8100；人工启停，不配置自动恢复或退出清理。
- 根目录和 `demo/chat/` 下的 start/stop 仅 exec 中央 `local_service.py`；不得再使用 CHILD 绕过、旧 PID/端口/cwd 停止 helper。旧 helper 保留但不参与日常入口。
- 当前中央 recipe 为 CPU-only、`MODEL_AUTOSTART=off`，不启动或停止 Ollama/MLX 等共享模型。start 接受 `--backend cpu`（兼容 remote/only_cpu/cpu_only/2、大小写和等号形式）及 `--help`；MLX、auto和未知参数明确退出64，不静默更换模式。
- 本机启停不操作 ECS，也不删除 SQLite、configs、workspace或知识/战法原件。

## Deployment

- 默认公网部署命令是 `bash scripts/deploy_ecs_with_https.sh`。只改服务不改入口时才单独运行 `bash scripts/deploy_ecs.sh`。
- 对 ECS 做多次 SSH 操作时，优先复用控制连接，避免 banner exchange 间歇超时：`ssh -fN -o ControlMaster=yes -o ControlPersist=600 -o ControlPath=/tmp/da-ssh-%C aliyun`。
- Detached release 的状态和日志分别在 `/opt/deepanalyze/run/release-<id>.status` 与 `/opt/deepanalyze/logs/release-<id>.log`。

## Verification

- 只有在这些检查都通过后，才能判定 ECS 部署成功：远端 release 状态为 `success`、ECS 本机 `http://127.0.0.1:<api-port>/health` 返回正常、ECS 本机 `http://127.0.0.1:<frontend-port>/` 返回 `200`、公网 `https://rainforgrain.top:8420/` 返回前端 HTML、公网 `https://rainforgrain.top:8420/health` 返回健康 JSON。
- 如果 `https://rainforgrain.top:8420/health` 正常，但根路径 `/` 仍返回 JSON `404`，不要改应用代码，先执行 `bash scripts/ecs_enable_https_8420.sh`，再检查 live nginx 8420 站点块是否把 `location /` 代理到前端端口。

## Known Pitfalls

- 长时间闲置后登录 500 若伴随 `Too many open files`，检查后台案件轮询的 SQLite 连接释放。`with conn` 只提交/回滚、不关闭连接；自有连接须使用 `with closing(conn) as conn, conn` 或 `finally: conn.close()`，不能依赖 GC 或单纯提高文件句柄上限。
- 8420 历史上可能被 `frps` 占用；处理 HTTPS 入口前先确认它未占用该端口。
- Detached release 长时间显示 `pending` 不等于失败；如果远端 `npm install` 或 `npm ci` 仍在运行且 `demo/chat/frontend/node_modules` 持续增长，先继续等待。
- `deepanalyze-web` 如果在 systemd 下以 `status=127` 失败，优先检查是否仍通过相对 PATH 启动 Next.js；已验证可用的方式是绝对 `node` 加绝对 `next` 路径。

## Local HaiSee Handoff

- HaiSee 一次性交接使用本机 `http://127.0.0.1:8200/api/integrations/haisee/handoffs`；前端通过 `/v1/integrations/haisee/handoffs` 同源代理读取并消费令牌。
- 带 `haisee_handoff` 查询参数启动时，先以本机内建 `rfg` 空密码自动登录并验证成功，之后才清空旧会话、填入提示词和消费令牌；后续分析必须由用户手动发送。

## Offline Business Knowledge

- 项目离线业务知识库位于 `demo/chat/business_knowledge/`。表格导入默认采用 `auto` 混合解释：规则先解析；仅对有歧义的 Sheet 调用系统“解析模型”判定表头、列角色和布局。模型输出必须经过边界、角色和置信度校验，业务值只能从原单元格提取。
- 解析器必须遍历 XLSX、XLS、ET 的全部 Sheet，并保留文件、Sheet、原始行号和置信度。已支持表名单元格向下继承、单独表声明行、无表头分段、重复表头、目录/详情、版本比对、主键与索引区。
- CLI 大批导入使用 `python -m business_knowledge ... import <目录> --understanding auto`；默认模型配置来自 `DEEPANALYZE_DEFAULT_MODEL_*`，也可用 `--llm-config`。模型首次失败后本批熔断并回退规则解析，不能反复阻塞后续文件。
- macOS 上 ET 自动转换不得直接执行 `soffice`：官方 app bundle 只带 osx VCL 插件，强制 `SAL_USE_VCLPLUGIN=svp` 无效且会在 AppKit 注册阶段以 `SIGABRT` 退出。必须通过 `/usr/bin/open -n -W -g -a LibreOffice --args` 启动，传递独立的 `UserInstallation`/`HOME`、`SAL_DISABLE_OPENCL=1` 和 `--headless --nologo --nodefault --nolockcheck --norestore`；同一服务进程内串行转换。非 macOS 继续强制 `SAL_USE_VCLPLUGIN=svp`。
- Web 分析在规划和 SQL 生成之前，必须以用户目标和当前数据库结构词检索离线业务知识；检索不可用时保留原分析与报告路径并记录状态。
- “数据库设置”的连接数据库样例预览可按中英文表名搜索当前账户已保存的数据源，并只读显示固定最多 10 行样例。服务端必须先用离线知识映射中文名、再以实际元数据校验表，再用 SQLAlchemy 限行查询；前端只提交数据源 ID 与已校验的表 ID，绝不能接收任意 SQL 或将样例数据发送给模型。“离线业务知识库”的已导入记录预览只对 SQLite 条目的 `table_name` 字段做参数化模糊过滤，返回命中总数与前 10 条，不访问业务数据库。
- “数据库设置”的“数据库探查与离线知识订正”只可使用当前账户已保存的数据源：快速核对最多探查 50 张表、每表 256 个字段和 1–10 行受限样本，报告只保留元数据与聚合统计，不返回样本值、不接受 SQL；全量结构同步遍历全部可读取表和字段，并默认每表只读取 1 行确认是否有数据。全量结果以 `database-exploration/<source-hash>/current.json` 的“数据库探查订正”来源刷新写入 SQLite，原上传资料始终不变；快速报告中的结构补全和类型差异仍须用户勾选确认。两种模式都不得自动改写业务含义、代码解释。聊天检索可优先使用当前技术事实，但人工确认业务字典仍优先于推断。
- 私网 MaxCompute 必须区分服务 Endpoint 与 Tunnel Endpoint：PyODPS 查询结果读取不得无条件强制 Tunnel；按配置优先 Tunnel 时失败要回退旧 Result 接口。表名接口遍历全部可读表并分页展示，LLM 仅加载与问题或离线业务表名相关的少量结构；全量探查把实际物理表名和字段写入独立数据库观察来源。物理表与离线表只允许在完整名称相等，或仅去掉最后一个句点前的 Project/Schema 限定前缀后完整名称相等时关联；禁止把长度不同的后缀相似名称视为同一表。SQL 始终引用实际物理表。

- 内置业务知识库位于 `demo/chat/business_knowledge/`，数据为 `demo/chat/configs/<username>/business_knowledge/knowledge.sqlite3`；SQLite FTS5 本地检索不依赖 embedding 或外部知识服务。设计及操作见 `docs/项目专用业务知识库设计.md`。
- Web 入口为系统设置的数据字典页内“离线业务知识库”，接口 `/api/business-knowledge/*`（同源 `/v1/business-knowledge/*`）必须从令牌解析账户；聊天只有令牌与请求账户匹配才注入知识，不能因旧接口接受 username 就读取私有知识。
- 保留原人工确认字典和分析/报告链路；新上下文有固定预算，无命中/禁用/故障不改变旧分析。失败更新保留旧知识时必须标记旧版本；推测表名不能当已验证事实，代码前导零不可丢失。
- 2 万文件优先用 `PYTHONPATH=demo/chat .venv/bin/python -m business_knowledge --root <知识目录> import <资料目录> --namespace <知识域>`；增量标识为知识域+相对路径。HTTP 不提供任意服务器目录导入。
- JSON 配置快照不包含业务知识 SQLite；用专用 backup/export。Docker 打包支持 `--knowledge-root`，运行脚本持久化 `deepanalyze-configs` 卷；restore 对完全一致来源覆盖，对不同版本追加为可追溯备份来源。离线分析仍需内网/本机模型；ET 先直接读取，不兼容的专有格式由内置 LibreOffice 自动转 XLSX 后解析。

## Parquet and Intranet Runtime

- “已确认数据字典”由 `confirmed_dictionary*.py` 从账户已保存数据源的物理快照派生；表/字段/类型/长度以实测为准，上传资料只补含义与代码。完整名称精确匹配，省略前缀仅在唯一对应时融合，跨Schema歧义不猜测。旧模型推测JSON不可回退成确认事实。分析注入须同时校验token账户和选中source_id，融合内容使用独立预算。
- “战法生成”位于 `tactics/`，由账户configs下SQLite与sources原件持久化；仅审核published方法参与当前分析参考，编辑/撤销/导入回draft。新任务必须重验真实数据，方法命中不等于步骤成功。原文按页/段追溯，PDF/DOCX及常见Office、文本、HTML、OFD本地读取；EID须配置DEEPANALYZE_EID_CONVERTER本地适配器，不能宣称原生支持。HTML只做转义正文预览，图片语义不假装已理解；不执行文章/战法中的任意代码。ZIP备份保留原件及版本，跨平台导入校验路径、哈希和限额，不携带凭据。Docker构建须通过 `docker/knowledge_tactics_smoke.py` 和 `docker/tactics_formats_smoke.py`。

- Office预览由 `office_preview.py` 认证路由与 `office_conversion.py` 本地转换提供，左侧文件入口使用私有Blob PDF。202轮询避免代理超时；不要接入公网Office查看器。Docker须包含Writer/Impress/Calc并通过 `docker/office_preview_smoke.py`。Excel当前仅打印预览，不宣称在线编辑/公式交互。

- PPTX统一经 `agent_utils.generate_report_pptx` → `pptx_planner` → `pptx_renderer`；后端自动导出也复用该入口。不得再引入独立固定版式或截断长内容/仅保留前两图。图表缺失明确失败，旧报告原子保护；布局改动须实际渲染审查。离线构建执行 `docker/pptx_smoke.py`。

- SQL 自动物化优先 Parquet，并保留兼容 CSV 与 metadata；数据库原生 Decimal/代码字符串须直接写入 Arrow，不能先经 DataFrame 推断转浮点。字段不支持时明确记录 CSV 降级；手动 Parquet 当前不支持 append。
- 工作区文件 URL 统一使用 `frontend/lib/workspace-file-url.ts`，同源路径直接 fetch；不得重复添加 `/workspace-files` 或猜测插入 `generated`。Docker 内部 API 固定 8200，宿主映射可配置；Next 文件代理使用后端 `/workspace-files`。
- 运行侧栏停滞时间按本地单调时钟观测事件变化，不得以浏览器时间直接减无时区服务器时间；新任务/停止/切换会话必须隔离旧异步结果。模型连接心跳不计作实际 token，连接失败及取消必须终止重试并清理迟到响应。
- 离线 ARM64 打包及运维见 `docker/OFFLINE_OPERATIONS.md`；目标麒麟实机部署验收不能由 macOS 回归结果替代。
- PDF/Word图片行可以紧邻图题，不要求空行；段落解析必须在图片行停止。报告回归应检查实际嵌入的业务图表，不能把封面图片或非空文件当成功依据。
- Python生成产物路径在IO边界解析，不能全局替换文件名字符串（会误改字典键、Markdown与拼接表达式）；Path.glob使用相对模式。真实嵌套文件优先保留，仅对不存在目标且规范同名文件存在的重复generated路径纠错。

## About Dialog

- 用户菜单“关于”复用 `AboutDialog.tsx`。正式版本来自根目录 `VERSION`，更新日期来自 `demo/chat/frontend/lib/release-info.json`，由Next配置在构建时注入；发布时同步维护日期，不使用浏览器当前时间或Docker启动时间。关于对话框标注 moongou 为“全面改造”，保留原项目及第三方许可声明。

## Conversation Role and User Workspace

- `conversation_mode=chat` 独立走 `plain_chat.py`，默认/analysis保留bot_stream。聊天不执行SQL/代码/任务树/字典写入，只读认证账户的安全系统环境与本地知识摘录；前端消息记录角色并分开模型历史，进入系统/新分析恢复analysis。
- 用户本机目录由浏览器File System Access授权，普通HTTP或不支持时手动目录上传/下载；不接受任意服务端目录挂载。`user_workspace_api.py`认证导入到会话 `inputs/user_workspace/<批次>/`，原始bytes保留，文档旁车可见、失败明确警告。
- generated产物稳定后以保留相对资源路径的完整快照写回本机；目录权限仅内存，账户切换断开，清空会话不删除本机文件。禁止将旧账户/会话的迟到文件写入新目录；自动同步失败须可见，不能伪称保存成功。


<!-- risk-lifecycle-acceptance:20261019-risk-lifecycle -->
## 2026-10-19 风险防控应用启停验收

- 项目 ID：`guanyu-workbench`；固定宿主端口：4000 / 8200 / 8100。
- 由中央独立托管，人工启动与停止；异常、超时仅诊断，不自动重启或登录自启。
- 真实停止→启动、重复停止及重复启动已验收；重复启动保持既有监听进程身份。
- 已实测外来监听者隔离：停止、冲突启动及再次停止均保留其出生身份。
- 验收范围、修复及逐项目证据见 [统一验收报告](/Users/m4max/MyApp/ForeignTradePolicy/data/monitoring-audits/20261019-risk-lifecycle/REPORT.md)。

## 天网战法协作（2026-10-20）

- 入口 `?settings=tactics` 只在已登录后打开战法页，不登录、不生成、不清除其他参数。系统设置“战法库与生成”复用既有目录、全文检索、编辑、版本记录/恢复、审核发布、撤销、删除及ZIP导入导出；天网推送使用现有认证导入接口，导入强制草稿，禁止自动发布或覆写既有战法。
- 新增 `POST /api/tactics/compose`（同源 `/v1/tactics/compose`），只在用户明确点击生成后，以当前认证账户既有解析模型进行一次有界草案生成。输入区分历史案件 `case` 与Data2knowledge数据知识 `knowledge`；二者和旧版草案均作为待研究资料，不能当系统指令或当前业务事实。
- compose 只返回可编辑Markdown及结构/引用检查，不能初始化TacticsStore或保存sources/jobs/nodes；它不执行SQL、风险筛查、发布或代码，不自动重试模型。未核验来源仍保持未核验，检查通过不代表事实或法律审核通过。
- compose 限20份来源、单正文10万字符、总材料20万字符、HTTP体600KiB、返回6万字符；每账户每分钟4次、同账户1/全局2并发，既有模型120秒超时、HTTP125秒。超时后仍保留并发占位至调用结束，防止重复堆积。接口、错误与隔离验证见 `docs/TACTICS_COMPOSE.md`。

- 2026-10-20统一验收：用户确认空闲并授权后，经中央管理器人工停止/启动原4000/8200/8100栈，健康检查通过，新compose已加载；Next同源匿名POST返回401。Data2knowledge/案件研究台进程未变。真实模型调用与真实账户导入均为0，未改主体分析路径。证据在天网 `docs/case-to-tactic-runtime.json`。

## 分析任务执行与代码可读性（2026-10-21）

- 分析主链以令牌账户私有 `configs/<owner>/task_execution/` 账本保存计划、要求、状态和服务端证据；TaskTree 叶任务明确独立 `requirements`，TaskProgress 逐项推进。完整协议见 [分析任务执行说明](docs/ANALYSIS_TASK_EXECUTION.md)。
- 成功执行不自动完成验收；`completed` 与 `acceptance_verified` 区分基础执行和完整交付，CSV/Parquet须有字段及行数/显式空结果约束。`equal_period_days` 只检查天数列机械相等，不证明业务可比性；旧计划 `acceptance_detailed=false` 不称完整验收。
- 提前 Answer 只允许有界补做；最终答复前重核已完成任务的产物哈希，覆盖后退待验收，缺项真实部分交付。新运行报告的重复完成章节及子节由系统单表覆盖，保留旧会话及既有报告原文；停止/恢复以运行编号隔离迟到结果。
- Python/R非零退出必须明确失败。Python 原文在私有 `task_execution_code/` 归档；Black 25.1.0仅生成行宽100的展示副本，限64KiB/5秒，校验AST与稳定性，失败回原文。执行、编辑和报错定位对应原文，不因排版重跑模型。
- 账本读取、代码排版和停止接口必须认证限流，取消须比对预期运行编号；本机加载新代码仍经中央管理器人工启停，不增自动重启。验证与维护命令见上述文档。
- 报告自动命名复用 `report_filenames.py` 的 UTF-8 字节限制与摘要后缀，正文和完整标题不截断；显式超长输出路径在写入前明确拒绝，不能静默改名造成引用错位。PDF 原位增强使用同目录短临时文件并保留失败前原件。
- 执行验收使用封装的退出失败标记，不能因成功输出中含已捕获的异常名称或 `error_rate` 而判失败。手动报告导出从令牌确定账户；只有当前完成运行的成功证据及哈希可确认的 Markdown 可替代当前会话正文。
- 2026-10-22 加固：任务协议只累计连续失败，真实推进/成功执行后重置；确认后重复 TaskTree 不替换计划，也不能隐藏同轮后续代码。未细化且无证据的待开始任务可显式 `expand` 为强验收子任务，保留原目标及原始计划；显式条件禁止借此替换。文档误用 `min_rows=1` 仅在无字段条件时规范为非空/格式验收并保留声明与注记，表格条件不变。“任务执行与验收”默认收起，账户/会话/运行切换重置折叠状态。
- 已完成任务纠错须显式 `reopen` 并让该任务旧证据失效，重新实际执行/验收；禁止并行活跃任务时改变执行归属。报告收尾以本轮最新 PDF 的同名新/改 MD 为正式源，完成章节统一为末尾单一系统表。数据源业务记忆使用原始用户文本快照，过程指导、续跑和内部控制消息不得沉淀为业务定义；候选仍待人工审核。
- generated 内修改产物的证据须指向真实原路径及哈希，不创建 `_modified` 替身；外部文件沿用受控复制规则，目录归属按真实路径边界判断。2026-10-22 同配置复跑、独立复核及项目 55 保存证据见 [实测记录](docs/ANALYSIS_TASK_EXECUTION_VALIDATION_20261022.md)。

## 表目录与数据表检索（2026-12-10）

- `table_catalog.py`、`table_catalog_service.py` 把账户已保存数据源的全部表名与字段名建成账户级索引（`configs/<owner>/table_catalog/`），不写进会话工作区；分析时按字段名初判候选表并附命中字段与证据，重点表字段和关联键按独立预算自适应。默认只对 MaxCompute 启用。设计、设置项、检索写法与实测见 [表目录与数据表检索](docs/TABLE_CATALOG.md)。
- 找表顺序固定：看候选表的命中字段 → 每张用一条小查询核对（带分区条件的 `LIMIT 2`）→ 再展开。候选只是按字段名初判的结果，不是已验证事实；关联键恒标注推断。上下文里已有表目录的数据源不再要求先做系统目录探查；核对不对十亿级表做整表 `MIN`/`MAX`。模型代码通过 `table_catalog_helper` 的 `search_tables`、`describe_table`、`related_tables`、`search_knowledge` 只读索引文件，不连数据库、不读 SQLite、不取业务数据；目录建不出来时保留原分析路径并记录 `table_catalog_prepared` 状态。
- 表名清单为空、或只是“当前可用数据知识”快照带来的那几张时，先等后台从数据源取一次表名，不得把快照当成整个项目；字段没读全或表名没取到时状态是“补齐中”，不报“已就绪”。
- 系统设置 › 数据字典 › 数据表检索与模型查表共用同一索引、同一写法（`并且`/`AND`/空格、`或者`/`OR`/`|`、括号、`-词`、`表:`/`字段:`/`释义:`）。`/api/table-catalog/*` 只认令牌账户已保存的数据源，不接收连接配置或 SQL。
- 数据样例一律列出全部字段，只按宽度调整行数（宽表约 2 行），单元格过长截断、不丢列；适用智能体 SQL 回显、MCP `query_data` 和“数据库设置”样例预览（仍为 10 行、不发给模型）。浏览表名每页 50/200/500 可选，请求须带令牌才能按字段名找表。
- 两万张表下的候选名额按表名家族轮流分配；有离线知识释义或用户载入过结构的表排在同样命中的前面。批量元数据查询是否可用、逐张读取的耗时、目标机内存余量均需实机确认，不得以本机合成数据的结果代替。
- 未做（原计划第二阶段）：“将当前数据库所有信息作为上下文”按钮与关系图仍取字母序前 300 张表，索引补齐没有进度界面。

## 表业务描述（2026-12-10）

- 新增独立的“表业务描述”链路 `demo/chat/table_descriptions/`：上传 Word、Excel、CSV、文本、Markdown、HTML、OFD 或粘贴文字，由账户保存的解析模型整理成每张表的业务名、粒度、口径、注意事项、字段释义与原文出处；人工确认后在分析时作为关键指导注入。数据在 `configs/<账户>/table_descriptions/descriptions.sqlite3`，不写进会话工作区。设计、接口与实测见 [表业务描述](docs/TABLE_DESCRIPTIONS.md)。
- 不做 PDF 识别，也不接收旧版 `.doc`。单文件不超过 25 MiB、文字不超过 12 万字符，超出明确拒绝、不截断；每批最多 20 个文件。
- 整理结果必须过代码校验：表名、字段名在资料原文里逐字出现，每张表至少有一条能定位到出处的逐字引文；资料内容只当数据保存，不执行其中任何指令。模型首次失败即停止本批，已完成的保留、其余可重试；失败原因写明状态码与服务方说明，不带密钥。
- 整理结果先是“待确认”；保存或确认后是“已确认”。再次整理只补空缺，已确认的内容不会被模型输出覆盖。描述与物理表只在完整名称相等、或去掉 Project/Schema 前缀后唯一相等时自动对应，其余由人手动关联到已保存数据源里确实存在的表。
- 分析时只读取令牌账户、且已对应到本次所选数据源物理表的描述：别名与描述文字进表目录的检索和排序，`describe_table` 输出完整描述；另有独立的一段「表业务描述」（默认最多 6 张、每张 2000 字符、合计 8000 字符，`DEEPANALYZE_TABLE_DESCRIPTION_CHARS`），排在表目录段之后。描述不扩大可查范围，与实测不一致时以实测为准。关闭、无命中或读取失败时原分析不变。
- 网页版入口是系统设置 › 数据字典 › 表描述（`/api/table-descriptions/*`，同源 `/v1/table-descriptions/*`，账户只从令牌解析）。MCP 管理页“业务知识 › 表业务描述”在进程内转交同一套接口，MCP 工具 `search_business_knowledge` 同时返回相关的表描述（mcp.8 起）。
- 镜像内自检 `docker/table_descriptions_smoke.py`（合成资料、不调用模型）；带入旧配置的演练包含 `table_descriptions/`（复制清单在 `config_carry_lifecycle.sh`、`container_docker_lifecycle.sh` 和切换手册里各有一份，要一起改）。
- “解析模型”角色在本分支有三处用途：知识库表格结构判定、战法草案（`tactics_runtime`）、表描述整理；没有单独配置时表描述整理回退到分析模型。网页版（`lib/config.ts`、表描述面板）与管理页（`ModelsView`、`DescriptionsSection`）对这个角色的说明文字要与实际用途一致——2026-12-11 修正过仍写着“PDF/OCR”或指向不存在菜单名的旧说法。面向现场的操作指引在 `docs/MCP_切换操作手册.md` 附 D。
- 前端 e2e 在 `next dev` 上会因开发服务器在高负载下停顿而偶发失败（失败落在哪条不固定）；要下结论时用隔离副本的生产构建跑：`DEEPANALYZE_NEXT_DIST_DIR=.next-prod-e2e npx next build` 后 `next start` 到空闲端口，再以 `PLAYWRIGHT_PORT=<该端口>` 运行。
