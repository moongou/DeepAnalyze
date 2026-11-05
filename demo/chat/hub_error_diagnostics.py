"""Validate diagnostic attributes before showing them in an analysis run."""
import re

_ERROR_CODES = frozenset({
    'CONFIG_MISSING', 'AUTH_FAILED', 'NETWORK_ERROR', 'TIMEOUT', 'RATE_LIMITED',
    'QUOTA_EXCEEDED', 'MODEL_NOT_FOUND', 'PERMISSION_DENIED', 'SCHEMA_MISMATCH',
    'DIMENSION_MISMATCH', 'DEPENDENCY_DOWN', 'INVALID_RESPONSE', 'UNSUPPORTED_CAPABILITY',
    'BILLING_ISSUE', 'UNKNOWN_ERROR', 'INVALID_INPUT',
})


def hub_error_details(error: Exception) -> dict[str, str]:
    code = getattr(error, 'hub_error_code', '')
    trace = getattr(error, 'hub_trace_id', '')
    valid_code = code if isinstance(code, str) and code in _ERROR_CODES else ''
    valid_trace = trace if isinstance(trace, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', trace) else ''
    return {**({'hub_error_code': valid_code} if valid_code else {}),
            **({'hub_trace_id': valid_trace} if valid_trace else {})}
