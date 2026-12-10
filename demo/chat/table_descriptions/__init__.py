"""表业务描述：文档导入 → 解析模型整理 → 人工确认 → 分析时作为关键指导。说明见 docs/TABLE_DESCRIPTIONS.md。"""

from .api import create_router
from .context import attach_context, build_context
from .extract import DocumentError, OrganizeError, OrganizeStopped
from .service import OrganizeBusy, OrganizeService
from .store import DescriptionStore

__all__ = [
    "DescriptionStore", "OrganizeService", "OrganizeBusy", "OrganizeError", "OrganizeStopped", "DocumentError",
    "create_router", "build_context", "attach_context",
]
