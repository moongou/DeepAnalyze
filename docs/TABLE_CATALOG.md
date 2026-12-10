# 表目录与数据表检索

2026-12-10。面向约两万张 MaxCompute 表的项目：找表时先从每张表的字段名初判最可能的表，再用小查询核对，然后分析。
界面上的“数据表检索”和模型找表用的是同一份表目录、同一套检索写法。

改动前的三个问题：“将当前数据库所有信息作为上下文”只读字母序前 300 张表的字段；分析时合并后的数据上下文被压到 5200 字符；SQL 回显固定 8 行 × 12 列，几百个字段的宽表只看得到前 12 列。

## 组成

| 位置 | 作用 |
|---|---|
| `demo/chat/table_catalog.py` | 纯函数：索引文件格式、分词、初判排序、上下文分级渲染、组合检索解析、后台补齐器 |
| `demo/chat/table_catalog_service.py` | 每个数据源一份状态：索引目录、读取方式、目录缓存、知识导出 |
| `demo/chat/table_catalog_helper.py` | 模型代码里的 `search_tables` / `describe_table` / `related_tables` / `search_knowledge`，只读索引文件 |
| `demo/chat/agent_utils.py` | 末尾按需把上面四个名字转给 `table_catalog_helper`：模型写 `from agent_utils import describe_table` 也取得到 |
| `demo/chat/backend.py` | `bot_stream` 装配目录段并注入 Python 前导；`/api/table-catalog/*` 三个接口；SQL 回显 |
| `components/dialogs/TableSearchPanel.tsx` | 系统设置 › 数据字典 › 数据表检索 |

## 分析时怎么找表

1. **建索引。** 表名清单与每张表的字段名、类型、注释、分区字段存成账户级索引
   `configs/<账户>/table_catalog/<sha256(source_id)[:16]>/index.json`，另有一份 `knowledge.json`
   （离线知识里的表、字段释义；版本 2 起还带表业务描述）。
   先试一条元数据查询批量取全项目字段，取不到再逐张读；批量结果必须与逐张直读的抽查表一致才采用。
   补齐在后台进行、可续跑，分析不等它：索引不全时照常检索，并写明“字段名已知 X / Y 张”。
2. **初判（全部表中筛）。** 问题拆成业务概念（中文词带字段缩写，如“报关单”对上 `decl` / `declaration` / `entry`），
   给每张表打分：字段名命中为主，表名、注释和知识释义次之。至少命中两个主题，或命中问题开头主题的字段，才进候选。
   名称、数量、金额这类属性词只说明“看哪个字段”，另有主题词时不当作主题；有离线知识释义、或用户载入过结构的表排在同样命中的前面；
   候选名额按“表名家族”（去掉分层前缀后的头两个词）轮流分配，免得成百上千张雷同表占满名额。
3. **核对，再分析。** 上下文里固定写入找表顺序：看候选表的命中字段 → 每张用一条小查询核对（`SELECT 字段 FROM 表 WHERE 分区条件 LIMIT 2`）→ 展开。
   规则同时说明：表目录就是数据库元数据，不要再查 `INFORMATION_SCHEMA` / `SHOW TABLES` / `DESCRIBE`；单表可达十亿行，
   核对时不要对整张表做 `MIN`、`MAX` 或去重计数；数据只经 SQL 取得。原有的两处提示词也相应改了口径：
   上下文里已有表目录的数据源，不再要求先做系统目录探查。
4. **分级上下文（独立预算）。** 找表规则与规模规则 → 概览（表数、覆盖率、各主题数量与代表表）→ 候选表（每张一行，带命中字段与证据）
   → 重点表字段（按预算自适应：窄表能详述到 12 张，几百个字段的宽表两三张就占满）→ 关联键（同名同类型字段，一律标注“推断”）。
   这一段独立于 `# Data` 的预算，不再被 5200 字符截断。
5. **运行中继续找表。** 模型的 Python 代码可以直接 `print(search_tables("字段名"))`、`print(describe_table("表名"))`，
   这几个函数在执行代码前已经导入；按模型的习惯写成 `from agent_utils import describe_table` 也可以。
   只读索引文件，不连数据库、不读 SQLite。目录建不出来时回到原有上下文路径，并在分析历史里记录 `table_catalog_prepared` 状态。

装配时有两点容易出错，已经处理：表名清单为空，或只是“当前可用数据知识”快照带来的那几张时，先等后台从数据源取一次表名
（一张表名都没有时最多等 30 秒，可配置），不把快照当成整个项目；表名取不到时在说明里写明“只覆盖之前载入过结构的表”。
字段没读全、或表名没取到时，状态一律是“补齐中”，不报“已就绪”。本轮连表名都没有时，提示模型只用用户点名的表，
不去查系统目录，也不到文件系统里找数据文件。

候选表只是按字段名初判的结果，不是已验证的事实；SQL 始终引用实际物理表。物理表与离线知识里的表名仍只在完整名称相等，
或仅去掉 Project/Schema 前缀后完整名称相等时关联。

### 表业务描述接入表目录

[表业务描述](TABLE_DESCRIPTIONS.md)是用户资料整理出的整表说明。接入表目录的部分：

- 别名和描述文字进入检索索引；候选行标“有表描述（已确认 / 待确认）”，有表描述的表在同样命中下排前（`documented`）。
- 重点表块写出摘要与粒度，字段行附业务释义与代码；`describe_table` 输出完整描述，`search_knowledge` 列出相关的表描述。
- 描述与物理表只按完整名称相等、或去掉 Project/Schema 前缀后唯一相等自动对应，人工关联按数据源分别记录。
  `catalog_for` / `context` / `search` / `describe` 都带上这份对应，缓存键包含描述的更新时间。
- `knowledge.json` 版本 2：`{"version": 2, "entries": [...], "descriptions": [...]}`，旧的列表写法仍能读。
- 分析时另有一段独立的「表业务描述」，排在表目录段之后，关系型数据源也生效；规则、预算和界面见那份文档。
- “数据表检索”页的概览多一句“有表业务描述的表 N 张（已确认 M 张）”（`progress` 接口的 `descriptions`）。

## 检索写法（界面与模型一致）

| 写法 | 含义 | 例 |
|---|---|---|
| 空格、`并且`、`AND`、`&&` | 同时满足 | `报关单 并且 企业` |
| `或者`、`OR`、`\|`、`||` | 任一满足 | `进口 或者 出口` |
| `( )` | 分组 | `(舱单 或者 查验) 并且 -表:risk` |
| `-词`、`NOT` | 排除 | `-表:tmp` |
| `表:` / `字段:` / `释义:`（英文 `table:` / `field:` / `meaning:` 等） | 只在表名、字段名、注释与释义里找 | `字段:decl_no` |
| `"…"` | 按原样整体匹配 | `"报关单号"` |

不写限定时四处都找，默认做同义词扩展（企业 → company 等）。写法有误时返回中文原因，例如“括号没有成对”“检索条件不完整：运算符后面缺少检索词”。
界面上的快捷按钮把限定和排除加在光标前的词上，可叠加成 `-表:risk`，重复点击不加两遍；停顿即自动检索，回车才记入“最近检索”。

## 接口

`POST /api/table-catalog/search`、`POST /api/table-catalog/describe`（同源 `/v1/table-catalog/*`）与
`GET /api/table-catalog/progress?source_id=&start=`。账户只从令牌解析；数据源只用该账户已保存的那几路，请求里的连接配置不进入表目录；
不接收 SQL，不取业务数据。检索单次最多 200 张、分页；写法错误返回 `ok: false` 与原因。
“数据库设置”里浏览表名的 `/api/db/list-tables` 每页 50 / 200 / 500（默认 200），关键字同时找表名和字段名，请求必须带令牌才会按字段名找。

## 设置项

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `DEEPANALYZE_TABLE_CATALOG` | `1` | 总开关 |
| `DEEPANALYZE_TABLE_CATALOG_TYPES` | `maxcompute` | 启用表目录的数据源类型，逗号分隔；关系型数据库默认不启用 |
| `DEEPANALYZE_TABLE_CONTEXT_CHARS` | `25000` | 目录段的字符预算（多个数据源时平分） |
| `DEEPANALYZE_TABLE_CANDIDATES` | `30` | 候选表数量 |
| `DEEPANALYZE_TABLE_CATALOG_BATCH_METADATA` | `1` | 先试批量元数据查询 |
| `DEEPANALYZE_TABLE_CATALOG_BATCH_ROWS` | `3000000` | 批量元数据查询最多读取的行数 |
| `DEEPANALYZE_TABLE_CATALOG_WAIT_SECONDS` | `6.0` | 分析前最多等表名清单的秒数 |
| `DEEPANALYZE_TABLE_CATALOG_FIRST_WAIT_SECONDS` | `30.0` | 数据源第一次使用、一张表名都没有时最多等的秒数 |
| `DEEPANALYZE_TABLE_CATALOG_FILL_SECONDS` | `1800` | 每次触发后台补齐的时间预算，到点保存、下次续跑 |
| `DEEPANALYZE_TABLE_CATALOG_NAMES_TTL_SECONDS` | `86400` | 表名清单多久重取一次 |
| `DEEPANALYZE_TABLE_CATALOG_LIVE_TABLES` | `5` | 字段未知时最多实时读取的候选表数 |
| `DEEPANALYZE_SQL_PREVIEW_CHARS` | `12000` | SQL 回显的字符预算 |
| `DEEPANALYZE_KNOWLEDGE_CONTEXT_ITEMS` / `_CHARS` | `20` / `6000` | 分析时注入的离线知识条数与字符数（原 8 / 2400） |
| `DEEPANALYZE_KNOWLEDGE_SEARCH_LIMIT` | `200` | 离线知识单次检索条数上限（原 50） |
| `DEEPANALYZE_MCP_QUERY_ROWS` / `_MAX_ROWS` | `1000` / `20000` | MCP `query_data` 默认行数与上限（原 200 / 1000） |
| `DEEPANALYZE_MCP_RESULT_CHARS` | `2000000` | MCP 结果字符上限 |
| `DEEPANALYZE_RECONCILIATION_TABLE_LIMIT` | `300` | “快速核对”检查的表数上限（原 50） |

## 样例一律列出全部字段

智能体 SQL 回显、MCP `query_data`、“数据库设置”的样例预览都列出全部字段，只按宽度调整行数（宽表约 2 行，窄表更多）；
单元格过长时截断该单元格，不丢列。“数据库设置”的样例仍是 10 行、不发给模型。

## 实测（2026-12-10，本机，不代替麒麟实机）

- 单测 `demo/chat/test_table_catalog.py` 39 项（表业务描述接入后新增 5 项）：字段名初判与证据、属性词降权、表名家族轮流、已载入结构的表优先、宽窄表预算、
  两万张表检索 < 1 秒、补齐续跑、批量元数据的采用与丢弃、组合检索、回显、服务流程（含表名还没取回时不把快照当成整个项目）、
  查表函数可经 `agent_utils` 取到、真实后端装配、表业务描述接入后的排序与渲染。
  应用全量回归（表业务描述做完后）1343 项通过，3 项失败与改动前相同（1 项探查订正快照、2 项 Docker 打包）。
- 两万张表（约 143 万字段，合成）：目录常驻约 171 MB，构建 1.9–3.1 秒，初判 0.05–0.53 秒，渲染 0.07 秒；
  极端的 2 万 × 500 字段：约 459 MB，构建 11.5 秒，初判 0.53 秒。走批量元数据路径建 19,993 张表的索引 4–7 秒，索引文件 32.7 MB。
- 真实模型（deepseek-flash）+ 本机 MaxCompute 模拟器：
  - 9 张表：直接选对表，先查行数、非空数、去重数与时间范围再聚合；回显列出全部 6 个字段。
  - 两万张表（模拟器 9 张真实表 + 19,990 张合成表，SQL 仍走模拟器）：正确的表排在候选第 13 位，模型第 2 轮就对它做核对查询，
    5 段 SQL 全在这一张表上，没有查 `INFORMATION_SCHEMA` / `SHOW TABLES`。
  - 对照（同一问题、同样的两万张表，但不给表目录）：模型连查 `INFORMATION_SCHEMA`、`SHOW TABLES` 失败后，
    转去扫描服务器文件系统找数据文件，最后以受阻结束。
  - 规则定稿后又跑一次（9 张表）：第一段 SQL 就是对候选表的核对查询（`SELECT … FROM customs_declarations LIMIT 5`），
    6 段 SQL 都在这张表上，前三项任务完成；图表任务受阻于下面的 PNG 验收问题，全程 752 秒。
    这一轮里模型把调用写成了 `from agent_utils import describe_table`，当时报 `ImportError` 后自行改回直接调用——
    之后在 `agent_utils` 里补了转发，并按这种写法对着真实索引目录执行核对过。
- 界面（隔离副本 + 真实后端）：检索页 20 项、表名浏览 5 项逐项通过；`e2e/table-search.spec.ts`（模拟接口）5 项。
  模拟器里没有几百个字段的宽表，宽表行为只有合成数据的单测覆盖。

## 需要实机确认

- 批量元数据查询（租户级 `SYSTEM_CATALOG.INFORMATION_SCHEMA.columns`、项目级 `Information_Schema.columns`）是否可查、需要什么授权、耗时多少；
  不可用时逐张读取两万张表要多久。
- 列出两万张表名的耗时；十亿级表上核对用的小查询（带分区条件的 `LIMIT 2`、`COUNT(*)`）的实际开销，
  以及整表的 `MIN` / `MAX` 要花多久。只读 SQL 只放行 `SELECT` / `WITH` / `EXPLAIN`，`SHOW PARTITIONS` 会被拦下，
  所以规则里取最新分区写的是 `WHERE 分区字段 = MAX_PT('表名')`——这个函数在目标项目里能不能用需要实机确认；
  用不了的话要改成别的办法取分区取值。目录只给出分区字段名，不给取值范围。
- 表规模（`data_length`、`last_modified_time`）能否取到。DataWorks 血缘接口没有使用，表关系仍靠同名同类型字段推断。
- 目标机内存是否放得下目录常驻（两万张表约 171 MB，极端情况约 459 MB）。

## 与原计划的差异，以及没做的部分

- 索引放在账户目录，不写进会话工作区（否则每个会话多出几十 MB，还会被界面和文件同步带上）；模型通过环境变量
  `DEEPANALYZE_TABLE_CATALOG_DIR` 找到索引。
- 关系型数据源（PostgreSQL 等）走原逻辑，默认不启用表目录。
- 打开“数据字典”时默认落地的子页签不变（仍是“离线业务知识库”）。
- 第二阶段没有做：“将当前数据库所有信息作为上下文”按钮仍是读字母序前 300 张表，关系图同样截到 300 张，
  没有索引补齐的进度界面，“探查订正”的快速核对仍按字母序取前 300 张。有了表目录后，这个按钮对 MaxCompute 的意义变小了，
  建议改成“确保索引补齐并显示覆盖率”。

## 本次没有改的既有问题（实测中发现）

- 任务验收只对 CSV / Parquet / Markdown / PDF 做强校验（`task_execution/artifacts.py` 的 `strong_artifact`），
  `.png` 永远通不过；规划又常把 `columns`、`min_rows` 挂到图表、PDF 任务上。两次实测里图表任务都在反复重绘后判为受阻，
  占了大部分轮次。表业务描述的两次对照实测（2026-12-10 晚）里，图表任务同样因此受阻。
- SQL 状态行（`[SQL OK] source=…`）和连接标签里带着 MaxCompute 的 AccessKey ID，会随提示词发给模型服务。
- 找不到表时，模型会到服务器文件系统上找数据文件（见上面的对照）。
