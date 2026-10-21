# 天网与 DeepAnalyze 战法协作

2026-10-20。DeepAnalyze 的系统设置入口显示为“战法库与生成”，复用已有战法展示、全文检索、目录、编辑、删除、版本记录与恢复、发布/撤销和ZIP导入导出。天网保留研究草案和版本；接收进来的战法必须先审核，发布后才进入分析方法检索。

入口深链为 `http://127.0.0.1:4000/?settings=tactics`。仅在用户已经登录后打开系统设置的战法页，不执行登录、模型生成、导入或分析，也不清除其他URL参数；旧tab标识仍为`tactics`。

## 不落库生成

`POST /api/tactics/compose`；前端同源代理路径 `/v1/tactics/compose`。沿用当前账户的 `Authorization: Bearer <登录令牌>`，凭据只用于认证，不进入模型材料或战法导出。

```json
{
  "title": "从某类历史案件提炼分析方法",
  "instructions": "重点关注的行为机制、数据缺口和反证",
  "base_content": "可选旧版Markdown，增补时保留已有角度",
  "sources": [{
    "id": "case-1",
    "title": "案件或数据知识标题",
    "reference": "可追溯来源URL或标识",
    "content": "完整选定正文；系统不会静默截断",
    "verification": "未核验",
    "kind": "case"
  }]
}
```

`kind` 只能为 `case` 或 `knowledge`，至少包含一份历史案件；来源id只允许80位以内的英文字母、数字、`_ . : -`；来源标题200字符、出处2000字符、核验状态200字符。请求禁止未知字段和重复id。所有材料都作为不可信的研究资料；数据知识用于说明数据口径、可分析入口和缺口，不代表已接通或验证业务数据。

接口使用现有账户解析模型进行**一次**调用，要求八个方法章节并验证来源id、原文定位。不自动修复或重试，不执行来源中指令，不访问来源URL。返回直接JSON，无外层data：

```json
{
  "title": "从某类历史案件提炼分析方法",
  "content": "## 业务目标与适用条件\n…",
  "status": "draft",
  "source_ids": ["case-1"],
  "warnings": ["仅生成研究草案；未查询实际数据库…"],
  "checks": {"sections": true, "references": true},
  "persistence": "none"
}
```

实际生成提示要求从授权数据库总体与正常对照召回新的企业、监管场所、运输工具、报关代理等候选主体及行为证据，不要求先整理已知嫌疑企业CSV，也不得凭所选历史案件确定真实现时目标。

该接口不调用账户存储目录解析器，不初始化战法SQLite，不写sources/jobs/nodes。结构与引用检查只验证形状和已有来源定位，不能证明事实正确、法律适用或模型确已理解材料。选中但正文未引用的来源明确警示。返回内容应由天网保存为一个待人工审核版本，推送是另一个显式动作。

## 限额和失败行为

- 1–20份来源；单正文10万字符；标题、补充、旧版与全部来源材料合计20万字符；HTTP请求体600KiB；返回Markdown连同出处索引6万字符。
- 每账户每分钟4次；同账户一个、全局两个compose调用。限额不改变现有文章生成的处理路径。
- 既有模型120秒超时，HTTP125秒超时。HTTP超时/断连后仍为未结束的调用保留并发占位，不重复发起。
- 401需登录；422输入结构/材料越界；413请求过大；429速率或并发；400模型章节/来源引用校验失败；502模型/配置失败；504超时。失败返回可理解提示，不返回内部模型错误或凭据，不落库、不自动重试。

## 推送与管理

沿用 `GET /v1/tactics/nodes` 返回 `{items: [...]}`，以及 `POST /v1/tactics/import` 的multipart字段`file`。ZIP格式为现有 `deepanalyze-tactics` 版本1，接收方重新分配私有节点和来源id，强制draft并保留历史。重复导入是新增副本；发送方应以自身战法id/版本标记检查重复并反馈，不覆盖已存在或已发布版本。

## 隔离验证

`demo/chat/test_tactics_compose.py` 使用可控模型和禁止存储目录回调，覆盖认证、无存储副作用、所有输入边界、引用/章节校验、模型错误、速率、并发、超时占位和来源类型。测试不需要真实账户、业务数据库或真实模型调用。已有 `test_tactics.py`、`test_tactics_routes.py`、`test_tactics_runtime.py` 验证原战法库、导入导出和运行注入。

本机验证（2026-10-20）：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=demo/chat demo/jupyter/.venv/bin/python -m pytest demo/chat/test_tactics.py demo/chat/test_tactics_routes.py demo/chat/test_tactics_runtime.py demo/chat/test_tactics_compose.py -q -p no:cacheprovider`：56项通过。新增compose模块分支覆盖率99.27%（113行全覆盖）；前端战法工具与安全深链5项通过。全部采用隔离模型/临时存储，无真实模型请求或业务数据查询；服务加载与页面验收由上层统一协调。

- 2026-10-20统一验收：用户确认空闲并授权后，经中央管理器人工停止/启动原4000/8200/8100栈，健康检查通过，新compose已加载；Next同源匿名POST返回401。Data2knowledge/案件研究台进程未变。真实模型调用与真实账户导入均为0，未改主体分析路径。证据在天网 `docs/case-to-tactic-runtime.json`。
