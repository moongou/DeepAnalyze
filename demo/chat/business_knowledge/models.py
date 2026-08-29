"""Immutable interchange types for the project-owned offline knowledge store."""

from dataclasses import dataclass
from typing import Tuple


MAX_FILE_BYTES = 32 * 1024 * 1024
PARSER_VERSION = "2"


@dataclass(frozen=True)
class KnowledgeEntry:
    kind: str
    title: str
    text: str
    table_name: str = ""
    field_name: str = ""
    data_type: str = ""
    description: str = ""
    code_values: str = ""
    sheet_name: str = ""
    row_number: int = 0
    confidence: str = "explicit"


@dataclass(frozen=True)
class ParseResult:
    entries: Tuple[KnowledgeEntry, ...]
    warnings: Tuple[str, ...] = ()
    detected_format: str = ""


@dataclass(frozen=True)
class LayoutHint:
    """Validated LLM layout advice; it never contains extracted business values."""

    sheet_name: str
    header_row: int
    column_roles: Tuple[Tuple[int, str], ...]
    layout_type: str = "fields"
    confidence: float = 0.0
    reason: str = ""


class KnowledgeImportError(ValueError):
    """A safe, actionable import error with a stable machine-readable code."""

    def __init__(self, message: str, code: str = "parse_error") -> None:
        super().__init__(message)
        self.code = code
