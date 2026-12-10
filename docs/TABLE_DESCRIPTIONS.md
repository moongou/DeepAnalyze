# 表业务描述

2026-12-10。把关于数据表的业务说明（Word、Excel、CSV、文本、Markdown、HTML、OFD，或直接粘贴文字）交给系统，
由账户保存的“解析模型”整理成每张表的描述——表名、业务名、粒度、口径、注意事项、字段释义和原文出处；
人工确认后，分析时模型先读这些描述，再定口径、写 SQL、解释结果。

与“离线业务知识库”的分工：知识库存的是结构化的表、字段、代码条目（表格类资料按规则解析）；表描述存的是整表的业务说法，
每一条都带着资料里的逐字引文，可以对照原文。两者互不替代，分析时都会用上。

按约定不做 PDF 识别，也不接收旧版 `.doc`（现有读取器读 `.doc` 要先转成 PDF）；页面上提示“另存为 .docx 或文本后再上传”。

## 从资料到分析

1. **添加资料。** 上传文件、粘贴文字，或手工新建一条描述。原件按内容哈希存在账户目录
   `configs/<账户>/table_descriptions/sources/`，同一份内容重复上传时沿用原件。
2. **整理。** 资料先在本地取文（Word 按段、Excel 按 Sheet 行、文本按行），保留出处；按段分块，每块最多 6000 字符；
   解析模型把每块整理成 JSON。模型取该账户保存的“解析模型”，没有时才用分析模型，由服务端解析，浏览器不传密钥；
   每次调用超时 120 秒、不自动重试。模型第一次失败就停下这一批：已完成的文件保留，其余标为“未整理”，可以重试。
3. **校验（代码做，不靠模型自觉）。** 表名、字段名必须在资料原文里逐字出现（不分大小写，不计首尾的引号与反引号，
   也不能只是更长标识符的一部分），否则丢弃并计数；每张表至少要有一条原文里的逐字引文（不少于 6 个字符），并据此定位到出处，
   没有有效引文的表不入库；文字长度、字段数量、引文数量都有上限。资料里的内容只当作数据保存，不执行其中任何指令。
4. **确认与关联。** 整理结果先是“待确认”；点“确认”或改动后保存即记为“已确认”，手工新建的直接是“已确认”。
   再次整理只补空缺，**不会覆盖已确认的内容**。描述与物理表的对应：完整名称相等，或去掉 Project/Schema 前缀后唯一相等时自动对应；
   对不上的保持“未对应”，由人搜索数据源的表名清单后手动关联。后缀相似不算对应。
5. **分析时读取。** 只读取令牌账户的描述，并且只用已经对应到本次所选数据源物理表的那些；关闭、无命中或读取失败时原分析不变。

## 分析时怎么用

- **进表目录。** 别名与描述文字进入检索索引，用业务词也能找到表；候选行标“有表描述（已确认 / 待确认）”；
  重点表块写出摘要与粒度，字段行附业务释义和代码；`describe_table("表名")` 输出完整描述，`search_knowledge` 也列出相关的表描述。
  有表描述的表在同样命中下排前。`knowledge.json` 升为版本 2（多一个 `descriptions` 列表），读取保持向后兼容。
- **独立段「表业务描述」。** 排在表目录段之后，不占 `# Data` 的预算。按用户的问题选表：问题里点名的表、字段、业务名优先，
  其次按检索词命中；已确认的排在待确认的前面。默认最多 6 张、每张 2000 字符、合计 8000 字符
  （`DEEPANALYZE_TABLE_DESCRIPTION_CHARS`）。“统计”“列出”"show""top"这类通用说法不参与选表。资料里的 `<` `>` 一律全角化。
- **规则。** 找表规则开头写明“先读表描述再写 SQL”；系统提示词补一条——表描述是定口径、筛选和解释结果的关键依据，
  但不扩大可查范围，与实测不一致时以实测为准并说明，报告要注明用到的表描述。
- **留痕。** 注入后在分析历史里记录 `table_descriptions_prepared`（字符数与前 1200 字预览）。

关系型数据源没有表目录，独立段照常生效。经 MCP 发起的分析走同一个 `bot_stream`，自动生效。

## 组成

| 位置 | 作用 |
|---|---|
| `demo/chat/table_descriptions/extract.py` | 取文、分块、提示词、模型输出的校验与合并、失败原因 |
| `demo/chat/table_descriptions/store.py` | SQLite：资料、表描述（带版本）、出处、手动关联、整理任务、检索、导出导入 |
| `demo/chat/table_descriptions/service.py` | 后台整理任务：每账户同时一个、全局两个；可停止 |
| `demo/chat/table_descriptions/context.py` | 分析时的独立段：选表、排序、预算、排版 |
| `demo/chat/table_descriptions/api.py` | `/api/table-descriptions/*`（同源 `/v1/table-descriptions/*`） |
| `demo/chat/table_descriptions/__main__.py` | 命令行 |
| `demo/chat/table_catalog.py` 等 | 表目录接入描述（索引、排序、渲染、`describe_table`、`knowledge.json` 版本 2） |
| `demo/chat/backend.py` | 挂路由；`bot_stream` 装配独立段；解析模型调用；整理任务入口 |
| `TableDescriptionPanel.tsx`、`TableDescriptionEditor.tsx` | 系统设置 › 数据字典 › 表描述 |
| `mcp_service/agent_bridge.py`、`admin_config_api.py` | MCP 管理接口在进程内转交应用的表描述接口 |

数据在 `configs/<账户>/table_descriptions/descriptions.sqlite3`。检索用 FTS5 trigram，旧版 SQLite 没有分词器时退回子串匹配。
账户只从令牌解析；接口沿用业务知识库的请求体上限与限流。

## 接口

`GET /stats`、`POST /documents`（multipart，字段 `files`）、`POST /documents/text`、`GET /documents`、`DELETE /documents/{id}`、
`POST /organize`、`GET /jobs/latest`、`GET /jobs/{id}`、`POST /jobs/{id}/cancel`、`GET /tables?q=&status=&link=&offset=&limit=`、
`POST /tables`、`GET/PATCH/DELETE /tables/{id}`、`POST /tables/{id}/status`、`/link`、`/unlink`、`/restore`、`POST /settings`、
`GET /export`、`POST /import`。

- 整理进行中再发起返回 409；模型调用失败时任务标为“中断”，原因写明状态码与服务方的说明（隐去密钥样的串）。
- 手动关联只认该账户已保存的数据源，且这个数据源里确实有这张表（表目录或已刷新的结构里有它的名字）。
- 导出为 `format: deepanalyze-table-descriptions` 的 JSON；导入时内容相同的跳过，不覆盖成更旧的内容。导出的是表描述和引文（资料原文的片段），不含连接配置。

镜像内自检：`docker/table_descriptions_smoke.py`（合成资料，不调用模型）覆盖取文、PDF 与 `.doc` 的拒绝、校验、存储、已确认不被覆盖、导出导入、表目录接入和分析段。

MCP 管理接口 `GET/POST/PATCH/DELETE /admin/api/descriptions/{路径}`：去掉前缀后与上面的接口一一对应，在进程内转给应用
（令牌由应用照常校验账户），所以校验、限额和错误文字只有一份。MCP 工具 `search_business_knowledge` 的返回值多一项
`table_descriptions`；读不到时带 `table_descriptions_error`，知识库条目照常返回。

## 界面

- **网页版**：系统设置 › 数据字典 › 表描述。上传（可多选，超过 10 个自动分批）、粘贴文字、手工新建；整理进度（每份文件到第几段、
  哪些内容没有采用、失败原因、重试与停止）；列表可按表名、业务名、字段或正文检索，按状态和对应情况筛选；详情里各字段可改、
  出处可展开对照原文、历史版本可恢复、可手动关联物理表；两个开关“在分析中使用”“仅使用已确认的表描述”；导出、导入。
  整理进行中，会再次发起整理的入口置灰。页面的热更新可能先于后端重启，这时页面直接提示“后端还没有加载「表描述」功能”。
- **MCP 管理页**：业务知识 › 表业务描述，功能同上（编辑时保存即记为已确认）。

## 命令行

```bash
cd demo/chat
PYTHONPATH=. python -m table_descriptions --root configs/<账户> stats
PYTHONPATH=. python -m table_descriptions --root configs/<账户> import <文件或目录>     # 只读取保存，不整理
PYTHONPATH=. python -m table_descriptions --root configs/<账户> organize [--llm-config <模型配置.json>]
PYTHONPATH=. python -m table_descriptions --root configs/<账户> list
PYTHONPATH=. python -m table_descriptions --root configs/<账户> export > 表描述.json
```

`organize` 需要 `--llm-config`（baseUrl / model / apiKey 的 JSON 文件），不写则读 `DEEPANALYZE_DEFAULT_MODEL_*` 环境变量；命令行不读取账户在页面上保存的解析模型。

## 设置项

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `DEEPANALYZE_TABLE_DESCRIPTION_CHARS` | `8000` | 分析时「表业务描述」段的字符预算（0 表示不注入） |

其余上限写在代码里：单文件 25 MiB、文字 12 万字符（超出明确拒绝、不截断，提示按主题拆分）、每批 20 个文件、
每块 6000 字符、每张表最多 300 个字段释义与 12 条引文。

## 实测（2026-12-10，本机，不代替麒麟实机）

- 单测 `demo/chat/test_table_descriptions.py` 48 项：取文与出处、PDF 与 `.doc` 的拒绝、大小上限、分块、校验与合并、
  存储与版本（已确认不被整理覆盖）、整理任务（首次失败即停、可重试、可停止、过期任务）、独立段的选表与预算、
  接口的账户隔离、真实后端的装配与解析模型的选择、模型失败原因不带密钥、检索排序。
  `demo/chat/test_table_catalog.py` 39 项（其中 5 项是描述接入）。
- 真实解析模型（deepseek-flash）+ 本机 MaxCompute 模拟器，隔离副本：
  - 一份 Word（报关单与舱单的口径、字段表）、一份 Excel（企业字段字典，夹一张资料里有而库里没有的表）各 1 段，
    两份合计约 23 秒整理完；粘贴的文本 1 段。共 5 张表、18 个字段释义，表名、字段名和引文全部通过校验（没有采用的内容为 0）。
    整理出的口径与原文一致，例如“金额类指标只统计 status 为 cleared（已结关）的报关单……USD 按 7.2”。
  - 分析对照（同一问题“统计各企业的报关单金额（人民币），列出金额最高的前 5 家企业”，同一模型）：
    - 给表描述：先查 `status`、`currency` 的分布，再写 `WHERE status = 'cleared'` 加四种币种的折算，按 `company_code` 汇总取前 5。
      合计 8,647,745,945.12 元、前 5 名与直接按口径写出的 SQL 逐项一致（第一名 1,483,241,019.87 元、431 票）。
      分析历史里有 `table_descriptions_prepared`。第一次运行时注入段（1466 字符）除报关单表外还带进了企业表，
      以及口径里恰好有“统计”二字的舱单表——之后把“统计”“列出”这类通用说法排除在选表之外（有单测）；
      改完后在最终代码上重跑同一问题（266 秒），取数结果逐项相同，注入段 1182 字符，只含报关单表（已确认）和企业表（待确认）。
    - 不给表描述：没有状态条件；模型写明“本表没有汇率来源”，把“人民币金额”解释成只合计 `currency = 'CNY'` 的行，
      第一名 31,995,467,864.25 元、1766 票——与带描述的结果相差二十多倍。
    - 两次的图表任务都受阻于原有的 PNG 验收问题（见下），不影响取数结果的对比。
  - 浏览器（隔离副本 + 真实后端 + 真实解析模型）36 项逐项通过：上传、整理进行中不能再次发起、粘贴、列表、检索排序、筛选、
    详情与出处对照、确认、手动关联与取消、手工新建、两个开关、导出、数据表检索页的概览与结果标记。
- 网页版 `e2e/table-descriptions.spec.ts` 5 项（模拟接口），与数据表检索、数据库设置、数据库连接三个用例文件合计 31 项，
  在隔离副本的生产构建上一次全部通过（约 30 秒）。用 `next dev` 开发服务器跑时，机器负载高（同时跑虚拟机和容器）
  会偶发超时，失败落在哪条不固定：同一天两次运行各失败 1 条（一次页面被开发服务器整页重载，一次等不到登录按钮），其余通过，
  换成生产构建后不再出现——属于测试环境里的开发服务器，不是功能问题。
- MCP：单元测试 48 项（新增 7 项：进程内请求、multipart 重建、错误原因、检索映射、管理接口转交、工具返回）；
  管理页单测 21 项（新增 7 项）。用最终镜像 `deepanalyze-mcp:2.1.0-mcp.8` 起容器、把账户配置带进数据目录后：
  管理接口与工具 20 项、管理页浏览器 11 项逐项通过（含容器内经真实解析模型整理、`search_business_knowledge` 带出表描述）；
  镜像内 `docker/table_descriptions_smoke.py` 通过（另有原有的知识/战法、格式、Parquet、PPTX 四个自检也通过）。

## 需要实机确认

- 内网解析模型输出 JSON 的稳定性与速度：一份 12 万字符的资料约 20 次调用，每次 120 秒超时；模型不稳定时整批会停在第一处失败。
- 麒麟上 LibreOffice 转换 `.et` 是否可用（先直接读，读不了才转成 xlsx）。

## 本轮不包含

- PDF 与旧版 `.doc` 的读取。
- 超过 12 万字符的资料不会自动拆分，需要按主题拆分后再上传。
- 资料里夹带的指令不会被当成指令，但也不会被识别出来单独告警；模型整理出的内容进入分析前仍以人工确认为准。
- 没有做的既有问题与[表目录](TABLE_CATALOG.md)相同：PNG 验收导致图表任务受阻、提示词里带 AccessKey ID、第二阶段界面、找不到表时扫文件系统。
