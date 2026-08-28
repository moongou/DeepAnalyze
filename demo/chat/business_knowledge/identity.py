"""Shared identity checks for knowledge APIs and optional chat enrichment."""

from typing import Any, Optional


def valid_username(value: Any) -> bool:
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 128:
        return False
    return value not in (".", "..") and not any(
        character in "/\\:" or ord(character) < 32 or ord(character) == 127 for character in value
    )


def resolve_knowledge_identity(authenticated: Any, requested: Any) -> Optional[str]:
    """A legacy chat username alone never grants access to a private corpus."""
    if valid_username(authenticated) and authenticated == requested:
        return authenticated
    return None
