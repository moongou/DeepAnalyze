"""Explicit analysis readiness, separate from process liveness.

Injected probes must perform an actual operation and return True on success;
provider messages and credentials are never copied into the public result.
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Awaitable, Callable, Optional

Probe = Callable[[], Awaitable[bool]]
MINIMUM_FREE_BYTES = 512 * 1024 * 1024


async def _probe(name: str, callback: Optional[Probe], timeout: float) -> dict:
    if callback is None:
        return {'name': name, 'status': 'unavailable', 'message': '尚未配置或未执行实际检查'}
    try:
        passed = await asyncio.wait_for(callback(), timeout=timeout)
        return {'name': name, 'status': 'ok' if passed is True else 'failed',
                'message': '检查通过' if passed is True else '实际检查未通过，请核对配置'}
    except asyncio.TimeoutError:
        return {'name': name, 'status': 'timeout', 'message': '检查超时，请检查内网服务'}
    except Exception:
        return {'name': name, 'status': 'failed', 'message': '检查失败，请检查服务配置与授权'}


def _local_checks(data_root: Path) -> list:
    try:
        disk_ok = shutil.disk_usage(data_root)[2] >= MINIMUM_FREE_BYTES
    except OSError:
        disk_ok = False
    fonts = any(root.exists() and any(root.rglob(pattern)) for root in (
        Path('/usr/share/fonts'), Path('/usr/local/share/fonts'),
        Path('/System/Library/Fonts'), Path(__file__).resolve().parents[3] / 'assets/fonts',
    ) for pattern in ('*Noto*CJK*', '*PingFang*', '*wqy*', '*SourceHan*'))
    office = shutil.which('libreoffice') or shutil.which('soffice')
    return [
        {'name': 'disk', 'status': 'ok' if disk_ok else 'failed',
         'message': '可用空间至少512 MiB' if disk_ok else '存储不可用或不足512 MiB'},
        {'name': 'fonts', 'status': 'ok' if fonts else 'unavailable',
         'message': '检测到中文字体' if fonts else '缺少中文字体，报告导出可能不完整'},
        {'name': 'office', 'status': 'ok' if office else 'unavailable',
         'message': '文档转换器可用' if office else '文档转换器不可用，专有表格转换不可用'},
    ]


async def check_readiness(*, data_root: Path, model_probe: Optional[Probe] = None,
                          database_probe: Optional[Probe] = None,
                          knowledge_probe: Optional[Probe] = None,
                          timeout_seconds: float = 10) -> dict:
    """Only configured database/knowledge checks gate analysis, optional exports do not."""
    timeout = max(.001, min(float(timeout_seconds), 30))
    remote = await asyncio.gather(*(
        _probe(name, callback, timeout) for name, callback in (
            ('model', model_probe), ('database', database_probe), ('knowledge', knowledge_probe))))
    checks = [*remote, *_local_checks(Path(data_root))]
    required = {'model', 'disk'} | ({'database'} if database_probe else set()) | (
        {'knowledge'} if knowledge_probe else set())
    return {'liveness': True,
            'analysis_ready': all(x['status'] == 'ok' for x in checks if x['name'] in required),
            'checks': checks,
            'capabilities': {'model_inference': remote[0]['status'] == 'ok',
                             'document_conversion': checks[-1]['status'] == 'ok',
                             'chinese_report_fonts': checks[-2]['status'] == 'ok'}}
