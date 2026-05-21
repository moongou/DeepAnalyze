# DeepAnalyze 数据连接与私有化部署实施说明

## 数据库连接扩展

`demo/chat` 当前公网/本地 Web 栈的数据库入口统一位于 `demo/chat/backend.py` 与 `demo/chat/frontend` 的系统设置模块。数据库连接遵循“用户填写基本参数，系统按类型自动适配协议”的原则。

### 支持类型

| 数据源 | 当前连接路径 | 说明 |
| --- | --- | --- |
| MySQL / PostgreSQL / SQL Server / Oracle / SQLite | SQLAlchemy | 常规关系型数据库连接。 |
| GBase 8a | MySQL 兼容协议，预留 JDBC 属性 | 默认使用 `pymysql`，如私有环境要求专用 JDBC，可通过连接属性记录 `jdbc_driver_path` / `jdbc_class`。 |
| 阿里云 RDS MySQL/PostgreSQL | 兼容协议 + SSL 属性 | 保留 `rds_mysql` / `rds_postgresql` 类型，后端映射到底层协议执行。 |
| 阿里云 PolarDB MySQL/PostgreSQL | 兼容协议 + SSL/EncJDBC 属性 | 保留 `polardb_mysql` / `polardb_postgresql` 类型。PolarDB PostgreSQL 可按 JDK 版本使用 `polardb-jdbc16/17/18.jar`。 |
| AnalyticDB / ADS | MySQL 或 PostgreSQL/Greenplum 协议 | 保留 `analyticdb_mysql` / `analyticdb_postgresql` 类型。 |
| MaxCompute / ODPS | PyODPS SDK | 重点路径，优先用 ODPS SQL 取数，支持同步/异步执行与 InstanceTunnel 属性。 |
| DataWorks | OpenAPI SDK | 用于项目、调度、数据集成、血缘等平台能力，不作为 SQL 执行数据库。 |
| MongoDB | `pymongo` | 支持原生连接；JDBC/BI Connector 可在私有部署中通过连接属性补充。 |
| ClickHouse | SQLAlchemy ClickHouse Connect | 使用 `clickhouse-connect`，保留 JDBC 属性说明。 |

### 连接属性

系统设置中的“连接属性”支持 `key=value` 多行输入，例如：

```text
connectionTimeout=5000
useSSL=true
sslmode=require
jdbc_driver_path=/opt/deepanalyze/drivers/polardb-jdbc18.jar
jdbc_class=com.aliyun.polardb.Driver
```

MaxCompute 可使用：

```text
use_instance_tunnel=true
limit_instance_tunnel=false
odps.sql.allow.fullscan=true
```

## MaxCompute / ODPS 方法论

任何连接 MaxCompute/ODPS 的分析任务都必须遵守 SQL-first：

1. 在 ODPS SQL 中完成过滤、聚合、关联、抽样与口径收敛。
2. 使用 `execute_sql()` 同步读取需要立即返回的数据集。
3. 使用 `run_sql()` 异步提交长任务，通过 Logview 监控，必要时 `wait_for_success()`。
4. 通过 `open_reader(tunnel=True)` 读取结果；在允许的环境中开启 InstanceTunnel 以解除默认 10,000 行限制。
5. 只把精简后的结果交给 Python 做建模/特征工程，优先用 R/ggplot2 做高质量可视化。
6. 已列举重点或高风险对象时，允许遍历每个对象生成详细报告段落。

禁止直接拉取 MaxCompute 全表到 Python 后再过滤、聚合或分组。

## 大型数据库数据脉络

数据脉络接口对大库采用保护策略：

- 默认限制元数据导入与图谱构建的表数量，避免一次性渲染数百/数千表。
- 超过阈值时跳过逐表 `COUNT(*)`，避免对生产库造成额外压力。
- 返回 `domain_groups`、`table_kind`、`importance_score` 等分层元数据，前端按业务域概览、搜索/正则过滤和渲染上限展示。
- DataWorks 血缘对接预留 `lineage_provider=dataworks_openapi`，后续可接入 DataWorks Lineage API 构建上下游关系。

## 私有内网部署准备

### 离线依赖

```bash
python -m pip download -r demo/chat/requirements.txt --dest packages_py/demo_chat
python -m pip freeze > requirements_offline.txt
```

建议为 Python、Node、JDBC 驱动、R 包分别准备离线包目录，并用 Nexus/Artifactory 搭建内网镜像。

### 阿里云服务访问

- MaxCompute/DataWorks 若能走 VPC Endpoint，应提前验证 endpoint、白名单、RAM 权限与 SSL 策略。
- 若内网完全不可访问阿里云，应先将数据导出到本地数据库或文件，再由 DeepAnalyze 连接本地数据源。
- DataWorks 企业专属版/VPC 部署可作为全链路隔离方案。

### 模型、知识库、日志监控

- 大模型服务建议兼容 OpenAI API；不兼容时通过模型网关配置做适配。
- 知识库可对接企业自有 OSS/S3、向量库或 HTTP/RAG 平台。
- 日志输出到本地文件系统，监控采用 ELK/Loki + Prometheus/Grafana。

### License 与授权

私有化部署建议补充离线 License 机制，至少包含：授权主体、授权期限、启用模块、部署节点指纹、离线签名校验、试用期控制、审计日志。

## 知识产权声明

```text
================================================================================
软件名称：DeepAnalyze / 观雨数据科学工作台
版本：以 VERSION 文件为准
版权声明：© 2024-2026 作者及维护人。保留所有权利。
================================================================================

知识产权声明

本软件及其所有相关文档、代码、设计、图标、界面元素，均受中华人民共和国
著作权法、专利法、商标法以及相关国际条约的保护。

1. 著作权声明
   本软件的所有权及著作权归“作者及维护人”所有。

2. 使用许可
   未经“作者及维护人”明确书面授权，任何单位或个人不得对私有化交付版本
   进行复制、修改、反编译、反汇编、商业转售或删除版权声明。

3. 第三方组件
   本软件可能包含第三方开源组件，其使用条件遵循各组件所附带的许可证协议。

4. 免责声明
   本软件按“现状”提供，不附有任何形式的明示或暗示保证。作者及维护人不对
   因使用本软件所造成的任何直接或间接损失承担责任。

5. 授权查询
   联系方式：13928988491
================================================================================
```

根仓库开源部分仍应遵循已有开源许可证；私有化交付包可在此基础上叠加商业授权与离线 License 控制。
