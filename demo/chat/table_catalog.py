"""分级表目录：全部表名与字段名的本地索引、按字段名初判候选表、按预算渲染三级上下文。

面向表数以万计的 MaxCompute 项目。目录只由元数据和账户自己的离线业务知识组成，不含凭据。
需要实时读取的部分（表名全集、某张表的字段）由调用方以回调形式提供，本模块不连接数据库。

三级结构：

* 一级  表名 + 全部字段名的倒排索引（每张表都有，供检索用，不整体进提示词）；
* 二级  候选表的字段详情（名称、类型、注释、分区键），按字符预算自适应；
* 三级  候选表之间的关联键（同名字段 + 类型兼容），一律标明是推断。

找表分两步：先在全部表里按字段名初判最可能的表并写出证据，再逐张核对分区、时间字段、度量和关联键。
物理表与知识里的表名只在完整名称相等、或仅去掉 Project/Schema 前缀后相等时才对应。
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from dataclasses import dataclass, replace, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence

from maxcompute_adapter import match_physical_table_aliases

INDEX_FILENAME = "index.json"
KNOWLEDGE_FILENAME = "knowledge.json"


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


# 提示词预算：总预算约 2.5 万字符，其中概览与关联键各约 6%，候选表清单约 20%，其余给字段详情。
DEFAULT_TOTAL_CHARS = _env_int("DEEPANALYZE_TABLE_CONTEXT_CHARS", 25000)
OVERVIEW_SHARE = 0.06
CANDIDATE_SHARE = 0.20
RELATION_SHARE = 0.06
DEFAULT_CANDIDATES = 30
DEFAULT_DETAIL_TABLES = 12
MIN_BLOCK_CHARS = 500  # 每张详述表至少保留的字符数（命中字段行）
BLOCK_SHARE = 0.75  # 单张表最多占剩余预算的比例
COMMENT_CHARS = 60
COMMENT_INDEX_CHARS = 40
DESCRIPTION_CHARS = 300  # 重点表块里业务描述的摘要上限；完整内容用 describe_table 看
MAX_HIT_FIELDS = 40
MAX_RELATION_LINES = 24
MIN_IDENTIFIER_LENGTH = 3

# 分析用语：出现在问题里也不说明要找哪张表。
QUERY_STOPWORDS = frozenset(
    "统计 分析 查询 计算 找出 列出 绘制 生成 输出 报告 趋势 分布 情况 信息 相关 进行 通过 根据 使用 需要 "
    "可以 以及 最多 最近 最少 前十 前百 一个 每个 各种 哪些 什么 多少 如何 怎么 给我 帮我 显示 "
    "做出 得到 得出 结果 要求 目标 问题 任务 范围 里面 之间 对比 比较 变化 程度 水平 指标 "
    "条形图 柱状图 折线图 饼图 图表 看看 查看 看下 一下 现在 目前 今天 今年 去年 明年 上个月 下个月 "
    "这些 那些 他们 它们 我们 你们 自己 所有 全部 总体 概况 大概 大约 左右 以上 以下 之后 之前 "
    "然后 并且 或者 还是 因此 所以 但是 如果 比如 例如 包括 另外 其他 其它 更多 较少 最大 最小 最高 最低 "
    "前五 前三 前两 前十名 每天 每月 每年 年度 季度 上半年 下半年 三个 几个 各个 是什么 有哪些 "
    "张表 该表 这张 各表 每张 表中 表里 字段 表结构 帮我写 请问 麻烦 谢谢 详细 简单 主要 分别 一共 总计 保持 不变 "
    "一些 这个 那个 就是 还有 已经 "
    "并且 同时 开始 继续 完成 处理 整理 提供 支持 对应 符合 满足 存在 影响 关系 组成 构成".split()
)

# 业务词与字段缩写的对应，只用于按字段名初判，不改变任何业务含义。
# 权重 3：能说明表的主题；权重 1：几乎每张表都有，只作弱线索。
SPECIFIC_STEMS = {
    "报关单": ("decl", "declaration", "customsdecl", "entry"),
    "报关": ("decl", "customs", "customsdecl"),
    "企业": ("company", "ent", "corp", "enterprise", "firm"),
    "公司": ("company", "corp"),
    "金额": ("amount", "value", "money"),
    "总价": ("amount", "value", "total"),
    "单价": ("price", "unitprice"),
    "数量": ("quantity", "count", "cnt"),
    "地区": ("region", "area", "district"),
    "省份": ("province", "prov"),
    "城市": ("city",),
    "国家": ("country", "nation"),
    "口岸": ("port",),
    "海关": ("customs",),
    "关区": ("customs", "district"),
    "商品": ("goods", "commodity", "product"),
    "税额": ("tax", "duty", "tariff"),
    "税款": ("tax", "duty"),
    "税率": ("taxrate", "rate"),
    "税收": ("tax", "revenue"),
    "重量": ("weight",),
    "件数": ("pieces", "pack", "pcs"),
    "运输": ("trans", "ship", "transport"),
    "集装箱": ("container",),
    "发票": ("invoice",),
    "合同": ("contract",),
    "协议": ("agreement", "pact"),
    "人员": ("person", "staff", "employee"),
    "客户": ("customer", "client"),
    "供应商": ("supplier", "vendor"),
    "产品": ("product", "prod"),
    "订单": ("order",),
    "销售": ("sale", "sales"),
    "采购": ("purchase", "buy"),
    "库存": ("stock", "inventory"),
    "价格": ("price", "prc"),
    "总额": ("total", "sum", "amount"),
    "比例": ("ratio", "rate", "pct"),
    "增长": ("growth", "incr"),
    "排名": ("rank",),
    "风险": ("risk",),
    "状态": ("status", "state"),
    "电话": ("tel", "phone", "mobile"),
    "地址": ("addr", "address"),
    "邮箱": ("email", "mail"),
    "进口": ("import", "imp"),
    "出口": ("export", "exp"),
    "申报": ("declare", "decl"),
    "成交": ("deal", "trans", "trade"),
    "征收": ("levy", "collect"),
    "减免": ("reduce", "reduction", "exempt"),
    "原产": ("origin",),
    "币制": ("currency", "curr"),
    "币种": ("currency", "curr"),
    "汇率": ("rate", "exch", "fx"),
    "监管": ("supervis", "supervision", "control"),
    "计量": ("unit", "measure"),
    "税费": ("tax", "fee"),
    "账册": ("ems", "accountbook", "ledger"),
    "料件": ("material",),
    "单耗": ("consumption", "consume"),
    "舱单": ("manifest",),
    "提单": ("lading", "bill"),
    "担保": ("guarantee", "bond"),
    "保证金": ("deposit", "margin"),
    "案件": ("case",),
    "信用": ("credit",),
    "等级": ("grade", "level", "rank"),
    "行业": ("industry",),
    "类别": ("category", "class"),
    "规格": ("spec", "specification"),
    "型号": ("model", "type"),
    "品牌": ("brand",),
    "部门": ("dept", "department"),
    "仓库": ("warehouse",),
    "门店": ("store", "shop"),
    "收货": ("consignee", "receive"),
    "发货": ("shipper", "send"),
    "货主": ("owner", "cargo"),
    "单位": ("unit", "org"),
    "名称": ("name", "title"),
    "类型": ("type", "kind", "category"),
    "代码": ("code",),
    "编码": ("code",),
    "编号": ("no", "id", "num"),
}
GENERIC_STEMS = {
    "时间": ("time", "date", "dt", "day", "rq"),
    "日期": ("date", "day", "dt", "rq"),
    "月份": ("month", "months"),
    "年份": ("year", "years"),
    "标识": ("id", "key"),
    "备注": ("remark", "memo", "comment"),
    "序号": ("seq", "no", "num"),
    "记录": ("record", "rec"),
}
# 属性词与度量词：只是在说“看哪个字段”（企业名称、报关单数量），不说明表的主题。
# 问题里另有主题词时它们只作弱线索；只有它们时（“各品牌的数量”除外，品牌是主题）仍按主题处理。
ATTRIBUTE_STEMS = frozenset(
    "名称 类型 代码 编码 编号 状态 等级 类别 规格 型号 单位 金额 总价 单价 数量 价格 总额 比例 增长 排名 "
    "重量 件数 电话 地址 邮箱 计量 税率 汇率 方式".split()
)
# 关联键推断时不采用的通用字段：几乎每张表都有，说明不了业务关系。
GENERIC_JOIN_COLUMNS = frozenset(
    "id uid uuid create_time created_at update_time updated_at etl_date etl_time etl_dt ds dt pt data_date "
    "version status remark memo create_by update_by is_delete deleted gmt_create gmt_modified "
    "row_id batch_no tenant_id org_id seq".split()
)
TIME_TYPES = frozenset("datetime date timestamp timestamptz".split())
TIME_PARTS = frozenset("date day dt month year rq".split())
NUMERIC_TYPES = frozenset("int integer bigint smallint tinyint float double real decimal numeric money".split())
LAYER_PREFIXES = frozenset("ods dwd dws ads dim tmp stg raw cdcm ct dm etl dev dwt tbl tab table fact".split())
# 字段缩写与全称：两个写法都算同一个词元，命中任一即可。
PART_ALIASES = {
    "decl": "declaration", "qty": "quantity", "amt": "amount", "cmpy": "company", "cust": "customer",
    "no": "number", "nm": "name", "dt": "date", "yr": "year", "mon": "month", "cnt": "count",
    "avg": "average", "dept": "department", "addr": "address", "desc": "description", "seq": "sequence",
    "stat": "status", "sts": "status", "val": "value", "cd": "code", "cod": "code", "nbr": "number",
    "pct": "percent", "wgt": "weight", "vol": "volume", "typ": "type", "cls": "category", "cat": "category",
    "cur": "currency", "org": "organization", "prod": "product", "num": "number",
    "recv": "receive", "wh": "warehouse", "src": "source", "dst": "destination", "ind": "indicator",
}

_ASCII_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_HAN_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_SPLIT = re.compile(r"[^0-9a-zA-Z]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NAMED_TABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_INTERN: dict[str, str] = {}
_INTERN_LIMIT = 400_000


def _intern(value: str) -> str:
    shared = _INTERN.get(value)
    if shared is not None:
        return shared
    if len(_INTERN) < _INTERN_LIMIT:
        _INTERN[value] = value
    return value


# ---- 分词 ----

def _literal_parts(value: Any) -> tuple[str, ...]:
    """标识符里实际出现的词元；单字符与纯数字丢弃。"""
    parts: list[str] = []
    for piece in _SPLIT.split(str(value or "")):
        text = piece.lower()
        if len(text) < 2 or text.isdigit():
            continue
        parts.append(_intern(text))
    return tuple(dict.fromkeys(parts))


def _with_aliases(parts: Sequence[str]) -> tuple[str, ...]:
    expanded = list(parts)
    for part in parts:
        alias = PART_ALIASES.get(part)
        if alias:
            expanded.append(_intern(alias))
    return tuple(dict.fromkeys(expanded))


def name_parts(value: Any) -> tuple[str, ...]:
    """标识符拆成的词元，缩写带上全称：ods_cus_decl_d → ods、cus、decl、declaration。"""
    return _with_aliases(_literal_parts(value))


def _han_grams(text: Any) -> tuple[str, ...]:
    """中文二元组：报关单 → 报关、关单；单字成词时保留单字。"""
    grams: list[str] = []
    for run in _HAN_RUN.findall(str(text or "")):
        if len(run) == 1:
            grams.append(_intern(run))
            continue
        grams.extend(_intern(run[index:index + 2]) for index in range(len(run) - 1))
    return tuple(dict.fromkeys(grams))


def _segment_han(text: str) -> list[str]:
    try:
        import jieba  # 延迟导入：只有真的要分词时才加载词典
        jieba.setLogLevel(60)
        return [word.strip() for word in jieba.lcut(text) if word.strip()]
    except Exception:
        return _HAN_RUN.findall(text)


@dataclass(frozen=True)
class Concept:
    """问题里的一个业务概念及其匹配键。``stems`` 对字段名、表名的词元；``han`` 对注释与释义。"""
    label: str
    stems: tuple[str, ...] = ()
    han: tuple[str, ...] = ()
    weight: int = 3
    order: int = 0
    origin: str = "query"  # query | knowledge

    @property
    def bonus(self) -> float:
        return 1.5 if self.order < 2 else 1.0  # 问题里最先出现的两个主题词加权

    @property
    def topic(self) -> bool:
        """按词库算是主题的词（属性词与通用词不算）。问题里没有别的主题词时，属性词仍按主题参与排序。"""
        return self.weight >= 2 and self.label not in ATTRIBUTE_STEMS


@dataclass(frozen=True)
class QueryTerms:
    concepts: tuple[Concept, ...] = ()
    named_tables: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.concepts and not self.named_tables

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(concept.label for concept in self.concepts if concept.origin == "query"))


def tokenize_query(text: Any) -> QueryTerms:
    """把问题拆成业务概念：中文词（带字段缩写对应）与英文标识符及其词元，按在问题里出现的先后排序。"""
    raw = str(text or "")
    found: dict[str, tuple[tuple[str, ...], tuple[str, ...], int, int]] = {}  # label → (词元, 中文词, 权重, 位置)
    taken: list[tuple[int, int]] = []  # 已采用的中文词在原文里的区间，重叠的短词不再重复计入

    def overlaps(start: int, end: int) -> bool:
        return any(start < stop and end > begin for begin, stop in taken)

    # 词库里的业务词直接在原文里找：分词把“报关单”拆开、或把“企业信用”并成一个词时都不漏。长词优先。
    lexicon_matches = []
    for lexicon, weight in ((SPECIFIC_STEMS, 3), (GENERIC_STEMS, 1)):
        for word, stems in lexicon.items():
            start = raw.find(word)
            if start >= 0:
                lexicon_matches.append((-len(word), start, word, stems, weight))
    lexicon_matches.sort()
    for _length, start, word, stems, weight in lexicon_matches:
        if overlaps(start, start + len(word)):
            continue
        taken.append((start, start + len(word)))
        found[word] = (stems, (word,), weight, start)

    for match in _ASCII_WORD.finditer(raw):
        word = match.group(0).lower().strip("_")
        parts = name_parts(word)
        if len(word) >= MIN_IDENTIFIER_LENGTH:
            found.setdefault(word, ((word,), (), 3, match.start()))
        for part in parts:
            if len(part) >= MIN_IDENTIFIER_LENGTH and part not in LAYER_PREFIXES:
                found.setdefault(part, ((part,), (), 3 if parts == (part,) else 2, match.start()))

    for word in _segment_han(raw):
        if len(word) < 2 or len(word) > 8 or word in QUERY_STOPWORDS or not _HAN_RUN.fullmatch(word):
            continue
        start = raw.find(word)
        if overlaps(start, start + len(word)):
            continue  # 词库里已有带字段缩写的词
        taken.append((start, start + len(word)))
        found.setdefault(word, ((), (word,), 3, start))

    ordered = sorted(found.items(), key=lambda item: item[1][3])
    concepts = [Concept(label, stems, han, weight, position)
                for position, (label, (stems, han, weight, _start)) in enumerate(ordered)]
    # 另有能对上字段缩写的主题词时，属性词与通用词降为弱线索，并排到主题词后面：先出现的主题词才算“问题的主题”。
    if any(concept.topic and concept.stems for concept in concepts):
        topics = sum(1 for concept in concepts if concept.topic)
        position = topics
        for index, concept in enumerate(concepts):
            if concept.topic:
                concepts[index] = replace(concept, order=sum(1 for other in concepts[:index] if other.topic))
            else:
                concepts[index] = replace(concept, weight=1, order=position)
                position += 1
    concepts = tuple(concepts)
    named: list[str] = []
    for candidate in _NAMED_TABLE.findall(raw):
        cleaned = candidate.strip("._")
        if cleaned and cleaned.casefold() not in {item.casefold() for item in named}:
            named.append(cleaned)
    return QueryTerms(concepts, tuple(named))


def expand_terms(terms: QueryTerms, hints: Sequence["KnowledgeHint"], limit: int = 8) -> QueryTerms:
    """用知识检索结果补匹配键：知识说“账册编号”是 ems_no，就把 ems 作为线索词。"""
    known = {stem for concept in terms.concepts for stem in concept.stems}
    extra: list[Concept] = []
    for hint in list(hints)[:limit]:
        for identifier in (hint.field, hint.table):
            if not identifier or not _ASCII_WORD.fullmatch(str(identifier)):
                continue
            for part in name_parts(identifier):
                if len(part) >= MIN_IDENTIFIER_LENGTH and part not in LAYER_PREFIXES and part not in known:
                    known.add(part)
                    extra.append(Concept(f"{part}←知识:{hint.field or hint.table}", (part,), (), 2,
                                         len(terms.concepts) + len(extra), "knowledge"))
    return QueryTerms((*terms.concepts, *extra), terms.named_tables) if extra else terms


# ---- 目录 ----

@dataclass
class CatalogColumn:
    name: str
    type: str = ""
    comment: str = ""
    is_partition: bool = False


def _clean(value: Any) -> str:
    return str(value or "").replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def pack_columns(columns: Iterable[Any]) -> str:
    """字段压成一段文本（每行：名称、类型、是否分区、注释），百万级字段也只占几十 MB。"""
    lines = []
    for column in columns:
        name = _clean(column.name)
        if name:
            lines.append("\t".join((name, column.type or "-", "1" if column.is_partition else "0", _clean(column.comment))))
    return "\n".join(lines)


def unpack_columns(text: str) -> tuple[CatalogColumn, ...]:
    columns: list[CatalogColumn] = []
    for line in text.split("\n"):
        pieces = line.split("\t", 3)
        if len(pieces) < 2 or not pieces[0]:
            continue
        columns.append(CatalogColumn(
            pieces[0], "" if pieces[1] == "-" else pieces[1], pieces[3] if len(pieces) > 3 else "",
            len(pieces) > 2 and pieces[2] == "1",
        ))
    return tuple(columns)


@dataclass
class KnowledgeHint:
    """离线业务知识里的一行：业务表名（对应物理表前的名字）、字段与释义。"""
    table: str
    field: str = ""
    meaning: str = ""
    data_type: str = ""


@dataclass
class TableDescription:
    """用户资料整理出的表业务描述。``physical`` 是人工关联到的物理表（针对当前数据源）；为空时按表名严格对应。"""
    name: str  # 资料里写的表名
    business_name: str = ""
    aliases: tuple[str, ...] = ()
    summary: str = ""
    grain: str = ""
    caliber: str = ""
    caveats: str = ""
    fields: tuple[tuple[str, str, str], ...] = ()  # （字段名, 含义, 代码）
    status: str = "draft"  # draft：模型整理、未经人工确认；confirmed：已确认
    physical: str = ""
    bindings: dict[str, str] = field(default_factory=dict)  # 数据源 ID → 人工关联的物理表


@dataclass
class CatalogTable:
    name: str
    comment: str = ""
    subject: str = ""
    columns_text: Optional[str] = None  # 压缩后的字段文本；None：字段名未知（索引未覆盖）
    column_count: int = 0
    partition_keys: tuple[str, ...] = ()
    size: Optional[int] = None
    modified: str = ""
    hints: list[KnowledgeHint] = field(default_factory=list)
    loaded: bool = False  # 结构来自用户载入的实测快照
    description: Optional[TableDescription] = None  # 用户资料整理出的业务描述
    field_notes: dict[str, tuple[str, str]] = field(default_factory=dict)  # 字段名（小写）→（业务释义, 代码）
    name_parts: frozenset = frozenset()
    parts: frozenset = frozenset()  # 字段名词元，建倒排索引用，建完即丢
    han: frozenset = frozenset()
    _columns: Optional[tuple[CatalogColumn, ...]] = field(default=None, repr=False)

    @property
    def fields_known(self) -> bool:
        return self.columns_text is not None

    @property
    def columns(self) -> Optional[tuple[CatalogColumn, ...]]:
        """成为候选表之后才会解析；全部表加起来只解析几十张。"""
        if self._columns is None and self.columns_text is not None:
            self._columns = unpack_columns(self.columns_text)
        return self._columns


@dataclass
class Catalog:
    source_label: str = ""
    schema: str = ""
    refreshed_at: str = ""
    tables: list[CatalogTable] = field(default_factory=list)
    unmatched_hints: list[KnowledgeHint] = field(default_factory=list)  # 知识里有、当前项目没有同名物理表
    by_name: dict[str, CatalogTable] = field(default_factory=dict, repr=False)
    _folded: dict[str, CatalogTable] = field(default_factory=dict, repr=False)
    column_postings: dict[str, tuple[int, ...]] = field(default_factory=dict, repr=False)  # 字段名词元 → 表
    name_postings: dict[str, tuple[int, ...]] = field(default_factory=dict, repr=False)  # 表名词元 → 表
    han_postings: dict[str, tuple[int, ...]] = field(default_factory=dict, repr=False)  # 中文二元组 → 表
    column_vocabulary: tuple[str, ...] = ()  # 全部字段名词元，供子串检索
    literal_vocabulary: frozenset = frozenset()  # 字段名里实际出现（不是缩写补全）的词元
    name_vocabulary: tuple[str, ...] = ()

    def finalize(self) -> "Catalog":
        """建倒排索引：初判时只碰命中的表，不逐张扫描全部表。"""
        self.by_name = {table.name: table for table in self.tables}
        self._folded = {table.name.casefold(): table for table in self.tables}
        columns: dict[str, list[int]] = {}
        names: dict[str, list[int]] = {}
        han: dict[str, list[int]] = {}
        for index, table in enumerate(self.tables):
            for part in table.parts:
                columns.setdefault(part, []).append(index)
            for part in table.name_parts:
                names.setdefault(part, []).append(index)
            for gram in table.han:
                han.setdefault(gram, []).append(index)
        self.column_postings = {key: tuple(value) for key, value in columns.items()}
        self.name_postings = {key: tuple(value) for key, value in names.items()}
        self.han_postings = {key: tuple(value) for key, value in han.items()}
        self.column_vocabulary = tuple(sorted(columns))
        self.name_vocabulary = tuple(sorted(names))
        for table in self.tables:  # 倒排索引建好后，逐表的词元集合不再需要
            table.parts = frozenset()
            table.han = frozenset()
        return self

    def locate_index(self, name: Any) -> Optional[int]:
        table = self.locate(name)
        return None if table is None else self.tables.index(table)

    def locate(self, name: Any) -> Optional[CatalogTable]:
        """完整名称优先；带项目前缀时取去掉前缀后唯一对应的表。"""
        text = str(name or "").strip()
        if not text:
            return None
        table = self.by_name.get(text) or self._folded.get(text.casefold())
        if table is not None:
            return table
        folded = text.casefold()
        matches = []
        if not matches and "." in folded:
            suffix = folded.rsplit(".", 1)[-1]
            matches = [item for item in self.tables if item.name.casefold().rsplit(".", 1)[-1] == suffix]
        return matches[0] if len(matches) == 1 else None

    def coverage(self) -> dict[str, int]:
        return {
            "tables": len(self.tables),
            "fields_known": sum(1 for table in self.tables if table.fields_known),
            "with_knowledge": sum(1 for table in self.tables if table.hints),
            "with_description": sum(1 for table in self.tables if table.description is not None),
            "confirmed_descriptions": sum(
                1 for table in self.tables if table.description is not None and table.description.status == "confirmed"),
        }

    def tables_with_text(self, terms: Sequence[str]) -> set[int]:
        """注释里同时含有某个词全部二元组的表。"""
        found: set[int] = set()
        for term in terms:
            postings = [self.han_postings.get(gram) for gram in _han_grams(term)]
            if not postings or any(item is None for item in postings):
                continue
            smallest = min(postings, key=len)
            others = [set(item) for item in postings if item is not smallest]
            found.update(index for index in smallest if all(index in other for other in others))
        return found


def infer_subject(name: str) -> str:
    """表的主题：去掉数仓分层前缀后的第一个词元（ods_cus_decl_d → cus），用于概览分组。"""
    parts = name_parts(name.split(".", 1)[-1])
    for part in parts:
        if part not in LAYER_PREFIXES:
            return part
    return parts[0] if parts else "other"


def type_family(value: Any) -> str:
    return str(value or "").strip().lower().split("(", 1)[0].strip()


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "y", "t")
    return bool(value)


def normalize_structure(value: Any) -> Optional[dict]:
    """统一成 {comment, size, modified, columns（压缩文本）, partition_keys}；读不出字段名时返回 None（表示未知）。"""
    if not isinstance(value, Mapping):
        return None
    raw_columns = value.get("columns")
    if value.get("error"):
        return None
    if isinstance(raw_columns, str):
        text = raw_columns if raw_columns.strip() else ""
    elif isinstance(raw_columns, (list, tuple)):
        columns: list[CatalogColumn] = []
        for item in raw_columns:
            if isinstance(item, Mapping):
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                columns.append(CatalogColumn(
                    name, type_family(item.get("type")), str(item.get("comment") or "")[:COMMENT_CHARS * 2],
                    bool(item.get("is_partition")),
                ))
            elif isinstance(item, (list, tuple)) and len(item) >= 2 and str(item[0] or "").strip():
                columns.append(CatalogColumn(
                    str(item[0]).strip(), type_family(item[1]),
                    str(item[2] or "")[:COMMENT_CHARS * 2] if len(item) > 2 else "",
                    _truthy(item[3]) if len(item) > 3 else False,
                ))
        text = pack_columns(columns)
    else:
        return None
    if not text:
        return None
    partitions = [pieces[0] for pieces in (line.split("\t", 3) for line in text.split("\n"))
                  if len(pieces) > 2 and pieces[2] == "1"]
    partitions.extend(str(key) for key in (value.get("partition_keys") or ()) if str(key))
    size = value.get("size", value.get("size_bytes"))
    return {
        "comment": _clean(value.get("comment"))[:COMMENT_CHARS * 4],
        "size": size if isinstance(size, int) and not isinstance(size, bool) and size > 0 else None,
        "modified": str(value.get("modified") or value.get("last_modified") or "")[:40],
        "columns": text,
        "partition_keys": tuple(dict.fromkeys(partitions)),
    }


def name_family(name: Any) -> tuple[str, ...]:
    """表名家族：去掉库名和分层前缀后的头两个词。同一家族的表多是同一业务对象的不同加工版本。"""
    parts = [part for part in _literal_parts(str(name or "").rsplit(".", 1)[-1]) if part not in LAYER_PREFIXES]
    return tuple(parts[:2])


def build_catalog(
    names: Sequence[str], structures: Mapping[str, Any] | None = None, hints: Sequence[KnowledgeHint] = (),
    source_label: str = "", schema: str = "", refreshed_at: str = "", loaded: Sequence[str] = (),
    descriptions: Sequence[TableDescription] = (),
) -> Catalog:
    """由表名全集、已知字段结构和知识提示组成目录；不访问任何数据源。"""
    structures = structures or {}
    hints = list(hints)
    own_descriptions = attach_descriptions([str(name) for name in names], descriptions)
    loaded_names = {str(name).strip() for name in loaded}
    aliases = match_physical_table_aliases([str(name) for name in names], [hint.table for hint in hints])
    business_to_physical = {business: physical for physical, business in aliases.items()}
    # 知识表名带 Project/Schema 前缀时同理：只在去掉前缀后与完整物理表名相等时对应，不做后缀相似匹配。
    unqualified = {}
    for name in names:
        folded = str(name).strip().strip("`\"[]").casefold()
        if "." not in folded and folded:
            unqualified[folded] = name
    for hint in hints:
        business = str(hint.table or "").strip()
        folded = business.casefold().rsplit(".", 1)[-1].strip("`\"[]")
        if business not in business_to_physical and "." in business and folded in unqualified:
            business_to_physical[business] = unqualified[folded]
    attached: dict[str, list[KnowledgeHint]] = {}
    for hint in hints:
        target = business_to_physical.get(hint.table)
        if target:
            attached.setdefault(target, []).append(hint)

    parts_cache: dict[str, tuple[str, ...]] = {}
    literal_parts: set[str] = set()

    def cached_parts(name: str) -> tuple[str, ...]:
        value = parts_cache.get(name)
        if value is None:
            value = _literal_parts(name)
            parts_cache[name] = value
            literal_parts.update(value)
        return _with_aliases(value)

    tables: list[CatalogTable] = []
    for raw_name in names:
        name = str(raw_name or "").strip()
        if not name:
            continue
        structure = normalize_structure(structures.get(name))
        name_tokens = frozenset(name_parts(name.rsplit(".", 1)[-1]))
        parts: set[str] = set()
        comments: list[str] = []
        column_count = 0
        if structure is not None:
            comments.append(structure["comment"][:COMMENT_INDEX_CHARS * 2])
            for line in structure["columns"].split("\n"):
                pieces = line.split("\t", 3)
                if len(pieces) < 2 or not pieces[0]:
                    continue
                column_count += 1
                parts.update(cached_parts(pieces[0]))
                comments.append(pieces[0])  # 中文名的字段靠这里进释义索引；英文名取不出二元组
                if len(pieces) > 3 and pieces[3]:
                    comments.append(pieces[3][:COMMENT_INDEX_CHARS])
        own_hints = attached.get(name, [])[:50]
        for hint in own_hints:
            comments.extend((hint.meaning[:COMMENT_INDEX_CHARS], hint.field[:COMMENT_INDEX_CHARS]))
        table_description = own_descriptions.get(name)
        if table_description is not None:
            comments.extend(description_index_text(table_description))
        tables.append(CatalogTable(
            name=name,
            comment=structure["comment"] if structure else "",
            subject=infer_subject(name),
            columns_text=structure["columns"] if structure else None,
            column_count=column_count,
            partition_keys=structure["partition_keys"] if structure else (),
            size=structure["size"] if structure else None,
            modified=structure["modified"] if structure else "",
            hints=own_hints,
            loaded=name in loaded_names,
            description=table_description,
            field_notes=description_field_notes(table_description),
            name_parts=name_tokens,
            parts=frozenset(parts),
            han=frozenset(_han_grams(" ".join(comments))),
        ))
    return Catalog(
        source_label=source_label, schema=schema, refreshed_at=refreshed_at, tables=tables,
        unmatched_hints=[hint for hint in hints if hint.table not in business_to_physical][:200],
        literal_vocabulary=frozenset(literal_parts),
    ).finalize()


# ---- 索引文件（账户目录下的 JSON，后端与模型代码共用） ----

def empty_index(source: Optional[Mapping[str, Any]] = None) -> dict:
    return {
        "version": 1,
        "source": dict(source or {}),
        "names": [],
        "names_fetched_at": "",
        "snapshot_refreshed_at": "",
        "structures": {},
        "failed": {},
        "progress": {},
        "loaded": [],  # 结构来自用户载入的实测快照（“当前可用数据知识”）的表
    }


def load_index(path: Any) -> Optional[dict]:
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        return None
    try:
        with path.open(encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("structures"), dict) or not isinstance(data.get("names"), list):
        return None
    data.setdefault("failed", {})
    data.setdefault("progress", {})
    data.setdefault("loaded", [])
    data["loaded"] = [str(name) for name in data["loaded"] if isinstance(name, str)]
    data["names"] = [str(name) for name in data["names"]]
    # 读不出字段名的条目视为未知，下次补齐时重读。
    data["structures"] = {name: value for name, value in data["structures"].items() if _structure_is_well_formed(value)}
    return data


def index_structure(structure: Mapping[str, Any]) -> Optional[dict]:
    normalized = normalize_structure(structure)
    if normalized is None:
        return None
    return {
        "comment": normalized["comment"],
        "size": normalized["size"],
        "modified": normalized["modified"],
        "columns": normalized["columns"],
    }


def _structure_is_well_formed(value: Any) -> bool:
    return (isinstance(value, dict) and isinstance(value.get("columns"), str) and bool(value["columns"].strip())
            and "\t" in value["columns"])


def index_progress(index: Mapping[str, Any]) -> dict:
    names = [str(name) for name in index.get("names") or ()]
    structures = index.get("structures") or {}
    known = sum(1 for name in names if name in structures)
    progress = dict(index.get("progress") or {})
    progress.update({
        "total": len(names), "fields_known": known,
        "coverage": round(known / len(names), 4) if names else 0.0,
        "failed": len(index.get("failed") or {}),
        "names_fetched_at": str(index.get("names_fetched_at") or ""),
    })
    return progress


def index_apply_snapshot(index: dict, snapshot: Mapping[str, Any]) -> int:
    """把“当前可用数据知识”等实测快照并入索引；返回新增或更新的表数。"""
    changed = 0
    names = set(index["names"])
    for table in snapshot.get("tables") or ():
        if not isinstance(table, Mapping):
            continue
        name = str(table.get("name") or "").strip()
        packed = index_structure(table)
        if not name or packed is None:
            continue
        names.add(name)
        if index["structures"].get(name) != packed:
            index["structures"][name] = packed
            changed += 1
    index["names"] = sorted(names, key=str.casefold)
    index["loaded"] = sorted((set(index.get("loaded") or ()) | {
        str(table.get("name") or "").strip() for table in snapshot.get("tables") or () if isinstance(table, Mapping)
    }) & set(index["names"]), key=str.casefold)
    refreshed_at = str(snapshot.get("refreshed_at") or "")
    if refreshed_at > str(index.get("snapshot_refreshed_at") or ""):
        index["snapshot_refreshed_at"] = refreshed_at
    return changed


def merge_index(older: Mapping[str, Any], newer: Mapping[str, Any]) -> dict:
    """合并两份索引（多个进程各自补齐时用）；同一张表以 newer 为准。"""
    names = {str(name) for name in (*(older.get("names") or ()), *(newer.get("names") or ()))}
    merged = empty_index({**dict(older.get("source") or {}), **dict(newer.get("source") or {})})
    merged["names"] = sorted(names, key=str.casefold)
    merged["names_fetched_at"] = max(str(older.get("names_fetched_at") or ""), str(newer.get("names_fetched_at") or ""))
    merged["snapshot_refreshed_at"] = max(
        str(older.get("snapshot_refreshed_at") or ""), str(newer.get("snapshot_refreshed_at") or "")
    )
    merged["structures"] = {**dict(older.get("structures") or {}), **dict(newer.get("structures") or {})}
    merged["loaded"] = sorted({*(older.get("loaded") or ()), *(newer.get("loaded") or ())}, key=str.casefold)
    merged["failed"] = {**dict(older.get("failed") or {}), **dict(newer.get("failed") or {})}
    merged["progress"] = {**dict(older.get("progress") or {}), **dict(newer.get("progress") or {})}
    return merged


def file_stamp(path: Any) -> Optional[tuple]:
    try:
        status = Path(path).stat()
    except OSError:
        return None
    return (status.st_mtime_ns, status.st_size)


def write_index(path: Any, index: Mapping[str, Any]) -> None:
    """原子写入：先写临时文件再替换，读的一方不会看到半截文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(index)
    payload["progress"] = {**dict(payload.get("progress") or {}),
                           "last_saved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
    os.replace(temporary, path)


def save_index(path: Any, index: Mapping[str, Any]) -> dict:
    """与磁盘上的索引合并后写入，避免覆盖别的进程刚补上的表；返回最终写入的内容。"""
    path = Path(path)
    final = merge_index(load_index(path) or {}, index)
    write_index(path, final)
    return final


def catalog_from_index(
    index: Mapping[str, Any], hints: Sequence[KnowledgeHint] = (), descriptions: Sequence[TableDescription] = (),
) -> Catalog:
    source = index.get("source") or {}
    return build_catalog(
        index.get("names") or (), index.get("structures") or {}, hints,
        source_label=str(source.get("label") or ""), schema=str(source.get("schema") or ""),
        refreshed_at=str(index.get("names_fetched_at") or ""), loaded=index.get("loaded") or (),
        descriptions=descriptions,
    )


# ---- 表业务描述：对应到物理表、进检索索引、读写 knowledge.json ----

def _plain_name(value: Any) -> str:
    return str(value or "").strip().strip("`\"[] ").casefold()


def attach_descriptions(names: Sequence[str], descriptions: Sequence[TableDescription]) -> dict[str, TableDescription]:
    """表描述对应到物理表：人工关联优先；否则只认完整名称相等，或去掉 Project/Schema 前缀后唯一相等。"""
    by_folded = {_plain_name(name): str(name) for name in names if str(name).strip()}
    unqualified: dict[str, list[str]] = {}
    for name in by_folded.values():
        unqualified.setdefault(_plain_name(name).rsplit(".", 1)[-1], []).append(name)
    attached: dict[str, TableDescription] = {}
    for item in descriptions:
        target = by_folded.get(_plain_name(item.physical), "") if item.physical else ""
        if not target:
            folded = _plain_name(item.name)
            target = by_folded.get(folded, "")
            if not target:
                candidates = unqualified.get(folded.rsplit(".", 1)[-1], [])
                target = candidates[0] if len(candidates) == 1 else ""
        if not target:
            continue
        current = attached.get(target)
        if current is None or (item.status == "confirmed" and current.status != "confirmed"):
            attached[target] = item
    return attached


def for_source(descriptions: Sequence[TableDescription], source_id: Any) -> list[TableDescription]:
    """给某个数据源用的一份：带上它在这个数据源上人工关联的物理表。"""
    key = str(source_id or "")
    return [replace(item, physical=str(item.bindings.get(key) or "")) for item in descriptions]


def description_index_text(item: TableDescription) -> list[str]:
    """进检索索引的文字：业务名、别名、各项说明、字段名与释义。每段截短，免得少数长描述撑大索引。"""
    pieces = [item.business_name, *item.aliases, item.summary, item.grain, item.caliber, item.caveats]
    for name, meaning, codes in item.fields:
        pieces.extend((name, meaning, codes))
    return [_clean(piece)[:COMMENT_INDEX_CHARS * 3] for piece in pieces if piece]


def description_field_notes(item: Optional[TableDescription]) -> dict[str, tuple[str, str]]:
    if item is None:
        return {}
    return {_clean(name).casefold(): (meaning, codes) for name, meaning, codes in item.fields if _clean(name)}


def description_content(item: TableDescription) -> dict[str, Any]:
    return {
        "name": item.name, "business_name": item.business_name, "aliases": list(item.aliases),
        "summary": item.summary, "grain": item.grain, "caliber": item.caliber, "caveats": item.caveats,
        "fields": [{"name": name, "meaning": meaning, "codes": codes} for name, meaning, codes in item.fields],
    }


_DESCRIPTION_PARTS_ZH = (
    ("business_name", "业务名"), ("summary", "摘要"), ("grain", "粒度"), ("caliber", "口径"), ("caveats", "注意事项"),
)
_DESCRIPTION_PARTS_EN = (
    ("business_name", "Business name"), ("summary", "Summary"), ("grain", "Grain"), ("caliber", "Caliber"), ("caveats", "Caveats"),
)


def description_state(item: TableDescription, english: bool = False) -> str:
    if item.status == "confirmed":
        return "已确认" if not english else "confirmed"
    return "待确认：模型整理，未经人工确认" if not english else "draft: organized by the model, not yet reviewed"


def description_lines(item: Optional[TableDescription], english: bool = False) -> list[str]:
    """完整的业务描述（给 describe_table 用）。"""
    if item is None:
        return []
    parts = _DESCRIPTION_PARTS_EN if english else _DESCRIPTION_PARTS_ZH
    title = (f"业务描述（{description_state(item, english)}；资料里写作 {item.name}" if not english
             else f"Business description ({description_state(item, english)}; written {item.name} in the material)")
    if item.aliases:
        title += ("；别名：" if not english else "; aliases: ") + ("、" if not english else ", ").join(item.aliases)
    lines = [title + ("）" if not english else ")")]
    colon = ": " if english else "："
    lines += [f"{label}{colon}{getattr(item, key)}" for key, label in parts if getattr(item, key)]
    if item.fields:
        pieces = []
        for name, meaning, codes in item.fields:
            piece = f"{name}{colon}{meaning or '—'}"
            if codes:
                piece += f" ({codes})" if english else f"（代码：{codes}）"
            pieces.append(piece)
        lines.append(("Field meanings" if english else "字段释义") + colon + ("; " if english else "；").join(pieces))
    return lines


def description_brief(item: TableDescription, english: bool = False) -> str:
    """固定预算的上下文里只放一句摘要与粒度；完整内容让模型用 describe_table 看。"""
    colon = ": " if english else "："
    table = item.physical or item.name
    parts = _DESCRIPTION_PARTS_EN if english else _DESCRIPTION_PARTS_ZH
    pieces = [label + colon + getattr(item, key) for key, label in parts
              if key != "business_name" and getattr(item, key)]
    head = ("业务描述（{}）".format(description_state(item, english)) if not english
            else "Business description ({})".format(description_state(item, english)))
    if item.business_name:
        head += ("，业务名：" if not english else ", business name: ") + item.business_name
    tail = ("；完整描述用 describe_table('{}') 查看".format(table) if not english
            else "; call describe_table('{}') for the full text".format(table))
    joined = "；".join(pieces) if not english else "; ".join(pieces)
    return head + colon + _cut(_clean(joined), DESCRIPTION_CHARS) + tail


def description_hit(item: Optional[TableDescription], needle: str, hits: Any) -> str:
    """检索页的证据：业务名、别名或某项说明里对上了检索词。"""
    if item is None:
        return ""
    for piece in (item.business_name, *item.aliases, item.summary, item.grain, item.caliber, item.caveats):
        if piece and hits(piece):
            return "表描述：" + _cut(piece, 60)
    for _name, meaning, _codes in item.fields:
        if meaning and hits(meaning):
            return "表描述：" + _cut(meaning, 60)
    return ""


def description_to_row(item: TableDescription) -> list:
    return [item.name, item.business_name, list(item.aliases), item.summary, item.grain, item.caliber, item.caveats,
            [list(field) for field in item.fields], item.status, item.physical]


def description_from_row(row: Sequence[Any]) -> TableDescription:
    def text(index: int) -> str:
        return str(row[index]) if index < len(row) and isinstance(row[index], str) else ""

    aliases = row[2] if len(row) > 2 and isinstance(row[2], list) else []
    fields = row[7] if len(row) > 7 and isinstance(row[7], list) else []
    return TableDescription(
        name=str(row[0] or ""), business_name=text(1),
        aliases=tuple(str(alias)[:60] for alias in aliases[:10] if str(alias).strip()),
        summary=text(3), grain=text(4), caliber=text(5), caveats=text(6),
        fields=tuple((str(field[0] or ""), str(field[1] or ""), str(field[2] or "")) for field in fields[:300]
                     if isinstance(field, (list, tuple)) and len(field) == 3 and str(field[0] or "").strip()),
        status="confirmed" if len(row) > 8 and row[8] == "confirmed" else "draft",
        physical=str(row[9]) if len(row) > 9 and isinstance(row[9], str) else "",
    )


def hints_from_rows(rows: Any) -> list[KnowledgeHint]:
    return [KnowledgeHint(str(row[0] or ""), str(row[1] or ""), str(row[3] or ""), str(row[2] or ""))
            for row in rows or () if isinstance(row, (list, tuple)) and len(row) >= 4 and str(row[0] or "").strip()][:50_000]


def knowledge_payload(entries: Sequence[KnowledgeHint], descriptions: Sequence[TableDescription] = ()) -> dict:
    """knowledge.json 的第 2 版：字典，另带表描述。第 1 版是四元组的列表，读取时两种都认。"""
    return {
        "version": 2,
        "entries": [[hint.table, hint.field, hint.data_type, hint.meaning] for hint in entries[:50_000]],
        "descriptions": [description_to_row(item) for item in descriptions[:50_000]],
    }


def parse_knowledge(payload: Any) -> tuple[list[KnowledgeHint], list[TableDescription]]:
    if isinstance(payload, list):
        return hints_from_rows(payload), []
    if not isinstance(payload, Mapping):
        return [], []
    return (hints_from_rows(payload.get("entries")),
            [description_from_row(row) for row in payload.get("descriptions") or () if isinstance(row, (list, tuple))])


# ---- 初判与验证 ----

@dataclass
class Candidate:
    table: CatalogTable
    score: float = 0  # 宽度归一后的分数，只用于排序
    concepts: int = 0  # 命中的不同业务概念数
    field_hits: list[tuple[CatalogColumn, list[str]]] = field(default_factory=list)  # 命中的字段 → 业务词
    name_hits: list[str] = field(default_factory=list)
    text_hits: list[str] = field(default_factory=list)  # 只在表注释或知识释义里命中的业务词
    notes: list[str] = field(default_factory=list)

    @property
    def hit_field_names(self) -> list[str]:
        return [column.name for column, _labels in self.field_hits]


def _column_hits(table: CatalogTable, concepts: Sequence[Concept]) -> list[tuple[CatalogColumn, list[str]]]:
    labels: dict[int, list[str]] = {}
    columns = table.columns or ()
    indexes = [frozenset(name_parts(column.name)) for column in columns]
    grams = [frozenset(_han_grams(column.comment)) for column in columns]
    for concept in concepts:
        stems = frozenset(concept.stems)
        if not stems and not concept.han:
            continue
        for position, column in enumerate(columns):
            hit = bool(stems & indexes[position]) or any(
                all(gram in grams[position] for gram in _han_grams(term)) for term in concept.han
            )
            if hit:
                bucket = labels.setdefault(position, [])
                if concept.label not in bucket:
                    bucket.append(concept.label)
    return [(columns[position], bucket) for position, bucket in sorted(labels.items(), key=lambda item: (-len(item[1]), item[0]))]


def select_candidates(catalog: Catalog, terms: QueryTerms, limit: int = DEFAULT_CANDIDATES) -> list[Candidate]:
    """第一步：先在全部表里按字段名初判。每张候选带命中的字段名和证据，没有任何具体命中时不返回表。"""
    tables = catalog.tables
    count = len(tables)
    score = [0.0] * count
    specific = [0.0] * count
    concepts_hit = [0] * count
    text_only: list[set[str]] = [set() for _ in range(count)]
    name_labels: list[list[str]] = [[] for _ in range(count)]
    lead_field_hit = [False] * count  # 命中问题开头两个业务概念的字段
    for concept in terms.concepts:
        field_tables: set[int] = set()
        name_tables: set[int] = set()
        for stem in concept.stems:
            field_tables.update(catalog.column_postings.get(stem, ()))
            name_tables.update(catalog.name_postings.get(stem, ()))
        han_tables = catalog.tables_with_text(concept.han)
        for index in field_tables | han_tables | name_tables:
            gain = int(((12 if index in field_tables else 0) + (10 if index in han_tables else 0)
                        + (8 if index in name_tables else 0)) * concept.bonus * concept.weight)
            score[index] += gain
            if concept.weight < 2:
                continue
            specific[index] += gain
            concepts_hit[index] += 1
            if index in name_tables:
                name_labels[index].append(concept.label)
            if index not in field_tables and index not in name_tables:
                text_only[index].add(concept.label)
            if concept.weight >= 2 and concept.order < 2 and index in field_tables:
                lead_field_hit[index] = True
    documented = [bool(table.hints) or table.loaded or table.description is not None for table in tables]  # 有知识释义、表描述，或载入过结构
    for index, table in enumerate(tables):
        score[index] += min(4 * len(table.hints), 12) + (4 if table.description is not None else 0)
    for named in terms.named_tables:
        index = catalog.locate_index(named)
        if index is not None:
            score[index] += 300
            specific[index] += 300
            concepts_hit[index] += 3
            lead_field_hit[index] = True

    # 只沾一个旁支词的表（例如问题问“企业名称”，它只有 port_name）不进候选。
    pool = [index for index in range(count) if specific[index] > 0 and (concepts_hit[index] >= 2 or lead_field_hit[index])]
    if not pool:
        return []

    def rank(index: int) -> float:
        # 宽表天然更容易命中：按字段数做轻微归一，窄表不因此被挤到后面。
        width = tables[index].column_count
        return score[index] / (1 + math.log10(1 + width / 40.0))

    # 同样命中时，已有知识释义的表排在前面；再按得分，最后按名称。
    ranked = sorted(pool, key=lambda index: (-concepts_hit[index], -documented[index], -rank(index), tables[index].name.casefold()))
    # 两万张表里常有成百上千张字段雷同的表：按表名家族轮流取，先让每个家族露面一张，再取第二张，
    # 免得名额被同一家族占满。顺序仍按得分。
    families: dict[tuple[str, ...], list[int]] = {}
    for index in ranked:
        families.setdefault(name_family(tables[index].name), []).append(index)
    seats: list[int] = []
    for round_index in range(limit):
        for members in families.values():
            if round_index < len(members):
                seats.append(members[round_index])
                if len(seats) >= limit:
                    break
        if len(seats) >= limit:
            break
    chosen: list[Candidate] = []
    for index in seats:
        table = tables[index]
        if table.fields_known:
            field_hits = _column_hits(table, terms.concepts)
            score[index] += 2 * min(sum(max(len(labels) - 1, 0) for _column, labels in field_hits), 12)
        else:
            field_hits = []
        chosen.append(Candidate(
            table=table, score=rank(index), concepts=concepts_hit[index], field_hits=field_hits,
            name_hits=name_labels[index], text_hits=sorted(text_only[index]), notes=verification_notes(table),
        ))
    chosen.sort(key=lambda item: (-item.concepts, -documented[catalog.tables.index(item.table)], -item.score,
                                 item.table.name.casefold()))
    return chosen


def verification_notes(table: CatalogTable) -> list[str]:
    """第二步要核对的事实：分区、时间字段、数值字段；字段未知时如实说明。"""
    if not table.fields_known:
        return ["fields_unknown"]
    notes: list[str] = []
    if table.partition_keys:
        notes.append("partition:" + ",".join(table.partition_keys))
    time_fields = [
        column.name for column in table.columns or ()
        if (type_family(column.type) in TIME_TYPES
            or (bool(set(name_parts(column.name)) & TIME_PARTS) and not column.is_partition))
    ][:3]
    if time_fields:
        notes.append("time:" + ",".join(time_fields))
    measures = sum(1 for column in table.columns or () if type_family(column.type) in NUMERIC_TYPES)
    if measures:
        notes.append(f"measures:{measures}")
    return notes


@dataclass(frozen=True)
class JoinColumn:
    name: str
    type_family: str
    tables: tuple[str, ...]


def infer_join_columns(catalog: Catalog, names: Sequence[str], max_tables: int = 12) -> list[JoinColumn]:
    """给定表之间同名、类型兼容的字段。只是推断，须在取数前核对。"""
    holders: dict[tuple[str, str], list[str]] = {}
    for name in names:
        table = catalog.by_name.get(name)
        if table is None or not table.fields_known:
            continue
        seen: set[tuple[str, str]] = set()
        for column in table.columns or ():
            folded = column.name.casefold()
            if folded in GENERIC_JOIN_COLUMNS or len(folded) < 3:
                continue
            key = (folded, type_family(column.type))
            if key in seen:
                continue
            seen.add(key)
            holders.setdefault(key, []).append(name)
    joins = [JoinColumn(key[0], key[1], tuple(tables)) for key, tables in holders.items() if 1 < len(tables) <= max_tables]
    return sorted(joins, key=lambda item: (-len(item.tables), item.name, item.type_family))


# ---- 模型运行期的查表函数（只读本地目录） ----

def describe_table(catalog: Catalog, name: str, fields: Optional[str] = None) -> str:
    """某张表的全部字段（名称、类型、是否分区、注释）；``fields`` 为子串过滤。"""
    table = catalog.locate(name)
    if table is None:
        return (f"表目录里没有唯一对应的“{name}”。可先用 search_tables(\"关键词\") 按字段名查找；"
                "名称可能不在当前项目，或字段名尚未索引。")
    head = [f"表 {table.name}" + (f"（{table.comment}）" if table.comment else "")
            + f"，{table.column_count} 个字段" + (f"，分区 {'、'.join(table.partition_keys)}" if table.partition_keys else "")]
    head += description_lines(table.description)
    if not table.fields_known:
        return "\n".join([*head, "字段名尚未索引，无法列出；索引在后台补齐，可稍后再查。"])
    needle = str(fields or "").strip().casefold()
    lines = [_field_line(column, (), table.field_notes.get(column.name.casefold())) for column in table.columns or ()
             if not needle or needle in column.name.casefold() or needle in column.comment.casefold()
             or needle in "".join(table.field_notes.get(column.name.casefold(), ("", ""))).casefold()]
    if needle:
        head.append(f"只列出名称或注释含“{fields}”的 {len(lines)} 个字段：")
    return "\n".join([*head, *lines])


def _column_keys(table: CatalogTable) -> Iterator[tuple[str, str, str]]:
    """逐个产出（名称、类型、是否分区），不构造字段对象。"""
    for line in (table.columns_text or "").split("\n"):
        pieces = line.split("\t", 3)
        if len(pieces) >= 2 and pieces[0]:
            yield pieces[0], "" if pieces[1] == "-" else pieces[1], pieces[2] if len(pieces) > 2 else "0"


def related_tables(catalog: Catalog, name: str, limit: int = 10) -> str:
    table = catalog.locate(name)
    if table is None or not table.fields_known:
        return f"“{name}”不在表目录里，或字段名尚未索引。"
    wanted = {(column_name.casefold(), type_family(column_type)) for column_name, column_type, _flag in _column_keys(table)
              if column_name.casefold() not in GENERIC_JOIN_COLUMNS and len(column_name.casefold()) >= 3}
    holders: dict[tuple[str, str], list[str]] = {key: [table.name] for key in wanted}
    for other in catalog.tables:
        if other is table or not other.fields_known:
            continue
        seen: set[tuple[str, str]] = set()
        for column_name, column_type, _flag in _column_keys(other):
            key = (column_name.casefold(), type_family(column_type))
            if key in wanted and key not in seen:
                seen.add(key)
                holders[key].append(other.name)
    lines = [f"与 {table.name} 有同名同类型字段的表（推断，未验证，取数前须核对）："]
    ranked = sorted(holders, key=lambda item: (-len(holders[item]), item[0]))[: max(1, min(int(limit or 10), 30))]
    for key in ranked:
        if len(holders[key]) > 1:
            lines.append(f"- {key[0]} {key[1]}：{'、'.join(holders[key][1:])}")
    return "\n".join(lines) if len(lines) > 1 else lines[0] + "\n没有找到同名字段。"


def search_tables(catalog: Catalog, keyword: str = "", domain: Optional[str] = None, limit: int = 20) -> str:
    """按字段名、表名、注释、知识释义查找；``domain`` 为主题过滤。"""
    limit = max(1, min(int(limit or 20), 100))
    if domain:
        folded = str(domain).strip().casefold()
        pool = [item for item in catalog.tables if folded in item.subject.casefold() or folded in item.name.casefold()]
        listing = "\n".join(
            f"- {item.name}" + (f"（{_cut(item.comment, 30)}）" if item.comment else "")
            + (f" | {item.column_count} 字段" if item.fields_known else " | 字段未知")
            for item in pool[:limit]
        ) or "（没有这个主题的表；主题见上下文里的“主题概览”。）"
        return f"主题 {domain} 共 {len(pool)} 张表，列出 {min(limit, len(pool))} 张：\n{listing}"
    terms = tokenize_query(keyword)
    if terms.empty:
        return "请给出字段名、表名或业务词，例如 search_tables(\"decl_no\") 或 search_tables(\"报关单\")。"
    chosen = select_candidates(catalog, terms, limit)
    if not chosen:
        return (f"没有字段名、表名、注释或知识释义与“{keyword}”对应的表。"
                "可换用更具体的字段名或业务词，或用 search_tables(domain=…) 按主题浏览。")
    lines = [f"与“{keyword}”最相关的 {len(chosen)} 张表（按字段名匹配排序；未经验证）："]
    for candidate in chosen:
        lines.append(
            f"- {candidate.table.name}" + (f"（{_cut(candidate.table.comment, 30)}）" if candidate.table.comment else "")
            + " | " + ("、".join(candidate.hit_field_names[:8]) if candidate.hit_field_names else "无字段名直接命中")
            + (f" | 表名命中：{'、'.join(candidate.name_hits[:4])}" if candidate.name_hits else "")
            + (" | 字段未知" if not candidate.table.fields_known else "")
        )
    return "\n".join(lines)


# ---- 组合检索（界面与模型共用同一套写法） ----

SCOPE_LABELS = {"table": "表名含", "field": "字段含", "meaning": "释义含", "": "含"}
_SCOPE_PREFIX = re.compile(
    r"^\s*(表名|表|字段|列|释义|注释|含义|table|field|column|comment|meaning)\s*[:：]\s*", re.IGNORECASE,
)
_SCOPE_NAMES = {
    "表名": "table", "表": "table", "table": "table", "字段": "field", "列": "field", "field": "field", "column": "field",
    "释义": "meaning", "注释": "meaning", "含义": "meaning", "comment": "meaning", "meaning": "meaning",
}
_SEARCH_TOKEN = re.compile(r'\s*(\(|\)|&&|\|\||"[^"\n]*"|“[^”\n]*”|[^\s()]+)')
_AND_WORDS = frozenset(("and", "&&", "并且", "且", "与"))
_OR_WORDS = frozenset(("or", "||", "或者", "或"))
_ASCII_HINT = re.compile(r"[a-z0-9_]")


@dataclass(frozen=True)
class SearchLeaf:
    text: str
    scope: str = ""  # "" | table | field | meaning
    quoted: bool = False


def _search_tokens(query: str) -> list[tuple[str, Any]]:
    """切成 (类型, 内容)：括号、and/or/not，或 (term, SearchLeaf)。

    中文习惯不打空格，“并且”“或者”两侧自动补上；`并且`/`AND`/空格 是并且，`或者`/`OR`/`|` 是或者，
    `-词`/`NOT` 是排除，`表:`/`字段:`/`释义:` 限定范围，引号里按原样找。
    """
    text = str(query or "").replace("并且", " 并且 ").replace("或者", " 或者 ")
    text = re.sub(r"(?<!\|)\|(?!\|)", " OR ", text)
    tokens: list[tuple[str, Any]] = []
    for match in _SEARCH_TOKEN.finditer(text):
        token = match.group(1).strip()
        if not token:
            continue
        lowered = token.lower()
        if token in ("(", ")"):
            tokens.append((token, None))
        elif lowered in _AND_WORDS or token == "*":
            tokens.append(("and", None))
        elif lowered in _OR_WORDS:
            tokens.append(("or", None))
        elif lowered == "not":
            tokens.append(("not", None))
        else:
            if token.startswith("-") and len(token) > 1 and not token[1].isdigit() and token[1] not in "-(":
                tokens.append(("not", None))
                token = token[1:]
            elif token.startswith("+") and len(token) > 1:
                token = token[1:]
            quoted = (len(token) > 1 and token[0] == token[-1] == '"') or (
                len(token) > 1 and token[0] == "“" and token[-1] == "”")
            if quoted:
                token = token[1:-1].strip()
                if not token:
                    continue
                tokens.append(("term", SearchLeaf(token, "", True)))
                continue
            scope_match = _SCOPE_PREFIX.match(token)
            scope = _SCOPE_NAMES.get(scope_match.group(1).lower(), "") if scope_match else ""
            rest = token[scope_match.end():] if scope_match else token
            if not rest:
                raise ValueError(f"“{scope_match.group(1)}:”后面没有检索词")
            tail_quoted = len(rest) > 1 and rest[0] == rest[-1] == '"'
            tokens.append(("term", SearchLeaf(rest[1:-1].strip() if tail_quoted else rest, scope, tail_quoted)))
    return tokens


def _parse_search(tokens: list[tuple[str, Any]]) -> Any:
    def operand_start(index: int) -> bool:
        return index < len(tokens) and tokens[index][0] in ("term", "not", "(")

    def parse_or(index: int, depth: int) -> tuple[Any, int]:
        node, index = parse_and(index, depth)
        while index < len(tokens) and tokens[index][0] == "or":
            right, index = parse_and(index + 1, depth)
            node = ("or", node, right)
        return node, index

    def parse_and(index: int, depth: int) -> tuple[Any, int]:
        node, index = parse_not(index, depth)
        while index < len(tokens) and (tokens[index][0] == "and" or operand_start(index)):
            if tokens[index][0] == "and":
                index += 1
            right, index = parse_not(index, depth)
            node = ("and", node, right)
        return node, index

    def parse_not(index: int, depth: int) -> tuple[Any, int]:
        if index < len(tokens) and tokens[index][0] == "not":
            inner, index = parse_not(index + 1, depth)
            return ("not", inner), index
        return parse_primary(index, depth)

    def parse_primary(index: int, depth: int) -> tuple[Any, int]:
        if index >= len(tokens):
            raise ValueError("检索条件不完整：运算符后面缺少检索词")
        kind, value = tokens[index]
        if kind == "term":
            return ("term", value), index + 1
        if kind == "(":
            if depth >= 8:
                raise ValueError("括号嵌套太深")
            node, index = parse_or(index + 1, depth + 1)
            if index >= len(tokens) or tokens[index][0] != ")":
                raise ValueError("括号没有成对")
            return node, index + 1
        raise ValueError("检索条件不完整：运算符后面缺少检索词")

    node, position = parse_or(0, 0)
    if position < len(tokens):
        raise ValueError("括号没有成对" if tokens[position][0] == ")" else "无法识别的检索写法")
    return node


def parse_search(query: Any) -> Any:
    """把检索式解析成树；写法有误时抛 ValueError 并说明原因。空串返回 None。"""
    tokens = _search_tokens(query)
    return _parse_search(tokens) if tokens else None


def describe_search(node: Any) -> str:
    kind = node[0]
    if kind == "term":
        leaf = node[1]
        return f"{SCOPE_LABELS[leaf.scope]} " + (f"“{leaf.text}”" if leaf.quoted else leaf.text)
    if kind == "not":
        return f"排除（{describe_search(node[1])}）"

    def wrap(child: Any) -> str:
        text = describe_search(child)
        return f"（{text}）" if child[0] == "or" and kind == "and" else text

    return wrap(node[1]) + (" 并且 " if kind == "and" else " 或者 ") + wrap(node[2])


def tables_matching_fields(catalog: Catalog, text: Any) -> frozenset:
    """字段名（或字段注释）对得上这个词的表，不做同义词扩展。"""
    return _leaf_tables(catalog, SearchLeaf(str(text or "").strip(), "field"), False)


def search_has_operators(query: Any) -> bool:
    """检索式里是否用了组合写法（并且/或者/括号/限定/排除/引号）。写法有误时抛 ValueError。"""
    tokens = _search_tokens(query)
    if any(kind != "term" for kind, _value in tokens):
        return True
    return any(leaf.scope or leaf.quoted for _kind, leaf in tokens if _kind == "term")


def text_tokens(text: Any) -> frozenset:
    """自由文本的匹配词元：标识符词元、小写整词与中文二元组。"""
    raw = str(text or "")
    tokens = set(name_parts(raw))
    tokens.update(match.group(0).lower() for match in _ASCII_WORD.finditer(raw) if len(match.group(0)) >= 2)
    tokens.update(_han_grams(raw))
    return frozenset(token for token in tokens if len(token) >= 2)


_ALIAS_TARGETS = frozenset(PART_ALIASES.values())


def _vocabulary_tables(
    vocabulary: Sequence[str], postings: Mapping[str, tuple[int, ...]], needle: str, literal: frozenset,
) -> set[int]:
    """按词元做子串匹配。缩写补全出来的全称（no → number）不算字面命中，除非字段名里真的有这个词。"""
    found: set[int] = set()
    for part in vocabulary:
        if needle in part and (part not in _ALIAS_TARGETS or part in literal):
            posting = postings.get(part)
            if posting:
                found.update(posting)
    return found


def _lexicon_stems(text: str) -> tuple[str, ...]:
    return SPECIFIC_STEMS.get(text) or GENERIC_STEMS.get(text) or ()


def _leaf_tables(catalog: Catalog, leaf: SearchLeaf, expand: bool) -> frozenset[int]:
    text = leaf.text.strip()
    if not text:
        return frozenset()
    folded = text.casefold()
    has_ascii = bool(_ASCII_HINT.search(folded))
    has_han = bool(_HAN_RUN.search(text))
    scopes = (leaf.scope,) if leaf.scope else ("table", "field", "meaning")
    found: set[int] = set()
    stems = _lexicon_stems(text) if expand else ()
    if "field" in scopes:
        if has_ascii:
            found.update(_vocabulary_tables(
                catalog.column_vocabulary, catalog.column_postings, folded, catalog.literal_vocabulary))
            if "_" in folded or "." in folded:  # 带下划线的多半是完整字段名：再按整段找一遍
                pattern = re.compile(r"(?m)^[^\t\n]*" + re.escape(folded) + r"[^\t\n]*\t")
                found.update(index for index, table in enumerate(catalog.tables)
                             if table.columns_text and pattern.search(table.columns_text))
        if has_han:
            found.update(catalog.tables_with_text(_han_grams(text)))
        for stem in stems:
            found.update(catalog.column_postings.get(stem, ()))
    if "table" in scopes:
        if has_ascii:  # 表名数量少，直接按整段子串找，跨词元的写法也能命中
            found.update(index for index, table in enumerate(catalog.tables) if folded in table.name.casefold())
        if has_han:
            found.update(index for index, table in enumerate(catalog.tables) if folded in table.name.casefold())
        for stem in stems:
            found.update(catalog.name_postings.get(stem, ()))
    if "meaning" in scopes:
        if has_han:
            found.update(catalog.tables_with_text(_han_grams(text)))
        if has_ascii:
            found.update(index for index, table in enumerate(catalog.tables) if folded in table.comment.casefold())
    return frozenset(found)


def _evaluate_search(node: Any, catalog: Catalog, expand: bool, cache: dict) -> frozenset[int]:
    kind = node[0]
    if kind == "term":
        key = (node[1].text, node[1].scope, expand)
        if key not in cache:
            cache[key] = _leaf_tables(catalog, node[1], expand)
        return cache[key]
    if kind == "not":
        return frozenset(range(len(catalog.tables))) - _evaluate_search(node[1], catalog, expand, cache)
    left = _evaluate_search(node[1], catalog, expand, cache)
    right = _evaluate_search(node[2], catalog, expand, cache)
    return (left & right) if kind == "and" else (left | right)


def _search_leaves(node: Any) -> list[SearchLeaf]:
    if node[0] == "term":
        return [node[1]]
    if node[0] == "not":
        return _search_leaves(node[1])
    return [*_search_leaves(node[1]), *_search_leaves(node[2])]


def _leaf_detail(catalog: Catalog, table: CatalogTable, leaf: SearchLeaf, expand: bool) -> dict[str, Any]:
    """一张表为什么命中：对上的字段名、释义片段。只对当前页的表计算。"""
    folded = leaf.text.casefold()
    has_han = bool(_HAN_RUN.search(leaf.text))
    grams = _han_grams(leaf.text) if has_han else ()
    stems = frozenset(_lexicon_stems(leaf.text)) if expand else frozenset()

    def hits(text: str) -> bool:
        return folded in text.casefold() or (has_han and all(gram in _han_grams(text) for gram in grams))

    detail: dict[str, Any] = {"term": leaf.text, "scope": leaf.scope, "fields": [], "texts": []}
    if leaf.scope in ("", "table"):
        if hits(table.name) or bool(stems & set(name_parts(table.name.split(".", 1)[-1]))):
            detail["table"] = True
        if leaf.scope == "" and table.comment and hits(table.comment):
            detail["texts"].append(_cut(table.comment, 80))
    if leaf.scope == "meaning" and table.comment and hits(table.comment):
        detail["texts"].append(_cut(table.comment, 80))
    for line in (table.columns_text or "").split("\n"):
        pieces = line.split("\t", 3)
        if len(pieces) < 2 or not pieces[0]:
            continue
        name, comment = pieces[0], pieces[3] if len(pieces) > 3 else ""
        if leaf.scope in ("", "field") and (
                hits(name) or bool(stems & set(name_parts(name)))):
            if len(detail["fields"]) < 12:
                detail["fields"].append(name + (f"：{_cut(comment, 40)}" if comment else ""))
            continue
        if leaf.scope in ("", "meaning") and comment and hits(comment) and len(detail["texts"]) < 6:
            detail["texts"].append(f"{name}：{_cut(comment, 60)}")
    if leaf.scope in ("", "meaning") and len(detail["texts"]) < 6:
        snippet = description_hit(table.description, leaf.text, hits)
        if snippet:
            detail["texts"].append(snippet)
    return detail


def search_catalog(
    catalog: Catalog, query: Any, *, expand: bool = True, limit: int = 50, offset: int = 0,
) -> dict[str, Any]:
    """组合检索：模糊匹配，并且/或者/括号组合，可限定表名、字段或释义。结果按表列出并说明命中原因。"""
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    empty = {"ok": False, "total": 0, "offset": offset, "limit": limit, "items": []}
    try:
        node = parse_search(query)
    except ValueError as error:
        return {**empty, "error": str(error)}
    if node is None:
        return {**empty, "error": "请输入检索词"}
    leaves = _search_leaves(node)
    cache: dict = {}
    matched = _evaluate_search(node, catalog, expand, cache)
    leaf_sets = [cache[(leaf.text, leaf.scope, expand)] for leaf in leaves]
    weight = {"field": 3, "table": 2, "meaning": 1, "": 2}

    def score(index: int) -> int:
        return sum(weight[leaf.scope] for leaf, tables in zip(leaves, leaf_sets) if index in tables)

    ranked = sorted(matched, key=lambda index: (-score(index), catalog.tables[index].name.casefold()))
    items = []
    for index in ranked[offset:offset + limit]:
        table = catalog.tables[index]
        details = [_leaf_detail(catalog, table, leaf, expand) for leaf in leaves]
        items.append({
            "name": table.name, "comment": table.comment, "subject": table.subject,
            "column_count": table.column_count, "fields_known": table.fields_known,
            "partition_keys": list(table.partition_keys), "size": table.size, "modified": table.modified,
            "described": table.description is not None,
            "description_status": table.description.status if table.description is not None else "",
            "business_name": table.description.business_name if table.description is not None else "",
            "matches": [detail for detail in details if detail.get("table") or detail["fields"] or detail["texts"]],
        })
    return {"ok": True, "error": "", "total": len(ranked), "offset": offset, "limit": limit,
            "parsed": describe_search(node), "items": items}


# ---- 渲染 ----

def _cut(text: Any, limit: int) -> str:
    value = str(text or "")
    return value if len(value) <= limit or limit <= 0 else value[: max(0, limit - 1)] + "…"


def _size_text(size: Optional[int]) -> str:
    if not isinstance(size, (int, float)) or size <= 0:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if value < 1024 or unit == "PB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB", "MB") else f"{value:.1f} {unit}"
        value /= 1024
    return ""


def _field_line(column: CatalogColumn, labels: Sequence[str] = (), note: Optional[tuple[str, str]] = None) -> str:
    """字段行：名称、类型、分区、命中的业务词、数据库注释，以及表描述里给出的业务释义和代码。"""
    line = f"- {column.name} {column.type}"
    if column.is_partition:
        line += " [分区键]"
    if labels:
        line += " ← " + "、".join(labels)
    meaning, codes = note if note else ("", "")
    if column.comment:
        line += "：" + _cut(column.comment, COMMENT_CHARS)
        if meaning and _clean(meaning).casefold() != _clean(column.comment).casefold():
            line += " ｜释义：" + _cut(meaning, COMMENT_CHARS)
    elif meaning:
        line += "：" + _cut(meaning, COMMENT_CHARS)
    if codes:
        line += f"（代码：{_cut(codes, COMMENT_CHARS)}）"
    return line


RULES_ZH = (
    "## 找表规则（按顺序做）\n"
    "0. 候选表或用户点名的表带有「业务描述」（用户资料整理出的业务说明）时，先读描述再取数："
    "按它的粒度、口径和注意事项确定筛选条件与计算方式。描述不扩大可查范围（表和字段仍以下面的表目录为准）；"
    "描述与实测不一致时以实测为准，并在答复里说明。完整描述在 Python 里 print(describe_table(\"表名\")) 查看。\n"
    "1. 下面的“表目录”是从数据库元数据读出的表名、字段名、类型和注释，可以直接据此写 SQL。"
    "不要再查 INFORMATION_SCHEMA、SHOW TABLES、DESCRIBE 来确认表结构（MaxCompute 上这类查询慢且常无权限）；"
    "要看某张表的全部字段，在 Python 里 print(describe_table(\"表名\"))。\n"
    "2. 先看候选表的“命中字段”和证据，挑出最可能的 1–3 张。拿不准或都不合适时，在 Python 里查本地表目录"
    "（只读本地文件，不算访问数据库）：search_tables(\"字段名或业务词\")、search_tables(domain=\"主题\")、"
    "describe_table(\"表名\")、related_tables(\"表名\")、search_knowledge(\"业务词\")，结果要 print()；"
    "这几个函数已经预先导入，直接调用，不需要 import。\n"
    "3. 对挑中的表，每张用一条小查询核对：SELECT 字段 FROM 表 WHERE 分区条件 LIMIT 2，看字段是否存在、关联键能否对上。"
    "分区字段名写在表目录里；MaxCompute 上取最新分区可以写 WHERE 分区字段 = MAX_PT('表名')（只读元数据，不扫描数据）。"
    "单表可达十亿行，核对时不要对整张表做 MIN、MAX 或去重计数，需要时加上分区条件再算。"
    "候选表是按字段名初判的，排在前面不等于一定有数据；一张对不上就换下一张，不要反复试同一条 SQL。\n"
    "4. 核对通过再展开分析；关联键是按同名同类型字段推断的，未经核实。\n"
    "## 规模规则\n"
    "单表可达十亿行：查询必须带分区过滤和小 LIMIT；探索样例取 2 行即可；正式分析用条件筛选和聚合，不要整表读取。"
    "数据只能通过 SQL 取得，不要到文件系统里找数据文件。"
)
RULES_EN = (
    "## Table lookup rules (in order)\n"
    "0. When a candidate table, or a table the user named, carries a business description (organized from the user's own material), "
    "read it before querying: apply its grain, caliber and caveats to filters and calculations. A description never widens what may be "
    "queried (tables and columns remain those of the catalog below); if it disagrees with the data, trust the data and say so in the answer. "
    "Print the full text with print(describe_table(\"table\")) in Python.\n"
    "1. The table catalog below is read from the database metadata: table names, column names, types and comments. "
    "Write SQL against it directly. Do not confirm the structure with INFORMATION_SCHEMA, SHOW TABLES or DESCRIBE "
    "(slow on MaxCompute and often unauthorized); for all columns of one table, print(describe_table(\"table\")) in Python.\n"
    "2. Read each candidate's matched fields and evidence and pick the 1-3 most likely tables. When unsure or none fits, query the local "
    "table catalog from Python (a read-only local file, not a database access): search_tables(\"field or business term\"), "
    "search_tables(domain=\"subject\"), describe_table(\"table\"), related_tables(\"table\"), search_knowledge(\"term\"); print() the result. "
    "These functions are already imported: call them directly, no import needed.\n"
    "3. Check each chosen table with one small query, SELECT columns FROM table WHERE <partition filter> LIMIT 2: do the columns exist, do join keys line up. "
    "The partition column is listed in the catalog; on MaxCompute the latest partition can be selected with WHERE <partition> = MAX_PT('table') "
    "(metadata only, no data scan). A table can hold billions of rows, so do not run MIN, MAX or distinct counts over the whole table just to check it; "
    "add a partition filter when you need them. Candidates are a first pass by field names; a higher rank does not guarantee data. "
    "If a table does not fit, move to the next one instead of retrying the same SQL.\n"
    "4. Expand the analysis only after the check; join keys are inferred from same-name, same-type columns and are unverified.\n"
    "## Scale rules\n"
    "Tables can hold billions of rows: always filter on partitions with a small LIMIT; 2 sample rows are enough for exploration; "
    "use filters and aggregation for real analysis, never full-table reads. Data comes only through SQL; never look for data files on the file system."
)
USAGE_ZH = (
    "## 运行中继续找表（本地只读目录，不算访问数据库）\n"
    "下面几个函数已经预先导入，直接调用；写成 from agent_utils import describe_table 也可以。\n"
    "- search_tables(\"关键词\", limit=20)：按字段名匹配排序，并列出命中的字段名。\n"
    "- search_tables(domain=\"cus\")：列出某个主题下的表。\n"
    "- describe_table(\"表名\")：列出全部字段（名称、类型、是否分区、注释），以及这张表的业务描述和字段释义。\n"
    "- related_tables(\"表名\")：与之有同名同类型字段的表（推断）。\n"
    "- search_knowledge(\"关键词\", limit=20)：离线业务知识里的表、字段释义，以及相关的表业务描述。"
)
USAGE_EN = (
    "## Looking up more tables at run time (local read-only catalog)\n"
    "These functions are already imported: call them directly; from agent_utils import describe_table also works.\n"
    "- search_tables(\"keyword\", limit=20): tables ranked by field-name match with the matched fields.\n"
    "- search_tables(domain=\"cus\"): tables of one subject.\n"
    "- describe_table(\"table\"): every field (name, type, partition flag, comment) plus the table's business description.\n"
    "- related_tables(\"table\"): tables sharing a column name and type (inferred).\n"
    "- search_knowledge(\"keyword\", limit=20): offline knowledge meanings and related table descriptions."
)


def _overview(catalog: Catalog, english: bool, budget: int) -> str:
    coverage = catalog.coverage()
    percent = int(100 * coverage["fields_known"] / coverage["tables"]) if coverage["tables"] else 0
    if english:
        head = [f"# Table catalog ({catalog.source_label})",
                f"- Tables: {coverage['tables']}; field names known for {coverage['fields_known']} ({percent}%); "
                f"offline knowledge covers {coverage['with_knowledge']} tables."]
        subject_heading = "## Subjects (first name part after the layer prefix)"
    else:
        head = [f"# 表目录（{catalog.source_label}）",
                f"- 共 {coverage['tables']} 张表；字段名已知 {coverage['fields_known']} 张（{percent}%）；"
                f"有离线业务知识的表 {coverage['with_knowledge']} 张。"]
        subject_heading = "## 主题概览（表名去掉分层前缀后的首词）"
    if coverage["with_description"]:
        head.append(f"- {coverage['with_description']} tables carry a business description "
                    f"({coverage['confirmed_descriptions']} confirmed); read it before querying such a table." if english else
                    f"- 有表业务描述的表 {coverage['with_description']} 张（已确认 {coverage['confirmed_descriptions']} 张）；"
                    f"取数前先读它的描述。")
    if catalog.schema:
        head.append(f"- Schema in use: {catalog.schema}; write {catalog.schema}.<table> in SQL." if english
                    else f"- 当前连接的 Schema：{catalog.schema}；SQL 中写 {catalog.schema}.<表名>。")
    if catalog.refreshed_at:
        head.append(f"- Field names refreshed at {catalog.refreshed_at} (database metadata); "
                    f"tables created or changed since then must be checked by an actual query." if english
                    else f"- 表名与字段名读取于 {catalog.refreshed_at}（数据库元数据）；之后新建或改动过的表以实际查询为准。")
    groups: dict[str, int] = {}
    examples: dict[str, list[str]] = {}
    for table in catalog.tables:
        groups[table.subject] = groups.get(table.subject, 0) + 1
        bucket = examples.setdefault(table.subject, [])
        if len(bucket) < 3:
            bucket.append(table.name)
    ordered = sorted(groups.items(), key=lambda item: (-item[1], item[0]))[:14]
    lines = [f"- {subject}（{size} 张）：{'、'.join(examples.get(subject, [])[:3])}" + ("…" if size > 3 else "")
             for subject, size in ordered]
    if len(ordered) < len(groups):
        lines.append(f"- 其余 {len(groups) - len(ordered)} 个主题未列出，可用 search_tables(domain=…) 查看" if not english
                     else f"- {len(groups) - len(ordered)} more subjects; use search_tables(domain=…)")
    return _cut("\n".join([*head, subject_heading, *lines]), budget)


def _candidate_line(candidate: Candidate, english: bool) -> str:
    table = candidate.table
    title = table.name + (f"（{_cut(table.comment, 24)}）" if table.comment else "")
    facts = [(f"{table.column_count} 字段" if table.fields_known else "字段未知") if not english
             else (f"{table.column_count} cols" if table.fields_known else "fields unknown")]
    if table.partition_keys:
        facts.append(("分区 " if not english else "partition ") + "、".join(table.partition_keys))
    if table.hints:
        facts.append("有知识释义" if not english else "documented")
    if table.description is not None:
        facts.append(("有表描述（已确认）" if table.description.status == "confirmed" else "有表描述（待确认）") if not english
                     else ("description confirmed" if table.description.status == "confirmed" else "description draft"))
    if table.loaded:
        facts.append("已载入过结构" if not english else "structure loaded before")
    size = _size_text(table.size)
    if size:
        facts.append(("约 " if not english else "about ") + size)
    evidence: list[str] = []
    if candidate.field_hits:
        shown = "、".join(column.name + (f"({'/'.join(labels[:2])})" if labels else "")
                          for column, labels in candidate.field_hits[:6])
        evidence.append(("字段：" if not english else "fields: ") + shown)
    if candidate.name_hits:
        evidence.append(("表名：" if not english else "name: ") + "、".join(list(dict.fromkeys(candidate.name_hits))[:4]))
    if candidate.text_hits:
        evidence.append(("注释/知识：" if not english else "comment/knowledge: ") + "、".join(candidate.text_hits[:4]))
    return f"- {title} | " + " | ".join(facts) + ((" | 证据：" if not english else " | evidence: ") + "；".join(evidence) if evidence else "")


def _render_candidates(candidates: Sequence[Candidate], english: bool, budget: int) -> str:
    heading = ("## Candidate tables (ranked by field-name match; verify before use)" if english
               else "## 候选表（按字段名初判排序；使用前先验证）")
    lines = [heading]
    for candidate in candidates:
        line = _candidate_line(candidate, english)
        if len("\n".join(lines)) + len(line) + 1 > budget and len(lines) > 1:
            rest = len(candidates) - (len(lines) - 1)
            lines.append(f"- 其余 {rest} 张候选表未列出，可用 search_tables() 查看。" if not english
                         else f"- {rest} more candidates; call search_tables().")
            break
        lines.append(line)
    return "\n".join(lines)


def _render_detail(
    candidates: Sequence[Candidate], english: bool, budget: int, max_tables: int,
) -> tuple[str, int, list[str]]:
    """二级：按预算自适应。命中字段先详述；窄表能列到 12 张，几百个字段的宽表两三张就占满预算。"""
    heading = "## Fields of the leading tables (adaptive budget)" if english else "## 重点表字段（按预算自适应）"
    blocks: list[str] = []
    partial: list[str] = []
    described = 0
    remaining = max(0, budget)
    other_label = "Other fields: " if english else "其余字段："
    for candidate in candidates:
        if described >= max_tables or remaining < MIN_BLOCK_CHARS:
            break
        table = candidate.table
        if not table.fields_known:
            continue
        columns = table.columns or ()
        if english:
            header = f"### {table.name} ({len(columns)} columns" + (f", partition {', '.join(table.partition_keys)}" if table.partition_keys else "") + ")"
        else:
            header = f"### {table.name}（{len(columns)} 字段" + (f"，分区 {'、'.join(table.partition_keys)}" if table.partition_keys else "") + "）"
        if table.comment:
            header += " " + _cut(table.comment, COMMENT_CHARS * 2)
        block = [header]
        if table.description is not None:
            block.append(description_brief(table.description, english))
        hit_names = {column.name for column, _labels in candidate.field_hits[:MAX_HIT_FIELDS]}
        block += [_field_line(column, labels, table.field_notes.get(column.name.casefold()))
                  for column, labels in candidate.field_hits[:MAX_HIT_FIELDS]]
        others = [column for column in columns if column.name not in hit_names]
        compact = "、".join(f"{column.name} {column.type}" for column in others)
        base = sum(len(line) + 1 for line in block)
        quota_left = max(1, max_tables - described)
        share = min(max(remaining - (quota_left - 1) * MIN_BLOCK_CHARS, MIN_BLOCK_CHARS), int(remaining * BLOCK_SHARE))
        if not others:
            pass
        elif base + len(other_label) + len(compact) <= share:
            block.append(other_label + compact)
        else:
            room = max(0, share - base - len(other_label) - 80)
            pieces: list[str] = []
            used = 0
            for column in others:
                piece = f"{column.name} {column.type}"
                if used + len(piece) + 1 > room:
                    break
                pieces.append(piece)
                used += len(piece) + 1
            hidden = len(others) - len(pieces)
            tail = (f"（另有 {hidden} 个字段未列出，用 describe_table(\"{table.name}\") 查看全部）" if not english
                    else f" ({hidden} more fields; call describe_table(\"{table.name}\"))")
            block.append(other_label + "、".join(pieces) + tail)
            partial.append(table.name)
        text = "\n".join(block)
        if blocks and len(text) + 2 > remaining:
            break
        blocks.append(text)
        remaining = max(0, remaining - len(text) - 2)
        described += 1
    return "\n\n".join([heading, *blocks]), described, partial


def _render_relations(joins: Sequence[JoinColumn], english: bool, budget: int) -> str:
    if not joins:
        return ""
    heading = ("## Join keys among candidates (inferred, unverified)" if english
               else "## 候选表之间的关联键（推断，未验证）")
    lines = [heading]
    for join in joins[:MAX_RELATION_LINES]:
        line = (f"- {join.name} {join.type_family}: " + ", ".join(join.tables)) if english else (
            f"- {join.name} {join.type_family}：" + "、".join(join.tables))
        if len("\n".join(lines)) + len(line) + 1 > budget and len(lines) > 1:
            break
        lines.append(line)
    return "\n".join(lines) if len(lines) > 1 else ""


def _render_unmatched(catalog: Catalog, english: bool) -> list[str]:
    names: list[str] = []
    for hint in catalog.unmatched_hints:
        if hint.table not in names:
            names.append(hint.table)
    if not names:
        return []
    return [
        "## Tables in knowledge but absent from this project (not queryable here)" if english
        else "## 知识里有、但当前项目没有同名物理表的表（不能在这里取数）",
        "- " + "、".join(_cut(name, 60) for name in names[:12]) + ("…" if len(names) > 12 else ""),
    ]


def render_context(
    catalog: Catalog, terms: QueryTerms, *, english: bool = False, total_chars: Optional[int] = None,
    candidates_limit: int = DEFAULT_CANDIDATES, detail_tables: int = DEFAULT_DETAIL_TABLES,
    with_rules: bool = True, with_usage: bool = True, notes: Sequence[str] = (),
) -> tuple[str, dict[str, Any]]:
    """渲染分级上下文；第二项是给运行记录和界面用的统计。"""
    total = total_chars if total_chars and total_chars > 0 else DEFAULT_TOTAL_CHARS
    candidates = select_candidates(catalog, terms, candidates_limit)
    joins = infer_join_columns(catalog, [candidate.table.name for candidate in candidates])
    overview = _overview(catalog, english, int(total * OVERVIEW_SHARE))
    sections = [overview]
    partial: list[str] = []
    described = 0
    if candidates:
        sections.append(_render_candidates(candidates, english, int(total * CANDIDATE_SHARE)))
        detail, described, partial = _render_detail(
            candidates, english, int(total * (1 - OVERVIEW_SHARE - CANDIDATE_SHARE - RELATION_SHARE)), detail_tables,
        )
        sections.append(detail)
        relations = _render_relations(joins, english, int(total * RELATION_SHARE))
        if relations:
            sections.append(relations)
    else:
        sections.append(
            "## No table could be located from the question or the knowledge base\n"
            "Call search_tables(\"field name or business term\") or search_tables(domain=…) to look through field names before writing SQL."
            if english else
            "## 没有从问题或知识里定位到表\n"
            "请先用 search_tables(\"字段名或业务词\") 或 search_tables(domain=…) 按字段名或主题查找，再写 SQL。"
        )
    unknown = [candidate.table.name for candidate in candidates if not candidate.table.fields_known]
    if unknown:
        sections.append(
            ("## Candidates whose field names are not indexed yet\n- " if english else "## 字段名尚未索引的候选表\n- ")
            + "、".join(unknown[:12]) + ("…" if len(unknown) > 12 else "")
            + ("" if english else "。索引在后台补齐；这些表先用小查询核对字段。")
        )
    sections.extend(_render_unmatched(catalog, english))
    text_notes = [str(note) for note in notes if str(note or "").strip()]
    if text_notes:
        sections.append("\n".join(f"- {note}" for note in text_notes))
    if with_usage:
        sections.append(USAGE_EN if english else USAGE_ZH)
    body = "\n\n".join(section for section in sections if section)
    text = ((RULES_EN if english else RULES_ZH) + "\n\n" + body) if with_rules else body
    stats = {
        "tables": len(catalog.tables),
        "fields_known": catalog.coverage()["fields_known"],
        "with_knowledge": catalog.coverage()["with_knowledge"],
        "candidates": len(candidates),
        "candidate_names": [candidate.table.name for candidate in candidates],
        "detailed_tables": described,
        "partial_tables": partial,
        "fields_unknown_candidates": len(unknown),
        "join_columns": len(joins),
        "context_chars": len(text),
    }
    return text, stats


def attach_table_catalog_context(messages: list, context: str) -> list:
    """作为独立的一段附加到最近一条用户消息，不占用原有数据段的预算。"""
    if not context or not messages:
        return messages
    index = next((number for number in range(len(messages) - 1, -1, -1)
                  if messages[number].get("role") == "user"), None)
    if index is None:
        return messages
    return [{**message, "content": str(message.get("content") or "") + "\n\n# Table catalog\n" + context}
            if number == index else message for number, message in enumerate(messages)]


# ---- 索引补齐：可续跑、带进度，回调由调用方注入 ----

def _try_file_lock(path: Path):
    """跨进程只允许一个补齐任务；拿不到返回 None。没有文件锁的平台退回进程内单例。"""
    try:
        import fcntl
    except ImportError:  # pragma: no cover - 没有文件锁的平台
        return True
    handle = path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _release_file_lock(handle: Any) -> None:
    if not handle or handle is True:
        return
    try:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


def _parse_stamp(value: str) -> Optional[float]:
    try:
        return time.mktime(time.strptime(str(value)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return None


class IndexFiller:
    """逐步补齐字段名。分析只等很短的时间，其余在后台线程里做；中断后下次从已保存的进度继续。"""

    def __init__(
        self, path: Any, *, list_names: Callable[[], Sequence[str]], read_structure: Callable[[str], Any],
        batch_read: Optional[Callable[[Sequence[str]], Mapping[str, Any]]] = None,
        time_budget: float = 1800.0, names_ttl: float = 86400.0, save_every: int = 50,
        retry_failed_after: float = 86400.0, batch_enabled: bool = True, batch_threshold: int = 8,
        spot_checks: int = 5, log: Optional[Callable[[str], None]] = None,
    ):
        self.path = Path(path)
        self.list_names = list_names
        self.read_structure = read_structure
        self.batch_read = batch_read
        self.time_budget = float(time_budget)
        self.names_ttl = float(names_ttl)
        self.save_every = max(1, int(save_every))
        self.retry_failed_after = float(retry_failed_after)
        self.batch_enabled = bool(batch_enabled and batch_read)
        self.batch_threshold = max(1, int(batch_threshold))
        self.spot_checks = max(1, int(spot_checks))
        self.log = log or (lambda message: None)
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._file_lock: Any = None
        self._priority: list[str] = []
        self._disk_stamp = file_stamp(self.path)
        self.index: dict = load_index(self.path) or empty_index()
        self._dirty = 0
        self._last_saved = time.monotonic()

    # -- 读取（线程安全，返回副本） --

    def state(self) -> dict:
        with self._lock:
            return {"names": list(self.index["names"]), "structures": dict(self.index["structures"]),
                    "progress": index_progress(self.index)}

    def lookup(self, names: Sequence[str]) -> dict:
        with self._lock:
            return {name: self.index["structures"][name] for name in names if name in self.index["structures"]}

    def is_running(self) -> bool:
        thread = self._thread
        return bool(thread and thread.is_alive())

    def missing_count(self) -> int:
        with self._lock:
            return sum(1 for name in self.index["names"] if self._needs_structure(name))

    def names_stale(self) -> bool:
        fetched = _parse_stamp(self.index.get("names_fetched_at") or "")
        return not fetched or not self.index["names"] or time.time() - fetched > self.names_ttl

    # -- 写入 --

    def apply_snapshot(self, snapshot: Mapping[str, Any]) -> int:
        with self._lock:
            return index_apply_snapshot(self.index, snapshot)

    def set_source(self, meta: Mapping[str, Any]) -> bool:
        """记录这份索引属于哪个库；同一个数据源改指到别的库时清空重建。返回内容是否有变化。"""
        with self._lock:
            current = dict(self.index.get("source") or {})
            if current.get("identity") not in ("", meta.get("identity")):
                self.index = empty_index()
                current = {}
            if current != dict(meta):
                self.index["source"] = dict(meta)
                return True
            return False

    def names(self) -> list[str]:
        with self._lock:
            return list(self.index["names"])

    def progress(self) -> dict:
        with self._lock:
            return index_progress(self.index)

    def adopt(self, index: Mapping[str, Any]) -> None:
        """并入外部整理好的索引（例如刚刷新的实测快照）。"""
        with self._lock:
            self.index = merge_index(self.index, index)
            self._dirty += 1

    def save(self) -> None:
        with self._lock:
            # 磁盘上的文件被别的进程改过才合并，大索引不必每次保存都重读。
            stamp = file_stamp(self.path)
            on_disk = load_index(self.path) if stamp != self._disk_stamp else None
            final = merge_index(on_disk, self.index) if on_disk else self.index
            write_index(self.path, final)
            self.index = final
            self._disk_stamp = file_stamp(self.path)
            self._dirty = 0
            self._last_saved = time.monotonic()

    def _needs_structure(self, name: str) -> bool:
        if name in self.index["structures"]:
            return False
        failure = (self.index.get("failed") or {}).get(name)
        if not isinstance(failure, Mapping):
            return True
        return time.time() - float(failure.get("at") or 0) >= self.retry_failed_after

    @staticmethod
    def _now() -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%S")

    def _put(self, name: str, structure: Any) -> bool:
        packed = index_structure(structure)
        if packed is None:
            return False
        with self._lock:
            self.index["structures"][name] = packed
            (self.index.setdefault("failed", {})).pop(name, None)
        self._dirty += 1
        return True

    def _fail(self, name: str, reason: Any) -> None:
        with self._lock:
            self.index.setdefault("failed", {})[name] = {"error": str(reason)[:200], "at": time.time()}
        self._dirty += 1

    def _ensure_names(self) -> bool:
        if not self.names_stale():
            return False
        try:
            names = [str(name).strip() for name in self.list_names() if str(name).strip()]
        except Exception as exc:
            with self._lock:
                self.index.setdefault("progress", {})["names_error"] = str(exc)[:200]
            self.log(f"table catalog: listing tables failed: {type(exc).__name__}")
            return False
        if not names:
            return False
        with self._lock:
            self.index["names"] = sorted(set(names), key=str.casefold)
            self.index["names_fetched_at"] = self._now()
            self.index.setdefault("progress", {}).pop("names_error", None)
        self._dirty += 1
        return True

    def _take_priority(self) -> list[str]:
        with self._lock:
            taken, self._priority = self._priority, []
        return taken

    @staticmethod
    def _column_names(structure: Mapping[str, Any]) -> set:
        return {pieces[0].casefold() for pieces in (line.split("\t", 3) for line in structure["columns"].split("\n"))
                if len(pieces) >= 2 and pieces[0]}

    def _batch(self, missing: Sequence[str]) -> None:
        """先试一条元数据查询批量取字段；必须与逐张直读的抽查表一致才采用。"""
        progress = self.index.setdefault("progress", {})
        try:
            batch = self.batch_read(list(missing))
        except Exception as exc:
            progress.update({"batch": "unavailable", "batch_at": self._now(), "batch_error": str(exc)[:200]})
            self.log(f"table catalog: batch metadata unavailable: {type(exc).__name__}")
            return
        allowed = set(missing)
        accepted: dict[str, dict] = {}
        for name, value in (batch or {}).items():
            if name in allowed and name not in self.index["structures"]:
                normalized = normalize_structure(value)
                if normalized is not None:
                    accepted[name] = normalized
        if not accepted:
            progress.update({"batch": "empty", "batch_at": self._now(), "batch_error": ""})
            return
        # 已有实测结构的表逐张比对（不用联网）：批量结果与实测系统性不一致就整批丢弃。
        known = [name for name in missing if name in (batch or {}) and name in self.index["structures"]]
        differing = 0
        for name in known:
            normalized = normalize_structure((batch or {})[name])
            if normalized is None or self._column_names(normalized) != self._column_names(self.index["structures"][name]):
                differing += 1
        if differing > max(0, int(0.05 * len(known))):
            reason = f"{differing} of {len(known)} known tables differ"
            progress.update({"batch": "rejected", "batch_at": self._now(), "batch_error": reason})
            self.log(f"table catalog: batch metadata rejected ({reason})")
            return
        names = sorted(accepted)
        step = max(1, len(names) // self.spot_checks)
        positions = [position * step for position in range(min(self.spot_checks, len(names)))]
        checked = mismatched = 0
        for position in positions:
            name = names[position]
            try:
                direct = normalize_structure(self.read_structure(name))
            except Exception:
                continue
            if direct is None:
                continue
            checked += 1
            if self._column_names(direct) != self._column_names(accepted[name]):
                mismatched += 1
        if checked == 0 or mismatched:
            reason = ("no table could be read directly for verification" if checked == 0
                      else f"{mismatched} of {checked} spot checks differ")
            progress.update({"batch": "rejected", "batch_at": self._now(), "batch_error": reason})
            self.log(f"table catalog: batch metadata rejected ({reason})")
            return
        for name, structure in accepted.items():
            self._put(name, structure)
        progress.update({"batch": "accepted", "batch_at": self._now(), "batch_error": "", "batch_tables": len(accepted)})

    def _read_one(self, name: str) -> None:
        if not self._needs_structure(name):
            return
        try:
            structure = self.read_structure(name)
        except Exception as exc:
            self._fail(name, f"{type(exc).__name__}: {exc}")
            return
        if not self._put(name, structure):
            self._fail(name, "structure unreadable")

    def run(self, priority: Sequence[str] = ()) -> dict:
        """同步补齐（后台线程和测试都调用它）。返回进度；到时间预算就停，下次从已保存处继续。"""
        deadline = time.monotonic() + self.time_budget
        with self._lock:
            self._priority.extend(name for name in priority if name)
        self._ensure_names()
        queue = list(dict.fromkeys([*priority, *self.index["names"]]))
        missing = [name for name in queue if self._needs_structure(name)]
        if self.batch_enabled and len(missing) >= self.batch_threshold:
            self._batch(queue)  # 连已有结构的表一起要：用它们核对批量结果，只采用缺的那部分
        for name in missing:
            if time.monotonic() >= deadline:
                self.index.setdefault("progress", {})["stopped"] = "time budget reached"
                break
            for urgent in self._take_priority():  # 新的分析请求可以插队
                self._read_one(urgent)
            self._read_one(name)
            if self._dirty >= self.save_every or time.monotonic() - self._last_saved > 20:
                self.save()
        if time.monotonic() < deadline:
            self.index.setdefault("progress", {}).pop("stopped", None)
        for urgent in self._take_priority():
            self._read_one(urgent)
        self.save()
        return index_progress(self.index)

    def request(self, priority: Sequence[str] = ()) -> bool:
        """有缺的表就启动后台补齐；返回是否有补齐任务在跑（本进程或别的进程）。"""
        with self._lock:
            self._priority.extend(name for name in priority if name)
            if self.is_running():
                return True
            if not self.missing_count() and not self.names_stale():
                self._priority = []
                return False
            self._file_lock = _try_file_lock(self.path.with_name(self.path.name + ".lock"))
            if not self._file_lock:
                self._priority = []
                return False
            self._thread = threading.Thread(target=self._loop, name=f"table-catalog-{self.path.parent.name}", daemon=True)
            self._thread.start()
            return True

    def wait_for(self, names: Sequence[str], timeout: float = 5.0) -> dict:
        """最多等 ``timeout`` 秒，直到这些表的字段读到（或确认读不到）。"""
        wanted = [str(name) for name in names if name]
        limit = time.monotonic() + max(0.0, float(timeout))
        while True:
            with self._lock:
                pending = [name for name in wanted if self._needs_structure(name)]
            if not pending or time.monotonic() >= limit or not self.is_running():
                break
            time.sleep(0.15)
        return self.lookup(wanted)

    def _loop(self) -> None:
        try:
            priority, self._priority = list(self._priority), []
            self.run(priority)
        except Exception as exc:  # 后台失败不影响分析
            with self._lock:
                self.index.setdefault("progress", {})["fill_error"] = str(exc)[:200]
            self.log(f"table catalog: background fill failed: {type(exc).__name__}")
        finally:
            _release_file_lock(self._file_lock)
            self._file_lock = None
            self._thread = None
