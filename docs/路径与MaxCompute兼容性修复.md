# 分析产物路径与 MaxCompute 兼容性修复

## 问题与修复

会话 `session_1788696038800_0hzld10gm` 的 `generated` 中存在原始 CSV。报错引用的是 `generated/generated`，不是同一实际路径。原文件名改写也会把裸文件名转成 `generated/文件名`，在已经指向产物目录的 join 中进一步放大问题。

新增 `artifact_paths.py`：仅在Python实际I/O调用及存在性检查的路径参数处，把明确产物路径转为当前工作区的绝对路径；裸文件名仅在 generated 中确实存在且根目录没有同名文件时定位。不猜不存在的文件，不使用相似名称，不改变 cwd、不复制业务文件。保留真实嵌套 generated 目录、路径穿越、其他绝对路径和业务字符串。支持I/O路径参数中的动态 f-string；未覆盖的I/O接口仍由现有执行反馈和模型自纠正处理。每轮提供有界的真实产物路径清单。

## MaxCompute 边界

MaxCompute/ODPS SQL 并非 PostgreSQL SQL。DataWorks 是开发调度平台，SQL 方言取决于节点绑定的计算引擎。项目已有 PyODPS、物理表元数据、只读查询和 Tunnel 回退，本次在分析与自然语言 SQL 生成两个入口补充专属方言提示，不翻译已生成 SQL、不改 hints、类型模式或连接配置。

提示覆盖日期函数参数顺序、CAST、分区类型与裁剪、LIMIT 不代表扫描受限、真实 Project/Schema 表名、前导零与金额精度、DataWorks 调度变量需要先解析。缺少已确认业务日期时不能自动用今天替换。

依据：[日期函数](https://www.alibabacloud.com/help/zh/maxcompute/user-guide/date-functions)、[SELECT](https://www.alibabacloud.com/help/en/maxcompute/user-guide/select-syntax-1)、[调度参数](https://help.aliyun.com/en/dataworks/user-guide/configure-and-use-scheduling-parameters)。

## 验证及限制

路径、MaxCompute 适配、真实分析循环回放和工作区路径安全共91项通过，包含真实 Pandas CSV读取、Matplotlib图片落盘及旧路径改写组合测试。未连接用户未来内网 MaxCompute 项目，不能据此承诺任意项目模式及SQL全部兼容；上线前还应按其实际字段、分区和类型模式做集成验收。
