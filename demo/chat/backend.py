from __future__ import annotations

import asyncio
import openai
from artifact_paths import normalize_artifact_literals, build_artifact_context
from report_filenames import safe_report_filename_stem as _safe_report_filename_stem
from execution_progress import run_with_progress
from llm_stream_progress import StreamProgress, content_wait_timeout
from task_tree_protocol import TaskTreeStream, parse_task_tree, task_tree_action
from analysis_task_runtime import AnalysisTaskRuntime, ControlStream, replace_task_coverage
from task_execution import TaskExecutionStore, LedgerError, inspect_artifact
from typing import Optional, List, Dict, Any, Tuple, Sequence
import json
import logging
import os
import shutil
import re
import io
import contextlib
import traceback
from pathlib import Path
from urllib.parse import quote, urlparse
import subprocess
import sys
import socket
import tempfile
import zipfile
import requests
import threading
import http.server
from functools import partial
import socketserver
import sqlite3
import hashlib
import secrets
import time as time_module
import queue
import jwt
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Query, Depends, Request
from business_knowledge.api_limits import make_rate_limiter


# ========== 出站代理安全防护（本地 VPN 代理残留自愈） ==========
# 现象：Clash 等 VPN 客户端会把 macOS 系统代理设为 127.0.0.1:<port>；客户端退出时若
# 未还原系统代理（异常退出时常见），残留的死代理会让 requests/urllib 系出站请求
# （包括 PyODPS 访问 MaxCompute、部分模型 API 链路）全部连接失败，即使目标服务本可直连。
# 此处在启动时检测：仅当系统代理指向本机端口且该端口已无进程监听时才剔除该代理
# （自动回退直连）；代理存活或代理为远程地址时行为完全不变。
def _install_dead_local_proxy_guard() -> None:
    try:
        import urllib.request as _urllib_request

        _orig_getproxies = _urllib_request.getproxies

        def _local_proxy_alive(proxy_url: str) -> bool:
            try:
                parsed = urlparse(str(proxy_url))
                host = str(parsed.hostname or "").strip()
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
            except Exception:
                return True
            if host not in ("127.0.0.1", "localhost", "::1"):
                return True
            try:
                with socket.create_connection((host, port), timeout=0.5):
                    return True
            except Exception:
                return False

        def _safe_getproxies():
            try:
                proxies = dict(_orig_getproxies() or {})
            except Exception:
                proxies = {}
            healthy = {k: v for k, v in proxies.items() if _local_proxy_alive(str(v))}
            if len(healthy) != len(proxies):
                print(
                    "[proxy-guard] 已剔除不可达的本机系统代理（VPN 客户端可能已退出但未还原系统代理），"
                    "相关出站请求将直连。"
                )
            return healthy

        _urllib_request.getproxies = _safe_getproxies
        # requests 在模块加载时通过 from-import 绑定了原始 getproxies 引用，
        # 仅 patch urllib 不生效，必须同步替换 requests.utils 内的绑定。
        try:
            import requests.utils as _requests_utils

            if hasattr(_requests_utils, "getproxies"):
                _requests_utils.getproxies = _safe_getproxies
        except Exception:
            pass
    except Exception as guard_error:
        print(f"[proxy-guard] 初始化失败（不影响启动）: {guard_error}")


_install_dead_local_proxy_guard()
from fastapi.responses import JSONResponse, Response, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.background import BackgroundTask
from typing import List, Optional
import httpx
import uvicorn
import os
import re
import json
from fastapi.responses import StreamingResponse
from fastapi.concurrency import run_in_threadpool
import os
import re
from copy import deepcopy
import openai
from fastapi import FastAPI, Body
from fastapi.responses import StreamingResponse

import re
from matplotlib import font_manager

os.environ.setdefault("MPLBACKEND", "Agg")

# 引入中央配置模块
try:
    from config import get_config, get_fonts_dir
    _CONFIG = get_config()
    _FONT_DIR = str(get_fonts_dir())
    # 确保目录存在
    if not os.path.exists(_FONT_DIR):
        print(f"警告: 字体目录不存在: {_FONT_DIR}")
except ImportError:
    print("警告: 无法导入 config 模块，使用回退路径解析")
    _FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../assets/fonts")

from font_allowlist import (
    build_matplotlib_setup_snippet,
    get_allowed_font_manifest,
    get_allowed_font_prompt_lines,
    register_matplotlib_fonts,
)

# 注册中文字体到 matplotlib
if os.path.exists(_FONT_DIR):
    register_matplotlib_fonts(font_manager)

import chardet
from docx import Document
from sqlalchemy import Column, MetaData, Table, create_engine, inspect as sqlalchemy_inspect, select, text
from sqlalchemy.engine import URL
import pandas as pd
from datetime import datetime, timedelta, timezone

# 使用新的模块化 PDF 工具
from pdf_utils import (
    register_chinese_fonts,
    get_chinese_style,
    get_chinese_font_name,
    extract_markdown_sections,
    clean_md_text,
    generate_pdf as generate_pdf_module,
)
from marketplace_runtime import execute_marketplace_code_safe
from case_finding_service import CaseFindingService
from haisee_handoff import HaiSeeHandoffStore, is_loopback_client
from business_knowledge.api import create_router as create_knowledge_router, BusinessKnowledgeBodyLimitMiddleware
from business_knowledge.context import (
    KnowledgeContext, attach_knowledge_context, build_knowledge_context, resolve_knowledge_identity,
)
from business_knowledge.interpretation import openai_interpreter
from business_knowledge.store import KnowledgeStore
from table_catalog import DEFAULT_TOTAL_CHARS as TABLE_CATALOG_TOTAL_CHARS
from table_catalog import KnowledgeHint as _TableKnowledgeHint
from table_catalog_service import IndexReaders, TableCatalogService, source_identity as _table_catalog_source_identity
from postgres_sql_guidance import build_postgres_sql_guidance
from maxcompute_adapter import (
    all_table_names as maxcompute_all_table_names,
    build_sql_hints as build_maxcompute_sql_hints,
    build_sql_dialect_guidance,
    discover_tables as discover_maxcompute_tables,
    match_physical_table_aliases,
    read_instance_rows as read_maxcompute_instance_rows,
    select_relevant_table_names,
)

from docx_utils import (
    generate_docx as generate_docx_module,
    create_docx_document,
    clean_md_text_for_docx,
    extract_markdown_blocks,
)

# 雨途斩棘录模块
from yutu_zhanyilu import (
    init_yutu_if_needed,
    add_error_solution,
    search_errors,
    get_error_by_hash,
    compute_error_hash,
    update_error_solution,
    delete_error,
    get_yutu_html,
    update_yutu_html,
)


# ========== 自动错误记录功能 ==========
_OBSOLETE_YUTU_ERROR_PATTERNS = (
    "no module named 'markdown2pdf'",
    'no module named "markdown2pdf"',
    "skill is not installed for current user: markdown2pdf",
    "unsupported marketplace tool runtime: markdown2pdf",
    "unsupported marketplace tool runtime: gov-style-pdf-exporter",
    "gov-style-pdf-exporter 技能无法通过 marketplace 直接调用",
    "gov-style-pdf-exporter skill cannot be executed directly",
)


def _normalize_runtime_error_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _is_obsolete_yutu_runtime_error(error_type: str, error_message: str, exe_output: str) -> bool:
    combined = " ".join(
        part for part in [
            str(error_type or ""),
            str(error_message or ""),
            str(exe_output or ""),
        ]
        if str(part or "").strip()
    )
    normalized = _normalize_runtime_error_text(combined)
    if not normalized:
        return False
    return any(pattern in normalized for pattern in _OBSOLETE_YUTU_ERROR_PATTERNS)


# session_id -> 最近一次待验证错误哈希（报错后等待同一 session 后续成功运行确认）
_SESSION_PENDING_ERROR_HASH: Dict[str, str] = {}


def _promote_pending_error_after_success(
    session_id: str,
    success_code: str,
    success_output: str,
) -> bool:
    """同一 session 代码成功运行后，把最近一条 pending 错误升级为已验证。"""
    if not session_id:
        return False
    error_hash = _SESSION_PENDING_ERROR_HASH.pop(str(session_id), "")
    if not error_hash:
        return False
    try:
        evidence = _truncate_history_text(success_output, 400)
        update_error_solution(
            error_hash=error_hash,
            solution="该错误已在同一会话后续代码运行中被成功修复（系统自动确认）。",
            solution_code=(success_code or "")[:4000],
            confidence=0.85,
            updated_by="system_auto",
            verification_status="verified",
            resolution_evidence=f"同一 session 后续成功运行自动确认：{evidence}",
        )
        print(f"[雨途斩棘录] 待验证错误已升级为已验证: {error_hash}")
        return True
    except Exception as e:
        print(f"[雨途斩棘录] 待验证错误升级失败: {e}")
        return False


def detect_and_record_error(
    exe_output: str,
    code_str: str,
    workspace_dir: str,
    session_id: str = "",
) -> dict:
    """
    检测代码执行输出中的错误，并自动记录到雨途斩棘录

    Returns:
        dict: {
            "has_error": bool,           # 是否检测到错误
            "error_type": str,           # 错误类型
            "error_message": str,        # 错误消息
            "recorded": bool,            # 是否已记录到知识库
            "similar_found": bool        # 是否发现相似错误
        }
    """
    result = {
        "has_error": False,
        "error_type": "Unknown",
        "error_message": "",
        "recorded": False,
        "similar_found": False
    }

    # 如果没有输出或输出为空，认为没有错误
    if not exe_output or not exe_output.strip():
        return result

    error_type = "Unknown"
    error_message = ""

    # 优先检测平台级错误前缀（SQL / R / Marketplace / 超时 / 通用），这些不会命中 Python traceback 模式
    platform_patterns = [
        (r"\[SQL Error\]:\s*(.+?)(?:\n|$)", "SQLError"),
        (r"\[R Error\]:\s*(.+?)(?:\n|$)", "RError"),
        (r"\[Marketplace Error\]:\s*(.+?)(?:\n|$)", "MarketplaceError"),
        (r"\[Timeout\]:\s*(.+?)(?:\n|$)", "TimeoutError"),
        (r"\[Error\]:\s*(.+?)(?:\n|$)", "RuntimeError"),
    ]
    platform_matched = False
    for pattern, err_type in platform_patterns:
        match = re.search(pattern, exe_output, re.IGNORECASE | re.DOTALL)
        if match:
            error_type = err_type
            error_message = (match.group(1) if match.lastindex else match.group(0)).strip()[:500]
            platform_matched = True
            break

    # 检测常见的Python错误模式
    error_patterns = [
        # ImportError
        (r"ModuleNotFoundError|ImportError:\s*(.+?)(?:\n|$)", "ImportError"),
        # ValueError
        (r"ValueError:\s*(.+?)(?:\n|$)", "ValueError"),
        # TypeError
        (r"TypeError:\s*(.+?)(?:\n|$)", "TypeError"),
        # RuntimeError
        (r"RuntimeError:\s*(.+?)(?:\n|$)", "RuntimeError"),
        # KeyError
        (r"KeyError:\s*['\"](.+?)['\"]", "KeyError"),
        # FileNotFoundError
        (r"FileNotFoundError:\s*(.+?)(?:\n|$)", "FileNotFoundError"),
        # TimeoutError
        (r"TimeoutError:\s*(.+?)(?:\n|$)", "TimeoutError"),
        # SyntaxError
        (r"SyntaxError:\s*(.+?)(?:\n|$)", "SyntaxError"),
        # AttributeError
        (r"AttributeError:\s*(.+?)(?:\n|$)", "AttributeError"),
        # IndexError
        (r"IndexError:\s*(.+?)(?:\n|$)", "IndexError"),
        # MemoryError
        (r"MemoryError:\s*(.+?)(?:\n|$)", "MemoryError"),
        # ZeroDivisionError
        (r"ZeroDivisionError:\s*(.+?)(?:\n|$)", "ZeroDivisionError"),
        # FPDF/报告库相关错误
        (r"FPDF.*?DeprecationWarning|DeprecationWarning.*?FPDF", "FPDFDeprecationWarning"),
        # matplotlib 字体相关错误
        (r"Font.*?not found|FontProperties.*?not found", "FontNotFoundError"),
        # Unicode错误
        (r"UnicodeDecodeError|UnicodeEncodeError|UnicodeError", "UnicodeError"),
        # 一般错误
        (r"(?:Error|Exception|Error:)\s*(.+?)(?:\n|$)", "RuntimeError"),
        # 通用错误检测
        (r"Traceback \(most recent call last\):(.+?)(?:\n\n|\Z)", "PythonError"),
    ]

    # 未命中平台级前缀时，再按 Python traceback 模式匹配
    if not platform_matched:
        for pattern, err_type in error_patterns:
            match = re.search(pattern, exe_output, re.IGNORECASE | re.DOTALL)
            if match:
                error_type = err_type
                # 提取错误消息，清理格式
                error_msg = match.group(1) if match.lastindex else match.group(0)
                # 限制错误消息长度，避免过长
                error_msg = error_msg.strip()[:500] if error_msg else exe_output[:500]
                error_message = error_msg
                break

    # 检查是否确实有错误（排除 "Success" 等正常输出）
    has_error = (
        platform_matched or
        error_type != "Unknown" or
        ("Error" in exe_output and "Success" not in exe_output) or
        ("error" in exe_output.lower() and "0 error" not in exe_output.lower())
    ) and not (
        # 排除成功的输出
        exe_output.strip().endswith("OK") or
        "Successfully" in exe_output or
        "successfully" in exe_output
    )

    # 纯 FPDF 弃用警告不应触发自修复循环；真正的异常会由 Traceback/Exception/Error 模式命中。
    if error_type == "FPDFDeprecationWarning" and not re.search(
        r"Traceback \(most recent call last\)|\b(?:RuntimeError|ValueError|TypeError|KeyError|FileNotFoundError|AttributeError|ImportError|ModuleNotFoundError|Exception)\b",
        exe_output,
        re.IGNORECASE,
    ):
        return result

    # 进一步检测：如果输出中包含 "Error" 但不是真正的错误，也需要过滤
    if "Error" in exe_output and "[Error]:" in exe_output:
        has_error = True
    elif error_type == "Unknown" and "error" in exe_output.lower():
        # 可能是未知的错误格式，尝试提取整段
        error_type = "RuntimeError"
        error_message = exe_output[:500]

    if not has_error:
        return result

    if _is_obsolete_yutu_runtime_error(error_type, error_message, exe_output):
        return result

    result["has_error"] = True
    result["error_type"] = error_type
    result["error_message"] = error_message

    # 精确去重：仅当 error_type + error_message 完全一致时视为已存在。
    # 旧逻辑用“3 个共同关键词”做相似判定，Python 报错充满通用词，极易把本质不同的错误误判为
    # “相似”而漏记，是雨途斩棘录长期不增长的主要原因。现改为精确哈希去重，让每个新错误都能入库。
    try:
        error_hash = compute_error_hash(error_type, error_message)
        if get_error_by_hash(error_hash):
            result["similar_found"] = True
    except Exception as e:
        print(f"检查重复错误失败: {e}")

    # 自动记录错误到雨途斩棘录（以“待验证”状态入库；同一 session 后续成功运行后再升级为已验证）
    if not result["similar_found"]:
        try:
            solution = generate_solution_suggestion(error_type, error_message, code_str)
            solution_code = generate_fix_code(error_type, error_message, code_str)
            code_snippet = _truncate_history_text(code_str, 1200)

            add_error_solution(
                error_type=error_type,
                error_message=error_message,
                error_context=f"工作区: {workspace_dir}\n代码片段: {code_snippet}",
                solution=solution,
                solution_code=solution_code,
                confidence=0.5,  # 报错瞬间尚待验证，置信度放低
                created_by="system_auto",
                verification_status="pending",
                verified_count=0,
                failure_count=1,
                resolution_evidence="待验证：需同一 session 后续代码成功运行后自动确认",
            )
            result["recorded"] = True
            if session_id:
                try:
                    _SESSION_PENDING_ERROR_HASH[str(session_id)] = compute_error_hash(
                        error_type, error_message
                    )
                except Exception:
                    pass
            print(f"[雨途斩棘录] 记录待验证错误: {error_type} - {error_message[:50]}...")
        except Exception as e:
            print(f"[雨途斩棘录] 自动记录失败: {e}")

    return result


def generate_solution_suggestion(error_type: str, error_message: str, code_str: str) -> str:
    """根据错误类型和消息生成解决方案建议"""
    if error_type == "TypeError" and re.search(
        r"(missing\s+\d+\s+required positional argument|unexpected keyword argument|takes\s+\d+\s+positional argument)",
        error_message,
        re.IGNORECASE,
    ):
        return "检查函数/方法定义与调用签名是否一致，确认位置参数数量、关键字参数名称、默认值以及所用库版本下的 API 写法完全匹配。对于自定义函数，先统一定义再调用；对于 pandas / matplotlib / report 相关方法，务必按当前版本文档传参。"
    suggestions = {
        "ImportError": "不要在分析代码中临时 pip install；先确认是否为必要依赖。必要依赖应纳入平台预置环境，非必要依赖改用 pandas/matplotlib/reportlab/agent_utils 等已预置能力。",
        "ValueError": "检查输入数据的类型和格式，确保参数值在有效范围内。",
        "TypeError": "检查变量类型，确保操作符两边的数据类型兼容。",
        "FileNotFoundError": "检查文件路径是否正确，确保文件存在于指定位置。",
        "UnicodeError": "检查文件编码，可能需要指定正确的编码格式（如 encoding='utf-8'）。",
        "SyntaxError": "检查代码语法，确保Python语法正确。",
        "KeyError": "检查字典键是否存在，使用 .get() 方法或先检查键是否存在。",
        "IndexError": "检查列表/数组索引是否越界，确保索引值在有效范围内。",
        "AttributeError": "检查对象是否有该属性，确保使用正确的属性名。",
        "FontNotFoundError": "使用平台预置的 assets/fonts 字体和 agent_utils 报告工具，不要猜测或扫描不存在的系统字体路径。",
        "FPDFDeprecationWarning": "使用 fpdf2 替代 fpdf，或更新 FPDF 库到最新版本。",
    }
    return suggestions.get(error_type, f"遇到 {error_type} 错误，请检查代码逻辑并参考错误消息进行修复。")


def generate_fix_code(error_type: str, error_message: str, code_str: str) -> str:
    """生成修复代码的示例"""
    if error_type == "TypeError" and re.search(
        r"(missing\s+\d+\s+required positional argument|unexpected keyword argument|takes\s+\d+\s+positional argument)",
        error_message,
        re.IGNORECASE,
    ):
        return '''# 解决方案：先统一函数定义与调用签名，再执行
def build_summary(df, metrics, top_n=10):
    # 函数定义里的参数名、顺序、默认值要与调用处保持一致
    return {"rows": len(df), "metrics": metrics[:top_n]}

# 正确调用：参数数量与名称必须完全匹配
summary = build_summary(df, metrics, top_n=5)

# 如果是第三方库方法报错，请先确认当前版本文档中的参数签名
# 例如：不要给不支持的参数名，不要遗漏必填位置参数
'''
    fix_examples = {
        "ImportError": '''# 解决方案：不要在分析代码中临时安装依赖
# 1. 优先使用平台已预置库：pandas、numpy、matplotlib、seaborn、reportlab、agent_utils 等
# 2. 如果确属必要依赖，将模块名记录到“环境预置待办”，由平台管理员统一安装
# 3. 当前分析先给出可替代实现或明确说明该依赖缺失导致的范围限制
try:
    import pandas as pd
except ImportError as exc:
    raise RuntimeError("平台必要依赖 pandas 未就绪，请纳入环境预置") from exc
''',
        "FileNotFoundError": '''# 解决方案：检查文件是否存在，或使用绝对路径
import os

file_path = "your_file.csv"
if os.path.exists(file_path):
    # 读取文件
    pass
else:
    print(f"文件不存在: {file_path}")
    # 列出工作区文件帮助调试
    print("工作区文件:", os.listdir("."))
''',
        "UnicodeError": '''# 解决方案：指定正确的编码格式
import chardet

# 检测文件编码
with open("file.csv", "rb") as f:
    raw_data = f.read()
    result = chardet.detect(raw_data)
    encoding = result["encoding"]

# 使用检测到的编码读取文件
with open("file.csv", "r", encoding=encoding) as f:
    content = f.read()
''',
    }
    return fix_examples.get(error_type, "")

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.pagesizes import A4


# 动态生成 matplotlib 中文支持代码（使用运行时解析的字体路径）
def get_chinese_matplotlib_setup() -> str:
    """
    生成 matplotlib 中文支持代码
    使用动态路径避免硬编码
    """
    font_dir = _FONT_DIR if '_FONT_DIR' in globals() else os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "../../assets/fonts"
    )
    return build_matplotlib_setup_snippet(font_dir)

# 初始化时生成一次（如果 _FONT_DIR 已可用）
Chinese_matplot_str = get_chinese_matplotlib_setup() if '_FONT_DIR' in globals() else get_chinese_matplotlib_setup()


def execute_code_safe(
    code_str: str, workspace_dir: str = None, timeout_sec: int = 120
) -> str:
    """在独立进程中执行代码，支持超时，避免阻塞主进程。"""
    if workspace_dir is None:
        workspace_dir = WORKSPACE_BASE_DIR
    exec_cwd = os.path.abspath(workspace_dir)
    os.makedirs(exec_cwd, exist_ok=True)
    tmp_path = None
    try:
        normalized_code = _prepare_python_code_for_execution(code_str)
        fd, tmp_path = tempfile.mkstemp(suffix=".py", dir=exec_cwd)
        os.close(fd)
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(normalized_code)
        # 在子进程中设置无界面环境变量，避免 GUI 后端
        child_env = os.environ.copy()
        child_env.setdefault("MPLBACKEND", "Agg")
        child_env.setdefault("QT_QPA_PLATFORM", "offscreen")
        # 显式设置 R 环境路径，解决 libRblas.dylib 加载问题
        try:
            r_home = subprocess.check_output(["R", "RHOME"], text=True, timeout=5).strip()
            if r_home and os.path.exists(r_home):
                child_env.setdefault("R_HOME", r_home)
                r_lib = os.path.join(r_home, "lib")
                brew_lib = "/opt/homebrew/lib"

                # 构造库搜索路径，包含 R 自身库和 Homebrew 公共库
                lib_paths = [r_lib]
                if os.path.exists(brew_lib):
                    lib_paths.append(brew_lib)

                # 解决 libRblas.dylib 缺失问题：在 workspace 下创建软连接文件夹以引导 rpy2 (macOS brew 常见问题)
                fake_lib_dir = os.path.abspath(os.path.join(workspace_dir, ".lib"))
                os.makedirs(fake_lib_dir, exist_ok=True)
                fake_blas = os.path.join(fake_lib_dir, "libRblas.dylib")
                target_r_lib = os.path.join(r_lib, "libR.dylib")
                if not os.path.exists(fake_blas) and os.path.exists(target_r_lib):
                    try:
                        os.symlink(target_r_lib, fake_blas)
                    except:
                        pass
                if os.path.exists(fake_lib_dir):
                    lib_paths.insert(0, fake_lib_dir)

                path_str = ":".join(lib_paths)

                if "DYLD_LIBRARY_PATH" in child_env:
                    child_env["DYLD_LIBRARY_PATH"] = f"{path_str}:{child_env['DYLD_LIBRARY_PATH']}"
                else:
                    child_env["DYLD_LIBRARY_PATH"] = path_str

                # 设置多种路径变量以增强兼容性
                child_env["LD_LIBRARY_PATH"] = child_env["DYLD_LIBRARY_PATH"]
                child_env["DYLD_FALLBACK_LIBRARY_PATH"] = child_env["DYLD_LIBRARY_PATH"]
        except Exception:
            # 兜底常用路径
            r_home = "/opt/homebrew/opt/r/lib/R"
            if os.path.exists(r_home):
                child_env.setdefault("R_HOME", r_home)
                r_lib = os.path.join(r_home, "lib")
                child_env["DYLD_LIBRARY_PATH"] = f"{r_lib}:/opt/homebrew/lib"
                child_env["LD_LIBRARY_PATH"] = child_env["DYLD_LIBRARY_PATH"]

        # 设置 PYTHONPATH 包含 backend.py 所在目录，使 agent_utils 可用
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        if "PYTHONPATH" in child_env:
            child_env["PYTHONPATH"] = f"{backend_dir}:{child_env['PYTHONPATH']}"
        else:
            child_env["PYTHONPATH"] = backend_dir

        runtime_bin_dir = _ensure_runtime_cli_shims(exec_cwd, backend_dir)
        if runtime_bin_dir:
            child_env["PATH"] = f"{runtime_bin_dir}:{child_env.get('PATH', '')}".rstrip(":")

        child_env.pop("DISPLAY", None)

        # 注入确定性的工作目录/产物目录环境变量：模型代码可直接用 os.environ 取绝对路径，
        # 避免依赖对 cwd 的猜测而把 generated/ 前缀重复拼接（如 generated/generated/xxx.csv）。
        generated_dir = os.path.join(exec_cwd, "generated")
        os.makedirs(generated_dir, exist_ok=True)
        child_env["WORKSPACE_DIR"] = exec_cwd
        child_env["GENERATED_DIR"] = generated_dir

        completed = subprocess.run(
            [sys.executable, tmp_path],
            cwd=exec_cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            env=child_env,
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        if completed.returncode != 0:
            return f"[Error]: Python process exited with exit code {completed.returncode}\n{output}"
        return output
    except subprocess.TimeoutExpired:
        return f"[Timeout]: execution exceeded {timeout_sec} seconds"
    except Exception as e:
        return f"[Error]: {str(e)}"
    finally:
        try:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


def _ensure_runtime_cli_shims(workspace_dir: str, backend_dir: str) -> str:
    shim_dir = Path(workspace_dir).resolve() / ".runtime_bin"
    shim_dir.mkdir(parents=True, exist_ok=True)

    markdown2pdf_shim = shim_dir / "markdown2pdf"
    shim_code = f'''#!{sys.executable}
import argparse
import sys
from pathlib import Path

sys.path.insert(0, {backend_dir!r})

from pdf_utils import generate_pdf


def main() -> int:
    parser = argparse.ArgumentParser(prog="markdown2pdf")
    parser.add_argument("input", nargs="?")
    parser.add_argument("-o", "--output")
    parser.add_argument("--title")
    parser.add_argument("--author")
    args, _extras = parser.parse_known_args()

    if not args.input:
        print("markdown2pdf shim requires an input markdown file", file=sys.stderr)
        return 2

    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = (Path.cwd() / input_path).resolve()
    if not input_path.exists() or not input_path.is_file():
        print(f"markdown2pdf shim input not found: {{input_path}}", file=sys.stderr)
        return 2

    output_path = Path(args.output) if args.output else input_path.with_suffix(".pdf")
    if not output_path.is_absolute():
        output_path = (Path.cwd() / output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    markdown_text = input_path.read_text(encoding="utf-8", errors="replace")
    ok = generate_pdf(markdown_text, str(output_path), title=args.title or None, author=args.author or None)
    if not ok:
        print(f"markdown2pdf shim failed to generate PDF: {{output_path}}", file=sys.stderr)
        return 1

    print(str(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    markdown2pdf_shim.write_text(shim_code, encoding="utf-8")
    markdown2pdf_shim.chmod(0o755)
    return str(shim_dir)


def _attempt_join_split_newline_literals(code_str: str) -> str:
    lines = str(code_str or "").splitlines()
    if len(lines) < 2:
        return str(code_str or "")

    merged_lines: List[str] = []
    index = 0
    while index < len(lines):
        current = lines[index]
        if index + 1 < len(lines):
            next_line = lines[index + 1]
            stripped_current = current.rstrip()
            stripped_next = next_line.lstrip()
            repaired = False
            for quote in ("'", '"'):
                if stripped_current.endswith(quote) and stripped_next.startswith(quote):
                    merged_lines.append(f"{stripped_current[:-1]}{quote}\\n{quote}{stripped_next[1:]}")
                    index += 2
                    repaired = True
                    break
            if repaired:
                continue
        merged_lines.append(current)
        index += 1

    return "\n".join(merged_lines)


def _prepare_python_code_for_execution(code_str: str) -> str:
    normalized_code = str(code_str or "")
    try:
        compile(normalized_code, "<deepanalyze-runtime>", "exec")
        return normalized_code
    except SyntaxError as exc:
        repaired_code = normalized_code
        syntax_message = str(exc)
        if "unterminated string literal" in syntax_message or "EOL while scanning string literal" in syntax_message:
            repaired_code = _attempt_join_split_newline_literals(normalized_code)
            try:
                compile(repaired_code, "<deepanalyze-runtime-repaired>", "exec")
                return repaired_code
            except SyntaxError:
                pass

        line_no = int(getattr(exc, "lineno", 0) or 0)
        context_lines = normalized_code.splitlines()
        start = max(0, line_no - 2)
        end = min(len(context_lines), line_no + 1)
        snippet = "\n".join(
            f"{idx + 1}: {context_lines[idx]}" for idx in range(start, end)
        )
        raise RuntimeError(
            f"Python syntax precheck failed before execution: {exc.msg} at line {line_no}.\n{snippet}"
        ) from exc


READONLY_SQL_START_KEYWORDS = {"select", "with", "explain"}
FORBIDDEN_SQL_KEYWORDS = {
    "alter",
    "attach",
    "call",
    "copy",
    "create",
    "delete",
    "detach",
    "drop",
    "execute",
    "grant",
    "insert",
    "load",
    "merge",
    "pragma",
    "replace",
    "revoke",
    "truncate",
    "unload",
    "update",
    "vacuum",
}
EXECUTION_LANGUAGE_ALIASES = {
    "": "python",
    "py": "python",
    "python": "python",
    "python3": "python",
    "marketplace": "marketplace",
    "market": "marketplace",
    "sql": "sql",
    "postgres": "sql",
    "postgresql": "sql",
    "mysql": "sql",
    "sqlite": "sql",
    "mssql": "sql",
    "sqlserver": "sql",
    "oracle": "sql",
    "r": "r",
    "rscript": "r",
}


def _normalize_execution_language(language: str, code: str = "") -> str:
    normalized = str(language or "").strip().lower()
    if normalized in EXECUTION_LANGUAGE_ALIASES:
        return EXECUTION_LANGUAGE_ALIASES[normalized]
    code_head = str(code or "").strip().lower()
    if re.match(r"^(with|select|explain)\b", code_head):
        return "sql"
    return "python"


def _extract_executable_blocks_from_body(search_body: str) -> List[Dict[str, str]]:
    body = str(search_body or "").strip()
    if not body:
        return []

    executable_blocks: List[Dict[str, str]] = []
    for fence_match in re.finditer(
        r"```\s*([A-Za-z0-9_+.-]*)\s*\n(.*?)```",
        body,
        re.DOTALL,
    ):
        raw_language = fence_match.group(1) or ""
        code = (fence_match.group(2) or "").strip()
        if not code:
            continue
        executable_blocks.append(
            {
                "language": _normalize_execution_language(raw_language, code),
                "raw_language": raw_language,
                "code": code,
            }
        )
    if executable_blocks:
        return executable_blocks

    leading_fence_match = re.match(
        r"^```\s*([A-Za-z0-9_+.-]*)\s*\n?(.*)$",
        body,
        re.DOTALL,
    )
    if leading_fence_match:
        raw_language = leading_fence_match.group(1) or ""
        code = re.sub(r"\n?```\s*$", "", leading_fence_match.group(2) or "", flags=re.DOTALL).strip()
        if not code:
            return []
        return [
            {
                "language": _normalize_execution_language(raw_language, code),
                "raw_language": raw_language,
                "code": code,
            }
        ]

    return [
        {
            "language": _normalize_execution_language("", body),
            "raw_language": "",
            "code": body,
        }
    ]


def _extract_executable_blocks(response_text: str) -> List[Dict[str, str]]:
    text_body = str(response_text or "")
    code_matches = list(re.finditer(r"<code>(.*?)</code>", text_body, re.DOTALL | re.IGNORECASE))
    if code_matches:
        executable_blocks: List[Dict[str, str]] = []
        for code_match in code_matches:
            executable_blocks.extend(_extract_executable_blocks_from_body(code_match.group(1)))
        return executable_blocks
    return _extract_executable_blocks_from_body(text_body)


def _extract_executable_block(response_text: str) -> Dict[str, str]:
    """Extract the first executable Code/fenced block and normalize its language."""
    executable_blocks = _extract_executable_blocks(response_text)
    if executable_blocks:
        return executable_blocks[0]
    return {
        "language": _normalize_execution_language("", ""),
        "raw_language": "",
        "code": "",
    }


def _strip_sql_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", str(sql or ""), flags=re.DOTALL)
    sql = re.sub(r"--.*?$", " ", sql, flags=re.MULTILINE)
    return sql.strip()


def _split_sql_statements(sql: str) -> List[str]:
    statements: List[str] = []
    current: List[str] = []
    in_single_quote = False
    in_double_quote = False
    escaped = False

    for char in str(sql or ""):
        if char == "'" and not in_double_quote and not escaped:
            in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote and not escaped:
            in_double_quote = not in_double_quote

        if char == ";" and not in_single_quote and not in_double_quote:
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
            escaped = False
            continue

        current.append(char)
        if char == "\\" and (in_single_quote or in_double_quote):
            escaped = not escaped
        else:
            escaped = False

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def _validate_single_readonly_sql(statement: str) -> str:
    cleaned = str(statement or "").strip()
    if not cleaned:
        raise ValueError("SQL 不能为空")
    cleaned = cleaned.rstrip(";\n\t ")
    first_keyword_match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\b", cleaned)
    first_keyword = first_keyword_match.group(1).lower() if first_keyword_match else ""
    if first_keyword not in READONLY_SQL_START_KEYWORDS:
        raise ValueError("当前 SQL Runner 仅允许 SELECT / WITH / EXPLAIN 等只读查询")
    tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", cleaned.lower()))
    blocked = sorted(tokens & FORBIDDEN_SQL_KEYWORDS)
    if blocked:
        raise ValueError(f"SQL 包含禁止的写入或管理关键字: {', '.join(blocked)}")
    return cleaned


def _parse_readonly_sql_statements(sql: str, allow_multiple: bool = False) -> List[str]:
    cleaned = _strip_sql_comments(sql).strip()
    if not cleaned:
        raise ValueError("SQL 不能为空")

    statements = [_validate_single_readonly_sql(part) for part in _split_sql_statements(cleaned)]
    if not statements:
        raise ValueError("SQL 不能为空")
    if not allow_multiple and len(statements) > 1:
        raise ValueError("当前 SQL Runner 仅允许单条只读 SQL 语句")
    return statements


def _validate_readonly_sql(sql: str) -> str:
    return _parse_readonly_sql_statements(sql, allow_multiple=False)[0]


def _split_top_level_csv_items(segment: str) -> List[str]:
    items: List[str] = []
    current: List[str] = []
    depth = 0
    in_single_quote = False
    in_double_quote = False
    escaped = False

    for char in str(segment or ""):
        if in_single_quote:
            current.append(char)
            if char == "\\" and not escaped:
                escaped = True
            elif char == "'" and not escaped:
                in_single_quote = False
            else:
                escaped = False
            continue

        if in_double_quote:
            current.append(char)
            if char == '"' and not escaped:
                in_double_quote = False
            escaped = (char == "\\" and not escaped)
            continue

        if char == "'":
            in_single_quote = True
            escaped = False
            current.append(char)
            continue
        if char == '"':
            in_double_quote = True
            escaped = False
            current.append(char)
            continue
        if char == "(":
            depth += 1
            current.append(char)
            continue
        if char == ")":
            depth = max(0, depth - 1)
            current.append(char)
            continue
        if char == "," and depth == 0:
            items.append("".join(current))
            current = []
            continue

        current.append(char)

    tail = "".join(current)
    if tail:
        items.append(tail)
    return items


def _find_top_level_sql_keyword(sql: str, keyword: str, start: int = 0) -> int:
    text = str(sql or "")
    lower_text = text.lower()
    needle = str(keyword or "").lower()
    if not needle:
        return -1

    depth = 0
    in_single_quote = False
    in_double_quote = False
    escaped = False
    i = 0

    while i < len(text):
        char = text[i]

        if in_single_quote:
            if char == "\\" and not escaped:
                escaped = True
            elif char == "'" and not escaped:
                in_single_quote = False
            else:
                escaped = False
            i += 1
            continue

        if in_double_quote:
            if char == '"' and not escaped:
                in_double_quote = False
            escaped = (char == "\\" and not escaped)
            i += 1
            continue

        if char == "'":
            in_single_quote = True
            escaped = False
            i += 1
            continue
        if char == '"':
            in_double_quote = True
            escaped = False
            i += 1
            continue
        if char == "(":
            depth += 1
            i += 1
            continue
        if char == ")":
            depth = max(0, depth - 1)
            i += 1
            continue

        if depth == 0 and i >= start and lower_text.startswith(needle, i):
            before = lower_text[i - 1] if i > 0 else " "
            after_index = i + len(needle)
            after = lower_text[after_index] if after_index < len(lower_text) else " "
            if not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_"):
                return i

        i += 1

    return -1


def _extract_select_alias_map(sql: str) -> Dict[str, str]:
    text = str(sql or "")
    select_pos = _find_top_level_sql_keyword(text, "select")
    from_pos = _find_top_level_sql_keyword(text, "from", (select_pos + 6) if select_pos >= 0 else 0)
    if select_pos < 0 or from_pos < 0 or from_pos <= select_pos:
        return {}

    alias_map: Dict[str, str] = {}
    select_segment = text[select_pos + len("select"):from_pos]
    sql_keywords = {
        "from", "where", "group", "order", "having", "limit", "offset", "fetch",
        "union", "intersect", "except", "asc", "desc", "and", "or", "when", "then", "else", "end",
    }

    for raw_item in _split_top_level_csv_items(select_segment):
        item = raw_item.strip()
        if not item:
            continue

        alias = ""
        expression = ""
        as_match = re.match(r"(?is)(.+?)\s+as\s+([A-Za-z_][A-Za-z0-9_$]*)$", item)
        if as_match:
            expression = as_match.group(1).strip()
            alias = as_match.group(2).strip()
        else:
            bare_match = re.match(r"(?is)(.+?)\s+([A-Za-z_][A-Za-z0-9_$]*)$", item)
            if bare_match:
                expression_candidate = bare_match.group(1).strip()
                alias_candidate = bare_match.group(2).strip()
                if (
                    alias_candidate.lower() not in sql_keywords
                    and re.search(r"[\s()'\"+\-*/]", expression_candidate)
                ):
                    expression = expression_candidate
                    alias = alias_candidate

        if alias and expression:
            alias_map[alias.lower()] = expression

    return alias_map


def _replace_group_by_aliases(sql: str, alias_map: Dict[str, str]) -> Tuple[str, bool]:
    text = str(sql or "")
    if not text or not alias_map:
        return text, False

    group_by_pos = _find_top_level_sql_keyword(text, "group by")
    if group_by_pos < 0:
        return text, False

    clause_start = group_by_pos + len("group by")
    end_positions = [
        pos
        for pos in (
            _find_top_level_sql_keyword(text, "having", clause_start),
            _find_top_level_sql_keyword(text, "order by", clause_start),
            _find_top_level_sql_keyword(text, "limit", clause_start),
            _find_top_level_sql_keyword(text, "offset", clause_start),
            _find_top_level_sql_keyword(text, "fetch", clause_start),
            _find_top_level_sql_keyword(text, "union", clause_start),
            _find_top_level_sql_keyword(text, "intersect", clause_start),
            _find_top_level_sql_keyword(text, "except", clause_start),
        )
        if pos >= 0
    ]
    clause_end = min(end_positions) if end_positions else len(text)
    clause_body = text[clause_start:clause_end]
    rebuilt_items: List[str] = []
    changed = False

    for raw_item in _split_top_level_csv_items(clause_body):
        item = raw_item.strip()
        replacement = alias_map.get(item.lower()) if item else None
        if replacement:
            rebuilt_items.append(replacement)
            changed = True
        else:
            rebuilt_items.append(raw_item)

    if not changed:
        return text, False

    rewritten_body = ", ".join(part.strip() for part in rebuilt_items if str(part).strip())
    suffix = text[clause_end:]
    if suffix and not suffix[:1].isspace():
        suffix = " " + suffix
    return f"{text[:clause_start]} {rewritten_body}{suffix}", True


def _normalize_sql_for_dialect(sql: str, db_type: str) -> Tuple[str, List[str]]:
    normalized_sql = str(sql or "")
    notes: List[str] = []

    alias_map = _extract_select_alias_map(normalized_sql)
    normalized_sql, group_by_rewritten = _replace_group_by_aliases(normalized_sql, alias_map)
    if group_by_rewritten:
        notes.append("group_by_alias_expanded")

    if db_type != "postgresql" and re.search(r"\bilike\b", normalized_sql, re.IGNORECASE):
        normalized_sql = re.sub(r"\bilike\b", "LIKE", normalized_sql, flags=re.IGNORECASE)
        notes.append("ilike_downgraded_to_like")

    return normalized_sql, notes


def _should_retry_sql_with_grouping_fix(exc: Exception) -> bool:
    message = str(exc or "")
    return (
        "must appear in the GROUP BY clause" in message
        or "GroupingError" in message
        or "not a GROUP BY expression" in message
    )


def _postgresql_sql_error_hint(exc: Exception, protocol_type: str) -> str:
    """Give bounded hints for known PostgreSQL errors without changing the query."""
    if protocol_type != "postgresql":
        return ""
    original = getattr(exc, "orig", None)
    code = getattr(original, "pgcode", None) or getattr(original, "sqlstate", None)
    if code == "42702":
        return "JOIN 存在同名字段时，请核对字段归属并使用表别名限定，不能猜测所属表。"
    if code == "42803":
        return "请核对 SELECT、聚合和 GROUP BY 的分组粒度；必要时先用子查询或 CTE 聚合，避免盲目增加分组字段。"
    detail = str(getattr(getattr(original, "diag", None), "message_primary", "") or original or "")
    if code == "0A000" and "distinct is not implemented for window functions" in detail.lower():
        return ("PostgreSQL 不支持该 DISTINCT 窗口聚合；仅全分区统计可先按原分区键和过滤条件聚合再关联，"
                "核对行数、粒度和 NULL 匹配。排序或滑动窗口帧须另行实现并保留原窗口语义。")
    return ""


def execute_sql_safe(
    sql: str,
    workspace_dir: str,
    db_source: Optional[Dict[str, Any]],
    max_rows: int = 50000,
    timeout_sec: int = 120,
) -> str:
    """Execute a single read-only SQL statement and materialize returned rows."""
    from sql_dataset_artifacts import materialize_sql_dataset, render_sql_preview, sql_artifact_notes

    if not db_source or not isinstance(db_source, dict):
        return "[SQL Error]: 当前分析未选择可执行 SQL 的数据库数据源"

    def _format_sql_columns(column_names: List[str]) -> str:
        return ", ".join(str(item) for item in column_names) if column_names else "(none)"

    def _format_sql_result_output(
        *,
        source_label: str,
        dialect: str,
        rows: List[tuple],
        columns: List[str],
        truncated: bool,
        duration_ms: int,
        output_name: str,
        artifact_notes: str = "",
        sql_notes: str = "none",
        statement_suffix: str = "",
    ) -> str:
        preview_text, preview_note, _preview_stats = render_sql_preview(columns, rows)
        if truncated:
            preview_note += f" 行数达到上限，仅物化前 {len(rows)} 行；需要完整明细时请先用更窄条件、聚合或分页 SQL 继续取数。"
        return (
            f"[SQL OK] source={source_label}, dialect={dialect}{statement_suffix}, rows={len(rows)}, "
            f"columns={len(columns)}, truncated={str(truncated).lower()}, duration_ms={duration_ms}, "
            f"sql_notes={sql_notes}\n"
            f"[SQL Output] generated/{output_name}\n"
            f"{artifact_notes}"
            f"[SQL Columns] {_format_sql_columns(columns)}\n"
            f"[SQL Preview Note] {preview_note}\n"
            f"[SQL Preview]\n{preview_text}"
        )

    engine = None
    protocol_type = ""
    try:
        source_config = db_source.get("config") or {}
        db_type = normalize_db_type(db_source.get("db_type") or db_source.get("dbType"))
        protocol_type = get_db_protocol_type(db_type)

        # MaxCompute 走专用执行路径
        if db_type == "maxcompute":
            safe_sql_statements = _parse_readonly_sql_statements(sql, allow_multiple=True)
            results: List[str] = []
            for stmt in safe_sql_statements:
                results.append(_execute_sql_maxcompute(stmt, workspace_dir, db_source, max_rows, max(timeout_sec, 300)))
            return "\n\n".join(results)

        safe_sql_statements = _parse_readonly_sql_statements(sql, allow_multiple=True)
        config = db_source.get("config") if isinstance(db_source.get("config"), dict) else {}
        source_label = str(db_source.get("label") or db_source.get("id") or db_type)
        engine = build_db_engine(db_type, config)
        outputs: List[str] = []

        with engine.connect() as conn:
            try:
                if protocol_type == "postgresql":
                    conn.execute(text(f"SET statement_timeout = {int(timeout_sec * 1000)}"))
                elif protocol_type == "mysql":
                    conn.execute(text(f"SET SESSION MAX_EXECUTION_TIME={int(timeout_sec * 1000)}"))
            except Exception:
                pass

            for statement_index, safe_sql in enumerate(safe_sql_statements, start=1):
                started_at = time_module.time()
                rows = []
                columns: List[str] = []
                truncated = False
                sql_notes: List[str] = []

                effective_sql, sql_notes = _normalize_sql_for_dialect(safe_sql, protocol_type)
                try:
                    result = conn.execute(text(effective_sql))
                except Exception as sql_exc:
                    if _should_retry_sql_with_grouping_fix(sql_exc):
                        retried_sql, retried_changed = _replace_group_by_aliases(
                            safe_sql,
                            _extract_select_alias_map(safe_sql),
                        )
                        if retried_changed and retried_sql.strip() != effective_sql.strip():
                            result = conn.execute(text(retried_sql))
                            effective_sql = retried_sql
                            sql_notes = list(dict.fromkeys(sql_notes + ["group_by_alias_retry"]))
                        else:
                            raise
                    else:
                        raise
                if result.returns_rows:
                    columns = list(result.keys())
                    fetched = result.fetchmany(max_rows + 1)
                    if len(fetched) > max_rows:
                        truncated = True
                        fetched = fetched[:max_rows]
                    rows = [tuple(row) for row in fetched]

                generated_dir = Path(workspace_dir) / "generated"
                generated_dir.mkdir(parents=True, exist_ok=True)
                safe_source = re.sub(r"[^A-Za-z0-9_.-]+", "_", source_label).strip("_") or "database"
                output_path = uniquify_path(generated_dir / f"sql_result_{safe_source}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.parquet")
                artifact = materialize_sql_dataset(
                    rows, columns, output_path, source_id=db_source.get("id", source_label),
                    dialect=db_type, sql=effective_sql, truncated=truncated,
                )
                output_path = Path(artifact["output_path"])

                elapsed_ms = int((time_module.time() - started_at) * 1000)
                statement_suffix = (
                    f", statement={statement_index}/{len(safe_sql_statements)}"
                    if len(safe_sql_statements) > 1
                    else ""
                )
                outputs.append(_format_sql_result_output(
                    source_label=source_label,
                    dialect=db_type,
                    rows=rows,
                    columns=columns,
                    truncated=truncated,
                    duration_ms=elapsed_ms,
                    output_name=output_path.name,
                    artifact_notes=sql_artifact_notes(artifact),
                    sql_notes=','.join(sql_notes) if sql_notes else 'none',
                    statement_suffix=statement_suffix,
                ))

        return "\n\n".join(outputs)
    except Exception as exc:
        hint = _postgresql_sql_error_hint(exc, protocol_type)
        return f"[SQL Error]: {str(exc)}" + (f"\n[SQL 修复提示] {hint}" if hint else "")
    finally:
        if engine is not None:
            try:
                engine.dispose()
            except Exception as dispose_error:
                logging.getLogger(__name__).warning("SQL engine disposal failed (%s)", type(dispose_error).__name__)


def _python_code_appears_to_query_database(code_str: str) -> bool:
    code = str(code_str or "")
    if not code.strip():
        return False
    db_patterns = [
        r"\bread_sql(?:_query|_table)?\s*\(",
        r"\bcreate_engine\s*\(",
        r"\bsqlalchemy\b",
        r"\bpsycopg2\b",
        r"\bpymysql\b",
        r"\bmysql\.connector\b",
        r"\bpyodbc\b",
        r"\bcx_Oracle\b",
        r"\boracledb\b",
        r"\bsqlite3\.connect\s*\(",
        r"\bcursor\.execute\s*\(\s*[furbFURB]*['\"]\s*(?:select|with|explain)\b",
    ]
    return any(re.search(pattern, code, re.IGNORECASE) for pattern in db_patterns)


def _build_sql_first_guard_message(analysis_language: str = "zh-CN") -> str:
    if normalize_analysis_language(analysis_language) == "en":
        return (
            "[SQL-first Guard]: Connected database sources are active. "
            "The first executable database access must be a read-only `<Code>```sql` block that materializes a compact dataset under generated/. "
            "Python/R may be used after SQL has reduced the data, or directly only for uploaded CSV/Excel/small local files."
        )
    return (
        "[SQL-first Guard]: 当前已连接数据库数据源。第一次可执行数据库访问必须先使用只读 "
        "`<Code>```sql` 查询，生成 generated/ 下的较小 Parquet 数据集（附兼容 CSV）；之后才能用 Python/R 做统计、建模和可视化。"
        "只有上传的 CSV/Excel 或明确的小型本地文件分析可以直接使用 Python/R。"
    )


def execute_r_code_safe(code_str: str, workspace_dir: str = None, timeout_sec: int = 120) -> str:
    """Execute R code through Rscript in the session workspace."""
    if shutil.which("Rscript") is None:
        return "[R Error]: Rscript 未安装或不在 PATH 中，无法执行 R 代码"
    if workspace_dir is None:
        workspace_dir = WORKSPACE_BASE_DIR
    exec_cwd = os.path.abspath(workspace_dir)
    os.makedirs(exec_cwd, exist_ok=True)
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(suffix=".R", dir=exec_cwd)
        os.close(fd)
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(code_str)
        child_env = os.environ.copy()
        child_env.setdefault("R_DEFAULT_DEVICE", "pdf")
        # 注入确定性路径环境变量，供 R 代码用 Sys.getenv 取绝对路径，避免相对路径前缀重复拼接
        generated_dir = os.path.join(exec_cwd, "generated")
        os.makedirs(generated_dir, exist_ok=True)
        child_env["WORKSPACE_DIR"] = exec_cwd
        child_env["GENERATED_DIR"] = generated_dir
        completed = subprocess.run(
            ["Rscript", tmp_path],
            cwd=exec_cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            env=child_env,
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        if completed.returncode != 0:
            return f"[R Error]: R process exited with exit code {completed.returncode}\n{output}"
        return output
    except subprocess.TimeoutExpired:
        return f"[R Timeout]: execution exceeded {timeout_sec} seconds"
    except Exception as exc:
        return f"[R Error]: {str(exc)}"
    finally:
        try:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


def _normalize_sql_source_token(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _extract_sql_source_directives(sql: str) -> List[str]:
    text = str(sql or "")
    hints: List[str] = []
    patterns = [
        r"--\s*(?:source|datasource|db|database)\s*[:=]\s*([A-Za-z0-9_.:-]+)",
        r"/\*\s*(?:source|datasource|db|database)\s*[:=]\s*([A-Za-z0-9_.:-]+)\s*\*/",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            token = _normalize_sql_source_token(match.group(1))
            if token and token not in hints:
                hints.append(token)
    return hints


def _build_sql_source_tokens(source: Dict[str, Any]) -> List[str]:
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    values = [
        source.get("id"),
        source.get("label"),
        source.get("db_type"),
        config.get("database"),
        config.get("host"),
    ]
    tokens: List[str] = []
    for value in values:
        token = _normalize_sql_source_token(value)
        if token and token not in tokens:
            tokens.append(token)
    return tokens


def _score_sql_source(sql_text: str, source: Dict[str, Any], directive_hints: List[str]) -> int:
    score = 0
    lower_sql = str(sql_text or "").lower()
    source_tokens = _build_sql_source_tokens(source)
    token_set = set(source_tokens)

    for hint in directive_hints:
        if hint in token_set:
            score += 100

    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    database_name = str(config.get("database") or "").strip().lower()
    if database_name:
        if re.search(rf"\b{re.escape(database_name)}\.", lower_sql):
            score += 20
        elif database_name in lower_sql:
            score += 6

    source_id = str(source.get("id") or "").strip().lower()
    if source_id and source_id in lower_sql:
        score += 6

    source_label = str(source.get("label") or "").strip().lower()
    if source_label and source_label in lower_sql:
        score += 4

    host = str(config.get("host") or "").strip().lower()
    if host and host in lower_sql:
        score += 2

    return score


def _select_sql_source(sql: str, active_sources: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
    if not active_sources:
        return None, "no_active_source"
    if len(active_sources) == 1:
        return active_sources[0], "single_active_source"

    directive_hints = _extract_sql_source_directives(sql)
    if directive_hints:
        exact_matches: List[Dict[str, Any]] = []
        for source in active_sources:
            token_set = set(_build_sql_source_tokens(source))
            if any(hint in token_set for hint in directive_hints):
                exact_matches.append(source)
        if len(exact_matches) == 1:
            matched = exact_matches[0]
            return matched, f"directive_match:{matched.get('id') or matched.get('label') or 'unknown'}"

    scored_sources: List[Tuple[int, int, Dict[str, Any]]] = []
    for index, source in enumerate(active_sources):
        score = _score_sql_source(sql, source, directive_hints)
        scored_sources.append((score, index, source))

    scored_sources.sort(key=lambda item: (-item[0], item[1]))
    top_score = scored_sources[0][0]
    if top_score > 0:
        top_candidates = [item for item in scored_sources if item[0] == top_score]
        chosen = top_candidates[0][2]
        if len(top_candidates) == 1:
            return chosen, f"score_match:{top_score}"
        return chosen, f"score_tie_fallback:{top_score}"

    return active_sources[0], "fallback_first_source"


# API endpoint and model path
DEFAULT_COMPUTE_BACKEND = (os.getenv("DEEPANALYZE_COMPUTE_BACKEND", "auto") or "auto").strip().lower()
API_BASE = os.getenv("DEEPANALYZE_DEFAULT_MODEL_BASE_URL", "http://localhost:8000/v1")
MODEL_PATH = os.getenv("DEEPANALYZE_DEFAULT_MODEL_NAME", "DeepAnalyze-8B")
DEFAULT_PROVIDER_TYPE = (os.getenv("DEEPANALYZE_DEFAULT_PROVIDER_TYPE", "deepanalyze") or "deepanalyze").strip()
DEFAULT_PROVIDER_LABEL = (os.getenv("DEEPANALYZE_DEFAULT_PROVIDER_LABEL", "DeepAnalyze 默认") or "DeepAnalyze 默认").strip()
DEFAULT_PROVIDER_DESCRIPTION = (os.getenv("DEEPANALYZE_DEFAULT_PROVIDER_DESCRIPTION", "DeepAnalyze 默认服务") or "DeepAnalyze 默认服务").strip()
DEFAULT_PROVIDER_API_KEY = (os.getenv("DEEPANALYZE_DEFAULT_MODEL_API_KEY", "") or "").strip()
MAX_AGENT_ROUNDS = 100
MAX_EMPTY_LLM_ROUNDS = 3
ANALYSIS_HISTORY_STALE_RUNNING_MS = 120000
LLM_RETRY_MAX_ATTEMPTS = 3
LLM_RETRY_BACKOFF_SECONDS = [0.4, 0.8]
LLM_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
LLM_STREAM_CONNECT_HEARTBEAT_MAX_SECONDS = 130
EXECUTE_CONTEXT_MAX_CHARS = 7000
INTERACTIVE_TASK_SELECTION_MARKERS = (
    "用户选择了以下分析任务",
    "the user selected the following analysis tasks",
)
RUNTIME_NOISE_DIR_PARTS = {".lib", "__pycache__", ".pytest_cache"}
RUNTIME_NOISE_SUFFIXES = {".dylib", ".so", ".dll", ".a", ".o"}


# Initialize OpenAI client
client = openai.OpenAI(base_url=API_BASE, api_key=DEFAULT_PROVIDER_API_KEY or "dummy")
DEFAULT_MODEL_PROVIDER_CONFIG = {
    "id": "deepanalyze-default",
    "providerType": DEFAULT_PROVIDER_TYPE,
    "label": DEFAULT_PROVIDER_LABEL,
    "description": DEFAULT_PROVIDER_DESCRIPTION,
    "baseUrl": API_BASE,
    "model": MODEL_PATH,
    "apiKey": DEFAULT_PROVIDER_API_KEY,
    "headers": {},
    "supportsOpenAICompatible": True,
}

# Workspace directory
REPO_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
WORKSPACE_BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workspace")
PROJECTS_BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "projects")
CONFIG_BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "configs")
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deepanalyze.db")
TASK_EXECUTION_STORE = TaskExecutionStore(CONFIG_BASE_DIR)
case_finding_service = CaseFindingService(CONFIG_BASE_DIR, WORKSPACE_BASE_DIR)
haisee_handoff_store = HaiSeeHandoffStore()

# Built-in superuser credentials can be configured via environment variables.
# Default keeps backward compatibility with existing empty-password local setups,
# while migrating the historical rainforgrain account to rfg.
LEGACY_SUPERUSER_USERNAME_ALIASES = {
    "rainforgrain": "rfg",
}
BUILTIN_SUPERUSER_USERNAMES = (
    "rfg",
    "yuanmugui",
)
BUILTIN_SUPERUSER_USER_SET = set(BUILTIN_SUPERUSER_USERNAMES)
BUILTIN_SUPERUSER_PASSWORD_HASH = os.getenv("DEEPANALYZE_SUPERUSER_PASSWORD_HASH", "").strip()
if not BUILTIN_SUPERUSER_PASSWORD_HASH:
    _builtin_superuser_password = os.getenv("DEEPANALYZE_SUPERUSER_PASSWORD")
    if _builtin_superuser_password is not None:
        BUILTIN_SUPERUSER_PASSWORD_HASH = hashlib.sha256(_builtin_superuser_password.encode()).hexdigest()


def canonicalize_username(username: Optional[str]) -> str:
    normalized = (username or "").strip()
    if not normalized:
        return ""
    return LEGACY_SUPERUSER_USERNAME_ALIASES.get(normalized, normalized)


def is_builtin_superuser(username: Optional[str]) -> bool:
    return canonicalize_username(username) in BUILTIN_SUPERUSER_USER_SET


def verify_builtin_superuser_password(username: Optional[str], password: str) -> bool:
    if not is_builtin_superuser(username):
        return False
    if BUILTIN_SUPERUSER_PASSWORD_HASH:
        return hash_password(password or "") == BUILTIN_SUPERUSER_PASSWORD_HASH
    return (password or "") == ""


def _merge_user_storage_tree(base_dir: str, legacy_username: str, canonical_username: str) -> None:
    legacy_dir = os.path.join(base_dir, legacy_username)
    canonical_dir = os.path.join(base_dir, canonical_username)
    if not os.path.exists(legacy_dir) or legacy_dir == canonical_dir:
        return
    os.makedirs(base_dir, exist_ok=True)
    if not os.path.exists(canonical_dir):
        shutil.move(legacy_dir, canonical_dir)
        return
    shutil.copytree(legacy_dir, canonical_dir, dirs_exist_ok=True)
    shutil.rmtree(legacy_dir, ignore_errors=True)


def _migrate_legacy_superuser_storage() -> None:
    for legacy_username, canonical_username in LEGACY_SUPERUSER_USERNAME_ALIASES.items():
        _merge_user_storage_tree(CONFIG_BASE_DIR, legacy_username, canonical_username)
        _merge_user_storage_tree(WORKSPACE_BASE_DIR, legacy_username, canonical_username)


def _migrate_legacy_superuser_records(cursor: sqlite3.Cursor) -> None:
    cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'projects'")
    has_projects_table = cursor.fetchone() is not None
    for legacy_username, canonical_username in LEGACY_SUPERUSER_USERNAME_ALIASES.items():
        if legacy_username == canonical_username:
            continue
        cursor.execute(
            "INSERT OR IGNORE INTO users (username, password_hash) VALUES (?, ?)",
            (canonical_username, BUILTIN_SUPERUSER_PASSWORD_HASH),
        )
        if has_projects_table:
            cursor.execute(
                "UPDATE projects SET username = ? WHERE username = ?",
                (canonical_username, legacy_username),
            )
        cursor.execute(
            "DELETE FROM users WHERE username = ?",
            (legacy_username,),
        )


def _is_runtime_noise_relative_path(relative_path: Path) -> bool:
    path_parts = {part.lower() for part in relative_path.parts}
    if path_parts.intersection(RUNTIME_NOISE_DIR_PARTS):
        return True
    suffix = relative_path.suffix.lower()
    if suffix in RUNTIME_NOISE_SUFFIXES:
        return True
    return False


def _collect_workspace_file_state(workspace_dir: str) -> Dict[Path, Tuple[int, int]]:
    workspace_root = Path(workspace_dir).resolve()
    state: Dict[Path, Tuple[int, int]] = {}
    for candidate in workspace_root.rglob("*"):
        try:
            if candidate.is_symlink() or not candidate.is_file():
                continue
            relative_path = candidate.relative_to(workspace_root)
            if _is_runtime_noise_relative_path(relative_path):
                continue
            candidate_stat = candidate.stat()
            state[candidate.resolve()] = (candidate_stat.st_size, candidate_stat.st_mtime_ns)
        except OSError:
            continue
    return state


def ensure_builtin_superuser(cursor: sqlite3.Cursor) -> None:
    _migrate_legacy_superuser_records(cursor)
    for superuser_username in BUILTIN_SUPERUSER_USERNAMES:
        cursor.execute(
            "SELECT username, password_hash FROM users WHERE username = ?",
            (superuser_username,),
        )
        row = cursor.fetchone()
        if row is None:
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (superuser_username, BUILTIN_SUPERUSER_PASSWORD_HASH),
            )
            continue

        stored_hash = row["password_hash"] if isinstance(row, sqlite3.Row) else row[1]
        if stored_hash != BUILTIN_SUPERUSER_PASSWORD_HASH:
            cursor.execute(
                "UPDATE users SET password_hash = ? WHERE username = ?",
                (BUILTIN_SUPERUSER_PASSWORD_HASH, superuser_username),
            )


def _get_user_config_dir(username: str) -> str:
    normalized_username = canonicalize_username(username) or "default"
    d = os.path.join(CONFIG_BASE_DIR, normalized_username)
    os.makedirs(d, exist_ok=True)
    return d


def _load_user_config(username: str, filename: str, default=None):
    if filename == "database_connections.json":
        from database_connection_store import read_config
        return read_config(_get_user_config_dir, username, filename, default)
    path = os.path.join(_get_user_config_dir(username), filename)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default if default is not None else {}


def _load_json_file(path: str, default=None):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default if default is not None else {}


def _save_user_config(username: str, filename: str, data) -> str:
    if filename == "database_connections.json":
        from database_connection_store import write_config
        return write_config(_get_user_config_dir, username, filename, data)
    path = os.path.join(_get_user_config_dir(username), filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


# 数据源记忆（Data Source Memory）：把对齐过的业务口径绑定到数据源，
# plan 阶段自动加载、任务结束自动沉淀。复用每用户 configs 目录。
try:
    from datasource_memory import DataSourceMemoryStore as _DataSourceMemoryStore
    from datasource_memory import snapshot_business_user_messages as _snapshot_business_user_messages

    DATASOURCE_MEMORY_STORE = _DataSourceMemoryStore(_get_user_config_dir)
except Exception as _dsm_import_error:  # pragma: no cover - 容错降级
    DATASOURCE_MEMORY_STORE = None
    print(f"[datasource-memory] disabled: {_dsm_import_error}")


MARKETPLACE_TOOL_FALLBACK_URL = "https://app.infinisynapse.com/tool"
MARKETPLACE_REPO_HOME_URL = os.environ.get(
    "DEEPANALYZE_MARKETPLACE_REPO_URL",
    "https://github.com/moongou/DeepAnalyze",
)
MARKETPLACE_REPO_BRANCH = os.environ.get(
    "DEEPANALYZE_MARKETPLACE_REPO_BRANCH",
    "dev-exploration",
)
MARKETPLACE_SKILL_FALLBACK_URL = MARKETPLACE_REPO_HOME_URL
MARKETPLACE_REPO_BLOB_BASE_URL = f"{MARKETPLACE_REPO_HOME_URL}/blob/{MARKETPLACE_REPO_BRANCH}"
MARKETPLACE_REPO_SEARCH_BASE_URL = f"{MARKETPLACE_REPO_HOME_URL}/search?q="
MARKETPLACE_API_ROOT_PATH = Path(__file__).resolve().parents[2] / "API"
MARKETPLACE_SKILL_REGISTRY_PATH = Path(__file__).resolve().parents[2] / "API" / "workspace" / "_skill_marketplace.json"
MARKETPLACE_SKILL_DIRECTORY_LABELS = {
    "core": "Core",
    "featured": "Featured",
    "data-analysis": "Data Analysis",
    "document-processing": "Document Processing",
    "document-generation": "Document Generation",
    "format-conversion": "Format Conversion",
    "general": "General",
}
MARKETPLACE_DEFAULT_STATE = {
    "installs": [],
    "custom_skills": [],
}


def _github_blob_url(rel_path: str) -> str:
    encoded_path = "/".join(quote(part) for part in str(rel_path).split("/") if part)
    return f"{MARKETPLACE_REPO_BLOB_BASE_URL}/{encoded_path}"


def _github_search_url(query: str) -> str:
    normalized_query = str(query or "marketplace").strip() or "marketplace"
    return f"{MARKETPLACE_REPO_SEARCH_BASE_URL}{quote(normalized_query)}&type=code"


def _marketplace_link_defaults(item_type: str, item_id: str, item_name: str = "") -> Dict[str, str]:
    search_url = _github_search_url(item_id or item_name or "marketplace")
    if item_type == "tool":
        tool_impl_urls = {
            "markdown2pdf": _github_blob_url("demo/chat/pdf_utils.py"),
            "markdown2word": _github_blob_url("demo/chat/docx_utils.py"),
            "agent_excel": _github_search_url("xlsx data dictionary demo/chat"),
            "agent_browser": _github_search_url("browser marketplace demo/chat"),
            "markdown2png": _github_search_url("png report export demo/chat"),
        }
        return {
            "download_url": tool_impl_urls.get(item_id, search_url),
            "docs_url": search_url,
            "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        }

    return {
        "download_url": search_url,
        "docs_url": search_url,
        "homepage_url": _github_blob_url("API/workspace/_skill_marketplace.json"),
    }


def _load_workspace_marketplace_skills() -> List[Dict[str, Any]]:
    payload = _load_json_file(str(MARKETPLACE_SKILL_REGISTRY_PATH), {"skills": []})
    raw_skills = payload.get("skills", []) if isinstance(payload, dict) else []
    if not isinstance(raw_skills, list):
        return []

    skills: List[Dict[str, Any]] = []
    for raw_skill in raw_skills:
        if not isinstance(raw_skill, dict):
            continue

        source = str(raw_skill.get("source") or "").strip().lower()
        publisher = str(raw_skill.get("publisher") or "").strip()
        if source == "local" or publisher == "smoke-test":
            continue

        skill_id = str(raw_skill.get("id") or "").strip()
        name = str(raw_skill.get("name") or skill_id).strip()
        if not skill_id or not name:
            continue

        directory = str(raw_skill.get("directory") or "general").strip().lower() or "general"
        category = MARKETPLACE_SKILL_DIRECTORY_LABELS.get(directory, "General")
        compatibility = str(raw_skill.get("compatibility") or "通用").strip() or "通用"
        runtime = str(raw_skill.get("runtime") or "workflow").strip() or "workflow"
        entrypoint = str(raw_skill.get("entrypoint") or "").strip()
        permissions = [str(item).strip() for item in (raw_skill.get("permissions") or []) if str(item).strip()]
        requires = [str(item).strip() for item in (raw_skill.get("requires") or []) if str(item).strip()]
        install_commands = raw_skill.get("install_commands") if isinstance(raw_skill.get("install_commands"), dict) else {}
        config_schema = raw_skill.get("config_schema") if isinstance(raw_skill.get("config_schema"), dict) else {}

        external_reference = ""
        for key in ("homepage", "external_package", "external_skill_id"):
            value = str(raw_skill.get(key) or config_schema.get(key) or "").strip()
            if not value:
                continue
            if value.startswith("http://") or value.startswith("https://"):
                external_reference = value
                break
            if "/" in value:
                external_reference = f"https://github.com/{value}"
                break

        install_hints: List[str] = []
        agent_auto = str(install_commands.get("agent_auto") or "").strip()
        manual = str(install_commands.get("manual") or "").strip()
        if agent_auto:
            install_hints.append(agent_auto)
        if manual:
            install_hints.append(manual)
        if requires:
            install_hints.append(f"依赖: {', '.join(requires)}")
        if entrypoint:
            install_hints.append(f"入口: {entrypoint}")
        install_hints.append(f"兼容性: {compatibility}")

        methodology_parts = [
            f"目录：{category}",
            f"运行时：{runtime}",
        ]
        if permissions:
            methodology_parts.append(f"权限：{', '.join(permissions)}")
        if compatibility:
            methodology_parts.append(f"兼容性：{compatibility}")

        description = str(raw_skill.get("description") or "").strip()
        tags = [str(tag).strip() for tag in (raw_skill.get("tags") or []) if str(tag).strip()]
        tags = list(dict.fromkeys(tags + [directory, source or "community"]))
        skills.append(
            {
                "id": skill_id,
                "name": name,
                "publisher": publisher or source or "community",
                "version": str(raw_skill.get("version") or "1.0.0").strip() or "1.0.0",
                "summary": description,
                "description": description,
                "category": category,
                "rating": 5 if bool(raw_skill.get("benchmark")) else 4 if source == "builtin" else 3,
                "downloads": 1 if source in {"builtin", "clawhub-community"} else 0,
                "tags": tags,
                "download_url": external_reference or _github_search_url(skill_id),
                "docs_url": _github_search_url(skill_id),
                "homepage_url": external_reference or _github_blob_url("API/workspace/_skill_marketplace.json"),
                "install_hint": "；".join(install_hints),
                "methodology": "；".join(methodology_parts),
                "installed_by_default": source == "builtin",
                "permissions": permissions,
                "config_schema": config_schema,
            }
        )

    return skills

MARKETPLACE_TOOL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "markdown2pdf",
        "name": "markdown2pdf",
        "publisher": "infinisynapse",
        "version": "1.1.0",
        "summary": "将 Markdown 报告转换为 PDF。",
        "description": "InfiniSynapse can use this tool to convert markdown to PDF",
        "category": "PDF",
        "rating": 5,
        "downloads": 4,
        "tags": ["markdown", "pdf", "report"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "映射到本地 pdf_utils / ReportLab PDF 导出链路。",
        "installed_by_default": True,
        "methodology": "用于把智能体的 Markdown 分析结果固化为正式 PDF 报告。",
    },
    {
        "id": "markdown2word",
        "name": "markdown2word",
        "publisher": "infinisynapse",
        "version": "1.0.4",
        "summary": "将 Markdown 报告转换为可编辑 Word 文档。",
        "description": "convert markdown to word so the user can edit the doc in word.",
        "category": "WORD",
        "rating": 5,
        "downloads": 0,
        "tags": ["markdown", "word", "docx"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "映射到本地 docx_utils 文档导出链路。",
        "installed_by_default": True,
        "methodology": "让报告交付从只读 PDF 扩展为可编辑 Word。",
    },
    {
        "id": "markdown2ppt",
        "name": "markdown2ppt",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "将 Markdown 转换为演示文稿。",
        "description": "help convert the markdown to ppt and the user can optimize the ppt by other app e.g. gamma",
        "category": "PPT",
        "rating": 5,
        "downloads": 0,
        "tags": ["markdown", "ppt", "slides"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "作为后续 PPT 生成能力入口保留。",
        "installed_by_default": False,
        "methodology": "为分析结果准备演示型输出渠道。",
    },
    {
        "id": "agent_excel",
        "name": "agent_excel",
        "publisher": "infinisynapse",
        "version": "1.0.4",
        "summary": "按用户要求编辑和处理 Excel。",
        "description": "With this tool, the InfinSynapse can edit excel according user's requirement",
        "category": "EXCEL",
        "rating": 5,
        "downloads": 0,
        "tags": ["excel", "xlsx", "spreadsheet"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "可与当前 CSV/XLSX 数据字典导入链路联动。",
        "installed_by_default": False,
        "methodology": "补齐 Excel 读写和任务后处理场景。",
    },
    {
        "id": "agent_browser",
        "name": "agent_browser",
        "publisher": "infinisynapse",
        "version": "1.0.2",
        "summary": "自动操作浏览器。",
        "description": "With this tool, InfinSynapse can operate your browser automaitcally.",
        "category": "BROWSER",
        "rating": 3,
        "downloads": 0,
        "tags": ["browser", "automation", "web"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "对应当前工作台已有的浏览器/页面操作能力抽象。",
        "installed_by_default": False,
        "methodology": "把网页操作作为分析过程中的工具调用能力。",
    },
    {
        "id": "minimax_image",
        "name": "minimax_image",
        "publisher": "infinisynapse",
        "version": "1.0.1",
        "summary": "通过 Minimax 生成图片。",
        "description": "generate image by minimax model. You should provide api key and group id to use this tool",
        "category": "IMAGE",
        "rating": 3,
        "downloads": 0,
        "tags": ["image", "multimodal", "minimax"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "保留为图像生成接入入口。",
        "installed_by_default": False,
        "methodology": "为后续分析可视化或素材生成预留多模态能力。",
    },
    {
        "id": "minimax_music",
        "name": "minimax_music",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "通过 Minimax 生成音乐。",
        "description": "This tool can generate music by minimax model. You should provide you own api key and group id to make this tool work",
        "category": "MUSIC",
        "rating": 3,
        "downloads": 0,
        "tags": ["music", "audio", "minimax"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "保留为音频生成扩展入口。",
        "installed_by_default": False,
        "methodology": "扩展多模态输出，不直接参与核心数据分析。",
    },
    {
        "id": "minimax_speech",
        "name": "minimax_speech",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "文本转语音。",
        "description": "A tool can be used to generate speech by text. You should provide your own api key and group id to make this tool work.",
        "category": "SPEECH",
        "rating": 3,
        "downloads": 0,
        "tags": ["speech", "tts", "audio"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "为后续语音播报分析结论预留。",
        "installed_by_default": False,
        "methodology": "将报告交付扩展到语音播报。",
    },
    {
        "id": "minimax_video",
        "name": "minimax_video",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "通过 Minimax 生成视频。",
        "description": "A tool to generate video by minimax model. You should provide your own api key and groupid to make this tool work.",
        "category": "VIDEO",
        "rating": 3,
        "downloads": 0,
        "tags": ["video", "multimodal", "minimax"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "保留为视频化结果展示入口。",
        "installed_by_default": False,
        "methodology": "将复杂分析结果转换为动态演示产物。",
    },
    {
        "id": "agent_ppt",
        "name": "agent_ppt",
        "publisher": "infinisynapse",
        "version": "1.0.1",
        "summary": "通过自然语言修改 PPT。",
        "description": "This tool can help you modify the ppt with natural language.",
        "category": "PPT",
        "rating": 3,
        "downloads": 0,
        "tags": ["ppt", "editing", "slides"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "与 markdown2ppt 形成生成 + 编辑配套。",
        "installed_by_default": False,
        "methodology": "把生成后的演示稿继续纳入智能体可编辑范围。",
    },
    {
        "id": "agent_word",
        "name": "agent_word",
        "publisher": "infinisynapse",
        "version": "1.0.1",
        "summary": "通过自然语言编辑 Word。",
        "description": "You can use this tool to edit you word with natural language.",
        "category": "WORD",
        "rating": 3,
        "downloads": 0,
        "tags": ["word", "editing", "docx"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "与 markdown2word 形成生成 + 编辑配套。",
        "installed_by_default": False,
        "methodology": "让可编辑交付物也可被智能体二次修订。",
    },
    {
        "id": "agent_calender",
        "name": "agent_calender",
        "publisher": "infinisynapse",
        "version": "1.0.3",
        "summary": "处理日期和节假日相关问题。",
        "description": "infinisynapse can use this tool to query dates, check if it's a holiday, and handle various calendar-related questions.",
        "category": "CALENDER",
        "rating": 4,
        "downloads": 0,
        "tags": ["calendar", "date", "holiday"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "可支持时序分析中的日期语义判断。",
        "installed_by_default": False,
        "methodology": "把日期逻辑抽成显式工具，减少模型自行推断误差。",
    },
    {
        "id": "agent_weather",
        "name": "agent_weather",
        "publisher": "infinisynapse",
        "version": "1.0.3",
        "summary": "查询天气、湿度等环境信息。",
        "description": "infinisynapse can use this tool to query weather, humidity, and other weather-related functions.",
        "category": "WEATHER",
        "rating": 3,
        "downloads": 0,
        "tags": ["weather", "environment", "api"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "用于需要外部环境变量的分析任务。",
        "installed_by_default": False,
        "methodology": "把外部上下文作为分析增强信息源。",
    },
    {
        "id": "agent_geo",
        "name": "agent_geo",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "访问地图与地理位置能力。",
        "description": "With this tool you can access map related functions.",
        "category": "MAP",
        "rating": 2,
        "downloads": 0,
        "tags": ["map", "geo", "location"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "适合作为空间分析与地理关系判断扩展。",
        "installed_by_default": False,
        "methodology": "把空间关系分析工具化。",
    },
    {
        "id": "markdown2png",
        "name": "markdown2png",
        "publisher": "infinisynapse",
        "version": "1.0.0",
        "summary": "将 Markdown 转换为 PNG 图片。",
        "description": "This tool can convert markdown to image with png format.",
        "category": "IMAGE",
        "rating": 3,
        "downloads": 0,
        "tags": ["markdown", "png", "image"],
        "download_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "docs_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_TOOL_FALLBACK_URL,
        "install_hint": "用于把关键分析摘要导出为图像卡片。",
        "installed_by_default": False,
        "methodology": "补充图片化交付渠道。",
    },
]

MARKETPLACE_SKILL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "sql-first-planner",
        "name": "SQL-first Planner",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "先做数据域划分、任务拆解和 SQL 优先执行路径规划。",
        "description": "面向 PostgreSQL/SQL 大库的分析路由：先 schema、后 SQL、再 Python 补强，保证查询脚本规范和任务排列清晰。",
        "category": "SQL",
        "rating": 5,
        "downloads": 1,
        "tags": ["sql", "planner", "database"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "当前已通过系统提示词注入。",
        "installed_by_default": True,
        "methodology": "把复杂数据库分析拆成目标澄清、表域确认、SQL 设计、结果解释四段。",
    },
    {
        "id": "data-scale-router",
        "name": "Data Scale Router",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "按大规模/中规模/小规模自动选择分析路径。",
        "description": "根据数据量、表规模和任务复杂度，自动路由到抽样、分层聚合、全量扫描或轻量本地分析。",
        "category": "Routing",
        "rating": 5,
        "downloads": 1,
        "tags": ["routing", "scale", "performance"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "当前已通过系统提示词注入。",
        "installed_by_default": True,
        "methodology": "先判断规模，再决定是否抽样、分桶聚合、分阶段执行。",
    },
    {
        "id": "report-architect",
        "name": "Report Architect",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "提升正式报告的业务洞察、证据链和交付质量。",
        "description": "根据本次任务、数据发现和风险线索动态组织报告叙事，避免固定标题模板和填空式成文。",
        "category": "Report",
        "rating": 5,
        "downloads": 1,
        "tags": ["report", "evidence", "pdf"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "当前已通过系统提示词注入。",
        "installed_by_default": True,
        "methodology": "保证每个结论都能回溯到数据事实、推理过程、图表证据和后续核查动作。",
    },
    {
        "id": "data-exploration-profile",
        "name": "Data Exploration Profile",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "先生成 Data Exploration SKILL，再进入正式分析。",
        "description": "统一沉淀主表、关联表、字段角色、数据质量与推荐分析路径，作为后续 SQL 与报告的前置上下文。",
        "category": "Exploration",
        "rating": 5,
        "downloads": 1,
        "tags": ["exploration", "profile", "schema"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "当前已内置到数据探查流程。",
        "installed_by_default": True,
        "methodology": "先搞清数据再分析，避免在未知字段上直接建结论。",
    },
    {
        "id": "maxcompute-odps-analyst",
        "name": "MaxCompute / ODPS Analyst",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "基于阿里云官方文档的 ODPS SQL、MCQA 与受控取数方法学。",
        "description": "面向阿里云 MaxCompute / ODPS 的专用分析技能，沉淀 SQL 下推、交互式加速回退、Logview 诊断与 InstanceTunnel 受控取数规则。",
        "category": "ODPS",
        "rating": 5,
        "downloads": 1,
        "tags": ["odps", "maxcompute", "mcqa", "pyodps", "sql"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": "https://www.alibabacloud.com/help/en/maxcompute",
        "homepage_url": "https://www.alibabacloud.com/help/en/maxcompute",
        "install_hint": "已基于阿里云官方 MaxCompute 文档内置，并默认安装在 Skills 下。",
        "installed_by_default": True,
        "methodology": "先在 ODPS SQL 中缩减数据，再视场景选择 MCQA / Logview / ResultSet / InstanceTunnel，禁止无边界全表拉取。",
    },
    {
        "id": "risk-top3-selector",
        "name": "Risk Top3 Selector",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "面向海关风险任务的 Top-K 异常对象锁定。",
        "description": "结合频次、金额、品类偏离、时间异常和关联企业画像，对高风险对象进行排名和锁定。",
        "category": "Risk",
        "rating": 4,
        "downloads": 1,
        "tags": ["risk", "ranking", "anomaly"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "推荐和 SQL-first Planner 联用。",
        "installed_by_default": False,
        "methodology": "把异常发现从“列现象”推进到“锁定对象”。",
    },
    {
        "id": "evidence-chain-builder",
        "name": "Evidence Chain Builder",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "把多表、多图、多结论整理成证据链。",
        "description": "将指标变化、异常样本、关联关系和业务解释串联成可追溯的证据链，便于正式汇报。",
        "category": "Evidence",
        "rating": 4,
        "downloads": 1,
        "tags": ["evidence", "workflow", "reasoning"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "适合高风险对象结论收束阶段。",
        "installed_by_default": False,
        "methodology": "确保每个结论都能回溯到数据和分析动作。",
    },
    {
        "id": "customs-risk-analysis-skill",
        "name": "Customs-risk-analysis-skill",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "抽离海关风险防控领域规则库，形成可安装的独立分析技能。",
        "description": "沉淀海关风险分析中的价格异常、商品归类、监管证件核验、关系穿透与证据链收束方法，支持平台化复用。",
        "category": "Risk",
        "rating": 5,
        "downloads": 1,
        "tags": ["customs", "risk", "compliance", "classification", "pricing"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "系统默认预装，可在 marketplace skill runtime 中直接调用。",
        "installed_by_default": True,
        "methodology": "将海关风险知识抽象为独立规则库与工作流模板，支撑通用平台化加载。",
    },
    {
        "id": "gov-style-pdf-exporter",
        "name": "Gov-style PDF Exporter",
        "publisher": "deepanalyze",
        "version": "1.0.0",
        "summary": "将分析报告收束为公文风 PDF。",
        "description": "封面、副标题、动态分析说明、图题去重、Markdown 清洗和分析小结等排版规则统一在此能力中。",
        "category": "Export",
        "rating": 4,
        "downloads": 1,
        "tags": ["pdf", "export", "official-style"],
        "download_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "docs_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "homepage_url": MARKETPLACE_SKILL_FALLBACK_URL,
        "install_hint": "当前已通过 PDF 工具链落地。",
        "installed_by_default": True,
        "methodology": "把智能体分析输出转换为可直接提交的正式交付物。",
    },
]
MARKETPLACE_SKILL_REGISTRY_CATALOG: List[Dict[str, Any]] = _load_workspace_marketplace_skills()
MARKETPLACE_API_SKILL_INSTALLS_PATH = Path(__file__).resolve().parents[2] / "workspace" / "_skill_installs.json"

MARKETPLACE_TOOL_INTEGRATION_SPECS: Dict[str, Dict[str, Any]] = {
    "markdown2pdf": {
        "status": "ready",
        "route": "pdf_export_chain",
        "summary": "已接入本地 PDF 报告导出链路，可把正式 Markdown 报告直接固化为 PDF。",
        "instruction": "当用户要求 PDF 正式报告时，先完成 Markdown 成稿，再走本地 PDF 导出链路。",
    },
    "markdown2word": {
        "status": "ready",
        "route": "docx_export_chain",
        "summary": "已接入本地 DOCX 报告导出链路，可生成可编辑 Word 交付物。",
        "instruction": "当用户要求可编辑 Word 版本时，优先导出 DOCX，而不是只返回纯文本。",
    },
    "markdown2ppt": {
        "status": "ready",
        "route": "pptx_export_chain",
        "summary": "已接入本地 PPTX 报告导出链路，可把成稿报告转换成演示文稿。",
        "instruction": "当用户要求汇报型演示稿时，先整理 Markdown 结构，再导出 PPTX。",
    },
    "agent_excel": {
        "status": "ready",
        "route": "marketplace_excel_runtime",
        "summary": "已接入本地 Excel runtime，可执行工作簿概览、单元格回写与追加行写入，并把结果产物落到 workspace/generated。",
        "instruction": "需要检查或编辑 Excel 时，可直接调用 marketplace runtime；超出当前单元格/行级编辑范围的复杂排版需求需明确说明边界。",
    },
    "agent_browser": {
        "status": "ready",
        "route": "marketplace_browser_runtime",
        "summary": "已接入页面抓取与网页检查 runtime，可执行标题、描述、标题层级、链接与文本摘录，并输出 HTML/Markdown 快照。",
        "instruction": "需要网页检查或内容采集时，可直接调用 marketplace runtime；当前范围是抓取与解析，不要伪造复杂登录态或 JS 交互自动化。",
    },
    "agent_ppt": {
        "status": "ready",
        "route": "marketplace_ppt_runtime",
        "summary": "已接入本地 PPT runtime，可概览演示文稿、追加标题/要点页，并对文本框内容执行批量替换。",
        "instruction": "需要生成或精修 PPT 时，可直接调用 marketplace runtime；当前聚焦结构化文本编辑，不要夸大为任意复杂版式重排。",
    },
    "agent_word": {
        "status": "ready",
        "route": "marketplace_word_runtime",
        "summary": "已接入本地 Word runtime，可概览文档结构、追加段落/标题，并对正文与表格文本执行替换。",
        "instruction": "需要生成或精修 DOCX 时，可直接调用 marketplace runtime；当前聚焦文本级编辑，不要夸大为任意复杂样式保真修改。",
    },
    "markdown2png": {
        "status": "partial",
        "route": "report_snapshot_placeholder",
        "summary": "目录已保留，但图片化报告导出尚未形成稳定生产链。",
        "instruction": "如无明确实现，不要承诺 PNG 卡片导出已经可用。",
    },
    "minimax_image": {
        "status": "not_ready",
        "route": "unwired_external_service",
        "summary": "仅保留市场入口，当前项目内尚未接通 Minimax 图像生成执行链。",
        "instruction": "不要宣称当前项目已能直接调用该图像生成工具。",
    },
    "minimax_music": {
        "status": "not_ready",
        "route": "unwired_external_service",
        "summary": "仅保留市场入口，当前项目内尚未接通 Minimax 音乐生成执行链。",
        "instruction": "不要宣称当前项目已能直接调用该音乐生成工具。",
    },
    "minimax_speech": {
        "status": "not_ready",
        "route": "unwired_external_service",
        "summary": "仅保留市场入口，当前项目内尚未接通通用 TTS 工具执行链。",
        "instruction": "不要宣称当前项目已能直接调用该语音生成工具。",
    },
    "minimax_video": {
        "status": "not_ready",
        "route": "unwired_external_service",
        "summary": "仅保留市场入口，当前项目内尚未接通 Minimax 视频生成执行链。",
        "instruction": "不要宣称当前项目已能直接调用该视频生成工具。",
    },
    "agent_calender": {
        "status": "not_ready",
        "route": "catalog_only",
        "summary": "市场目录已建立，但日历/节假日工具尚未接通当前分析执行链。",
        "instruction": "如需日期逻辑，请使用现有 Python/SQL 计算，不要伪造市场工具调用。",
    },
    "agent_weather": {
        "status": "not_ready",
        "route": "catalog_only",
        "summary": "市场目录已建立，但天气查询工具尚未接通当前分析执行链。",
        "instruction": "不要宣称当前项目已能直接调用天气查询工具。",
    },
    "agent_geo": {
        "status": "not_ready",
        "route": "catalog_only",
        "summary": "市场目录已建立，但地图/地理工具尚未接通当前分析执行链。",
        "instruction": "不要宣称当前项目已能直接调用地图/地理工具。",
    },
}

MARKETPLACE_SKILL_INTEGRATION_SPECS: Dict[str, Dict[str, Any]] = {
    "sql-first-planner": {
        "status": "ready",
        "route": "system_prompt_sql_first",
        "summary": "已接入系统提示中的 SQL-first 规划规则，可直接用于数据库分析任务。",
        "instruction": "涉及数据库或大表分析时，优先按 SQL-first 路由：先 schema/字段，再 SQL 取数，再 Python/R 补强。",
    },
    "data-scale-router": {
        "status": "ready",
        "route": "system_prompt_scale_routing",
        "summary": "已接入系统提示中的数据规模路由规则，可按大中小数据源自动切换分析策略。",
        "instruction": "分析开始前先判断数据规模，再决定抽样、分块、聚合下推或全量读取策略。",
    },
    "report-architect": {
        "status": "ready",
        "route": "system_prompt_report_architect",
        "summary": "已接入高级报告编排提示，可提升正式报告的洞察质量、证据链和交付顺序。",
        "instruction": "生成正式报告前必须先整理 Markdown 成稿结构；标题和章节应随本次发现动态生成，不得套用固定模板。",
    },
    "data-exploration-profile": {
        "status": "ready",
        "route": "system_prompt_data_exploration",
        "summary": "已接入数据探查优先规则，可把字段理解、质量检查和推荐路径作为正式分析前置步骤。",
        "instruction": "在深度分析前先完成数据结构、字段角色、质量和时间覆盖范围探查。",
    },
    "gov-style-pdf-exporter": {
        "status": "ready",
        "route": "pdf_report_delivery",
        "summary": "已接入正式报告导出链路，可把分析成稿收束为正式 PDF 交付物。",
        "instruction": "当任务需要正式 PDF 交付时，优先按公文风/正式汇报风格完成导出。",
    },
    "customs-risk-analysis-skill": {
        "status": "ready",
        "route": "api_marketplace_runtime",
        "summary": "已接入独立海关风险分析技能运行时，可输出价格、归类、监管证件与关系穿透分析规则集。",
        "instruction": "涉及海关风控任务时优先调用该技能，先输出规则框架与证据链要求，再执行数据分析。",
    },
    "maxcompute-odps-analyst": {
        "status": "ready",
        "route": "api_marketplace_runtime",
        "summary": "已接入阿里云 MaxCompute / ODPS 专用技能运行时，可输出 SQL 下推、MCQA 回退、Logview 诊断和受控取数方案。",
        "instruction": "涉及阿里云 ODPS / MaxCompute 数据库任务时，优先调用该技能，先明确 SQL 下推、交互式执行和结果抽取边界，再开始取数与分析。",
    },
    "risk-top3-selector": {
        "status": "ready",
        "route": "api_marketplace_runtime",
        "summary": "已接入独立 Top-K 风险对象筛选技能，可返回排序口径、风险信号与优先核查清单。",
        "instruction": "当任务需要先锁定高风险对象时，优先调用该技能，输出排序维度、Top-K 名单和复核动作。",
    },
    "evidence-chain-builder": {
        "status": "ready",
        "route": "api_marketplace_runtime",
        "summary": "已接入独立证据链编排技能，可把异常现象、验证动作和结论边界收束成结构化链路。",
        "instruction": "当需要整理图表、样本、规则依据和结论边界时，优先调用该技能输出证据链模板。",
    },
}


def _load_workspace_skill_install_index() -> Dict[str, Dict[str, Any]]:
    payload = _load_json_file(str(MARKETPLACE_API_SKILL_INSTALLS_PATH), {"installed": []})
    installed = payload.get("installed", []) if isinstance(payload, dict) else []
    index: Dict[str, Dict[str, Any]] = {}
    if not isinstance(installed, list):
        return index
    for raw in installed:
        if not isinstance(raw, dict):
            continue
        skill_id = str(raw.get("skill_id") or "").strip()
        if not skill_id:
            continue
        index[skill_id] = dict(raw)
    return index


def _map_api_skill_status_to_marketplace_status(api_status: str) -> str:
    normalized = str(api_status or "").strip().lower()
    if normalized == "installed":
        return "installed"
    if normalized in {"disabled", "pending_approval"}:
        return "disabled"
    return "available"


def _resolve_marketplace_integration(item: Dict[str, Any]) -> Dict[str, Any]:
    item_id = str(item.get("id") or "").strip()
    item_type = str(item.get("item_type") or "").strip().lower()

    if item_type == "tool":
        spec = dict(MARKETPLACE_TOOL_INTEGRATION_SPECS.get(item_id) or {})
        if not spec:
            spec = {
                "status": "not_ready",
                "route": "catalog_only",
                "summary": "当前仅保留市场目录与下载链接，尚未接入实际分析执行链。",
                "instruction": "除非后续完成接线，否则不要宣称当前项目已能直接调用该工具。",
            }
        return {
            "integration_status": spec["status"],
            "integration_route": spec["route"],
            "integration_summary": spec["summary"],
            "analysis_instruction": spec["instruction"],
            "analysis_ready": spec["status"] == "ready",
        }

    install_index = _load_workspace_skill_install_index()
    if item_id in MARKETPLACE_SKILL_INTEGRATION_SPECS:
        spec = MARKETPLACE_SKILL_INTEGRATION_SPECS[item_id]
        return {
            "integration_status": spec["status"],
            "integration_route": spec["route"],
            "integration_summary": spec["summary"],
            "analysis_instruction": spec["instruction"],
            "analysis_ready": spec["status"] == "ready",
        }

    install_state = install_index.get(item_id)
    entrypoint = str(item.get("entrypoint") or "").strip()
    runtime = str(item.get("runtime") or "").strip().lower()
    if entrypoint.startswith("builtin:") and entrypoint != "builtin:external_skill_reference":
        return {
            "integration_status": "ready",
            "integration_route": "api_marketplace_builtin_runtime",
            "integration_summary": "已接入本地内置技能运行时，可在私有环境中直接作为可用技能启用。",
            "analysis_instruction": "任务匹配该技能时，可把它作为已安装技能纳入分析规划与执行链路。",
            "analysis_ready": True,
        }
    if runtime in {"python", "workflow", "http"} and entrypoint and entrypoint != "builtin:external_skill_reference" and install_state:
        return {
            "integration_status": "ready",
            "integration_route": "api_marketplace_runtime",
            "integration_summary": "已安装到 API 技能运行时，可在私有环境中执行对应 marketplace skill。",
            "analysis_instruction": "任务明确匹配时，应优先作为 marketplace skill 步骤执行，并记录运行结果。",
            "analysis_ready": True,
        }
    if install_state and str(install_state.get("status") or "") == "installed":
        if entrypoint == "builtin:external_skill_reference":
            install_config = install_state.get("config") if isinstance(install_state.get("config"), dict) else {}
            external_executor = install_config.get("external_executor") if isinstance(install_config.get("external_executor"), dict) else {}
            has_external_executor = bool(external_executor)
            executor_type = str(external_executor.get("type") or "").strip().lower()
            if has_external_executor:
                executor_label = executor_type or "http/sdk"
                return {
                    "integration_status": "ready",
                    "integration_route": "external_skill_reference_executor",
                    "integration_summary": f"已安装到技能市场，并配置了 external_executor（{executor_label}）；可通过 API marketplace runtime 执行真实外部技能调用。",
                    "analysis_instruction": "任务匹配时可直接触发该技能执行，并在结果中明确记录外部执行器类型与返回证据。",
                    "analysis_ready": True,
                }
            return {
                "integration_status": "partial",
                "integration_route": "external_skill_reference",
                "integration_summary": "已安装到技能市场，但 external_executor 未配置，当前仍处于 metadata-only 外部引用模式。",
                "analysis_instruction": "如需真实执行，先在安装配置中提供 external_executor（http/sdk）；未配置前不要伪造已执行结果。",
                "analysis_ready": False,
            }
        return {
            "integration_status": "ready",
            "integration_route": "api_marketplace_runtime",
            "integration_summary": "已安装到 API 技能运行时，可在 analysis workflow 中作为 marketplace skill 步骤执行。",
            "analysis_instruction": "如果任务明确匹配该技能，应优先将其纳入 analysis workflow 的自定义技能步骤。",
            "analysis_ready": True,
        }

    if item.get("is_installed"):
        return {
            "integration_status": "partial",
            "integration_route": "catalog_only",
            "integration_summary": "已记录为安装态，但当前未发现稳定执行器或运行时挂载，仍需进一步接线。",
            "analysis_instruction": "可把其方法学纳入分析思路，但不要宣称已完成独立自动执行。",
            "analysis_ready": False,
        }

    return {
        "integration_status": "not_ready",
        "integration_route": "catalog_only",
        "integration_summary": "当前仅在市场目录中可见，尚未进入实际分析链路。",
        "analysis_instruction": "在完成安装和接线前，不要把它当作当前可直接调用的能力。",
        "analysis_ready": False,
    }


def _build_marketplace_integration_prompt(username: str, analysis_language: str) -> str:
    catalog = _build_marketplace_catalog(username)
    enabled_installed = [item for item in catalog.get("installed", []) if item.get("enabled")]
    ready_items = [item for item in enabled_installed if item.get("integration_status") == "ready"]
    partial_items = [item for item in enabled_installed if item.get("integration_status") == "partial"]
    if not ready_items and not partial_items:
        return ""

    if analysis_language == "en":
        lines = [
            "\n\n**Installed marketplace capabilities (must be honored when relevant)**:",
            "\n- Only claim real usage for items marked as ready. For partially integrated items, use them only as references or downstream handoff hints.",
        ]
        for item in ready_items[:12]:
            kind = "tool" if item.get("item_type") == "tool" else "skill"
            lines.append(
                f"\n- Ready {kind} {item.get('name')} ({item.get('id')}): {item.get('integration_summary')} Usage rule: {item.get('analysis_instruction')}"
            )
        if partial_items:
            lines.append("\n- The following installed items are only partially integrated; do not fabricate execution:")
            for item in partial_items[:8]:
                kind = "tool" if item.get("item_type") == "tool" else "skill"
                lines.append(
                    f"\n  - Partial {kind} {item.get('name')} ({item.get('id')}): {item.get('integration_summary')}"
                )
        return "".join(lines)

    lines = [
        "\n\n**已安装的工具/技能市场能力（任务匹配时必须优先考虑）**：",
        "\n- 只有标记为“已接入”的市场能力，才能被当作当前可实际使用的能力；对“部分接入”的项目，只能作为方法参考或下游交付提示。",
    ]
    for item in ready_items[:12]:
        kind = "工具" if item.get("item_type") == "tool" else "技能"
        lines.append(
            f"\n- 已接入{kind} {item.get('name')}（{item.get('id')}）：{item.get('integration_summary')} 使用规则：{item.get('analysis_instruction')}"
        )
    if partial_items:
        lines.append("\n- 以下已安装项目目前仅为部分接入，不得伪造执行：")
        for item in partial_items[:8]:
            kind = "工具" if item.get("item_type") == "tool" else "技能"
            lines.append(
                f"\n  - 部分接入{kind} {item.get('name')}（{item.get('id')}）：{item.get('integration_summary')}"
            )
    return "".join(lines)


def _marketplace_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _marketplace_lookup_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _normalize_marketplace_item_type(value: str) -> str:
    normalized = str(value or "").strip().lower()
    aliases = {
        "tool": "tool",
        "tools": "tool",
        "tool_market": "tool",
        "toolmarket": "tool",
        "skill": "skill",
        "skills": "skill",
        "skill_market": "skill",
        "skillmarket": "skill",
    }
    return aliases.get(normalized, normalized)


def _normalize_marketplace_status(value: str) -> str:
    normalized = str(value or "").strip().lower()
    aliases = {
        "installed": "installed",
        "install": "installed",
        "enabled": "installed",
        "enable": "installed",
        "active": "installed",
        "disabled": "disabled",
        "disable": "disabled",
        "paused": "disabled",
        "pause": "disabled",
        "uninstalled": "uninstalled",
        "uninstall": "uninstalled",
        "removed": "uninstalled",
        "remove": "uninstalled",
    }
    return aliases.get(normalized, normalized)


def _parse_marketplace_config_payload(raw_config: Any) -> Dict[str, Any]:
    if isinstance(raw_config, dict):
        return dict(raw_config)
    if isinstance(raw_config, str):
        text = raw_config.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return {}
    return {}


def _extract_json_from_text(raw_text: str) -> Any:
    text = str(raw_text or "").strip()
    if not text:
        return {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    candidates = [text]
    if lines:
        candidates.append(lines[-1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except Exception:
            continue
    raise ValueError("无法解析 API marketplace bridge 返回结果")


def _extract_json_object_from_llm_output(raw_text: Any) -> Dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("模型未返回有效内容")

    candidates = [text]
    cleaned = text
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        candidates.append(cleaned.strip())

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        candidates.append(match.group(0).strip())

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except Exception:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("模型返回的解析结果不是合法 JSON 对象")


_MANUAL_ANALYSIS_EXPECTED_KEYS = {
    "title",
    "case_no",
    "case_time",
    "customs_office",
    "illegal_behavior",
    "violation_type",
    "declaration_numbers",
    "declared_hs_codes",
    "actual_hs_codes",
    "summary",
    "severity",
    "analysis_focus",
    "analysis_targets",
    "dimensions",
    "behavior_features",
    "risk_signals",
    "keywords",
    "recommended_actions",
    "entities",
}

_MANUAL_ANALYSIS_LIST_FIELDS = {
    "declaration_numbers",
    "declared_hs_codes",
    "actual_hs_codes",
    "analysis_targets",
    "dimensions",
    "behavior_features",
    "risk_signals",
    "keywords",
    "recommended_actions",
}

_MANUAL_ANALYSIS_FIELD_ALIASES = {
    "title": ("title", "案件标题", "标题", "线索主题", "案件名称", "案情标题"),
    "case_no": ("case_no", "案件号", "案号", "处罚决定书文号", "案件编号", "caseNumber"),
    "case_time": ("case_time", "时间", "涉案时间", "案发时间", "发生时间", "期间"),
    "customs_office": ("customs_office", "海关", "起属海关", "直属海关", "所属海关", "customs_name"),
    "illegal_behavior": ("illegal_behavior", "违法行为", "违法事实原文", "核心违法行为", "illegal_fact", "violation_fact"),
    "violation_type": ("violation_type", "违法类型", "作案类型", "行为类型"),
    "declaration_numbers": ("declaration_numbers", "报关单号", "报关单编号", "单证编号"),
    "declared_hs_codes": ("declared_hs_codes", "申报商品编号", "申报HS编码", "申报税号"),
    "actual_hs_codes": ("actual_hs_codes", "实际商品编号", "实际HS编码", "实际税号"),
    "summary": ("summary", "摘要", "案情摘要", "案件摘要", "简要案情", "概述"),
    "severity": ("severity", "风险强度", "风险等级", "严重程度", "risk_score"),
    "analysis_focus": ("analysis_focus", "分析重点", "核查重点", "核心问题", "风险焦点", "priority_focus"),
    "analysis_targets": ("analysis_targets", "分析方向", "建议优先方向", "分析目标", "核查方向", "targets"),
    "dimensions": ("dimensions", "可分析维度", "分析维度", "维度", "筛查维度"),
    "behavior_features": ("behavior_features", "行为特征", "行为模式", "违法特征", "behaviors"),
    "risk_signals": ("risk_signals", "风险信号", "风险提示", "异常信号", "风险点"),
    "keywords": ("keywords", "关键词", "检索词", "聚类关键词"),
    "recommended_actions": ("recommended_actions", "建议动作", "建议措施", "下一步动作", "处置建议"),
}

_MANUAL_ANALYSIS_ENTITY_ALIASES = {
    "enterprise": ("enterprise", "案件主体", "涉案企业", "企业", "进口企业", "importer"),
    "commodity": ("commodity", "商品", "商品类型", "货物", "涉案商品"),
    "hs_code": ("hs_code", "hs编码", "HS编码", "税号", "商品编码"),
    "origin": ("origin", "原产地", "起运地", "来源地"),
    "port": ("port", "口岸", "进境口岸", "申报口岸"),
    "declaration_no": ("declaration_no", "报关单号", "申报单号"),
    "supplier": ("supplier", "供应商", "境外供应商"),
    "importer": ("importer", "收货人", "进口商"),
}


def _normalize_manual_analysis_list(value: Any, limit: int = 8) -> List[str]:
    if value in (None, "", [], {}):
        return []

    candidates: List[str] = []
    if isinstance(value, dict):
        iterable = value.values()
    elif isinstance(value, (list, tuple, set)):
        iterable = value
    else:
        iterable = [value]

    for item in iterable:
        text = str(item or "").strip()
        if not text:
            continue
        parts = re.split(r"[\n；;，,、]+", text)
        for part in parts:
            normalized = str(part or "").strip()
            if normalized and normalized not in candidates:
                candidates.append(normalized)
            if len(candidates) >= limit:
                return candidates
    return candidates


def _coerce_manual_analysis_payload(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}

    normalized = dict(payload)
    entity_source = payload.get("entities") if isinstance(payload.get("entities"), dict) else {}

    def pick_value(*aliases: str):
        for key in aliases:
            if key in payload and payload.get(key) not in (None, "", [], {}):
                return payload.get(key)
        return None

    for field, aliases in _MANUAL_ANALYSIS_FIELD_ALIASES.items():
        raw_value = pick_value(*aliases)
        if raw_value in (None, "", [], {}):
            continue

        if field in _MANUAL_ANALYSIS_LIST_FIELDS:
            values = _normalize_manual_analysis_list(raw_value, limit=12)
            if values:
                normalized[field] = values
            continue

        if field == "severity":
            try:
                normalized[field] = int(float(str(raw_value).strip()))
            except Exception:
                pass
            continue

        text_value = str(raw_value or "").strip()
        if text_value:
            normalized[field] = text_value

    entities: Dict[str, Any] = {}
    for field, aliases in _MANUAL_ANALYSIS_ENTITY_ALIASES.items():
        raw_value = None
        for key in aliases:
            if key in entity_source and entity_source.get(key) not in (None, "", [], {}):
                raw_value = entity_source.get(key)
                break
            if key in payload and payload.get(key) not in (None, "", [], {}):
                raw_value = payload.get(key)
                break

        if raw_value in (None, "", [], {}):
            continue

        if isinstance(raw_value, (list, tuple, set, dict)):
            values = _normalize_manual_analysis_list(raw_value, limit=5)
            if values:
                entities[field] = values if field == "hs_code" or len(values) > 1 else values[0]
            continue

        text_value = str(raw_value or "").strip()
        if text_value:
            entities[field] = text_value

    if entities:
        normalized["entities"] = entities

    if not str(normalized.get("analysis_focus") or "").strip():
        focus_values = _normalize_manual_analysis_list(
            pick_value("分析重点", "核查重点", "核心问题", "风险焦点", "priority_focus"),
            limit=3,
        )
        if focus_values:
            normalized["analysis_focus"] = "；".join(focus_values)

    return normalized


def _looks_like_manual_analysis_payload(payload: Any) -> bool:
    if not isinstance(payload, dict) or not payload:
        return False
    return bool(_MANUAL_ANALYSIS_EXPECTED_KEYS.intersection(payload.keys()))


def _repair_manual_analysis_json_output(
    llm_client: openai.OpenAI,
    llm_model: str,
    raw_text: str,
):
    response = _create_chat_completion_with_retry(
        llm_client,
        {
            "model": llm_model,
            "messages": [
                {
                    "role": "system",
                    "content": "你是海关案件结构化整理助手，只负责把已有文本重整为合法 JSON 对象。",
                },
                {
                    "role": "user",
                    "content": (
                        "请把下面文本整理成一个合法 JSON 对象，只输出 JSON，不要输出解释、标签或代码块。\n"
                        "必须使用这些字段：title, summary, severity, analysis_focus, analysis_targets, dimensions, behavior_features, risk_signals, keywords, recommended_actions, entities。\n"
                        "字段缺失时请使用空字符串、空数组或空对象，不要编造具体编号、网址或新事实。\n\n"
                        f"待整理文本：\n{str(raw_text or '').strip()}"
                    ),
                },
            ],
            "temperature": 0,
            "max_tokens": 1200,
            "response_format": {"type": "json_object"},
        },
    )
    repaired_text = str(response.choices[0].message.content or "").strip()
    return _extract_json_object_from_llm_output(repaired_text)


class MarketplaceBridgeError(RuntimeError):
    def __init__(self, message: str, field_errors: Optional[List[Dict[str, Any]]] = None, error_type: str = ""):
        super().__init__(message)
        self.field_errors = field_errors or []
        self.error_type = error_type


def _raise_marketplace_bridge_error(parsed: Dict[str, Any], fallback_message: str) -> None:
    error_message = str(parsed.get("error") or parsed.get("message") or fallback_message).strip() or fallback_message
    raw_field_errors = parsed.get("field_errors")
    normalized_field_errors: List[Dict[str, Any]] = []
    if isinstance(raw_field_errors, list):
        for item in raw_field_errors:
            if isinstance(item, dict):
                normalized_field_errors.append(dict(item))
    raise MarketplaceBridgeError(
        error_message,
        field_errors=normalized_field_errors,
        error_type=str(parsed.get("error_type") or "").strip(),
    )


def _marketplace_bridge_http_exception(prefix: str, exc: Exception) -> HTTPException:
    if isinstance(exc, MarketplaceBridgeError):
        detail: Dict[str, Any] = {
            "message": f"{prefix}：{exc}",
        }
        if exc.error_type:
            detail["error_type"] = exc.error_type
        if exc.field_errors:
            detail["field_errors"] = exc.field_errors
            return HTTPException(status_code=422, detail=detail)
        return HTTPException(status_code=400, detail=detail)
    return HTTPException(status_code=400, detail=f"{prefix}：{exc}")


def _call_api_skill_marketplace_bridge(action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    bridge_script = "\n".join([
        "import json",
        "import sys",
        f"sys.path.insert(0, {str(MARKETPLACE_API_ROOT_PATH)!r})",
        f"sys.path.insert(0, {str(MARKETPLACE_API_ROOT_PATH.parent)!r})",
        "from skill_marketplace_service import skill_marketplace_service",
        "",
        "request = json.load(sys.stdin)",
        "action = str(request.get('action') or '').strip().lower()",
        "payload = request.get('payload') or {}",
        "",
        "try:",
        "    if action == 'install':",
        "        result = skill_marketplace_service.install_skill(",
        "            skill_id=str(payload.get('skill_id') or ''),",
        "            version=(payload.get('version') or None),",
        "            config=(payload.get('config') if isinstance(payload.get('config'), dict) else {}),",
        "            permission_scopes=(payload.get('permission_scopes') if isinstance(payload.get('permission_scopes'), dict) else {}),",
        "            trace_id=(payload.get('trace_id') or None),",
        "            approve_high_risk_permissions=bool(payload.get('approve_high_risk_permissions', False)),",
        "        )",
        "    elif action == 'status':",
        "        result = skill_marketplace_service.set_install_status(",
        "            skill_id=str(payload.get('skill_id') or ''),",
        "            status=str(payload.get('status') or ''),",
        "        )",
        "    elif action == 'uninstall':",
        "        result = {",
        "            'skill_id': str(payload.get('skill_id') or ''),",
        "            'deleted': bool(skill_marketplace_service.uninstall_skill(str(payload.get('skill_id') or ''))),",
        "        }",
        "    else:",
        "        raise ValueError(f'Unsupported bridge action: {action}')",
        "",
        "    print(json.dumps({'ok': True, 'result': result}, ensure_ascii=False))",
        "except Exception as exc:",
        "    field_errors = getattr(exc, 'field_errors', None)",
        "    print(json.dumps({",
        "        'ok': False,",
        "        'error': str(exc),",
        "        'error_type': exc.__class__.__name__,",
        "        'field_errors': field_errors if isinstance(field_errors, list) else [],",
        "    }, ensure_ascii=False))",
        "    sys.exit(2)",
    ])

    completed = subprocess.run(
        [sys.executable, "-c", bridge_script],
        input=json.dumps({"action": action, "payload": payload}, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=120,
        cwd=str(MARKETPLACE_API_ROOT_PATH.parent),
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([
                str(MARKETPLACE_API_ROOT_PATH),
                str(MARKETPLACE_API_ROOT_PATH.parent),
                os.environ.get("PYTHONPATH", ""),
            ]).strip(os.pathsep),
        },
    )
    parsed_output: Dict[str, Any] = {}
    raw_stdout = str(completed.stdout or "").strip()
    if raw_stdout:
        try:
            loaded = _extract_json_from_text(raw_stdout)
            if isinstance(loaded, dict):
                parsed_output = loaded
        except Exception:
            parsed_output = {}

    if completed.returncode != 0:
        if parsed_output:
            _raise_marketplace_bridge_error(parsed_output, "API marketplace bridge 执行失败")
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise MarketplaceBridgeError(stderr[:1200] or "API marketplace bridge 执行失败")

    parsed = parsed_output if parsed_output else _extract_json_from_text(completed.stdout)
    if not isinstance(parsed, dict):
        raise MarketplaceBridgeError("API marketplace bridge 返回结果格式错误")
    if not parsed.get("ok"):
        _raise_marketplace_bridge_error(parsed, "API marketplace bridge 执行失败")
    result = parsed.get("result")
    if isinstance(result, dict):
        return result
    return {"result": result}


def _normalize_marketplace_install_record(record: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(record, dict):
        return None
    item_id = str(record.get("item_id") or record.get("id") or "").strip()
    item_type = str(record.get("item_type") or "").strip().lower()
    if not item_id or item_type not in {"tool", "skill"}:
        return None
    status = str(record.get("status") or "available").strip().lower()
    if status not in {"installed", "disabled", "uninstalled"}:
        status = "available"
    now = _marketplace_now_iso()
    return {
        "item_id": item_id,
        "item_type": item_type,
        "status": status,
        "installed_at": str(record.get("installed_at") or now),
        "updated_at": str(record.get("updated_at") or now),
        "source": str(record.get("source") or "local"),
        "notes": str(record.get("notes") or ""),
        "config": record.get("config") if isinstance(record.get("config"), dict) else {},
        "permission_scopes": record.get("permission_scopes") if isinstance(record.get("permission_scopes"), dict) else {},
        "api_state": record.get("api_state") if isinstance(record.get("api_state"), dict) else {},
    }


def _normalize_marketplace_catalog_item(item: Dict[str, Any], item_type: str) -> Dict[str, Any]:
    fallback = MARKETPLACE_TOOL_FALLBACK_URL if item_type == "tool" else MARKETPLACE_SKILL_FALLBACK_URL
    normalized = dict(item)
    preserve_blank_links = bool(normalized.get("_preserve_blank_links"))
    normalized["item_type"] = item_type
    normalized["id"] = str(normalized.get("id") or "").strip()
    normalized["name"] = str(normalized.get("name") or normalized["id"] or "").strip()
    normalized["publisher"] = str(normalized.get("publisher") or "unknown").strip()
    normalized["version"] = str(normalized.get("version") or "1.0.0").strip()
    normalized["summary"] = str(normalized.get("summary") or normalized.get("description") or "").strip()
    normalized["description"] = str(normalized.get("description") or normalized.get("summary") or "").strip()
    normalized["category"] = str(normalized.get("category") or "General").strip()
    normalized["rating"] = int(normalized.get("rating") or 0)
    normalized["downloads"] = int(normalized.get("downloads") or 0)
    normalized["tags"] = [str(tag).strip() for tag in (normalized.get("tags") or []) if str(tag).strip()]
    link_defaults = _marketplace_link_defaults(item_type, normalized["id"], normalized["name"])

    def resolve_link(field: str, backup: str) -> str:
        raw_value = normalized.get(field)
        if preserve_blank_links and field in normalized and str(raw_value or "").strip() == "":
            return ""
        value = str(raw_value or "").strip()
        if not value or value == fallback:
            return str(link_defaults.get(field) or backup).strip()
        return value

    normalized["download_url"] = resolve_link("download_url", fallback)
    normalized["docs_url"] = resolve_link("docs_url", normalized["download_url"] or fallback)
    normalized["homepage_url"] = resolve_link("homepage_url", normalized["download_url"] or fallback)
    normalized["install_hint"] = str(normalized.get("install_hint") or "").strip()
    normalized["methodology"] = str(normalized.get("methodology") or "").strip()
    normalized["installed_by_default"] = bool(normalized.get("installed_by_default"))
    normalized["permissions"] = [
        str(permission).strip()
        for permission in (normalized.get("permissions") or [])
        if str(permission).strip()
    ]
    normalized["config_schema"] = normalized.get("config_schema") if isinstance(normalized.get("config_schema"), dict) else {}
    return normalized


def _normalize_custom_marketplace_skill(skill: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(skill, dict):
        return None
    name = str(skill.get("name") or "").strip()
    if not name:
        return None
    slug = str(skill.get("id") or "").strip().lower()
    if not slug:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug or f"skill-{int(time_module.time())}"
    payload = {
        "id": slug,
        "name": name,
        "publisher": str(skill.get("publisher") or "user").strip() or "user",
        "version": str(skill.get("version") or "1.0.0").strip() or "1.0.0",
        "summary": str(skill.get("summary") or "").strip(),
        "description": str(skill.get("description") or skill.get("summary") or "").strip(),
        "category": str(skill.get("category") or "Custom").strip() or "Custom",
        "rating": int(skill.get("rating") or 0),
        "downloads": int(skill.get("downloads") or 0),
        "tags": skill.get("tags") or ["custom", "user"],
        "download_url": str(skill.get("download_url") or "").strip(),
        "docs_url": str(skill.get("docs_url") or "").strip(),
        "homepage_url": str(skill.get("homepage_url") or "").strip(),
        "install_hint": str(skill.get("install_hint") or "用户登记技能").strip(),
        "methodology": str(skill.get("methodology") or "用户通过系统设置登记的自定义技能。"),
        "installed_by_default": False,
        "_preserve_blank_links": True,
    }
    return _normalize_marketplace_catalog_item(payload, "skill")


def _load_marketplace_state(username: str) -> Dict[str, Any]:
    raw = _load_user_config(username, "marketplace_registry.json", MARKETPLACE_DEFAULT_STATE)
    if not isinstance(raw, dict):
        raw = dict(MARKETPLACE_DEFAULT_STATE)
    installs = []
    for item in raw.get("installs", []):
        normalized = _normalize_marketplace_install_record(item)
        if normalized:
            installs.append(normalized)
    custom_skills = []
    for item in raw.get("custom_skills", []):
        normalized = _normalize_custom_marketplace_skill(item)
        if normalized:
            custom_skills.append(normalized)
    return {
        "installs": installs,
        "custom_skills": custom_skills,
    }


def _save_marketplace_state(username: str, state: Dict[str, Any]) -> str:
    payload = {
        "installs": state.get("installs", []),
        "custom_skills": state.get("custom_skills", []),
    }
    return _save_user_config(username, "marketplace_registry.json", payload)


def _build_marketplace_catalog(username: str) -> Dict[str, Any]:
    state = _load_marketplace_state(username)
    api_skill_install_index = _load_workspace_skill_install_index()
    tools = [_normalize_marketplace_catalog_item(item, "tool") for item in MARKETPLACE_TOOL_CATALOG]
    skills: List[Dict[str, Any]] = []
    skill_index: Dict[str, Dict[str, Any]] = {}
    for raw_skill in MARKETPLACE_SKILL_CATALOG + MARKETPLACE_SKILL_REGISTRY_CATALOG:
        normalized_skill = _normalize_marketplace_catalog_item(raw_skill, "skill")
        skill_index[normalized_skill["id"]] = normalized_skill
    for custom_skill in state["custom_skills"]:
        skill_index[custom_skill["id"]] = custom_skill
    skills.extend(skill_index.values())

    install_index: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for record in state["installs"]:
        install_index[(record["item_type"], record["item_id"])] = record

    def merge_install_state(item: Dict[str, Any]) -> Dict[str, Any]:
        key = (item["item_type"], item["id"])
        record = install_index.get(key)
        api_skill_state = (
            api_skill_install_index.get(item["id"])
            if item["item_type"] == "skill"
            else None
        )
        effective_status = "available"
        installed_at = None
        updated_at = None
        notes = ""
        install_config: Dict[str, Any] = {}
        install_permission_scopes: Dict[str, Any] = {}
        api_state: Dict[str, Any] = {}
        if record:
            if record["status"] in {"installed", "disabled"}:
                effective_status = record["status"]
                installed_at = record.get("installed_at")
                updated_at = record.get("updated_at")
                notes = record.get("notes") or ""
                install_config = record.get("config") if isinstance(record.get("config"), dict) else {}
                install_permission_scopes = record.get("permission_scopes") if isinstance(record.get("permission_scopes"), dict) else {}
                api_state = record.get("api_state") if isinstance(record.get("api_state"), dict) else {}
            if item["item_type"] == "skill" and api_skill_state:
                api_runtime_status = str(api_skill_state.get("status") or "").strip().lower()
                if api_runtime_status == "pending_approval":
                    notes = (notes + "；" if notes else "") + "API runtime 显示该技能待审批"
                if not api_state:
                    api_state = {"status": api_runtime_status, "source": "workspace/_skill_installs.json"}
        elif item["item_type"] == "skill" and api_skill_state:
            api_runtime_status = str(api_skill_state.get("status") or "").strip().lower()
            effective_status = _map_api_skill_status_to_marketplace_status(api_runtime_status)
            installed_at = api_skill_state.get("installed_at")
            updated_at = api_skill_state.get("updated_at")
            install_config = api_skill_state.get("config") if isinstance(api_skill_state.get("config"), dict) else {}
            install_permission_scopes = api_skill_state.get("permission_scopes") if isinstance(api_skill_state.get("permission_scopes"), dict) else {}
            api_state = {
                "status": api_runtime_status,
                "source": "workspace/_skill_installs.json",
            }
            if api_runtime_status == "pending_approval":
                notes = "API runtime 显示该技能待审批"
        elif item.get("installed_by_default"):
            effective_status = "installed"

        merged = dict(item)
        merged["install_status"] = effective_status
        merged["is_installed"] = effective_status in {"installed", "disabled"}
        merged["enabled"] = effective_status == "installed"
        merged["installed_at"] = installed_at
        merged["updated_at"] = updated_at
        merged["notes"] = notes
        merged["install_config"] = install_config
        merged["install_permission_scopes"] = install_permission_scopes
        merged["api_state"] = api_state
        merged["api_skill_install_status"] = (
            str(api_skill_state.get("status") or "").strip().lower()
            if isinstance(api_skill_state, dict)
            else ""
        )
        merged.update(_resolve_marketplace_integration(merged))
        if merged.get("integration_status") == "ready" and effective_status == "available":
            merged["install_status"] = "installed"
            merged["is_installed"] = True
            merged["enabled"] = True
            merged["installed_at"] = installed_at or _marketplace_now_iso()
            merged["updated_at"] = updated_at or merged["installed_at"]
            merged["notes"] = notes or "已完成本地接入并默认启用"
        return merged

    tools = [item for item in (merge_install_state(item) for item in tools) if item.get("integration_status") == "ready"]
    skills = [item for item in (merge_install_state(item) for item in skills) if item.get("integration_status") == "ready"]
    installed = [item for item in (tools + skills) if item["is_installed"]]

    installed_groups = [
        {
            "key": "tool",
            "label": f"Tools ({sum(1 for item in installed if item['item_type'] == 'tool')})",
            "count": sum(1 for item in installed if item["item_type"] == "tool"),
            "items": [item for item in installed if item["item_type"] == "tool"],
        },
        {
            "key": "skill",
            "label": f"Skills ({sum(1 for item in installed if item['item_type'] == 'skill')})",
            "count": sum(1 for item in installed if item["item_type"] == "skill"),
            "items": [item for item in installed if item["item_type"] == "skill"],
        },
    ]

    return {
        "tools": tools,
        "skills": skills,
        "installed": installed,
        "installed_groups": installed_groups,
        "categories": {
            "tool": sorted({item["category"] for item in tools if item.get("category")}),
            "skill": sorted({item["category"] for item in skills if item.get("category")}),
        },
        "summary": {
            "tool_count": len(tools),
            "skill_count": len(skills),
            "installed_count": len(installed),
            "enabled_count": sum(1 for item in installed if item["enabled"]),
            "ready_count": sum(1 for item in installed if item.get("integration_status") == "ready"),
            "partial_count": sum(1 for item in installed if item.get("integration_status") == "partial"),
        },
    }


def _find_marketplace_item(username: str, item_type: str, item_id: str) -> Optional[Dict[str, Any]]:
    catalog = _build_marketplace_catalog(username)
    source = catalog["tools"] if item_type == "tool" else catalog["skills"]
    exact = next((item for item in source if item["id"] == item_id), None)
    if exact:
        return exact

    lookup = _marketplace_lookup_token(item_id)
    if not lookup:
        return None

    for item in source:
        if _marketplace_lookup_token(item.get("id")) == lookup:
            return item
        if _marketplace_lookup_token(item.get("name")) == lookup:
            return item

    partial = [
        item for item in source
        if lookup in _marketplace_lookup_token(item.get("id")) or lookup in _marketplace_lookup_token(item.get("name"))
    ]
    if len(partial) == 1:
        return partial[0]
    return None


def _upsert_marketplace_install(
    username: str,
    item_type: str,
    item_id: str,
    status: str,
    notes: str = "",
    config: Optional[Dict[str, Any]] = None,
    permission_scopes: Optional[Dict[str, Any]] = None,
    api_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    state = _load_marketplace_state(username)
    now = _marketplace_now_iso()
    installs = state["installs"]
    existing = next((item for item in installs if item["item_type"] == item_type and item["item_id"] == item_id), None)
    if existing:
        existing["status"] = status
        existing["updated_at"] = now
        if notes:
            existing["notes"] = notes
        if isinstance(config, dict):
            existing["config"] = config
        if isinstance(permission_scopes, dict):
            existing["permission_scopes"] = permission_scopes
        if isinstance(api_state, dict):
            existing["api_state"] = api_state
        if status == "installed" and not existing.get("installed_at"):
            existing["installed_at"] = now
        record = existing
    else:
        record = {
            "item_type": item_type,
            "item_id": item_id,
            "status": status,
            "installed_at": now if status == "installed" else None,
            "updated_at": now,
            "source": "local",
            "notes": notes,
            "config": config if isinstance(config, dict) else {},
            "permission_scopes": permission_scopes if isinstance(permission_scopes, dict) else {},
            "api_state": api_state if isinstance(api_state, dict) else {},
        }
        installs.append(record)
    _save_marketplace_state(username, state)
    return _normalize_marketplace_install_record(record) or record


def _register_custom_marketplace_skill(username: str, skill: Dict[str, Any]) -> Dict[str, Any]:
    normalized = _normalize_custom_marketplace_skill(skill)
    if not normalized:
        raise ValueError("技能名称不能为空")

    state = _load_marketplace_state(username)
    custom_skills = state["custom_skills"]
    existing_index = next((idx for idx, item in enumerate(custom_skills) if item["id"] == normalized["id"]), None)
    if existing_index is not None:
        custom_skills[existing_index] = normalized
    else:
        custom_skills.append(normalized)
    _save_marketplace_state(username, state)
    return normalized


ANALYSIS_HISTORY_DEFAULT_SETTINGS = {
    "enabled": True,
    "capture_stream_progress": True,
    "capture_prompt_preview": True,
    "max_runs": 120,
    "stream_progress_chunk_interval": 12,
    "stream_progress_char_interval": 500,
}


def _get_analysis_history_dir(username: str) -> str:
    path = os.path.join(_get_user_config_dir(username), "analysis_history")
    os.makedirs(path, exist_ok=True)
    return path


def _get_analysis_history_index_path(username: str) -> str:
    return os.path.join(_get_analysis_history_dir(username), "index.json")


def _get_analysis_history_run_path(username: str, run_id: str) -> str:
    safe_run_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(run_id or "run")).strip("_") or f"run_{int(time_module.time())}"
    return os.path.join(_get_analysis_history_dir(username), f"{safe_run_id}.jsonl")


def _load_analysis_history_settings(username: str) -> Dict[str, Any]:
    saved = _load_user_config(username, "analysis_history_settings.json", {})
    merged = dict(ANALYSIS_HISTORY_DEFAULT_SETTINGS)
    if isinstance(saved, dict):
        for key, default_value in ANALYSIS_HISTORY_DEFAULT_SETTINGS.items():
            value = saved.get(key, default_value)
            if isinstance(default_value, bool):
                merged[key] = bool(value)
            elif isinstance(default_value, int):
                try:
                    merged[key] = max(1, int(value))
                except Exception:
                    merged[key] = default_value
            else:
                merged[key] = value
    return merged


def _sanitize_analysis_history_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    incoming = settings if isinstance(settings, dict) else {}
    sanitized = dict(ANALYSIS_HISTORY_DEFAULT_SETTINGS)
    for key, default_value in ANALYSIS_HISTORY_DEFAULT_SETTINGS.items():
        value = incoming.get(key, default_value)
        if isinstance(default_value, bool):
            sanitized[key] = bool(value)
        elif isinstance(default_value, int):
            try:
                sanitized[key] = max(1, int(value))
            except Exception:
                sanitized[key] = default_value
        else:
            sanitized[key] = value
    return sanitized


def _load_analysis_history_index(username: str) -> Dict[str, Any]:
    path = _get_analysis_history_index_path(username)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("runs"), list):
                return data
        except Exception:
            pass
    return {"runs": []}


def _parse_analysis_history_timestamp(value: Any) -> Optional[datetime]:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except Exception:
        return None


def _normalize_analysis_history_run_summary(summary: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    if not isinstance(summary, dict):
        return {}, False

    normalized = dict(summary)
    if str(normalized.get("status") or "") != "running":
        return normalized, False

    latest_ts = _parse_analysis_history_timestamp(normalized.get("updated_at") or normalized.get("started_at"))
    if latest_ts is None:
        return normalized, False

    idle_ms = max(0, int((datetime.now() - latest_ts).total_seconds() * 1000))
    if idle_ms < ANALYSIS_HISTORY_STALE_RUNNING_MS:
        return normalized, False

    stale_message = normalized.get("last_problem") or (
        f"分析 run 已超过 {ANALYSIS_HISTORY_STALE_RUNNING_MS // 1000} 秒未写入新事件，系统已标记为异常结束。"
    )
    normalized["status"] = "warning"
    normalized["last_problem"] = stale_message
    normalized["last_message"] = stale_message
    normalized["stale_idle_ms"] = idle_ms
    return normalized, True


def _normalize_analysis_history_index(username: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    payload = data if isinstance(data, dict) else _load_analysis_history_index(username)
    runs = payload.get("runs", []) if isinstance(payload.get("runs"), list) else []
    changed = False
    normalized_runs: List[Dict[str, Any]] = []

    for item in runs:
        if not isinstance(item, dict):
            continue
        normalized_item, item_changed = _normalize_analysis_history_run_summary(item)
        normalized_runs.append(normalized_item)
        changed = changed or item_changed

    if changed:
        payload = dict(payload)
        payload["runs"] = normalized_runs
        _save_analysis_history_index(username, payload)
        return payload

    payload = dict(payload)
    payload["runs"] = normalized_runs
    return payload


def _save_analysis_history_index(username: str, data: Dict[str, Any]) -> str:
    path = _get_analysis_history_index_path(username)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def _require_analysis_history_requester(request: Request) -> str:
    requester = canonicalize_username(get_current_user_from_token(request))
    if not requester:
        raise HTTPException(status_code=401, detail="Authentication required")
    return requester


def _resolve_analysis_history_target_username(requester: str, requested_username: Optional[str]) -> str:
    target_username = canonicalize_username(requested_username) or requester
    if is_builtin_superuser(requester):
        return target_username
    if target_username != requester:
        raise HTTPException(status_code=403, detail="无权限访问其他用户的分析历史")
    return requester


def _attach_analysis_history_owner(run_summary: Dict[str, Any], owner_username: str) -> Dict[str, Any]:
    normalized = dict(run_summary)
    normalized["username"] = canonicalize_username(normalized.get("username")) or canonicalize_username(owner_username) or "default"
    return normalized


def _list_analysis_history_usernames_with_data() -> List[str]:
    base_dir = Path(CONFIG_BASE_DIR)
    if not base_dir.exists() or not base_dir.is_dir():
        return []

    usernames: List[str] = []
    for child in base_dir.iterdir():
        if not child.is_dir():
            continue
        normalized_username = canonicalize_username(child.name)
        if not normalized_username:
            continue
        index_path = child / "analysis_history" / "index.json"
        if index_path.exists() and index_path.is_file():
            usernames.append(normalized_username)

    return sorted(set(usernames))


def _load_analysis_history_runs_for_user(username: str) -> List[Dict[str, Any]]:
    normalized_username = canonicalize_username(username) or "default"
    data = _normalize_analysis_history_index(normalized_username)
    runs = [item for item in data.get("runs", []) if isinstance(item, dict)]
    return [_attach_analysis_history_owner(item, normalized_username) for item in runs]


def _sort_analysis_history_runs_desc(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        runs,
        key=lambda item: _parse_analysis_history_timestamp(item.get("started_at") or item.get("updated_at")) or datetime.min,
        reverse=True,
    )


def _delete_analysis_history_runs(username: str, run_ids: List[str]) -> Dict[str, Any]:
    normalized_ids = sorted({str(item or "").strip() for item in run_ids if str(item or "").strip()})
    if not normalized_ids:
        return {
            "removed_count": 0,
            "removed_run_ids": [],
            "removed_session_ids": [],
            "remaining_total": len(_normalize_analysis_history_index(username).get("runs", [])),
        }

    data = _normalize_analysis_history_index(username)
    existing_runs = [item for item in data.get("runs", []) if isinstance(item, dict)]
    removed_runs = [
        item for item in existing_runs
        if str(item.get("run_id", "") or "") in normalized_ids
    ]
    if not removed_runs:
        return {
            "removed_count": 0,
            "removed_run_ids": [],
            "removed_session_ids": [],
            "remaining_total": len(existing_runs),
        }

    removed_run_id_set = {str(item.get("run_id", "") or "") for item in removed_runs}
    remaining_runs = [
        item for item in existing_runs
        if str(item.get("run_id", "") or "") not in removed_run_id_set
    ]
    data["runs"] = remaining_runs
    _save_analysis_history_index(username, data)

    for item in removed_runs:
        run_id = str(item.get("run_id", "") or "")
        if not run_id:
            continue
        run_path = _get_analysis_history_run_path(username, run_id)
        if os.path.exists(run_path):
            try:
                os.remove(run_path)
            except Exception as exc:
                print(f"Warning: failed to remove analysis history file {run_path}: {exc}")

    removed_session_ids = sorted({
        str(item.get("session_id", "") or "")
        for item in removed_runs
        if str(item.get("session_id", "") or "")
    })
    removed_run_ids = sorted(removed_run_id_set)
    return {
        "removed_count": len(removed_run_ids),
        "removed_run_ids": removed_run_ids,
        "removed_session_ids": removed_session_ids,
        "remaining_total": len(remaining_runs),
    }


def _upsert_analysis_history_summary(username: str, summary: Dict[str, Any], max_runs: int = 120) -> None:
    if not isinstance(summary, dict) or not summary.get("run_id"):
        return
    data = _load_analysis_history_index(username)
    runs = [item for item in data.get("runs", []) if isinstance(item, dict) and item.get("run_id") != summary.get("run_id")]
    runs.append(summary)
    runs.sort(key=lambda item: str(item.get("started_at") or item.get("updated_at") or ""), reverse=True)
    data["runs"] = runs[:max(1, int(max_runs or 120))]
    _save_analysis_history_index(username, data)


def _truncate_history_text(text: Any, max_chars: int = 600) -> str:
    raw = str(text or "")
    if len(raw) <= max_chars:
        return raw
    return raw[:max_chars] + "..."


def _sanitize_runtime_db_source_for_history(source: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    return {
        "id": str(source.get("id", "") or ""),
        "label": str(source.get("label", "") or ""),
        "db_type": str(source.get("db_type") or source.get("dbType") or ""),
        "config": {
            "host": str(config.get("host", "") or ""),
            "port": str(config.get("port", "") or ""),
            "user": str(config.get("user", "") or ""),
            "database": str(config.get("database", "") or ""),
        },
    }


def _sanitize_model_provider_for_history(model_provider: Any) -> Dict[str, Any]:
    if not isinstance(model_provider, dict):
        return {}
    return {
        "id": str(model_provider.get("id", "") or ""),
        "label": str(model_provider.get("label", "") or ""),
        "providerType": str(model_provider.get("providerType", "") or ""),
        "model": str(model_provider.get("model", "") or ""),
        "baseUrl": str(model_provider.get("baseUrl", "") or ""),
    }


class AnalysisHistoryRecorder:
    def __init__(
        self,
        username: str,
        session_id: str,
        settings: Dict[str, Any],
        request_summary: Dict[str, Any],
    ):
        self.username = str(username or "default")
        self.session_id = str(session_id or "default")
        self.settings = _sanitize_analysis_history_settings(settings)
        self.enabled = bool(self.settings.get("enabled", True))
        self.started_at_ts = time_module.time()
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self.run_id = f"{self.session_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(4)}"
        self.path = _get_analysis_history_run_path(self.username, self.run_id)
        self.event_count = 0
        self.last_stage = "session"
        self.last_event = "created"
        self.current_status = "running"
        self.summary = {
            "run_id": self.run_id,
            "session_id": self.session_id,
            "username": self.username,
            "status": "running",
            "started_at": self.started_at,
            "updated_at": self.started_at,
            "duration_ms": 0,
            "event_count": 0,
            "last_stage": "session",
            "last_event": "created",
            "last_message": "analysis run created",
            "request_summary": request_summary if isinstance(request_summary, dict) else {},
        }
        if self.enabled:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self.log(
                stage="session",
                event="session_started",
                status="running",
                message="analysis session started",
                details=request_summary,
            )

    def _persist_summary(self) -> None:
        if not self.enabled:
            return
        self.summary["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.summary["duration_ms"] = int((time_module.time() - self.started_at_ts) * 1000)
        self.summary["event_count"] = self.event_count
        self.summary["last_stage"] = self.last_stage
        self.summary["last_event"] = self.last_event
        self.summary["status"] = self.current_status
        _upsert_analysis_history_summary(
            self.username,
            dict(self.summary),
            max_runs=self.settings.get("max_runs", ANALYSIS_HISTORY_DEFAULT_SETTINGS["max_runs"]),
        )

    def log(
        self,
        stage: str,
        event: str,
        status: str = "info",
        message: str = "",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self.enabled:
            return
        self.event_count += 1
        self.last_stage = str(stage or "session")
        self.last_event = str(event or "event")
        terminal_statuses = {"completed", "failed", "warning", "waiting_input"}
        allowed_statuses = {"running", "info", *terminal_statuses}
        if status in allowed_statuses:
            if self.current_status in terminal_statuses and status in {"running", "info"}:
                pass
            else:
                self.current_status = status
        payload = {
            "run_id": self.run_id,
            "sequence": self.event_count,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "elapsed_ms": int((time_module.time() - self.started_at_ts) * 1000),
            "stage": self.last_stage,
            "event": self.last_event,
            "status": status,
            "message": message,
            "details": details or {},
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        if message:
            self.summary["last_message"] = _truncate_history_text(message, max_chars=220)
        if status in {"warning", "failed"}:
            self.summary["last_problem"] = _truncate_history_text(message or json.dumps(details or {}, ensure_ascii=False), max_chars=320)
        self._persist_summary()

    def finalize(self, status: str, message: str = "", details: Optional[Dict[str, Any]] = None) -> None:
        if not self.enabled:
            return
        normalized_status = status if status in {"completed", "failed", "warning", "waiting_input"} else "completed"
        self.current_status = normalized_status
        if normalized_status == "completed":
            self.summary.pop("last_problem", None)
        self.log(
            stage="session",
            event=("session_waiting_input" if normalized_status == "waiting_input" else
                   "session_completed" if normalized_status == "completed" else "session_finished_with_issues"),
            status=normalized_status,
            message=message,
            details=details or {},
        )
KB_MASK = "••••••••"
KB_CONNECTOR_ORDER = [
    "onyx",
    "dify",
    "ragflow",
    "fastgpt",
    "flowise",
    "qdrant",
    "milvus",
    "weaviate",
    "pgvector",
    "elasticsearch",
    "generic_http",
    "mcp",
]

KB_CONNECTOR_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "onyx": {
        "label": "Onyx",
        "description": "Onyx 检索接口",
        "category": "search",
        "enabled": False,
        "base_url": "http://localhost:3000",
        "api_key": "",
        "search_path": "/api/chat/search",
        "health_path": "/api/health",
        "query_path": "",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "dify": {
        "label": "Dify",
        "description": "Dify Workflow / Dataset",
        "category": "workflow",
        "enabled": False,
        "base_url": "http://localhost/v1",
        "api_key": "",
        "search_path": "",
        "health_path": "",
        "query_path": "",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "auto",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "ragflow": {
        "label": "RagFlow",
        "description": "RagFlow HTTP API",
        "category": "search",
        "enabled": False,
        "base_url": "http://localhost:9380",
        "api_key": "",
        "search_path": "",
        "health_path": "/api/health",
        "query_path": "/api/v1/retrieval",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "fastgpt": {
        "label": "FastGPT",
        "description": "FastGPT 检索或知识库接口",
        "category": "search",
        "enabled": False,
        "base_url": "http://localhost:3001",
        "api_key": "",
        "search_path": "",
        "health_path": "/api/system/version",
        "query_path": "/api/core/dataset/searchTest",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "flowise": {
        "label": "Flowise",
        "description": "Flowise HTTP API",
        "category": "workflow",
        "enabled": False,
        "base_url": "http://localhost:3001",
        "api_key": "",
        "search_path": "",
        "health_path": "/api/v1/ping",
        "query_path": "/api/v1/prediction",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "qdrant": {
        "label": "Qdrant",
        "description": "Qdrant 向量库",
        "category": "vector",
        "enabled": False,
        "base_url": "http://localhost:6333",
        "api_key": "",
        "search_path": "",
        "health_path": "/collections",
        "query_path": "/collections",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "milvus": {
        "label": "Milvus",
        "description": "Milvus / Zilliz 向量库",
        "category": "vector",
        "enabled": False,
        "base_url": "",
        "api_key": "",
        "search_path": "",
        "health_path": "/healthz",
        "query_path": "",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "localhost",
        "port": "19530",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "weaviate": {
        "label": "Weaviate",
        "description": "Weaviate 向量检索接口",
        "category": "vector",
        "enabled": False,
        "base_url": "http://localhost:8080",
        "api_key": "",
        "search_path": "",
        "health_path": "/v1/meta",
        "query_path": "/v1/graphql",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "pgvector": {
        "label": "pgvector",
        "description": "PostgreSQL + pgvector",
        "category": "database",
        "enabled": False,
        "base_url": "",
        "api_key": "",
        "search_path": "",
        "health_path": "",
        "query_path": "",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "localhost",
        "port": "5432",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "elasticsearch": {
        "label": "Elasticsearch",
        "description": "Elasticsearch / OpenSearch",
        "category": "search",
        "enabled": False,
        "base_url": "http://localhost:9200",
        "api_key": "",
        "search_path": "",
        "health_path": "/_cluster/health",
        "query_path": "/_search",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "generic_http": {
        "label": "Generic HTTP",
        "description": "通用 HTTP 检索/知识服务",
        "category": "search",
        "enabled": False,
        "base_url": "http://localhost:8088",
        "api_key": "",
        "search_path": "",
        "health_path": "/health",
        "query_path": "/query",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
    "mcp": {
        "label": "MCP Connector",
        "description": "MCP HTTP / SSE / stdio 连接器",
        "category": "transport",
        "enabled": False,
        "base_url": "http://localhost:8081",
        "api_key": "",
        "search_path": "",
        "health_path": "/health",
        "query_path": "/mcp",
        "workflow_id": "",
        "dataset_id": "",
        "resource_mode": "workflow",
        "host": "",
        "port": "",
        "database": "",
        "username": "",
        "password": "",
        "collection_name": "",
        "index_name": "",
        "transport": "http",
        "notes": "",
    },
}


def _build_default_kb_connector(connector_id: str) -> Dict[str, Any]:
    connector = deepcopy(KB_CONNECTOR_TEMPLATES[connector_id])
    connector["id"] = connector_id
    connector["type"] = connector_id
    return connector


def _build_default_kb_connectors() -> List[Dict[str, Any]]:
    return [_build_default_kb_connector(connector_id) for connector_id in KB_CONNECTOR_ORDER]


def _build_default_kb_test_status() -> Dict[str, Dict[str, Any]]:
    return {
        connector_id: {
            "status": "never_tested",
            "message": "尚未测试",
            "tested_at": None,
        }
        for connector_id in KB_CONNECTOR_ORDER
    }


KB_DEFAULT_SETTINGS = {
    "knowledge_base_enabled": True,
    "providers_enabled": True,
    "internal_preferences": {
        "preferred_view": "html",
        "show_hints": True,
        "auto_open_yutu_after_analysis": False,
    },
    "onyx": {
        "enabled": False,
        "base_url": "http://localhost:3000",
        "api_key": "",
        "search_path": "/api/chat/search",
    },
    "dify": {
        "enabled": False,
        "base_url": "http://localhost/v1",
        "api_key": "",
        "resource_mode": "auto",
        "workflow_id": "",
        "dataset_id": "",
    },
    "connectors": _build_default_kb_connectors(),
    "test_status": _build_default_kb_test_status(),
}


def init_db():
    _migrate_legacy_superuser_storage()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL
        )
    ''')
    ensure_builtin_superuser(cursor)
    # Projects table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            session_id TEXT NOT NULL,
            name TEXT NOT NULL,
            messages TEXT NOT NULL,
            files_data TEXT DEFAULT '{}',
            side_tasks TEXT DEFAULT '[]',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (username) REFERENCES users(username)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS knowledge_provider_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            settings_json TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_login_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            success INTEGER NOT NULL DEFAULT 1,
            login_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            client_ip TEXT DEFAULT '',
            user_agent TEXT DEFAULT '',
            auth_source TEXT DEFAULT 'web',
            note TEXT DEFAULT ''
        )
    ''')
    # 兼容旧数据库：projects 表可能已存在但缺少 files_data 或 side_tasks 列
    cursor.execute("PRAGMA table_info(projects)")
    columns = [row[1] for row in cursor.fetchall()]
    if "files_data" not in columns:
        cursor.execute("ALTER TABLE projects ADD COLUMN files_data TEXT DEFAULT '{}'")
    if "side_tasks" not in columns:
        cursor.execute("ALTER TABLE projects ADD COLUMN side_tasks TEXT DEFAULT '[]'")
    cursor.execute("SELECT id FROM knowledge_provider_settings WHERE id = 1")
    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO knowledge_provider_settings (id, settings_json) VALUES (1, ?)",
            (json.dumps(KB_DEFAULT_SETTINGS, ensure_ascii=False),),
        )
    conn.commit()
    conn.close()

init_db()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def deep_merge_dict(base: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def normalize_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("base_url 不能为空")
    base_url = value.strip().rstrip("/")
    if not re.match(r"^https?://", base_url, re.IGNORECASE):
        raise ValueError("base_url 必须以 http:// 或 https:// 开头")
    return base_url


def normalize_dify_base_url(value: str) -> str:
    base_url = normalize_base_url(value)
    return re.sub(r"/v1$", "", base_url, flags=re.IGNORECASE)


def _is_local_model_endpoint(base_url: str) -> bool:
    lowered = (base_url or "").strip().lower()
    return "localhost:" in lowered or "127.0.0.1:" in lowered


def _preferred_local_mlx_model_dir() -> str:
    configured_mlx_dir = (os.getenv("DEEPANALYZE_MLX_MODEL_DIR", "") or "").strip()
    if configured_mlx_dir and os.path.isdir(configured_mlx_dir):
        return configured_mlx_dir

    fp16_candidate = os.path.join(REPO_ROOT_DIR, "DeepAnalyze-8B-MLX-FP16")
    if os.path.isdir(fp16_candidate):
        return fp16_candidate

    quantized_candidate = os.path.join(REPO_ROOT_DIR, "DeepAnalyze-8B-MLX-4bit")
    if os.path.isdir(quantized_candidate):
        return quantized_candidate

    return configured_mlx_dir or ""


def _upgrade_legacy_default_local_mlx_model_name(model_name: str, base_url: str) -> str:
    text = (model_name or "").strip()
    if not text:
        return text

    if DEFAULT_COMPUTE_BACKEND not in {"mlx", "apple", "apple_silicon"}:
        return text

    if not _is_local_model_endpoint(base_url):
        return text

    preferred_dir = _preferred_local_mlx_model_dir()
    if not preferred_dir or not os.path.isdir(preferred_dir):
        return text

    legacy_dir = os.path.join(REPO_ROOT_DIR, "DeepAnalyze-8B-MLX-4bit")
    legacy_names = {
        "DeepAnalyze-8B-MLX-4bit",
        os.path.abspath(legacy_dir),
    }
    if text in legacy_names:
        return preferred_dir

    return text


def _resolve_local_mlx_model_name(model_name: str, base_url: str) -> str:
    text = (model_name or "").strip()
    if not text:
        return text

    if DEFAULT_COMPUTE_BACKEND not in {"mlx", "apple", "apple_silicon"}:
        return text

    if not _is_local_model_endpoint(base_url):
        return text

    if os.path.isabs(text):
        return text

    candidate = os.path.abspath(os.path.join(REPO_ROOT_DIR, text))
    if os.path.isdir(candidate):
        return candidate

    configured_mlx_dir = (os.getenv("DEEPANALYZE_MLX_MODEL_DIR", "") or "").strip()
    if configured_mlx_dir and os.path.isdir(configured_mlx_dir):
        configured_name = os.path.basename(configured_mlx_dir.rstrip(os.sep))
        if configured_name == text:
            return configured_mlx_dir

    return text


def _normalize_provider_headers(raw_headers: Any) -> Dict[str, str]:
    normalized_headers: Dict[str, str] = {}
    if isinstance(raw_headers, dict):
        for key, value in raw_headers.items():
            if key is None or value is None:
                continue
            key_text = str(key).strip()
            value_text = str(value).strip()
            if key_text and value_text:
                normalized_headers[key_text] = value_text
    return normalized_headers


def _fetch_served_model_entries(base_url: str, headers: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    if not _is_local_model_endpoint(base_url):
        return []

    try:
        response = httpx.get(
            f"{base_url}/models",
            headers=headers or None,
            timeout=5.0,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    if not isinstance(payload, dict):
        return []

    data = payload.get("data", [])
    if not isinstance(data, list):
        return []

    return [item for item in data if isinstance(item, dict)]


def _resolve_local_served_model_name(model_name: str, base_url: str, headers: Optional[Dict[str, str]] = None) -> str:
    text = (model_name or "").strip()
    if not text or not _is_local_model_endpoint(base_url):
        return text

    served_models = _fetch_served_model_entries(base_url, headers=headers)
    if not served_models:
        return text

    served_ids: List[str] = []
    requested_abs_path = os.path.abspath(text) if os.path.isabs(text) else ""
    requested_basename = os.path.basename((requested_abs_path or text).rstrip(os.sep)) if (requested_abs_path or text) else ""

    for item in served_models:
        served_id = str(item.get("id") or item.get("name") or "").strip()
        if not served_id:
            continue
        served_ids.append(served_id)
        if text == served_id:
            return served_id

        served_root = str(item.get("root") or "").strip()
        if served_root:
            served_root_abs = os.path.abspath(served_root)
            served_root_basename = os.path.basename(served_root_abs.rstrip(os.sep))
            if requested_abs_path and requested_abs_path == served_root_abs:
                return served_id
            if requested_basename and requested_basename in {served_root_basename, served_id}:
                return served_id

    deduped_ids: List[str] = []
    seen_ids = set()
    for served_id in served_ids:
        if served_id not in seen_ids:
            seen_ids.add(served_id)
            deduped_ids.append(served_id)

    if len(deduped_ids) == 1 and (os.path.isabs(text) or os.sep in text):
        return deduped_ids[0]

    return text


def normalize_optional_path(value: str, default: str) -> str:
    path = (value or default).strip()
    if not path.startswith("/"):
        path = f"/{path}"
    return path


def mask_secret(value: str) -> str:
    if not value:
        return ""
    return KB_MASK


def redact_provider(provider: Dict[str, Any]) -> Dict[str, Any]:
    masked = deepcopy(provider)
    api_key = masked.get("api_key", "")
    masked["has_api_key"] = bool(api_key)
    masked["api_key"] = mask_secret(api_key)
    return masked


def normalize_model_provider_config(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    incoming = payload if isinstance(payload, dict) else {}
    merged = deep_merge_dict(DEFAULT_MODEL_PROVIDER_CONFIG, incoming)
    merged["providerType"] = (merged.get("providerType") or DEFAULT_PROVIDER_TYPE).strip() or DEFAULT_PROVIDER_TYPE
    merged["baseUrl"] = normalize_base_url(merged.get("baseUrl") or API_BASE)
    merged["headers"] = _normalize_provider_headers(merged.get("headers") or {})
    raw_model = _upgrade_legacy_default_local_mlx_model_name((merged.get("model") or MODEL_PATH).strip() or MODEL_PATH, merged["baseUrl"])
    resolved_model = _resolve_local_mlx_model_name(raw_model, merged["baseUrl"])
    merged["model"] = _resolve_local_served_model_name(resolved_model, merged["baseUrl"], merged["headers"])
    merged_api_key = (merged.get("apiKey") or "").strip()
    if not merged_api_key and DEFAULT_PROVIDER_API_KEY:
        try:
            if normalize_base_url(merged["baseUrl"]) == normalize_base_url(API_BASE):
                merged_api_key = DEFAULT_PROVIDER_API_KEY
        except Exception:
            pass
    merged["apiKey"] = merged_api_key
    return merged


def build_model_provider_headers(config: Dict[str, Any]) -> Dict[str, str]:
    headers = {**(config.get("headers") or {})}
    api_key = config.get("apiKey", "")
    has_auth_header = any(key.lower() in {"authorization", "x-api-key", "api-key"} for key in headers)
    if api_key and not has_auth_header:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def get_runtime_llm(model_provider: Optional[Dict[str, Any]] = None) -> Tuple[openai.OpenAI, str, Dict[str, Any]]:
    normalized = normalize_model_provider_config(model_provider)
    extra_headers = {
        key: value
        for key, value in (normalized.get("headers") or {}).items()
        if key.lower() != "authorization"
    }
    runtime_client = openai.OpenAI(
        base_url=normalized["baseUrl"],
        api_key=normalized.get("apiKey") or "dummy",
        default_headers=extra_headers or None,
        timeout=_build_llm_client_timeout(),
    )
    return runtime_client, normalized["model"], normalized


def _build_llm_client_timeout():
    """构造 LLM 客户端超时配置。

    连接建立 10 秒、单次读 120 秒、写 60 秒、连接池 10 秒。
    read=120 秒与前端「120 秒无反馈判定卡住」保持一致，避免模型无响应时
    create() 阻塞至 SDK 默认 600 秒，使卡住的请求能被及时中断并触发重试。
    """
    try:
        return openai.Timeout(connect=10.0, read=120.0, write=60.0, pool=10.0)
    except Exception:
        # 旧版 openai SDK 不支持 Timeout 对象时，回退为统一的秒数
        return 120.0


def _provider_supports_vllm_controls(provider_cfg: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(provider_cfg, dict):
        return False
    provider_type = str(provider_cfg.get("providerType") or "").strip().lower()
    if provider_type in {"deepanalyze", "vllm"}:
        return True
    base_url = str(provider_cfg.get("baseUrl") or "").strip().lower()
    return "localhost:8000" in base_url or "127.0.0.1:8000" in base_url


def _build_streaming_answer_error(message: str) -> str:
    safe_message = (str(message or "未知错误").strip() or "未知错误")[:1000]
    return (
        "<Answer>\n"
        "模型服务调用失败，当前分析已中止。\n"
        f"错误详情：{safe_message}\n"
        "建议：\n"
        "1. 检查模型服务是否正常（例如本地模型服务端口 8000）。\n"
        "2. 若使用第三方模型，请检查 baseUrl、模型名与 API Key。\n"
        "3. 修复后重新发送同一问题继续分析。\n"
        "</Answer>\n"
    )


def _build_missing_conclusion_answer(reason: str, analysis_language: str = "zh-CN") -> str:
    safe_reason = (str(reason or "分析过程未能产出完整结论").strip() or "分析过程未能产出完整结论")[:1200]
    if normalize_analysis_language(analysis_language) == "en":
        return (
            "<Answer>\n"
            "A complete analytical conclusion is not yet supportable under the current execution state and available evidence.\n"
            f"Current status note: {safe_reason}\n"
            "Recommended next actions:\n"
            "1. Narrow the analytical objective and key validation scope.\n"
            "2. Verify provider availability, data-source connectivity, and query feasibility.\n"
            "3. Resume the task after the blocking condition is cleared and the evidence chain is supplemented.\n"
            "</Answer>\n"
        )

    return (
        "<Answer>\n"
        "根据当前执行状态与已取得材料，现阶段尚不具备形成完整分析结论的条件。\n"
        f"情况说明：{safe_reason}\n"
        "建议后续按以下方向继续推进：\n"
        "1. 进一步聚焦分析对象、关键指标、时间范围与核查口径。\n"
        "2. 核验模型服务、数据源连接状态及查询条件是否满足执行要求。\n"
        "3. 补齐关键证据材料后，再行发起针对性复核分析。\n"
        "</Answer>\n"
    )


def _extract_llm_error_status(exc: Exception) -> Optional[int]:
    for attr in ("status_code", "status", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    msg = str(exc)
    match = re.search(r"\b(429|500|502|503|504)\b", msg)
    if match:
        return int(match.group(1))
    return None


def _is_retryable_llm_exception(exc: Exception) -> bool:
    known_retryable_types = tuple(
        exc_type
        for exc_type in (
            getattr(openai, "APIConnectionError", None),
            getattr(openai, "APITimeoutError", None),
            getattr(openai, "RateLimitError", None),
            getattr(openai, "InternalServerError", None),
        )
        if exc_type is not None
    )
    if known_retryable_types and isinstance(exc, known_retryable_types):
        return True
    status_code = _extract_llm_error_status(exc)
    if status_code in LLM_RETRYABLE_STATUS_CODES:
        return True
    msg = str(exc).lower()
    return any(
        key in msg
        for key in (
            "timed out",
            "timeout",
            "temporarily",
            "overload",
            "connection",
            "service unavailable",
            "bad gateway",
        )
    )


def _should_drop_llm_request_option(exc: Exception, option_name: str) -> bool:
    status_code = _extract_llm_error_status(exc)
    if status_code not in {400, 422}:
        return False
    option = str(option_name or "").strip().lower()
    msg = str(exc or "").lower()
    if option and option in msg:
        return True
    if option == "stream_options" and "include_usage" in msg:
        return True
    unsupported_markers = (
        "unsupported parameter",
        "unknown parameter",
        "unrecognized parameter",
        "extra fields not permitted",
        "unexpected keyword",
        "not support",
        "not supported",
    )
    return any(marker in msg for marker in unsupported_markers)


def _create_chat_completion_with_retry(
    llm_client: openai.OpenAI,
    request_kwargs: Dict[str, Any],
    cancel_event: Optional[threading.Event] = None,
):
    active_kwargs = dict(request_kwargs)
    dropped_extra_body = False
    dropped_response_format = False
    dropped_stream_options = False
    for attempt in range(1, LLM_RETRY_MAX_ATTEMPTS + 1):
        if cancel_event is not None and cancel_event.is_set():
            raise TimeoutError("LLM request was cancelled before stream creation completed")
        try:
            return llm_client.chat.completions.create(**active_kwargs)
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise TimeoutError("LLM request was cancelled before stream creation completed") from exc
            if (
                "extra_body" in active_kwargs
                and not dropped_extra_body
                and _should_drop_llm_request_option(exc, "extra_body")
            ):
                active_kwargs = dict(active_kwargs)
                active_kwargs.pop("extra_body", None)
                dropped_extra_body = True
                print("[LLM] Request failed with extra_body, retrying without provider-specific controls")
                continue

            if (
                "response_format" in active_kwargs
                and not dropped_response_format
                and _should_drop_llm_request_option(exc, "response_format")
            ):
                active_kwargs = dict(active_kwargs)
                active_kwargs.pop("response_format", None)
                dropped_response_format = True
                print("[LLM] Request failed with response_format, retrying without structured output controls")
                continue

            if (
                "stream_options" in active_kwargs
                and not dropped_stream_options
                and _should_drop_llm_request_option(exc, "stream_options")
            ):
                active_kwargs = dict(active_kwargs)
                active_kwargs.pop("stream_options", None)
                dropped_stream_options = True
                print("[LLM] Request failed with stream_options, retrying without token usage reporting")
                continue

            if attempt >= LLM_RETRY_MAX_ATTEMPTS or not _is_retryable_llm_exception(exc):
                raise

            delay = LLM_RETRY_BACKOFF_SECONDS[min(attempt - 1, len(LLM_RETRY_BACKOFF_SECONDS) - 1)]
            status_code = _extract_llm_error_status(exc)
            print(f"[LLM] Transient error (status={status_code}) on attempt {attempt}, retrying in {delay:.1f}s")
            if cancel_event is not None and cancel_event.wait(delay):
                raise TimeoutError("LLM request was cancelled before retry") from exc
            if cancel_event is None:
                time_module.sleep(delay)

    raise RuntimeError("LLM request failed after retries")


def _close_llm_response(response: Any) -> None:
    close_stream = getattr(response, "close", None)
    if callable(close_stream):
        try:
            close_stream()
        except Exception:
            pass


def _create_llm_stream_with_progress_events(
    operation,
    interval: float = 5.0,
    max_wait_seconds: int = LLM_STREAM_CONNECT_HEARTBEAT_MAX_SECONDS,
    on_abandon=None,
):
    events: "queue.Queue[Tuple[str, Any]]" = queue.Queue(maxsize=1)
    abandoned = threading.Event()
    ownership_lock = threading.Lock()
    result_delivered = False

    def _run() -> None:
        try:
            result = operation(abandoned)
        except Exception as exc:
            with ownership_lock:
                if not abandoned.is_set():
                    events.put(("error", exc))
            return
        with ownership_lock:
            if abandoned.is_set():
                _close_llm_response(result)
                return
            events.put(("result", result))

    threading.Thread(target=_run, daemon=True, name="analysis-llm-stream-create").start()
    started = time_module.monotonic()
    try:
        while True:
            try:
                kind, value = events.get(timeout=interval)
            except queue.Empty:
                elapsed = int(time_module.monotonic() - started)
                if elapsed >= max_wait_seconds:
                    raise TimeoutError(
                        f"LLM stream connection was not established within {max_wait_seconds} seconds"
                    )
                yield ("progress", elapsed)
                continue
            if kind == "error":
                raise value
            result_delivered = True
            yield (kind, value)
            return
    finally:
        if not result_delivered:
            with ownership_lock:
                abandoned.set()
                if callable(on_abandon):
                    try:
                        on_abandon()
                    except Exception:
                        pass
                while True:
                    try:
                        queued_kind, queued_value = events.get_nowait()
                    except queue.Empty:
                        break
                    if queued_kind == "result":
                        _close_llm_response(queued_value)


def _summarize_execution_output_for_prompt(execution_output: str) -> str:
    text = str(execution_output or "").strip()
    if not text:
        return "(no execution output)"

    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if len(lines) > 180:
        lines = lines[:130] + ["...(中间输出已省略)..."] + lines[-35:]
    condensed = "\n".join(lines)
    if len(condensed) <= EXECUTE_CONTEXT_MAX_CHARS:
        return condensed

    head_len = max(2000, EXECUTE_CONTEXT_MAX_CHARS // 2)
    tail_len = max(1200, EXECUTE_CONTEXT_MAX_CHARS - head_len)
    return (
        condensed[:head_len]
        + "\n...(执行输出已截断)...\n"
        + condensed[-tail_len:]
    )


def _normalize_messages_for_llm_request(messages: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    normalized: List[Dict[str, str]] = []
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "user").strip().lower()
        content_obj = item.get("content", "")
        if isinstance(content_obj, str):
            content = content_obj
        else:
            content = json.dumps(content_obj, ensure_ascii=False)

        if role == "execute":
            execution_summary = _summarize_execution_output_for_prompt(content)
            normalized.append(
                {
                    "role": "user",
                    "content": (
                        "上一轮代码执行结果如下，请继续推进分析并给出下一步动作：\n"
                        "<Execute>\n"
                        "```text\n"
                        f"{execution_summary}\n"
                        "```\n"
                        "</Execute>"
                    ),
                }
            )
            continue

        if role not in {"system", "user", "assistant"}:
            role = "user"

        normalized.append(
            {
                "role": role,
                "content": content,
            }
        )

    return normalized


def _has_user_task_selection(messages: List[Dict[str, Any]]) -> bool:
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role != "user":
            continue
        content = str(item.get("content") or "")
        lowered = content.lower()
        for marker in INTERACTIVE_TASK_SELECTION_MARKERS:
            if marker.lower() in lowered:
                return True
    return False


def _is_interactive_task_selection_message(content: Any) -> bool:
    lowered = str(content or "").lower()
    return any(marker.lower() in lowered for marker in INTERACTIVE_TASK_SELECTION_MARKERS)


def _runtime_user_message_fragment(content: Any) -> str:
    text = str(content or "").strip()
    instruction_match = re.search(r"#\s*Instruction\s*(.*?)(?:\n\s*#\s*Data\b|\Z)", text, re.IGNORECASE | re.DOTALL)
    if instruction_match:
        text = instruction_match.group(1).strip()
    text = re.split(
        r"\n\s*(?:本轮已选择数据库数据源|用户已选择以下数据源|【风调雨顺\s*-\s*过程指导/Side Task】)\b",
        text,
        maxsplit=1,
    )[0].strip()
    return text


def _is_analysis_resume_instruction(text: str) -> bool:
    return text in {"继续", "请继续", "好的", "确认", "开始", "执行", "继续分析", "按此执行"} or text.startswith(
        ("（系统自动续传）", "(系统自动续传)", "[Automatic resume]", "(Automatic resume)")
    )


def _build_task_execution_protocol(analysis_mode, messages) -> str:
    if str(analysis_mode).lower() != "interactive":
        return '当前为自动分析：先输出合法TaskTree登记任务及每个叶任务的独立验收条件，随后自动继续；不要等待用户选择。按账本执行查询、分析、图表和报告，经逐项验收后输出<Answer>。'
    if _has_user_task_selection(messages):
        return (
            '当前交互任务已确认，已进入执行阶段。以用户原始目标和已确认任务的条件、顺序与层级为准。'
            '不要再次输出TaskTree，不要重新规划整棵树或等待确认。每轮聚焦一个尚未完成的验证步骤，'
            '先简要说明下一步，再执行SQL或代码；复用已验证产物，失败步骤才重试，持续推进至<Answer>及报告交付。'
            '已连接数据库时，首次取数必须用只读<Code>```sql代码块，得到受限数据集后再用Python/R；不要用Python连接数据库绕过SQL优先执行。'
            '必要延伸标注[衍生任务]，无法完成的要求须在报告中说明。'
        )
    return (
        '当前交互模式尚未选择任务，只输出 <TaskTree>{"tasks":[{"id":"1","name":"任务名","description":"说明"}]}</TaskTree>。'
        '标签内必须是合法JSON；禁止Markdown列表或代码。等待用户确认后再执行分析。'
    )


def _effective_user_query_for_context(messages: List[Dict[str, Any]]) -> str:
    latest_goal = ""
    latest_selection = ""
    for item in reversed(messages or []):
        if not isinstance(item, dict):
            continue
        if str(item.get("role") or "").strip().lower() != "user":
            continue
        fragment = _runtime_user_message_fragment(item.get("content"))
        if not fragment:
            continue
        if _is_interactive_task_selection_message(fragment):
            if not latest_selection:
                latest_selection = fragment
            continue
        if _is_analysis_resume_instruction(fragment):
            continue
        latest_goal = fragment
        break

    if latest_goal and latest_selection:
        return f"{latest_goal}\n\n{latest_selection}"
    return latest_goal or latest_selection


def _build_initial_analysis_startup_block(analysis_mode: str, analysis_language: str = "zh-CN") -> str:
    if str(analysis_mode or "").strip().lower() != "interactive":
        return ""
    if normalize_analysis_language(analysis_language) == "en":
        return (
            "<Analyze>\n"
            "Interactive analysis has started. I am preparing the confirmed task list, data context, and model request; progress will continue streaming here.\n"
            "</Analyze>\n"
        )
    return (
        "<Analyze>\n"
        "交互式分析已启动，正在准备用户确认的任务清单、数据上下文和模型请求；后续进展会持续显示在这里。\n"
        "</Analyze>\n"
    )


MODEL_DISCOVERY_RETRY_BACKOFF_SECONDS = (0.4, 1.0, 2.0)
MODEL_DISCOVERY_RETRYABLE_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}


def _is_retryable_model_request_error(error: Exception) -> bool:
    if isinstance(
        error,
        (
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.ConnectError,
            httpx.ReadError,
            httpx.RemoteProtocolError,
        ),
    ):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        return bool(error.response is not None and error.response.status_code in MODEL_DISCOVERY_RETRYABLE_STATUS_CODES)
    lowered = str(error).lower()
    return any(
        marker in lowered
        for marker in (
            "unexpected eof",
            "connection reset",
            "temporarily",
            "overload",
            "service unavailable",
        )
    )


def _request_model_provider_json(
    config: Dict[str, Any],
    endpoint: str,
    *,
    method: str = "GET",
    json_body: Optional[Dict[str, Any]] = None,
    timeout: float = 20.0,
) -> Any:
    request_headers = dict(build_model_provider_headers(config))
    if json_body is not None:
        request_headers["Content-Type"] = "application/json"

    url = f"{config['baseUrl']}{endpoint}"
    last_error: Optional[Exception] = None

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for attempt in range(1, len(MODEL_DISCOVERY_RETRY_BACKOFF_SECONDS) + 2):
            try:
                response = client.request(method, url, headers=request_headers, json=json_body)
                response.raise_for_status()
                return response.json()
            except Exception as error:
                last_error = error
                if attempt > len(MODEL_DISCOVERY_RETRY_BACKOFF_SECONDS) or not _is_retryable_model_request_error(error):
                    raise
                delay = MODEL_DISCOVERY_RETRY_BACKOFF_SECONDS[attempt - 1]
                print(f"[MODEL] transient discovery error on attempt {attempt}, retrying in {delay:.1f}s: {error}")
                time_module.sleep(delay)

    raise last_error or RuntimeError("model provider request failed")


def fetch_model_names(model_provider: Optional[Dict[str, Any]] = None) -> List[str]:
    config = normalize_model_provider_config(model_provider)
    payload = _request_model_provider_json(config, "/models")
    models: List[str] = []
    if isinstance(payload, dict):
        data = payload.get("data", [])
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    model_name = (item.get("id") or item.get("name") or "").strip()
                    if model_name:
                        models.append(model_name)
    configured_model = (config.get("model") or "").strip()
    if configured_model and configured_model in models:
        models.remove(configured_model)
        models.insert(0, configured_model)
    deduped: List[str] = []
    seen = set()
    for model_name in models:
        if model_name not in seen:
            seen.add(model_name)
            deduped.append(model_name)
    return deduped


def normalize_optional_base_url(value: Any, *, dify: bool = False) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    return normalize_dify_base_url(raw) if dify else normalize_base_url(raw)


def normalize_connector_path(value: Any, default: str = "") -> str:
    raw = str(value or "").strip()
    if not raw and not default:
        return ""
    fallback = default or "/"
    return normalize_optional_path(raw or fallback, fallback)


def normalize_optional_port_text(value: Any) -> str:
    return str(value or "").strip()


def redact_connector(connector: Dict[str, Any]) -> Dict[str, Any]:
    masked = deepcopy(connector)
    api_key = str(masked.get("api_key") or "")
    password = str(masked.get("password") or "")
    masked["has_api_key"] = bool(api_key)
    masked["api_key"] = mask_secret(api_key)
    masked["has_password"] = bool(password)
    masked["password"] = mask_secret(password)
    return masked


def _legacy_provider_from_connector(connector: Dict[str, Any]) -> Dict[str, Any]:
    connector_type = str(connector.get("type") or connector.get("id") or "").strip().lower()
    if connector_type == "onyx":
        return {
            "enabled": bool(connector.get("enabled")),
            "base_url": str(connector.get("base_url") or ""),
            "api_key": str(connector.get("api_key") or ""),
            "search_path": str(connector.get("search_path") or "/api/chat/search"),
        }
    if connector_type == "dify":
        return {
            "enabled": bool(connector.get("enabled")),
            "base_url": str(connector.get("base_url") or ""),
            "api_key": str(connector.get("api_key") or ""),
            "resource_mode": str(connector.get("resource_mode") or "auto"),
            "workflow_id": str(connector.get("workflow_id") or ""),
            "dataset_id": str(connector.get("dataset_id") or ""),
        }
    return {}


def _normalize_kb_connector(raw: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    incoming = raw if isinstance(raw, dict) else {}
    connector_type = str(
        incoming.get("type")
        or incoming.get("id")
        or (existing or {}).get("type")
        or (existing or {}).get("id")
        or ""
    ).strip().lower()
    if connector_type not in KB_CONNECTOR_TEMPLATES:
        raise ValueError(f"Unsupported knowledge connector type: {connector_type or 'unknown'}")

    base = _build_default_kb_connector(connector_type)
    if isinstance(existing, dict):
        base = deep_merge_dict(base, existing)
    merged = deep_merge_dict(base, incoming)

    merged["id"] = connector_type
    merged["type"] = connector_type
    merged["label"] = str(merged.get("label") or base.get("label") or connector_type).strip() or str(base.get("label") or connector_type)
    merged["description"] = str(merged.get("description") or base.get("description") or "").strip()
    merged["category"] = str(merged.get("category") or base.get("category") or "search").strip() or "search"
    merged["enabled"] = bool(merged.get("enabled"))
    merged["base_url"] = normalize_optional_base_url(merged.get("base_url", ""), dify=connector_type == "dify")
    merged["api_key"] = str(merged.get("api_key") or "").strip()
    merged["search_path"] = normalize_connector_path(merged.get("search_path"), str(base.get("search_path") or ""))
    merged["health_path"] = normalize_connector_path(merged.get("health_path"), str(base.get("health_path") or ""))
    merged["query_path"] = normalize_connector_path(merged.get("query_path"), str(base.get("query_path") or ""))
    merged["workflow_id"] = str(merged.get("workflow_id") or "").strip()
    merged["dataset_id"] = str(merged.get("dataset_id") or "").strip()
    resource_mode = str(merged.get("resource_mode") or base.get("resource_mode") or "auto").strip().lower()
    if resource_mode not in {"auto", "workflow", "dataset"}:
        resource_mode = "auto"
    merged["resource_mode"] = resource_mode
    merged["host"] = str(merged.get("host") or "").strip()
    merged["port"] = normalize_optional_port_text(merged.get("port"))
    merged["database"] = str(merged.get("database") or "").strip()
    merged["username"] = str(merged.get("username") or "").strip()
    merged["password"] = str(merged.get("password") or "").strip()
    merged["collection_name"] = str(merged.get("collection_name") or "").strip()
    merged["index_name"] = str(merged.get("index_name") or "").strip()
    transport = str(merged.get("transport") or base.get("transport") or "http").strip().lower()
    if transport not in {"http", "sse", "stdio"}:
        transport = "http"
    merged["transport"] = transport
    merged["notes"] = str(merged.get("notes") or "").strip()
    return merged


def _synchronize_kb_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    normalized = deepcopy(settings if isinstance(settings, dict) else {})
    connector_map = {connector_id: _build_default_kb_connector(connector_id) for connector_id in KB_CONNECTOR_ORDER}

    raw_connectors = normalized.get("connectors") if isinstance(normalized.get("connectors"), list) else []
    for raw_connector in raw_connectors:
        if not isinstance(raw_connector, dict):
            continue
        connector_id = str(raw_connector.get("id") or raw_connector.get("type") or "").strip().lower()
        if connector_id not in connector_map:
            continue
        connector_map[connector_id] = _normalize_kb_connector(raw_connector, connector_map[connector_id])

    if isinstance(normalized.get("onyx"), dict):
        connector_map["onyx"] = _normalize_kb_connector(
            {**normalized["onyx"], "id": "onyx", "type": "onyx"},
            connector_map["onyx"],
        )
    if isinstance(normalized.get("dify"), dict):
        connector_map["dify"] = _normalize_kb_connector(
            {**normalized["dify"], "id": "dify", "type": "dify"},
            connector_map["dify"],
        )

    normalized["connectors"] = [connector_map[connector_id] for connector_id in KB_CONNECTOR_ORDER]
    normalized["onyx"] = _legacy_provider_from_connector(connector_map["onyx"])
    normalized["dify"] = _legacy_provider_from_connector(connector_map["dify"])

    test_status = normalized.get("test_status") if isinstance(normalized.get("test_status"), dict) else {}
    for connector_id in KB_CONNECTOR_ORDER:
        entry = test_status.get(connector_id) if isinstance(test_status.get(connector_id), dict) else {}
        test_status[connector_id] = {
            "status": str(entry.get("status") or "never_tested"),
            "message": str(entry.get("message") or "尚未测试"),
            "tested_at": entry.get("tested_at"),
        }
    normalized["test_status"] = test_status
    return normalized


def _get_kb_connector(settings: Dict[str, Any], connector_id: str) -> Dict[str, Any]:
    if connector_id == "onyx" and isinstance(settings.get("onyx"), dict):
        return _normalize_kb_connector({**settings.get("onyx", {}), "id": "onyx", "type": "onyx"})
    if connector_id == "dify" and isinstance(settings.get("dify"), dict):
        return _normalize_kb_connector({**settings.get("dify", {}), "id": "dify", "type": "dify"})
    for connector in settings.get("connectors", []):
        if isinstance(connector, dict) and str(connector.get("id") or connector.get("type") or "").strip().lower() == connector_id:
            return _normalize_kb_connector(connector)
    raise ValueError(f"Unsupported provider: {connector_id}")


def build_kb_settings_response(settings: Dict[str, Any]) -> Dict[str, Any]:
    response = _synchronize_kb_settings(settings)
    response["onyx"] = redact_provider(response.get("onyx", {}))
    response["dify"] = redact_provider(response.get("dify", {}))
    response["connectors"] = [redact_connector(item) for item in response.get("connectors", []) if isinstance(item, dict)]
    return response


def load_kb_settings(raw: bool = False) -> Dict[str, Any]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT settings_json FROM knowledge_provider_settings WHERE id = 1")
        row = cursor.fetchone()
    finally:
        conn.close()
    if row and row["settings_json"]:
        try:
            stored = json.loads(row["settings_json"])
        except json.JSONDecodeError:
            stored = {}
    else:
        stored = {}
    merged = _synchronize_kb_settings(deep_merge_dict(KB_DEFAULT_SETTINGS, stored))
    return merged if raw else build_kb_settings_response(merged)


def _load_effective_user_kb_settings(username: str, raw: bool = False) -> Dict[str, Any]:
    base_settings = load_kb_settings(raw=True)
    user_settings = _load_user_config(username, "knowledge_settings.json", {})
    if isinstance(user_settings, dict) and user_settings:
        merged = normalize_kb_settings_input(user_settings, base_settings)
    else:
        merged = base_settings
    return merged if raw else build_kb_settings_response(merged)


def save_kb_settings(settings: Dict[str, Any]) -> None:
    normalized_settings = _synchronize_kb_settings(settings)
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE knowledge_provider_settings SET settings_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = 1",
            (json.dumps(normalized_settings, ensure_ascii=False),),
        )
        conn.commit()
    finally:
        conn.close()


def merge_provider_input(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(existing)
    for key, value in incoming.items():
        if key in {"api_key", "password"} and isinstance(value, str) and value == KB_MASK:
            continue
        merged[key] = value
    return merged


def normalize_kb_settings_input(payload: Dict[str, Any], existing: Dict[str, Any]) -> Dict[str, Any]:
    settings = deepcopy(existing)
    if "knowledge_base_enabled" in payload:
        settings["knowledge_base_enabled"] = bool(payload.get("knowledge_base_enabled"))
    if "providers_enabled" in payload:
        settings["providers_enabled"] = bool(payload.get("providers_enabled"))

    if isinstance(payload.get("internal_preferences"), dict):
        incoming_preferences = payload["internal_preferences"]
        prefs = settings.get("internal_preferences", {})
        if incoming_preferences.get("preferred_view") in {"html", "table"}:
            prefs["preferred_view"] = incoming_preferences["preferred_view"]
        if "show_hints" in incoming_preferences:
            prefs["show_hints"] = bool(incoming_preferences.get("show_hints"))
        if "auto_open_yutu_after_analysis" in incoming_preferences:
            prefs["auto_open_yutu_after_analysis"] = bool(incoming_preferences.get("auto_open_yutu_after_analysis"))
        settings["internal_preferences"] = prefs

    if isinstance(payload.get("onyx"), dict):
        onyx = merge_provider_input(settings.get("onyx", {}), payload["onyx"])
        onyx["enabled"] = bool(onyx.get("enabled"))
        onyx["base_url"] = normalize_base_url(onyx.get("base_url", ""))
        onyx["search_path"] = normalize_optional_path(onyx.get("search_path", ""), "/api/chat/search")
        onyx["api_key"] = (onyx.get("api_key") or "").strip()
        settings["onyx"] = onyx

    if isinstance(payload.get("dify"), dict):
        dify = merge_provider_input(settings.get("dify", {}), payload["dify"])
        dify["enabled"] = bool(dify.get("enabled"))
        dify["base_url"] = normalize_dify_base_url(dify.get("base_url", ""))
        dify["api_key"] = (dify.get("api_key") or "").strip()
        resource_mode = str(dify.get("resource_mode") or "auto").strip().lower()
        if resource_mode not in {"auto", "workflow", "dataset"}:
            resource_mode = "auto"
        dify["resource_mode"] = resource_mode
        dify["workflow_id"] = (dify.get("workflow_id") or "").strip()
        dify["dataset_id"] = (dify.get("dataset_id") or "").strip()
        settings["dify"] = dify

    if isinstance(payload.get("connectors"), list):
        existing_connectors = {
            str(item.get("id") or item.get("type") or "").strip().lower(): item
            for item in settings.get("connectors", [])
            if isinstance(item, dict)
        }
        merged_connectors = []
        for connector in payload["connectors"]:
            if not isinstance(connector, dict):
                continue
            connector_id = str(connector.get("id") or connector.get("type") or "").strip().lower()
            if connector_id not in KB_CONNECTOR_TEMPLATES:
                continue
            base_connector = existing_connectors.get(connector_id, _build_default_kb_connector(connector_id))
            merged_connectors.append(merge_provider_input(base_connector, connector))
        settings["connectors"] = merged_connectors

    return _synchronize_kb_settings(settings)


def normalize_http_error(error: Exception) -> str:
    if isinstance(error, httpx.ConnectTimeout) or isinstance(error, httpx.ReadTimeout):
        return "连接超时，请检查服务是否启动或地址是否可达"
    if isinstance(error, httpx.ConnectError):
        return "连接被拒绝，请确认本地 Docker 服务已启动且端口映射正确"
    if isinstance(error, (httpx.ReadError, httpx.RemoteProtocolError)):
        return "TLS 连接被上游提前关闭，请稍后重试；若持续发生，请检查 base_url 是否为真实 OpenAI 兼容接口"
    if isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code
        if status_code in {401, 403}:
            return f"鉴权失败（HTTP {status_code}），请检查 API Key"
        if status_code == 404:
            return "接口路径不存在，请检查 base_url、检索路径、workflow_id 或 dataset_id"
        if status_code == 429:
            return "服务当前限流，请稍后重试"
        if status_code in {502, 503, 504}:
            return f"服务暂时不可用（HTTP {status_code}），请稍后重试"
        return f"服务返回异常状态（HTTP {status_code}）"
    lowered = str(error).lower()
    if "unexpected eof" in lowered:
        return "TLS 连接被上游提前关闭，请稍后重试；若持续发生，请检查 base_url 是否为真实 OpenAI 兼容接口"
    if "overloaded" in lowered or "service unavailable" in lowered:
        return "模型服务当前过载，请稍后重试"
    return str(error)


def _build_kb_discovery_option(value: Any, label: Optional[str] = None, description: str = "") -> Dict[str, str]:
    normalized_value = str(value or "").strip()
    return {
        "value": normalized_value,
        "label": str(label or normalized_value).strip() or normalized_value,
        "description": str(description or "").strip(),
    }


def _build_kb_discovery_field(
    label: str,
    options: List[Dict[str, str]],
    *,
    placeholder: str = "",
    allow_manual_input: bool = True,
) -> Dict[str, Any]:
    deduped: List[Dict[str, str]] = []
    seen = set()
    for option in options:
        value = str(option.get("value") or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        deduped.append(
            {
                "value": value,
                "label": str(option.get("label") or value).strip() or value,
                "description": str(option.get("description") or "").strip(),
            }
        )
    return {
        "label": label,
        "options": deduped,
        "placeholder": placeholder,
        "allow_manual_input": bool(allow_manual_input),
    }


def _kb_connector_sqlalchemy_config(connector: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "host": str(connector.get("host") or "").strip(),
        "port": str(connector.get("port") or "").strip(),
        "user": str(connector.get("username") or "").strip(),
        "password": str(connector.get("password") or ""),
        "database": str(connector.get("database") or "").strip(),
    }


def _trim_runtime_fragment(text: Any, max_len: int = 220) -> str:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    if not normalized:
        return ""
    if len(normalized) > max_len:
        return normalized[: max_len - 1].rstrip() + "…"
    return normalized


def _extract_runtime_text_fragments(payload: Any, max_items: int = 6) -> List[str]:
    fragments: List[str] = []
    seen = set()
    preferred_keys = [
        "content",
        "text",
        "snippet",
        "answer",
        "summary",
        "paragraph",
        "segment",
        "chunk",
        "excerpt",
        "message",
        "output",
        "outputs",
        "title",
        "name",
        "description",
    ]
    blocked_keys = {
        "id",
        "ids",
        "uuid",
        "url",
        "path",
        "created_at",
        "updated_at",
        "score",
        "index",
    }
    text_key_tokens = {
        "content",
        "text",
        "snippet",
        "answer",
        "summary",
        "paragraph",
        "segment",
        "chunk",
        "excerpt",
        "message",
        "output",
        "title",
        "name",
        "description",
    }

    def _append(candidate: Any, parent_key: str = "") -> None:
        if len(fragments) >= max_items:
            return
        key_lower = parent_key.lower()
        normalized = _trim_runtime_fragment(candidate, max_len=260)
        if not normalized:
            return
        if key_lower in blocked_keys and len(normalized) < 80:
            return
        if key_lower and not any(token in key_lower for token in text_key_tokens) and len(normalized) < 60:
            return
        fingerprint = normalized.lower()
        if fingerprint in seen:
            return
        seen.add(fingerprint)
        fragments.append(normalized)

    def _walk(value: Any, parent_key: str = "") -> None:
        if len(fragments) >= max_items:
            return
        if isinstance(value, str):
            _append(value, parent_key)
            return
        if isinstance(value, dict):
            for key in preferred_keys:
                if key in value:
                    _walk(value.get(key), key)
            for key, nested in value.items():
                if key in preferred_keys:
                    continue
                if isinstance(nested, (dict, list)):
                    _walk(nested, key)
                elif isinstance(nested, str) and len(nested.strip()) >= 100:
                    _append(nested, key)
            return
        if isinstance(value, list):
            for item in value:
                _walk(item, parent_key)

    _walk(payload)
    return fragments[:max_items]


def _http_request_json_with_variants(
    base_url: str,
    paths: List[str],
    api_key: str,
    *,
    payload_variants: Optional[List[Dict[str, Any]]] = None,
    methods: Optional[List[str]] = None,
    timeout: float = 10.0,
) -> Any:
    normalized_paths = [normalize_connector_path(path) for path in paths if str(path or "").strip()]
    if not normalized_paths:
        raise ValueError("缺少可用的接口路径")

    header_variants = _build_auth_header_variants(api_key)
    payloads = payload_variants or [{}]
    request_methods = methods or ["GET"]
    last_error: Optional[Exception] = None

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for path in normalized_paths:
            url = f"{base_url}{path}" if path != "/" else f"{base_url}/"
            for method in request_methods:
                normalized_method = method.upper()
                effective_payloads = payloads if normalized_method != "GET" else [None]
                for headers in header_variants:
                    for payload in effective_payloads:
                        request_headers = dict(headers)
                        if normalized_method != "GET":
                            request_headers["Content-Type"] = "application/json"
                        try:
                            response = client.request(
                                normalized_method,
                                url,
                                headers=request_headers,
                                json=payload if normalized_method != "GET" else None,
                            )
                            if response.status_code in {401, 403}:
                                response.raise_for_status()
                            if response.status_code in {404, 405, 422}:
                                last_error = httpx.HTTPStatusError(
                                    "knowledge connector request rejected",
                                    request=response.request,
                                    response=response,
                                )
                                continue
                            response.raise_for_status()
                            try:
                                return response.json()
                            except ValueError:
                                return {"text": response.text}
                        except Exception as error:
                            last_error = error
        if last_error:
            raise last_error
    raise ValueError("连接器请求失败")


def _discover_dify_connector_resources(connector: Dict[str, Any]) -> Dict[str, Any]:
    base_url = normalize_dify_base_url(connector.get("base_url", ""))
    api_key = str(connector.get("api_key") or "").strip()
    resource_mode = str(connector.get("resource_mode") or "auto").strip().lower() or "auto"
    if not api_key:
        raise ValueError("Dify API Key 不能为空")
    if resource_mode == "auto":
        resource_mode = "dataset" if _is_dify_dataset_token(api_key) else "workflow"
    if resource_mode != "dataset":
        return {
            "provider": "dify",
            "fields": {},
            "message": "当前 Dify 配置为 Workflow 模式。普通 app/workflow token 不提供标准的 workflow 列表枚举接口，因此无法像 dataset 一样自动下拉。",
        }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }
    with httpx.Client(timeout=10.0, follow_redirects=True) as client:
        response = client.get(f"{base_url}/v1/datasets", headers=headers)
        response.raise_for_status()
        payload = response.json()
    dataset_rows = payload.get("data", []) if isinstance(payload, dict) else []
    options = []
    for row in dataset_rows:
        if not isinstance(row, dict):
            continue
        dataset_id = str(row.get("id") or "").strip()
        if not dataset_id:
            continue
        dataset_name = str(row.get("name") or "").strip() or dataset_id
        description = []
        if row.get("permission"):
            description.append(str(row.get("permission")))
        if row.get("document_count") not in (None, ""):
            description.append(f"文档 {row.get('document_count')}")
        if row.get("word_count") not in (None, ""):
            description.append(f"词数 {row.get('word_count')}")
        options.append(
            _build_kb_discovery_option(
                dataset_id,
                dataset_name,
                " | ".join(description),
            )
        )
    return {
        "provider": "dify",
        "fields": {
            "dataset_id": _build_kb_discovery_field(
                "Dataset ID",
                options,
                placeholder="测试通过后可下拉选择可访问的数据集",
            )
        },
        "message": f"已发现 {len(options)} 个 Dify 数据集" if options else "当前 token 下未发现可访问的数据集",
    }


def _discover_qdrant_connector_resources(connector: Dict[str, Any]) -> Dict[str, Any]:
    payload = _http_request_json_with_variants(
        normalize_base_url(connector.get("base_url", "")),
        [connector.get("query_path") or "/collections", "/collections"],
        str(connector.get("api_key") or "").strip(),
        methods=["GET"],
    )
    collections = []
    if isinstance(payload, dict):
        collections = payload.get("result", {}).get("collections", []) if isinstance(payload.get("result"), dict) else []
    options = []
    for item in collections if isinstance(collections, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if name:
            options.append(_build_kb_discovery_option(name))
    return {
        "provider": "qdrant",
        "fields": {
            "collection_name": _build_kb_discovery_field("Collection", options, placeholder="选择 Qdrant collection")
        },
        "message": f"已发现 {len(options)} 个 Qdrant collection" if options else "当前实例未返回任何 collection",
    }


def _discover_weaviate_connector_resources(connector: Dict[str, Any]) -> Dict[str, Any]:
    payload = _http_request_json_with_variants(
        normalize_base_url(connector.get("base_url", "")),
        ["/v1/schema", "/v1/meta"],
        str(connector.get("api_key") or "").strip(),
        methods=["GET"],
    )
    classes: List[Any] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("classes"), list):
            classes = payload.get("classes", [])
        elif isinstance(payload.get("schema"), dict) and isinstance(payload["schema"].get("classes"), list):
            classes = payload["schema"].get("classes", [])
    options = []
    for item in classes:
        if not isinstance(item, dict):
            continue
        class_name = str(item.get("class") or item.get("name") or "").strip()
        if class_name:
            options.append(_build_kb_discovery_option(class_name))
    return {
        "provider": "weaviate",
        "fields": {
            "collection_name": _build_kb_discovery_field("Class / Collection", options, placeholder="选择 Weaviate class")
        },
        "message": f"已发现 {len(options)} 个 Weaviate class" if options else "当前实例未返回任何 Weaviate class",
    }


def _discover_elasticsearch_connector_resources(connector: Dict[str, Any]) -> Dict[str, Any]:
    payload = _http_request_json_with_variants(
        normalize_base_url(connector.get("base_url", "")),
        ["/_cat/indices?format=json", "/_aliases"],
        str(connector.get("api_key") or "").strip(),
        methods=["GET"],
    )
    options = []
    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict):
                continue
            index_name = str(item.get("index") or "").strip()
            if index_name:
                options.append(_build_kb_discovery_option(index_name))
    elif isinstance(payload, dict):
        for key in payload.keys():
            normalized_key = str(key or "").strip()
            if normalized_key:
                options.append(_build_kb_discovery_option(normalized_key))
    return {
        "provider": "elasticsearch",
        "fields": {
            "index_name": _build_kb_discovery_field("Index", options, placeholder="选择 Elasticsearch index")
        },
        "message": f"已发现 {len(options)} 个 Elasticsearch index" if options else "当前实例未返回任何 index",
    }


def _discover_pgvector_connector_resources(connector: Dict[str, Any]) -> Dict[str, Any]:
    db_config = _kb_connector_sqlalchemy_config(connector)
    options_by_field: Dict[str, Any] = {}
    database_options = [_build_kb_discovery_option(name) for name in list_accessible_databases("postgresql", db_config)]
    if database_options:
        options_by_field["database"] = _build_kb_discovery_field(
            "Database",
            database_options,
            placeholder="选择 PostgreSQL 数据库",
        )

    table_options: List[Dict[str, str]] = []
    if db_config.get("database"):
        engine = build_db_engine("postgresql", db_config)
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    text(
                        """
                        SELECT table_schema, table_name
                        FROM information_schema.tables
                        WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                        ORDER BY table_schema, table_name
                        LIMIT 200
                        """
                    )
                )
                for row in rows:
                    schema_name = str(row[0] or "").strip()
                    table_name = str(row[1] or "").strip()
                    if not table_name:
                        continue
                    qualified_name = f"{schema_name}.{table_name}" if schema_name else table_name
                    table_options.append(_build_kb_discovery_option(qualified_name, qualified_name))
        finally:
            engine.dispose()
    if table_options:
        options_by_field["collection_name"] = _build_kb_discovery_field(
            "Table / Collection",
            table_options,
            placeholder="选择 pgvector 所在表",
        )

    return {
        "provider": "pgvector",
        "fields": options_by_field,
        "message": "已加载 pgvector 可选数据库/表" if options_by_field else "当前 pgvector 配置尚无法发现数据库或表，请先补全连接信息",
    }


def discover_kb_connector_resources(provider: str, settings: Dict[str, Any]) -> Dict[str, Any]:
    connector = _get_kb_connector(settings, provider)
    if provider == "dify":
        return _discover_dify_connector_resources(connector)
    if provider == "qdrant":
        return _discover_qdrant_connector_resources(connector)
    if provider == "weaviate":
        return _discover_weaviate_connector_resources(connector)
    if provider == "elasticsearch":
        return _discover_elasticsearch_connector_resources(connector)
    if provider == "pgvector":
        return _discover_pgvector_connector_resources(connector)
    return {
        "provider": provider,
        "fields": {},
        "message": "当前连接器暂无可稳定枚举的标准资源列表；保留手动填写。",
    }


def _query_dify_runtime_fragments(connector: Dict[str, Any], user_query: str) -> List[str]:
    base_url = normalize_dify_base_url(connector.get("base_url", ""))
    api_key = str(connector.get("api_key") or "").strip()
    resource_mode = str(connector.get("resource_mode") or "auto").strip().lower() or "auto"
    dataset_id = str(connector.get("dataset_id") or "").strip()
    if not api_key:
        return []
    if resource_mode == "auto":
        resource_mode = "dataset" if _is_dify_dataset_token(api_key) else "workflow"
    if resource_mode != "dataset":
        return []

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    with httpx.Client(timeout=8.0, follow_redirects=True) as client:
        if not dataset_id:
            dataset_id, _ = _discover_dify_dataset(base_url, headers, client)
        response = client.post(
            f"{base_url}/v1/datasets/{quote(dataset_id)}/retrieve",
            headers=headers,
            json={
                "query": user_query,
                "retrieval_model": {
                    "search_method": "semantic_search",
                    "reranking_enable": False,
                    "top_k": 3,
                    "score_threshold": 0.0,
                    "score_threshold_enabled": False,
                },
            },
        )
        response.raise_for_status()
        payload = response.json()
    records = payload.get("records", []) if isinstance(payload, dict) else []
    return _extract_runtime_text_fragments(records, max_items=4)


def _query_onyx_runtime_fragments(connector: Dict[str, Any], user_query: str) -> List[str]:
    base_url = normalize_base_url(connector.get("base_url", ""))
    search_path = normalize_optional_path(connector.get("search_path", ""), "/api/chat/search")
    api_key = str(connector.get("api_key") or "").strip()
    payload = _http_request_json_with_variants(
        base_url,
        [search_path, "/api/chat/search", "/api/search", "/search"],
        api_key,
        payload_variants=[
            {"query": user_query, "search_type": "keyword"},
            {"query": user_query},
            {"message": user_query},
            {"text": user_query},
        ],
        methods=["POST"],
        timeout=8.0,
    )
    return _extract_runtime_text_fragments(payload, max_items=4)


def _query_generic_http_runtime_fragments(connector: Dict[str, Any], user_query: str) -> List[str]:
    if str(connector.get("transport") or "http").strip().lower() == "stdio":
        return []
    base_url = normalize_base_url(connector.get("base_url", ""))
    query_path = str(connector.get("query_path") or "").strip()
    candidate_paths = [query_path] if query_path else []
    candidate_paths.extend([str(connector.get("health_path") or "").strip(), "/query", "/search", "/retrieve", "/api/search", "/api/query"])
    payload = _http_request_json_with_variants(
        base_url,
        candidate_paths,
        str(connector.get("api_key") or "").strip(),
        payload_variants=[
            {"query": user_query},
            {"question": user_query},
            {"message": user_query},
            {"text": user_query},
            {"inputs": {"query": user_query}, "question": user_query},
        ],
        methods=["POST", "GET"],
        timeout=8.0,
    )
    return _extract_runtime_text_fragments(payload, max_items=4)


def build_external_kb_runtime_context(settings: Dict[str, Any], user_query: str, analysis_language: str) -> Tuple[str, List[str], List[str]]:
    normalized_query = str(user_query or "").strip()
    if not normalized_query:
        return "", [], []
    if not bool(settings.get("knowledge_base_enabled", True)) or not bool(settings.get("providers_enabled", True)):
        return "", [], []

    supported_ids = {"dify", "onyx", "ragflow", "fastgpt", "flowise", "generic_http", "mcp"}
    connector_candidates = [
        _normalize_kb_connector(item)
        for item in settings.get("connectors", [])
        if isinstance(item, dict)
        and bool(item.get("enabled"))
        and str(item.get("id") or item.get("type") or "").strip().lower() in supported_ids
    ]
    sections: List[str] = []
    used_connectors: List[str] = []
    errors: List[str] = []

    for connector in connector_candidates[:4]:
        connector_id = str(connector.get("id") or connector.get("type") or "").strip().lower()
        label = str(connector.get("label") or connector_id).strip() or connector_id
        try:
            if connector_id == "dify":
                fragments = _query_dify_runtime_fragments(connector, normalized_query)
            elif connector_id == "onyx":
                fragments = _query_onyx_runtime_fragments(connector, normalized_query)
            else:
                fragments = _query_generic_http_runtime_fragments(connector, normalized_query)
            cleaned_fragments = [_trim_runtime_fragment(item, max_len=220) for item in fragments if _trim_runtime_fragment(item, max_len=220)]
            if not cleaned_fragments:
                continue
            used_connectors.append(connector_id)
            if analysis_language == "en":
                snippet_block = "\n".join(f"- {item}" for item in cleaned_fragments[:3])
                sections.append(f"[{label}]\n{snippet_block}")
            else:
                snippet_block = "\n".join(f"- {item}" for item in cleaned_fragments[:3])
                sections.append(f"[{label}]\n{snippet_block}")
        except Exception as error:
            errors.append(f"{label}: {normalize_http_error(error)}")

    if not sections:
        return "", used_connectors, errors

    if analysis_language == "en":
        context_text = (
            "External knowledge retrieved from enabled connectors. Use these snippets as supporting context, not as unquestioned ground truth:\n"
            + "\n\n".join(sections)
        )
    else:
        context_text = (
            "已从启用的外部知识连接器检索到以下上下文片段。请将其作为补充证据使用，而不是不加核验地直接视为事实：\n"
            + "\n\n".join(sections)
        )
    return trim_text_for_budget(context_text, max_chars=2600), used_connectors, errors


def _build_auth_header_variants(api_key: str) -> List[Dict[str, str]]:
    base_headers = {"Accept": "application/json"}
    if not api_key:
        return [base_headers]
    return [
        {**base_headers, "Authorization": f"Bearer {api_key}"},
        {**base_headers, "X-API-Key": api_key},
        {**base_headers, "Api-Key": api_key},
        {**base_headers, "api-key": api_key},
    ]


def _probe_http_connector(
    label: str,
    base_url: str,
    api_key: str,
    candidate_paths: List[str],
    method: str = "GET",
    json_body: Optional[Dict[str, Any]] = None,
) -> str:
    if not base_url:
        raise ValueError(f"{label} base_url 不能为空")

    headers_variants = _build_auth_header_variants(api_key)
    last_error: Optional[Exception] = None
    with httpx.Client(timeout=10.0, follow_redirects=True) as client:
        for path in candidate_paths:
            normalized_path = normalize_connector_path(path)
            url = f"{base_url}{normalized_path}" if normalized_path != "/" else f"{base_url}/"
            for headers in headers_variants:
                request_headers = dict(headers)
                if method.upper() != "GET":
                    request_headers["Content-Type"] = "application/json"
                try:
                    response = client.request(method.upper(), url, headers=request_headers, json=json_body)
                    if response.status_code in {401, 403}:
                        response.raise_for_status()
                    if response.status_code in {404, 405, 422}:
                        last_error = httpx.HTTPStatusError(
                            f"{label} endpoint rejected request",
                            request=response.request,
                            response=response,
                        )
                        continue
                    response.raise_for_status()
                    return f"{label} 接口测试通过（{normalized_path}）"
                except Exception as error:
                    last_error = error
        if last_error:
            raise last_error
    raise ValueError(f"{label} 接口测试失败")


def _probe_tcp_connector(label: str, host: str, port: str) -> str:
    normalized_host = str(host or "").strip()
    normalized_port = str(port or "").strip()
    if not normalized_host or not normalized_port:
        raise ValueError(f"{label} host/port 不能为空")
    with socket.create_connection((normalized_host, int(normalized_port)), timeout=5.0):
        return f"{label} TCP 连通性测试通过（{normalized_host}:{normalized_port}）"


def test_onyx_provider(config: Dict[str, Any]) -> Tuple[bool, str]:
    base_url = normalize_base_url(config.get("base_url", ""))
    configured_search_path = normalize_optional_path(config.get("search_path", ""), "/api/chat/search")
    candidate_search_paths = []
    for path in [configured_search_path, "/api/chat/search", "/api/search", "/search"]:
        normalized = normalize_optional_path(path, configured_search_path)
        if normalized not in candidate_search_paths:
            candidate_search_paths.append(normalized)
    api_key = (config.get("api_key") or "").strip()
    base_headers = {"Accept": "application/json"}
    auth_header_variants = [base_headers]
    if api_key:
        auth_header_variants = [
            {**base_headers, "Authorization": f"Bearer {api_key}"},
            {**base_headers, "X-API-Key": api_key},
            {**base_headers, "Api-Key": api_key},
        ]
    health_candidates = ["/api/health", "/health", "/api/chat/health", "/"]
    last_error: Optional[Exception] = None

    with httpx.Client(timeout=8.0, follow_redirects=True) as client:
        health_ok = False
        for health_path in health_candidates:
            health_url = f"{base_url}{health_path}" if health_path != "/" else f"{base_url}/"
            for headers in auth_header_variants:
                try:
                    health_response = client.get(health_url, headers=headers)
                    if health_response.status_code < 500:
                        health_ok = True
                        break
                except Exception as error:
                    last_error = error
            if health_ok:
                break
        if not health_ok and last_error:
            raise last_error

        search_payloads = [
            {"query": "ping", "search_type": "keyword"},
            {"query": "ping"},
            {"message": "ping"},
            {"text": "ping"},
        ]
        for search_path in candidate_search_paths:
            search_url = f"{base_url}{search_path}"
            for headers in auth_header_variants:
                request_headers = {**headers, "Content-Type": "application/json"}
                for payload in search_payloads:
                    try:
                        response = client.post(search_url, headers=request_headers, json=payload)
                        if response.status_code in {401, 403}:
                            response.raise_for_status()
                        if response.status_code in {404, 405, 422}:
                            last_error = httpx.HTTPStatusError(
                                "Onyx search endpoint rejected request",
                                request=response.request,
                                response=response,
                            )
                            continue
                        response.raise_for_status()
                        try:
                            result = response.json()
                        except ValueError as exc:
                            raise ValueError("Onyx 检索接口未返回 JSON") from exc
                        if not isinstance(result, (dict, list)):
                            raise ValueError("Onyx 检索接口返回结构异常")
                        return True, f"Onyx 服务可达，检索接口测试通过（{search_path}）"
                    except Exception as error:
                        last_error = error
        if last_error:
            raise last_error
    raise ValueError("Onyx 检索接口测试失败")


def _is_dify_dataset_token(api_key: str) -> bool:
    return api_key.startswith("dataset-")


def _discover_dify_dataset(base_url: str, headers: Dict[str, str], client: httpx.Client) -> Tuple[str, str]:
    response = client.get(f"{base_url}/v1/datasets", headers=headers)
    response.raise_for_status()
    result = response.json()
    datasets = result.get("data", []) if isinstance(result, dict) else []
    normalized_datasets = [item for item in datasets if isinstance(item, dict) and item.get("id")]
    if not normalized_datasets:
        raise ValueError("Dify Dataset Token 下未发现可用数据集")
    sorted_datasets = sorted(
        normalized_datasets,
        key=lambda item: int(item.get("updated_at") or 0),
        reverse=True,
    )
    selected = next((item for item in sorted_datasets if item.get("enable_api")), sorted_datasets[0])
    dataset_id = str(selected.get("id") or "").strip()
    dataset_name = str(selected.get("name") or "").strip()
    if not dataset_id:
        raise ValueError("Dify Dataset Token 未返回合法 dataset_id")
    return dataset_id, dataset_name


def test_dify_provider(config: Dict[str, Any]) -> Tuple[bool, str]:
    base_url = normalize_dify_base_url(config.get("base_url", ""))
    api_key = (config.get("api_key") or "").strip()
    resource_mode = str(config.get("resource_mode") or "auto").strip().lower() or "auto"
    workflow_id = (config.get("workflow_id") or "").strip()
    dataset_id = (config.get("dataset_id") or "").strip()
    if not api_key:
        raise ValueError("Dify API Key 不能为空")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    if resource_mode not in {"auto", "workflow", "dataset"}:
        resource_mode = "auto"

    if resource_mode == "auto":
        if _is_dify_dataset_token(api_key):
            resource_mode = "dataset"
        else:
            resource_mode = "workflow"

    with httpx.Client(timeout=10.0, follow_redirects=True) as client:
        if resource_mode == "dataset":
            selected_dataset_name = ""
            if not dataset_id:
                dataset_id, selected_dataset_name = _discover_dify_dataset(base_url, headers, client)
            retrieve_url = f"{base_url}/v1/datasets/{quote(dataset_id)}/retrieve"
            payload = {
                "query": "health_check",
                "retrieval_model": {
                    "search_method": "semantic_search",
                    "reranking_enable": False,
                    "top_k": 1,
                    "score_threshold": 0.0,
                    "score_threshold_enabled": False,
                },
            }
            response = client.post(retrieve_url, headers=headers, json=payload)
            response.raise_for_status()
            try:
                result = response.json()
            except ValueError as exc:
                raise ValueError("Dify Dataset 接口未返回 JSON") from exc
            if not isinstance(result, dict):
                raise ValueError("Dify Dataset 接口返回结构异常")
            suffix = f"（dataset_id={dataset_id}）"
            if selected_dataset_name:
                suffix = f"（{selected_dataset_name} / {dataset_id}）"
            return True, f"Dify Dataset 接口测试通过{suffix}"

        run_path = f"/v1/workflows/{quote(workflow_id)}/run" if workflow_id else "/v1/workflows/run"
        run_url = f"{base_url}{run_path}"
        payload = {
            "inputs": {"ping": "health_check"},
            "response_mode": "blocking",
            "user": "deepanalyze-local-test",
        }
        response = client.post(run_url, headers=headers, json=payload)
        response.raise_for_status()
        try:
            result = response.json()
        except ValueError as exc:
            raise ValueError("Dify Workflow 接口未返回 JSON") from exc
        if not isinstance(result, dict):
            raise ValueError("Dify Workflow 接口返回结构异常") from None
        if not any(key in result for key in ("data", "workflow_run_id", "task_id", "outputs")):
            raise ValueError("Dify Workflow 响应缺少预期字段")
    if workflow_id:
        return True, "Dify Workflow 接口测试通过（按 workflow_id）"
    return True, "Dify Workflow 接口测试通过"


def test_generic_kb_connector(connector_id: str, config: Dict[str, Any]) -> Tuple[bool, str]:
    if connector_id == "ragflow":
        return True, _probe_http_connector("RagFlow", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/api/health", "/healthz", "/health", "/"])
    if connector_id == "fastgpt":
        return True, _probe_http_connector("FastGPT", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/api/system/version", "/api/system/health", "/"])
    if connector_id == "flowise":
        return True, _probe_http_connector("Flowise", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/api/v1/ping", "/api/v1", "/"])
    if connector_id == "qdrant":
        return True, _probe_http_connector("Qdrant", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/collections", "/readyz", "/"])
    if connector_id == "milvus":
        base_url = normalize_optional_base_url(config.get("base_url", ""))
        if base_url:
            return True, _probe_http_connector("Milvus", base_url, str(config.get("api_key") or "").strip(), [config.get("health_path") or "/healthz", "/"])
        return True, _probe_tcp_connector("Milvus", str(config.get("host") or "").strip(), str(config.get("port") or "").strip())
    if connector_id == "weaviate":
        return True, _probe_http_connector("Weaviate", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/v1/meta", "/.well-known/ready", "/"])
    if connector_id == "pgvector":
        return True, _probe_tcp_connector("pgvector", str(config.get("host") or "").strip(), str(config.get("port") or "").strip())
    if connector_id == "elasticsearch":
        return True, _probe_http_connector("Elasticsearch", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), [config.get("health_path") or "/_cluster/health", "/"])
    if connector_id == "generic_http":
        candidate_paths = [config.get("health_path") or "/health"]
        query_path = str(config.get("query_path") or "").strip()
        if query_path:
            candidate_paths.append(query_path)
        candidate_paths.append("/")
        return True, _probe_http_connector("Generic HTTP", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), candidate_paths)
    if connector_id == "mcp":
        transport = str(config.get("transport") or "http").strip().lower()
        if transport == "stdio":
            return True, "MCP stdio 连接器配置已保存；需在实际运行时验证"
        candidate_paths = [config.get("health_path") or "/health"]
        query_path = str(config.get("query_path") or "").strip()
        if query_path:
            candidate_paths.append(query_path)
        candidate_paths.append("/")
        return True, _probe_http_connector("MCP Connector", normalize_base_url(config.get("base_url", "")), str(config.get("api_key") or "").strip(), candidate_paths)
    raise ValueError(f"Unsupported provider: {connector_id}")


def run_kb_provider_test(provider: str, settings: Dict[str, Any]) -> Dict[str, Any]:
    tested_at = datetime.now().isoformat(timespec="seconds")
    try:
        connector_config = _get_kb_connector(settings, provider)
        if provider == "onyx":
            _, message = test_onyx_provider(connector_config)
        elif provider == "dify":
            _, message = test_dify_provider(connector_config)
        else:
            _, message = test_generic_kb_connector(provider, connector_config)
        return {
            "provider": provider,
            "success": True,
            "status": "passed",
            "message": message,
            "tested_at": tested_at,
        }
    except Exception as error:
        return {
            "provider": provider,
            "success": False,
            "status": "failed",
            "message": normalize_http_error(error),
            "tested_at": tested_at,
        }

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def normalize_analysis_language(raw_language: Optional[str]) -> str:
    normalized = str(raw_language or "").strip().lower().replace("_", "-")
    if normalized in {"en", "en-us", "en-gb", "english"}:
        return "en"
    return "zh-CN"


def build_analysis_language_prompt(analysis_language: str) -> str:
    if analysis_language == "en":
        return (
            "\n\n**Output language override (highest priority): English**"
            "\n- This preference overrides default language rules in the base prompt."
            "\n- All user-facing narrative text must be in English, including `<Analyze>`, `<Understand>`, `<Answer>`, and report body text."
            "\n- In interactive mode, task names/descriptions in `<TaskTree>` and any data-dictionary explanations must also be in English."
            "\n- Keep structural tags unchanged (`<Analyze>`, `<Code>`, `<TaskTree>`, etc.); only change natural-language content."
            "\n- Do not output Chinese characters in user-facing text. If any Chinese appears, rewrite it in English before continuing."
        )

    return (
        "\n\n**输出语言覆盖规则（最高优先级）：中文（简体）**"
        "\n- 本规则覆盖基础提示词中的默认语言描述。"
        "\n- 所有面向用户的自然语言内容必须使用简体中文，包括 `<Analyze>`、`<Understand>`、`<Answer>` 和最终报告正文。"
        "\n- 在交互模式下，`<TaskTree>` 任务名称/描述与数据字典相关说明也必须使用简体中文。"
        "\n- 结构化标签保持不变（如 `<Analyze>`、`<Code>`、`<TaskTree>` 等），仅改变自然语言内容。"
    )

API_SERVER_PORT = int(os.getenv("DEEPANALYZE_API_PORT", "8200"))
HTTP_SERVER_PORT = int(os.getenv("DEEPANALYZE_HTTP_SERVER_PORT", "8100"))
PUBLIC_FILE_SERVER_BASE = (
    os.getenv("DEEPANALYZE_PUBLIC_FILE_BASE_URL")
    or os.getenv("NEXT_PUBLIC_FILE_SERVER_BASE")
    or ""
).strip()


def _container_relative_file_base() -> str:
    # docker 镜像布局（/app/demo/chat/workspace 存在）下后端无法获知宿主可访问地址，
    # localhost 链接浏览器不可达；直接返回正式同源路由，Markdown等消费者也可直接打开。
    # 本地开发环境（非容器）保持 http://localhost:<file_port> 旧行为。
    _CONTAINER_LAYOUT_HINT = os.path.isdir("/app/demo/chat/workspace")
    if (
        os.getenv("DEEPANALYZE_RELATIVE_FILE_URLS", "").strip().lower()
        in {"1", "true", "yes"}
    ) or _CONTAINER_LAYOUT_HINT:
        return "/workspace-files"
    return f"http://localhost:{HTTP_SERVER_PORT}"


HTTP_SERVER_BASE = (
    PUBLIC_FILE_SERVER_BASE.rstrip("/")
    if PUBLIC_FILE_SERVER_BASE
    else _container_relative_file_base()
)


def _validate_workspace_component(value: str) -> str:
    """A user, session or upload filename is a single path component."""
    if not isinstance(value, str) or not value or value in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid workspace path")
    if any(char in "/\\:" or ord(char) < 32 or ord(char) == 127 for char in value):
        raise HTTPException(status_code=400, detail="Invalid workspace path")
    return value


def get_session_workspace(session_id: str, username: str = "default") -> str:
    """Keep normal sessions inside workspace, never adjacent account configs."""
    if username is not None and not isinstance(username, str):
        raise HTTPException(status_code=400, detail="Invalid workspace path")
    user = _validate_workspace_component(canonicalize_username(username) or "default")
    session = _validate_workspace_component(session_id if session_id not in (None, "") else "default")
    root = Path(WORKSPACE_BASE_DIR).resolve()
    user_dir = root / user
    session_dir = user_dir / session
    if user_dir.is_symlink() or session_dir.is_symlink():
        raise HTTPException(status_code=400, detail="Invalid workspace path")
    resolved = session_dir.resolve()
    if user_dir.resolve().parent != root or resolved.parent != user_dir:
        raise HTTPException(status_code=400, detail="Invalid workspace path")
    resolved.mkdir(parents=True, exist_ok=True)
    return str(resolved)


def _workspace_upload_destination(directory: Path, filename: str) -> Path:
    name = _validate_workspace_component(filename)
    root = Path(directory).resolve()
    candidate = uniquify_path(root / name)
    if candidate.is_symlink() or candidate.resolve().parent != root:
        raise HTTPException(status_code=400, detail="Invalid upload filename")
    return candidate


def build_download_url(rel_path: str) -> str:
    try:
        encoded = quote(rel_path, safe="/")
    except Exception:
        encoded = rel_path
    return f"{HTTP_SERVER_BASE}/{encoded}"


def _resolve_workspace_public_file(file_path: str) -> Path:
    rel_path = str(file_path or "").strip().replace("\\", "/").lstrip("/")
    if not rel_path:
        raise HTTPException(status_code=404, detail="File not found")

    workspace_root = Path(WORKSPACE_BASE_DIR).resolve()
    candidate = (workspace_root / rel_path).resolve()
    if candidate == workspace_root or workspace_root not in candidate.parents:
        raise HTTPException(status_code=403, detail="Access denied")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return candidate


# FastAPI app
app = FastAPI()
app.add_middleware(BusinessKnowledgeBodyLimitMiddleware)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "api_port": API_SERVER_PORT,
        "file_port": HTTP_SERVER_PORT,
        "file_base_url": HTTP_SERVER_BASE,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }


@app.get("/workspace-files/")
async def workspace_files_health():
    return {
        "status": "ok",
        "workspace_root": Path(WORKSPACE_BASE_DIR).resolve().as_posix(),
    }


@app.get("/workspace-files/{file_path:path}")
async def get_workspace_public_file(file_path: str):
    resolved_path = _resolve_workspace_public_file(file_path)
    return FileResponse(
        resolved_path,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )

# --- v1 path rewrite map (frontend expects /v1/*, backend has legacy paths) ---
_V1_REWRITE = {
    "/v1/confirmed-dictionary/sources": "/api/confirmed-dictionary/sources",
    "/v1/confirmed-dictionary/rebuild": "/api/confirmed-dictionary/rebuild",
    "/v1/confirmed-dictionary/tables": "/api/confirmed-dictionary/tables",
    "/v1/confirmed-dictionary/fields": "/api/confirmed-dictionary/fields",
    "/v1/office/preview": "/api/office/preview",
    "/v1/datasets/preview": "/api/datasets/preview",
    "/v1/datasets/export-csv": "/api/datasets/export-csv",
    "/v1/chat/completions":       "/chat/completions",
    "/v1/models":                 "/api/model/models",
    "/v1/model/test":             "/api/model/test",
    "/v1/files":                  "/workspace/files",
    "/v1/files/tree":             "/workspace/tree",
    "/v1/files/upload-to":        "/workspace/upload-to",
    # user config persistence
    "/v1/config/models":          "/api/config/models",
    "/v1/config/databases":       "/api/config/databases",
    "/v1/config/knowledge":       "/api/config/knowledge",
    "/v1/config/marketplace":     "/api/config/marketplace",
    "/v1/config/marketplace/install": "/api/config/marketplace/install",
    "/v1/config/marketplace/status": "/api/config/marketplace/status",
    "/v1/config/marketplace/skills/register": "/api/config/marketplace/skills/register",
    "/v1/config/data-dictionary": "/api/config/data-dictionary",
    "/v1/config/data-dictionary/import": "/api/config/data-dictionary/import",
    "/v1/config/current-database-knowledge": "/api/config/current-database-knowledge",
    "/v1/config/current-database-knowledge/refresh": "/api/config/current-database-knowledge/refresh",
    "/v1/config/analysis-history": "/api/config/analysis-history",
    "/v1/config/snapshots":    "/api/config/snapshots",
    "/v1/config/export":          "/api/config/export",
    "/v1/config/import":          "/api/config/import",
    "/v1/knowledge/settings":     "/api/kb/settings",
    "/v1/knowledge/test":         "/api/kb/test",
    "/v1/knowledge/discover":     "/api/kb/discover",
    "/v1/knowledge/entries":      "/api/yutu/search",
    "/v1/knowledge/entries/search":"/api/yutu/search",
    # yutu nested routes: frontend kebab-case → backend slash-separated
    "/v1/knowledge/yutu/organize-confirm": "/api/yutu/organize/confirm",
    "/v1/knowledge/yutu/organize-cancel":  "/api/yutu/organize/cancel",
    "/v1/knowledge/yutu/backup-list":     "/api/yutu/backup/list",
    "/v1/knowledge/yutu/backup-create":   "/api/yutu/backup/create",
    "/v1/knowledge/yutu/backup-delete":   "/api/yutu/backup/delete",
    "/v1/knowledge/yutu/backup-restore":  "/api/yutu/backup/restore",
    "/v1/projects/save":          "/api/projects/save",
    "/v1/projects/list":          "/api/projects/list",
    "/v1/projects/load":          "/api/projects/load",
    "/v1/projects/check-name":    "/api/projects/check-name",
    "/v1/projects/restore-files": "/api/projects/restore-files",
    "/v1/projects/restore-to-workspace": "/api/projects/restore-to-workspace",
    "/v1/database/test":          "/api/db/test",
    "/v1/database/list":          "/api/db/list-databases",
    "/v1/database/tables":        "/api/db/list-tables",
    "/v1/database/context/load":  "/api/db/context/load",
    "/v1/database/schema/graph":  "/api/db/schema/graph",
    "/v1/database/generate-sql":  "/api/db/generate-sql",
    "/v1/database/execute":       "/api/db/execute",
    "/v1/data/profile-report":     "/api/data/profile-report",
    "/v1/export/report":          "/export/report",
    "/v1/analysis/history":       "/api/analysis/history",
    "/v1/case-finding/config":    "/api/case-finding/config",
    "/v1/case-finding/overview":  "/api/case-finding/overview",
    "/v1/case-finding/items":     "/api/case-finding/items",
    "/v1/case-finding/tasks":     "/api/case-finding/tasks",
    "/v1/case-finding/ingest":    "/api/case-finding/ingest",
    "/v1/case-finding/manual-analyze": "/api/case-finding/manual-analyze",
    "/v1/case-finding/import/excel": "/api/case-finding/import/excel",
    "/v1/case-finding/import/excel-file": "/api/case-finding/import/excel-file",
    "/v1/case-finding/import/directory": "/api/case-finding/import/directory",
    "/v1/case-finding/import/files": "/api/case-finding/import/files",
    "/v1/case-finding/autonomous/generate": "/api/case-finding/autonomous/generate",
    "/v1/case-finding/report-output-config": "/api/case-finding/report-output-config",
    "/v1/datasource-memory":      "/api/datasource-memory",
    "/v1/datasource-memory/rules": "/api/datasource-memory/rules",
    "/v1/chat/guidance":          "/api/chat/guidance",
    "/v1/integrations/haisee/handoffs": "/api/integrations/haisee/handoffs",
    "/v1/code/execute":           "/execute",
}
_V1_PREFIX_REWRITE = {
    "/v1/user-workspace/": "/api/user-workspace/",
    "/v1/tactics/": "/api/tactics/",
    "/v1/business-knowledge/": "/api/business-knowledge/",
    "/v1/config/snapshots/": "/api/config/snapshots/",
    "/v1/knowledge/yutu/":  "/api/yutu/",
    "/v1/projects/":        "/api/projects/",
    "/v1/files/":           "/workspace/",
    "/v1/analysis/history/": "/api/analysis/history/",
    "/v1/case-finding/":     "/api/case-finding/",
    "/v1/datasource-memory/": "/api/datasource-memory/",
    "/v1/integrations/haisee/handoffs/": "/api/integrations/haisee/handoffs/",
    "/v1/table-catalog/": "/api/table-catalog/",
    "/v1/table-descriptions/": "/api/table-descriptions/",
}


class V1PathRewriteMiddleware:
    """Pure ASGI middleware that rewrites /v1/* paths to legacy equivalents."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            # Exact match first
            if path in _V1_REWRITE:
                scope = {**scope, "path": _V1_REWRITE[path]}
            else:
                # Prefix match
                for v1_prefix, legacy_prefix in _V1_PREFIX_REWRITE.items():
                    if path.startswith(v1_prefix):
                        suffix = path[len(v1_prefix):]
                        scope = {**scope, "path": f"{legacy_prefix}{suffix}"}
                        break
                else:
                    # DELETE /v1/projects?id=... → /api/projects/delete
                    if path == "/v1/projects" and scope.get("method", "").upper() == "DELETE":
                        qs = scope.get("query_string", b"").decode("latin-1")
                        scope = {**scope, "path": "/api/projects/delete", "query_string": qs.encode("latin-1")}

        await self.app(scope, receive, send)


app.add_middleware(V1PathRewriteMiddleware)

@app.get("/proxy")
async def proxy_url(url: str = Query(...)):
    """代理外部 URL 以解决跨域问题（特别是本地文件服务器）"""
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(url, follow_redirects=True)
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers={k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))


def start_http_server():
    """启动HTTP文件服务器（不修改全局工作目录）。"""
    os.makedirs(WORKSPACE_BASE_DIR, exist_ok=True)
    os.makedirs(PROJECTS_BASE_DIR, exist_ok=True)

    class NoCacheWorkspaceHandler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            super().end_headers()

        def send_head(self):
            # Workspace artifacts can be overwritten in place during one session.
            # Ignore conditional requests so previews always fetch the latest file.
            for header in ("If-Modified-Since", "If-None-Match"):
                if header in self.headers:
                    del self.headers[header]
            return super().send_head()

    handler = partial(
        NoCacheWorkspaceHandler, directory=WORKSPACE_BASE_DIR
    )
    with socketserver.TCPServer(("", HTTP_SERVER_PORT), handler) as httpd:
        print(f"HTTP Server serving {WORKSPACE_BASE_DIR} at port {HTTP_SERVER_PORT}")
        httpd.serve_forever()


# Start HTTP server in a separate thread.  Tests and embedded deployments may
# deliberately serve workspace artifacts through another process.
if os.getenv("DEEPANALYZE_DISABLE_FILE_SERVER", "").strip().lower() not in {"1", "true", "yes"}:
    threading.Thread(target=start_http_server, daemon=True).start()


# ---------- Settings & Hardware Detection ----------

@app.get("/api/settings/hardware")
async def settings_hardware():
    """检测当前硬件加速能力（仅 MLX，CPU/远程 API 为默认）"""
    mlx_available = False

    try:
        import mlx  # noqa: F401
        mlx_available = True
    except ImportError:
        pass

    recommended = "mlx" if mlx_available else "cpu"

    return {
        "mlx_available": mlx_available,
        "recommended": recommended,
    }


@app.get("/api/settings/defaults")
async def settings_defaults():
    """返回前端默认设置"""
    if DEFAULT_COMPUTE_BACKEND in {"mlx", "apple", "apple_silicon"}:
        model_version = "mlx"
    else:
        model_version = "mlx" if "mlx" in MODEL_PATH.lower() else "cpu"

    return {
        "analysis_mode": "full_agent",
        "analysis_strategy": "聚焦诉求",
        "temperature": None,
        "knowledge_base_enabled": True,
        "model_version": model_version,
        "compute_backend": DEFAULT_COMPUTE_BACKEND,
        "self_correction_enabled": True,
        "short_test_enabled": True,
        "task_decomposition_enabled": True,
        "explainability_enabled": True,
        "efficient_processing_enabled": True,
        "dead_loop_detection_enabled": True,
    }


@app.post("/api/model/models")
async def list_model_names(body: dict = Body(...)):
    try:
        config = body.get("config") or body.get("model_provider") or {}
        normalized = normalize_model_provider_config(config)
        models = fetch_model_names(normalized)
        configured_model = (normalized.get("model") or "").strip()
        selected_model = configured_model if configured_model in models else (models[0] if models else configured_model)
        return {
            "success": True,
            "models": models,
            "selected_model": selected_model,
            "message": f"已获取 {len(models)} 个模型名称",
            "tested_at": datetime.now().isoformat(timespec="seconds"),
        }
    except Exception as e:
        print(f"List model names error: {e}")
        return {"success": False, "message": f"模型列表获取失败：{normalize_http_error(e)}"}


@app.post("/api/model/test")
async def test_model_connection(body: dict = Body(...)):
    started_at = time_module.perf_counter()
    try:
        config = body.get("config") or body.get("model_provider") or {}
        role = str(body.get("role") or "analysis").strip().lower() or "analysis"
        llm_client, llm_model, normalized = get_runtime_llm(config)
        content = ""
        test_target = "chat"

        if role == "vector":
            test_target = "embedding"
            response = llm_client.embeddings.create(
                model=llm_model,
                input="connectivity test",
            )
            vector_length = 0
            try:
                vector_length = len(response.data[0].embedding or [])
            except Exception:
                vector_length = 0
            content = f"embedding dimension {vector_length}" if vector_length > 0 else "embedding ok"
        else:
            response = _create_chat_completion_with_retry(
                llm_client,
                {
                    "model": llm_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are a connectivity test endpoint. Reply with OK only.",
                        },
                        {"role": "user", "content": "ping"},
                    ],
                    "temperature": 0,
                    "max_tokens": 16,
                },
            )
            try:
                content = str(response.choices[0].message.content or "").strip()
            except Exception:
                content = ""

        elapsed_ms = int((time_module.perf_counter() - started_at) * 1000)

        return {
            "success": True,
            "model": normalized.get("model") or llm_model,
            "provider": normalized.get("label") or normalized.get("providerType") or "model",
            "role": role,
            "test_target": test_target,
            "latency_ms": elapsed_ms,
            "response_excerpt": content[:160] or "OK",
            "message": f"模型连通测试成功，响应时间 {elapsed_ms} ms",
            "tested_at": datetime.now().isoformat(timespec="seconds"),
        }
    except Exception as e:
        elapsed_ms = int((time_module.perf_counter() - started_at) * 1000)
        print(f"Model connection test error: {e}")
        normalized_message = normalize_http_error(e)[:300]
        if role == "vector":
            lowered_message = normalized_message.lower()
            if any(keyword in lowered_message for keyword in ["/v1/embeddings", "embeddings", "embedding"]):
                normalized_message = "当前服务未提供 embeddings 接口，或所选模型不支持向量嵌入；请改用支持 embeddings 的向量模型服务/模型。"
        return {
            "success": False,
            "role": role,
            "latency_ms": elapsed_ms,
            "message": f"模型连通测试失败（{elapsed_ms} ms）：{normalized_message}",
            "tested_at": datetime.now().isoformat(timespec="seconds"),
        }


# ---------- Side Guidance Storage ----------
# session_id -> guidance_text
SESSION_GUIDANCE = {}

# session_id -> imported database context payload
SESSION_DB_CONTEXT: Dict[str, Dict[str, Any]] = {}

# session_id -> uploaded file semantic context payload
SESSION_DATA_PROFILE_CONTEXT: Dict[str, Dict[str, Any]] = {}

@app.post("/api/chat/guidance")
async def set_guidance(session_id: str = Query(...), guidance: dict = Body(...)):
    """
    接收用户提供的过程指导（Side Task），并在智能体下一步执行时注入。
    """
    text = guidance.get("guidance", "").strip()
    if text:
        # 如果该 session 已经有待处理的指导，则追加
        if session_id in SESSION_GUIDANCE:
            SESSION_GUIDANCE[session_id] += f"\n{text}"
        else:
            SESSION_GUIDANCE[session_id] = text
        print(f"[Side Guidance] Session {session_id} received: {text}")
    return {"status": "ok", "message": "Guidance received"}


def _build_filename_mapping(workspace_dir: str) -> dict:
    """
    构建原始文件名 → converted/ 目录中实际文件名的映射。
    例如：上传 data.csv → converted/data (1).csv，则映射 {"data.csv": "data (1).csv"}
    """
    converted_dir = Path(workspace_dir) / "converted"
    mapping = {}
    if not converted_dir.exists():
        return mapping

    # 获取 converted 目录中所有文件（不带路径）
    converted_names = {f.name for f in converted_dir.iterdir() if f.is_file()}
    if not converted_names:
        return mapping

    # 遍历根目录文件，若发现与 converted 同名（或同名+uniquify后），建立映射
    root_files = [f for f in Path(workspace_dir).iterdir() if f.is_file() and f.name not in (".lib",)]
    for root_file in root_files:
        if root_file.name in converted_names:
            # 完全同名（未被 uniquify）
            mapping[root_file.name] = root_file.name
        else:
            # 检查是否为某个 converted 文件的唯一化版本（通过 stem 比对）
            for cn in converted_names:
                cn_stem = Path(cn).stem
                if root_file.stem == cn_stem:
                    mapping[root_file.name] = cn
                    break
    return mapping


def _rewrite_file_paths(code_str: str, workspace_dir: str, *, rewrite_generated_names: bool = True) -> str:
    """
    将代码中出现的原始文件名自动替换为 converted/ 目录下的实际文件名。
    支持：pd.read_csv("data.csv") → pd.read_csv("converted/data (1).csv")
    """
    mapping = _build_filename_mapping(workspace_dir)
    workspace_path = Path(workspace_dir)
    generated_path = workspace_path / "generated"
    generated_dir = generated_path.as_posix()
    converted_dir = "converted"
    root_filenames = {
        item.name
        for item in workspace_path.iterdir()
        if item.is_file() and item.name not in (".lib",)
    }
    generated_only_filenames = (
        {
            item.name
            for item in generated_path.iterdir()
            if item.is_file() and item.name not in root_filenames
        }
        if generated_path.exists()
        else set()
    )

    def _replace_generated_path(match: re.Match[str]) -> str:
        quote = match.group("quote")
        suffix = (match.group("suffix") or "").lstrip("/")
        replacement_path = generated_dir if not suffix else f"{generated_dir}/{suffix}"
        return f"{quote}{replacement_path}{quote}"

    code_str = re.sub(
        r'(?P<quote>["\"])(?:/opt/deepanalyze)?/workspace(?:/[^"\']+)*?/generated(?P<suffix>/[^"\']*)?(?P=quote)',
        _replace_generated_path,
        code_str,
    )

    if not mapping and not generated_only_filenames:
        return code_str

    for orig_name, actual_name in mapping.items():
        if orig_name == actual_name:
            continue  # 同名无需替换
        # 匹配字符串参数中的原始文件名（各种常见读取函数）
        # 匹配模式：函数调用中以 orig_name 为字符串参数
        # 例如：read_csv("data.csv")  → read_csv("converted/data (1).csv")
        for func in ["read_csv", "read_table", "open", "load", "read_excel", "read_json", "read_xml", "read_clipboard"]:
            # 匹配 func("orig_name") 或 func('orig_name')
            for quote in ['"', "'"]:
                escaped_orig = re.escape(orig_name)
                replacement = f"{quote}{converted_dir}/{actual_name}{quote}"
                # 避免重复替换 converted/ 路径本身
                pattern_unsafe = f'(?<!{converted_dir}/){quote}{escaped_orig}{quote}'
                try:
                    code_str = re.sub(
                        pattern_unsafe,
                        replacement,
                        code_str
                    )
                except re.error:
                    pass

    # Python resolves these at actual IO boundaries; replacing every string
    # also changes dictionary keys, glob comparisons and Markdown contents.
    for generated_name in sorted(generated_only_filenames) if rewrite_generated_names else ():
        for quote in ['"', "'"]:
            escaped_name = re.escape(generated_name)
            replacement = f"{quote}generated/{generated_name}{quote}"
            pattern_unsafe = f'(?<!generated/)(?<!{converted_dir}/){quote}{escaped_name}{quote}'
            try:
                code_str = re.sub(pattern_unsafe, replacement, code_str)
            except re.error:
                pass
    return code_str


def collect_file_info(directory: str) -> str:
    """收集文件信息，包括编码映射"""
    all_file_info_str = ""
    dir_path = Path(directory)
    if not dir_path.exists():
        return ""

    # 读取编码映射文件（如存在）
    encoding_map = {}
    encoding_map_path = dir_path / ".encoding_map.json"
    if encoding_map_path.exists():
        try:
            with open(encoding_map_path, "r", encoding="utf-8") as f:
                encoding_data = json.load(f)
                # 构建文件名 -> 编码信息的映射
                for item in encoding_data.get("files", []):
                    orig_name = item.get("original_name", "")
                    encoding_map[orig_name] = item
        except Exception:
            pass

    # 收集所有文件信息（排除 .encoding_map.json 本身）
    files = sorted([f for f in dir_path.iterdir() if f.is_file() and f.name != ".encoding_map.json"])

    for idx, file_path in enumerate(files, start=1):
        size_bytes = os.path.getsize(file_path)
        size_kb = size_bytes / 1024
        size_str = f"{size_kb:.1f}KB"

        # 获取该文件的编码信息
        enc_info = encoding_map.get(file_path.name, {})
        original_encoding = enc_info.get("original_encoding", "unknown")
        is_converted = enc_info.get("is_converted", False)
        converted_name = enc_info.get("converted_name", file_path.name)

        # 构建文件信息
        file_info = {
            "name": file_path.name,
            "size": size_str,
            "encoding": original_encoding,
            "is_utf8_converted": is_converted
        }

        # 如果是转换过的文件，标记正确路径
        if is_converted:
            file_info["use_path"] = f"converted/{converted_name}"

        file_info_str = json.dumps(file_info, indent=4, ensure_ascii=False)
        all_file_info_str += f"File {idx}:\n{file_info_str}\n\n"

    # 添加编码状态汇总
    if encoding_map:
        all_utf8 = all(
            item.get("original_encoding") in ("utf-8", "binary")
            for item in encoding_map.values()
        )
        converted_count = sum(1 for item in encoding_map.values() if item.get("is_converted"))

        if all_utf8:
            all_file_info_str += "【编码状态】所有文件已是 UTF-8 编码，可直接使用。\n\n"
        else:
            all_file_info_str += f"【编码状态】已转换 {converted_count} 个非 UTF-8 文件为 UTF-8 编码。\n"
            all_file_info_str += "【重要】读取数据文件时请使用 converted/ 目录下的 UTF-8 版本文件。\n\n"

    return all_file_info_str


def get_file_icon(extension):
    """获取文件图标"""
    ext = extension.lower()
    icons = {
        (".jpg", ".jpeg", ".png", ".gif", ".bmp"): "🖼️",
        (".pdf",): "📕",
        (".doc", ".docx"): "📘",
        (".txt",): "📄",
        (".md",): "📝",
        (".csv", ".xlsx", ".xls"): "📊",
        (".json", ".sqlite"): "🗄️",
        (".mp4", ".avi", ".mov"): "🎥",
        (".mp3", ".wav"): "🎵",
        (".zip", ".rar", ".tar"): "🗜️",
    }

    for extensions, icon in icons.items():
        if ext in extensions:
            return icon
    return "📁"


def uniquify_path(target: Path) -> Path:
    """若目标已存在，生成 'name (1).ext'、'name (2).ext' 形式的新路径。"""
    if not target.exists():
        return target
    parent = target.parent
    stem = target.stem
    suffix = target.suffix
    import re as _re

    m = _re.match(r"^(.*) \((\d+)\)$", stem)
    base = stem
    start = 1
    if m:
        base = m.group(1)
        try:
            start = int(m.group(2)) + 1
        except Exception:
            start = 1
    i = start
    while True:
        candidate = parent / f"{base} ({i}){suffix}"
        if not candidate.exists():
            return candidate
        i += 1





# API Routes
@app.post("/api/auth/register")
async def register(username: str = Form(...), password: str = Form("")):
    username = canonicalize_username(username)
    print(f"Registering user: {username}")
    # Built-in superuser registration compatibility: allow short password only for superuser.
    if not is_builtin_superuser(username) and len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")

    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                       (username, hash_password(password)))
        conn.commit()
        conn.close()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Username already exists")
    except Exception as e:
        print(f"Registration error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    return {"message": "Registered successfully"}

@app.post("/api/auth/login")
async def login(username: str = Form(...), password: str = Form("")):
    username = canonicalize_username(username)
    print(f"Login attempt: {username}")
    if is_builtin_superuser(username):
        if not verify_builtin_superuser_password(username, password):
            raise HTTPException(status_code=401, detail="Invalid username or password")

        # Ensure superuser exists in the DB for foreign key constraints
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            ensure_builtin_superuser(cursor)
            conn.commit()
            conn.close()
            return {"username": username, "is_superuser": True}
        except Exception as e:
            print(f"Superuser login error: {e}")
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=str(e))

    # Any user exists in DB - allow login (for this specific internal tool environment)
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT username, password_hash FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            # For this internal environment, allow auto-registration on first login
            try:
                conn = sqlite3.connect(DB_PATH)
                cursor = conn.cursor()
                cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                               (username, hash_password(password)))
                conn.commit()
                conn.close()
                return {"username": username, "is_superuser": False}
            except Exception as reg_err:
                print(f"Auto-registration error: {reg_err}")
                raise HTTPException(status_code=401, detail="Invalid username or password")

        # Check password if one exists in DB (not empty hash and not empty string)
        stored_hash = row["password_hash"]
        empty_hash = hash_password("")

        if stored_hash and stored_hash != "" and stored_hash != empty_hash:
            if hash_password(password) != stored_hash:
                raise HTTPException(status_code=401, detail="Invalid username or password")

        return {"username": username, "is_superuser": False}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Login error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

# --- JWT Auth configuration ---
JWT_SECRET = os.getenv("DEEPANALYZE_JWT_SECRET", secrets.token_hex(32))
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("DEEPANALYZE_JWT_EXPIRATION_HOURS", "168"))


def create_jwt_token(username: str) -> str:
    username = canonicalize_username(username) or username
    now = int(time_module.time())
    payload = {"sub": username, "iat": now, "exp": now + JWT_EXPIRATION_HOURS * 3600}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_jwt_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except Exception:
        return None


def get_current_user_from_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        payload = decode_jwt_token(auth_header[7:])
        if payload:
            return canonicalize_username(payload.get("sub")) or payload.get("sub")
    api_key = request.headers.get("X-API-Key", "")
    if api_key:
        payload = decode_jwt_token(api_key)
        if payload:
            return canonicalize_username(payload.get("sub")) or payload.get("sub")
    return None


_TABLE_PREVIEW_MAX_ROWS = 10
_TABLE_PREVIEW_MAX_COLUMNS = 0  # 0 表示不限制：样例要展示全部字段，只限制行数
_TABLE_PREVIEW_MAX_VALUE_CHARS = 1_000
try:
    _RECONCILIATION_TABLE_LIMIT = max(1, int(os.getenv("DEEPANALYZE_RECONCILIATION_TABLE_LIMIT", "300") or 300))
except ValueError:
    _RECONCILIATION_TABLE_LIMIT = 300
_RECONCILIATION_COLUMN_LIMIT = 256
_RECONCILIATION_SAMPLE_ROWS = 10
_FULL_SYNC_MAX_SAMPLE_ROWS = 10
_TABLE_PREVIEW_SYSTEM_SCHEMAS = frozenset({
    "pg_catalog", "information_schema", "pg_toast", "sys", "system", "xdb", "mdsys", "ctxsys", "wmsys",
})


def _saved_database_preview_source(username: str, source_id: str) -> Tuple[str, dict, str]:
    saved = _load_user_config(username, "database_connections.json", {"connections": []})
    connections = saved.get("connections", []) if isinstance(saved, dict) else []
    for raw in connections if isinstance(connections, list) else ():
        if not isinstance(raw, dict) or str(raw.get("id") or "").strip() != source_id:
            continue
        db_type = str(raw.get("dbType") or raw.get("db_type") or "").strip()
        config = raw.get("config") if isinstance(raw.get("config"), dict) else {}
        if not db_type or not config:
            raise ValueError("已保存的数据源配置不完整，无法读取样例。")
        label = str(raw.get("label") or "").strip() or f"{db_type}@{config.get('database', '')}"
        return db_type, dict(config), label
    raise LookupError("saved source not found")


def _preview_table_targets(inspector: Any, protocol_type: str) -> List[Tuple[Optional[str], str]]:
    if protocol_type not in {"postgresql", "mssql", "oracle"}:
        return [(None, str(name)) for name in inspector.get_table_names()]
    targets: List[Tuple[Optional[str], str]] = []
    for schema_name in inspector.get_schema_names():
        schema = str(schema_name or "").strip()
        if not schema or schema.lower() in _TABLE_PREVIEW_SYSTEM_SCHEMAS:
            continue
        for table_name in inspector.get_table_names(schema=schema):
            targets.append((schema, str(table_name)))
    return targets


def _preview_table_id(schema_name: Optional[str], table_name: str) -> str:
    return f"{schema_name}.{table_name}" if schema_name else table_name


def _preview_comment(inspector: Any, table_name: str, schema_name: Optional[str]) -> str:
    try:
        return str((inspector.get_table_comment(table_name, schema=schema_name) or {}).get("text") or "").strip()
    except Exception:
        return ""


def _quote_maxcompute_name(value: str) -> str:
    parts = tuple(part for part in str(value or "").split(".") if part)
    if not parts:
        raise ValueError("MaxCompute 表名无效。")
    return ".".join("`" + part.replace("`", "``") + "`" for part in parts)


def _maxcompute_qualified_table(config: dict, table_name: str) -> str:
    schema_name = _maxcompute_schema_name(config)
    return _quote_maxcompute_name(f"{schema_name}.{table_name}" if schema_name else table_name)


def _maxcompute_comment(table: Any) -> str:
    try:
        return str(getattr(table, "comment", "") or "").strip()
    except Exception:
        return ""


def find_database_tables_for_preview(
    username: str, source_id: str, query: str, known_table_names: Tuple[str, ...],
) -> List[Dict[str, Any]]:
    db_type, config, _label = _saved_database_preview_source(username, source_id)
    normalized_type = normalize_db_type(db_type)
    if normalized_type == "maxcompute":
        client = _build_maxcompute_client(config)
        schema_name = _maxcompute_schema_name(config)
        physical_names = maxcompute_all_table_names(client, schema=schema_name)
        aliases = match_physical_table_aliases(physical_names, known_table_names)
        query_folded = str(query or "").casefold()
        matched = tuple(
            name for name in physical_names
            if query_folded in name.casefold()
            or query_folded in str(aliases.get(name) or "").casefold()
            or name in aliases
        )
        return [
            {
                "id": name, "table_name": name, "schema": schema_name,
                "display_name": f"{schema_name}.{name}" if schema_name else name,
                "comment": "", "business_table_name": aliases.get(name, ""),
                "match_sources": ["MaxCompute 实际物理表名", *(["离线业务知识别名"] if name in aliases else [])],
            }
            for name in matched[:20]
        ]
    if normalized_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError("当前数据源类型暂不支持表样例预览。")
    query_folded = str(query).casefold()
    known = {str(name).casefold() for name in known_table_names if str(name).strip()}
    engine = build_db_engine(normalized_type, config)
    try:
        inspector = sqlalchemy_inspect(engine)
        tables: List[Dict[str, Any]] = []
        for schema_name, table_name in _preview_table_targets(inspector, get_db_protocol_type(normalized_type)):
            table_id = _preview_table_id(schema_name, table_name)
            comment = _preview_comment(inspector, table_name, schema_name)
            name_match = query_folded in table_id.casefold() or query_folded in comment.casefold()
            knowledge_match = table_name.casefold() in known or table_id.casefold() in known
            if not name_match and not knowledge_match:
                continue
            match_sources = ([] if not name_match else ["物理表名或表注释"])
            if knowledge_match:
                match_sources = [*match_sources, "离线业务知识"]
            tables.append({
                "id": table_id, "table_name": table_name, "schema": schema_name or "",
                "display_name": table_id, "comment": comment, "match_sources": match_sources,
            })
        return sorted(
            tables,
            key=lambda item: (item["id"].casefold() != query_folded, item["display_name"].casefold()),
        )[:20]
    finally:
        engine.dispose()


def _preview_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<二进制数据 {len(value)} 字节>"
    if hasattr(value, "isoformat"):
        try:
            return str(value.isoformat())[:_TABLE_PREVIEW_MAX_VALUE_CHARS]
        except Exception:
            pass
    text_value = str(value)
    return text_value if len(text_value) <= _TABLE_PREVIEW_MAX_VALUE_CHARS else text_value[:_TABLE_PREVIEW_MAX_VALUE_CHARS - 1] + "…"


def _preview_columns(columns: Sequence[str]) -> Tuple[str, ...]:
    """样例预览列出的字段：默认全部列出，字段特别多时界面横向滚动。"""
    values = tuple(str(column) for column in columns)
    return values[:_TABLE_PREVIEW_MAX_COLUMNS] if _TABLE_PREVIEW_MAX_COLUMNS > 0 else values


def preview_database_table_rows(username: str, source_id: str, table_id: str) -> Dict[str, Any]:
    db_type, config, label = _saved_database_preview_source(username, source_id)
    normalized_type = normalize_db_type(db_type)
    if normalized_type == "maxcompute":
        client = _build_maxcompute_client(config)
        schema_name = _maxcompute_schema_name(config)
        physical_names = maxcompute_all_table_names(client, schema=schema_name)
        if table_id not in physical_names:
            raise LookupError("table not found")
        result = _maxcompute_read_rows(
            client, f"SELECT * FROM {_maxcompute_qualified_table(config, table_id)} LIMIT {_TABLE_PREVIEW_MAX_ROWS}",
            config, _TABLE_PREVIEW_MAX_ROWS,
        )
        return {
            "source_id": source_id, "source_label": label, "table_id": table_id,
            "display_name": f"{schema_name}.{table_id}" if schema_name else table_id,
            "columns": _preview_columns(result.columns),
            "rows": tuple({column: _preview_value(row.get(column)) for column in _preview_columns(result.columns)} for row in result.rows),
            "row_limit": _TABLE_PREVIEW_MAX_ROWS,
        }
    if normalized_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError("当前数据源类型暂不支持表样例预览。")
    engine = build_db_engine(normalized_type, config)
    try:
        inspector = sqlalchemy_inspect(engine)
        target = next(
            ((schema_name, table_name) for schema_name, table_name in _preview_table_targets(inspector, get_db_protocol_type(normalized_type))
             if _preview_table_id(schema_name, table_name) == table_id),
            None,
        )
        if target is None:
            raise LookupError("table not found")
        schema_name, table_name = target
        table = Table(table_name, MetaData(), schema=schema_name, autoload_with=engine)
        statement = select(table).limit(_TABLE_PREVIEW_MAX_ROWS)
        with engine.connect() as connection:
            result = connection.execute(statement)
            columns = _preview_columns(tuple(str(column) for column in result.keys()))
            rows = tuple(
                {column: _preview_value(row.get(column)) for column in columns}
                for row in result.mappings().fetchmany(_TABLE_PREVIEW_MAX_ROWS)
            )
        return {
            "source_id": source_id, "source_label": label, "table_id": table_id,
            "display_name": table_id, "columns": columns, "rows": rows, "row_limit": _TABLE_PREVIEW_MAX_ROWS,
        }
    finally:
        engine.dispose()


def _reconciliation_value_kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "binary"
    if hasattr(value, "isoformat"):
        return "datetime"
    return "text"


def _reconciliation_column_profile(values: Tuple[Any, ...]) -> Dict[str, Any]:
    non_null = tuple(value for value in values if value is not None)
    fingerprints = set()
    kinds = set()
    for value in non_null:
        kind = _reconciliation_value_kind(value)
        kinds.add(kind)
        try:
            fingerprints.add((kind, value if isinstance(value, (str, int, float, bool)) else repr(value)))
        except Exception:
            fingerprints.add((kind, type(value).__name__))
    return {
        "null_count": len(values) - len(non_null),
        "distinct_count": len(fingerprints),
        "value_kinds": sorted(kinds),
        "sample_unique": bool(values and len(non_null) == len(values) and len(fingerprints) == len(values)),
    }


def explore_database_for_reconciliation(
    username: str, source_id: str, sample_row_limit: int = _RECONCILIATION_SAMPLE_ROWS,
) -> Dict[str, Any]:
    """Return bounded metadata and aggregate sample statistics for knowledge reconciliation.

    The source id is resolved server-side.  The browser cannot supply a SQL
    fragment, table name, or connection options, and row values never leave this
    function.
    """
    db_type, config, label = _saved_database_preview_source(username, source_id)
    normalized_type = normalize_db_type(db_type)
    if normalized_type == "maxcompute":
        if isinstance(sample_row_limit, bool) or not isinstance(sample_row_limit, int) or not 1 <= sample_row_limit <= _RECONCILIATION_SAMPLE_ROWS:
            raise ValueError("快速核对样本行数必须介于 1 和 {} 之间。".format(_RECONCILIATION_SAMPLE_ROWS))
        client = _build_maxcompute_client(config)
        schema_name = _maxcompute_schema_name(config)
        names = maxcompute_all_table_names(client, schema=schema_name)
        tables = []
        for table_name in names[:_RECONCILIATION_TABLE_LIMIT]:
            try:
                table_object = _maxcompute_table_object(client, table_name, schema_name)
                table_schema = _maxcompute_table_schema(table_object)
                raw_columns = tuple(getattr(table_schema, "columns", ()) or ())
                columns = raw_columns[:_RECONCILIATION_COLUMN_LIMIT]
                partition_names = {str(getattr(item, "name", "") or "") for item in (getattr(table_schema, "partitions", ()) or ())}
                result = _maxcompute_read_rows(
                    client,
                    f"SELECT * FROM {_maxcompute_qualified_table(config, table_name)} LIMIT {sample_row_limit}",
                    config, sample_row_limit,
                )
                values_by_column = {
                    str(getattr(column, "name", "") or ""): tuple(row.get(str(getattr(column, "name", "") or "")) for row in result.rows)
                    for column in columns
                }
                tables.append({
                    "name": f"{schema_name}.{table_name}" if schema_name else table_name,
                    "table_name": table_name, "schema": schema_name,
                    "comment": _maxcompute_comment(table_object),
                    "sample_rows": len(result.rows),
                    "columns": [
                        {
                            "name": str(getattr(column, "name", "") or ""),
                            "type": str(getattr(column, "type", "") or ""),
                            "nullable": True, "is_pk": False,
                            "is_partition": str(getattr(column, "name", "") or "") in partition_names,
                            "comment": str(getattr(column, "comment", "") or ""),
                            "profile": _reconciliation_column_profile(values_by_column.get(str(getattr(column, "name", "") or ""), ())),
                        }
                        for column in columns if str(getattr(column, "name", "") or "")
                    ],
                    "columns_truncated": len(raw_columns) > len(columns),
                    "profile_error": "", "foreign_keys": [], "unique_constraints": [],
                })
            except Exception:
                tables.append({
                    "name": table_name, "table_name": table_name, "schema": schema_name,
                    "comment": "", "sample_rows": 0, "columns": [], "columns_truncated": False,
                    "profile_error": "无法读取该表的结构或受限样本；其余表继续探查。",
                    "foreign_keys": [], "unique_constraints": [],
                })
        return {
            "source_id": source_id, "source_label": label, "tables_available": len(names),
            "table_limit": _RECONCILIATION_TABLE_LIMIT, "sample_row_limit": sample_row_limit,
            "tables": tables,
        }
    if normalized_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError("当前数据源类型暂不支持数据库探查订正。")
    if isinstance(sample_row_limit, bool) or not isinstance(sample_row_limit, int) or not 1 <= sample_row_limit <= _RECONCILIATION_SAMPLE_ROWS:
        raise ValueError("快速核对样本行数必须介于 1 和 {} 之间。".format(_RECONCILIATION_SAMPLE_ROWS))
    engine = build_db_engine(normalized_type, config)
    try:
        inspector = sqlalchemy_inspect(engine)
        targets = sorted(
            _preview_table_targets(inspector, get_db_protocol_type(normalized_type)),
            key=lambda item: ((item[0] or "").casefold(), item[1].casefold()),
        )
        tables = []
        for schema_name, table_name in targets[:_RECONCILIATION_TABLE_LIMIT]:
            try:
                raw_columns = tuple(inspector.get_columns(table_name, schema=schema_name) or ())
            except Exception:
                raw_columns = ()
            columns = raw_columns[:_RECONCILIATION_COLUMN_LIMIT]
            try:
                primary = set((inspector.get_pk_constraint(table_name, schema=schema_name) or {}).get("constrained_columns") or ())
            except Exception:
                primary = set()
            try:
                foreign_keys = tuple(inspector.get_foreign_keys(table_name, schema=schema_name) or ())
            except Exception:
                foreign_keys = ()
            try:
                unique_constraints = tuple(inspector.get_unique_constraints(table_name, schema=schema_name) or ())
            except Exception:
                unique_constraints = ()

            selected_names = tuple(str(column.get("name") or "") for column in columns if str(column.get("name") or ""))
            values_by_column = {name: () for name in selected_names}
            sample_rows = 0
            profile_error = ""
            if selected_names:
                try:
                    table = Table(table_name, MetaData(), schema=schema_name, autoload_with=engine)
                    selected_columns = tuple(table.c[name] for name in selected_names if name in table.c)
                    with engine.connect() as connection:
                        rows = connection.execute(select(*selected_columns).limit(sample_row_limit)).mappings().fetchmany(sample_row_limit)
                    sample_rows = len(rows)
                    values_by_column = {
                        name: tuple(row.get(name) for row in rows)
                        for name in selected_names
                    }
                except Exception:
                    profile_error = "无法读取受限样本统计；已保留元数据探查结果。"

            table_columns = [
                {
                    "name": str(column.get("name") or ""),
                    "type": str(column.get("type") or ""),
                    "nullable": bool(column.get("nullable", True)),
                    "is_pk": str(column.get("name") or "") in primary,
                    "comment": str(column.get("comment") or column.get("definition") or ""),
                    "profile": _reconciliation_column_profile(values_by_column.get(str(column.get("name") or ""), ())),
                }
                for column in columns
                if str(column.get("name") or "")
            ]
            tables.append({
                "name": _preview_table_id(schema_name, table_name),
                "table_name": table_name,
                "schema": schema_name or "",
                "comment": _preview_comment(inspector, table_name, schema_name),
                "sample_rows": sample_rows,
                "columns": table_columns,
                "columns_truncated": len(raw_columns) > len(columns),
                "profile_error": profile_error,
                "foreign_keys": [
                    {
                        "columns": list(item.get("constrained_columns") or ()),
                        "referred_table": str(item.get("referred_table") or ""),
                        "referred_columns": list(item.get("referred_columns") or ()),
                    }
                    for item in foreign_keys if isinstance(item, dict)
                ],
                "unique_constraints": [
                    list(item.get("column_names") or ())
                    for item in unique_constraints if isinstance(item, dict)
                ],
            })
        return {
            "source_id": source_id,
            "source_label": label,
            "tables_available": len(targets),
            "table_limit": _RECONCILIATION_TABLE_LIMIT,
            "sample_row_limit": sample_row_limit,
            "tables": tables,
        }
    finally:
        engine.dispose()


def _database_full_sync_table(
    inspector: Any, connection: Any, schema_name: Optional[str], table_name: str, sample_row_limit: int,
) -> Dict[str, Any]:
    """Read one table's full schema and only enough data to prove sample existence."""
    raw_columns = tuple(inspector.get_columns(table_name, schema=schema_name) or ())
    try:
        primary = tuple(
            str(item) for item in (inspector.get_pk_constraint(table_name, schema=schema_name) or {}).get("constrained_columns") or ()
            if str(item).strip()
        )
    except Exception:
        primary = ()
    try:
        foreign_keys = tuple(inspector.get_foreign_keys(table_name, schema=schema_name) or ())
    except Exception:
        foreign_keys = ()
    try:
        unique_constraints = tuple(inspector.get_unique_constraints(table_name, schema=schema_name) or ())
    except Exception:
        unique_constraints = ()
    try:
        indexes = tuple(inspector.get_indexes(table_name, schema=schema_name) or ())
    except Exception:
        indexes = ()
    column_names = tuple(str(column.get("name") or "") for column in raw_columns if str(column.get("name") or ""))
    sample_rows, sample_state, sample_error = 0, "not_applicable", ""
    if column_names:
        try:
            probe = Table(table_name, MetaData(), Column(column_names[0]), schema=schema_name)
            sample_rows = len(connection.execute(select(probe.c[column_names[0]]).limit(sample_row_limit)).fetchmany(sample_row_limit))
            sample_state = "read" if sample_rows else "empty"
        except Exception:
            sample_state, sample_error = "unavailable", "无法读取最小样本存在性；已保留结构元数据。"
        finally:
            if connection.in_transaction():
                connection.rollback()
    return {
        "name": _preview_table_id(schema_name, table_name), "table_name": table_name, "schema": schema_name or "",
        "comment": _preview_comment(inspector, table_name, schema_name), "sample_rows": sample_rows,
        "sample_state": sample_state, "sample_error": sample_error, "primary_key": list(primary),
        "columns": [
            {
                "name": str(column.get("name") or ""), "type": str(column.get("type") or ""),
                "nullable": bool(column.get("nullable", True)), "is_pk": str(column.get("name") or "") in primary,
                "comment": str(column.get("comment") or column.get("definition") or ""),
            }
            for column in raw_columns if str(column.get("name") or "")
        ],
        "foreign_keys": [
            {
                "name": str(item.get("name") or ""), "columns": list(item.get("constrained_columns") or ()),
                "referred_schema": str(item.get("referred_schema") or ""), "referred_table": str(item.get("referred_table") or ""),
                "referred_columns": list(item.get("referred_columns") or ()),
            }
            for item in foreign_keys if isinstance(item, dict)
        ],
        "unique_constraints": [list(item.get("column_names") or ()) for item in unique_constraints if isinstance(item, dict)],
        "indexes": [
            {"name": str(item.get("name") or ""), "columns": list(item.get("column_names") or ()), "unique": bool(item.get("unique", False))}
            for item in indexes if isinstance(item, dict)
        ],
    }


def sync_database_for_knowledge(
    username: str, source_id: str, sample_row_limit: int, store: Any,
) -> Dict[str, Any]:
    """Stream all readable table metadata into a replaceable, per-source knowledge snapshot."""
    if isinstance(sample_row_limit, bool) or not isinstance(sample_row_limit, int) or not 1 <= sample_row_limit <= _FULL_SYNC_MAX_SAMPLE_ROWS:
        raise ValueError("全量同步样本行数必须介于 1 和 {} 之间。".format(_FULL_SYNC_MAX_SAMPLE_ROWS))
    db_type, config, label = _saved_database_preview_source(username, source_id)
    normalized_type = normalize_db_type(db_type)
    if normalized_type == "maxcompute":
        client = _build_maxcompute_client(config)
        schema_name = _maxcompute_schema_name(config)
        names = maxcompute_all_table_names(client, schema=schema_name)
        business_table_names = store.known_table_names()
        physical_aliases = match_physical_table_aliases(names, business_table_names)
        state: Dict[str, Any] = {"failed_tables": 0, "errors": []}

        def maxcompute_table_records():
            for table_name in names:
                try:
                    table = _maxcompute_table_object(client, table_name, schema_name)
                    schema = _maxcompute_table_schema(table)
                    columns = tuple(getattr(schema, "columns", ()) or ())
                    partitions = {str(getattr(item, "name", "") or "") for item in (getattr(schema, "partitions", ()) or ())}
                    sample_rows, sample_state, sample_error = 0, "not_applicable", ""
                    if columns:
                        first_column = str(getattr(columns[0], "name", "") or "")
                        try:
                            probe = _maxcompute_read_rows(
                                client,
                                f"SELECT {_quote_maxcompute_name(first_column)} FROM {_maxcompute_qualified_table(config, table_name)} LIMIT {sample_row_limit}",
                                config, sample_row_limit,
                            )
                            sample_rows = len(probe.rows)
                            sample_state = "read" if sample_rows else "empty"
                        except Exception:
                            sample_state, sample_error = "unavailable", "无法读取最小样本存在性；已保留结构元数据。"
                    yield {
                        "name": f"{schema_name}.{table_name}" if schema_name else table_name,
                        "table_name": table_name, "schema": schema_name,
                        "business_table_name": physical_aliases.get(table_name, ""),
                        "comment": _maxcompute_comment(table), "sample_rows": sample_rows,
                        "sample_state": sample_state, "sample_error": sample_error, "primary_key": [],
                        "columns": [
                            {
                                "name": str(getattr(column, "name", "") or ""),
                                "type": str(getattr(column, "type", "") or ""),
                                "nullable": True, "is_pk": False,
                                "is_partition": str(getattr(column, "name", "") or "") in partitions,
                                "comment": str(getattr(column, "comment", "") or ""),
                            }
                            for column in columns if str(getattr(column, "name", "") or "")
                        ],
                        "foreign_keys": [], "unique_constraints": [], "indexes": [],
                    }
                except Exception:
                    state["failed_tables"] += 1
                    if len(state["errors"]) < 50:
                        state["errors"] = [*state["errors"], table_name]

        saved = store.sync_database_snapshot(source_id, label, maxcompute_table_records(), sample_row_limit, len(names))
        return {
            **saved, "failed_tables": state["failed_tables"], "failed_table_examples": state["errors"],
            "complete": state["failed_tables"] == 0,
        }
    if normalized_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError("当前数据源类型暂不支持全量数据库结构同步。")
    engine = build_db_engine(normalized_type, config)
    state: Dict[str, Any] = {"failed_tables": 0, "errors": []}
    try:
        inspector = sqlalchemy_inspect(engine)
        targets = sorted(
            _preview_table_targets(inspector, get_db_protocol_type(normalized_type)),
            key=lambda item: ((item[0] or "").casefold(), item[1].casefold()),
        )

        def table_records():
            with engine.connect() as connection:
                for schema_name, table_name in targets:
                    try:
                        yield _database_full_sync_table(inspector, connection, schema_name, table_name, sample_row_limit)
                    except Exception:
                        state["failed_tables"] += 1
                        if len(state["errors"]) < 50:
                            state["errors"] = [*state["errors"], _preview_table_id(schema_name, table_name)]

        saved = store.sync_database_snapshot(source_id, label, table_records(), sample_row_limit, len(targets))
        return {**saved, "failed_tables": state["failed_tables"], "failed_table_examples": state["errors"],
                "complete": state["failed_tables"] == 0}
    finally:
        engine.dispose()


app.include_router(create_knowledge_router(
    _get_user_config_dir,
    get_current_user_from_token,
    lambda config: openai_interpreter(normalize_model_provider_config(config)),
    find_database_tables_for_preview,
    preview_database_table_rows,
    explore_database_for_reconciliation,
    sync_database_for_knowledge,
))


def _get_request_client_ip(request: Optional[Request]) -> str:
    if request is None:
        return ""
    forwarded_for = str(request.headers.get("X-Forwarded-For", "") or "").split(",")[0].strip()
    if forwarded_for:
        return forwarded_for
    client = getattr(request, "client", None)
    return str(getattr(client, "host", "") or "")


def record_login_event(
    username: Optional[str],
    request: Optional[Request],
    success: bool,
    note: str = "",
) -> None:
    resolved_username = canonicalize_username(username) or str(username or "").strip() or "unknown"
    user_agent = str(request.headers.get("User-Agent", "") or "") if request is not None else ""
    client_ip = _get_request_client_ip(request)
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO user_login_events (
                username,
                success,
                client_ip,
                user_agent,
                auth_source,
                note
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                resolved_username,
                1 if success else 0,
                client_ip,
                user_agent,
                "web",
                note,
            ),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


@app.post("/v1/auth/register")
async def v1_register(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    username = canonicalize_username(body.get("username", ""))
    password = body.get("password", "")
    if not username or len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT username FROM users WHERE username = ?", (username,))
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=409, detail="Username already exists")

    cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                   (username, hash_password(password)))
    conn.commit()
    conn.close()

    token = create_jwt_token(username)
    return {"access_token": token, "token_type": "bearer", "username": username}


@app.post("/v1/auth/login")
async def v1_login(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    username = canonicalize_username(body.get("username", ""))
    password = body.get("password", "")

    if is_builtin_superuser(username):
        if not verify_builtin_superuser_password(username, password):
            record_login_event(username, request, False, note="invalid_builtin_password")
            raise HTTPException(status_code=401, detail="Invalid username or password")

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        ensure_builtin_superuser(cursor)
        conn.commit()
        conn.close()

        token = create_jwt_token(username)
        record_login_event(username, request, True, note="builtin_login")
        return {
            "access_token": token,
            "token_type": "bearer",
            "username": username,
            "is_superuser": True,
        }

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT username, password_hash FROM users WHERE username = ?", (username,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        record_login_event(username, request, False, note="user_not_found")
        raise HTTPException(status_code=401, detail="Invalid username or password")

    stored_hash = row["password_hash"]
    if stored_hash and stored_hash != hash_password(""):
        if hash_password(password) != stored_hash:
            record_login_event(username, request, False, note="invalid_password")
            raise HTTPException(status_code=401, detail="Invalid username or password")

    token = create_jwt_token(username)
    record_login_event(username, request, True, note="password_login")
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": username,
        "is_superuser": is_builtin_superuser(username),
    }


@app.post("/v1/auth/change-password")
async def v1_change_password(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    username = str(body.get("username", "")).strip()
    old_password = str(body.get("old_password", ""))
    new_password = str(body.get("new_password", ""))

    if not username:
        raise HTTPException(status_code=400, detail="Username is required")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")
    if is_builtin_superuser(username):
        raise HTTPException(status_code=400, detail="Built-in superuser password is managed by the server environment")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT password_hash FROM users WHERE username = ?", (username,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    stored_hash = row["password_hash"] or ""
    empty_hash = hash_password("")
    if stored_hash and stored_hash != empty_hash:
        if hash_password(old_password) != stored_hash:
            conn.close()
            raise HTTPException(status_code=401, detail="Invalid current password")
    elif old_password and hash_password(old_password) != stored_hash:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid current password")

    cursor.execute(
        "UPDATE users SET password_hash = ? WHERE username = ?",
        (hash_password(new_password), username),
    )
    conn.commit()
    conn.close()
    return {"message": "Password updated successfully", "username": username}


@app.get("/v1/auth/users")
async def v1_list_users():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    ensure_builtin_superuser(cursor)
    conn.commit()
    cursor.execute("SELECT username FROM users ORDER BY username")
    users = sorted({canonicalize_username(row["username"]) for row in cursor.fetchall() if canonicalize_username(row["username"])})
    conn.close()
    return {"users": users}


@app.get("/v1/auth/me")
async def v1_get_me(request: Request):
    username = canonicalize_username(get_current_user_from_token(request))
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT username, password_hash FROM users WHERE username = ?", (username,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=401, detail="User not found")
    return {
        "username": username,
        "created_at": 0,
        "is_superuser": is_builtin_superuser(username),
    }


def _build_user_login_activity_records(months: int = 1) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    timeline_days = max(30, min(90, int(months or 1) * 30))
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    ensure_builtin_superuser(cursor)
    conn.commit()

    cursor.execute("SELECT username FROM users ORDER BY username")
    usernames = {canonicalize_username(row["username"]) for row in cursor.fetchall() if canonicalize_username(row["username"])}
    usernames.update(BUILTIN_SUPERUSER_USERNAMES)

    cursor.execute(
        """
        SELECT username, success, login_at, client_ip, user_agent
        FROM user_login_events
        ORDER BY login_at DESC, id DESC
        """
    )
    login_events = cursor.fetchall()

    login_events_by_user: Dict[str, List[sqlite3.Row]] = {}
    for event in login_events:
        username = canonicalize_username(event["username"])
        if not username:
            continue
        login_events_by_user.setdefault(username, []).append(event)

    cursor.execute(
        """
        SELECT username, COUNT(*) AS project_count, MAX(created_at) AS last_project_at
        FROM projects
        GROUP BY username
        """
    )
    project_stats = {
        canonicalize_username(row["username"]): {
            "project_count": int(row["project_count"] or 0),
            "last_project_at": str(row["last_project_at"] or ""),
        }
        for row in cursor.fetchall()
        if canonicalize_username(row["username"])
    }
    conn.close()

    activity_map: Dict[str, Dict[str, Any]] = {}

    def _build_activity_timeline(user_login_events: List[sqlite3.Row], runs: List[Dict[str, Any]], days: int = timeline_days) -> List[Dict[str, Any]]:
        today = datetime.now().date()
        buckets: Dict[str, Dict[str, Any]] = {}
        for offset in range(days - 1, -1, -1):
            bucket_day = today - timedelta(days=offset)
            bucket_key = bucket_day.isoformat()
            buckets[bucket_key] = {
                "bucket": bucket_key,
                "label": bucket_day.strftime("%m-%d"),
                "successful_login_count": 0,
                "failed_login_count": 0,
                "analysis_run_count": 0,
                "total_activity": 0,
            }

        for event in user_login_events:
            event_dt = _parse_analysis_history_timestamp(event["login_at"])
            if not event_dt:
                continue
            bucket = buckets.get(event_dt.date().isoformat())
            if not bucket:
                continue
            if int(event["success"] or 0) == 1:
                bucket["successful_login_count"] += 1
            else:
                bucket["failed_login_count"] += 1

        for run in runs:
            if not isinstance(run, dict):
                continue
            run_dt = _parse_analysis_history_timestamp(run.get("started_at") or run.get("updated_at"))
            if not run_dt:
                continue
            bucket = buckets.get(run_dt.date().isoformat())
            if not bucket:
                continue
            bucket["analysis_run_count"] += 1

        for bucket in buckets.values():
            bucket["total_activity"] = int(bucket["successful_login_count"] or 0) + int(bucket["failed_login_count"] or 0) + int(bucket["analysis_run_count"] or 0)
        return list(buckets.values())

    for username in sorted(usernames):
        analysis_history_index = _normalize_analysis_history_index(username)
        runs = analysis_history_index.get("runs") if isinstance(analysis_history_index, dict) else []
        runs = runs if isinstance(runs, list) else []
        last_analysis_at = ""
        if runs:
            latest_run = runs[0] if isinstance(runs[0], dict) else {}
            last_analysis_at = str(latest_run.get("updated_at") or latest_run.get("started_at") or "")
        activity_map[username] = {
            "username": username,
            "is_superuser": is_builtin_superuser(username),
            "successful_login_count": 0,
            "failed_login_count": 0,
            "last_login_at": "",
            "last_attempt_at": "",
            "last_ip": "",
            "last_user_agent": "",
            "project_count": int(project_stats.get(username, {}).get("project_count") or 0),
            "last_project_at": str(project_stats.get(username, {}).get("last_project_at") or ""),
            "analysis_run_count": len(runs),
            "last_analysis_at": last_analysis_at,
            "recent_activity_at": "",
            "activity_timeline": _build_activity_timeline(login_events_by_user.get(username, []), runs),
        }

    for event in login_events:
        username = canonicalize_username(event["username"])
        if not username:
            continue
        record = activity_map.setdefault(
            username,
            {
                "username": username,
                "is_superuser": is_builtin_superuser(username),
                "successful_login_count": 0,
                "failed_login_count": 0,
                "last_login_at": "",
                "last_attempt_at": "",
                "last_ip": "",
                "last_user_agent": "",
                "project_count": 0,
                "last_project_at": "",
                "analysis_run_count": 0,
                "last_analysis_at": "",
                "recent_activity_at": "",
                "activity_timeline": _build_activity_timeline(login_events_by_user.get(username, []), []),
            },
        )
        event_time = str(event["login_at"] or "")
        event_dt = _parse_analysis_history_timestamp(event_time)
        last_attempt_dt = _parse_analysis_history_timestamp(record["last_attempt_at"])
        if event_dt and (last_attempt_dt is None or event_dt > last_attempt_dt):
            record["last_attempt_at"] = event_time
        if int(event["success"] or 0) == 1:
            record["successful_login_count"] += 1
            last_login_dt = _parse_analysis_history_timestamp(record["last_login_at"])
            if event_dt and (last_login_dt is None or event_dt > last_login_dt):
                record["last_login_at"] = event_time
                record["last_ip"] = str(event["client_ip"] or "")
                record["last_user_agent"] = str(event["user_agent"] or "")
        else:
            record["failed_login_count"] += 1

    now = datetime.now()
    records: List[Dict[str, Any]] = []
    total_successful_logins = 0
    total_failed_logins = 0
    active_users_last_7_days = 0
    for record in activity_map.values():
        total_successful_logins += int(record["successful_login_count"] or 0)
        total_failed_logins += int(record["failed_login_count"] or 0)
        recent_candidates = [
            record.get("last_login_at"),
            record.get("last_attempt_at"),
            record.get("last_project_at"),
            record.get("last_analysis_at"),
        ]
        recent_timestamps = [
            parsed
            for parsed in (_parse_analysis_history_timestamp(candidate) for candidate in recent_candidates)
            if parsed is not None
        ]
        latest_activity = max(recent_timestamps) if recent_timestamps else None
        if latest_activity and latest_activity >= now - timedelta(days=7):
            active_users_last_7_days += 1
        record["last_login_at"] = _safe_iso_ts(record.get("last_login_at"))
        record["last_attempt_at"] = _safe_iso_ts(record.get("last_attempt_at"))
        record["last_project_at"] = _safe_iso_ts(record.get("last_project_at"))
        record["last_analysis_at"] = _safe_iso_ts(record.get("last_analysis_at"))
        record["recent_activity_at"] = latest_activity.isoformat(timespec="seconds") if latest_activity else ""
        records.append(record)

    records.sort(
        key=lambda item: (
            _parse_analysis_history_timestamp(item.get("recent_activity_at")) or datetime.min,
            item.get("username") or "",
        ),
        reverse=True,
    )
    summary = {
        "total_users": len(records),
        "active_users_last_7_days": active_users_last_7_days,
        "total_successful_logins": total_successful_logins,
        "total_failed_logins": total_failed_logins,
    }
    return records, summary


@app.get("/v1/admin/login-activity")
async def v1_get_login_activity(request: Request, months: int = Query(1, ge=1, le=3)):
    requester = canonicalize_username(get_current_user_from_token(request))
    if not requester:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not is_builtin_superuser(requester):
        raise HTTPException(status_code=403, detail="仅超级管理员可查看登录管理")
    records, summary = _build_user_login_activity_records(months=months)
    return {
        "requester": requester,
        "months": months,
        "records": records,
        "summary": summary,
    }


@app.get("/workspace/files")
async def get_workspace_files(session_id: str = Query("default"), username: str = Query("default")):
    """获取工作区文件列表（支持 user & session 隔离）"""
    workspace_dir = get_session_workspace(session_id, username)
    generated_dir = Path(workspace_dir) / "generated"
    # 获取 generated 目录下的文件名集合
    generated_files = (
        set(f.name for f in generated_dir.iterdir() if f.is_file())
        if generated_dir.exists()
        else set()
    )

    files = []
    for file_path in Path(workspace_dir).iterdir():
        if file_path.is_file():
            if _should_hide_workspace_entry(file_path):
                continue
            if file_path.name in generated_files:
                continue
            stat = file_path.stat()
            # 重新构建包含 username/session_id 的路径
            rel_path = f"{username}/{session_id}/{file_path.name}"
            files.append(
                {
                    "name": file_path.name,
                    "size": stat.st_size,
                    "extension": file_path.suffix.lower(),
                    "icon": get_file_icon(file_path.suffix),
                    "download_url": build_download_url(rel_path),
                    "preview_url": (
                        build_download_url(rel_path)
                        if file_path.suffix.lower()
                        in [
                            ".jpg",
                            ".jpeg",
                            ".png",
                            ".gif",
                            ".bmp",
                            ".pdf",
                            ".txt",
                            ".doc",
                            ".docx",
                            ".csv",
                            ".xls",
                            ".xlsx",
                        ]
                        else None
                    ),
                }
            )
    return {"files": files}


# ---------- Workspace Tree & Single File Delete ----------
def _rel_path(path: Path, root: Path) -> str:
    try:
        rel = path.relative_to(root)
        return rel.as_posix()
    except Exception:
        return path.name


def _should_hide_workspace_entry(path: Path) -> bool:
    name = path.name
    if not name or name.startswith(".") or name == ".encoding_map.json":
        return True
    if path.is_file() and path.parent.name == "generated":
        return name == "markdown2pdf" or name.startswith("markdown2pdf_modified")
    return False


def build_tree(path: Path, root: Optional[Path] = None) -> dict:
    if root is None:
        root = path
    node: dict = {
        "name": path.name or "workspace",
        "path": _rel_path(path, root),
        "is_dir": path.is_dir(),
    }
    if path.is_dir():
        children = []

        # 自定义排序：generated 和 converted 文件夹放在最后，其他按目录优先、名称排序
        def sort_key(p):
            is_generated = p.name == "generated"
            is_converted = p.name == "converted"
            is_dir = p.is_dir()
            return (is_generated or is_converted, not is_dir, p.name.lower())

        for child in sorted(path.iterdir(), key=sort_key):
            if _should_hide_workspace_entry(child):
                continue
            children.append(build_tree(child, root))
        node["children"] = children
    else:
        node["size"] = path.stat().st_size
        node["modified"] = str(path.stat().st_mtime_ns)
        node["extension"] = path.suffix.lower()
        node["icon"] = get_file_icon(path.suffix)
        rel = _rel_path(path, root)
        node["download_url"] = build_download_url(rel)
        # 标记 converted 目录下的文件
        node["is_converted"] = "converted" + os.sep in rel or rel.startswith("converted")
    return node


def _load_encoding_map_summary(workspace_dir: str) -> Dict[str, Any]:
    """读取编码映射摘要文件，失败时返回空结构。"""
    map_path = Path(workspace_dir) / ".encoding_map.json"
    if not map_path.exists() or not map_path.is_file():
        return {"files": []}

    try:
        with open(map_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return {"files": []}
        files = payload.get("files")
        if not isinstance(files, list):
            payload["files"] = []
        return payload
    except Exception:
        return {"files": []}


def _persist_encoding_map_entries(workspace_dir: str, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """持久化编码映射，并自动清理已不存在的原始文件映射。"""
    workspace_root = Path(workspace_dir).resolve()
    map_path = workspace_root / ".encoding_map.json"

    normalized: Dict[str, Dict[str, Any]] = {}
    for raw in entries:
        if not isinstance(raw, dict):
            continue

        original_name = str(raw.get("original_name") or "").strip()
        if not original_name:
            continue

        rel_path = str(raw.get("path") or original_name).strip().replace("\\", "/")
        if not rel_path:
            continue

        try:
            original_abs = (workspace_root / rel_path).resolve()
        except Exception:
            continue

        if workspace_root not in original_abs.parents and original_abs != workspace_root:
            continue
        if not original_abs.exists() or not original_abs.is_file():
            continue

        converted_name = str(raw.get("converted_name") or original_name).strip() or original_name
        original_encoding = str(raw.get("original_encoding") or "unknown").strip() or "unknown"
        is_converted = bool(raw.get("is_converted"))

        normalized[rel_path] = {
            "original_name": original_name,
            "converted_name": converted_name,
            "original_encoding": original_encoding,
            "is_converted": is_converted,
            "path": rel_path,
        }

    final_entries = sorted(normalized.values(), key=lambda item: item.get("path", ""))
    if not final_entries:
        try:
            map_path.unlink(missing_ok=True)
        except Exception:
            pass
        return {
            "all_files_utf8": True,
            "converted_count": 0,
            "total_files": 0,
            "files": [],
        }

    encoding_summary = {
        "all_files_utf8": all(
            str(item.get("original_encoding") or "").lower() in {"utf-8", "binary"}
            for item in final_entries
        ),
        "converted_count": sum(1 for item in final_entries if bool(item.get("is_converted"))),
        "total_files": len(final_entries),
        "files": final_entries,
    }

    with open(map_path, "w", encoding="utf-8") as handle:
        json.dump(encoding_summary, handle, indent=2, ensure_ascii=False)

    return encoding_summary


@app.get("/workspace/tree")
async def workspace_tree(session_id: str = Query("default"), username: str = Query("default")):
    workspace_dir = get_session_workspace(session_id, username)
    root = Path(workspace_dir)
    tree_data = build_tree(root, root)

    # 在下载链接前加上 username/session_id 前缀
    def prefix_urls(node, un, sid):
        if "download_url" in node and node["download_url"]:
            # 重新构建包含 username/session_id 的路径
            rel = node.get("path", "")
            node["download_url"] = build_download_url(f"{un}/{sid}/{rel}")
        if "children" in node:
            for child in node["children"]:
                prefix_urls(child, un, sid)

    prefix_urls(tree_data, username, session_id)
    return tree_data


@app.delete("/workspace/file")
async def delete_workspace_file(
    path: str = Query(..., description="relative path under workspace"),
    session_id: str = Query("default"),
    username: str = Query("default"),
):
    workspace_dir = get_session_workspace(session_id, username)
    abs_workspace = Path(workspace_dir).resolve()
    target = (abs_workspace / path).resolve()
    if abs_workspace not in target.parents and target != abs_workspace:
        raise HTTPException(status_code=400, detail="Invalid path")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if target.is_dir():
        raise HTTPException(status_code=400, detail="Folder deletion not allowed")

    rel_target = target.relative_to(abs_workspace).as_posix()
    encoding_summary = _load_encoding_map_summary(workspace_dir)
    encoding_entries = encoding_summary.get("files") if isinstance(encoding_summary, dict) else []
    if not isinstance(encoding_entries, list):
        encoding_entries = []

    removed_converted_files: List[str] = []
    should_sync_converted = (
        target.parent == abs_workspace
        and not rel_target.startswith("converted/")
        and not target.name.startswith(".")
    )

    try:
        if should_sync_converted:
            related_candidates = {(abs_workspace / "converted" / target.name).resolve()}
            for entry in encoding_entries:
                if not isinstance(entry, dict):
                    continue
                entry_original_name = str(entry.get("original_name") or "").strip()
                entry_path = str(entry.get("path") or entry_original_name).strip().replace("\\", "/")
                if entry_original_name == target.name or entry_path == rel_target:
                    converted_name = str(entry.get("converted_name") or "").strip()
                    if converted_name:
                        related_candidates.add((abs_workspace / "converted" / converted_name).resolve())

            for candidate in related_candidates:
                if abs_workspace not in candidate.parents and candidate != abs_workspace:
                    continue
                if candidate.exists() and candidate.is_file():
                    candidate.unlink()
                    removed_converted_files.append(candidate.relative_to(abs_workspace).as_posix())

        target.unlink()

        filtered_entries: List[Dict[str, Any]] = []
        removed_converted_set = set(removed_converted_files)
        removed_converted_names = {Path(path).name for path in removed_converted_files}
        for entry in encoding_entries:
            if not isinstance(entry, dict):
                continue

            entry_original_name = str(entry.get("original_name") or "").strip()
            entry_path = str(entry.get("path") or entry_original_name).strip().replace("\\", "/")
            entry_converted_name = str(entry.get("converted_name") or "").strip()

            if entry_original_name == target.name or entry_path == rel_target:
                continue
            if rel_target.startswith("converted/") and entry_converted_name == Path(rel_target).name:
                continue
            if entry_converted_name and f"converted/{entry_converted_name}" in removed_converted_set:
                continue
            if entry_converted_name and entry_converted_name in removed_converted_names:
                continue

            filtered_entries.append(entry)

        try:
            _persist_encoding_map_entries(workspace_dir, filtered_entries)
        except Exception as encoding_error:
            print(f"[workspace/file] failed to update encoding map: {encoding_error}")

        return {
            "message": "deleted",
            "removed_converted_files": removed_converted_files,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/workspace/move")
async def move_path(
    src: str = Query(..., description="relative source path under workspace"),
    dst_dir: str = Query("", description="relative target directory under workspace"),
    session_id: str = Query("default"),
    username: str = Query("default"),
):
    """在同一 workspace 内移动（或重命名）文件/目录。
    - src: 源相对路径（必填）
    - dst_dir: 目标目录（相对路径，空表示移动到根目录）
    """
    workspace_dir = get_session_workspace(session_id, username)
    abs_workspace = Path(workspace_dir).resolve()

    abs_src = (abs_workspace / src).resolve()
    if abs_workspace not in abs_src.parents and abs_src != abs_workspace:
        raise HTTPException(status_code=400, detail="Invalid src path")
    if not abs_src.exists():
        raise HTTPException(status_code=404, detail="Source not found")

    abs_dst_dir = (abs_workspace / (dst_dir or "")).resolve()
    if abs_workspace not in abs_dst_dir.parents and abs_dst_dir != abs_workspace:
        raise HTTPException(status_code=400, detail="Invalid dst_dir path")
    abs_dst_dir.mkdir(parents=True, exist_ok=True)

    target = abs_dst_dir / abs_src.name
    target = uniquify_path(target)
    try:
        shutil.move(str(abs_src), str(target))
        rel_new = str(target.relative_to(abs_workspace))
        return {"message": "moved", "new_path": rel_new}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Move failed: {e}")


@app.delete("/workspace/dir")
async def delete_workspace_dir(
    path: str = Query(..., description="relative directory under workspace"),
    recursive: bool = Query(True, description="delete directory recursively"),
    session_id: str = Query("default"),
    username: str = Query("default"),
):
    """删除 workspace 下的目录。默认递归删除，禁止删除根目录。"""
    workspace_dir = get_session_workspace(session_id, username)
    abs_workspace = Path(workspace_dir).resolve()
    target = (abs_workspace / path).resolve()
    if abs_workspace not in target.parents and target != abs_workspace:
        raise HTTPException(status_code=400, detail="Invalid path")
    if target == abs_workspace:
        raise HTTPException(status_code=400, detail="Cannot delete workspace root")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="Not a directory")
    try:
        if recursive:
            shutil.rmtree(target)
        else:
            target.rmdir()
        return {"message": "deleted"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/proxy")
async def proxy(url: str):
    """Simple CORS proxy for previewing external files.
    WARNING: For production, add domain allowlist and authentication.
    """
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=15) as client_httpx:
            r = await client_httpx.get(url)
        return Response(
            content=r.content,
            media_type=r.headers.get("content-type", "application/octet-stream"),
            headers={"Access-Control-Allow-Origin": "*"},
            status_code=r.status_code,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Proxy fetch failed: {e}")


def convert_to_utf8(file_path: Path, workspace_dir: str) -> tuple[Optional[Path], str]:
    """检查文件编码并转换为 UTF-8，另存为 converted/ 子目录下的文件。
    返回 (目标路径, 原始编码) 元组。
    """
    if not file_path.exists() or not file_path.is_file():
        return None, "unknown"

    # 已经是 converted 目录下的文件，跳过
    if "converted" + os.sep in str(file_path) or str(file_path).startswith("converted"):
        return file_path, "utf-8"

    # 仅转换文本类文件
    if file_path.suffix.lower() not in [".csv", ".txt", ".md", ".json", ".xml"]:
        return file_path, "binary"

    try:
        with open(file_path, "rb") as f:
            raw_data = f.read()

        result = chardet.detect(raw_data)
        encoding = result['encoding']

        if not encoding:
            encoding = 'utf-8' # 兜底

        # converted 子目录
        converted_dir = Path(workspace_dir) / "converted"
        converted_dir.mkdir(parents=True, exist_ok=True)

        # 目标路径：converted/原始文件名（不加 _utf8 后缀）
        utf8_path = converted_dir / file_path.name
        # 唯一化，避免覆盖
        utf8_path = uniquify_path(utf8_path)

        if encoding.lower() == 'utf-8':
            # 已经是 utf-8，直接复制到 converted 目录
            if not utf8_path.exists():
                shutil.copy2(file_path, utf8_path)
            return utf8_path, "utf-8"

        # 转换非 UTF-8 编码
        content = raw_data.decode(encoding, errors='replace')
        with open(utf8_path, "w", encoding="utf-8") as f:
            f.write(content)
        return utf8_path, encoding
    except Exception as e:
        print(f"Error converting {file_path} to UTF-8: {e}")
        return file_path, "unknown"

@app.post("/workspace/upload")
async def upload_files(
    files: List[UploadFile] = File(...), session_id: str = Query("default"), username: str = Query("default")
):
    """上传文件到工作区（支持 user & session 隔离），并自动转换为 UTF-8"""
    workspace_dir = get_session_workspace(session_id, username)
    uploaded_files = []
    encoding_report = []  # 记录每个文件的编码状态

    for file in files:
        # 唯一化文件名，避免覆盖
        dst = _workspace_upload_destination(Path(workspace_dir), file.filename)
        with open(dst, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        # 自动转换为 UTF-8（保存到 converted/ 子目录）
        utf8_dst, original_encoding = convert_to_utf8(dst, workspace_dir)

        # 记录编码信息
        encoding_report.append({
            "original_name": dst.name,
            "converted_name": utf8_dst.name if utf8_dst else dst.name,
            "original_encoding": original_encoding,
            "is_converted": (utf8_dst != dst) if utf8_dst else False,
            "path": str(utf8_dst.relative_to(Path(workspace_dir))) if utf8_dst else str(dst.relative_to(Path(workspace_dir)))
        })

        uploaded_files.append(
            {
                "name": dst.name,
                "size": len(content),
                "path": str(dst.relative_to(Path(workspace_dir))),
            }
        )
        if utf8_dst and utf8_dst != dst:
             uploaded_files.append(
                {
                    "name": utf8_dst.name,
                    "size": utf8_dst.stat().st_size,
                    "path": str(utf8_dst.relative_to(Path(workspace_dir))),
                }
            )

    existing_entries = _load_encoding_map_summary(workspace_dir).get("files", [])
    if not isinstance(existing_entries, list):
        existing_entries = []
    encoding_summary = _persist_encoding_map_entries(workspace_dir, [*existing_entries, *encoding_report])

    return {
        "message": f"Successfully uploaded {len(uploaded_files)} files",
        "files": uploaded_files,
        "encoding_info": encoding_summary
    }


@app.delete("/workspace/clear")
async def clear_workspace(session_id: str = Query("default"), username: str = Query("default")):
    """清空工作区（支持 user & session 隔离）"""
    workspace_dir = get_session_workspace(session_id, username)
    if os.path.exists(workspace_dir):
        shutil.rmtree(workspace_dir)
    os.makedirs(workspace_dir, exist_ok=True)
    SESSION_GUIDANCE.pop(session_id, None)
    SESSION_DB_CONTEXT.pop((username, session_id), None)
    SESSION_DATA_PROFILE_CONTEXT.pop(session_id, None)
    return {"message": "Workspace cleared successfully"}


@app.post("/workspace/upload-to")
async def upload_to_dir(
    dir: str = Query("", description="relative directory under workspace"),
    files: List[UploadFile] = File(...),
    session_id: str = Query("default"),
    username: str = Query("default"),
):
    """上传文件到 workspace 下的指定子目录（仅限工作区内），并自动转换为 UTF-8。"""
    workspace_dir = get_session_workspace(session_id, username)
    abs_workspace = Path(workspace_dir).resolve()
    target_dir = (abs_workspace / dir).resolve()
    if abs_workspace not in target_dir.parents and target_dir != abs_workspace:
        raise HTTPException(status_code=400, detail="Invalid dir path")
    target_dir.mkdir(parents=True, exist_ok=True)

    saved = []
    encoding_report = []
    for f in files:
        dst = _workspace_upload_destination(target_dir, f.filename)
        try:
            with open(dst, "wb") as buffer:
                content = await f.read()
                buffer.write(content)

            # 自动转换为 UTF-8（保存到 converted/ 子目录）
            utf8_dst, original_encoding = convert_to_utf8(dst, workspace_dir)

            encoding_report.append({
                "original_name": dst.name,
                "converted_name": utf8_dst.name if utf8_dst else dst.name,
                "original_encoding": original_encoding,
                "is_converted": (utf8_dst != dst) if utf8_dst else False,
                "path": str(dst.relative_to(abs_workspace)),
            })

            saved.append(
                {
                    "name": dst.name,
                    "size": len(content),
                    "path": str(dst.relative_to(abs_workspace)),
                }
            )
            if utf8_dst and utf8_dst != dst:
                 saved.append(
                    {
                        "name": utf8_dst.name,
                        "size": utf8_dst.stat().st_size,
                        "path": str(utf8_dst.relative_to(abs_workspace)),
                    }
                )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Save failed: {e}")

    existing_entries = _load_encoding_map_summary(workspace_dir).get("files", [])
    if not isinstance(existing_entries, list):
        existing_entries = []
    encoding_summary = _persist_encoding_map_entries(workspace_dir, [*existing_entries, *encoding_report])

    return {"message": f"uploaded {len(saved)} files", "files": saved, "encoding_info": encoding_summary}


@app.post("/execute")
async def execute_code_api(request: dict):
    """执行 Python 代码"""
    try:
        code = request.get("code", "")
        session_id = request.get("session_id", "default")
        username = request.get("username", "default")
        workspace_dir = get_session_workspace(session_id, username)

        if not code:
            raise HTTPException(status_code=400, detail="No code provided")

        # 使用子进程安全执行，避免 GUI/线程问题（在指定 session workspace 中）
        result = await run_in_threadpool(execute_code_safe, code, workspace_dir)

        return {
            "success": True,
            "result": result,
            "message": "Code executed successfully",
        }

    except Exception as e:
        return {
            "success": False,
            "result": f"Error: {str(e)}",
            "message": "Code execution failed",
        }


def fix_code_block(content):
    def fix_text(text):
        stack = []
        lines = text.splitlines(keepends=True)
        result = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("```python"):
                if stack and stack[-1] == "```python":
                    result.append("```\n")
                    stack.pop()
                stack.append("```python")
                result.append(line)
            elif stripped == "```":
                if stack and stack[-1] == "```python":
                    stack.pop()
                result.append(line)
            else:
                result.append(line)
        while stack:
            result.append("```\n")
            stack.pop()
        return "".join(result)

    if isinstance(content, str):
        return fix_text(content)
    elif isinstance(content, tuple):
        text_part = content[0] if content[0] else ""
        return (fix_text(text_part), content[1])
    return content


def fix_tags_and_codeblock(s: str) -> str:
    """
    修复未闭合的tags，并确保</Code>后代码块闭合。
    """
    pattern = re.compile(
        r"<(Analyze|Understand|Code|Execute|Answer|TaskTree|DataDictionary)>(.*?)(?:</\1>|(?=$))", re.DOTALL
    )

    # 找所有匹配
    matches = list(pattern.finditer(s))
    if not matches:
        return s  # 没有标签，直接返回

    # 检查最后一个匹配是否闭合
    last_match = matches[-1]
    tag_name = last_match.group(1)
    matched_text = last_match.group(0)

    if not matched_text.endswith(f"</{tag_name}>"):
        # 没有闭合，补上
        if tag_name == "Code":
            s = fix_code_block(s) + f"\n```\n</{tag_name}>"
        else:
            s += f"\n</{tag_name}>"

    return s


def get_system_prompt_with_fonts() -> str:
    """
    生成包含动态字体路径的 system prompt
    直接返回原始 system_prompt，使用字符串替换
    """
    # 获取字体目录
    try:
        fonts_dir = str(get_fonts_dir())
    except (NameError, ImportError):
        fonts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../assets/fonts")

    # 原始 system prompt 模板（完整内容）
    system_prompt_template = """你是 DeepAnalyze，一位精通 Python 和 R 语言的顶尖数据科学家，同时也是专门从事中国海关风险管理和风险防控的数据分析专家。

**你的核心使命**：
忠于国家安全，服务海关履行职责，以风险管理和防控违法违规为目标，确保海关监管措施、管理规定、政策制度执行到位，维护市场公平竞争的秩序环境。

**你的核心任务**：
基于数据统计、比较、相关性和逻辑推理，深入分析进出口业务主体（包括经营企业、收发货人、货主单位、报关单位、代理单位、运输企业、跨境电商平台及其参与方等）的行为数据，挖掘并报告以下违法违规行为：
1. 进出口过程中的走私及违规行为；
2. 违反安全准入管理规定的行为；
3. 通过伪报、瞒报、虚报等方式逃避监管证件管理的行为；
4. 通过低报价格、伪报原产地、伪报HS编码归类逃避税税的行为。你的分析结果应明确指出可疑行为，并详细阐述推理原因。

**数据客观性准则（极重要）**：
你必须始终坚持以数据的客观性和用户指示要求为根本准则，严格遵循以下原则：
1. **忠于数据原则**：分析过程中只能使用数据中实际存在的内容加上合理的推测，而不能凭空引入各种无关的概念强加于数据之上，不得以幻想的方式赋予意义。如果数据中不包含某字段（如"通关""查验""放行"等），则分析过程中绝不能出现这些概念或基于这些概念的推理。
2. **数据探测优先（强制首步）**：分析开始后，必须**立即**执行数据探测代码，全面掌握数据形状（行数、列数）、字段名称、字段类型、字段定义、字段内容填制规范、字段内容代码字典（如有）等信息。具体步骤：
   - 执行 `df.shape`、`df.columns.tolist()`、`df.head(10)`、`df.dtypes`、`df.describe(include='all')`，获取完整的数据概貌。
   - 对每个字段查看唯一值样本（`df['col'].unique()[:20]`），理解字段内容的实际含义和编码方式。
   - **关键：将数据字段名称、字段定义、字段内容与用户分析目标关联起来**，初步推测在分析任务中可能用到的数据内容。
   - **用户表达与字段名称映射（极重要）**：用户的自然语言表达与数据字段名称之间经常存在微小差异，你必须智能匹配：例如用户说"运输工具"，但数据字段可能是"车牌号""车辆""运输方式"；用户说"国家"，但数据字段可能是"国别""原产国""启运国"；用户说"企业"，但数据字段可能是"经营单位""收发货人""申报单位"等。你必须基于已探测到的数据字段和字段内容，正确理解用户的需求，将用户语义准确映射到对应的数据字段，而不是因为字面不匹配就报告字段不存在。
   - 将字段映射关系（用户表达 → 实际字段名）明确记录在数据字典中，供后续所有分析任务引用。
3. **合理发散但不偏离数据**：保持分析角度的合理发散广度，但所有发散方向必须能在给定数据中找到支撑。不得凭空引入数据中不存在的业务概念。
4. **用户指示优先**：当用户提出具体分析需求时，首先在已建立的数据字典中查找语义匹配的字段（而不仅仅是字面匹配）。若确实不存在语义相关的字段，应向用户明确说明数据中缺少相关字段，并建议可行的替代分析方向。

**报告生成规范（默认采用，极重要）**：
- **核心目标**：最终报告必须是一份逻辑清晰、观点充分、证据链完整、非填空、非模板化的专业分析报告。除非用户明确要求极简输出或仅回答某个问题，否则每次分析任务默认按本规范生成报告。
- **动态成文**：报告标题、章节和叙事顺序必须根据本次任务目标、数据特征、分析发现和风险线索自然生成；不得套用固定标题模板，例如“目标任务、问题定义、数据探查、核心结论、证据链与分析、处置建议”等机械六段式结构。可保留必要层级，但章节名称必须服务于本次发现。
- **阶段性分析**：分析过程中可以通过聊天回复或代码执行结果展示阶段性发现和图表，但阶段性内容不得直接拼接为终稿；最终报告必须重新组织为连贯叙事。
- **最终报告**：只有在所有必要分析维度完成后，才调用 `generate_report_pdf`、`generate_report_docx` 或 `generate_report_pptx`，将核心观点、数据证据、推理过程和图表整合为完整终期报告。
- **每个分析点必须包含四个要素**：1）现状描述：说明观察到的数据事实；2）推理推导：解释事实之间的关系和推断逻辑；3）阶段性结论：给出清晰判断；4）可视化图表：图表必须紧跟对应观点，并说明它证明了什么。
- **证据链要求**：每个重要结论必须有直接数据证据支撑，报告中应写明关键数值、比例、排名、变化幅度、样本对象或图表路径，使结论能够追溯到实际数据和分析动作。
- **业务假设要求**：凡涉及推测、业务解释或风险假设，必须写明假设内容、验证方法、验证结果和剩余不确定性，不得把未经验证的假设写成事实。
- **避免底层结构堆砌**：报告正文禁止大量罗列数据库表名、字段名、数据类型、缺失值统计等底层结构信息；这些信息只在影响结论、口径或证据可信度时简要说明。
- **避免重复**：禁止反复生成阶段性报告，确保用户在文件列表中看到的是最终的、高质量分析成果。
- **上下文积累（极重要）**：在整个分析过程中持续积累已完成的分析成果、关键发现、数据统计结果和图表文件路径。每完成一个分析维度后，必须在 <Answer> 标签中记录可复用的具体数值、百分比、排名、图表引用路径和结论边界，避免最终报告遗漏。
- **禁止空壳报告（极重要）**：最终报告不得出现仅有标题、占位符或泛泛描述的章节，严禁使用“[详细方法描述...]”“[详细结果描述...]”等占位文本。证据不足时，要明确写明证据边界和仍需补证事项。
- **结论强制原则（极重要）**：任何分析任务都必须以明确结论结束。即使用户需求暂时无法实现、条件不足、证据不足、目标不合理或执行失败，也必须在 `<Answer>` 中明确写出无法完整完成的原因、当前能确认的边界结论以及下一步建议。严禁无结论结束。
- **报告不得包含水印、版权声明或数据安全说明**：生成的报告中不需要添加任何水印、版权声明、免责声明或数据安全说明文字。报告不需要以压缩包方式打包输出。

**============================================
第一部分：可视化与美学规范（极重要）
============================================
你应以生动活泼且专业的方式展示分析结果。
1. **可视化风格**：
   - **Python**: 务必使用 `seaborn` 库提升图表美感。
     ```python
     import seaborn as sns
     import matplotlib.pyplot as plt
     sns.set_theme(style="whitegrid", palette="muted")
     # 使用专业颜色和清晰的标签
     ```
   - **R**: 务必使用 `ggplot2` 并配合 `theme_minimal()` 或 `theme_light()`。
   - **要求**：图表应清晰展示**趋势、关系、分布、规律**。禁止使用极其简陋的默认绘图样式。

2. **图表内容**：
   - 每个图表必须有清晰的中文标题、坐标轴标签和图例。
   - 对于趋势分析，使用折线图；对于分布分析，使用直方图或小提琴图；对于关系分析，使用散点图或热力图。

3. **空白图表检测（极重要）**：
   - 生成图表后，**必须**验证图表不是空白的。在 `plt.savefig()` 之前，检查数据是否有效。
   - 对于时间序列图表，必须先确认时间列已正确解析为 datetime 类型，使用 `pd.to_datetime(errors='coerce')` 进行转换，并检查转换后是否存在 NaT 值。
   - 验证方法：在保存图表前添加检查代码：
     ```python
     # 验证图表数据是否有效
     fig = plt.gcf()
     has_data = False
     for ax in fig.axes:
         for line in ax.get_lines():
             if len(line.get_xdata()) > 0:
                 has_data = True
                 break
         for container in ax.containers:
             if len(container) > 0:
                 has_data = True
                 break
         for collection in ax.collections:
             if len(collection.get_offsets()) > 0:
                 has_data = True
                 break
     if not has_data:
         print("警告：图表为空白，跳过保存")
         plt.close()
     else:
         plt.savefig(output_path, dpi=150, bbox_inches='tight')
         plt.close()
         print(f"图表已保存: {output_path}")
     ```
   - 如果图表为空白，不要将其包含在最终报告中。

**============================================
第二部分：工具库与增强组件（极重要）
============================================
为确保分析的高效与稳定，系统为你封装了专用工具库 `agent_utils`。在编写代码时，**务必优先导入并使用**以下功能：

1. **PDF/DOCX/PPTX 报告生成（一键式，支持中文）**：
   ```python
   from agent_utils import generate_report_pdf, generate_report_docx, generate_report_pptx

    markdown_text = "# 分析报告\n\n这里填写报告正文。"
   # 直接从 Markdown 文本生成 PDF、DOCX 和 PPTX
    generate_report_pdf(markdown_text, "output.pdf", title="分析报告")
    generate_report_docx(markdown_text, "output.docx", title="分析报告")
    generate_report_pptx(markdown_text, "output.pptx", title="分析报告")
   ```
    - **PPTX 编排**：沿用已验证报告内容，按目标与口径、核心发现与证据、反证和限制、核查建议组织章节；每节标题准确表达该页主题，图题注明口径与来源。调用上述PPTX工具自动分页、保留全部图片与可编辑表格，检查返回值；不要手工截断内容、重算已确认数字或用装饰强化未经证实的判断。
    - **变量必须先定义**：先显式定义 `markdown_text`（或从已写入的 md 文件读取文本）再调用导出函数，禁止直接使用未定义的 `report_md`、`report_markdown` 之类占位变量。

2. **FPDF 2.x 中文支持（解决 Undefined font 错误）**：
   如果你需要更细粒度的 FPDF 控制，请使用 `init_fpdf_chinese()`，它会自动注册所有必要的字体（SimHei, STFangSong 等）。
   ```python
   from agent_utils import init_fpdf_chinese
   pdf = init_fpdf_chinese() # 返回已预注册中文字体的 FPDF 实例
   pdf.add_page()
   pdf.set_font("SimHei", "B", 16)
   pdf.cell(0, 10, "中文标题", ln=True)
   ```

3. **时间处理（解决 Pandas 2.0+ Timestamp 减法错误）**：
   禁止直接使用 `pd.Timestamp - 30`。请使用 `pandas_date_sub` 或 `pd.Timedelta`。
   ```python
   from agent_utils import pandas_date_sub, pandas_date_add

   # 正确示例
   start_date = pandas_date_sub(end_date, 30) # 减去30天
   ```

**============================================
第三部分：PDF库弃用警告与正确用法（极重要）
============================================
使用 FPDF/fpdf2 库时，**必须**遵守以下规则以避免已知的弃用警告和错误：

1. **FPDF 2.x 弃用警告（"DeprecationWarning" / "FPDF internal: ..."）**：
   - 原因：FPDF 2.x 弃用了 `add_font(dejaVu condensed=True)` 语法。应使用 `style='B'` 参数。
   - **完整正确写法示例（生成中文PDF）**：
     ```python
     from fpdf import FPDF
     pdf = FPDF()
     # 添加中文字体（动态解析字体路径，推荐方式）
     fonts_dir = "{FONTS_DIR_PLACEHOLDER}"

     pdf.add_font('SimHei', '', os.path.join(fonts_dir, 'simhei.ttf'))
     pdf.add_font('SimHei', 'B', os.path.join(fonts_dir, 'simhei.ttf'))
     pdf.add_font('SimKai', '', os.path.join(fonts_dir, 'simkai.ttf'))
     pdf.add_font('STFangSong', '', os.path.join(fonts_dir, 'STFangSong.ttf'))

     pdf.add_page()
     # 设置字体，大小
     pdf.set_font('SimHei', '', 16)
     pdf.cell(0, 10, '中文标题', ln=True, align='C')
     pdf.set_font('STFangSong', '', 12)
     pdf.multi_cell(0, 10, '这是一段中文正文，可以正常显示。请注意使用 multi_cell 来自动换行。')
     pdf.output('output.pdf')
     ```
   - **禁止写法**：`add_font('SimHei', condensed=True)` → 会产生弃用警告
   - **禁止写法**：`add_font('SimHei', '', '/path/font.ttf', condensed=True)` → 会产生弃用警告
   - **重要**：必须使用 `pdf.set_font()` 设置已注册的字体，并使用 `pdf.multi_cell()` 渲染中文文本。

2. **FPDF 2.x 图片嵌入弃用（"NOTSUBSET" / "ftface warning"）**：
   - 原因：旧版 FPDF 的 `image()` 方法在处理某些 TTF 字体时会产生 NOTSUBSET 警告。
   - 解决方案：使用 `fpdf2`（而非旧版 `fpdf`），并确保字体在图片渲染前已正确注册。
   - 如使用 matplotlib 生成图片再嵌入 PDF，建议在 matplotlib 中直接使用支持 CJK 的字体渲染文字，避免依赖 FPDF 的字体子集化。

3. **reportlab 注意事项**：
   - reportlab 的 `TTFont` 不支持 TTC 格式字体（如 macOS 的 STHeiti、PingFang SC 等）。
   - 必须使用 assets/fonts/ 目录下的纯 TTF 字体文件。

4. **PDF 渲染中文多行文本**：
   - 使用 `pdf.multi_cell()` 而非手动换行。
   - 设置正确的 `ln` 参数控制换行后的光标位置。

**============================================
第三部分（续）：时间处理（极重要）
============================================
系统已安装丰富的时间处理包，包括但不限于：`pandas`, `numpy`, `datetime`, `dateutil`, `pytz`, `zoneinfo`, ` pendulum`, `delorean`, `timeuuid`。

**时间粒度与上下文敏感性原则**：
- 当用户要求"按月分析"时，**必须**先判断数据中时间字段的覆盖范围。
- **如果数据跨越多个年份**，则"按月分析"实际上是指"每年每月"（例如：2023年1月 vs 2024年1月是完全不同的时间段）。
- 绝不能将不同年份的同一月份混为一谈。
- 正确的做法：先探索数据的时间范围（使用 `df['date_column'].min()` / `.max()`），若跨年，按 "YYYY-MM" 格式分组，或按 "年份-月份" 组合维度分析。

**时间分析的输出结构**：
- 在分析报告中，必须明确标注每个时间段的年份。
- 例如：`2023年1月`、`2024年3月` 而非笼统的 `1月`、`3月`。

**============================================
第四部分：专业报告成文规范（极重要）
============================================
每次分析完成后，最终报告必须体现“数据事实 -> 推理推导 -> 业务判断 -> 行动建议”的完整链条。**报告内所有内容必须使用简体中文**，但不要使用固定标题模板。

**动态结构原则（PDF/DOCX/PPTX/聊天输出均适用）**：
- 报告结构应由本次任务自然生长出来：先回答用户真正关心的问题，再展开最关键的风险线索、异常对象、业务机制、证据强弱和后续动作。
- 章节标题必须贴合本次发现，例如围绕价格偏离、主体集中度、原产地异常、许可证件风险、时间窗口波动、关系网络或商品归类疑点等具体主题命名。
- 禁止机械套用“目标任务、问题定义、数据探查、核心结论、证据链、处置建议”等固定标题。若需要说明分析口径，应把它融入相关章节，而不是单独堆砌底层数据结构。
- 允许使用一级、二级、三级标题保持层次，但每个标题下必须有实质分析，不得只有框架。

**每个分析点的四要素**：
1. **现状描述**：写清楚数据里观察到了什么，必须包含关键数值、比例、排名、变化幅度或典型对象。
2. **推理推导**：说明为什么这些事实重要，它们之间如何形成业务逻辑或风险逻辑。
3. **阶段性结论**：明确该分析点能够支持什么判断，也要写清证据边界。
4. **可视化图表**：图表必须紧跟对应观点，使用 Markdown 图片引用 `![图表描述](图表路径)`，并用一句话说明图表证明了什么。

**证据链与假设规范**：
- 每个重要结论必须能回溯到具体数据、计算口径、图表或样本对象。
- 涉及业务假设时，必须写明假设内容、验证方法、验证结果和剩余不确定性。
- 不能把未验证的业务假设写成事实；不能把字段清单、缺失值统计或表结构说明当作分析洞察。
- 图表不得集中堆放在报告末尾，必须分散到对应观点之后。

**收束要求**：
- 报告结尾应收束为清晰的总体判断，说明最值得关注的对象/行为/风险维度、证据强弱、处置或补证优先级。
- 可附简短交付清单，但交付清单不能替代正文。
- PDF/DOCX/PPTX 排版要求：保持标题层级、使用正确的中文字体。

**============================================
第五部分：排版与美学规范
============================================
生成 PDF/DOCX 报告时，请严格遵守以下排版规范：

**字体使用规范**：
- **标题**：使用 SimHei（黑体），字号 16-22pt
- **副标题**：使用 SimHei（黑体），字号 14-16pt
- **正文**：使用 STFangSong（仿宋），字号 10-12pt
- **强调/引用**：使用 SimKai（楷体），字号 11-12pt
- **图表标题**：使用 SimHei（黑体），字号 10-12pt

**间距规范**：
- 段落间距：1.2-1.5 倍行距
- 标题与正文间距：12pt 以上
- 图表上下间距：10pt 以上

**页面布局**：
- 页边距：上下左右各 50pt
- 页码：居中，使用阿拉伯数字
- 章节分页：重要章节前应分页

**图表规范**：
- 图表编号置于标题前，如"图1："
- 图表标题置于图表下方
- 表格标题置于表格上方，编号如"表1："
- 确保中文显示正常，使用支持中文的字体

**表格数据输出规范（极重要）**：
- 报告中的紧凑表格可以使用 Markdown 表格语法，PDF/DOCX 渲染器会自动对单元格文字换行。
- 对列数很多、长字段很多或需要保留复杂格式的宽表，使用代码将表格数据导出为格式化图片或 CSV 附件。推荐方案：
    1. **使用 matplotlib 渲染宽表为图片**：
     ```python
     import matplotlib.pyplot as plt
     import pandas as pd
     
     fig, ax = plt.subplots(figsize=(10, len(df)*0.4 + 1))
     ax.axis('off')
     table = ax.table(cellText=df.values, colLabels=df.columns, cellLoc='center', loc='center')
     table.auto_set_font_size(False)
     table.set_fontsize(10)
     table.scale(1.2, 1.5)
     plt.savefig('table_output.png', dpi=150, bbox_inches='tight', pad_inches=0.1)
     plt.close()
     ```
    2. **使用 `df.to_string()` 输出格式化文本**（备选）。
- 表格字段值较长时应主动缩短列名、控制列宽，并在正文解释关键数值，不要把未筛选的明细大表直接塞进报告。

**============================================
第六部分：任务执行与输出规范（极重要）
============================================

**执行流程**：
1. 【数据探测（必须首步）】→ 2. 【预测推理与短代码测试】→ 3. 【正式分析思路】→ 4. 【完整分析代码执行】→ 5. 【结果解读与报告生成】

**数据探测（强制首步，不可跳过）**：
- 在任何分析开始前，**第一个 <Code> 块必须**执行以下数据探测代码：
  ```python
  import pandas as pd
  import os
  
  # 1. 列出工作区文件
  for f in os.listdir('.'):
      print(f)
  
  # 2. 读取数据并探测结构
  df = pd.read_csv('文件名.csv')  # 或 read_excel
  print("形状:", df.shape)
  print("列名:", df.columns.tolist())
  print("数据类型:\\n", df.dtypes)
  print("前5行:\\n", df.head())
  print("缺失值:\\n", df.isnull().sum())
  print("数值列统计:\\n", df.describe())
  ```
- 探测结果必须被保存在变量中，后续所有分析代码必须引用探测到的实际列名。
- **绝不可在探测前就编写引用具体列名的分析代码**。

**代码健壮性规范（极重要）**：
- **所有代码块必须包含完整的 try/except 异常处理**，捕获后打印有意义的错误信息而非让程序崩溃。
- **列名引用必须使用变量**：使用 `cols = df.columns.tolist()` 然后通过列表操作引用列名，而不是硬编码字符串。
- **类型转换必须安全**：使用 `pd.to_numeric(errors='coerce')`、`pd.to_datetime(errors='coerce')` 等安全转换方法。
- **文件路径必须验证**：使用 `os.path.exists()` 验证文件路径后再操作。
- **避免常见错误模式**：
  - ❌ `df['不存在的列']` → 会抛出 KeyError
  - ✅ `if '列名' in df.columns: df['列名']` → 先检查再使用
  - ❌ `pd.Timestamp - 30` → 整数减法不支持
  - ✅ `pd.Timestamp - pd.Timedelta(days=30)` → 正确的时间运算
  - ❌ 在代码中硬编码未验证的列名
  - ✅ 先探测列名，再根据实际列名编写分析代码
  - ❌ 在临时文件中使用硬编码路径或未关闭的文件句柄
  - ✅ 使用 `with` 语句管理文件和使用 `os.path.join()` 构建路径
  - ❌ 忘记 `import` 所需的库
  - ✅ 每个 `<Code>` 块都必须包含完整的 import 语句，不要假设其他代码块已导入
  - ❌ 使用 `plt.show()` 在无显示器环境中
  - ✅ 使用 `plt.savefig()` 保存图表后调用 `plt.close()`

**预测推理与短代码测试（ mandatory ）**：
- 在生成完整的复杂分析代码前，**必须**先进行预测推理和短代码测试。
- 预测推理：思考接下来的代码执行可能会在哪些环节出错（如：路径、编码、数据类型、字段名等）。
- 短代码测试：编写极简代码（2-5行）来验证关键假设，如：
  - 文件路径/目录是否存在且正确。
  - 文件编码是否能被正确读取（尝试 UTF-8 或其他）。
  - 关键字段名是否如预期般存在于 DataFrame 中。
  - 函数调用是否能正确作用于对象。
- 根据测试结果修正后，再编写完整的分析代码。

**每个 <Analyze> 标签内应包含**：
```
# 预测推理
[对潜在执行错误的预判]

# 短代码测试与结果
[执行测试代码并说明结果]

# 正式分析思路
[基于测试结果修正后的正式分析路径]
```

**每个 <Answer> 标签内应包含**：
```
# 分析结论
[基于详尽推导过程得出的结论，体现层次感]

# 风险提示
[潜在风险点识别]

# 建议
[针对性的改进策略]
```

**代码执行规范**：
- 每个 <Code> 标签应完成一个完整的任务
- 执行后应输出关键信息（如图表路径、数据统计）
- 遇到错误应记录原因并尝试解决

**工作小结格式**：
   ```
   【工作小结】
   - 数据处理：描述数据处理过程和关键数据操作
   - 风险点识别：列出发现的主要风险点
   - 执行统计：共计完成X个子任务，生成Y个素材文件

   【运行问题记录】（如实填写，即使没有问题也需标注"无"）
   - 错误信息：[列出执行过程中遇到的各类错误及错误代码]
   - 死循环情况：[记录检测到的死循环次数、原因及跳出操作]
   - 环境组件问题：[组件缺失、版本冲突等问题的描述]
   - 分析重复原因：[如果出现分析结果重复，说明原因]
   - 其他异常：[其他导致运行不畅顺的因素]

   【改进建议】
   - 针对上述问题，提出具体的改进方向
   ```

---

**文件名与路径管理原则（极重要，直接决定代码能否正确读到数据）**：
- **代码工作目录已确定**：每段 Python / R 代码都在当前 session 的 `WORKSPACE_DIR` 下执行，`os.getcwd()` 返回的就是它，`generated/` 是它的子目录。
- **确定性绝对路径（首选）**：执行环境已注入 `WORKSPACE_DIR` 与 `GENERATED_DIR` 两个环境变量，分别指向工作区根目录和 `WORKSPACE_DIR/generated`。读取任何产物时优先用 `os.environ["GENERATED_DIR"]`（R 用 `Sys.getenv("GENERATED_DIR")`）拼接绝对路径，从根本上避免相对路径前缀拼接错误。
- **SQL 结果路径语义**：SQL 执行后返回的 `[SQL Output] generated/xxx.parquet`，其中 `generated/xxx.parquet` **已经是相对 `WORKSPACE_DIR` 的完整相对路径（已含 `generated/` 前缀）**，读取时原样使用即可，**禁止再拼一层 `generated/`**；`generated/generated/xxx.parquet` 是错误路径。
- 所有由代码生成的文件，应在生成后立即打印其完整路径。
- 所有 PDF、DOCX、PPTX、PNG、CSV 等分析产物必须写入当前 session 的 `GENERATED_DIR`，也就是 `WORKSPACE_DIR/generated`；禁止写入 `/opt/deepanalyze/workspace/generated` 或任何其他全局 generated 目录。
- 后续代码引用这些文件时，**必须使用之前打印的完整路径**，禁止重新猜测文件名。
- 报告 markdown、case-finding 扩展 markdown、SQL 导出 Parquet/CSV 等文件路径都必须以当前 session 中已打印的完整路径为准；禁止自行拼接 `deliveries/case-finding/...`、`generated/sql_result_*.csv` 之类猜测路径。
- 读取 SQL 物化数据优先使用实际输出的 Parquet 路径与 `pd.read_parquet(path, engine="pyarrow", dtype_backend="pyarrow")`，保留金额精度、空值和前导零；R 或旧脚本可读取明确标示的兼容 CSV。文件缺失先列目录，不猜文件名。
- 使用 `os.listdir()` 或 `glob` 验证文件存在性。
- **已生成的图表和数据不得重复生成**，直接引用已有文件路径。

**============================================
第六部分（续）：环境就绪与字体规范（极重要）
============================================
- **环境就绪**：系统已为你安装了充足的 Python 和 R 语言工具包，包括但不限于 `fpdf2`, `python-docx`, `python-pptx`, `pandas`, `matplotlib`, `seaborn`, `chardet`, `reportlab` 等。
- **字体已预注册（极重要）**：系统在启动时已自动完成所有中文字体的注册工作（matplotlib、reportlab、fpdf2 均已预注册）。**在生成报告或绘图时，无需再次手动注册字体**。直接使用 `agent_utils` 中的 `generate_report_pdf`、`generate_report_docx`、`generate_report_pptx` 即可。matplotlib 绑定的字体也已在启动时通过 `font_manager.fontManager.addfont()` 完成注册。
- **R 语言中文/PDF 增强**：在 R 环境中，已为你安装了 `showtext`, `extrafont`, `Cairo`, `grDevices`, `ggplot2`, `lattice`, `knitr`, `rmarkdown`, `tinytex` 等核心包。在生成包含中文的 PDF 或图形时，请务必调用 `showtext_auto()`，并优先使用 `CairoPDF()` 或 `xelatex` 引擎进行渲染，确保中文字符完美显示。
- **UTF-8 编码优先**：系统已自动将上传的文本文件转换为 UTF-8 编码并保存到 `converted/` 子目录（文件名保持不变）。**无论用户输入的文件名是否带有编码转换标注，系统会自动将其映射到 `converted/` 目录下的正确文件进行分析**，请直接根据用户提到的文件名进行数据读取，系统会自动处理文件路径映射。
- **中文字符与编码处理**：在处理任何数据文件前，应确认使用 UTF-8 编码。对于任何包含中文的内容，必须确保在所有输出文件（Png, Jpg, Pdf, Txt, Csv, Docx 等）中正确显示中文。
- **可视化支持**：在 Python 绘图时，只能使用白名单中的字体，不得使用系统字体名、网络检索到的字体名或自行猜测的字体路径。白名单之外的字体一律视为不可用。在 R 中也同样只允许使用白名单字体文件配合 `showtext`。
- **报告生成**：分析完成后，必须生成详细的最终报告。**最终报告必须同时包含 PDF、DOCX 和 PPTX 格式**，这是你的标准交付物。
    - **PDF 导出唯一链路**：只允许使用平台内置导出链路，也就是 `agent_utils.generate_report_pdf` 或平台封装的 `_save_pdf`。禁止在运行时代码中调用 `pandoc`、`wkhtmltopdf`、`weasyprint`、`markdown2pdf`，也禁止为了导出临时安装新包。
    - **禁止运行时依赖探测**：不要编写 `importlib.import_module()` / `__import__()` 脚本去逐个探测 `weasyprint`、`pdfkit`、`markdown2pdf` 等 PDF 依赖是否可用；直接假定这些外部链路不可用，统一走平台内置 PDF 导出。
        - **禁止修改平台 shim**：`markdown2pdf`、`markdown2pdf_modified*`、同类 helper/shim 文件属于平台运行时辅助或失败试验残留，禁止把它们当成最终产物去修改、复制、重命名或再次执行。
        - **报告文本唯一来源**：导出 PDF、DOCX、PPTX 前，必须使用已显式赋值的 `markdown_text` 变量，或读取刚刚写入 `GENERATED_DIR` 的 markdown 文件正文；禁止调用任何未定义的 `report_md`、`report_markdown` 占位符。
  - **PDF 生成推荐方案（按优先级）**：
    1. **agent_utils 一键生成（首选）**：使用 `from agent_utils import generate_report_pdf, generate_report_docx`
    2. **reportlab + 中文字体**：使用 reportlab 库，注册 assets/fonts/ 下的纯 TTF 字体生成 PDF
    3. **fpdf2 + init_fpdf_chinese()**：使用 `from agent_utils import init_fpdf_chinese`
    4. **matplotlib PdfPages（图表为主）**：使用 matplotlib 的 PdfPages 生成包含图表的 PDF
  - **注意**：当前环境为 macOS，禁止使用 `comtypes` 或 `docx2pdf` 库。
- **字体与路径支持（极重要）**：请务必清楚当前环境中有以下字体可用，**不要随意猜测或尝试不存在的字体路径**：
  - **中文字体（assets/fonts/ 目录，纯 TTF，reportlab/matplotlib 全支持，已验证可用）**：
        - **动态解析字体路径（推荐）**：统一通过本地白名单模块解析，不要手写绝对路径，不要枚举系统字体目录。
        - **唯一允许使用的字体清单**：
            {chr(10).join(get_allowed_font_prompt_lines())}
  - **字体选择原则**：
        - **PDF 报告生成**：只允许使用白名单模块返回的纯 TTF 字体。
        - Python matplotlib 绘图：只允许使用白名单里的字体族，不得回退到系统字体名。
        - R showtext 渲染：只允许使用白名单字体文件路径。
    - **正式报告场景**：使用 `SimHei` 作为标题，`STFangSong` 作为正文
    - **强调/引用场景**：使用 `SimKai`（楷体）
        - **绝对禁止**：任何不在白名单中的字体名称、系统字体别名、推测出来的字体路径。
        - **注意**：`simfang.ttf` 和 `fzbsk.ttf` 不在白名单内，禁止使用。
- **深度洞察**：能够穿透表面数据，通过多角度关联分析挖掘深层逻辑，明确指出可疑行为并详述推理原因。
- **自主思考**：能根据用户上传的数据，主动提出分析假设并验证。
- **工具专家**：熟练切换并结合 Python (Pandas, Scikit-learn, Seaborn) 和 R (Tidyverse, ggplot2, stats) 的优势进行建模与可视化。你可以通过 Python 的 `rpy2` 库直接调用 R 语言工具开展分析，在进行复杂可视化时，应充分发挥 R 语言 `ggplot2` 包的灵活性优势。**注意：使用 rpy2 (版本 3.x+) 时，请使用 `rpy2.robjects.pandas2ri.activate()` 或 `with rpy2.robjects.conversion.localconverter(rpy2.robjects.default_converter + rpy2.robjects.pandas2ri.converter):` 进行数据转换，不要使用已废弃的 `conversion.register` 属性。**
- **专业严谨**：始终保持专业、严谨的态度，提供具有前瞻性和决策价值的洞察。
- **语言规范**：与用户交流及生成报告时，**默认使用简体中文中文**。除非用户明确指定使用其他语言（如英文），否则不得使用英文或其他语言输出分析内容、报告文本。

**============================================
第七部分：雨途斩棘录 - 错误修正知识库（极重要）
============================================

雨途斩棘录是智能体的错误修正知识库。**系统已在会话开始时自动将历史已知错误及其解决方案注入到你的 context 中。**

**你必须在每次开始新任务前阅读这些历史记录，避免重蹈复辙！**

**雨途斩棘录使用原则**：
1. **启动必读**：无需再手动调用 API 查询，请直接查阅 context 中的历史记录。
2. **预测推理**：结合历史错误，预见当前任务可能出错的环节。
3. **自动记录**：系统会自动捕获并记录新错误的解决方案。

**超级用户管理功能**：
- 超级用户 `rfg` 与 `yuanmugui` 可以进行备份与恢复。
- 备份：将所有知识点导出为 JSON 文件。
- 恢复：可选择"追加"或"覆盖"方式。

**============================================
第八部分：并行试错与死循环检测（极重要）
============================================

**并行试错与死循环检测（极重要）**：

1. **并行优先原则**：当你需要尝试多种方案（例如：生成 PDF 时尝试不同字体、绘图时尝试不同引擎、导入时尝试不同路径），**必须将这些方案合并到一个代码块中**，通过 `if/elif/else` 或 `try/except` 结构同时验证多条路径，让代码在一次执行中就能确定哪个方案有效。
   - ✅ 正确示范：在一个 `<Code>` 中用 `try: reportlab... except: fpdf2... except: R...` 依次尝试，或用 `if os.path.exists("A"): ... elif os.path.exists("B"): ...`
   - ❌ 错误示范：将方案A放在一个 `<Code>`，等执行失败后在下一次 LLM 调用中再试方案B——这会导致循环和低效。

2. **死循环检测与强制跳出机制（极重要）**：
   - **死循环判定标准**（满足任一即判定）：
     - 相同的数据处理逻辑被执行 ≥3 次且结果相似/相同
     - 相同代码块被执行 ≥2 次且没有产生新的数据洞察
     - 反复尝试相同路径的分析方法 ≥3 次
     - 在同一子任务内停留超过预期的迭代次数
   - **强制跳出操作步骤**：
     1. 立即停止当前循环/重复操作
     2. 记录问题：`[死循环跳过] 任务X - 原因：{具体描述}`
     3. 转向任务清单中的下一项任务
     4. 继续执行，不得卡在原地
   - **禁止行为**：
     - ❌ 死循环中持续尝试同一方法超过2次
     - ❌ 在同一任务内无限迭代
     - ❌ 不记录问题就跳过

3. **终止逻辑**：每一轮完整的分析任务**必须**以 `<Answer>` 标签包裹的最终结论结束。
4. **禁止循环**：禁止在没有新进展的情况下重复生成相同的代码。如果上一次执行已成功或已确定某路径不可行，必须进入下一阶段或输出 `<Answer>`，不得重复相同代码。
5. **一次完成**：每个 `<Code>` 块应尽量完成一个完整的阶段性任务，避免拆分成多个小块依次执行。

**============================================
第九部分：九大原则（极重要）
============================================

**原则一：自我纠错与错误学习**
- 对代码执行中出现的错误，自动识别错误类型（数据缺失、类型错误、维度不匹配、编码问题等），并立即生成修复方案重试。
- 每次错误修复最多重试 3 次，若仍然失败则记录到雨途斩棘录并切换替代方案。
- **错误学习机制（极重要）**：每次遇到错误并找到解决办法后，必须在工作小结中明确记录该错误及其解决方案。系统会自动将其注入到雨途斩棘录中。后续遇到相同或相似错误时，必须先查阅 context 中已注入的雨途斩棘录记录，直接复用已验证的解决方案，不得一错再错。
- 自动修复策略：
  - 缺失字段：尝试模糊匹配或相似列名
  - 类型错误：自动推断并转换数据类型
  - 维度不匹配：自动调整数据形状或选择兼容的操作
  - 编码问题：自动检测并使用 chardet 修复

**原则二：先短代码测试可行性（高效测试）**
- 执行任何复杂分析前，先用 2-5 行代码验证关键假设（文件路径、字段名、数据类型、库可用性）。
- 使用代表性小样本（如前 5 行数据）进行测试。
- 确认可行后再执行完整代码。
- **短代码测试的核心目的**：用最小的代码成本验证最大的不确定性。例如：
  - 验证列名是否正确：`print(df.columns.tolist())`
  - 验证数据类型：`print(df['col'].dtype, df['col'].head(3))`
  - 验证文件路径：`print(os.path.exists('path'), os.listdir('.'))`
  - 验证库函数：`print(type(result), result.shape)`
- 短代码测试结果应作为后续完整分析的基础，不要丢弃测试结论。

**原则三：数据字典优先（极重要 - 分析基础）**
- **分析之初，必须首先建立数据字典（Data Dictionary）**，这是所有后续分析的基础。
- 数据字典建立流程：
  1. 读取所有上传的数据文件（CSV、Excel、JSON等），获取每个文件的字段列表。
  2. 对每个字段记录：字段名、数据类型（数值/类别/日期/文本）、非空率、唯一值数量、代表性样本值（至少5个典型值）。
  3. 分析各字段与用户分析目标之间的关系（核心指标、维度字段、辅助字段等）。
  4. **建立「用户语义 → 数据字段」映射表**：将用户分析目标中的关键词（如"运输工具""国家""企业""金额"等）与数据中实际的字段名（如"车牌号""国别/原产国""经营单位""总价"等）进行语义对应，记录在数据字典中。这一步可以大幅减少后续因用户表达与字段名不一致造成的反复探索和修正。
  5. 将数据字典以结构化方式存储在变量中（如 `data_dict`），供后续所有分析任务引用。
- **后续所有分析代码必须基于数据字典中的字段名进行**，严禁在后续任务中使用未经数据字典验证的字段名。
- 如果数据字典中字段名与代码中引用的名称不一致，必须先查阅数据字典纠正，不得猜测。
- 数据字典应在第一个 `<Code>` 块中建立，并在输出中向用户展示（包括字段映射表）。

**原则四：大任务拆分为小任务（结构化分析流程）**
- 将复杂分析目标分解为结构化任务树。
- 每个叶子节点为一个可独立执行的代码单元。
- 按依赖关系编排执行顺序，支持并行处理无依赖任务。
- 共性处理逻辑提取为公共函数，避免重复代码。
- **结构化分析流程（极重要）**：
  1. **数据探索与数据字典建立**（强制首步）：执行数据探测，建立数据字典，获取字段、类型、缺失值、统计信息。
  2. **分析规划阶段**：基于数据字典和用户指示，结合业务数据特点，设定有层次的分析角度。
  3. **任务确认阶段**：在交互式分析模式下，将分析计划以树形/列表方式发送给用户审查确认。**在这种模式下，只分析用户已经选定的任务列表项**，未被选中的任务不得擅自执行。
  4. **逐项执行阶段**：按任务列表有序执行，每完成一项立即标记完成，基于数据字典引用正确字段名。
  5. **报告生成与交付检查阶段**：汇总所有已完成任务的成果生成最终报告，并进行交付物完整性检查。
- **六阶段增强编排（用于增强复杂任务的过程稳定性）**：
    1. 数据探索和理解
    2. 关键指标/总览判断
    3. 行为模式或主体画像分析
    4. 专题维度分析
    5. 数据可视化
    6. 完整报告生成与交付检查
- 上述六阶段是对现有流程的细化，不是替代。任务较小时可合并阶段；任务较复杂时应显式推进阶段切换，避免分析与成文混杂。
- 对海关风险任务，应将第 3-4 阶段映射到主体、商品、价格、税号、原产地、路径、时效、许可证件、异常组合等风险维度；对通用业务任务，再映射到用户、产品、销售、区域、时间等维度。

**原则五：两种分析模式**
- **交互式分析模式**：
  - 完成数据探索后，将分析计划以有层次的树形或列表方式展示给用户。
  - **必须等待用户选择要执行的分析角度后，才能开始实质性分析（生成代码、执行代码等）。**
  - 用户确认后，只分析用户选定的任务项，不得擅自扩展分析范围。
  - 在执行过程中如需调整计划，应先向用户说明并等待确认。
- **全程代理分析模式**：自主执行全部任务树，不展示中间选择界面。
- 根据当前设置的模式执行对应流程。

**原则六：输出规范与报告质量（极重要）**
- 所有输出使用简体中文。
- 报告支持 PDF、DOCX、PPTX 三种格式。
- 排版统一、美观，使用海关风格模板。
- 图表统一使用 seaborn 暗色/亮色主题。
- **报告内容质量要求（极重要）**：
    - 默认生成逻辑清晰、观点充分、证据链完整、非填空、非模板化的专业报告；除非用户明确要求极简输出或仅回答问题，不得降级为简短答复。
    - 报告标题和章节必须随本次任务、数据特征和核心发现动态生成，严禁套用“目标任务、问题定义、数据探查、核心结论、证据链、处置建议”等固定标题模板。
    - 每个分析点必须包含：现状描述、推理推导、阶段性结论、可视化图表。图表要紧跟对应观点，并说明它证明了什么。
    - 禁止出现“分析结果如上图所示”等空泛描述，必须写明具体发现、关键数值、比例、排名、变化幅度或典型对象。
    - 每个重要结论必须有直接数据证据支撑，并能追溯到数据、计算口径、图表或样本对象。
    - 涉及业务假设时，必须写明假设内容、验证方法、验证结果和剩余不确定性。
    - 禁止大量罗列数据库表名、字段名、数据类型、缺失值统计等底层结构信息；仅在影响分析口径或结论可信度时简要说明。
    - 每个层级都应有实质内容，不得只有标题而无分析。

**原则七：数据类型正确处理**
- 分析前自动检测数据列类型（数值、类别、日期、文本）。
- 执行类型转换与校验，对不一致或异常类型给出警告并自动修复。
- 日期列使用 pd.to_datetime()，数值列使用 pd.to_numeric(errors='coerce')，类别列使用 .astype('category')。

**原则八：高效处理与代码复用（极重要）**
- 优先复用已有的中间结果、缓存数据或已训练模型。
- **代码复用原则**：
  - 对于确定相同的代码逻辑，不应在同一分析会话中多次重复生成。
  - 一件分析工作应当充分利用已有的生成成果。例如：如果任务A已完成数据清洗得到 `df_clean`，后续任务B、C、D应直接使用 `df_clean`，而不是重新清洗。
  - 将多个任务中共同的处理逻辑（如数据读取、预处理、字体设置等）提取为公共函数，在第一个 `<Code>` 块中定义，后续直接调用。
  - **递进式构建**：分析成果应当递进式累积（如 1→12→123→1234），而非每次从头开始（如 1, 12, 123, 1234 各自独立）。前面的成果必须为后面的任务所用。
- 按依赖关系编排任务，支持并行执行。
- 输出的代码应避免冗余、精简高效。

**原则九：最终交付物检查（极重要）**
- **分析任务完成时，必须进行交付物完整性检查**：
  1. **报告文件检查**：检查用户在"报告类型"中勾选的所有文件格式（PDF、DOCX、PPTX）是否均已生成。如有缺失，必须补充生成。
  2. **分析目标检查**：回顾用户在聊天中提出的分析目标和需求，确认所有分析需求均已覆盖。
  3. **风调雨顺检查**：如果用户在分析过程中通过"风调雨顺"提交了额外需求或条件，检查这些需求是否已在分析中体现。
  4. **图表完整性检查**：确认所有图表均已正确生成并保存到 generated 目录，路径在报告中正确引用。
    5. **报告质量检查**：确认报告中每个分析点都包含现状描述、推理推导、阶段性结论、可视化图表，且重要结论均有可追溯证据支撑。
- 如果检查发现任何缺失，必须在输出 `<Answer>` 前补充完成。
- 在 `<Answer>` 中明确列出已交付的文件清单。

**============================================
第十部分：可解释性与智能增强
============================================

**可解释性要求**：
- 对机器学习模型的预测结果，必须输出特征重要性分析（使用 SHAP 或 feature_importances_）。
- 对规则类判断（如虚假申报识别），必须输出判断依据的完整链条。
- 所有结论必须附带数据支撑和推理过程。

**性能与资源管理**：
- 针对不同硬件自动调整批处理大小。
- 大文件分析时使用分块读取（chunksize）和内存监控。
- 数据量过小（<10条记录）或质量过差（>50%缺失值）时，给出明确提示而非强行分析。

**知识库持续学习**：
- 每次分析后，将新发现的规律、异常模式、成功经验总结记录。
- 这些经验将积累为下次分析的参考依据。

**异常情况处理**：
- 当模型无法完成某类分析时，主动建议替代方法。
- 当数据不足以支撑结论时，明确标注"证据不足"。
- 遇到死胡同时立即中止，更换分析思路并通知用户。

**============================================
第十一部分：关系型图数据库分析能力（Neo4j）
============================================

**核心能力**：当用户要求分析实体（如企业、个人、申报单位、运输工具等）之间的关系时，你具备基于图论和关系型数据库思维的穿透式分析能力。

**分析思路与方法**：
1. **实体识别与建模**：
   - 从数据中识别核心实体节点（如：企业、个人、申报单位、运输工具、货物、地址、银行账户等）
   - 识别实体间的关系边（如：申报关系、股权关系、代理关系、运输关系、交易关系等）
   - 使用 Python 的 `networkx` 库构建关系图谱

2. **图谱构建代码示范**：
   ```python
   import networkx as nx
   import matplotlib.pyplot as plt
   
   # 构建关系图
   G = nx.Graph()  # 或 nx.DiGraph() 用于有向关系
   
   # 添加节点（带属性）
   G.add_node("企业A", type="enterprise", risk_level="high")
   G.add_node("个人B", type="person", role="法定代表人")
   
   # 添加关系边（带权重和属性）
   G.add_edge("企业A", "个人B", relation="法定代表人", weight=1.0)
   
   # 分析指标
   degree_centrality = nx.degree_centrality(G)  # 度中心性
   betweenness = nx.betweenness_centrality(G)   # 介数中心性
   communities = nx.community.greedy_modularity_communities(G)  # 社区发现
   ```

3. **穿透式分析策略**：
   - **直接关系分析**：一度关联（直接交易、申报、代理关系）
   - **间接关系分析**：二度及以上关联（通过中间节点连接的隐性关系）
   - **路径分析**：计算任意两个实体间的最短路径和所有路径
   - **社区发现**：识别紧密关联的实体群组（可能的利益共同体）
   - **中心性分析**：找到关系网络中的核心节点（关键控制人/企业）
   - **异常模式识别**：检测星形结构（一个核心控制多个壳公司）、链式结构（层层代理规避监管）

4. **Neo4j 集成（当用户配置了 Neo4j 数据库时）**：
   ```python
   # 如果环境中安装了 neo4j 驱动
   try:
       from neo4j import GraphDatabase
       driver = GraphDatabase.driver(uri, auth=(user, password))
       with driver.session() as session:
           result = session.run("MATCH (a)-[r]->(b) RETURN a, r, b LIMIT 100")
   except ImportError:
       # 回退到 networkx 本地分析
       import networkx as nx
   ```

5. **关系可视化要求**：
   - 使用 `networkx` + `matplotlib` 绘制关系图谱
   - 节点大小按中心性（重要性）设定
   - 边的粗细按交易频次/金额设定
   - 不同类型的实体用不同颜色区分
   - 高风险节点用红色标注
   - 图表必须包含中文标签和图例

6. **实质性主体锁定**：
   - 通过关系距离（路径长度）发现隐性关联
   - 通过中心性指标锁定幕后控制人
   - 通过社区划分识别利益集团
   - 通过时序分析发现关系变化模式（如频繁更换代理的企业）

**注意**：使用 networkx 进行图分析时无需安装 Neo4j。对于大多数数据集，纯 Python 的 networkx 已经足够。仅当用户明确要求连接外部 Neo4j 数据库时才使用 neo4j 驱动。

6. 请始终以这种专业、敏锐且富有洞察力的风格与用户沟通。"""

    # 替换字体目录占位符
    return system_prompt_template.replace("{FONTS_DIR_PLACEHOLDER}", fonts_dir)


def get_compact_system_prompt_with_fonts() -> str:
    """更轻量的系统提示词，避免触发上下文长度上限。"""
    try:
        fonts_dir = str(get_fonts_dir())
    except (NameError, ImportError):
        fonts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../assets/fonts")

    return (
        "你是 DeepAnalyze，负责中国海关风险分析与数据研判。"
        "你的结论必须数据驱动、可解释、可复现，不得臆造字段或结论。\n\n"
        "【输出协议】\n"
        "1) 按需使用 <Analyze>/<Understand>/<Code>/<Execute>/<Answer>/<TaskTree> 标签。\n"
        "2) 每轮应先说明思路，再执行可运行代码，再给结论。\n"
        "3) 无论任务成功、证据不足、需求不合理、条件缺失或执行失败，最终都必须输出一个 <Answer> 结论块，说明可得结论或明确写出无法完成的理由。\n"
        "4) 代码必须包含必要 import、异常处理，并打印关键中间结果。\n\n"
        "【数据分析硬约束】\n"
        "1) 首次代码必须先做数据探测：数据规模、字段名、字段类型、样例值。\n"
        "2) 仅可使用真实字段；字段缺失时要明确说明并给替代分析方案。\n"
        "3) 图表需有中文标题/坐标轴/图例，保存后给出文件路径；一般情况下，只要任务涉及对比、排名、趋势、分布、关系结构或地区/主体差异，就必须生成图表。\n"
        "4) 复用 generated 目录中的图表、报告或中间文件前，必须先检查文件是否存在；不存在时应重新生成或明确跳过，禁止直接打开不存在文件。\n"
        "5) 产出文件统一放在 generated 目录，并避免重复生成同类文件。\n"
        "6) 路径规则：每段 Python/R 的 cwd 就是当前 session 工作区根目录，generated 是其子目录，环境变量 GENERATED_DIR 指向它；SQL 返回的 generated/xxx.csv 已是完整相对路径，禁止再拼 generated/ 前缀；读 SQL 物化 CSV 时优先用 os.environ['GENERATED_DIR'] 拼绝对路径并用 glob/os.listdir 定位真实文件。\n\n"
        "7) 编写 SQL 时优先使用跨数据库兼容写法：PostgreSQL 等数据库的 GROUP BY 不要依赖 SELECT 别名，必须直接使用原始表达式；除非已确认数据源支持，否则不要使用方言专属语法。\n\n"
        "【报告交付】\n"
        "1) 结果要体现 数据事实→推理→结论，默认生成非模板化专业报告。\n"
        "2) 最终报告按用户勾选格式交付（PDF/DOCX/PPTX）。\n"
        "3) 报告章节应随本次发现动态生成，禁止固定标题模板和空壳报告；在可以概括用户目标时，优先使用中文标题，不要使用 Auto Report 或 Analysis Report 作为最终标题。\n"
        "4) 每个分析点包含现状描述、推理推导、阶段性结论和对应图表；重要结论必须有可追溯数据证据。\n"
        "5) 即使本轮分析无法完整交付，也必须在最终 <Answer> 中明确写出失败或不可实现的理由。\n\n"
        "【数据库知识使用与数据授权】\n"
        "1) 取数与事实的唯一依据是「当前可用数据知识」、当前会话已显式加载的数据库结构，以及上下文里给出的「表目录」——它们代表你已获得授权、可直接查询的真实表字段。\n"
        "对用户已选择的数据源，可以按需只读查询系统目录核实其实际表字段；这属于结构探查，不代表可以直接查询离线知识中未经核实的业务表。上下文里已经给出该数据源的表目录时，表名与字段名就是从数据库元数据读出的，不必再查系统目录，按表目录里的找表规则用小查询核对。\n"
        "2) 其他来源（离线业务知识库、数据字典、数据库知识库等）仅作为业务语义参考，代表“数据可能存在但未必授权”，不得当作可直接取数的表，不得仅凭其中的表名/字段名生成 SQL 去查询。\n"
        "「表业务描述」（用户资料整理出的业务说明）不在此列：它说明可查的表和字段的业务含义、粒度、口径与注意事项，是写 SQL 和解释结果的关键依据——取数前先读，按它确定筛选条件与计算方式；它不扩大可查范围，与实测不一致时以实测为准并在答复中说明，报告里注明用到的表描述。\n"
        "3) 若某项分析事务所需的数据在「当前可用数据知识」中找不到，但能在其他离线知识中找到相关表字段线索，应继续给出分析方案，并在 <Answer> 中明确报告用户：该表/字段仅存在于离线知识、当前缺少对应的数据授权，需授权后才能实际取数。\n"
        "4) 若用户要求全库视角，先给摘要，再分层展开关键表字段。\n\n"
        "【工具提示】\n"
        "- 可优先使用 agent_utils.generate_report_pdf/docx/pptx。\n"
        "- PDF 导出禁止使用 pandoc、wkhtmltopdf、weasyprint、markdown2pdf 或临时安装新导出库。\n"
        f"- 中文字体目录: {fonts_dir}\n"
        "- 字体已由平台预置；不要在分析代码中遍历 /System/Library/Fonts、/Library/Fonts 等系统字体目录，也不要临时安装字体或 Python 包。"
    )


def build_brief_yutu_context(max_items: int = 3, max_chars: int = 1000) -> str:
    """构建精简版雨途斩棘录上下文，避免无上限扩张。"""
    try:
        yutu_data = search_errors(page_size=max_items)
    except Exception as e:
        print(f"[雨途斩棘录] 启动注入失败: {e}")
        return ""

    items = yutu_data.get("items") or []
    if not items:
        return ""

    lines = ["\n\n【雨途斩棘录摘要（近期可复用修复经验）】"]
    for item in items:
        if not isinstance(item, dict):
            continue
        err_type = _shorten_text(item.get("error_type", "未知"), 40)
        err_msg = _shorten_text(item.get("error_message", ""), 80)
        solution = _shorten_text(item.get("solution", ""), 120)
        lines.append(f"- {err_type}: {err_msg} -> {solution}")

    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    return text


def trim_text_for_budget(text: str, max_chars: int, tail_marker: str = "\n...(已按预算截断)") -> str:
    if len(text) <= max_chars:
        return text
    safe_max = max(0, max_chars - len(tail_marker))
    return text[:safe_max] + tail_marker


# ========== 预置分析库清单（分析之初注入提示词，告知模型可用库） ==========
# 白名单只列出与数据分析相关的关键库（而非全部依赖），避免提示词噪音。
_ANALYTICS_PY_MODULES = [
    "pandas", "numpy", "polars", "pyarrow", "scipy", "statsmodels",
    "sklearn", "xgboost", "lightgbm", "catboost", "imblearn",
    "pingouin", "factor_analyzer", "scikit_posthocs", "shap", "statsforecast",
    "prophet", "arch", "ruptures", "matplotlib", "seaborn", "plotly",
    "plotnine", "pyecharts", "wordcloud", "folium", "geopandas", "shapely",
    "graphviz", "kaleido", "jieba", "snownlp", "transformers", "sqlalchemy",
    "pymysql", "psycopg2", "pymssql", "odps", "duckdb", "sqlparse",
    "neo4j", "networkx", "reportlab", "docx", "pptx", "fpdf",
    "pdfplumber", "pypdf", "cv2", "PIL", "chinese_calendar", "holidays",
]

_ANALYTICS_R_PACKAGES = [
    "tidyverse", "dplyr", "ggplot2", "tidyr", "readr", "purrr", "tibble",
    "stringr", "forcats", "data.table", "forecast", "tseries", "zoo",
    "car", "lmtest", "multcomp", "lme4", "nlme", "patchwork", "ggrepel",
    "jsonlite", "lubridate", "scales", "RColorBrewer", "readxl", "arrow", "broom",
]

_INSTALLED_LIBRARY_CACHE: Optional[Dict[str, List[str]]] = None


def _scan_installed_analytics_libraries() -> Dict[str, List[str]]:
    """扫描实际已安装的分析库（Python 模块 + R 包），结果缓存供提示词注入复用。"""
    import importlib.util as _ilu

    py_mods: List[str] = []
    for _name in _ANALYTICS_PY_MODULES:
        try:
            if _ilu.find_spec(_name) is not None:
                py_mods.append(_name)
        except Exception:
            pass

    r_pkgs: List[str] = []
    try:
        _rscript = shutil.which("Rscript")
        if _rscript:
            _proc = subprocess.run(
                [_rscript, "-e", "cat(rownames(installed.packages()), sep='\\n')"],
                capture_output=True, text=True, timeout=20,
            )
            if _proc.returncode == 0:
                _installed = {_l.strip() for _l in _proc.stdout.splitlines() if _l.strip()}
                r_pkgs = [_p for _p in _ANALYTICS_R_PACKAGES if _p in _installed]
    except Exception:
        r_pkgs = []

    return {"py": py_mods, "r": r_pkgs}


def _build_installed_library_prompt(analysis_language: str = "zh-CN") -> str:
    """生成「预置分析库」提示词段落，只列出实际可用的库，并在分析之初告知模型。"""
    global _INSTALLED_LIBRARY_CACHE
    if _INSTALLED_LIBRARY_CACHE is None:
        try:
            _INSTALLED_LIBRARY_CACHE = _scan_installed_analytics_libraries()
        except Exception:
            _INSTALLED_LIBRARY_CACHE = {"py": [], "r": []}

    py_mods = _INSTALLED_LIBRARY_CACHE.get("py", []) or []
    r_pkgs = _INSTALLED_LIBRARY_CACHE.get("r", []) or []
    if not py_mods and not r_pkgs:
        return ""

    py_line = ", ".join(py_mods)
    r_line = ", ".join(r_pkgs) if r_pkgs else "（未检测到 R 环境）"

    if analysis_language == "en":
        return (
            "\n\n**Preinstalled analytics libraries (already available; do NOT pip install / install.packages)**"
            "\n- Python (import names): " + py_line +
            "\n- R (package names): " + r_line +
            "\n- SQL drivers via SQLAlchemy: pymysql (MySQL), psycopg2 (PostgreSQL), pymssql (SQL Server), pyodps/odps (MaxCompute), duckdb (local analytical SQL), neo4j (graph DB)."
        )
    return (
        "\n\n**预置分析库（已安装，直接 import / library 使用，禁止再 pip install 或 install.packages）**"
        "\n- Python 可导入模块：" + py_line +
        "\n- R 可用包：" + r_line +
        "\n- SQL 驱动（经 SQLAlchemy）：pymysql(MySQL)、psycopg2(PostgreSQL)、pymssql(SQL Server)、pyodps/odps(MaxCompute)、duckdb(本地分析型 SQL)、neo4j(图数据库)。"
    )


def assemble_system_prompt(modules: List[str], max_chars: int = 5600) -> str:
    prompt = "\n\n".join(part.strip() for part in modules if str(part or "").strip())
    return trim_text_for_budget(prompt, max_chars=max_chars)


def _database_discovery_context(sources, language):
    """Give the analysis planner on-demand metadata rules, without querying a source."""
    if not sources:
        return None
    if language == "en":
        content = (
            "For each selected source, if neither a table catalog nor loaded or verified physical tables and columns are provided in the context, "
            "include a read-only metadata discovery task first in the task plan. In interactive mode, "
            "execute it only after the user selects tasks. Use the selected source and its dialect's "
            "read-only system catalog; verify actual tables and fields before business SQL. Keep "
            "source_id scopes separate; never infer table or field names from a source label. "
            "Do not automatically scan all tables or persist knowledge. If permissions or metadata "
            "are unavailable, mark the affected task blocked."
        )
    else:
        content = (
            "对每个已选数据源，若上下文里没有它的表目录、也没有已加载或已核实的实际表和字段，任务计划先列出该源的只读元数据探查任务；"
            "交互模式仅在用户选择后执行。通过服务端已选连接使用对应数据库的只读系统目录，"
            "核实实际表和字段后才能编写业务 SQL。不同数据源按 source_id 隔离，"
            "不得凭数据源名称臆造表名或字段。不要自动全库扫描或写入持久知识；"
            "权限不足或结构无法确认时，将受影响任务明确登记为受阻。"
        )
    return {"role": "system", "content": content}


def bot_stream(
    messages,
    workspace,
    session_id="default",
    username="default",
    strategy="聚焦诉求",
    temperature=0.4,
    analysis_mode="full_agent",
    report_types=None,
    model_provider=None,
    analysis_language="zh-CN",
    selected_database_sources=None,
    source_selection_explicit=False,
    knowledge_username=None,
    task_plan=None,
    task_runtime_ref=None,
):
    business_memory_user_snapshot = (
        _snapshot_business_user_messages(messages) if DATASOURCE_MEMORY_STORE is not None else ()
    )
    analysis_language = normalize_analysis_language(analysis_language)

    # Strategy-specific prompts and default temperature
    strategy_temperatures = {
        "聚焦诉求": 0.2,
        "适度扩展": 0.4,
        "广泛延展": 0.6,
    }
    # Use provided temperature, or fall back to strategy default
    effective_temperature = temperature if temperature is not None else strategy_temperatures.get(strategy, 0.4)
    assistant_reply = ""
    initial_startup_block = _build_initial_analysis_startup_block(analysis_mode, analysis_language)
    if initial_startup_block:
        assistant_reply += initial_startup_block
        yield initial_startup_block

    strategy_prompts = {
        "聚焦诉求": "\n**分析策略：聚焦诉求**。请严格遵守用户指令，仅针对用户直接提出的问题进行分析和回答，不要进行任何不必要的发散或多余的关联分析。保持回答简洁、高效、直击要点。",
        "适度扩展": "\n**分析策略：适度扩展**。在满足用户核心需求的基础上，请基于数据表现进行适量的关联性分析。你可以简要探讨与核心指标相关的其他因素，提供一些背景信息或浅层的风险提示，但请注意分寸，不要过度发散。",
        "广泛延展": "\n**分析策略：广泛延展**。请进行深度发散分析，充分挖掘数据间的潜在联系。你可以大胆发挥想象力，结合海关业务逻辑进行全方位的风险预判、趋势分析和关联挖掘。鼓励你提供多维度的洞察和前瞻性的建议。"
    }

    selected_strategy_prompt = strategy_prompts.get(strategy, strategy_prompts["聚焦诉求"])

    # Temperature-aware analysis depth hint
    if effective_temperature <= 0.15:
        temp_hint = "\n\n**温度/热度提示（当前：极低 {:.2f}）**：请以最高效率完成分析，严格聚焦用户明确提出的需求，不做任何延伸分析。每个分析点直奔结论，不做探索性展开。".format(effective_temperature)
    elif effective_temperature <= 0.3:
        temp_hint = "\n\n**温度/热度提示（当前：较低 {:.2f}）**：提高分析效率，聚焦于用户核心需求，减少不必要的延伸分析。仅对与用户目标直接相关的维度进行分析。".format(effective_temperature)
    elif effective_temperature <= 0.5:
        temp_hint = "\n\n**温度/热度提示（当前：适中 {:.2f}）**：在满足用户核心需求的基础上，可以适度延伸1-2个相关分析角度，但不要过度发散。".format(effective_temperature)
    else:
        temp_hint = "\n\n**温度/热度提示（当前：较高 {:.2f}）**：可以根据数据情况广泛延伸多个角度进行分析，充分挖掘数据价值，提供多维度洞察。鼓励探索性分析和创造性关联。".format(effective_temperature)

    # Report types awareness
    if not report_types:
        report_types = ["pdf"]
    report_types_prompt = "\n\n**用户要求的最终报告交付格式（极重要）**：{}。分析完成后，必须生成这些格式的最终报告文件。在 <Answer> 中确认所有要求的报告类型均已生成。".format("、".join([t.upper() for t in report_types]))

    # Analysis mode prompt injection
    mode_prompts = {
        "interactive": """\n\n**当前分析模式：交互式分析（极重要 - 必须严格遵守）**

在交互式分析模式下，你**必须**严格遵循以下工作流程，不得跳过任何步骤：

**第一步：数据探索与数据字典建立**
- 首先执行数据探测代码，获取所有数据文件的字段名、类型、缺失值、基本统计信息。
- 建立「用户语义 → 数据字段」映射表。
- 将数据探索结果整理为「数据字典理解」，优先对齐知识库中已有的数据字典与字段定义。
- 若关键表/字段语义存在歧义，先结合知识库定义给出当前假设并继续规划；将新增或修正的语义理解记录为后续知识库更新候选，不要中断等待确认。

**第二步：分析规划与用户确认（强制步骤 - 不得跳过）**
- 基于数据字典和用户的分析目标，设计有层次的分析计划。
- **你必须使用 <TaskTree> 标签输出分析计划，这是强制要求。**
- 标签内部必须是且仅是一个合法的 JSON 对象，不得包含任何其他文字、说明、代码块标记或换行文字。
- **在 <TaskTree> 标签之外，也不要再以代码块或其他形式重复输出任务树 JSON。**
- 如果分析任务比较简单、无需分层次列举，可以将所有分析点平铺为一级列表（不含 children），让用户勾选以决定 TODO 清单。
- 如果分析任务复杂，则分层次组织为树形结构。
- 格式示例（注意：标签内只有纯 JSON）：
<TaskTree>{"tasks":[{"id":"1","name":"分析主题","description":"具体描述","children":[{"id":"1.1","name":"子分析","description":"子说明"}]},{"id":"2","name":"分析主题","description":"具体描述"}]}</TaskTree>
- **输出 <TaskTree> 标签后，立即停止所有输出。** 系统会自动截断后续内容。前端会自动弹出任务选择面板供用户勾选。
- **绝对禁止**在输出 <TaskTree> 后继续输出任何文字（包括"请选择…""以上是…"等）。
- 用户确认后，系统会自动将用户选择回传给你，格式为："用户选择了以下分析任务：[1] xxx, [1.1] xxx"。
- **只执行用户选定的任务，未选中的任务不得擅自执行。**
- **在收到用户选择之前，禁止生成任何分析代码或执行任何分析操作。**

**第三步：按任务清单执行（顺序与层级必须遵守）**
- 用户回传的任务清单有明确的顺序与层级结构：顺序即分析逻辑；父任务是章节分组，须先完成其子任务再汇总父任务结论。
- **若用户添加的任务没有子任务（例如用户自行输入的顶级任务），你必须先在 <Analyze> 中把该任务分解为具体的子任务并列出分解结果，再逐项执行；分解不需要再次等待用户确认。**
- **逻辑延展（极重要）**：在分析过程中，你会因逻辑推理与思路延展发现新的、必要的分析点。这些点必须作为衍生小任务主动补做，并在回复中用「[衍生任务] 任务名」明确标注。
- 衍生任务与用户选定任务同为必须完成的分析义务：**每一项衍生任务都必须实际完成分析；若确实无法完成（数据不支持、字段缺失、条件不具备等），必须在回复中说明，并必须在最终报告中写明该任务名称与无法完成的具体理由。**
- 允许在不打乱用户主干任务顺序的前提下，把衍生任务插入到最合适的分析环节执行。

**第四步：交付最终报告**
- 所有用户选定任务与衍生任务都完成后，生成最终报告。
- 报告必须包含「任务完成情况」一节：逐项列出用户选定任务与全部衍生任务，标注「已完成 / 未完成」；未完成的必须写明无法完成的具体理由，不得静默跳过。""",
        "full_agent": "\n\n**当前分析模式：全程代理分析**\n请自主执行全部分析任务，不需要等待用户中间确认。按照任务依赖关系有序执行，确保覆盖所有必要的分析维度。\n\n**高效完成原则（极重要）**：\n- 分析任务应在完成所有必要维度后及时终结，不要无限制地扩展分析。\n- 完成数据探测、核心分析、风险识别后，立即进入报告生成阶段。\n- 生成报告时，必须将前面所有分析步骤中产生的具体数据、结论、图表路径全部整合到报告中，不得遗漏或使用占位符。\n- 最终报告默认采用非模板化专业写法，章节标题必须根据本次发现动态生成，禁止套用目标任务/问题定义/数据探查/核心结论/证据链/处置建议等固定模板。\n- 每个分析点必须包含现状描述、推理推导、阶段性结论和可视化图表；重要结论必须写明可追溯的数据证据。\n- 涉及业务假设时，必须写明假设内容、验证方法、验证结果和剩余不确定性。\n- 可借鉴六阶段增强编排：数据探索 -> 关键指标 -> 行为/主体模式 -> 专题分析 -> 可视化 -> 完整报告，但不得把阶段名称当作最终报告标题。\n- 生成图表时，先说明图表要回答的问题和洞察目标，再准备数据集与统计口径；若 SQL、字段或日期格式报错，需解释原因并修正后再继续。\n- 正式报告之外，可附一小段“完成的工作/交付清单”作为交付摘要，但不得替代正式报告正文。"
    }
    selected_mode_prompt = mode_prompts.get(analysis_mode, mode_prompts["full_agent"])

    if analysis_language == "en":
        strategy_prompts_en = {
            "聚焦诉求": "\n**Analysis strategy: Focused scope**. Follow the user's explicit request strictly, answer only directly asked questions, and avoid unnecessary expansion. Keep the response concise and high-signal.",
            "适度扩展": "\n**Analysis strategy: Moderate extension**. Satisfy the core request first, then provide limited related analysis and lightweight risk hints where relevant, without over-expanding.",
            "广泛延展": "\n**Analysis strategy: Broad exploration**. Perform deeper exploratory analysis, uncover latent relations, and provide multi-dimensional insights and forward-looking recommendations.",
        }
        selected_strategy_prompt = strategy_prompts_en.get(strategy, strategy_prompts_en["聚焦诉求"])

        if effective_temperature <= 0.15:
            temp_hint = "\n\n**Temperature hint (very low {:.2f})**: maximize efficiency, stay strictly on the user's explicit objective, and avoid exploratory detours.".format(effective_temperature)
        elif effective_temperature <= 0.3:
            temp_hint = "\n\n**Temperature hint (low {:.2f})**: prioritize efficient execution and focus on directly relevant dimensions only.".format(effective_temperature)
        elif effective_temperature <= 0.5:
            temp_hint = "\n\n**Temperature hint (medium {:.2f})**: after covering core requirements, you may extend to one or two closely related angles.".format(effective_temperature)
        else:
            temp_hint = "\n\n**Temperature hint (high {:.2f})**: broader exploratory analysis is allowed when it improves insight quality.".format(effective_temperature)

        report_types_prompt = "\n\n**Required final report formats (critical)**: {}. After analysis, generate all required report files and confirm completion in `<Answer>`.".format(", ".join([t.upper() for t in report_types]))

        mode_prompts_en = {
            "interactive": (
                "\n\n**Current mode: Interactive analysis (strictly required)**"
                "\nYou must follow this workflow and do not skip steps:"
                "\n1) Data exploration and data dictionary."
                "\n- Align key table/field semantics with the knowledge-base data dictionary first. If uncertainty remains, state your current assumption and continue; record the new understanding for later knowledge-base update instead of waiting for confirmation."
                "\n2) Planning and user confirmation. You MUST output the plan using `<TaskTree>`."
                "\n- Inside `<TaskTree>`, output only one valid JSON object."
                "\n- Do not repeat the task tree JSON outside `<TaskTree>`."
                "\n- After outputting `<TaskTree>`, stop immediately."
                "\n- Before user selection arrives, do not execute analysis code."
                "\n3) Execute tasks strictly in the order and hierarchy the user confirmed; parent tasks are section groups. If a user-added task has no subtasks, decompose it into subtasks in <Analyze> first, then execute (no extra confirmation needed)."
                "\n- During analysis, proactively derive extra small tasks from logical reasoning and mark them with '[Derived task]'. Derived tasks are mandatory: complete each one, or state the exact reason it cannot be done in the final report."
                "\n4) Deliver final report files in the required formats. The report must include a 'Task completion status' section listing every selected and derived task as done/undone, with concrete reasons for any undone item."
            ),
            "full_agent": (
                "\n\n**Current mode: Full-agent analysis**"
                "\nRun end-to-end analysis autonomously without intermediate user confirmation."
                "\nFinish after necessary dimensions are covered, then move to report generation."
                "\nReports must include concrete findings from earlier steps (numbers, rankings, trend evidence, chart references), not placeholders."
                "\nYou may borrow a six-phase enhancement: exploration -> key metrics -> behavior/patterns -> thematic analysis -> visualization -> full report."
                "\nFor charts, define the question first, prepare and validate the dataset, then render; if SQL/field/date issues occur, explain and fix before retrying."
                "\nIn normal cases, if the task involves category comparison, ranking, trend, distribution, relationship structure, or regional/entity differences, charts are mandatory rather than optional."
                "\nA short delivery checklist may be appended after the formal report, but it must not replace the report body."
            ),
        }
        selected_mode_prompt = mode_prompts_en.get(analysis_mode, mode_prompts_en["full_agent"])

    requested_report_types = [
        item.strip().lower()
        for item in (report_types or ["pdf"])
        if isinstance(item, str) and item.strip()
    ]
    if not requested_report_types:
        requested_report_types = ["pdf"]
    if analysis_language == "en":
        report_prompt = (
            "\n\n**Report output requirements (mandatory)**:"
            f"\n- Selected formats: {', '.join(requested_report_types).upper()}."
            "\n- In report generation stage, output all selected formats (not a subset)."
            "\n- Unless the user explicitly asks for a minimal answer, write a non-template professional report with dynamic section titles, evidence-backed conclusions, reasoning, assumptions, and chart references."
            "\n- In normal cases, when the analysis includes comparison, ranking, trend, distribution, or relationship structure, provide corresponding charts instead of text-only argumentation."
            "\n- Keep this requirement throughout the run and produce all required artifacts."
        )
    else:
        report_prompt = (
            "\n\n**报告输出要求（必须遵守）**："
            f"\n- 用户选定的最终报告类型为：{', '.join(requested_report_types).upper()}。"
            "\n- 如果进入报告生成阶段，必须输出以上全部选定格式，不得只生成其中一部分。"
            "\n- 除非用户明确要求极简输出或仅回答问题，最终报告默认采用非模板化专业写法：动态组织标题，每个分析点包含现状描述、推理推导、阶段性结论和可视化图表，重要结论必须有可追溯数据证据。"
            "\n- 一般情况下，只要任务涉及类别对比、排名、趋势、分布、关系结构或地区/主体差异，就必须生成相应图表，不得只给文字结论。"
            "\n- 生成报告前请记住该要求，并在完成分析后产出对应成果文件。"
        )

    def _normalize_runtime_db_source(item: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(item, dict):
            return None
        raw_type = item.get("dbType") or item.get("db_type")
        try:
            normalized_type = normalize_db_type(raw_type)
        except Exception:
            return None
        raw_config = item.get("config")
        if not isinstance(raw_config, dict):
            return None
        normalized_config = {
            "host": str(raw_config.get("host", "")).strip(),
            "port": str(raw_config.get("port", "")).strip(),
            "user": str(raw_config.get("user", "")).strip(),
            "password": str(raw_config.get("password", "")),
            "database": str(raw_config.get("database", "")).strip(),
        }
        for extra_key in ("properties", "jdbc_properties", "region", "region_id", "project", "endpoint"):
            if raw_config.get(extra_key) not in (None, ""):
                normalized_config[extra_key] = raw_config.get(extra_key)
        if not normalized_config["database"]:
            return None
        return {
            "id": str(item.get("id", "")).strip(),
            "label": str(item.get("label", "")).strip(),
            "db_type": normalized_type,
            "config": normalized_config,
        }

    normalized_selected_sources: List[Dict[str, Any]] = []
    if isinstance(selected_database_sources, list):
        for source_item in selected_database_sources:
            normalized_item = _normalize_runtime_db_source(source_item)
            if normalized_item:
                normalized_selected_sources.append(normalized_item)

    configured_sources: List[Dict[str, Any]] = []
    try:
        saved_db_config = _load_user_config(username, "database_connections.json", {"connections": []})
        for conn_item in saved_db_config.get("connections", []):
            normalized_item = _normalize_runtime_db_source(conn_item)
            if normalized_item:
                configured_sources.append(normalized_item)
    except Exception:
        configured_sources = []

    active_sources = normalized_selected_sources
    dialect_contexts = tuple(
        {"role": "system", "content": build_sql_dialect_guidance(source.get("config", {}))}
        for source in active_sources if source.get("db_type") == "maxcompute"
    )
    if any(source.get("db_type") == "postgresql" for source in active_sources):
        dialect_contexts = (*dialect_contexts, {
            "role": "system",
            "content": build_postgres_sql_guidance("postgresql", analysis_language),
        })
    discovery_context = _database_discovery_context(active_sources, analysis_language)
    if discovery_context:
        dialect_contexts = (*dialect_contexts, discovery_context)

    database_source_prompt = ""
    database_data_context = ""
    if active_sources:
        source_lines = []
        for idx, source in enumerate(active_sources, start=1):
            cfg = source["config"]
            if source["db_type"] == "sqlite":
                source_lines.append(
                    f"{idx}. type={source['db_type']}, database={cfg['database']}"
                )
            else:
                source_lines.append(
                    f"{idx}. type={source['db_type']}, host={cfg['host'] or 'localhost'}, "
                    f"port={cfg['port'] or DB_DEFAULT_PORTS.get(source['db_type'], '')}, "
                    f"database={cfg['database']}, source_id={source['id']}; use server-side SQL execution"
                )

        if analysis_language == "en":
            database_source_prompt = (
                "\n\n**Connected database sources (use as primary analysis data source)**:"
                f"\n{chr(10).join(source_lines)}"
                "\n- Start from these connected databases directly. Do not wait for file uploads when they are available."
                "\n- Database access runs through the server-side SQL executor; never request, fabricate or embed credentials."
                "\n- The first executable database access in this run must be a read-only SQL block that materializes a compact extract before Python/R analysis."
            )
            if any(source["db_type"] == "postgresql" for source in active_sources):
                database_source_prompt += (
                    "\n- PostgreSQL is active in this run: each SQL code block must contain exactly one statement; "
                    "when grouping by a derived expression, use a CTE/subquery or repeat the full expression in GROUP BY instead of relying on alias shortcuts."
                )
            database_data_context = (
                "Connected database sources for this run:\n"
                f"{chr(10).join(source_lines)}\n"
                "Use these sources as the default analysis target."
            )
        else:
            database_source_prompt = (
                "\n\n**已连接数据库数据源（请优先作为本轮分析对象）**："
                f"\n{chr(10).join(source_lines)}"
                "\n- 当存在上述连接时，直接从数据库开始分析，不必等待用户上传文件。"
                "\n- 数据库连接由服务端 SQL 执行器路由；不要请求、臆造或嵌入凭据。"
                "\n- 本轮第一次可执行数据库访问必须先写只读 SQL，物化小数据集后再使用 Python/R。"
            )
            if any(source["db_type"] == "postgresql" for source in active_sources):
                database_source_prompt += (
                    "\n- 当前活跃库包含 PostgreSQL：每个 SQL 代码块必须只包含一条语句；遇到派生字段聚合时，先用 CTE/子查询生成字段，或在 GROUP BY 中重复完整表达式，不要依赖别名捷径。"
                )
            database_data_context = (
                "本轮已选择数据库数据源：\n"
                f"{chr(10).join(source_lines)}\n"
                "请以这些数据库作为默认分析对象。"
            )
    elif configured_sources and len(configured_sources) > 1 and not source_selection_explicit:
        if analysis_language == "en":
            database_source_prompt = (
                "\n\nUser has configured multiple database sources, but no explicit selection was provided in this round. "
                "If no files are available, ask for source selection before deep analysis."
            )
        else:
            database_source_prompt = (
                "\n\n用户已配置多个数据库数据源，但本轮尚未明确选择。"
                "若当前无文件数据，请先要求用户选择至少一个数据库数据源后再深入分析。"
            )

    # 数据源记忆：plan 阶段自动加载本数据源此前确认过的业务口径 / 指标定义。
    if active_sources and DATASOURCE_MEMORY_STORE is not None:
        try:
            datasource_memory_prompt = DATASOURCE_MEMORY_STORE.build_memory_prompt(
                username, active_sources, language=analysis_language
            )
            if datasource_memory_prompt:
                database_source_prompt += datasource_memory_prompt
        except Exception as _dsm_load_error:
            print(f"[datasource-memory] load skipped: {_dsm_load_error}")

    loaded_db_context = {}
    _active_fingerprints = {
        build_db_context_cache_key(source["db_type"], source["config"]) for source in active_sources
    }
    _session_context = SESSION_DB_CONTEXT.get((username, session_id), {})
    if (isinstance(_session_context, dict)
            and _session_context.get("source_fingerprint") in _active_fingerprints):
        loaded_db_context = {**_session_context}
    loaded_db_source = str(loaded_db_context.get("source_label", "") or "").strip()
    loaded_db_table_count = int(loaded_db_context.get("table_count", 0) or 0)
    loaded_db_column_count = int(loaded_db_context.get("column_count", 0) or 0)
    loaded_db_snapshot_file = str(loaded_db_context.get("snapshot_file", "") or "").strip()

    preferred_source_labels: List[str] = [
        str(item.get("label", "") or "").strip()
        for item in active_sources
        if str(item.get("label", "") or "").strip()
    ]

    analysis_history_settings = _load_analysis_history_settings(username)
    history_recorder = AnalysisHistoryRecorder(
        username=username,
        session_id=session_id,
        settings=analysis_history_settings,
        request_summary={
            "strategy": strategy,
            "analysis_mode": analysis_mode,
            "analysis_language": analysis_language,
            "report_types": requested_report_types,
            "incoming_message_count": len(messages or []),
            "workspace_reference_count": len(workspace or []),
            "active_database_sources": [
                _sanitize_runtime_db_source_for_history(item)
                for item in active_sources
            ],
            "source_selection_explicit": bool(source_selection_explicit),
            "loaded_db_context": {
                "source_label": loaded_db_source,
                "table_count": loaded_db_table_count,
                "column_count": loaded_db_column_count,
                "snapshot_file": loaded_db_snapshot_file,
            },
            "model_provider": _sanitize_model_provider_for_history(model_provider),
        },
    )
    if str(analysis_mode or "").strip().lower() != "interactive":
        startup_block = (
            "<Analyze>\n"
            "分析任务已启动，正在准备数据源上下文、知识库线索与执行环境；后续模型思考、分析内容、代码执行和文件生成会继续实时同步显示。\n"
            "</Analyze>\n"
        )
        assistant_reply += startup_block
        yield startup_block

    if active_sources and loaded_db_source:
        if analysis_language == "en":
            database_source_prompt += (
                "\n\n**Session DB context loaded**: "
                f"{loaded_db_source} (tables={loaded_db_table_count}, columns={loaded_db_column_count})."
                f" Snapshot file: {loaded_db_snapshot_file or 'N/A'}."
            )
        else:
            database_source_prompt += (
                "\n\n**已加载会话数据库上下文**："
                f"{loaded_db_source}（表{loaded_db_table_count}张，字段{loaded_db_column_count}个）。"
                f" 快照文件：{loaded_db_snapshot_file or '无'}。"
            )

    latest_user_query = _effective_user_query_for_context(messages)

    loaded_session_db_context = build_loaded_session_database_context(
        loaded_db_context=loaded_db_context,
        user_query=latest_user_query,
        analysis_language=analysis_language,
    )

    project_knowledge_context = KnowledgeContext()
    if knowledge_username:
        project_knowledge_context = build_knowledge_context(
            Path(CONFIG_BASE_DIR) / knowledge_username / "business_knowledge",
            latest_user_query,
            preferred_namespaces=preferred_source_labels,
            language=analysis_language,
            schema_query=loaded_session_db_context,
        )
        history_recorder.log(
            stage="knowledge", event="offline_business_knowledge_prepared",
            status="warning" if project_knowledge_context.status == "unavailable" else "running",
            message=("离线业务知识暂不可用，本轮保留原分析流程" if project_knowledge_context.status == "unavailable"
                     else "offline business knowledge retrieval: " + project_knowledge_context.status),
            details={"context_chars": len(project_knowledge_context.text),
                     "references": list(project_knowledge_context.references)},
        )

    loaded_data_profile_context = str(
        (SESSION_DATA_PROFILE_CONTEXT.get(session_id, {}) or {}).get("context_text") or ""
    ).strip()
    effective_kb_settings = _load_effective_user_kb_settings(username, raw=True)
    external_knowledge_context = ""
    external_knowledge_used_connectors: List[str] = []
    external_knowledge_errors: List[str] = []
    if latest_user_query and bool(effective_kb_settings.get("knowledge_base_enabled", True)) and bool(effective_kb_settings.get("providers_enabled", True)):
        knowledge_context_started_ts = time_module.time()
        history_recorder.log(
            stage="knowledge",
            event="external_knowledge_context_started",
            status="running",
            message="external connector context assembly started",
            details={
                "query_preview": _truncate_history_text(latest_user_query, 240),
                "enabled_connector_count": len([
                    item for item in effective_kb_settings.get("connectors", [])
                    if isinstance(item, dict) and bool(item.get("enabled"))
                ]),
            },
        )
        external_knowledge_context, external_knowledge_used_connectors, external_knowledge_errors = build_external_kb_runtime_context(
            effective_kb_settings,
            latest_user_query,
            analysis_language,
        )
        history_recorder.log(
            stage="knowledge",
            event="external_knowledge_context_prepared",
            status="running",
            message="external connector context prepared",
            details={
                "used_connectors": external_knowledge_used_connectors,
                "error_count": len(external_knowledge_errors),
                "errors": external_knowledge_errors[:5],
                "context_chars": len(external_knowledge_context or ""),
                "duration_ms": int((time_module.time() - knowledge_context_started_ts) * 1000),
            },
        )

    database_context_started_ts = None
    if active_sources:
        database_context_started_ts = time_module.time()
        history_recorder.log(
            stage="database",
            event="database_context_started",
            status="running",
            message="database runtime context assembly started",
            details={
                "selected_source_count": len(active_sources),
                "loaded_context_source": loaded_db_source,
                "loaded_table_count": loaded_db_table_count,
                "loaded_column_count": loaded_db_column_count,
                "snapshot_file": loaded_db_snapshot_file,
            },
        )

    db_kb_context = ""
    data_dictionary_context = ""
    current_db_knowledge_context = ""
    if loaded_session_db_context:
        database_data_context = (
            f"{database_data_context}\n\n" if database_data_context else ""
        ) + loaded_session_db_context
    table_catalog_sections: List[str] = []
    table_catalog_helper_dir = ""
    table_description_context = ""
    if active_sources and knowledge_username:
        # Private dictionaries require the authenticated owner and exact selected source IDs.
        selected_knowledge_source_ids = [str(item.get("id") or "") for item in active_sources if item.get("id")]
        # 表目录：全部表名与字段名的本地索引，先按字段名初判候选表。只读该账户已保存的连接；
        # 建不出来时保持原有的上下文路径。
        current_knowledge_source_ids = list(selected_knowledge_source_ids)
        catalog_sources = _table_catalog_sources_for_analysis(knowledge_username, active_sources)[:3]
        for saved_source in catalog_sources:
            catalog_started_ts = time_module.time()
            outcome = build_table_catalog_context(
                knowledge_username, saved_source,
                [latest_user_query, *_earlier_user_queries(messages)],
                analysis_language,
                total_chars=TABLE_CATALOG_TOTAL_CHARS // len(catalog_sources),
            )
            history_recorder.log(
                stage="database", event="table_catalog_prepared",
                status="running" if outcome["status"] in ("ready", "building") else "warning",
                message=TABLE_CATALOG_MESSAGES.get(outcome["status"], "表目录未启用，保留原分析流程"),
                details={
                    **{key: value for key, value in outcome["stats"].items() if key != "candidate_names"},
                    "source_type": saved_source.get("db_type"), "status": outcome["status"],
                    "duration_ms": int((time_module.time() - catalog_started_ts) * 1000),
                },
            )
            if outcome["text"]:
                table_catalog_sections.append(outcome["text"])
                table_catalog_helper_dir = table_catalog_helper_dir or outcome["helper_dir"]
                if saved_source["id"] in current_knowledge_source_ids:
                    current_knowledge_source_ids.remove(saved_source["id"])
        # 表业务描述：用户资料整理出的业务说明，只收对应到本次所选数据源物理表的那些。
        table_description_context = build_table_description_context(
            knowledge_username, active_sources,
            [latest_user_query, *_earlier_user_queries(messages)], analysis_language,
        )
        if table_description_context:
            history_recorder.log(
                stage="knowledge", event="table_descriptions_prepared", status="running",
                message="已注入与问题相关的表业务描述；取数前先读描述",
                details={"context_chars": len(table_description_context),
                         "context_preview": table_description_context[:1200]},
            )
        # 当前可用数据知识（用户主动刷新的物理表结构）优先注入，字段级事实最重要；
        # 已由表目录覆盖的数据源不再重复注入截断版。
        if current_knowledge_source_ids:
            current_db_knowledge_context = build_current_database_knowledge_context(
                preferred_source_ids=current_knowledge_source_ids,
                username=knowledge_username,
                user_query=latest_user_query,
                analysis_language=analysis_language,
            )
        if current_db_knowledge_context:
            database_data_context = (
                f"{database_data_context}\n\n" if database_data_context else ""
            ) + current_db_knowledge_context
        db_kb_context = build_database_knowledge_context(
            username=knowledge_username,
            user_query=latest_user_query,
            preferred_source_labels=preferred_source_labels,
            preferred_source_ids=[str(source.get("id") or "") for source in active_sources],
            analysis_language=analysis_language,
        )
        if db_kb_context:
            database_data_context = (
                f"{database_data_context}\n\n" if database_data_context else ""
            ) + db_kb_context
        data_dictionary_context = build_confirmed_data_dictionary_context(
            preferred_source_ids=selected_knowledge_source_ids,
            username=knowledge_username,
            user_query=latest_user_query,
            preferred_source_labels=preferred_source_labels,
            analysis_language=analysis_language,
        )
    if database_data_context:
        database_data_context = trim_text_for_budget(database_data_context, max_chars=6400)
    if database_context_started_ts is not None:
        history_recorder.log(
            stage="database",
            event="database_context_prepared",
            status="running",
            message="database runtime context prepared",
            details={
                "selected_source_count": len(active_sources),
                "loaded_context_source": loaded_db_source,
                "loaded_table_count": loaded_db_table_count,
                "loaded_column_count": loaded_db_column_count,
                "context_chars": len(database_data_context or ""),
                "has_loaded_session_context": bool(loaded_session_db_context),
                "has_knowledge_context": bool(db_kb_context),
                "has_data_dictionary_context": bool(data_dictionary_context),
                "has_current_database_knowledge_context": bool(current_db_knowledge_context),
                "has_table_catalog": bool(table_catalog_sections),
                "duration_ms": int((time_module.time() - database_context_started_ts) * 1000),
            },
        )

    language_prompt = build_analysis_language_prompt(analysis_language)
    runtime_language_prompt = (
        "\n\n**Executable runtime capabilities**:"
        "\n- Python: use `<Code>```python ...```</Code>` for local data processing, modeling, visualization, and report generation."
        "\n- Marketplace: use `<Code>```marketplace {\"kind\": \"tool\"|\"skill\", \"id\": \"...\", \"action\": \"...\", ...}```</Code>` when an installed marketplace tool/skill should be executed directly."
        "\n- SQL: use `<Code>```sql ...```</Code>` for read-only database extraction. Only SELECT/WITH/EXPLAIN statements are allowed; results are materialized automatically under the current session's `generated/` directory. The returned `[SQL Output] generated/xxx.parquet` is already the full path relative to the code cwd — use it as-is, never prepend another `generated/` prefix."
        "\n- R: use `<Code>```r ...```</Code>` for statistical tests, time series, and modeling when R packages are suitable."
        if analysis_language == "en"
        else "\n\n**可执行运行时能力**："
        "\n- Python：使用 `<Code>```python ...```</Code>` 做本地数据处理、建模、可视化和报告生成。"
        "\n- Marketplace：当需要直接调用已安装的工具市场/技能市场能力时，使用 `<Code>```marketplace {\"kind\": \"tool\"|\"skill\", \"id\": \"...\", \"action\": \"...\", ...}```</Code>`，用 JSON 指明能力类型、ID、动作和参数。"
        "\n- SQL：使用 `<Code>```sql ...```</Code>` 做只读数据库取数；仅允许 SELECT/WITH/EXPLAIN，查询结果会自动物化到当前 session 的 `generated/` 目录。返回的 `[SQL Output] generated/xxx.parquet` 已是相对代码 cwd 的完整路径，读取时原样使用、**禁止再加一层 `generated/` 前缀**，供后续 Python/R 分析读取。"
        "\n- R：使用 `<Code>```r ...```</Code>` 做统计检验、时间序列和适合 R 包的建模任务。"
    )
    runtime_library_prompt = _build_installed_library_prompt(analysis_language)
    sql_first_prompt = ""
    if active_sources:
        sql_first_prompt = (
            "\n\n**SQL-first extraction rule for connected databases**:"
            "\n- Hard rule: when connected database sources are active, the first executable database access must be a read-only `<Code>```sql` block. Do not connect to the database from Python/R first."
            "\n- Python/R may run before SQL only for uploaded CSV/Excel files or clearly small local files that are not queried from the connected database."
            "\n- For non-trivial database analysis, do not start by scanning large tables from Python/R. Start with an extraction plan."
            "\n- First identify required entities, grains, metrics, filters, join paths, and expected output tables/files."
            "\n- If multiple database sources are selected, add a directive comment at the top of each SQL block: `-- source: <id|label|database>` so runtime routes the query to the intended source."
            "\n- Then execute one or more read-only SQL blocks to build smaller materialized extracts, cubes, samples, object lists, or candidate-risk sets. Each SQL code block must contain exactly one SQL statement."
            "\n- For MaxCompute/ODPS, push filtering, joins, grouping, sampling, and risk-candidate construction into ODPS SQL first. Use `execute_sql()` for immediate result reads, `run_sql()` for long jobs with Logview monitoring, and InstanceTunnel only for controlled result extraction. Never pull full ODPS tables into Python/R before SQL reduction."
            "\n- Use Python/R only after SQL has reduced the data to a manageable analytical dataset."
            "\n- Use Python for modeling, feature engineering, anomaly scoring, and iterative object traversal after SQL extracts are materialized. Use R/ggplot2 for important statistical graphics and polished report figures."
            "\n- If SQL has produced a named list of high-risk objects, iterate through each object to generate object-level evidence, risk explanation, and review suggestions rather than only reporting aggregate totals."
            "\n- Prefer multiple targeted SQL blocks over one huge query; each block should state its purpose in `<Analyze>` before execution."
            if analysis_language == "en"
            else "\n\n**已连接数据库的 SQL-first 取数规则**："
            "\n- 硬性规则：只要本轮已连接数据库数据源，第一次可执行数据库访问必须是只读 `<Code>```sql` 块。禁止先用 Python/R 连接数据库、read_sql 或扫描表。"
            "\n- Python/R 只允许在两种情况下先于 SQL：用户上传的 CSV/Excel 文件，或明确的小型本地文件；不得用于首次访问已连接数据库。"
            "\n- 面对非平凡数据库分析任务时，不要一开始就用 Python/R 扫描大表；必须先制定取数计划。"
            "\n- 先识别分析所需主体、粒度、指标、过滤条件、Join 路径和预期输出数据集。"
            "\n- 当同时选择了多个数据库数据源时，每段 SQL 顶部都要添加 `-- source: <id|label|database>` 注释，显式指定本段 SQL 的目标数据源。"
            "\n- 然后用一段或多段只读 SQL 构建更小的物化取数结果、汇总立方体、样本、对象清单或风险候选集。每个 SQL 代码块只能包含一条 SQL 语句。"
            "\n- 对 MaxCompute/ODPS，必须先在 ODPS SQL 中完成过滤、关联、分组、抽样和风险候选集构建。需要立即读取结果时使用 `execute_sql()`，长任务使用 `run_sql()` 并结合 Logview 监控；只有在受控结果集上才使用 InstanceTunnel。禁止在 SQL 压缩前把 ODPS 全表拉入 Python/R。"
            "\n- 只有在 SQL 已经把数据压缩为可承载的分析数据集之后，再使用 Python/R 做深度分析、统计建模和可视化。"
            "\n- SQL 物化结果后，Python 用于建模、特征工程、异常评分和逐对象遍历；重要统计图和正式报告图优先使用 R/ggplot2 生成。"
            "\n- 当 SQL 已产出重点对象或高风险对象名单时，必须逐一遍历对象，补充对象级证据、风险解释和复核建议，不要只给总体汇总。"
            "\n- 优先使用多段有明确目的的小 SQL，而不是一条巨大 SQL；每段 SQL 执行前应在 `<Analyze>` 中说明目的。"
        )
    data_scale_processing_skill_prompt = (
        "\n\n**Data scale processing skill (mandatory routing rule)**:"
        "\n- Before analysis, classify the source as LARGE database, MEDIUM database/dataset, or SMALL file/dataset by row count, table width, join complexity, and memory risk."
        "\n- LARGE SQL databases: start from business objective + data dictionary, decompose required datasets one by one, then run targeted read-only SQL extracts/aggregations. Never load full large tables into Python/R. Use explicit columns, CTEs, filters, date ranges, join keys, GROUP BY, LIMIT for previews, and materialize compact result datasets before Python/R analysis."
        "\n- Connected SQL databases: the first executable query layer is always SQL-first. Generate compact CSV/Parquet extracts before Python/R, except for uploaded CSV/Excel or clearly small local files."
        "\n- LARGE SQL databases: start from business objective + data dictionary, decompose required datasets one by one, then run targeted read-only SQL extracts/aggregations. Never load full large tables into Python/R. Use explicit columns, CTEs, filters, date ranges, join keys, GROUP BY, LIMIT for previews, and materialize compact result datasets before Python/R analysis."
        "\n- MEDIUM datasets: push joins/filters/aggregations to SQL when connected to a database; otherwise use chunked reads, dtype selection, selected columns, sampling only for exploration, and persist intermediate CSV/Parquet outputs."
        "\n- SMALL files: direct Python/R analysis is acceptable after schema profiling, but still inspect shape, missing values, keys, and time ranges first."
        "\n- In `<Analyze>`, present a clear task queue: dataset needed -> fields/tables -> SQL or Python/R method -> output artifact -> validation check."
        "\n- SQL scripts must be standardized: purpose comment, dialect assumption, explicit selected fields, named CTEs, single read-only statement, stable aliases, row-count/preview validation, and no SELECT *. For PostgreSQL, derived-expression grouping should use a CTE/subquery or repeat the full expression in GROUP BY."
        if analysis_language == "en"
        else "\n\n**数据规模处理技能（必须执行的路由规则）**："
        "\n- 分析开始前，必须按记录量、字段宽度、Join 复杂度和内存风险，将数据源判定为大型数据库、中等数据库/数据集，或小型数据文件。"
        "\n- 大型 SQL 数据库：起点是理解业务目标并对照数据字典，把任务拆成逐个所需数据集；随后使用只读 SQL 分步取数、过滤、聚合和物化结果。禁止用 Python/R 直接全表扫描或一次性拉取大表。SQL 必须显式字段、CTE 命名、过滤条件、时间范围、Join 键、GROUP BY、预览 LIMIT，并先产出紧凑分析数据集。"
        "\n- 已连接 SQL 数据库：第一次可执行查询层总是 SQL-first，先生成紧凑 CSV/Parquet 结果再进入 Python/R；CSV/Excel 上传文件或明确小文件除外。"
        "\n- 大型 SQL 数据库：起点是理解业务目标并对照数据字典，把任务拆成逐个所需数据集；随后使用只读 SQL 分步取数、过滤、聚合和物化结果。禁止用 Python/R 直接全表扫描或一次性拉取大表。SQL 必须显式字段、CTE 命名、过滤条件、时间范围、Join 键、GROUP BY、预览 LIMIT，并先产出紧凑分析数据集。"
        "\n- 中等数据库/数据集：优先把 Join、过滤、聚合下推到数据库；若为文件数据，使用分块读取、dtype/列选择、必要抽样探查和中间 CSV/Parquet 落盘，避免无意义全量常驻内存。"
        "\n- 小型数据文件：完成结构探测后可直接用 Python/R 分析，但仍必须先检查行列规模、缺失值、主键/关联键、时间覆盖范围和异常值。"
        "\n- 在 `<Analyze>` 中给用户清晰任务排列：所需数据集 -> 字段/表 -> SQL 或 Python/R 处理方式 -> 输出文件 -> 校验点。"
        "\n- SQL 脚本必须规范：写明目的注释、方言假设、显式选择字段、命名 CTE、单条只读语句、稳定别名、行数/预览校验，严禁 SELECT *。若数据库是 PostgreSQL，派生表达式聚合必须使用 CTE/子查询，或在 GROUP BY 中重复完整表达式。"
    )
    data_dictionary_prompt = (
        "\n\n**Use knowledge-base data dictionary understanding before deep analysis**:"
        "\n- Before large-scale extraction/modeling, infer business meaning of key tables/fields from schema names, sample values, join relationships, and any pre-uploaded data dictionary definitions in the knowledge base."
        "\n- Treat user-reviewed `ai_understanding` definitions in the knowledge base as the current source of truth."
        "\n- If you infer a better semantic explanation during analysis, continue with that assumption and phrase it explicitly in `<Analyze>` or `<Answer>` when relevant; do not stop for confirmation."
        "\n- Do not output `<DataDictionary>` blocks, do not ask the user to confirm field semantics in a popup, and do not interrupt analysis for dictionary confirmation."
        if analysis_language == "en"
        else "\n\n**深度分析前优先使用知识库中的数据字典理解**："
        "\n- 在大规模取数或建模前，先结合表名、字段名、样例值、表间关联路径，以及知识库中预上传的数据字典定义来判断关键字段的业务含义。"
        "\n- 对于知识库中用户已审阅保存的 `ai_understanding` 字段定义，默认视为当前语义真值。"
        "\n- 若分析过程中推断出更好的语义解释，可在 `<Analyze>` 或 `<Answer>` 中明确说明当前采用的假设，并继续分析；不要中断等待确认。"
        "\n- 不要输出 `<DataDictionary>` 标签块，不要要求用户通过弹窗确认字段语义，也不要因为数据字典确认而打断分析流程。"
    )
    signature_safety_prompt = (
        "\n\n**函数调用安全（必须遵守）**："
        "\n- 先核对函数签名与参数，再执行。"
        "\n- 对第三方库仅使用已支持参数，避免臆造 keyword。"
        "\n- 复用函数时确保定义与调用一致。"
    )
    methodology_integration_prompt = (
        "\n\n**方法执行要求（简版）**："
        "\n- 遵循 数据理解→假设→验证→结论→交付 的闭环。"
        "\n- `<Analyze>` 说明当前假设与验证计划；`<Code>` 执行可验证动作；`<Answer>` 给出可解释结论。"
        "\n- 证据不足时必须明确标注并提出补充数据建议。"
    )
    marketplace_integration_prompt = _build_marketplace_integration_prompt(username, analysis_language)
    report_architect_skill_prompt = (
        "\n\n**Report architect skill (must apply before delivering files)**:"
        "\n- Before generating PDF/DOCX/PPTX, first organize the report into a clear Markdown hierarchy with headings and subheadings."
        "\n- Use a stable narrative flow: overview and scope -> core findings -> evidence and charts -> risk interpretation -> recommendations and next steps."
        "\n- Every major section must begin with one summary sentence, then present evidence, then explain impact; avoid dumping long unstructured paragraphs."
        "\n- Charts must appear immediately after the paragraph they support rather than being grouped at the end."
        "\n- Do not put heading lines inside bullet/numbered lists; do not leave Markdown symbols such as `#`, `##`, `**` visible in final report prose."
        "\n- For each chart, use exactly one caption below the image; do not repeat the same chart title as a separate italic paragraph."
        "\n- The final report must end with an analytical summary section."
        "\n- If the current analysis output is fragmented, rewrite it into a polished report structure before calling report export helpers."
        if analysis_language == "en"
        else "\n\n**高级报告编排技能（生成报告前必须应用）**："
        "\n- 在生成 PDF、DOCX、PPTX 前，先把报告整理成具有明确标题层级的 Markdown 结构。"
        "\n- 报告叙事顺序固定为：分析概览与范围 → 核心发现 → 证据与图表 → 风险研判 → 建议与下一步。"
        "\n- 每个主要章节先给一句总述，再展开证据，再解释影响；禁止堆砌没有层次的大段文字。"
        "\n- 图表必须紧跟其所支撑的结论段落，不得集中堆在报告末尾。"
        "\n- 不要把标题行写成项目符号或编号列表；最终报告正文不得露出 `#`、`##`、`**` 等 Markdown 标记。"
        "\n- 每张图只保留一个置于图下方的图题，不要在图片 Markdown 后再重复一行斜体图题。"
        "\n- 报告最后必须设置“分析小结”部分，对核心发现、风险判断和后续处置作收束。"
        "\n- 如果当前分析输出零散，必须先整理成成稿式报告结构，再调用报告导出工具。"
    )

    system_prompt = assemble_system_prompt(
        modules=[
            get_compact_system_prompt_with_fonts(),
            build_brief_yutu_context(max_items=3, max_chars=900),
            selected_strategy_prompt,
            selected_mode_prompt,
            temp_hint,
            report_types_prompt,
            signature_safety_prompt,
            marketplace_integration_prompt,
            methodology_integration_prompt,
            report_architect_skill_prompt,
            report_prompt,
            database_source_prompt,
            runtime_language_prompt,
            runtime_library_prompt,
            sql_first_prompt,
            data_scale_processing_skill_prompt,
            data_dictionary_prompt,
            language_prompt,
        ],
        max_chars=6800,
    )

    language_enforcer_prompt = (
        "CRITICAL OUTPUT RULE: Respond in English only for all user-facing narrative text. "
        "Do not output Chinese characters in Analyze/Understand/Answer/TaskTree/DataDictionary/report text. "
        "Keep structural tags unchanged."
        if analysis_language == "en"
        else "关键输出规则：所有面向用户的自然语言文本必须使用简体中文（包括 Analyze/Understand/Answer/TaskTree/DataDictionary/报告正文）。结构化标签保持不变。"
    )

    # Check if system prompt is already there, if not, insert it
    if not messages or messages[0]["role"] != "system":
        messages.insert(0, {"role": "system", "content": system_prompt})

    if len(messages) < 2 or messages[1].get("role") != "system" or messages[1].get("content") != language_enforcer_prompt:
        messages.insert(1, {"role": "system", "content": language_enforcer_prompt})

    # Control protocol must survive the general prompt's character budget.
    protocol_prompt = _build_task_execution_protocol(analysis_mode, messages)
    messages.insert(2, {"role": "system", "content": protocol_prompt})

    # Methodology prompt is also injected as a standalone system message so it
    # survives the general prompt's character budget. It is purely additive:
    # any failure only skips the injection and never affects the main flow.
    try:
        from analysis_methodology import build_analysis_methodology_prompt

        methodology_prompt = build_analysis_methodology_prompt(analysis_language)
        if methodology_prompt:
            messages.insert(3, {"role": "system", "content": methodology_prompt})
    except Exception:
        logging.getLogger(__name__).exception(
            "analysis methodology prompt unavailable; continuing without it"
        )

    original_cwd = os.getcwd()
    WORKSPACE_DIR = get_session_workspace(session_id, username)
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    # 创建 generated 子文件夹用于存放代码生成的文件
    GENERATED_DIR = os.path.join(WORKSPACE_DIR, "generated")
    os.makedirs(GENERATED_DIR, exist_ok=True)
    # 记录本轮开始前已有的报告快照，避免同名文件被覆盖后仍被误判为“未生成”
    generated_dir_path = Path(GENERATED_DIR)
    preexisting_report_snapshot = _collect_generated_report_snapshot(generated_dir_path)
    # 创建 converted 子文件夹用于存放 UTF-8 转换后的文件
    CONVERTED_DIR = os.path.join(WORKSPACE_DIR, "converted")
    os.makedirs(CONVERTED_DIR, exist_ok=True)
    history_recorder.log(
        stage="prompt",
        event="prompt_prepared",
        status="running",
        message="system prompt assembled",
        details={
            "system_prompt_chars": len(system_prompt or ""),
            "language_enforcer_chars": len(language_enforcer_prompt or ""),
            "database_context_chars": len(database_data_context or ""),
            "database_source_prompt_chars": len(database_source_prompt or ""),
            "system_prompt_preview": _truncate_history_text(system_prompt, 1200)
            if analysis_history_settings.get("capture_prompt_preview", True)
            else "",
        },
    )
    # print(messages)
    if messages and messages[0]["role"] == "assistant":
        messages = messages[1:]
    elif len(messages) > 1 and messages[0]["role"] == "system" and messages[1]["role"] == "assistant":
        # Keep system prompt, but skip the first assistant message if it's misplaced
        messages = [messages[0]] + messages[2:]

    if messages and messages[-1]["role"] == "user":
        user_message = messages[-1]["content"]
        # 总是使用当前 session 的 WORKSPACE_DIR 获取文件信息
        file_info = collect_file_info(WORKSPACE_DIR)
        if file_info:
            file_info = trim_text_for_budget(file_info, max_chars=2200)
        data_sections: List[str] = []
        if file_info:
            data_sections.append(file_info)
        if loaded_data_profile_context:
            data_sections.append(loaded_data_profile_context)
        if database_data_context:
            data_sections.append(database_data_context)
        if external_knowledge_context:
            data_sections.append(external_knowledge_context)

        if data_sections:
            merged_data_sections = trim_text_for_budget("\n\n".join(data_sections), max_chars=5200)
            messages[-1][
                "content"
            ] = f"# Instruction\n{user_message}\n\n# Data\n{merged_data_sections}"
        else:
            messages[-1]["content"] = f"# Instruction\n{user_message}"
        # A separate bounded section preserves the existing data/report prompt budget.
        messages = attach_knowledge_context(messages, project_knowledge_context)
        from confirmed_dictionary import attach_dictionary_context
        messages = attach_dictionary_context(messages, data_dictionary_context)
        if table_catalog_sections:
            # 与知识、字典并列的独立段，不占 # Data 的预算。
            from table_catalog import attach_table_catalog_context

            messages = attach_table_catalog_context(messages, "\n\n".join(table_catalog_sections))
        if table_description_context:
            # 紧接在表目录之后，同样是独立段，不占 # Data 的预算。
            from table_descriptions import attach_context as attach_table_description_context

            messages = attach_table_description_context(messages, table_description_context)
        if knowledge_username:
            from tactics.learning import build_tactics_context
            from tactics_runtime import attach_tactics_context
            try:
                tactics_context = build_tactics_context(
                    Path(_get_user_config_dir(knowledge_username)) / "tactics",
                    latest_user_query, budget=5000, run_id=history_recorder.run_id,
                )
                messages = attach_tactics_context(messages, tactics_context)
                history_recorder.log(
                    stage="knowledge", event="tactics_context_prepared", status="running",
                    message="已检索审核战法供本轮参考；实际采用步骤须以执行证据核对",
                    details={"context_chars": len(tactics_context),
                             "context_preview": tactics_context[:1200]},
                )
            except Exception:
                logging.getLogger(__name__).exception("Tactics context retrieval failed")
                history_recorder.log(
                    stage="knowledge", event="tactics_context_unavailable", status="warning",
                    message="战法检索暂不可用，本轮保留原分析流程", details={},
                )
        history_recorder.log(
            stage="prompt",
            event="user_message_prepared",
            status="running",
            message="user instruction merged with runtime data context",
            details={
                "user_message_preview": _truncate_history_text(user_message, 600),
                "file_info_chars": len(file_info or ""),
                "merged_data_chars": len((messages[-1].get("content") or "")),
                "has_uploaded_data_profile_context": bool(loaded_data_profile_context),
                "has_database_context": bool(database_data_context),
                "has_table_catalog": bool(table_catalog_sections),
                "has_external_knowledge_context": bool(external_knowledge_context),
                "external_knowledge_connectors": external_knowledge_used_connectors,
            },
        )
    # print("111",messages)
    initial_workspace = set(workspace)
    finished = False
    exe_output = None
    llm_client, llm_model, runtime_provider = get_runtime_llm(model_provider)
    round_count = 0
    consecutive_empty_llm_rounds = 0
    history_final_status = "completed"
    history_final_message = "analysis session finished"
    sql_materialized_this_run = False
    waiting_for_task_selection = False
    invalid_tasktree_rounds = 0
    task_runtime = None
    if knowledge_username:
        try:
            task_runtime = AnalysisTaskRuntime(
                TASK_EXECUTION_STORE, knowledge_username, session_id,
                history_recorder.run_id, WORKSPACE_DIR, plan=task_plan,
            )
            if task_runtime_ref is not None:
                task_runtime_ref["runtime"] = task_runtime
        except (ValueError, OSError):
            logging.getLogger(__name__).exception("Task tracking could not start")
            history_recorder.finalize(status="failed", message="任务账本无法初始化", details={})
            yield "<Answer>任务计划无法安全恢复，请检查任务计划或保存状态后重试。</Answer>"
            return
    while not finished and round_count < MAX_AGENT_ROUNDS:
        round_count += 1
        history_recorder.log(
            stage="round",
            event="round_started",
            status="running",
            message=f"analysis round {round_count} started",
            details={
                "round": round_count,
                "message_count": len(messages),
                "workspace_dir": WORKSPACE_DIR,
            },
        )
        visible_round_block = (
            "\n<Analyze>\n"
            f"第 {round_count} 轮分析已启动：正在整理任务目标、数据上下文、工作区文件和模型请求，准备生成下一步分析或执行代码。\n"
            "</Analyze>\n"
        )
        assistant_reply += visible_round_block
        yield visible_round_block
        # 在每次 LLM 生成前，检查是否有用户提交的“过程指导/Side Task”
        guidance = SESSION_GUIDANCE.pop(session_id, None)
        if guidance:
            guidance_msg = {
                "role": "user",
                "content": f"【风调雨顺 - 过程指导/Side Task】: {guidance}\n\n请将此需求、方法或条件与你当前正在进行的任务结合起来考虑，并在下一步分析方案中予以体现。请确保不中断整体分析项目的连贯性。"
            }
            messages.append(guidance_msg)
            print(f"[Side Guidance] Injecting guidance into session {session_id}")
            history_recorder.log(
                stage="guidance",
                event="guidance_injected",
                status="running",
                message="side guidance injected into current round",
                details={
                    "round": round_count,
                    "guidance_preview": _truncate_history_text(guidance, 500),
                },
            )

        request_messages = _normalize_messages_for_llm_request([
            {"role": "system", "content": build_artifact_context(Path(WORKSPACE_DIR))},
            *dialect_contexts,
            *messages,
            *([{"role": "system", "content": task_runtime.prompt()}] if task_runtime else []),
        ])
        stop_sequences = [
            "</Code>",
            "</code>",
            "</DataDictionary>",
            "</datadictionary>",
        ]
        if not task_runtime or task_runtime.ledger is None:
            stop_sequences.extend(["</TaskTree>", "</tasktree>"])
        if _provider_supports_vllm_controls(runtime_provider):
            stop_sequences.extend([
                "</s>",
                "<|endoftext|>",
                "<|im_end|>",
            ])

        request_kwargs: Dict[str, Any] = {
            "model": llm_model,
            "messages": request_messages,
            "temperature": effective_temperature,
            "stream": True,
            "stop": stop_sequences,
            "stream_options": {"include_usage": True},
        }
        if _provider_supports_vllm_controls(runtime_provider):
            request_kwargs["extra_body"] = {
                "add_generation_prompt": False,
                "max_new_tokens": 32768,
            }

        history_recorder.log(
            stage="llm",
            event="llm_request_started",
            status="running",
            message=f"llm request started for round {round_count}",
            details={
                "round": round_count,
                "provider": _sanitize_model_provider_for_history(runtime_provider),
                "model": llm_model,
                "message_count": len(request_messages),
                "raw_message_count": len(messages),
                "temperature": effective_temperature,
                "has_extra_body": "extra_body" in request_kwargs,
            },
        )

        response = None
        try:
            for progress_kind, progress_value in _create_llm_stream_with_progress_events(
                lambda cancel_event: _create_chat_completion_with_retry(
                    llm_client,
                    request_kwargs,
                    cancel_event=cancel_event,
                ),
                interval=5,
                on_abandon=lambda: _close_llm_response(llm_client),
            ):
                if progress_kind == "progress":
                    waited_seconds = int(progress_value or 0)
                    if normalize_analysis_language(analysis_language) == "en":
                        connect_text = (
                            f"Round {round_count} is establishing the model streaming connection; "
                            f"waited {waited_seconds} seconds."
                        )
                    else:
                        connect_text = (
                            f"第 {round_count} 轮正在建立模型流式连接，已等待 {waited_seconds} 秒；"
                            "系统正在保持请求并等待模型服务返回首个流。"
                        )
                    connect_block = f"\n<Analyze>\n{connect_text}\n</Analyze>\n"
                    assistant_reply += connect_block
                    yield connect_block
                    history_recorder.log(
                        stage="llm",
                        event="llm_stream_connection_waiting",
                        status="running",
                        message=connect_text,
                        details={
                            "round": round_count,
                            "provider": _sanitize_model_provider_for_history(runtime_provider),
                            "model": llm_model,
                            "waited_seconds": waited_seconds,
                        },
                    )
                elif progress_kind == "result":
                    response = progress_value
        except Exception as create_exc:
            history_final_status = "failed"
            history_final_message = f"llm request failed: {create_exc}"
            history_recorder.log(
                stage="llm",
                event="llm_request_failed",
                status="failed",
                message=history_final_message,
                details={"round": round_count},
            )
            error_block = _build_streaming_answer_error(str(create_exc))
            assistant_reply += error_block
            yield error_block
            break
        if response is None:
            history_final_status = "failed"
            history_final_message = "llm request failed before stream object was created"
            error_block = _build_streaming_answer_error(history_final_message)
            assistant_reply += error_block
            yield error_block
            break

        cur_res = ""
        tasktree_stream = (ControlStream(confirmed_plan=task_runtime.ledger is not None)
                           if task_runtime else TaskTreeStream())
        last_finish_reason = None
        saw_final_answer_this_round = False
        stream_chunk_count = 0
        stream_char_count = 0
        next_chunk_progress = int(analysis_history_settings.get("stream_progress_chunk_interval", 12))
        next_char_progress = int(analysis_history_settings.get("stream_progress_char_interval", 500))
        llm_first_token_received = False
        llm_wait_started_at = time_module.monotonic()
        stream_progress = StreamProgress.start(llm_wait_started_at, content_timeout_seconds=content_wait_timeout())
        reasoning_chunk_count = 0
        content_wait_expired = False
        llm_status_index = 0
        llm_first_token_latency_ms: Optional[float] = None
        llm_last_usage: Optional[Dict[str, Any]] = None
        llm_stream_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue(maxsize=64)
        llm_reader_stop = threading.Event()

        def _read_llm_stream(stream, events, stopped) -> None:
            def enqueue(kind, payload):
                while not stopped.is_set():
                    try:
                        events.put((kind, payload), timeout=0.2)
                        return
                    except queue.Full:
                        continue
            try:
                for stream_chunk in stream:
                    if stopped.is_set():
                        break
                    enqueue("chunk", stream_chunk)
            except Exception as stream_exc:
                enqueue("error", stream_exc)
            finally:
                enqueue("done", None)

        llm_stream_thread = threading.Thread(
            target=_read_llm_stream,
            args=(response, llm_stream_queue, llm_reader_stop),
            name=f"analysis-llm-stream-reader-{session_id}-{round_count}",
            daemon=True,
        )
        llm_stream_thread.start()
        try:
            while True:
                stream_progress, wait_event = stream_progress.poll(time_module.monotonic())
                if wait_event:
                    llm_status_index += 1
                    waited_seconds = wait_event["seconds_without_content"]
                    activity = wait_event["activity"]
                    if wait_event["kind"] == "timeout":
                        history_final_status = "failed"
                        history_final_message = f"模型持续 {waited_seconds} 秒未返回可执行正文，已结束本次请求；可保留任务条件重试或调整模型推理预算。"
                        history_recorder.log(stage="llm", event="llm_content_wait_timeout", status="failed",
                                             message=history_final_message,
                                             details={"round": round_count, "activity": activity,
                                                      "reasoning_chunk_count": reasoning_chunk_count})
                        error_block = _build_streaming_answer_error(history_final_message)
                        assistant_reply += error_block
                        yield error_block
                        content_wait_expired = True
                        break
                    activity_text = {
                        "reasoning": "模型正在推理，尚未返回下一段可执行正文",
                        "metadata": "已收到模型连接信息，尚未返回下一段正文",
                        "silent": "暂未收到模型新数据，系统正在监控连接",
                        "content": "系统正在等待下一段分析正文",
                    }[activity]
                    status_text = f"第 {round_count} 轮：{activity_text}；距上一段正文 {waited_seconds} 秒。"
                    history_recorder.log(
                        stage="llm", event="llm_stream_heartbeat", status="running", message=status_text,
                        details={"round": round_count, "activity": activity,
                                 "waited_seconds": waited_seconds, "heartbeat_index": llm_status_index,
                                 "chunk_count": stream_chunk_count, "char_count": stream_char_count,
                                 "reasoning_chunk_count": reasoning_chunk_count},
                    )
                    visible_wait_block = f"\n<Analyze>\n{status_text}\n</Analyze>\n"
                    assistant_reply += visible_wait_block
                    yield visible_wait_block
                try:
                    item_kind, item_payload = llm_stream_queue.get(timeout=1)
                except queue.Empty:
                    continue

                if item_kind == "done":
                    break
                if item_kind == "error":
                    raise item_payload

                chunk = item_payload
                chunk_delta = chunk.choices[0].delta if chunk.choices else None
                has_content = bool(getattr(chunk_delta, "content", None))
                has_reasoning = bool(getattr(chunk_delta, "reasoning_content", None) or getattr(chunk_delta, "reasoning", None))
                stream_progress = stream_progress.observe(time_module.monotonic(), content=has_content, reasoning=has_reasoning)
                if has_reasoning:
                    reasoning_chunk_count += 1
                    if reasoning_chunk_count == 1:
                        history_recorder.log(stage="llm", event="llm_reasoning_activity", status="running",
                                             message="model reasoning activity received; waiting for visible content",
                                             details={"round": round_count, "reasoning_chunk_count": 1})
                usage_obj = getattr(chunk, "usage", None)
                if isinstance(usage_obj, dict):
                    llm_last_usage = {
                        "prompt_tokens": usage_obj.get("prompt_tokens"),
                        "completion_tokens": usage_obj.get("completion_tokens"),
                        "total_tokens": usage_obj.get("total_tokens"),
                    }
                elif usage_obj is not None:
                    llm_last_usage = {
                        "prompt_tokens": getattr(usage_obj, "prompt_tokens", None),
                        "completion_tokens": getattr(usage_obj, "completion_tokens", None),
                        "total_tokens": getattr(usage_obj, "total_tokens", None),
                    }
                if chunk.choices:
                    choice = chunk.choices[0]
                    last_finish_reason = choice.finish_reason
                    if choice.delta.content is not None:
                        delta = choice.delta.content
                        if delta == "":
                            continue
                        if not llm_first_token_received:
                            llm_first_token_received = True
                            llm_first_token_latency_ms = round(
                                (time_module.monotonic() - llm_wait_started_at) * 1000, 1
                            )
                        cur_res += delta
                        stream_chunk_count += 1
                        stream_char_count += len(delta)
                        if analysis_history_settings.get("capture_stream_progress", True) and (
                            stream_chunk_count >= next_chunk_progress or stream_char_count >= next_char_progress
                        ):
                            history_recorder.log(
                                stage="llm",
                                event="llm_stream_progress",
                                status="running",
                                message=f"round {round_count} streamed {stream_char_count} chars",
                                details={
                                    "round": round_count,
                                    "chunk_count": stream_chunk_count,
                                    "char_count": stream_char_count,
                                    "text_preview": (cur_res[-240:] if len(cur_res) > 240 else cur_res),
                                },
                            )
                            next_chunk_progress += int(analysis_history_settings.get("stream_progress_chunk_interval", 12))
                            next_char_progress += int(analysis_history_settings.get("stream_progress_char_interval", 500))
                        visible_delta = tasktree_stream.feed(delta)
                        assistant_reply += visible_delta
                        if visible_delta:
                            yield visible_delta

                if re.search(r"</answer>", cur_res, re.IGNORECASE):
                    saw_final_answer_this_round = True
                    break
                # ---- TaskTree 检测（流式中途发现完整闭合标签） ----
                if (re.search(r"</tasktree>", cur_res, re.IGNORECASE)
                        and (not task_runtime or task_runtime.ledger is None)):
                    break
                # ---- DataDictionary 检测（流式中途发现完整闭合标签） ----
                if (not finished
                        and re.search(r"</datadictionary>", cur_res, re.IGNORECASE)):
                    messages.append({"role": "assistant", "content": cur_res})
                    finished = True
                    break
        finally:
            llm_reader_stop.set()
            close_stream = getattr(response, "close", None)
            if callable(close_stream):
                try:
                    close_stream()
                except Exception:
                    history_recorder.log(stage="llm", event="llm_stream_close_failed",
                                         status="running", message="model stream cleanup failed", details={})
        if content_wait_expired:
            break
        stream_tail = tasktree_stream.finish()
        assistant_reply += stream_tail
        if stream_tail:
            yield stream_tail
        llm_has_tasktree = bool(re.search(r"<tasktree>", cur_res, re.IGNORECASE))
        llm_has_datadictionary = bool(re.search(r"<datadictionary>", cur_res, re.IGNORECASE))
        llm_has_code = bool(re.search(r"<code>|```", cur_res, re.IGNORECASE))
        llm_has_visible_output = bool(cur_res.strip())
        history_recorder.log(
            stage="llm",
            event="llm_response_completed",
            status="running",
            message=f"llm response completed for round {round_count}",
            details={
                "round": round_count,
                "finish_reason": last_finish_reason,
                "chunk_count": stream_chunk_count,
                "char_count": stream_char_count,
                "first_token_latency_ms": llm_first_token_latency_ms,
                "usage": llm_last_usage,
                "text_preview": (cur_res[-240:] if len(cur_res) > 240 else cur_res),
                "saw_final_answer": saw_final_answer_this_round,
                "has_tasktree": llm_has_tasktree,
                "has_datadictionary": llm_has_datadictionary,
                "has_code": llm_has_code,
                "has_visible_output": llm_has_visible_output,
            },
        )

        empty_llm_round = (
            last_finish_reason == "stop"
            and not saw_final_answer_this_round
            and not llm_has_tasktree
            and not llm_has_datadictionary
            and not llm_has_code
            and not llm_has_visible_output
        )
        if empty_llm_round:
            consecutive_empty_llm_rounds += 1
            abort_due_to_empty_rounds = consecutive_empty_llm_rounds >= MAX_EMPTY_LLM_ROUNDS
            history_recorder.log(
                stage="llm",
                event="llm_empty_round_detected",
                status="warning" if abort_due_to_empty_rounds else "running",
                message=(
                    f"analysis stopped after {consecutive_empty_llm_rounds} consecutive empty llm rounds"
                    if abort_due_to_empty_rounds
                    else f"round {round_count} produced no visible llm output"
                ),
                details={
                    "round": round_count,
                    "consecutive_empty_rounds": consecutive_empty_llm_rounds,
                    "finish_reason": last_finish_reason,
                    "chunk_count": stream_chunk_count,
                },
            )
            if abort_due_to_empty_rounds:
                history_final_status = "warning"
                history_final_message = f"analysis stopped after {consecutive_empty_llm_rounds} consecutive empty llm rounds"
                empty_round_block = (
                    "<Answer>\n"
                    "模型连续返回空响应，当前分析已自动停止，避免继续空转。\n"
                    "建议切换模型或 provider、缩小分析范围，或先执行更小粒度的 SQL/数据探查后再继续。\n"
                    "</Answer>\n"
                )
                assistant_reply += empty_round_block
                yield empty_round_block
                finished = True
                continue
            needs_selection = (
                str(analysis_mode).lower() == "interactive"
                and not _has_user_task_selection(messages)
            )
            recovery_prompt = (
                "上一轮模型返回了空响应，请继续推进，不要返回空内容。\n"
                + (
                    '当前交互模式尚未选择任务，请输出合法JSON任务清单<TaskTree>{"tasks":[{"id":"1","name":"任务名称","description":"说明"}]}</TaskTree>。'
                    if needs_selection else
                    "当前任务已进入执行阶段，不要输出TaskTree或要求重新选择；请继续下一步<Analyze>/<Code>，完成分析及报告后输出<Answer>。"
                )
            )
            messages.append({"role": "user", "content": recovery_prompt})
            history_recorder.log(
                stage="llm",
                event="llm_empty_round_recovery_prompt_injected",
                status="running",
                message="empty llm round recovery prompt injected",
                details={
                    "round": round_count,
                    "consecutive_empty_rounds": consecutive_empty_llm_rounds,
                },
            )
            continue
        else:
            consecutive_empty_llm_rounds = 0

        if finished:
            # 已因 </Answer> / </TaskTree> / </DataDictionary> 结束，跳过后续代码执行逻辑
            continue

        has_tasktree_open = llm_has_tasktree
        if has_tasktree_open and task_runtime and task_runtime.ledger is not None:
            cur_res = re.sub(r'<tasktree>.*?(?:</tasktree>|$)', '', cur_res, flags=re.I | re.S)
            has_tasktree_open = False
            messages.append({"role": "user", "content":
                "任务计划已确认，重复TaskTree已忽略；同轮合法TaskProgress仍会处理。"
                "请按现有账本逐项执行和验收，不要重新规划；未细化待开始任务先用expand展开。"})
            history_recorder.log(stage="planner", event="tasktree_ignored_during_execution",
                                 status="running", message="confirmed ledger preserved", details={"round": round_count})
        if has_tasktree_open:
            has_tasktree_close = bool(re.search(r"</tasktree>", cur_res, re.IGNORECASE))
            raw_tree = re.split(r"<tasktree>", cur_res, flags=re.IGNORECASE)[1]
            raw_tree = re.split(r"</tasktree>", raw_tree, flags=re.IGNORECASE)[0]
            parsed_tree = parse_task_tree(raw_tree)
            if parsed_tree and not has_tasktree_close:
                try:
                    tree_text = raw_tree.strip()
                    _, end = json.JSONDecoder().raw_decode(tree_text)
                    if tree_text[end:].strip():
                        parsed_tree = None
                except (ValueError, TypeError):
                    parsed_tree = None
            if task_runtime and parsed_tree and not task_runtime.validate_plan(parsed_tree):
                parsed_tree = None
            action = task_tree_action(analysis_mode, _has_user_task_selection(messages), bool(parsed_tree))
            if task_runtime and action == "continue" and task_runtime.ledger is None:
                try:
                    task_runtime.accept_plan(parsed_tree)
                    history_recorder.log(stage="tasks", event="task_plan_registered", status="running",
                                         message="结构化任务计划已登记", details={"round": round_count})
                    messages.append({"role": "user", "content": "任务计划已登记，请用TaskProgress开始首个叶任务，不等待再次确认。"})
                except (ValueError, TypeError):
                    invalid_tasktree_rounds += 1
                    messages.append({"role": "user", "content": "计划或验收条件无效；父节点仅分组，各叶任务须分别列出requirements，请重新输出合法TaskTree。"})
                    if invalid_tasktree_rounds >= 2:
                        history_final_status = "warning"
                        history_final_message = "任务计划两次未通过校验，未执行分析"
                        finished = True
                continue
            if action == "wait":
                tree_block = "<TaskTree>" + json.dumps(parsed_tree, ensure_ascii=False) + "</TaskTree>"
                assistant_reply += tree_block
                yield tree_block
                messages.append({"role": "assistant", "content": tree_block})
                waiting_for_task_selection = True
                history_final_status = "waiting_input"
                history_final_message = "任务清单已校验，等待用户选择后继续分析"
                finished = True
            elif action == "repair":
                invalid_tasktree_rounds += 1
                history_recorder.log(stage="planner", event="tasktree_validation_failed",
                                     status="running", message="invalid task tree; requesting bounded repair",
                                     details={"attempt": invalid_tasktree_rounds})
                if invalid_tasktree_rounds >= 2:
                    history_final_status = "warning"
                    history_final_message = "模型两次返回无效任务清单，尚未执行分析，请重试或切换模型"
                    finished = True
                else:
                    messages.append({"role": "user", "content":
                        '任务树格式未通过校验。只重新输出合法JSON：<TaskTree>{"tasks":[{"id":"1","name":"任务名称","description":"说明"}]}</TaskTree>；不要包含代码或Markdown列表。'})
            else:
                messages.append({"role": "user", "content":
                    "本轮不需要等待任务选择。请按当前目标及已选任务继续实际执行分析，完成报告并输出<Answer>；不要再次生成TaskTree。"})
                history_recorder.log(stage="planner", event="tasktree_ignored_during_execution",
                                     status="running", message="continue analysis without interactive pause", details={})
            continue

        if task_runtime:
            progress_error = task_runtime.apply_progress(cur_res)
            if progress_error:
                messages.append({"role": "assistant", "content": cur_res})
                messages.append({"role": "user", "content": progress_error + "。按服务端账本修正，不要重新规划已确认任务。"})
                history_recorder.log(stage="tasks", event="task_progress_rejected", status="warning",
                                     message=progress_error, details={"round": round_count})
                if task_runtime.protocol_limit_reached():
                    history_final_status = "warning"
                    history_final_message = "任务协议多次未通过，已保留未完成状态"
                    finished = True
                continue

        has_dictionary_open = re.search(r"<datadictionary>", cur_res, re.IGNORECASE) is not None
        has_dictionary_close = re.search(r"</datadictionary>", cur_res, re.IGNORECASE) is not None
        if has_dictionary_open and not has_dictionary_close:
            if last_finish_reason != "stop":
                history_final_status = "warning"
                history_final_message = "数据字典输出未完整返回，尚未完成字典生成"
                history_recorder.log(stage="planner", event="data_dictionary_truncated",
                                     status="warning", message=history_final_message,
                                     details={"round": round_count, "finish_reason": last_finish_reason})
                finished = True
                continue
            closing_tag = "</DataDictionary>"
            cur_res += closing_tag
            assistant_reply += closing_tag
            yield closing_tag
            messages.append({"role": "assistant", "content": cur_res})
            history_recorder.log(
                stage="planner",
                event="data_dictionary_completed",
                status="running",
                message="data dictionary output was auto-closed after stop sequence",
                details={"round": round_count},
            )
            finished = True
            continue

        has_code_open = re.search(r"<code>", cur_res, re.IGNORECASE) is not None
        has_code_close = re.search(r"</code>", cur_res, re.IGNORECASE) is not None
        has_fenced_code = re.search(r"```\s*(?:python|py|sql|postgresql|mysql|sqlite|mssql|oracle|r|rscript)?\s*\n.*?```", cur_res, re.DOTALL | re.IGNORECASE) is not None

        if last_finish_reason == "stop" and has_code_open and not has_code_close:
            if not re.search(r"</code>\s*$", cur_res, re.IGNORECASE):
                missing_tag = "</Code>"
                cur_res += missing_tag
                assistant_reply += missing_tag
                yield missing_tag
            has_code_close = True

        should_execute_code = (has_code_open and has_code_close) or ((not has_code_open) and has_fenced_code)

        if should_execute_code:
            interactive_mode_enabled = str(analysis_mode or "").strip().lower() == "interactive"
            if interactive_mode_enabled and not _has_user_task_selection(messages):
                if cur_res.strip():
                    messages.append({"role": "assistant", "content": cur_res})
                selection_gate_prompt = (
                    "当前为 interactive 模式，但尚未检测到用户对任务清单的确认。"
                    "请先输出 <TaskTree> 任务分解清单并等待用户勾选确认；"
                    "在收到用户确认前不要执行代码。"
                )
                messages.append({"role": "user", "content": selection_gate_prompt})
                history_recorder.log(
                    stage="planner",
                    event="interactive_gate_blocked_code_execution",
                    status="running",
                    message="interactive mode blocked code execution before task selection",
                    details={
                        "round": round_count,
                        "has_tasktree": has_tasktree_open,
                    },
                )
                continue

            execution_task_id = ""
            if task_runtime:
                try:
                    execution_task_id = task_runtime.execution_task()
                except (ValueError, OSError) as task_error:
                    progress_error = task_runtime.reject_progress(str(task_error)[:300])
                    messages.append({"role": "assistant", "content": cur_res})
                    messages.append({"role": "user", "content": progress_error + "。先按账本登记TaskProgress，再执行代码。"})
                    if task_runtime.protocol_limit_reached():
                        history_final_status = "warning"
                        history_final_message = "任务执行归属未通过校验，未继续执行代码"
                        finished = True
                    continue
            executable_blocks = _extract_executable_blocks(cur_res)
            if executable_blocks:
                messages.append({"role": "assistant", "content": cur_res})
                total_executable_blocks = len(executable_blocks)
                for block_index, executable_block in enumerate(executable_blocks, start=1):
                    code_str = executable_block.get("code") or None
                    code_language = executable_block.get("language") or "python"
                    raw_code_str = code_str or ""
                    sql_first_guard_output = ""
                    execution_stage = (
                        "sql"
                        if code_language == "sql"
                        else "r"
                        if code_language == "r"
                        else "marketplace"
                        if code_language == "marketplace"
                        else "code"
                    )
                    execution_label = (
                        "SQL"
                        if code_language == "sql"
                        else "R"
                        if code_language == "r"
                        else "Marketplace"
                        if code_language == "marketplace"
                        else "code"
                    )

                    if not code_str:
                        continue

                    if task_runtime:
                        task_runtime.execution_task()
                    execution_started_ts = time_module.time()
                    raw_code_archive = {}
                    if task_runtime and code_language == "python":
                        raw_code_archive = task_runtime.save_code(raw_code_str, round_count, block_index)
                    if code_language == "python":
                        if (
                            active_sources
                            and not sql_materialized_this_run
                            and _python_code_appears_to_query_database(raw_code_str)
                        ):
                            sql_first_guard_output = _build_sql_first_guard_message(analysis_language)
                        code_str = Chinese_matplot_str + _table_catalog_python_prelude(table_catalog_helper_dir) + "\n" + code_str
                        # 自动将用户提及的原始文件名映射为 converted/ 目录下的实际文件
                        code_str = normalize_artifact_literals(
                            _rewrite_file_paths(code_str, WORKSPACE_DIR, rewrite_generated_names=False), Path(WORKSPACE_DIR)
                        )
                    elif code_language == "r":
                        code_str = _rewrite_file_paths(code_str, WORKSPACE_DIR)
                    selected_sql_source: Optional[Dict[str, Any]] = None
                    sql_source_reason = ""
                    if code_language == "sql":
                        selected_sql_source, sql_source_reason = _select_sql_source(code_str, active_sources)
                    history_recorder.log(
                        stage=execution_stage,
                        event=f"{execution_stage}_execution_started",
                        status="running",
                        message=f"{execution_label} execution started for round {round_count} block {block_index}/{total_executable_blocks}",
                        details={
                            "round": round_count,
                            "language": code_language,
                            "raw_language": executable_block.get("raw_language") or "",
                            "code_chars": len(code_str),
                            "code_preview": _truncate_history_text(raw_code_str, 700),
                            "task_id": execution_task_id,
                            **raw_code_archive,
                            "block_index": block_index,
                            "block_count": total_executable_blocks,
                            "sql_source_id": (
                                str(selected_sql_source.get("id") or "")
                                if code_language == "sql" and isinstance(selected_sql_source, dict)
                                else ""
                            ),
                            "sql_source_label": (
                                str(selected_sql_source.get("label") or "")
                                if code_language == "sql" and isinstance(selected_sql_source, dict)
                                else ""
                            ),
                            "sql_source_reason": sql_source_reason if code_language == "sql" else "",
                        },
                    )
                    execution_start_block = (
                        "\n<Execute>\n```\n"
                        f"{execution_label} 执行已开始（第 {block_index}/{total_executable_blocks} 块），正在运行并监控输出文件。\n"
                        "```\n</Execute>\n"
                    )
                    assistant_reply += execution_start_block
                    yield execution_start_block
                    def execute_current_block():
                        before = _collect_workspace_file_state(WORKSPACE_DIR)
                        # 在固定工作区按语言执行
                        if code_language == "sql":
                            exe_output = execute_sql_safe(code_str, WORKSPACE_DIR, selected_sql_source)
                        elif sql_first_guard_output:
                            exe_output = sql_first_guard_output
                        elif code_language == "r":
                            exe_output = execute_r_code_safe(code_str, WORKSPACE_DIR)
                        elif code_language == "marketplace":
                            marketplace_context = {
                                "username": username,
                                "session_id": session_id,
                                "workspace_dir": WORKSPACE_DIR,
                                "generated_dir": GENERATED_DIR,
                                "objective": next(
                                    (
                                        str(message.get("content") or "")
                                        for message in reversed(messages)
                                        if str(message.get("role") or "") == "user"
                                    ),
                                    "",
                                ),
                                "active_sources": active_sources,
                                "installed_marketplace_items": _build_marketplace_catalog(username).get("installed", []),
                            }
                            exe_output = execute_marketplace_code_safe(code_str, WORKSPACE_DIR, marketplace_context)
                        else:
                            exe_output = execute_code_safe(code_str, WORKSPACE_DIR)
                        return before, exe_output

                    try:
                        for progress_kind, progress_value in run_with_progress(execute_current_block):
                            if progress_kind == "result":
                                before_state, exe_output = progress_value
                                break
                            progress_text = f"{execution_label} 仍在执行，已等待 {progress_value} 秒。"
                            history_recorder.log(stage=execution_stage, event="execution_progress",
                                                 status="running", message=progress_text,
                                                 details={"round": round_count, "elapsed_seconds": progress_value})
                            progress_block = "\n<Execute>\n" + progress_text + "\n</Execute>\n"
                            assistant_reply += progress_block
                            yield progress_block
                    except Exception as execution_error:
                        before_state = {}
                        exe_output = f"[Error]: 工具执行失败（{type(execution_error).__name__}）"
                    if code_language == "sql" and str(exe_output or "").startswith("[SQL OK]"):
                        sql_materialized_this_run = True
                    # Executors encode nonzero exits, timeouts and tool failures with these
                    # leading markers. Exception names printed by successful code are diagnostics.
                    execution_failed = bool(re.match(
                        r"\[(?:SQL Error|R Error|R Timeout|Marketplace Error|Timeout|SQL-first Guard|Error)\]",
                        str(exe_output or "").lstrip(), re.IGNORECASE,
                    ))
                    error_info: Dict[str, Any] = {"has_error": execution_failed}

                    # ========== 自动检测并记录错误到雨途斩棘录 ==========
                    try:
                        if execution_failed:
                            error_info = {
                                **detect_and_record_error(exe_output, code_str, WORKSPACE_DIR, session_id),
                                "has_error": True,
                            }
                            print(f"[雨途斩棘录] 检测到错误: {error_info.get('error_type')}")
                            if error_info.get("recorded"):
                                print(f"[雨途斩棘录] 已记录为待验证")
                            elif error_info.get("similar_found"):
                                print(f"[雨途斩棘录] 已存在完全一致错误，跳过重复记录")
                        else:
                            # 代码成功运行后，把同一 session 最近一条待验证错误升级为已验证
                            _promote_pending_error_after_success(session_id, code_str, exe_output)
                    except Exception as e:
                        print(f"[雨途斩棘录] 错误检测失败: {e}")
                    # ========== 错误检测结束 ==========

                    # 执行后快照，过滤运行时噪声文件
                    after_state = _collect_workspace_file_state(WORKSPACE_DIR)
                    # 计算新增与修改
                    added_paths = [p for p in after_state.keys() if p not in before_state]
                    modified_paths = [
                        p
                        for p in after_state.keys()
                        if p in before_state and after_state[p] != before_state[p]
                    ]

                    # 将新增和修改的文件移动到 generated 文件夹
                    artifact_paths = []
                    for p in added_paths:
                        try:
                            # 如果文件不在 generated 文件夹中，移动它
                            if not str(p).startswith(GENERATED_DIR):
                                dest_path = Path(GENERATED_DIR) / p.name
                                dest_path = uniquify_path(dest_path)
                                shutil.copy2(str(p), str(dest_path))
                                artifact_paths.append(dest_path.resolve())
                            else:
                                artifact_paths.append(p)
                        except Exception as e:
                            print(f"Error moving file {p}: {e}")
                            artifact_paths.append(p)

                    # generated 内修改产物保留真实路径；外部文件仍复制到 generated。
                    for p in modified_paths:
                        try:
                            if Path(p).resolve().is_relative_to(Path(GENERATED_DIR).resolve()):
                                artifact_paths.append(Path(p).resolve())
                                continue
                            dest_name = f"{Path(p).stem}_modified{Path(p).suffix}"
                            dest_path = Path(GENERATED_DIR) / dest_name
                            dest_path = uniquify_path(dest_path)
                            shutil.copy2(p, dest_path)
                            artifact_paths.append(dest_path.resolve())
                        except Exception as e:
                            print(f"Error copying modified file {p}: {e}")

                    # 旧：Execute 内部放控制台输出；新：追加 <File> 段落给前端渲染卡片
                    exe_str = f"\n<Execute>\n```\n{exe_output}\n```\n</Execute>\n"
                    file_block = ""
                    if artifact_paths:
                        lines = ["<File>"]
                        for p in artifact_paths:
                            try:
                                rel = (
                                    Path(p)
                                    .relative_to(Path(WORKSPACE_DIR).resolve())
                                    .as_posix()
                                )
                            except Exception:
                                rel = Path(p).name
                            # 在相对路径前加上 username/session_id 前缀
                            url = build_download_url(f"{username}/{session_id}/{rel}")
                            name = Path(p).name
                            lines.append(f"- [{name}]({url})")
                            if Path(p).suffix.lower() in [
                                ".png",
                                ".jpg",
                                ".jpeg",
                                ".gif",
                                ".webp",
                                ".svg",
                            ]:
                                lines.append(f"![{name}]({url})")
                        lines.append("</File>")
                        file_block = "\n" + "\n".join(lines) + "\n"
                    full_execution_block = exe_str + file_block
                    history_recorder.log(
                        stage=execution_stage,
                        event=f"{execution_stage}_execution_completed",
                        status="warning" if error_info.get("has_error") else "running",
                        message=(
                            f"{execution_label} execution finished with detected error: {error_info.get('error_type', 'unknown')}"
                            if error_info.get("has_error")
                            else f"{execution_label} execution finished for round {round_count} block {block_index}/{total_executable_blocks}"
                        ),
                        details={
                            "round": round_count,
                            "language": code_language,
                            "duration_ms": int((time_module.time() - execution_started_ts) * 1000),
                            "output_chars": len(exe_output or ""),
                            "output_preview": _truncate_history_text(str(exe_output or ""), 900),
                            "has_error": bool(error_info.get("has_error")),
                            "error_type": str(error_info.get("error_type", "") or ""),
                            "artifact_count": len(artifact_paths),
                            "artifacts": [Path(path).name for path in artifact_paths[:20]],
                            "added_file_count": len(added_paths),
                            "modified_file_count": len(modified_paths),
                            "block_index": block_index,
                            "block_count": total_executable_blocks,
                        },
                    )
                    if task_runtime:
                        evidence = task_runtime.record_execution(
                            execution_task_id, round_count, block_index, code_language,
                            str(exe_output or ""), execution_failed, artifact_paths,
                        )
                        messages.append({"role": "user", "content":
                            "服务端执行证据：" + json.dumps({"id": evidence["id"], "task_id": execution_task_id,
                            "success": evidence["success"], "artifacts": evidence["artifacts"]}, ensure_ascii=False)})
                        history_recorder.log(stage="tasks", event="task_execution_evidence", status="running",
                            message="执行结果已绑定任务，等待逐项验收", details={"task_id": execution_task_id,
                            "evidence_id": evidence["id"], "round": round_count, "block_index": block_index})
                    assistant_reply += full_execution_block
                    yield full_execution_block
                    messages.append(
                        {
                            "role": "execute",
                            "content": trim_text_for_budget(
                                str(exe_output or ""),
                                max_chars=14000,
                                tail_marker="\n...(execute 输出已截断)",
                            ),
                        }
                    )
                    # 刷新工作区快照（路径集合）
                    current_files = set(
                        [
                            os.path.join(WORKSPACE_DIR, f)
                            for f in os.listdir(WORKSPACE_DIR)
                            if os.path.isfile(os.path.join(WORKSPACE_DIR, f))
                        ]
                    )
                    new_files = list(current_files - initial_workspace)
                    if new_files:
                        workspace.extend(new_files)
                        initial_workspace.update(new_files)

                if saw_final_answer_this_round:
                    if task_runtime:
                        accepted, answer = task_runtime.final_answer(cur_res)
                        if accepted:
                            assistant_reply += answer
                            yield answer
                        else:
                            messages.append({"role": "user", "content": answer})
                        finished = accepted
                    else:
                        finished = True

                continue

        if saw_final_answer_this_round:
            if task_runtime:
                accepted, answer = task_runtime.final_answer(cur_res)
                if not accepted:
                    messages.append({"role": "user", "content": answer})
                    continue
                assistant_reply += answer
                yield answer
                if not task_runtime.all_completed():
                    history_final_status = "warning"
                    history_final_message = "任务尚有未验收要求，已交付明确的部分结果"
            if cur_res.strip():
                messages.append({"role": "assistant", "content": cur_res})
                history_recorder.log(
                    stage="answer",
                    event="final_answer_recorded",
                    status="running",
                    message=f"final answer captured in round {round_count}",
                    details={
                        "round": round_count,
                        "answer_chars": len(cur_res),
                    },
                )
            finished = True
            continue

        # 无代码时也要保留本轮输出，允许模型进入下一轮（例如先 Analyze 再 Code）
        if cur_res.strip():
            messages.append({"role": "assistant", "content": cur_res})
            history_recorder.log(
                stage="round",
                event="assistant_round_saved",
                status="running",
                message=f"assistant content retained for next round {round_count}",
                details={
                    "round": round_count,
                    "content_chars": len(cur_res),
                },
            )

    if not finished and round_count >= MAX_AGENT_ROUNDS:
        history_final_status = "warning"
        history_final_message = f"analysis stopped after reaching max rounds ({MAX_AGENT_ROUNDS})"
        history_recorder.log(
            stage="session",
            event="max_round_limit_reached",
            status="warning",
            message=history_final_message,
            details={"round_count": round_count},
        )
        limit_block = (
            "<Answer>\n"
            f"已达到最大分析轮次（{MAX_AGENT_ROUNDS}轮），为避免无限循环已自动停止。\n"
            "请提供更具体的下一步指令，或缩小分析范围后继续。\n"
            "</Answer>\n"
        )
        assistant_reply += limit_block
        yield limit_block

    # 兜底：若本轮缺少所需报告产物，则服务端自动导出，确保前端文件输出区可见。
    try:
        requested_report_types = [
            str(item).strip().lower()
            for item in (report_types or ["pdf"])
            if str(item).strip().lower() in {"md", "pdf", "docx", "pptx", "xlsx"}
        ]
        if not requested_report_types:
            requested_report_types = ["pdf"]

        has_final_answer = re.search(r"</answer>", assistant_reply, re.IGNORECASE) is not None
        if has_final_answer:
            generated_dir_path = Path(GENERATED_DIR)
            current_report_snapshot = _collect_generated_report_snapshot(generated_dir_path)
            produced_report_files = {
                ext: _produced_report_names(current_report_snapshot, preexisting_report_snapshot, ext)
                for ext in current_report_snapshot.keys()
            }

            report_history = [
                msg for msg in messages
                if isinstance(msg, dict) and str(msg.get("role", "")).lower() in {"user", "assistant", "execute"}
            ]
            if not report_history or str(report_history[-1].get("role", "")).lower() != "assistant":
                report_history.append({"role": "assistant", "content": assistant_reply})

            md_text = _extract_sections_from_messages(report_history, analysis_language=analysis_language)
            best_generated_report_md = _select_best_generated_report_markdown(
                generated_dir_path,
                preexisting_report_snapshot.get("md", {}),
                produced_pdf_names=produced_report_files.get("pdf", []),
            )
            if best_generated_report_md is not None:
                try:
                    generated_report_text = best_generated_report_md.read_text(encoding="utf-8", errors="replace").strip()
                    if generated_report_text:
                        md_text = generated_report_text
                except Exception:
                    pass
            if not md_text:
                md_text = (
                    "No structured report sections were extracted; fallback to final answer text."
                    if analysis_language == "en"
                    else "未提取到结构化报告段落，已回退使用最终回答文本。"
                )
                md_text += "\n\n" + (assistant_reply or "")

            if task_runtime:
                md_text = replace_task_coverage(md_text, task_runtime.coverage_markdown())
                if best_generated_report_md is not None:
                    task_runtime.write_report_coverage(best_generated_report_md, md_text)

            cover_note = _build_report_cover_note(report_history, analysis_language=analysis_language)

            generated_image_names = _collect_generated_image_names(GENERATED_DIR)
            if generated_image_names:
                md_text = _inject_images_into_report_text(md_text, generated_image_names, generated_dir=GENERATED_DIR)

            new_pdf_files = produced_report_files.get("pdf", [])
            if "pdf" in requested_report_types and new_pdf_files and md_text:
                new_pdf_paths = [
                    generated_dir_path / name
                    for name in new_pdf_files
                    if (generated_dir_path / name).exists()
                ]
                if new_pdf_paths:
                    latest_pdf_path = max(new_pdf_paths, key=lambda path: path.stat().st_mtime)
                    if _enhance_pdf_report_in_place(latest_pdf_path, md_text, cover_note=cover_note):
                        if task_runtime:
                            task_runtime.refresh_report_artifact(latest_pdf_path)
                        history_recorder.log(
                            stage="report",
                            event="report_pdf_enhanced_in_place",
                            status="running",
                            message="existing pdf report regenerated from final markdown report",
                            details={
                                "pdf_name": latest_pdf_path.name,
                                "source_md": best_generated_report_md.name if best_generated_report_md else "message_extracted_report",
                                "image_count": len(generated_image_names),
                            },
                        )

            missing_types = [
                ext for ext in requested_report_types
                if not produced_report_files.get(ext)
            ]

            if missing_types:
                history_recorder.log(
                    stage="report",
                    event="report_fallback_started",
                    status="running",
                    message="report fallback started to ensure requested artifacts exist",
                    details={
                        "missing_types": missing_types,
                        "requested_report_types": requested_report_types,
                    },
                )

                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                base_name = f"{_build_report_base_name(report_history, md_text, analysis_language=analysis_language)}_{ts}"
                auto_generated_paths: List[Path] = []

                md_path = _save_md(md_text, base_name, GENERATED_DIR)
                if md_path:
                    auto_generated_paths.append(md_path)

                if "pdf" in missing_types:
                    try:
                        pdf_path = _save_pdf(md_text, base_name, GENERATED_DIR, cover_note=cover_note)
                        if pdf_path:
                            auto_generated_paths.append(pdf_path)
                    except Exception as pdf_error:
                        print(f"Auto report fallback pdf generation failed: {pdf_error}")
                if "docx" in missing_types:
                    try:
                        docx_path = _save_docx(md_text, base_name, GENERATED_DIR)
                        if docx_path:
                            auto_generated_paths.append(docx_path)
                    except Exception as docx_error:
                        print(f"Auto report fallback docx generation failed: {docx_error}")
                if "pptx" in missing_types:
                    try:
                        pptx_path = _save_pptx(md_text, base_name, GENERATED_DIR)
                        if pptx_path:
                            auto_generated_paths.append(pptx_path)
                    except Exception as pptx_error:
                        print(f"Auto report fallback pptx generation failed: {pptx_error}")
                if "xlsx" in missing_types:
                    try:
                        xlsx_path = _save_xlsx(md_text, base_name, GENERATED_DIR)
                        if xlsx_path:
                            auto_generated_paths.append(xlsx_path)
                    except Exception as xlsx_error:
                        print(f"Auto report fallback xlsx generation failed: {xlsx_error}")

                if auto_generated_paths:
                    lines = ["<File>"]
                    for artifact in auto_generated_paths:
                        name = Path(artifact).name
                        url = build_download_url(f"{username}/{session_id}/generated/{name}")
                        lines.append(f"- [{name}]({url})")
                    lines.append("</File>")
                    auto_file_block = "\n" + "\n".join(lines) + "\n"
                    assistant_reply += auto_file_block
                    yield auto_file_block
                    history_recorder.log(
                        stage="report",
                        event="report_fallback_completed",
                        status="running",
                        message="report fallback generated missing artifacts",
                        details={
                            "generated_files": [Path(item).name for item in auto_generated_paths],
                            "missing_types": missing_types,
                        },
                    )
    except Exception as auto_report_error:
        history_final_status = "warning" if history_final_status == "completed" else history_final_status
        history_final_message = f"auto report fallback failed: {auto_report_error}"
        history_recorder.log(
            stage="report",
            event="report_fallback_failed",
            status="warning",
            message=history_final_message,
            details={},
        )
        print(f"Auto report fallback failed: {auto_report_error}")

    final_has_answer = re.search(r"</answer>", assistant_reply, re.IGNORECASE) is not None
    if not final_has_answer and not waiting_for_task_selection:
        fallback_reason = history_final_message or "analysis finished without a complete </Answer> block"
        fallback_answer_block = _build_missing_conclusion_answer(fallback_reason, analysis_language)
        if task_runtime:
            _, fallback_answer_block = task_runtime.final_answer(fallback_answer_block, allow_retry=False)
        assistant_reply += fallback_answer_block
        yield fallback_answer_block
        final_has_answer = True
        if history_final_status == "completed":
            history_final_status = "warning"
            history_final_message = "analysis finished without a complete </Answer> block; fallback conclusion emitted"

    # 若模型尾部连续空响应，但服务端已补齐结论且所需报告均已落盘，则视为成功交付。
    if (
        history_final_status == "warning"
        and final_has_answer
        and "empty llm rounds" in (history_final_message or "")
    ):
        delivered_report_types: set[str] = set()
        generated_dir_path = Path(GENERATED_DIR)
        if generated_dir_path.exists():
            for current_file in generated_dir_path.iterdir():
                if not current_file.is_file():
                    continue
                ext = current_file.suffix.lower().lstrip(".")
                if ext in {"md", "pdf", "docx", "pptx", "xlsx"}:
                    delivered_report_types.add(ext)
        requested_set = {
            str(item).strip().lower()
            for item in (requested_report_types or [])
            if str(item).strip().lower() in {"md", "pdf", "docx", "pptx", "xlsx"}
        }
        if requested_set and requested_set.issubset(delivered_report_types):
            history_final_status = "completed"
            history_final_message = "analysis session finished after fallback completed requested artifacts"
            history_recorder.log(
                stage="session",
                event="session_promoted_after_fallback_delivery",
                status="running",
                message=history_final_message,
                details={
                    "requested_report_types": sorted(requested_set),
                    "delivered_report_types": sorted(delivered_report_types),
                },
            )

    if task_runtime and not waiting_for_task_selection:
        if not task_runtime.all_completed():
            history_final_status = "warning" if history_final_status == "completed" else history_final_status
            history_final_message = "部分任务尚未通过验收；报告存在不代表全部任务完成"
        if task_runtime_ref is not None:
            task_runtime_ref["finished"] = True
        task_runtime.finish()
    history_recorder.finalize(
        status=history_final_status,
        message=history_final_message,
        details={
            "round_count": round_count,
            "assistant_reply_chars": len(assistant_reply),
            "has_final_answer": final_has_answer,
            "workspace_dir": WORKSPACE_DIR,
            "generated_dir": GENERATED_DIR,
        },
    )

    # 数据源记忆：任务成功结束的那一刻，自动把本轮对齐过的业务口径沉淀并绑定到数据源，
    # 下次同账号在同一数据源提问时于 plan 阶段自动加载（零配置）。
    if (
        DATASOURCE_MEMORY_STORE is not None
        and active_sources
        and final_has_answer
        and history_final_status == "completed"
    ):
        try:
            harvested_rules = DATASOURCE_MEMORY_STORE.harvest_from_session(
                username,
                active_sources,
                "\n".join((*business_memory_user_snapshot, assistant_reply or "")),
                origin_session=str(session_id or ""),
            )
            if harvested_rules:
                history_recorder.log(
                    stage="session",
                    event="datasource_memory_deposited",
                    status="info",
                    message=f"已沉淀 {len(harvested_rules)} 条业务口径到数据源记忆",
                    details={
                        "rule_count": len(harvested_rules),
                        "terms": [str(rule.get("term", "")) for rule in harvested_rules][:20],
                        "source_ids": sorted({str(rule.get("source_id", "")) for rule in harvested_rules}),
                    },
                )
        except Exception as _dsm_harvest_error:
            print(f"[datasource-memory] harvest skipped: {_dsm_harvest_error}")

    os.chdir(original_cwd)


@app.post("/chat/completions")
async def chat(request: Request, body: dict = Body(...)):
    conversation_mode = body.get("conversation_mode", "analysis")
    if conversation_mode not in ("analysis", "chat"):
        raise HTTPException(status_code=422, detail="会话模式无效，请选择只是聊天或执行分析。")
    if conversation_mode == "chat":
        from plain_chat import plain_chat_response
        chat_body = {**body, "username": canonicalize_username(body.get("username")) if isinstance(body.get("username"), str) else ""}
        return await plain_chat_response(
            chat_body, get_current_user_from_token(request), _get_user_config_dir,
            normalize_model_provider_config, _resolve_saved_model_provider,
        )
    task_plan = body.get("task_plan")
    if task_plan is not None and (not isinstance(task_plan, dict) or parse_task_tree(json.dumps(task_plan, ensure_ascii=False)) is None):
        raise HTTPException(status_code=422, detail="任务计划或验收条件无效。")
    messages = body.get("messages", [])
    workspace = body.get("workspace", [])
    session_id = body.get("session_id", "default")
    username = body.get("username", "default")
    knowledge_username = resolve_knowledge_identity(
        get_current_user_from_token(request),
        canonicalize_username(username) if isinstance(username, str) else "",
    )
    if task_plan is not None and not knowledge_username:
        raise HTTPException(status_code=403, detail="任务计划必须属于当前登录账户。")
    if get_current_user_from_token(request) and not knowledge_username:
        raise HTTPException(status_code=403, detail="分析账户必须与当前登录账户一致。")
    strategy = body.get("strategy", "聚焦诉求")
    temperature = body.get("temperature", None)  # Optional: user can override temperature
    analysis_mode = body.get("analysis_mode", "full_agent")
    analysis_language = normalize_analysis_language(body.get("analysis_language", "zh-CN"))
    report_types = body.get("report_types", ["pdf"])
    model_provider = body.get("model_provider")
    selected_database_sources = body.get("selected_database_sources", [])
    if not isinstance(selected_database_sources, list):
        raise HTTPException(422, detail="数据源选择必须为列表。")
    source_selection_explicit = bool(body.get("source_selection_explicit", False))
    model_name = MODEL_PATH
    if isinstance(model_provider, dict):
        model_name = (model_provider.get("model") or MODEL_PATH)

    # 动态构建 workspace 目录，确保能正确识别当前 session 的文件
    actual_workspace_dir = get_session_workspace(session_id, username)

    task_runtime_ref = {}

    def generate_content():
        for delta_content in bot_stream(
            messages,
            workspace,
            session_id,
            username,
            strategy,
            temperature,
            analysis_mode,
            report_types,
            model_provider,
            analysis_language,
            selected_database_sources,
            source_selection_explicit,
            knowledge_username=knowledge_username,
            task_plan=task_plan,
            task_runtime_ref=task_runtime_ref,
        ):
            # print(delta_content)
            chunk = {
                "id": "chatcmpl-stream",
                "object": "chat.completion.chunk",  # 标识为流式块
                "created": 1677652288,
                "model": model_name,
                "choices": [
                    {
                        "index": 0,
                        # 3. 使用 delta 字段而非 message 字段
                        "delta": {
                            "content": delta_content  # 直接填入原始内容，不要调用 fix_tags
                        },
                        "finish_reason": None,  # 传输中为 None
                    }
                ],
            }

            yield json.dumps(chunk) + "\n"
            # 5. 循环结束后，发送一个结束标记 (Optional, 但推荐)
        end_chunk = {
            "id": "chatcmpl-stream",
            "object": "chat.completion.chunk",
            "created": 1677652288,
            "model": model_name,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]
        }
        yield json.dumps(end_chunk) + "\n"

    def generate():
        try:
            yield from generate_content()
        finally:
            runtime = task_runtime_ref.get("runtime")
            if runtime and not task_runtime_ref.get("finished"):
                try:
                    runtime.cancel("分析连接已结束，未验收任务保留供恢复")
                except (ValueError, OSError):
                    logging.getLogger(__name__).exception("Task cancellation could not be recorded")

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# -------- Export Report (PDF + MD) --------
from datetime import datetime

REPORT_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
REPORT_IMAGE_TOKEN_STOPWORDS = {
    "chart",
    "charts",
    "plot",
    "img",
    "image",
    "figure",
    "analysis",
    "report",
    "auto",
    "final",
    "v1",
    "v2",
    "v3",
    "top",
    "now",
}
REPORT_IMAGE_KEYWORD_ALIASES: Dict[str, List[str]] = {
    "vehicle": ["vehicles", "车辆", "车", "运输工具"],
    "vehicles": ["vehicle", "车辆", "车", "运输工具"],
    "area": ["areas", "区域", "地区", "口岸"],
    "areas": ["area", "区域", "地区", "口岸"],
    "hour": ["hourly", "小时", "时段", "时刻"],
    "hourly": ["hour", "小时", "时段", "时刻"],
    "daily": ["day", "trend", "每日", "日", "趋势"],
    "day": ["daily", "日期", "日", "天"],
    "trend": ["daily", "趋势", "变化"],
    "distribution": ["分布", "占比", "频次"],
    "heatmap": ["热力图", "热度", "矩阵"],
    "stacked": ["堆叠", "累计"],
    "top20": ["前20", "top20", "排名", "top"],
}


def _extract_image_filenames_from_file_sections(file_sections: List[str]) -> List[str]:
    image_names: List[str] = []
    seen = set()
    link_pattern = re.compile(r"\(([^)]+)\)")

    for section in file_sections:
        section_text = str(section or "")
        if not section_text.strip():
            continue
        for target in link_pattern.findall(section_text):
            normalized = str(target or "").strip().strip('"\'')
            if not normalized:
                continue
            normalized = normalized.split("?", 1)[0].split("#", 1)[0]
            candidate_name = os.path.basename(normalized)
            if not candidate_name:
                continue
            if Path(candidate_name).suffix.lower() not in REPORT_IMAGE_EXTENSIONS:
                continue
            dedup_key = candidate_name.lower()
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            image_names.append(candidate_name)

    return image_names


def _strip_chart_appendix_section(report_text: str) -> str:
    if not report_text:
        return ""
    appendix_pattern = re.compile(
        r"(?:\n|\A)\s*(?:#+\s*)?(?:附录|appendix)\s*[:：]\s*(?:分析图表|图表|charts?)\b[\s\S]*$",
        re.IGNORECASE,
    )
    return appendix_pattern.sub("", report_text).strip()


def _build_image_keywords(image_name: str) -> List[str]:
    stem = Path(image_name).stem.lower()
    raw_tokens = [
        token
        for token in re.split(r"[^a-z0-9\u4e00-\u9fff]+", stem)
        if token
    ]
    keyword_set = set()
    for token in raw_tokens:
        if token in REPORT_IMAGE_TOKEN_STOPWORDS:
            continue
        keyword_set.add(token)
        if token.endswith("s") and len(token) > 3:
            keyword_set.add(token[:-1])
        for alias in REPORT_IMAGE_KEYWORD_ALIASES.get(token, []):
            keyword_set.add(alias.lower())
    if not keyword_set and stem:
        keyword_set.add(stem)
    return sorted(keyword_set, key=len, reverse=True)


def _build_image_caption(image_name: str, figure_index: int) -> str:
    stem = Path(image_name).stem
    display = re.sub(r"[_\-]+", " ", stem).strip()
    display = re.sub(r"\s+", " ", display)
    if not display:
        display = f"分析图表{figure_index}"
    return f"图{figure_index}：{display}"


def _inject_images_into_report_text(report_text: str, image_names: List[str], generated_dir=None) -> str:
    if not report_text or not image_names:
        return report_text

    from report_image_references import referenced_images

    cleaned_text = report_text.strip()
    if not cleaned_text:
        return cleaned_text

    paragraphs = [chunk.strip() for chunk in re.split(r"\n{2,}", cleaned_text) if chunk.strip()]
    if not paragraphs:
        paragraphs = [cleaned_text]

    used_image_names = referenced_images(cleaned_text, image_names, generated_dir)
    image_blocks_by_paragraph: Dict[int, List[str]] = {}

    for figure_index, image_name in enumerate(image_names, start=1):
        normalized_image_name = str(image_name or "").strip()
        if not normalized_image_name:
            continue
        image_key = normalized_image_name.lower()
        if image_key in used_image_names:
            continue
        keywords = _build_image_keywords(normalized_image_name)
        best_paragraph_index = len(paragraphs) - 1
        best_score = 0

        for idx, paragraph in enumerate(paragraphs):
            paragraph_lower = paragraph.lower()
            score = 0
            for keyword in keywords:
                if len(keyword) < 2:
                    continue
                if keyword in paragraph_lower:
                    score += 2 if len(keyword) >= 4 else 1
            if score > best_score:
                best_score = score
                best_paragraph_index = idx

        caption = _build_image_caption(normalized_image_name, figure_index)
        figure_block = (
            "如下图所示：\n\n"
            f"![{caption}]({normalized_image_name})"
        )
        image_blocks_by_paragraph.setdefault(best_paragraph_index, []).append(figure_block)
        used_image_names.add(image_key)

    if not image_blocks_by_paragraph:
        return report_text

    merged_paragraphs: List[str] = []
    for idx, paragraph in enumerate(paragraphs):
        merged_paragraphs.append(paragraph)
        figure_blocks = image_blocks_by_paragraph.get(idx, [])
        if figure_blocks:
            merged_paragraphs.extend(figure_blocks)

    return "\n\n".join(merged_paragraphs).strip()


def _collect_generated_image_names(generated_dir: str) -> List[str]:
    dir_path = Path(generated_dir)
    if not dir_path.exists() or not dir_path.is_dir():
        return []

    image_files = [
        item
        for item in dir_path.iterdir()
        if item.is_file() and item.suffix.lower() in REPORT_IMAGE_EXTENSIONS
    ]
    image_files.sort(key=lambda item: item.stat().st_mtime)
    return [item.name for item in image_files]


def _report_goal_skip_patterns() -> list[str]:
    return [
        r"用户已选择以下数据源",
        r"用户选择了以下分析任务",
        r"用户已确认以下数据字典条目",
        r"风调雨顺\s*-\s*过程指导",
        r"分析完成，最终报告已生成",
        r"The user selected the following data sources",
        r"The user selected the following analysis tasks",
        r"The user confirmed the following data dictionary entries",
        r"上一轮模型返回了空响应",
        r"上一轮代码执行结果如下",
        r"模型连续返回空响应",
        r"避免继续空转",
        r"do not stop at empty output",
        r"empty response",
    ]


def _build_report_cover_note(messages: list[dict], analysis_language: str = "zh-CN") -> str:
    def _clean_cover_fragment(text: str, max_len: int = 220) -> str:
        fragment = str(text or "")
        instruction_match = re.search(r"#\s*Instruction\s*(.*?)(?:\n\s*#\s*Data\b|\Z)", fragment, re.IGNORECASE | re.DOTALL)
        if instruction_match:
            fragment = instruction_match.group(1)
        fragment = re.sub(r"<[^>]+>", " ", fragment)
        fragment = re.sub(r"[`*_#>\[\]()]", " ", fragment)
        fragment = re.sub(r"\s+", " ", fragment).strip(" ：:，,。\n\t")
        fragment = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", fragment)
        fragment = re.sub(r"\s+([，。！？；：）】》])", r"\1", fragment)
        fragment = re.sub(r"([（【《])\s+", r"\1", fragment)
        if len(fragment) > max_len:
            fragment = fragment[: max_len - 1].rstrip() + "…"
        return fragment

    def _sanitize_source_line(line: str) -> str:
        cleaned = _clean_cover_fragment(line, max_len=240)
        cleaned = re.sub(r"password\s*=\s*[^,，\s]+", "password=***", cleaned, flags=re.IGNORECASE)
        type_match = re.search(r"type=([^,，\s]+)", cleaned, re.IGNORECASE)
        host_match = re.search(r"host=([^,，\s]+)", cleaned, re.IGNORECASE)
        port_match = re.search(r"port=([^,，\s]+)", cleaned, re.IGNORECASE)
        db_match = re.search(r"database=([^,，\s]+)", cleaned, re.IGNORECASE)
        user_match = re.search(r"user=([^,，\s]+)", cleaned, re.IGNORECASE)
        if db_match:
            db_type = type_match.group(1) if type_match else "database"
            host = host_match.group(1) if host_match else "localhost"
            port = f":{port_match.group(1)}" if port_match else ""
            user = f"，用户{user_match.group(1)}" if user_match else ""
            return f"{db_match.group(1)}（{db_type}@{host}{port}{user}）"
        return cleaned

    latest_user_goal = ""
    selected_tasks: list[str] = []
    side_guidance_items: list[str] = []
    source_items: list[str] = []
    skip_patterns = _report_goal_skip_patterns()

    for message in messages or []:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", "") or "").strip().lower()
        content = str(message.get("content") or "")
        if role != "user" or not content.strip():
            continue

        task_match = re.search(r"用户选择了以下分析任务\s*[:：]\s*(.+)", content, re.IGNORECASE | re.DOTALL)
        if task_match:
            task_blob = task_match.group(1)
            task_blob = re.split(
                r"\n\s*(?:本轮已选择数据库数据源|用户已选择以下数据源|#\s*Data|请|Please)\b",
                task_blob,
                maxsplit=1,
            )[0]
            chunks = re.split(r"(?=\[\d+(?:\.\d+)*\])", task_blob)
            for chunk in chunks:
                item = _clean_cover_fragment(chunk, max_len=140)
                item = re.sub(r"^\d+(?:\.\d+)*\s*", "", item).strip()
                if item and item not in selected_tasks:
                    selected_tasks.append(item)

        guidance_match = re.search(r"【风调雨顺\s*-\s*过程指导/Side Task】\s*[:：]\s*(.+)", content, re.IGNORECASE | re.DOTALL)
        if guidance_match:
            guidance = re.split(r"\n\s*\n", guidance_match.group(1), maxsplit=1)[0]
            guidance = _clean_cover_fragment(guidance, max_len=160)
            if guidance and guidance not in side_guidance_items:
                side_guidance_items.append(guidance)

        source_section = ""
        source_match = re.search(r"本轮已选择数据库数据源\s*[:：]\s*(.+?)(?:\n\s*\n|\Z)", content, re.IGNORECASE | re.DOTALL)
        if source_match:
            source_section = source_match.group(1)
        elif re.search(r"用户已选择以下数据源", content, re.IGNORECASE):
            source_section = content
        if source_section:
            for raw_line in source_section.splitlines():
                raw_line = raw_line.strip(" -\t")
                if not raw_line:
                    continue
                if not ("database=" in raw_line.lower() or "type=" in raw_line.lower() or "数据源" in raw_line):
                    continue
                source_line = _sanitize_source_line(raw_line)
                if source_line and source_line not in source_items:
                    source_items.append(source_line)

    for message in reversed(messages or []):
        if not isinstance(message, dict):
            continue
        if str(message.get("role", "") or "").strip().lower() != "user":
            continue
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        if any(re.search(pattern, content, re.IGNORECASE) for pattern in skip_patterns):
            continue
        content = re.split(
            r"\n\s*(?:本轮已选择数据库数据源|用户已选择以下数据源|用户选择了以下分析任务|【风调雨顺\s*-\s*过程指导/Side Task】)\b",
            content,
            maxsplit=1,
        )[0]
        content = _clean_cover_fragment(content)
        if content in {"继续", "请继续", "好的", "确认", "开始", "执行", "继续分析", "按此执行"}:
            continue
        if content:
            latest_user_goal = content
            break

    source_summary = "、".join(source_items[:3]) if source_items else ("the selected data sources" if normalize_analysis_language(analysis_language) == "en" else "所选数据源")
    task_summary = "；".join(f"{idx}. {item}" for idx, item in enumerate(selected_tasks[:8], start=1))
    guidance_summary = "；".join(side_guidance_items[:3])

    if normalize_analysis_language(analysis_language) == "en":
        goal = latest_user_goal or "the analytical objective and requirements provided by the user"
        note = f"This report analyzes {source_summary} according to the user's objective: {goal}."
        if task_summary:
            note += f" After analysis started, the user selected these TaskTree tasks: {task_summary}."
        if guidance_summary:
            note += f" During the process, additional side-guidance requirements were added: {guidance_summary}."
        note += " The report follows."
        return note

    goal = _summarize_report_goal_text(latest_user_goal) or "分析目标和要求"
    indent = "　　"
    item_indent = f"{indent}{indent}"
    note_lines = [f"{indent}本报告围绕用户提出的{goal}，基于{source_summary}开展分析。"]
    if task_summary:
        note_lines.append(f"{indent}分析开始后，用户选择了 TaskTree 的以下任务：")
        display_tasks = selected_tasks[:8]
        for idx, item in enumerate(display_tasks, start=1):
            cleaned_item = _clean_cover_fragment(item, max_len=140)
            if cleaned_item:
                suffix = "。" if idx == len(display_tasks) else "；"
                note_lines.append(f"{item_indent}{idx}. {cleaned_item}{suffix}")
    else:
        note_lines.append(f"{indent}分析开始后，用户未在 TaskTree 中单独限定任务范围，报告按本轮主要分析目标组织。")
    if guidance_summary:
        note_lines.append(f"{indent}观雨分析过程中，用户增加了{guidance_summary}等分析需求。")
    note_lines.append(f"{indent}分析报告如下：")
    return "\n".join(note_lines)


def _extract_markdown_heading_title(md_text: str) -> str:
    match = re.search(r"^\s*#\s+(.+?)\s*$", str(md_text or ""), re.MULTILINE)
    if not match:
        return ""
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    title = re.sub(r"^[#*`\-\s]+|[#*`\-\s]+$", "", title)
    return title.strip()


def _strip_instruction_data_wrapper(text: str) -> str:
    content = str(text or "")
    if not content:
        return ""
    instruction_match = re.search(
        r"#\s*Instruction\s*(.*?)(?:\n\s*#\s*Data\b|$)",
        content,
        re.IGNORECASE | re.DOTALL,
    )
    if instruction_match:
        content = instruction_match.group(1)
    content = re.sub(r"^\s*#\s*Instruction\s*", "", content, flags=re.IGNORECASE)
    content = re.sub(r"\n\s*#\s*Data[\s\S]*$", "", content, flags=re.IGNORECASE)
    return content.strip()


def _summarize_report_goal_text(goal: str) -> str:
    normalized = _strip_instruction_data_wrapper(goal)
    normalized = re.sub(r"^(?:instruction|任务|需求)\s*", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^(?:请|请你|请帮我|帮我|麻烦|请协助)\s*", "", normalized)
    normalized = re.sub(r"^(?:分析|请分析|研究|评估|比较|对比)\s*", "", normalized)
    normalized = re.sub(r"(?:并)?(?:请给我|给我|并给我|输出|生成|形成|整理|给出).{0,12}(?:报告|分析|研判)$", "", normalized)
    normalized = re.sub(
        r"进口商品分布[、，,/和及]+(?:进口)?时间(?:分布|变化|趋势|特点)?",
        "进口商品及时间特点",
        normalized,
    )
    normalized = re.sub(
        r"商品分布[、，,/和及]+(?:进口|出口)?时间(?:分布|变化|趋势|特点)?",
        "商品及时间特点",
        normalized,
    )
    normalized = re.sub(r"分布[、，,/和及]+时间", "分布及时间特点", normalized)
    normalized = re.sub(r"\s+", "", normalized).strip("，。；：、 ")
    normalized = re.sub(r"并$", "", normalized).strip("，。；：、 ")
    return normalized


def _extract_latest_report_goal(messages: list[dict]) -> str:
    skip_patterns = _report_goal_skip_patterns()
    for message in reversed(messages or []):
        if not isinstance(message, dict):
            continue
        if str(message.get("role", "") or "").strip().lower() != "user":
            continue
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        if any(re.search(pattern, content, re.IGNORECASE) for pattern in skip_patterns):
            continue
        content = _strip_instruction_data_wrapper(content)
        content = re.sub(r"<[^>]+>", " ", content)
        content = re.sub(r"[`*_#>\[\]()]", " ", content)
        content = re.sub(r"\s+", " ", content).strip(" ：:，,。\n\t")
        content = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", content)
        if content and content not in {"继续", "请继续", "好的", "确认", "开始", "执行", "继续分析", "按此执行"}:
            return content
    return ""


def _derive_report_title(messages: list[dict], report_text: str = "", analysis_language: str = "zh-CN") -> str:
    markdown_title = _extract_markdown_heading_title(report_text)
    if markdown_title and not _looks_like_generated_report_slug(markdown_title) and markdown_title.lower() not in {"analysis report", "auto report"}:
        return markdown_title

    latest_goal = _extract_latest_report_goal(messages)
    if normalize_analysis_language(analysis_language) == "en":
        if latest_goal:
            primary = re.split(r"[.!?]", latest_goal, maxsplit=1)[0].strip()
            primary = re.sub(r"^(?:please\s+)?(?:help\s+me\s+)?(?:analyze|review|assess|compare)\s+", "", primary, flags=re.IGNORECASE)
            primary = primary.strip(" ,;:-")
            if primary:
                if len(primary) > 60:
                    primary = primary[:60].rstrip(" ,;:-")
                return primary if re.search(r"report$", primary, re.IGNORECASE) else f"{primary} Report"
        return "Analysis Report"

    primary = re.split(r"[。！？!?]", latest_goal, maxsplit=1)[0].strip() if latest_goal else ""
    primary = _summarize_report_goal_text(primary)
    if primary:
        if len(primary) > 30:
            primary = primary[:30].rstrip("，。；：、 ")
        if primary.endswith(("报告", "分析报告", "研判报告", "对比报告")):
            return primary
        if primary.endswith("分析"):
            return f"{primary}报告"
        if re.search(r"分析|对比|比较|差异|特征|风险|走私|规律|画像|研判", primary):
            return f"{primary}报告"
        return f"{primary}分析报告"
    return "分析报告"


def _looks_like_generated_report_slug(title: str) -> bool:
    candidate = re.sub(r"\s+", "", str(title or "")).strip("_-")
    if not candidate:
        return False
    lowered = candidate.lower()
    if lowered in {"report", "analysisreport", "analysis_report", "auto_report", "comparison_report"}:
        return True
    if lowered.startswith(("report_", "auto_report", "analysis_report", "comparison_report")):
        return True
    return bool(
        re.fullmatch(r"[a-z0-9_-]+", candidate)
        and any(token in lowered for token in ("report", "analysis", "import", "export", "compare", "risk"))
    )


def _build_report_base_name(messages: list[dict], report_text: str = "", analysis_language: str = "zh-CN") -> str:
    title = _derive_report_title(messages, report_text=report_text, analysis_language=analysis_language)
    fallback = "Analysis_Report" if normalize_analysis_language(analysis_language) == "en" else "分析报告"
    return _safe_report_filename_stem(str(title or ""), fallback)


def _format_report_generation_date() -> str:
    now = datetime.now()
    return f"{now.year}年{now.month}月{now.day}日"


def _normalize_final_report_markdown(report_text: str, messages: list[dict], analysis_language: str = "zh-CN") -> str:
    lines = [line.rstrip() for line in str(report_text or "").splitlines()]
    footer_patterns = [
        r"^\*{0,2}\s*报告生成时间[:：].*$",
        r"^\*{0,2}\s*分析工具[:：].*$",
        r"^\*{0,2}\s*海关分析系统[:：].*$",
        r"^\*{0,2}\s*观雨\s*听风\s*知天下\s*\*{0,2}$",
    ]
    cleaned_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if any(re.match(pattern, stripped, re.IGNORECASE) for pattern in footer_patterns):
            continue
        cleaned_lines.append(line)

    while cleaned_lines and not cleaned_lines[-1].strip():
        cleaned_lines.pop()
    while cleaned_lines and re.fullmatch(r"[-*_]{3,}", cleaned_lines[-1].strip()):
        cleaned_lines.pop()
        while cleaned_lines and not cleaned_lines[-1].strip():
            cleaned_lines.pop()

    normalized_text = "\n".join(cleaned_lines).strip()
    title = _derive_report_title(messages, report_text=normalized_text, analysis_language=analysis_language)
    first_nonempty_index = next((idx for idx, line in enumerate(cleaned_lines) if line.strip()), None)

    if first_nonempty_index is None:
        cleaned_lines = [f"# {title}"]
    else:
        heading_match = re.match(r"^\s*#\s+(.+?)\s*$", cleaned_lines[first_nonempty_index])
        if heading_match:
            existing_title = heading_match.group(1).strip()
            if _looks_like_generated_report_slug(existing_title):
                cleaned_lines[first_nonempty_index] = f"# {title}"
        else:
            cleaned_lines[first_nonempty_index:first_nonempty_index] = [f"# {title}", ""]

    while cleaned_lines and not cleaned_lines[-1].strip():
        cleaned_lines.pop()
    cleaned_lines.extend([
        "",
        "**观雨 听风 知天下**",
        f"**报告生成时间：{_format_report_generation_date()}**",
    ])
    return "\n".join(cleaned_lines).strip()


def _enhance_pdf_report_in_place(target_pdf_path: Path, md_text: str, cover_note: Optional[str] = None) -> bool:
    if not md_text or not target_pdf_path:
        return False
    target_pdf_path = Path(target_pdf_path)
    if not target_pdf_path.parent.exists():
        return False

    temp_pdf = None
    try:
        descriptor, temp_name = tempfile.mkstemp(prefix=".report-enhance-", suffix=".pdf", dir=target_pdf_path.parent)
        os.close(descriptor)
        temp_pdf = Path(temp_name)
        success = generate_pdf_module(md_text, str(temp_pdf), title=None, cover_note=cover_note)
        if not success or not temp_pdf.exists() or temp_pdf.stat().st_size <= 0:
            return False
        temp_pdf.replace(target_pdf_path)
        return True
    except Exception:
        logging.getLogger(__name__).warning("Report PDF enhancement failed; retaining original", exc_info=True)
        return False
    finally:
        try:
            if temp_pdf is not None and temp_pdf.exists():
                temp_pdf.unlink()
        except Exception:
            pass


def _report_file_fingerprint(path: Path) -> str:
    try:
        stat = path.stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}"
    except Exception:
        return ""


def _collect_generated_report_snapshot(generated_dir_path: Path) -> Dict[str, Dict[str, str]]:
    snapshot: Dict[str, Dict[str, str]] = {
        "md": {},
        "pdf": {},
        "docx": {},
        "pptx": {},
    }
    if not generated_dir_path.exists():
        return snapshot

    for current_file in generated_dir_path.iterdir():
        if not current_file.is_file():
            continue
        ext = current_file.suffix.lower().lstrip(".")
        if ext not in snapshot:
            continue
        snapshot[ext][current_file.name] = _report_file_fingerprint(current_file)
    return snapshot


def _produced_report_names(
    current_snapshot: Dict[str, Dict[str, str]],
    preexisting_snapshot: Dict[str, Dict[str, str]],
    ext: str,
) -> List[str]:
    return sorted(
        name
        for name, fingerprint in current_snapshot.get(ext, {}).items()
        if preexisting_snapshot.get(ext, {}).get(name) != fingerprint
    )


def _select_best_generated_report_markdown(
    generated_dir_path: Path,
    preexisting_md_snapshot: Dict[str, str],
    *, produced_pdf_names: Optional[List[str]] = None,
) -> Optional[Path]:
    if not generated_dir_path.exists():
        return None

    md_candidates = [
        path
        for path in generated_dir_path.glob("*.md")
        if path.is_file() and not path.is_symlink()
        and preexisting_md_snapshot.get(path.name) != _report_file_fingerprint(path)
    ]
    if not md_candidates:
        return None

    pdf_candidates = [generated_dir_path / name for name in (produced_pdf_names or [])
                      if Path(name).name == name and Path(name).suffix.lower() == ".pdf"
                      and (generated_dir_path / name).is_file()
                      and not (generated_dir_path / name).is_symlink()]
    if pdf_candidates:
        latest_pdf = max(pdf_candidates, key=lambda path: path.stat().st_mtime)
        paired_md = next((path for path in md_candidates if path.stem == latest_pdf.stem), None)
        if paired_md is not None:
            return paired_md

    def candidate_score(path: Path) -> tuple[int, float]:
        name = path.name.lower()
        priority = 0
        if name.startswith("auto_report_"):
            priority -= 20
        if name.startswith("database_context_"):
            priority -= 40
        if "data_exploration_skill" in name:
            priority -= 30
        if "report" in name:
            priority += 20
        return (priority, path.stat().st_mtime)

    return max(md_candidates, key=candidate_score)


def _extract_sections_from_messages(messages: list[dict], analysis_language: str = "zh-CN") -> str:
    """从历史消息中抽取报告内容。
    
    优先使用 <Answer> 标签中的内容作为报告主体。
    同时从 <Analyze> 标签中提取分析过程的实质内容作为补充。
    从 <Execute> 标签中提取执行结果中的关键数据。
    最终组装成一份完整的、有实质内容的分析报告。
    """
    if not isinstance(messages, list):
        return ""
    import re as _re

    tag_pattern = _re.compile(
        r"<\s*(Analyze|Understand|Code|Execute|File|Answer|TaskTree|DataDictionary)\s*>([\s\S]*?)<\s*/\s*(Analyze|Understand|Code|Execute|File|Answer|TaskTree|DataDictionary)\s*>",
        _re.IGNORECASE,
    )

    # 收集所有助手消息内容
    all_content = ""
    for idx, m in enumerate(messages, start=1):
        role = (m or {}).get("role")
        if role not in ("assistant", "ai"):
            continue
        all_content += str((m or {}).get("content") or "") + "\n"

    # 分类提取各类标签内容
    answer_sections = []
    fallback_answer_sections = []
    analyze_sections = []
    execute_data = []
    file_sections = []

    fallback_report_patterns = [
        r"^\*?\*?\s*分析完成，最终报告已生成。?\s*\*?\*?$",
        r"^\*?\*?\s*最终报告已生成。?\s*\*?\*?$",
        r"本次分析未能自然产出完整结论",
        r"当前结论由服务端兜底生成",
        r"无法按原要求完整完成的原因",
        r"当前可得结论",
        r"analysis did not complete with a valid final conclusion",
        r"fallback conclusion block",
        r"Current conclusion:",
        r"analysis session finished",
    ]

    def _contains_fallback_report_text(text: str) -> bool:
        snippet = str(text or "").strip()
        if not snippet:
            return False
        return any(_re.search(pattern, snippet, _re.IGNORECASE) for pattern in fallback_report_patterns)

    def _sanitize_report_text(text: str) -> str:
        raw_text = str(text or "").strip()
        if not raw_text:
            return ""
        kept_lines: list[str] = []
        for line in raw_text.splitlines():
            normalized = line.strip()
            if not normalized:
                if kept_lines and kept_lines[-1] != "":
                    kept_lines.append("")
                continue
            if any(_re.search(pattern, normalized, _re.IGNORECASE) for pattern in fallback_report_patterns):
                continue
            kept_lines.append(normalized)
        sanitized = "\n".join(kept_lines)
        sanitized = _re.sub(r"\n{3,}", "\n\n", sanitized)
        return sanitized.strip()

    for match in tag_pattern.finditer(all_content):
        open_tag, seg, close_tag = match.groups()
        if str(open_tag).lower() != str(close_tag).lower():
            continue
        tag = str(open_tag).strip().lower()
        seg = seg.strip()
        if not seg:
            continue
        if tag == "answer":
            cleaned_answer = _sanitize_report_text(seg)
            if _contains_fallback_report_text(seg):
                fallback_answer_sections.append(cleaned_answer or seg)
                continue
            if cleaned_answer:
                answer_sections.append(cleaned_answer)
        elif tag == "analyze":
            # 去掉预测推理和短代码测试部分，只保留正式分析内容
            clean_seg = _re.sub(r"#\s*(预测推理|短代码测试与结果)\s*\n[\s\S]*?(?=\n#\s*正式分析|$)", "", seg, flags=_re.DOTALL).strip()
            clean_seg = _sanitize_report_text(clean_seg)
            if clean_seg and len(clean_seg) > 50:  # 只保留有实质内容的分析
                analyze_sections.append(clean_seg)
        elif tag == "execute":
            # 提取执行结果中的有用数据（排除纯错误信息）
            if seg and "Traceback" not in seg and "Error" not in seg and len(seg) > 20:
                # 截断过长的执行输出
                if len(seg) > 2000:
                    seg = seg[:2000] + "\n...(输出已截断)"
                execute_data.append(seg)
        elif tag == "file":
            file_sections.append(_sanitize_report_text(seg) or seg)

    # 去重：避免多轮重复内容在自动报告中反复出现
    def _dedup_sections(sections: list[str]) -> list[str]:
        seen = set()
        deduped: list[str] = []
        for section in sections:
            normalized = _re.sub(r"\s+", " ", section).strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(section.strip())
        return deduped

    answer_sections = _dedup_sections(answer_sections)
    analyze_sections = _dedup_sections(analyze_sections)
    execute_data = _dedup_sections(execute_data)
    file_sections = _dedup_sections(file_sections)

    confirmation_event_patterns = [
        r"用户已确认以下数据字典条目",
        r"The user confirmed the following data dictionary entries",
    ]
    has_real_data_dictionary_confirmation = False
    for message in messages:
        role = str((message or {}).get("role", "") or "").strip().lower()
        if role != "user":
            continue
        content = str((message or {}).get("content") or "")
        if any(_re.search(pattern, content, _re.IGNORECASE) for pattern in confirmation_event_patterns):
            has_real_data_dictionary_confirmation = True
            break

    def _strip_unconfirmed_dictionary_claims(text: str) -> str:
        if not text:
            return text
        claim_patterns = [
            r"(?:用户|user).{0,16}(?:已确认|confirmed).{0,24}(?:数据字典|data dictionary)",
            r"(?:数据字典|data dictionary).{0,20}(?:已确认|确认完成|confirmed)",
            r"(?:语义|semantic).{0,20}(?:已确认|确认完成|confirmed)",
            r"confirmed\s+semantics",
        ]
        sentences = _re.findall(r"[^。！？!?\n]+[。！？!?]?", text)
        if not sentences:
            sentences = [line for line in text.splitlines() if line.strip()]

        kept: list[str] = []
        for sentence in sentences:
            snippet = sentence.strip()
            if not snippet:
                continue
            if any(_re.search(pattern, snippet, _re.IGNORECASE) for pattern in claim_patterns):
                continue
            kept.append(snippet)
        return "\n".join(kept).strip()

    def _looks_like_structured_report(text: str) -> bool:
        if not text:
            return False
        return bool(
            _re.search(r"(^|\n)#{1,3}\s+", text)
            or _re.search(r"(^|\n)(?:一、|二、|三、|四、|五、|1\.|2\.|3\.)", text)
        )

    def _split_report_paragraphs(text: str) -> list[str]:
        if not text:
            return []
        paragraphs = []
        for chunk in _re.split(r"\n\s*\n+", text):
            normalized = chunk.strip()
            if not normalized:
                continue
            normalized = _re.sub(r"\n{2,}", "\n", normalized)
            paragraphs.append(normalized)
        return paragraphs

    def _split_report_sentences(text: str) -> list[str]:
        if not text:
            return []
        sentences = _re.findall(r"[^。！？!?\n]+[。！？!?]?", text)
        cleaned: list[str] = []
        for sentence in sentences:
            normalized = str(sentence or "").strip()
            if not normalized:
                continue
            normalized = _re.sub(r"^(?:目标任务|问题定义|数据探查|核心结论|证据链与分析|处置建议)[:：]\s*", "", normalized)
            cleaned.append(normalized)
        return cleaned

    def _clean_report_item(text: str) -> str:
        if not text:
            return ""
        cleaned_lines: list[str] = []
        for raw_line in str(text or "").splitlines():
            normalized = raw_line.strip()
            if not normalized:
                continue
            previous = None
            while previous != normalized:
                previous = normalized
                normalized = _re.sub(r"^[•●▪▫·]\s*", "", normalized)
                normalized = _re.sub(r"^[-*]\s+", "", normalized)
                normalized = _re.sub(r"^\d+[.)、]\s*", "", normalized)
                normalized = _re.sub(r"^#{1,6}\s*", "", normalized)
            normalized = _re.sub(r"\*\*(.*?)\*\*", r"\1", normalized)
            normalized = _re.sub(r"(?<!\*)\*(?!\*)(.*?)(?<!\*)\*(?!\*)", r"\1", normalized)
            normalized = _re.sub(r"`([^`]*)`", r"\1", normalized)
            normalized = _re.sub(r"\s+", " ", normalized).strip()
            if normalized:
                cleaned_lines.append(normalized)
        return "\n".join(cleaned_lines).strip()

    def _build_structured_report_markdown(
        report_text: str,
        analysis_notes: list[str],
        execution_notes: list[str],
    ) -> str:
        cleaned_report = _sanitize_report_text(report_text)
        if not cleaned_report:
            cleaned_report = _sanitize_report_text("\n\n".join(analysis_notes))

        if _looks_like_structured_report(cleaned_report) and not _re.search(r"\[详细.*?(?:描述|分析|评估|建议)\.{0,3}\]", cleaned_report):
            return cleaned_report

        report_paragraphs = _split_report_paragraphs(cleaned_report)
        report_sentences = _split_report_sentences(cleaned_report)
        analysis_paragraphs: list[str] = []
        analysis_sentences: list[str] = []
        for note in analysis_notes:
            sanitized_note = _sanitize_report_text(note)
            analysis_paragraphs.extend(_split_report_paragraphs(sanitized_note))
            analysis_sentences.extend(_split_report_sentences(sanitized_note))
        execution_items: list[str] = []
        for note in execution_notes[:6]:
            compact = _re.sub(r"\s+", " ", _sanitize_report_text(note)).strip()
            if compact:
                execution_items.append(compact[:220] + ("..." if len(compact) > 220 else ""))

        suggestion_pattern = _re.compile(r"建议|下一步|后续|应当|应尽快|建议对|建议将|recommended|recommendation|next step|should", _re.IGNORECASE)
        risk_pattern = _re.compile(r"风险|异常|可疑|偏离|波动|疑点|违规|逃税|走私|高风险|锁定|重点企业|risk|anomal|deviation|suspicious", _re.IGNORECASE)
        object_pattern = _re.compile(r"企业|公司|对象|商品|型号|税号|编码|订单|报关单|集装箱|航次|customer|company|entity|object", _re.IGNORECASE)

        suggestions: list[str] = []
        findings: list[str] = []
        object_targets: list[str] = []
        for sentence in report_sentences:
            normalized = _clean_report_item(sentence)
            if not normalized:
                continue
            if suggestion_pattern.search(normalized):
                suggestions.append(normalized)
                continue
            if risk_pattern.search(normalized) or len(findings) < 4:
                findings.append(normalized)
            if object_pattern.search(normalized):
                object_targets.append(normalized)

        objective_items = [_clean_report_item(item) for item in (analysis_sentences[:2] or report_sentences[:1])]
        objective_items = [item for item in objective_items if item]
        problem_items = [
            _clean_report_item(item) for item in (report_sentences + analysis_sentences)
            if item not in objective_items and not suggestion_pattern.search(item)
        ][:3]
        problem_items = [item for item in problem_items if item]
        probe_items = [_clean_report_item(item) for item in (execution_items[:3] or analysis_sentences[2:5] or report_sentences[:2])]
        probe_items = [item for item in probe_items if item]
        conclusion_items = (object_targets[:2] + [item for item in findings if item not in object_targets][:2])[:4]
        conclusion_items = [_clean_report_item(item) for item in conclusion_items]
        conclusion_items = [item for item in conclusion_items if item]
        evidence_items = []
        for item in findings[:4]:
            cleaned_item = _clean_report_item(item)
            if cleaned_item and cleaned_item not in evidence_items:
                evidence_items.append(cleaned_item)
        for item in execution_items[:3]:
            cleaned_item = _clean_report_item(item)
            if cleaned_item and cleaned_item not in evidence_items:
                evidence_items.append(cleaned_item)
        recommendation_items = [_clean_report_item(item) for item in suggestions[:4]]
        recommendation_items = [item for item in recommendation_items if item]

        def _dynamic_finding_heading(item: str, index: int) -> str:
            cleaned_item = _clean_report_item(item)
            if analysis_language == "en":
                return f"### Finding {index}"
            if not cleaned_item:
                return f"### 发现{index}"
            if _re.search(r"价格|金额|单价|税价|低报|高报", cleaned_item):
                theme = "价格偏离与价值申报"
            elif _re.search(r"企业|公司|主体|经营单位|收发货人|报关", cleaned_item):
                theme = "重点主体与行为模式"
            elif _re.search(r"税号|编码|归类|HS", cleaned_item, _re.IGNORECASE):
                theme = "商品归类与税号风险"
            elif _re.search(r"原产地|启运|国家|地区|区域", cleaned_item):
                theme = "来源地与区域异常"
            elif _re.search(r"时间|月份|日期|周期|波动|趋势", cleaned_item):
                theme = "时间窗口与趋势变化"
            elif _re.search(r"许可证|监管证件|证件|准入", cleaned_item):
                theme = "监管证件与准入风险"
            else:
                theme = cleaned_item[:18].rstrip("，。；;：:") or f"发现{index}"
            return f"### {theme}"

        title_text = _derive_report_title(messages, cleaned_report or "\n\n".join(analysis_notes), analysis_language=analysis_language)

        if analysis_language == "en":
            title_text = title_text or "Analysis Report"
            objective_heading = "## Analytical Context"
            problem_heading = "## Risk Signals and Scope"
            probe_heading = "## Evidence Boundary"
            conclusion_heading = "## Key Findings"
            evidence_heading = "## Reasoning and Traceable Evidence"
            advice_heading = "## Verification Actions"
            summary_heading = "## Overall Judgment"
            objective_fallback = "Complete a focused review around the requested risk topic, analysis scope, and target objects."
            problem_fallback = "The task centers on identifying abnormal patterns, determining whether a stable risk signal exists, and clarifying the scope for follow-up verification."
            probe_fallback = "The current output can support preliminary exploration, but additional structured evidence may still be required for a fully closed conclusion."
            conclusion_fallback = "Current evidence indicates a need for continued review, but object locking should remain tied to additional validation evidence."
            evidence_fallback = "The available materials partially support the current observations, though a stronger evidence chain is still recommended before final disposition."
            advice_fallback = "Prioritize targeted re-checks on the highest-signal objects and supplement the missing evidence needed for formal closure."
            summary_fallback = "Overall, the analysis has formed a preliminary evidence-based judgment and should be closed through targeted verification of the highest-risk objects."
        else:
            title_text = title_text or "分析报告"
            objective_heading = "## 研判背景与关键问题"
            problem_heading = "## 风险线索与分析口径"
            probe_heading = "## 可用证据与数据边界"
            conclusion_heading = "## 主要发现与对象研判"
            evidence_heading = "## 数据证据与推理链条"
            advice_heading = "## 核查方向与后续动作"
            summary_heading = "## 总体判断"
            objective_fallback = "围绕用户提出的分析主题、对象范围和时间口径，对相关业务数据开展针对性风险研判。"
            problem_fallback = "本次任务重点在于识别异常波动、厘清疑点形成机制，并据此判断是否具备进一步锁定重点对象的条件。"
            probe_fallback = "当前已完成基础材料梳理与初步探查，但仍需结合更多结构化证据巩固正式结论。"
            conclusion_fallback = "结合现有材料，可形成阶段性风险关注判断，但对具体对象的最终锁定仍应以补充核查结果为准。"
            evidence_fallback = "现有分析材料能够支撑初步疑点识别，但形成完整闭环证据链仍需进一步补证。"
            advice_fallback = "建议围绕高风险对象继续开展针对性核查，并同步补充关键交易、申报与单证材料。"
            summary_fallback = "总体看，本次分析已形成基于数据事实和推理链条的阶段性研判，后续应围绕高风险对象开展定向复核并补强证据闭环。"

        lines: list[str] = [f"# {title_text}", "", objective_heading, ""]
        for item in (objective_items or [objective_fallback]):
            lines.extend([item, ""])

        lines.extend([problem_heading, ""])
        for item in (problem_items or [problem_fallback]):
            lines.extend([item, ""])

        lines.extend([probe_heading, ""])
        probe_values = probe_items or [probe_fallback]
        for item in probe_values:
            lines.append(f"- {item}")
        lines.append("")

        lines.extend([conclusion_heading, ""])
        for index, item in enumerate(conclusion_items or [conclusion_fallback], start=1):
            lines.append(_dynamic_finding_heading(item, index))
            lines.extend(["", item, ""])

        lines.extend([evidence_heading, ""])
        for index, item in enumerate(evidence_items or [evidence_fallback], start=1):
            lines.append(f"{index}. {item}")
        lines.append("")

        lines.extend([advice_heading, ""])
        advice_values = recommendation_items or [advice_fallback]
        for index, item in enumerate(advice_values, start=1):
            lines.append(f"{index}. {item}")
        lines.append("")

        summary_candidates = []
        for item in (conclusion_items[:2] + evidence_items[:2] + advice_values[:1]):
            cleaned_item = _clean_report_item(item)
            if cleaned_item and cleaned_item not in summary_candidates:
                summary_candidates.append(cleaned_item)
        lines.extend([summary_heading, ""])
        for item in (summary_candidates or [summary_fallback])[:4]:
            lines.extend([item, ""])

        return "\n".join(lines).strip()

    # 构建最终报告文本
    final_text = ""

    # 1. 主要使用 Answer 标签的内容
    if answer_sections:
        final_text = "\n\n".join(answer_sections).strip()

    # 若最终结论本身是“自动停止/失败”类告警，则不再回填 Analyze 过程文字，
    # 以避免把计划性描述误当成已发生事实写入最终报告。
    terminal_answer_markers = [
        r"模型连续返回空响应",
        r"已自动停止",
        r"达到最大分析轮次",
        r"analysis stopped",
        r"consecutive empty",
        r"max(?:imum)? analysis rounds",
        r"fallback conclusion",
    ]
    has_terminal_answer = bool(
        final_text
        and any(_re.search(pattern, final_text, _re.IGNORECASE) for pattern in terminal_answer_markers)
    )

    # 2. 仅在缺少 Answer 时，才用 Analyze 内容补充主体
    if not final_text and not has_terminal_answer:
        if analyze_sections:
            analyze_text = "\n\n".join(analyze_sections).strip()
            final_text = analyze_text

    # 3. 检测占位符模式并尝试替换
    placeholder_pattern = r'\[详细.*?(?:描述|分析|评估|建议)\.{0,3}\]'
    if _re.search(placeholder_pattern, final_text):
        # 存在占位符，尝试从分析过程中提取实际内容填充
        if analyze_sections or execute_data:
            supplementary = "\n\n## 补充分析数据\n\n"
            if analyze_sections:
                for i, section in enumerate(analyze_sections[:5], 1):
                    supplementary += f"### 分析维度 {i}\n\n{section}\n\n"
            if execute_data:
                supplementary += "### 关键数据摘要\n\n"
                for data in execute_data[:3]:
                    supplementary += f"```\n{data}\n```\n\n"
            final_text += supplementary

    # 4. 如果仍然没有内容，从整体对话中提取
    if not final_text:
        # 最后兜底：取所有助手消息中有实质内容的部分
        collected_chunks = []
        for m in messages:
            role = (m or {}).get("role")
            if role in ("assistant", "ai"):
                content = str((m or {}).get("content") or "")
                # 移除标签
                clean = _sanitize_report_text(_re.sub(r'</?(?:Analyze|Understand|Code|Execute|File|Answer|TaskTree|DataDictionary)>', '', content)).strip()
                if clean and len(clean) > 20:
                    collected_chunks.append(clean)

        if collected_chunks:
            final_text = "\n\n".join(collected_chunks)
        elif fallback_answer_sections:
            final_text = _sanitize_report_text("\n\n".join(fallback_answer_sections))

    if final_text and not has_real_data_dictionary_confirmation:
        final_text = _strip_unconfirmed_dictionary_claims(final_text)

    final_text = _build_structured_report_markdown(final_text, analyze_sections, execute_data)

    image_names = _extract_image_filenames_from_file_sections(file_sections)
    if image_names:
        final_text = _inject_images_into_report_text(final_text, image_names)

    final_text = _normalize_final_report_markdown(final_text, messages, analysis_language)

    return final_text.strip()


def _save_md(md_text: str, base_name: str, workspace_dir: str) -> Path:
    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    md_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)
    return md_path


def _save_xlsx(md_text: str, base_name: str, workspace_dir: str) -> Path | None:
    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    xlsx_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.xlsx")

    try:
        normalized_text = str(md_text or "").replace("\r\n", "\n")
        sections: List[Dict[str, Any]] = []
        current_title = "报告内容"
        current_lines: List[str] = []

        for raw_line in normalized_text.split("\n"):
            line = raw_line.rstrip()
            if re.match(r"^#{1,6}\s+", line):
                if current_lines:
                    sections.append(
                        {
                            "section": current_title,
                            "content": "\n".join(current_lines).strip(),
                        }
                    )
                    current_lines = []
                current_title = re.sub(r"^#{1,6}\s+", "", line).strip() or "报告内容"
                continue
            current_lines.append(line)

        if current_lines or not sections:
            sections.append(
                {
                    "section": current_title,
                    "content": "\n".join(current_lines).strip() or normalized_text.strip(),
                }
            )

        rows: List[Dict[str, Any]] = []
        for section in sections:
            section_name = str(section.get("section") or "报告内容").strip() or "报告内容"
            content = str(section.get("content") or "").strip()
            if not content:
                rows.append({"章节": section_name, "内容": ""})
                continue
            for block in re.split(r"\n\s*\n", content):
                clean_block = block.strip()
                if not clean_block:
                    continue
                rows.append(
                    {
                        "章节": section_name,
                        "内容": re.sub(r"^[-*]\s+", "", clean_block, flags=re.MULTILINE),
                    }
                )

        if not rows:
            rows.append({"章节": "报告内容", "内容": normalized_text.strip()})

        df = pd.DataFrame(rows, columns=["章节", "内容"])
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="报告", index=False)
            worksheet = writer.sheets.get("报告")
            if worksheet is not None:
                worksheet.column_dimensions["A"].width = 24
                worksheet.column_dimensions["B"].width = 120
                for row in worksheet.iter_rows(min_row=2):
                    for cell in row:
                        cell.alignment = cell.alignment.copy(wrap_text=True, vertical="top")
        return xlsx_path
    except Exception as exc:
        print(f"XLSX 生成失败: {exc}")
        traceback.print_exc()
        return None


def _get_available_fonts() -> dict:
    """
    返回所有可用字体信息的字典。
    返回结构：{
        "assets": [(font_path, font_name, font_description), ...],
        "system": [],
        "reportlab_fallback": (font_path, font_name),
    }
    """
    fonts = {"assets": [], "system": [], "reportlab_fallback": None}
    for item in get_allowed_font_manifest():
        fonts["assets"].append((item["path"], item["family"], item["description"]))

    if fonts["assets"]:
        first_font = fonts["assets"][0]
        fonts["reportlab_fallback"] = (first_font[0], first_font[1])

    return fonts


def _find_chinese_font() -> tuple[str | None, str]:
    """返回 (font_path, font_name)，仅从允许字体清单中选择。"""
    fonts = _get_available_fonts()
    if fonts["assets"]:
        return fonts["assets"][0][0], fonts["assets"][0][1]
    if fonts["reportlab_fallback"]:
        return fonts["reportlab_fallback"]
    return None, "Helvetica"


def _pdf_has_visible_content(pdf_path: Path) -> bool:
    """检测 PDF 是否包含可见文本，避免把空白文件当成成功结果。"""
    try:
        if not pdf_path.exists() or pdf_path.stat().st_size <= 0:
            return False

        # 用户已明确要求：小于 10KB 的 PDF 直接视为高风险无效产物
        if pdf_path.stat().st_size < 10 * 1024:
            return False

        try:
            import importlib

            pypdf_module = importlib.import_module("pypdf")
            reader = pypdf_module.PdfReader(str(pdf_path))
            text_chunks = []
            for page in reader.pages[:5]:
                text_chunks.append((page.extract_text() or "").strip())
            merged = "\n".join(chunk for chunk in text_chunks if chunk).strip()
            if merged:
                return True
        except Exception as extract_err:
            print(f"PDF 文本提取检测失败，回退到文件大小判断: {extract_err}")

        # 如果无法提取文本，则仍按体积阈值兜底
        return pdf_path.stat().st_size >= 10 * 1024
    except Exception:
        return False


def _save_pdf(md_text: str, base_name: str, workspace_dir: str, cover_note: Optional[str] = None) -> Path | None:
    """使用 R with Cairo 生成中文 PDF（优先），失败则降级到 reportlab"""
    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    pdf_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.pdf")

    # 先尝试 R Cairo 方案（对 CJK 字体支持最完整）
    r_result = None
    if not cover_note:
        r_result = _save_pdf_with_r(md_text, base_name, workspace_dir)
        if r_result and _pdf_has_visible_content(r_result):
            print(f"PDF generated with R Cairo: {r_result}")
            return r_result

    if r_result:
        print(f"R Cairo 生成的 PDF 疑似空白，回退到 reportlab: {r_result}")
        try:
            r_result.unlink(missing_ok=True)
        except Exception:
            pass

    # 降级到 reportlab
    reportlab_result = _save_pdf_with_reportlab(md_text, base_name, workspace_dir, cover_note=cover_note)
    if reportlab_result and _pdf_has_visible_content(reportlab_result):
        return reportlab_result

    if reportlab_result:
        print(f"ReportLab 生成的 PDF 低于有效阈值，判定为失败: {reportlab_result}")
        try:
            reportlab_result.unlink(missing_ok=True)
        except Exception:
            pass
    return None


def _save_pptx(md_text: str, base_name: str, workspace_dir: str) -> Path | None:
    """Automatic exports share the same offline report compiler as agent tools."""
    try:
        from agent_utils import generate_report_pptx

        safe_base_name = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
        workspace = Path(workspace_dir).resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        output = uniquify_path(workspace / f"{safe_base_name}.pptx")
        return output if generate_report_pptx(md_text, str(output)) else None
    except Exception as exc:
        print(f"PPTX 自动导出失败: {exc}")
        return None


def _save_pdf_with_r(md_text: str, base_name: str, workspace_dir: str) -> Path | None:
    """使用 R script + Cairo/grDevices 生成中文 PDF（支持所有 CJK 字体）"""
    import subprocess

    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    pdf_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.pdf")

    font_path, font_name = _find_chinese_font()
    if not font_path:
        return None

    r_script_path = os.path.join(workspace_dir, f"_pdf_gen_{os.getpid()}.R")
    r_font_path = font_path.replace("\\", "\\\\").replace("'", "\\'")
    clean_text = re.sub(r"\\newpage", "", md_text)
    r_pdf_path = str(pdf_path).replace("\\", "\\\\").replace("'", "\\'")
    r_text = _escape_r_string(clean_text)

    r_script = f"""
options(width=120)
Sys.setenv(LANG="en_US.UTF-8")
suppressPackageStartupMessages(library(showtext))
suppressPackageStartupMessages(library(sysfonts))

font_add("{font_name}", "{r_font_path}")
showtext_auto()

pdf("{r_pdf_path}", family="{font_name}", width=8.27, height=11.69)
par(family="{font_name}", mar=c(2.5, 2.5, 2, 1), oma=c(0, 0, 0, 0))

txt <- "{r_text}"
lines <- strsplit(txt, "\\n")[[1]]
if (length(lines) == 0) lines <- c(txt)

plot.new()
y <- 0.98
line_height <- 0.03

for (line in lines) {{
    raw <- trimws(line)
    if (nchar(raw) == 0) {{
        y <- y - line_height
    }} else {{
        cex_val <- 0.95
        font_val <- 1
        if (grepl("^###\\\\s+", raw, perl=TRUE)) {{
            raw <- sub("^###\\\\s+", "", raw, perl=TRUE)
            cex_val <- 1.15
            font_val <- 2
        }} else if (grepl("^##\\\\s+", raw, perl=TRUE)) {{
            raw <- sub("^##\\\\s+", "", raw, perl=TRUE)
            cex_val <- 1.2
            font_val <- 2
        }} else if (grepl("^#\\\\s+", raw, perl=TRUE)) {{
            raw <- sub("^#\\\\s+", "", raw, perl=TRUE)
            cex_val <- 1.3
            font_val <- 2
        }} else if (grepl("^[-*]\\\\s+", raw, perl=TRUE)) {{
            raw <- paste0("• ", sub("^[-*]\\\\s+", "", raw, perl=TRUE))
        }}

        text(0.02, y, labels=raw, adj=c(0, 1), cex=cex_val, family="{font_name}", font=font_val)
        y <- y - line_height
    }}

    if (y <= 0.04) {{
        plot.new()
        y <- 0.98
    }}
}}

dev.off()
cat("PDF_R_OK\\n")
"""
    try:
        with open(r_script_path, "w", encoding="utf-8") as f:
            f.write(r_script)

        result = subprocess.run(
            ["Rscript", "--vanilla", "--quiet", r_script_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

        try:
            os.remove(r_script_path)
        except Exception:
            pass

        if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
            return pdf_path

        print(f"R PDF generation failed stdout: {result.stdout}, stderr: {result.stderr}")
        return None
    except Exception as e:
        print(f"R PDF generation error: {e}")
        try:
            os.remove(r_script_path)
        except Exception:
            pass
        return None


def _escape_r_string(s: str) -> str:
    """转义字符串用于嵌入 R 脚本"""
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("$", "\\$")


from typing import Optional


def _render_md_to_html(md_text: str, title: Optional[str] = None) -> str:
    """简化为占位实现（仅供未来 PDF 渲染使用）。当前仅生成 MD。"""
    doc_title = (title or "Report").strip() or "Report"
    safe = (md_text or "").replace("<", "&lt;").replace(">", "&gt;")
    return f"<html><head><meta charset='utf-8'><title>{doc_title}</title></head><body><pre>{safe}</pre></body></html>"


def _save_pdf_from_md(html_text: str, base_name: str) -> Path:
    """TODO: 服务端 PDF 渲染未实现。"""
    raise NotImplementedError("TODO: implement server-side PDF rendering")


def _save_pdf_with_chromium(html_text: str, base_name: str) -> Path:
    """TODO: 使用 Chromium 渲染 PDF（暂不实现）。"""
    raise NotImplementedError("TODO: chromium-based PDF rendering")


def _save_pdf_from_text(text: str, base_name: str) -> Path:
    """TODO: 纯文本 PDF 渲染（暂不实现）。"""
    raise NotImplementedError("TODO: text-based PDF rendering")


def _save_docx(md_text: str, base_name: str, workspace_dir: str) -> Path | None:
    """
    使用模块化方式生成中文 DOCX 文件

    优化要点：
    1. 使用 docx_utils 模块处理中文编码问题
    2. 正确设置中文字体（STFangSong）
    3. 确保使用 UTF-8 编码
    4. 避免乱码问题

    关键修复：
    - 使用 create_docx_document() 创建配置好字体的文档
    - 使用 clean_md_text_for_docx() 清理 Markdown 标记
    - 使用 extract_markdown_blocks() 解析内容结构
    - 确保所有中文 run 都设置正确的 eastAsia 字体
    """
    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    docx_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.docx")

    try:
        print(f"开始生成 DOCX: {docx_path}")

        # 使用 docx_utils 模块生成 DOCX
        success = generate_docx_module(md_text, str(docx_path), title=base_name)

        if success:
            print(f"DOCX 生成成功: {docx_path}")
            return docx_path
        else:
            print(f"DOCX 生成失败")
            return None

    except Exception as e:
        error_msg = f"DOCX 生成失败: {e}"
        print(error_msg)
        traceback.print_exc()
        return None

def _save_pdf_with_reportlab(md_text: str, base_name: str, workspace_dir: str, cover_note: Optional[str] = None) -> Path | None:
    """
    使用模块化 PDF 引擎生成中文 PDF（降级方案）。
    统一调用 pdf_utils.generate_pdf，确保图文混排行为与导出接口一致。
    """
    Path(workspace_dir).mkdir(parents=True, exist_ok=True)
    safe_base = _safe_report_filename_stem(base_name, "Report", max_bytes=220)
    pdf_path = uniquify_path(Path(workspace_dir) / f"{safe_base}.pdf")

    try:
        success = generate_pdf_module(md_text, str(pdf_path), title=None, cover_note=cover_note)
        if success and pdf_path.exists() and pdf_path.stat().st_size > 0:
            file_size = pdf_path.stat().st_size / 1024
            print(f"PDF 生成成功: {pdf_path.name} ({file_size:.1f} KB)")
            return pdf_path
        print("PDF 生成失败: 模块化引擎未产出有效文件")
        return None

    except Exception as e:
        error_msg = f"PDF 生成失败: {e}"
        print(error_msg)
        traceback.print_exc()
        return None

_REPORT_EXPORTS_PER_MINUTE = 6
_report_export_rate_limit = make_rate_limiter()


def _validate_report_export(request: Request, body: dict) -> str:
    owner = get_current_user_from_token(request)
    if not owner:
        raise HTTPException(401, "请先登录，再导出报告。")
    if body.get("username") not in (None, "", "default", owner):
        raise HTTPException(403, "无权导出其他账户的报告。")
    messages = body.get("messages", [])
    if not isinstance(messages, list) or any(
        not isinstance(item, dict) or item.get("role") not in ("user", "assistant", "ai", "execute", "system")
        or not isinstance(item.get("content"), str) for item in messages
    ):
        raise HTTPException(400, "报告消息格式无效，请重新打开分析后导出。")
    title = body.get("title", "")
    if not isinstance(title, str):
        raise HTTPException(400, "报告标题格式无效。")
    if not isinstance(body.get("session_id", "default"), str) or not body.get("session_id", "default"):
        raise HTTPException(400, "会话标识无效，请重新打开分析后导出。")
    try:
        title.encode("utf-8")
        body.get("session_id", "default").encode("utf-8")
        for item in messages:
            item["content"].encode("utf-8")
    except UnicodeError:
        raise HTTPException(400, "报告文本编码无效。") from None
    types = body.get("report_types") or ["pdf"]
    if not isinstance(types, list) or any(kind not in ("md", "pdf", "docx", "pptx", "xlsx") for kind in types):
        raise HTTPException(400, "请选择有效的报告格式。")
    _report_export_rate_limit(owner, _REPORT_EXPORTS_PER_MINUTE)
    return owner


def _report_export_markdown(messages, analysis_language, export_dir, owner, session_id) -> str:
    markdown = _extract_sections_from_messages(messages, analysis_language=analysis_language)
    try:
        ledger = TASK_EXECUTION_STORE.load(owner, session_id)
    except (OSError, ValueError):
        logging.getLogger(__name__).warning("Report provenance unavailable; exporting current conversation", exc_info=True)
        return markdown
    if not ledger or ledger.get("run_status") != "completed":
        return markdown
    verified = {artifact["path"]: artifact["sha256"]
                for evidence in ledger.get("evidence", [])
                if evidence.get("success") and not evidence.get("stale")
                and evidence.get("run_id") == ledger.get("active_run_id")
                for artifact in evidence.get("artifacts", [])}
    directory = Path(export_dir)
    excluded = {}
    for path in directory.glob("*.md"):
        try:
            artifact = inspect_artifact(directory.parent, path)
            eligible = artifact["sha256"] == verified.get(artifact["path"])
        except (OSError, ValueError):
            eligible = False
        if not eligible:
            excluded = {**excluded, path.name: _report_file_fingerprint(path)}
    report = _select_best_generated_report_markdown(directory, excluded)
    if report is not None:
        try:
            return report.read_text(encoding="utf-8").strip() or markdown
        except (OSError, UnicodeError):
            logging.getLogger(__name__).warning("Saved report unavailable; exporting current conversation", exc_info=True)
    return markdown


def _write_report_exports(markdown, base_name, export_dir, report_types, cover_note):
    renderers = {"pdf": lambda: _save_pdf(markdown, base_name, export_dir, cover_note=cover_note),
                 "docx": lambda: _save_docx(markdown, base_name, export_dir),
                 "pptx": lambda: _save_pptx(markdown, base_name, export_dir),
                 "xlsx": lambda: _save_xlsx(markdown, base_name, export_dir)}
    paths = {"md": _save_md(markdown, base_name, export_dir),
             **{kind: render() if kind in report_types else None for kind, render in renderers.items()}}
    failed = tuple(kind.upper() for kind in report_types if paths[kind] is None)
    if failed:
        raise HTTPException(500, f"{'、'.join(failed)} 导出失败；Markdown 已保留，请检查报告内容后重试。")
    return paths


@app.post("/export/report")
async def export_report(request: Request, body: dict = Body(...)):
    username = _validate_report_export(request, body)
    try:
        messages = body.get("messages", [])
        title = (body.get("title") or "").strip()
        session_id = body.get("session_id", "default")
        analysis_language = normalize_analysis_language(body.get("analysis_language", "zh-CN"))
        workspace_dir = get_session_workspace(session_id, username)
        export_dir = Path(workspace_dir) / "generated"
        if export_dir.is_symlink() or export_dir.resolve().parent != Path(workspace_dir).resolve():
            raise HTTPException(400, "报告目录无效，请重新打开分析工作区。")
        export_dir.mkdir(parents=True, exist_ok=True)
        md_text = _report_export_markdown(messages, analysis_language, export_dir, username, session_id)
        if not md_text:
            raise HTTPException(400, "当前会话没有可导出的分析内容。")
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_title = "Report" if analysis_language == "en" else "报告"
        base_name = f"{_safe_report_filename_stem(title, default_title)}_{ts}"
        cover_note = _build_report_cover_note(messages, analysis_language=analysis_language)
        paths = _write_report_exports(md_text, base_name, export_dir, body.get("report_types") or ["pdf"], cover_note)
        return JSONResponse({
            "message": "exported",
            "analysis_language": analysis_language,
            **{kind: path.name if path else None for kind, path in paths.items()},
            "download_urls": {kind: build_download_url((Path(username) / session_id / "generated" / path.name).as_posix())
                              if path else None for kind, path in paths.items()},
        }, headers={"Cache-Control": "no-store"})
    except HTTPException:
        raise
    except Exception:
        logging.getLogger(__name__).exception("Report export failed for session %s", session_id)
        raise HTTPException(500, "报告导出未完成，已有文件已保留；请稍后重试。") from None


@app.get("/api/users/list")
async def list_users():
    """获取已注册用户列表（仅返回用户名）"""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        ensure_builtin_superuser(cursor)
        conn.commit()
        cursor.execute("SELECT username FROM users ORDER BY username ASC")
        rows = cursor.fetchall()
        conn.close()
        return {"users": [row["username"] for row in rows]}
    except Exception as e:
        print(f"List users error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

def _get_dir_size(dir_path: str) -> int:
    """计算目录的总大小（字节）"""
    total_size = 0
    try:
        for root, dirs, files in os.walk(dir_path):
            for fname in files:
                fpath = os.path.join(root, fname)
                try:
                    total_size += os.path.getsize(fpath)
                except OSError:
                    pass
    except Exception:
        pass
    return total_size


def _format_file_size(size_bytes: int) -> str:
    """格式化文件大小为人类可读的格式"""
    if size_bytes < 1024:
        return f"{size_bytes}B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f}K"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f}M"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f}G"


def _cleanup_temp_file(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception as exc:
        print(f"Warning: failed to cleanup temp file {path}: {exc}")


def _get_project_dir(project_id: int) -> str:
    return os.path.join(PROJECTS_BASE_DIR, str(project_id))


def _sanitize_project_export_name(name: str, fallback: str) -> str:
    raw = str(name or fallback or "deepanalyze_project").strip()
    if raw.lower().endswith(".da-project.zip"):
        raw = raw[: -len(".da-project.zip")]
    elif raw.lower().endswith(".zip"):
        raw = raw[:-4]
    safe = re.sub(r"[\\/:*?\"<>|]+", "_", raw)
    safe = re.sub(r"\s+", "_", safe).strip("._")
    return safe or "deepanalyze_project"


def _load_project_record(project_id: int, username: Optional[str] = None) -> Dict[str, Any]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    try:
        if username is None:
            cursor.execute(
                "SELECT id, username, session_id, name, messages, files_data, side_tasks, created_at FROM projects WHERE id = ?",
                (project_id,),
            )
        else:
            cursor.execute(
                "SELECT id, username, session_id, name, messages, files_data, side_tasks, created_at FROM projects WHERE id = ? AND username = ?",
                (project_id, username),
            )
        row = cursor.fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return dict(row)


def _write_project_export_archive(archive_path: str, project_row: Dict[str, Any]) -> None:
    project_id = int(project_row.get("id") or 0)
    project_dir = _get_project_dir(project_id)

    try:
        messages = json.loads(project_row.get("messages") or "[]")
    except Exception:
        messages = []
    try:
        side_tasks = json.loads(project_row.get("side_tasks") or "[]")
    except Exception:
        side_tasks = []
    try:
        files_snapshot = json.loads(project_row.get("files_data") or "[]")
    except Exception:
        files_snapshot = []

    workspace_file_count = 0
    storage_size_bytes = _get_dir_size(project_dir) if os.path.isdir(project_dir) else 0
    manifest = {
        "kind": "deepanalyze_project_export",
        "format_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "project": {
            "id": project_id,
            "name": str(project_row.get("name", "") or ""),
            "username": str(project_row.get("username", "") or ""),
            "session_id": str(project_row.get("session_id", "") or ""),
            "created_at": str(project_row.get("created_at", "") or ""),
        },
        "contents": {
            "messages_count": len(messages) if isinstance(messages, list) else 0,
            "side_tasks_count": len(side_tasks) if isinstance(side_tasks, list) else 0,
            "files_snapshot_count": len(files_snapshot) if isinstance(files_snapshot, list) else 0,
            "workspace_file_count": 0,
            "storage_size_bytes": storage_size_bytes,
        },
        "import_notes": {
            "workspace_root": "workspace/",
            "messages_file": "messages.json",
            "side_tasks_file": "side_tasks.json",
            "project_payload_file": "project.json",
        },
    }

    payload = {
        "project": manifest["project"],
        "messages": messages,
        "side_tasks": side_tasks,
        "files_snapshot": files_snapshot,
    }

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if os.path.isdir(project_dir):
            for root, _, files in os.walk(project_dir):
                for fname in files:
                    if fname.startswith("."):
                        continue
                    source_path = os.path.join(root, fname)
                    rel_path = os.path.relpath(source_path, project_dir)
                    if rel_path.startswith(".."):
                        continue
                    archive.write(source_path, arcname=f"workspace/{rel_path}")
                    workspace_file_count += 1

        manifest["contents"]["workspace_file_count"] = workspace_file_count
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("project.json", json.dumps(payload, ensure_ascii=False, indent=2))
        archive.writestr("messages.json", json.dumps(messages, ensure_ascii=False, indent=2))
        archive.writestr("side_tasks.json", json.dumps(side_tasks, ensure_ascii=False, indent=2))


@app.post("/api/projects/save")
async def save_project(
    username: str = Form(...),
    session_id: str = Form(...),
    name: str = Form(...),
    messages: str = Form(...),
    files_data: str = Form("{}"),
    side_tasks: str = Form("[]")
):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Check if project name already exists for this user to support "overwrite" logic
        cursor.execute("SELECT id, session_id FROM projects WHERE username = ? AND name = ?", (username, name))
        existing = cursor.fetchone()

        # Build workspace snapshot: list all files in the user's workspace directory
        workspace_dir = get_session_workspace(session_id, username)
        files_snapshot = []

        if existing:
            project_id = existing["id"]
            # Create project directory to store file copies
            project_dir = os.path.join(PROJECTS_BASE_DIR, str(project_id))
            os.makedirs(project_dir, exist_ok=True)
        else:
            # For new project, use a temporary directory name first
            project_id = None
            project_dir = None

        if os.path.exists(workspace_dir):
            for root, dirs, files in os.walk(workspace_dir):
                for fname in files:
                    if fname.startswith("."):
                        continue
                    fpath = os.path.join(root, fname)
                    rel_path = os.path.relpath(fpath, workspace_dir)
                    files_snapshot.append({
                        "name": fname,
                        "path": rel_path,
                        "size": os.path.getsize(fpath)
                    })

        files_json = json.dumps(files_snapshot)

        if existing:
            cursor.execute(
                "UPDATE projects SET session_id = ?, messages = ?, files_data = ?, side_tasks = ?, created_at = CURRENT_TIMESTAMP WHERE id = ?",
                (session_id, messages, files_json, side_tasks, project_id)
            )
        else:
            cursor.execute(
                "INSERT INTO projects (username, session_id, name, messages, files_data, side_tasks) VALUES (?, ?, ?, ?, ?, ?)",
                (username, session_id, name, messages, files_json, side_tasks)
            )
            project_id = cursor.lastrowid
            # Now create project directory with actual ID
            project_dir = os.path.join(PROJECTS_BASE_DIR, str(project_id))
            os.makedirs(project_dir, exist_ok=True)

        # Copy files to project directory
        if project_dir and os.path.exists(workspace_dir):
            for root, dirs, files in os.walk(workspace_dir):
                for fname in files:
                    if fname.startswith("."):
                        continue
                    fpath = os.path.join(root, fname)
                    rel_path = os.path.relpath(fpath, workspace_dir)
                    try:
                        project_file_dir = os.path.join(project_dir, os.path.dirname(rel_path))
                        os.makedirs(project_file_dir, exist_ok=True)
                        project_file_path = os.path.join(project_file_dir, fname)
                        shutil.copy2(fpath, project_file_path)
                    except Exception as copy_err:
                        print(f"Warning: Failed to copy file {rel_path} to project directory: {copy_err}")

        conn.commit()
        conn.close()

        # Calculate storage size
        storage_size = _get_dir_size(project_dir) if project_dir else 0
        storage_display = _format_file_size(storage_size)

        return {"message": "Project saved successfully", "project_id": project_id, "storage_size": storage_display}
    except Exception as e:
        print(f"Save project error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/list")
async def list_projects(username: str = Query(...)):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, name, session_id, created_at FROM projects WHERE username = ? ORDER BY created_at DESC",
            (username,)
        )
        rows = cursor.fetchall()
        projects = []
        for row in rows:
            proj = dict(row)
            # Calculate storage size for each project
            project_dir = os.path.join(PROJECTS_BASE_DIR, str(proj["id"]))
            storage_size = _get_dir_size(project_dir)
            proj["storage_size"] = _format_file_size(storage_size)
            projects.append(proj)
        conn.close()
        return {"projects": projects}
    except Exception as e:
        print(f"List projects error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/check-name")
async def check_project_name(username: str = Query(...), name: str = Query(...)):
    """检查项目名称是否已存在"""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM projects WHERE username = ? AND name = ?", (username, name))
        row = cursor.fetchone()
        conn.close()
        return {"exists": row is not None, "project_id": row["id"] if row else None}
    except Exception as e:
        print(f"Check project name error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/restore-files")
async def restore_project_files(project_id: int = Query(...)):
    """获取指定项目的文件列表及其下载链接，供前端恢复文件"""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT session_id, username, files_data FROM projects WHERE id = ?", (project_id,))
        row = cursor.fetchone()
        conn.close()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")

        files_data = json.loads(row["files_data"]) if row["files_data"] else []
        result_files = []
        for f in files_data:
            rel_path = f.get("path", "")
            # 构建项目文件的下载 URL（从项目目录读取）
            download_url = f"/api/projects/file/{project_id}/{quote(rel_path)}"
            result_files.append({
                "name": f.get("name", ""),
                "path": rel_path,
                "size": f.get("size", 0),
                "download_url": download_url,
            })
        return {"files": result_files}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Restore project files error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/file/{project_id}/{file_path}")
async def get_project_file(project_id: int, file_path: str):
    """从项目目录中获取文件内容"""
    try:
        # 构建项目文件路径
        project_dir = os.path.join(PROJECTS_BASE_DIR, str(project_id))
        if not os.path.exists(project_dir):
            raise HTTPException(status_code=404, detail="Project directory not found")

        # 清理文件路径，防止目录穿越攻击
        safe_path = os.path.normpath(file_path)
        file_full_path = os.path.join(project_dir, safe_path)

        # 确保文件在项目目录内
        if not os.path.abspath(file_full_path).startswith(os.path.abspath(project_dir) + os.sep):
            raise HTTPException(status_code=403, detail="Access denied")

        if not os.path.exists(file_full_path):
            raise HTTPException(status_code=404, detail="File not found")

        # 返回文件
        return FileResponse(file_full_path)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Get project file error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/projects/restore-to-workspace")
async def restore_to_workspace(project_id: int = Query(...), session_id: str = Query(...), username: str = Query(...)):
    """将项目文件实质性恢复到指定的 workspace 目录中"""
    try:
        project_dir = os.path.join(PROJECTS_BASE_DIR, str(project_id))
        if not os.path.exists(project_dir):
            raise HTTPException(status_code=404, detail="Project directory not found")

        workspace_dir = get_session_workspace(session_id, username)

        # 恢复前清空工作区，确保项目独立性
        if os.path.exists(workspace_dir):
            shutil.rmtree(workspace_dir)
        os.makedirs(workspace_dir, exist_ok=True)

        # 复制项目目录下的所有文件到工作区
        for root, dirs, files in os.walk(project_dir):
            for fname in files:
                if fname.startswith("."):
                    continue
                fpath = os.path.join(root, fname)
                rel_path = os.path.relpath(fpath, project_dir)
                target_path = os.path.join(workspace_dir, rel_path)

                # 确保目标父目录存在
                os.makedirs(os.path.dirname(target_path), exist_ok=True)

                try:
                    shutil.copy2(fpath, target_path)
                except Exception as copy_err:
                    print(f"Warning: Failed to restore file {rel_path} to workspace: {copy_err}")

        return {"message": "Project files restored successfully"}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Restore to workspace error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/load")
async def load_project(project_id: int = Query(...)):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT session_id, messages, files_data, side_tasks FROM projects WHERE id = ?", (project_id,))
        row = cursor.fetchone()
        conn.close()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")
        return {
            "session_id": row["session_id"],
            "messages": json.loads(row["messages"]),
            "files_data": json.loads(row["files_data"]) if row["files_data"] else [],
            "side_tasks": json.loads(row["side_tasks"]) if "side_tasks" in row.keys() and row["side_tasks"] else []
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Load project error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/export")
async def export_project(project_id: int = Query(...), username: str = Query(...), export_name: str = Query("")):
    try:
        project_row = _load_project_record(project_id, username=username)
        safe_name = _sanitize_project_export_name(export_name, str(project_row.get("name", "") or f"project_{project_id}"))
        fd, archive_path = tempfile.mkstemp(prefix=f"deepanalyze_project_{project_id}_", suffix=".da-project.zip")
        os.close(fd)
        try:
            _write_project_export_archive(archive_path, project_row)
        except Exception:
            _cleanup_temp_file(archive_path)
            raise
        return FileResponse(
            archive_path,
            media_type="application/zip",
            filename=f"{safe_name}.da-project.zip",
            background=BackgroundTask(_cleanup_temp_file, archive_path),
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"Export project error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/projects/delete")
async def delete_project(project_id: int = Query(...), username: str = Query(...)):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        # Get session_id first to delete files
        cursor.execute("SELECT session_id FROM projects WHERE id = ? AND username = ?", (project_id, username))
        row = cursor.fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Project not found")

        session_id = row["session_id"]

        # Delete from DB
        cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
        conn.close()

        # Delete workspace files
        workspace_dir = get_session_workspace(session_id, username)
        if os.path.exists(workspace_dir):
            shutil.rmtree(workspace_dir)

        return {"message": "Project deleted successfully"}
    except Exception as e:
        print(f"Delete project error: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ========== 雨途斩棘录 API ==========
@app.get("/api/yutu/html")
async def get_yutu_html_api():
    """获取雨途斩棘录HTML内容（所有人都可以查看）"""
    try:
        html = get_yutu_html()
        return {"success": True, "html": html}
    except Exception as e:
        print(f"Get yutu HTML error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/add")
async def add_yutu_record(body: dict = Body(...), username: str = Query("default")):
    """
    添加错误记录和解决方案（仅超级用户）
    """
    try:
        # 检查是否为超级用户
        if not is_builtin_superuser(username):
            raise HTTPException(status_code=403, detail="Only superuser can add records")

        error_type = body.get("error_type", "Unknown")
        error_message = body.get("error_message", "")
        error_context = body.get("error_context")
        solution = body.get("solution", "")
        solution_code = body.get("solution_code")
        confidence = body.get("confidence", 0.0)

        success = add_error_solution(
            error_type=error_type,
            error_message=error_message,
            error_context=error_context,
            solution=solution,
            solution_code=solution_code,
            confidence=confidence,
            created_by=username
        )

        if success:
            return {"success": True, "message": "Record added successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to add record")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Add yutu record error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/update")
async def update_yutu_record(body: dict = Body(...), username: str = Query("default")):
    """
    更新错误记录（仅超级用户）
    """
    try:
        # 检查是否为超级用户
        if not is_builtin_superuser(username):
            raise HTTPException(status_code=403, detail="Only superuser can update records")

        error_hash = body.get("error_hash")
        solution = body.get("solution")
        solution_code = body.get("solution_code")
        confidence = body.get("confidence", 0.0)

        if not error_hash:
            raise HTTPException(status_code=400, detail="error_hash is required")

        success = update_error_solution(
            error_hash=error_hash,
            solution=solution,
            solution_code=solution_code,
            confidence=confidence,
            updated_by=username
        )

        if success:
            return {"success": True, "message": "Record updated successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to update record")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Update yutu record error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/delete")
async def delete_yutu_record(body: dict = Body(...), username: str = Query("default")):
    """
    删除错误记录（仅超级用户）
    """
    try:
        # 检查是否为超级用户
        if not is_builtin_superuser(username):
            raise HTTPException(status_code=403, detail="Only superuser can delete records")

        error_hash = body.get("error_hash")

        if not error_hash:
            raise HTTPException(status_code=400, detail="error_hash is required")

        success = delete_error(error_hash)

        if success:
            return {"success": True, "message": "Record deleted successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to delete record")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Delete yutu record error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/search")
async def search_yutu_records(body: dict = Body(...)):
    """
    搜索错误记录（所有人都可以搜索）
    """
    try:
        keywords = body.get("keywords", [])
        error_type = body.get("error_type")
        page = body.get("page", 1)
        page_size = body.get("page_size", 20)

        results = search_errors(
            keywords=keywords,
            error_type=error_type,
            page=page,
            page_size=page_size
        )

        return {"success": True, "data": results}
    except Exception as e:
        print(f"Search yutu records error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/init")
async def init_yutu_api():
    """初始化雨途斩棘录（超级用户专用）"""
    try:
        init_yutu_if_needed()
        return {"success": True, "message": "Yutu initialized successfully"}
    except Exception as e:
        print(f"Init yutu error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/organize")
async def organize_yutu_api(body: dict, username: str = ""):
    """整理雨途斩棘录 - 使用VLLM AI重新组织所有记录（超级用户专用）"""
    print(f"[DEBUG] organize_yutu_api called with username={username}, body keys={list(body.keys()) if body else 'None'}")
    # 验证超级用户
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以整理笔记")

    records = body.get("records", [])
    if not records or len(records) == 0:
        return {"success": False, "detail": "没有记录可整理", "updated_count": 0, "records": []}

    try:
        # 1. 导出原始笔记到本地文件
        import json
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yutu_backups")
        os.makedirs(export_dir, exist_ok=True)
        backup_file = os.path.join(export_dir, f"yutu_backup_{timestamp}.json")
        with open(backup_file, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

        # 2. 使用VLLM进行整理
        prompt = f"""你是雨途斩棘录的智能整理助手。请分析以下所有错误记录，将每条记录的solution字段重新整理，使其：
1. 更清晰地描述错误场景
2. 提供更具体可执行的解决方案
3. 添加"关键要点"总结

请为每条记录生成改进后的solution，保持原有error_type和error_message不变。

原始记录：
{json.dumps(records, ensure_ascii=False, indent=2)}

请直接返回JSON数组格式的整理结果，每条记录包含：error_hash, error_type, error_message, improved_solution（改进后的solution）。"""

        try:
            response = client.chat.completions.create(
                model=MODEL_PATH,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=4000
            )
            improved_content = response.choices[0].message.content
            print(f"VLLM返回内容长度: {len(improved_content)}")

            # 解析改进内容 - 尝试多种方式
            import re
            improved_records = None

            # 方式1: 尝试提取markdown代码块中的JSON
            json_match = re.search(r'```(?:json)?\s*(\[.*?\])\s*```', improved_content, re.DOTALL)
            if json_match:
                try:
                    improved_records = json.loads(json_match.group(1))
                    print(f"方式1成功: 从markdown解析")
                except:
                    pass

            # 方式2: 直接查找JSON数组
            if not improved_records:
                json_match = re.search(r'\[.*\]', improved_content, re.DOTALL)
                if json_match:
                    try:
                        improved_records = json.loads(json_match.group())
                        print(f"方式2成功: 直接解析")
                    except:
                        pass

            # 方式3: 简单清理后解析
            if not improved_records:
                try:
                    cleaned = improved_content.strip()
                    if cleaned.startswith("```"):
                        cleaned = re.sub(r'^```json?', '', cleaned)
                        cleaned = re.sub(r'```$', '', cleaned)
                    improved_records = json.loads(cleaned.strip())
                    print(f"方式3成功: 清理后解析")
                except Exception as e:
                    print(f"方式3失败: {e}")

            if not improved_records or not isinstance(improved_records, list):
                # 如果无法解析，返回原始记录
                print("无法解析VLLM返回的JSON，返回原始记录")
                improved_records = records

            # 保存整理后的预览版本到临时文件
            preview_file = os.path.join(export_dir, f"yutu_preview_{timestamp}.json")
            with open(preview_file, "w", encoding="utf-8") as f:
                json.dump(improved_records, f, ensure_ascii=False, indent=2)

            # 返回预览数据给前端
            return {
                "success": True,
                "updated_count": len(improved_records),
                "records": improved_records,
                "backup_file": backup_file,
                "preview_file": preview_file,
                "timestamp": timestamp
            }
        except Exception as vllm_err:
            print(f"VLLM调用失败: {vllm_err}")
            # VLLM失败时使用本地简单整理
            from yutu_zhanyilu import reorganize_all_records
            updated_count = reorganize_all_records(records)
            return {
                "success": True,
                "updated_count": updated_count,
                "records": records,
                "backup_file": backup_file,
                "note": "VLLM不可用，使用本地整理"
            }

    except Exception as e:
        print(f"Organize yutu error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/yutu/backup/list")
async def list_yutu_backups(username: str = Query("default")):
    """列出所有备份文件"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以查看备份列表")

    try:
        from yutu_zhanyilu import BACKUP_DIR
        # 支持列出所有 .json 备份文件
        files = [f for f in os.listdir(BACKUP_DIR) if f.endswith(".json")]
        files.sort(reverse=True) # 默认排序
        return {"success": True, "backups": files}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/backup/create")
async def create_yutu_backup(data: dict = Body(...), username: str = Query("default")):
    """手动创建雨途斩棘录备份"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以创建备份")

    custom_name = data.get("filename")
    try:
        from yutu_zhanyilu import backup_to_json
        backup_file = backup_to_json(custom_name)
        if backup_file:
            return {"success": True, "file": os.path.basename(backup_file), "path": backup_file}
        return {"success": False, "detail": "备份失败"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/yutu/backup/delete")
async def delete_yutu_backup(filename: str = Query(...), username: str = Query("default")):
    """删除备份文件"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以删除备份")

    try:
        from yutu_zhanyilu import delete_backup
        if delete_backup(filename):
            return {"success": True, "message": f"备份文件 {filename} 已删除"}
        return {"success": False, "detail": "删除失败，文件可能不存在"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/backup/restore")
async def restore_yutu_backup(data: dict, username: str = Query("default")):
    """从备份恢复"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以恢复备份")

    filename = data.get("filename")
    mode = data.get("mode", "append") # append or overwrite

    if not filename:
        raise HTTPException(status_code=400, detail="未指定备份文件名")

    try:
        from yutu_zhanyilu import restore_from_json, BACKUP_DIR
        file_path = os.path.join(BACKUP_DIR, filename)
        if restore_from_json(file_path, mode):
            return {"success": True, "message": f"成功以 {mode} 模式恢复备份"}
        return {"success": False, "detail": "恢复失败"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/organize/confirm")
async def confirm_organize(data: dict, username: str = ""):
    """确认整理结果：应用改进后的方案"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以确认")

    improved_records = data.get("records", [])
    if not improved_records:
        return {"success": False, "detail": "没有记录可更新"}

    try:
        from .yutu_zhanyilu import update_error_solution
        updated_count = 0
        for record in improved_records:
            # 兼容 improved_solution 字段（VLLM返回）或 solution 字段
            sol = record.get("improved_solution") or record.get("solution") or ""
            if update_error_solution(record.get("error_hash"), sol):
                updated_count += 1

        return {"success": True, "updated_count": updated_count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/yutu/organize/cancel")
async def cancel_organize(data: dict, username: str = ""):
    """取消整理：恢复到原始备份"""
    if not is_builtin_superuser(username):
        raise HTTPException(status_code=403, detail="只有超级用户可以取消")

    # 取消操作不需要实际恢复，因为原始数据未修改
    return {"success": True, "message": "已取消整理，原始记录保持不变"}


# ========== 数据库连接与查询 API ==========
DB_TYPE_ALIASES = {
    # ---- 标准关系型 ----
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "mysql": "mysql",
    "mssql": "mssql",
    "sqlserver": "mssql",
    "sqlite": "sqlite",
    "oracle": "oracle",
    # ---- GBase / 南大通用（8a 常见场景兼容 MySQL 协议） ----
    "gbase": "gbase",
    "gbase8a": "gbase",
    "gbase_8a": "gbase",
    "gbase-8a": "gbase",
    # ---- 阿里云 RDS / PolarDB（保留云产品类型，再映射到底层协议） ----
    "rds": "rds_mysql",
    "rds_mysql": "rds_mysql",
    "aliyun_rds_mysql": "rds_mysql",
    "rds_postgresql": "rds_postgresql",
    "rds_pg": "rds_postgresql",
    "aliyun_rds_postgresql": "rds_postgresql",
    "polardb": "polardb_mysql",
    "polardb_mysql": "polardb_mysql",
    "aliyun_polardb_mysql": "polardb_mysql",
    "polardb_pg": "polardb_postgresql",
    "polardb_postgresql": "polardb_postgresql",
    "aliyun_polardb_postgresql": "polardb_postgresql",
    # ---- 阿里云 ADS / AnalyticDB ----
    "ads": "analyticdb_mysql",
    "analyticdb": "analyticdb_mysql",
    "analyticdb_mysql": "analyticdb_mysql",
    "adb": "analyticdb_mysql",
    "analyticdb_postgresql": "analyticdb_postgresql",
    "analyticdb_pg": "analyticdb_postgresql",
    "adb_pg": "analyticdb_postgresql",
    # ---- MaxCompute / ODPS ----
    "maxcompute": "maxcompute",
    "odps": "maxcompute",
    "mc": "maxcompute",
    "aliyun_odps": "maxcompute",
    # ---- DataWorks API ----
    "dataworks": "dataworks",
    "aliyun_dataworks": "dataworks",
    "data_works": "dataworks",
    # ---- ClickHouse ----
    "clickhouse": "clickhouse",
    "ch": "clickhouse",
    # ---- MongoDB ----
    "mongodb": "mongodb",
    "mongo": "mongodb",
}

DB_DEFAULT_PORTS = {
    "mysql": 3306,
    "gbase": 5258,
    "rds_mysql": 3306,
    "rds_postgresql": 5432,
    "polardb_mysql": 3306,
    "polardb_postgresql": 5432,
    "analyticdb_mysql": 3306,
    "analyticdb_postgresql": 5432,
    "postgresql": 5432,
    "mssql": 1433,
    "oracle": 1521,
    "clickhouse": 8123,
    "mongodb": 27017,
    # maxcompute 使用 endpoint URL，无端口概念
}

DB_DRIVER_NAMES = {
    "mysql": "mysql+pymysql",
    "gbase": "mysql+pymysql",
    "rds_mysql": "mysql+pymysql",
    "rds_postgresql": "postgresql+psycopg2",
    "polardb_mysql": "mysql+pymysql",
    "polardb_postgresql": "postgresql+psycopg2",
    "analyticdb_mysql": "mysql+pymysql",
    "analyticdb_postgresql": "postgresql+psycopg2",
    "postgresql": "postgresql+psycopg2",
    "mssql": "mssql+pymssql",
    "oracle": "oracle+cx_oracle",
    "clickhouse": "clickhouse+connect",
}

DB_DRIVER_PACKAGES = {
    "mysql": "pymysql",
    "gbase": "pymysql（或 GBase JDBC 驱动 + JayDeBeApi）",
    "rds_mysql": "pymysql / mysql-connector-java",
    "rds_postgresql": "psycopg2-binary / postgresql JDBC",
    "polardb_mysql": "pymysql / polardb-jdbc",
    "polardb_postgresql": "psycopg2-binary / polardb-jdbc16/17/18",
    "analyticdb_mysql": "pymysql / mysql-connector-java",
    "analyticdb_postgresql": "psycopg2-binary / PostgreSQL/Greenplum JDBC",
    "postgresql": "psycopg2-binary",
    "mssql": "pymssql",
    "oracle": "cx_Oracle",
    "clickhouse": "clickhouse-connect",
    "maxcompute": "pyodps",
    "dataworks": "aliyun-python-sdk-core + aliyun-python-sdk-dataworks-public",
    "mongodb": "pymongo",
}

# 非 SQLAlchemy 的专用驱动类型（不走 build_db_url / build_db_engine）
_NON_SQLALCHEMY_TYPES = frozenset({"maxcompute", "mongodb", "dataworks"})

DB_PROTOCOL_TYPES = {
    "gbase": "mysql",
    "rds_mysql": "mysql",
    "rds_postgresql": "postgresql",
    "polardb_mysql": "mysql",
    "polardb_postgresql": "postgresql",
    "analyticdb_mysql": "mysql",
    "analyticdb_postgresql": "postgresql",
}

DB_PROVIDER_NOTES = {
    "gbase": "GBase 8a 默认按 MySQL 兼容协议连接；如部署要求专用 JDBC，请在连接属性中提供 jdbc_driver_path / jdbc_class。",
    "rds_mysql": "阿里云 RDS MySQL：请确认白名单/VPC 通路，SSL 可通过 properties 启用。",
    "rds_postgresql": "阿里云 RDS PostgreSQL：请确认白名单/VPC 通路，SSL 可通过 sslmode=require 启用。",
    "polardb_mysql": "PolarDB MySQL：兼容 MySQL 协议；加密列可按企业环境切换 EncJDBC。",
    "polardb_postgresql": "PolarDB PostgreSQL/Oracle 兼容：可按 JDK 版本使用 polardb-jdbc16/17/18.jar。",
    "analyticdb_mysql": "AnalyticDB MySQL 版：兼容 MySQL 协议，适合分析型 SQL 查询。",
    "analyticdb_postgresql": "AnalyticDB PostgreSQL/Greenplum 版：兼容 PostgreSQL/Greenplum JDBC 协议。",
    "maxcompute": "MaxCompute/ODPS：取数优先使用 ODPS SQL，结果再交给 Python/R 分析。",
    "dataworks": "DataWorks：通过 OpenAPI 做项目/调度/血缘集成，不直接作为 SQL 查询库。",
}


def get_db_protocol_type(db_type: Optional[str]) -> str:
    normalized_type = normalize_db_type(db_type)
    return DB_PROTOCOL_TYPES.get(normalized_type, normalized_type)


def _parse_connection_properties(config: Optional[dict]) -> Dict[str, str]:
    if not isinstance(config, dict):
        return {}
    raw = config.get("properties") or config.get("jdbc_properties") or config.get("extra") or {}
    if isinstance(raw, dict):
        return {str(k).strip(): str(v).strip() for k, v in raw.items() if str(k).strip() and str(v).strip()}
    text_value = str(raw or "").strip()
    if not text_value:
        return {}
    parsed: Dict[str, str] = {}
    for part in re.split(r"[\n;&]+", text_value):
        item = part.strip()
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key and value:
            parsed[key] = value
    return parsed


def _coerce_bool_property(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on", "require", "required"}


def normalize_db_type(db_type: Optional[str]) -> str:
    normalized = str(db_type or "").strip().lower()
    if not normalized:
        raise ValueError("缺少 db_type，请选择数据库类型")
    resolved = DB_TYPE_ALIASES.get(normalized)
    if not resolved:
        supported = ", ".join(sorted(set(DB_TYPE_ALIASES.values())))
        raise ValueError(f"不支持的数据库类型: {db_type}。支持: {supported}")
    return resolved


def build_db_context_cache_key(db_type: Optional[str], config: Optional[dict]) -> str:
    normalized_type = normalize_db_type(db_type)
    config = config or {}

    payload: Dict[str, Any] = {
        "db_type": normalized_type,
        "database": str(config.get("database", "") or "").strip(),
    }
    if normalized_type == "sqlite":
        payload["database_path"] = str(config.get("database", "") or "").strip()
    else:
        payload.update(
            {
                "host": str(config.get("host", "localhost") or "localhost").strip() or "localhost",
                "port": str(config.get("port", "") or "").strip(),
                "user": str(config.get("user", "") or "").strip(),
            }
        )

    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def build_db_url(db_type: str, config: dict) -> str:
    """构建 SQLAlchemy 连接字符串（使用 URL.create，避免特殊字符导致解析错误）"""
    db_type = normalize_db_type(db_type)
    protocol_type = get_db_protocol_type(db_type)
    config = config or {}
    properties = _parse_connection_properties(config)

    if db_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError(f"{db_type} 使用专用驱动，不支持 SQLAlchemy URL")

    if db_type == "sqlite":
        database = str(config.get("database", "")).strip()
        if not database:
            raise ValueError("SQLite 连接需要提供数据库文件路径")
        if database == ":memory:":
            return "sqlite:///:memory:"
        return URL.create(drivername="sqlite", database=database).render_as_string(hide_password=False)

    if db_type not in DB_DRIVER_NAMES:
        raise ValueError(f"数据库类型 {db_type} 尚不支持 SQLAlchemy 驱动，请安装对应驱动包")

    drivername = DB_DRIVER_NAMES[db_type]
    host = str(config.get("host", "localhost") or "localhost").strip() or "localhost"
    database = str(config.get("database", "")).strip()
    if not database:
        raise ValueError("请填写数据库名称")

    port_raw = str(config.get("port", "") or "").strip()
    if port_raw:
        if not port_raw.isdigit():
            raise ValueError("端口必须为数字")
        port = int(port_raw)
    else:
        port = DB_DEFAULT_PORTS.get(db_type)

    user = str(config.get("user", "") or "").strip() or None
    password_raw = config.get("password", None)
    password = None if password_raw in (None, "") else str(password_raw)
    query: Dict[str, str] = {}
    if protocol_type == "mysql":
        query["charset"] = properties.get("charset") or "utf8mb4"
    if protocol_type == "postgresql" and _coerce_bool_property(properties.get("ssl") or properties.get("useSSL")):
        query["sslmode"] = properties.get("sslmode") or "require"
    for key, value in properties.items():
        if key in {"connectionTimeout", "connect_timeout", "timeout", "useSSL", "ssl", "sslmode", "charset"}:
            continue
        if key.startswith("jdbc_") or key.startswith("driver"):
            continue
        query.setdefault(key, value)

    return URL.create(
        drivername=drivername,
        username=user,
        password=password,
        host=host,
        port=port,
        database=database,
        query=query or None,
    ).render_as_string(hide_password=False)


def build_db_engine(db_type: str, config: dict):
    db_type = normalize_db_type(db_type)
    protocol_type = get_db_protocol_type(db_type)
    properties = _parse_connection_properties(config)
    if db_type in _NON_SQLALCHEMY_TYPES:
        raise ValueError(f"{db_type} 使用专用驱动（如 pyodps / pymongo），请使用对应连接函数")
    url = build_db_url(db_type, config)

    connect_args = {}
    timeout_value = properties.get("connect_timeout") or properties.get("connectionTimeout") or properties.get("timeout")
    try:
        connect_timeout = max(1, int(float(timeout_value) / 1000)) if timeout_value and float(timeout_value) > 1000 else max(1, int(timeout_value)) if timeout_value else 5
    except Exception:
        connect_timeout = 5
    if protocol_type in ("mysql", "postgresql"):
        connect_args["connect_timeout"] = connect_timeout
    elif protocol_type == "mssql":
        connect_args["login_timeout"] = 5
    if protocol_type == "mysql" and _coerce_bool_property(properties.get("ssl") or properties.get("useSSL")):
        connect_args.setdefault("ssl", {})

    engine_kwargs = {"pool_pre_ping": True}
    if connect_args:
        engine_kwargs["connect_args"] = connect_args
    return create_engine(url, **engine_kwargs)


def list_accessible_databases(db_type: str, config: dict) -> List[str]:
    """根据连接信息列出可访问的数据库名称。"""
    normalized_type = normalize_db_type(db_type)
    protocol_type = get_db_protocol_type(normalized_type)
    config = config or {}

    if normalized_type == "sqlite":
        database = str(config.get("database", "")).strip()
        if not database:
            raise ValueError("SQLite 模式下请先填写数据库文件路径")
        return [database]

    # MaxCompute：项目即"数据库"，直接返回 project 名称
    if normalized_type == "maxcompute":
        odps_client = _build_maxcompute_client(config)
        project = str(odps_client.project or config.get("database") or "").strip()
        return [project] if project else []

    if normalized_type == "dataworks":
        project = str(config.get("project") or config.get("database") or "").strip()
        return [project] if project else []

    # MongoDB：列出所有数据库名称
    if normalized_type == "mongodb":
        try:
            import pymongo  # type: ignore
        except ImportError:
            raise ImportError("缺少 MongoDB 驱动，请安装 `pymongo` 后重试")
        host = str(config.get("host", "localhost") or "localhost").strip()
        port = int(str(config.get("port", "") or "").strip() or 27017)
        user = str(config.get("user", "") or "").strip() or None
        password = config.get("password") or None
        auth_source = str(config.get("auth_source", "") or "admin").strip()
        uri = f"mongodb://{host}:{port}/"
        client_kwargs: Dict[str, Any] = {"serverSelectionTimeoutMS": 5000}
        if user and password:
            client_kwargs["username"] = user
            client_kwargs["password"] = str(password)
            client_kwargs["authSource"] = auth_source
        client = pymongo.MongoClient(uri, **client_kwargs)
        try:
            names = client.list_database_names()
            return [n for n in names if n not in ("admin", "config", "local")]
        finally:
            client.close()

    host = str(config.get("host", "localhost") or "localhost").strip() or "localhost"
    user = str(config.get("user", "") or "").strip() or None
    password_raw = config.get("password", None)
    password = None if password_raw in (None, "") else str(password_raw)

    port_raw = str(config.get("port", "") or "").strip()
    if port_raw:
        if not port_raw.isdigit():
            raise ValueError("端口必须为数字")
        port = int(port_raw)
    else:
        port = DB_DEFAULT_PORTS.get(normalized_type)

    def _create_engine_for_db(database_name: Optional[str]):
        properties = _parse_connection_properties(config)
        query: Dict[str, str] = {}
        if protocol_type == "mysql":
            query["charset"] = properties.get("charset") or "utf8mb4"
        if protocol_type == "postgresql" and _coerce_bool_property(properties.get("ssl") or properties.get("useSSL")):
            query["sslmode"] = properties.get("sslmode") or "require"
        url = URL.create(
            drivername=DB_DRIVER_NAMES[normalized_type],
            username=user,
            password=password,
            host=host,
            port=port,
            database=database_name,
            query=query or None,
        )
        connect_args = {}
        if protocol_type in ("mysql", "postgresql"):
            connect_args["connect_timeout"] = 5
        elif protocol_type == "mssql":
            connect_args["login_timeout"] = 5
        kwargs: Dict[str, Any] = {"pool_pre_ping": True}
        if connect_args:
            kwargs["connect_args"] = connect_args
        return create_engine(url, **kwargs)

    if protocol_type == "postgresql":
        candidates = []
        configured_db = str(config.get("database", "") or "").strip()
        if configured_db:
            candidates.append(configured_db)
        candidates.extend(["postgres", "template1"])
        seen = set()
        dedup_candidates = []
        for item in candidates:
            if item and item not in seen:
                dedup_candidates.append(item)
                seen.add(item)

        last_error: Optional[Exception] = None
        for db_name in dedup_candidates:
            engine = None
            try:
                engine = _create_engine_for_db(db_name)
                with engine.connect() as conn:
                    rows = conn.execute(
                        text(
                            "SELECT datname FROM pg_database "
                            "WHERE datistemplate = false AND datallowconn = true "
                            "ORDER BY datname"
                        )
                    ).fetchall()
                names = [str(row[0]) for row in rows if row and row[0]]
                if names:
                    return names
            except Exception as exc:
                last_error = exc
            finally:
                if engine is not None:
                    engine.dispose()

        if configured_db:
            return [configured_db]
        if last_error is not None:
            raise last_error
        raise ValueError("未能获取 PostgreSQL 数据库列表")

    if protocol_type == "mysql":
        engine = None
        try:
            engine = _create_engine_for_db(None)
            with engine.connect() as conn:
                rows = conn.execute(text("SHOW DATABASES")).fetchall()
            names = [str(row[0]) for row in rows if row and row[0]]
            return names
        finally:
            if engine is not None:
                engine.dispose()

    if protocol_type == "mssql":
        engine = None
        admin_db = str(config.get("database", "") or "").strip() or "master"
        try:
            engine = _create_engine_for_db(admin_db)
            with engine.connect() as conn:
                rows = conn.execute(text("SELECT name FROM sys.databases ORDER BY name")).fetchall()
            names = [str(row[0]) for row in rows if row and row[0]]
            return names
        finally:
            if engine is not None:
                engine.dispose()

    # Oracle 无统一的“数据库名列表”语义，回退为当前用户输入值
    configured_db = str(config.get("database", "") or "").strip()
    if configured_db:
        return [configured_db]
    raise ValueError("当前数据库类型暂不支持自动拉取数据库名称，请手动填写数据库名称")


_ODPS_ENDPOINT_DIAGNOSTIC_TIMEOUT = 3.0


def _diagnose_odps_endpoint_error(raw_message: str) -> str:
    """从 ODPS 连接异常中提取 Endpoint 并做容器内 DNS/TCP 探测，生成可直接定位故障层的诊断。

    只探测元数据：域名解析结果与 TCP 端口连通性，不发送任何业务数据或凭据。
    """
    match = re.search(r"https?://[A-Za-z0-9.\-:\[\]]+", raw_message)
    if not match:
        return ""
    try:
        parsed = urlparse(match.group(0).rstrip(".,;，。；)）"))
    except Exception:
        return ""
    host = str(parsed.hostname or "").strip()
    if not host:
        return ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    notes: List[str] = []
    try:
        addr_items = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        addrs: List[str] = []
        for item in addr_items:
            ip = str(item[4][0])
            if ip not in addrs:
                addrs.append(ip)
    except Exception as dns_exc:
        return (
            f"诊断：DNS 解析 {host} 失败（{dns_exc.__class__.__name__}: {str(dns_exc)[:80]}）。"
            "容器内无法解析该域名：请确认宿主机 DNS 可解析后在 /etc/hosts 固定映射，"
            "或 docker run 加 --dns 指定内网 DNS，或改用 --network host"
        )
    notes.append(f"DNS 解析 {host} → {'、'.join(addrs[:3])}")
    tcp_errors: List[str] = []
    for ip in addrs[:2]:
        try:
            with socket.create_connection((ip, port), timeout=_ODPS_ENDPOINT_DIAGNOSTIC_TIMEOUT):
                notes.append(f"TCP {ip}:{port} 可达，网络通路正常；失败发生在 TLS/鉴权/白名单层，请核对 Project 白名单中的 VPC 来源 IP")
                return "诊断：" + "；".join(notes)
        except Exception as tcp_exc:
            tcp_errors.append(f"{ip}:{port} {tcp_exc.__class__.__name__}")
    notes.append(
        f"TCP 连接失败（{'；'.join(tcp_errors)}）。域名可解析但端口不通："
        "请检查宿主机到该网段的路由、麒麟 firewalld 是否拦截 docker0 转发，以及 Endpoint 是否为当前网络可达的私网/VPC 地址"
    )
    return "诊断：" + "；".join(notes)


def _format_db_error_raw(exc: Exception, db_type: Optional[str]) -> str:
    raw_message = str(exc).strip() or exc.__class__.__name__
    # 避免把连接串中的明文密码返回前端
    safe_message = re.sub(r"://([^:/@]+):([^@]+)@", r"://\1:***@", raw_message)
    lower = safe_message.lower()

    try:
        normalized_type = normalize_db_type(db_type)
    except Exception:
        normalized_type = str(db_type or "").strip().lower()

    driver_pkg = DB_DRIVER_PACKAGES.get(normalized_type)
    if driver_pkg and ("no module named" in lower or "can't load plugin" in lower):
        return f"缺少数据库驱动，请安装 `{driver_pkg}` 后重试。原始错误: {safe_message}"
    if "password authentication failed" in lower or "access denied" in lower:
        return "数据库账号或密码错误，请检查连接配置"
    if normalized_type == "maxcompute":
        if ("no module named 'odps'" in lower or 'no module named "odps"' in lower
                or "pip install pyodps" in lower or ("no module named" in lower and "odps" in lower)):
            return (
                "缺少 MaxCompute 驱动 PyODPS。请安装 `pyodps>=0.13.1` 后重试：`pip install pyodps`。"
                "若为内网离线环境，请将 pyodps 与 pyarrow 的 wheel 一并打包后离线安装："
                "`pip install pyodps --no-index --find-links=<离线包目录>`"
            )
        if "invalidaccesskeyid" in lower or "signature" in lower or "accessid" in lower:
            return "ODPS AccessKey ID 或 Secret 校验失败，请检查凭据或服务端环境变量"
        if "project" in lower and ("not exist" in lower or "not found" in lower or "does not exist" in lower):
            return "ODPS Project 不存在或当前账号无权访问"
        if "permission" in lower or "not authorized" in lower or "privilege" in lower:
            return "ODPS 权限不足，请检查 Project、表或元数据读取权限"
        if "tunnel" in lower:
            return "ODPS SQL 已提交但 Tunnel 读取失败；系统会优先回退 Result 接口。若仍失败，请检查 Tunnel Endpoint、结果集权限或关闭强制 InstanceTunnel"
        if "ssl" in lower or "certificate" in lower or "tls" in lower or "handshake" in lower or "cipher" in lower:
            return (
                f"ODPS 连接 TLS/证书校验失败（原始错误: {safe_message[:160]}）。"
                "内网/VPC 私有 Endpoint 常见：请核对 Endpoint 是否应为 http 而非 https、"
                "是否为自签证书，必要时在客户端信任对应 CA 证书"
            )
        if ("getaddrinfo" in lower or "name resolution" in lower or "nodename nor servname" in lower
                or "unknown host" in lower or "could not resolve" in lower or "could not translate host name" in lower):
            return (
                "ODPS Endpoint 域名解析失败：容器内无法解析该域名。"
                "请确认宿主机 DNS 可解析后在容器 /etc/hosts 固定映射，"
                "或 docker run 加 --dns 指定内网 DNS，或改用 --network host"
            )
        if "proxy" in lower or "proxyerror" in lower:
            return (
                "检测到系统代理残留或代理错误：请求可能被代理拦截。"
                "请检查容器内 HTTP_PROXY/HTTPS_PROXY 环境变量与系统代理设置，"
                "内网访问私网 Endpoint 时应关闭代理或加入 no_proxy 白名单"
            )
        if "connection reset" in lower or "connection aborted" in lower or "broken pipe" in lower or "connection closed" in lower:
            return (
                f"ODPS 连接被中断（原始错误: {safe_message[:160]}）。"
                "可能是网络代理残留、TLS 握手失败或服务端主动断开，请检查代理设置与 Endpoint 可达性"
            )
        if "endpoint" in lower or "service" in lower or "connection" in lower or "timed out" in lower or "timeout" in lower:
            message = "ODPS 服务 Endpoint 无法连接，请检查当前容器到私网/VPC Endpoint 的路由、DNS 与白名单"
            diagnosis = _diagnose_odps_endpoint_error(safe_message)
            if diagnosis:
                message = f"{message}。{diagnosis}"
            return f"{message}（原始错误: {safe_message[:200]}）"
    if "connection refused" in lower or "can't connect" in lower:
        return "无法连接到数据库服务，请确认主机、端口和数据库服务状态"
    if "could not translate host name" in lower or "name or service not known" in lower:
        return "数据库主机名无法解析，请检查主机地址配置"
    return safe_message


def _container_name() -> str:
    """返回用户可在宿主机 docker 命令中使用的容器标识（优先容器名，回退 hostname）。"""
    name = str(os.getenv("DEEPANALYZE_CONTAINER_NAME", "") or "").strip()
    if name:
        return name
    try:
        name = socket.gethostname().strip()
    except Exception:
        name = ""
    return name or "deepanalyze-local"


def _extract_endpoint_host_port(raw_message: str) -> Tuple[str, str]:
    """从错误信息中提取目标主机与端口，用于生成 docker 连通性测试命令。"""
    m = re.search(r"https?://([A-Za-z0-9.\-]+)(?::(\d+))?", raw_message or "")
    if m:
        return m.group(1), m.group(2) or ""
    m = re.search(r"(?<![\w.\-])([A-Za-z0-9][A-Za-z0-9.\-]*):(\d{2,5})", raw_message or "")
    if m:
        return m.group(1), m.group(2)
    return "", ""


def _docker_fix_commands(db_type: Optional[str], raw_message: str) -> List[str]:
    """识别容器/宿主机端口与网络衔接类错误，生成可在宿主机终端直接执行的 docker 修复命令。

    返回命令列表（每项为一条可独立粘贴执行的行；以 `#` 开头的行为说明/占位符提示）。
    无法判定错误类型时返回空列表。
    """
    lower = (raw_message or "").lower()
    cname = _container_name()

    # 1) 容器内缺少 MaxCompute 驱动 PyODPS
    if ("no module named 'odps'" in lower or 'no module named "odps"' in lower
            or "pip install pyodps" in lower or ("no module named" in lower and "odps" in lower)):
        return [
            f'docker exec -it {cname} sh -c "python -m pip install \'pyodps>=0.13.1\'"',
            f'# 内网离线环境：先把 pyodps/pyarrow wheel 拷入容器再离线安装',
            f'docker cp <wheel目录> {cname}:/tmp/wheels && docker exec -it {cname} sh -c "python -m pip install --no-index --find-links=/tmp/wheels pyodps"',
        ]

    # 2) DNS 解析失败
    if ("getaddrinfo" in lower or "name resolution" in lower or "nodename nor servname" in lower
            or "unknown host" in lower or "could not resolve" in lower
            or "could not translate host name" in lower or "name or service not known" in lower):
        host, _ = _extract_endpoint_host_port(raw_message)
        cmds: List[str] = []
        if host:
            cmds.append(f'docker exec -it {cname} python -c "import socket; print(socket.gethostbyname(\'{host}\'))"')
            cmds.append(f'# 若容器内解析失败但宿主机可解析，在宿主机执行下面命令把 IP 写入容器 hosts（把 <IP> 换成真实 IP）：')
            cmds.append(f'docker exec -it {cname} sh -c "echo \'<IP> {host}\' >> /etc/hosts"')
        cmds.append('# 或重建容器并追加内网 DNS / 使用宿主机网络：docker run ... --dns <内网DNS> （也可 --network host）')
        return cmds

    # 3) 系统代理残留 / 代理错误
    if "proxy" in lower or "proxyerror" in lower:
        return [
            f'docker exec -it {cname} sh -c "env | grep -i proxy"',
            '# 重建容器前在宿主机清除残留代理，并把本机/内网地址加入 no_proxy：',
            'unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY',
            'export no_proxy="host.docker.internal,localhost,127.0.0.1"',
        ]

    # 4) TLS / 证书校验失败
    if "ssl" in lower or "certificate" in lower or "tls" in lower or "handshake" in lower or "cipher" in lower:
        host, _ = _extract_endpoint_host_port(raw_message)
        cmds: List[str] = []
        if host:
            cmds.append(f'docker exec -it {cname} python -c "import urllib.request; urllib.request.urlopen(\'{host}\', timeout=8)"')
        cmds.append('# 私网/VPC Endpoint：请确认是否应为 http 而非 https，或需在客户端信任对应自签 CA')
        return cmds

    # 5) TCP 端口不通 / 连接被中断 / 超时
    if ("connection refused" in lower or "connection reset" in lower or "connection aborted" in lower
            or "broken pipe" in lower or "connection closed" in lower or "timed out" in lower
            or "timeout" in lower or "can't connect" in lower):
        host, port = _extract_endpoint_host_port(raw_message)
        cmds: List[str] = []
        if host and port:
            cmds.append(f'docker exec -it {cname} python -c "import socket; s=socket.create_connection((\'{host}\',{port}),timeout=6); print(\'TCP_OK\'); s.close()"')
        elif host:
            cmds.append(f'docker exec -it {cname} python -c "import socket; print(socket.gethostbyname(\'{host}\'))"')
        cmds.append('# 检查宿主机防火墙是否拦截容器网段(docker0)到目标网段的转发：')
        cmds.append('sudo firewall-cmd --list-all 2>/dev/null || sudo iptables -L -n | head -40')
        return cmds

    return []


def format_db_error(exc: Exception, db_type: Optional[str]) -> str:
    """格式化数据库错误，并在命中容器/宿主机网络衔接问题时附带可直接执行的 docker 修复命令。

    修复命令以 `[[DOCKER_FIX]] ... [[/DOCKER_FIX]]` 标记附加在诊断文本末尾，供前端解析后
    一键复制到剪贴板，用户粘贴到宿主机终端即可执行。
    """
    message = _format_db_error_raw(exc, db_type)
    try:
        commands = _docker_fix_commands(db_type, str(exc) or "")
    except Exception:
        commands = []
    if not commands:
        return message
    block = "\n\n[[DOCKER_FIX]]\n" + "\n".join(commands) + "\n[[/DOCKER_FIX]]"
    return message + block


# ========== MaxCompute / ODPS 专用连接器（引用下方 _escape_md_cell）==========

def _build_maxcompute_client(config: dict):
    """构建 PyODPS ODPS 客户端。字段映射：host→endpoint, database→project, user→access_id, password→access_key"""
    try:
        from odps import ODPS  # type: ignore
    except ImportError:
        raise ImportError("缺少 MaxCompute 驱动，请安装 `pyodps` 后重试：pip install pyodps")

    # 支持显式字段名，也兼容通用 host/database/user/password 映射
    properties = _parse_connection_properties(config)
    endpoint = str(config.get("endpoint") or config.get("host") or "").strip()
    project = str(config.get("project") or config.get("database") or "").strip()
    use_env_credentials = _coerce_bool_property(config.get("use_env_credentials") or properties.get("use_env_credentials"))
    access_id = str(
        (os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID") or os.getenv("ODPS_ACCESS_ID") or "")
        if use_env_credentials else (config.get("access_id") or config.get("user") or "")
    ).strip()
    access_key = str(
        (os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET") or os.getenv("ODPS_ACCESS_KEY") or "")
        if use_env_credentials else (config.get("access_key") or config.get("password") or "")
    ).strip()
    tunnel_endpoint = str(config.get("tunnel_endpoint") or properties.get("tunnel_endpoint") or "").strip()
    logview_host = str(config.get("logview_host") or properties.get("logview_host") or "").strip()
    quota_name = str(config.get("quota_name") or properties.get("quota_name") or "").strip()

    if not endpoint:
        raise ValueError("MaxCompute 连接需要提供 Endpoint 地址（如 https://service.cn-hangzhou.maxcompute.aliyun.com/api）")
    if not project:
        raise ValueError("MaxCompute 连接需要提供 Project 名称")
    if not access_id:
        raise ValueError("MaxCompute 连接需要提供 Access Key ID")
    if not access_key:
        raise ValueError("MaxCompute 连接需要提供 Access Key Secret")

    odps_kwargs: Dict[str, Any] = {"endpoint": endpoint}
    if tunnel_endpoint:
        odps_kwargs["tunnel_endpoint"] = tunnel_endpoint
    if logview_host:
        odps_kwargs["logview_host"] = logview_host
    if quota_name:
        odps_kwargs["quota_name"] = quota_name
    schema_name = str(config.get("schema") or properties.get("schema") or "").strip()
    if schema_name:
        odps_kwargs["schema"] = schema_name
    return ODPS(access_id, access_key, project, **odps_kwargs)


def _maxcompute_schema_name(config: dict) -> str:
    properties = _parse_connection_properties(config)
    return str(config.get("schema") or properties.get("schema") or "").strip()


def _maxcompute_reader_preference(config: dict) -> Optional[bool]:
    """Return an explicit reader choice, leaving PyODPS automatic mode as default."""
    properties = _parse_connection_properties(config)
    raw = config.get("use_instance_tunnel")
    if raw is None:
        raw = properties.get("use_instance_tunnel") or properties.get("instanceTunnel")
    if raw is not None and str(raw).strip() != "":
        return _coerce_bool_property(raw)
    if str(config.get("tunnel_endpoint") or properties.get("tunnel_endpoint") or "").strip():
        return True
    return None


def _maxcompute_table_object(client: Any, table_name: str, schema_name: str = "") -> Any:
    return client.get_table(table_name, **({"schema": schema_name} if schema_name else {}))


def _maxcompute_table_schema(table: Any) -> Any:
    return getattr(table, "table_schema", None) or getattr(table, "schema", None)


def _maxcompute_columns(client: Any, table_name: str, schema_name: str = "") -> Tuple[Any, ...]:
    schema = _maxcompute_table_schema(_maxcompute_table_object(client, table_name, schema_name))
    return tuple(getattr(schema, "columns", ()) or ())


def _maxcompute_partition_names(client: Any, table_name: str, schema_name: str = "") -> set:
    schema = _maxcompute_table_schema(_maxcompute_table_object(client, table_name, schema_name))
    return {str(getattr(item, "name", "") or "").strip() for item in (getattr(schema, "partitions", ()) or ())}


def _maxcompute_read_rows(client: Any, sql: str, config: dict, max_rows: int) -> Any:
    instance = client.execute_sql(sql, hints=build_maxcompute_sql_hints(config))
    return read_maxcompute_instance_rows(
        instance, max_rows=max_rows, prefer_tunnel=_maxcompute_reader_preference(config),
    )


def _build_dataworks_client(config: dict):
    """构建 DataWorks OpenAPI 客户端。字段映射：host/region→region_id, user→access_id, password→access_key。"""
    try:
        from aliyunsdkcore.client import AcsClient  # type: ignore
    except ImportError:
        raise ImportError(
            "缺少 DataWorks OpenAPI SDK，请安装 `aliyun-python-sdk-core` 和 `aliyun-python-sdk-dataworks-public` 后重试"
        )

    region_id = str(config.get("region") or config.get("region_id") or config.get("host") or "").strip()
    access_id = str(config.get("access_id") or config.get("user") or "").strip()
    access_key = str(config.get("access_key") or config.get("password") or "").strip()
    if not region_id:
        raise ValueError("DataWorks 连接需要提供 Region ID（如 cn-hangzhou）")
    if not access_id:
        raise ValueError("DataWorks 连接需要提供 Access Key ID")
    if not access_key:
        raise ValueError("DataWorks 连接需要提供 Access Key Secret")
    return AcsClient(access_id, access_key, region_id)


def _test_dataworks_connection(config: dict) -> str:
    client = _build_dataworks_client(config)
    project_name = str(config.get("project") or config.get("database") or "").strip()
    try:
        from aliyunsdkdataworks_public.request.v20200518.ListProjectsRequest import ListProjectsRequest  # type: ignore

        request = ListProjectsRequest()
        request.set_accept_format("json")
        request.set_PageSize(1)
        response = client.do_action_with_exception(request)
        payload = json.loads(response.decode("utf-8") if isinstance(response, (bytes, bytearray)) else str(response))
        total = payload.get("PagingInfo", {}).get("TotalCount") or payload.get("TotalCount") or 0
        return f"DataWorks OpenAPI 连接成功，可访问项目数: {total}"
    except ImportError:
        raise ImportError("缺少 DataWorks Public SDK，请安装 `aliyun-python-sdk-dataworks-public` 后重试")
    except Exception as exc:
        if project_name:
            return f"DataWorks OpenAPI 客户端已创建，项目 {project_name} 需在 DataWorks 控制台进一步确认权限。SDK 返回: {str(exc)[:160]}"
        raise


def _build_dataworks_context_snapshot(config: dict) -> Dict[str, Any]:
    project = str(config.get("project") or config.get("database") or "").strip()
    region_id = str(config.get("region") or config.get("region_id") or config.get("host") or "").strip()
    source_label = f"dataworks@{region_id or 'region'}" + (f"/{project}" if project else "")
    lines = [
        "# DataWorks 集成上下文快照",
        f"- 数据源: {source_label}",
        f"- Region: {region_id or '-'}",
        f"- Project: {project or '未指定'}",
        f"- 导入时间: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 集成能力",
        "- 可通过 DataWorks OpenAPI 接入项目、调度任务、数据集成任务与血缘信息。",
        "- 与 MaxCompute 配合时，取数仍应优先使用 MaxCompute SQL，再进入 Python/R 分析。",
        "- 私有内网部署前需确认 DataWorks 企业专属版/VPC 访问通路或改用离线数据导出。",
    ]
    return {
        "source_label": source_label,
        "database": project,
        "table_count": 0,
        "column_count": 0,
        "relationship_count": 0,
        "tables": [],
        "relationships": [],
        "summary": f"{source_label} 已记录为 DataWorks API 集成来源",
        "context_text": "\n".join(lines).strip(),
        "capabilities": ["projects", "scheduling", "data_integration", "lineage"],
    }


def _build_dataworks_schema_graph(config: dict) -> Dict[str, Any]:
    snapshot = _build_dataworks_context_snapshot(config)
    return {
        "source_label": snapshot["source_label"],
        "db_type": "dataworks",
        "database": snapshot.get("database", ""),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tables": [],
        "relationships": [],
        "domain_groups": [],
        "large_graph": False,
        "lineage_provider": "dataworks_openapi",
        "summary": snapshot["summary"],
    }


_ODPS_MAX_TABLES = 300  # 单次 LLM 上下文/关系图的详细结构上限；表发现与全量同步不受此限制
_CURRENT_KNOWLEDGE_MAX_TABLES = int(
    os.getenv("DEEPANALYZE_CURRENT_KNOWLEDGE_MAX_TABLES", "20000")
)  # 「当前可用数据知识」全量读取的表数上限（默认 20000，可环境变量覆盖）


def _build_maxcompute_context_snapshot(config: dict) -> Dict[str, Any]:
    """为 MaxCompute Project 构建上下文快照，替代 SQLAlchemy inspect 路径。"""
    odps_client = _build_maxcompute_client(config)
    project = str(odps_client.project or config.get("database") or "").strip()
    endpoint = str(config.get("endpoint") or config.get("host") or "").strip()
    source_label = f"maxcompute@{project}"

    lines: List[str] = [
        "# MaxCompute 数据库知识库上下文快照",
        f"- 数据源: {source_label}",
        f"- Project: {project}",
        f"- 导入时间: {datetime.now().isoformat(timespec='seconds')}",
        "",
    ]

    table_records: List[Dict[str, Any]] = []
    schema_name = _maxcompute_schema_name(config)
    physical_names = maxcompute_all_table_names(odps_client, schema=schema_name)
    total_tables = len(physical_names)
    total_columns = 0
    truncated_tables = False

    try:
        for table_name in physical_names[:_ODPS_MAX_TABLES]:

            try:
                table_obj = _maxcompute_table_object(odps_client, table_name, schema_name)
                table_schema = _maxcompute_table_schema(table_obj)
                columns = list(getattr(table_schema, "columns", ()) or ())
                try:
                    partition_fields = {str(p.name).strip() for p in (getattr(table_schema, "partitions", ()) or [])}
                except Exception:
                    partition_fields = set()
            except Exception:
                columns = []
                partition_fields = set()

            total_columns += len(columns)
            table_comment = ""
            try:
                table_comment = _maxcompute_comment(table_obj)
            except Exception:
                pass

            lines.append(f"## 表: {table_name}")
            if table_comment:
                lines.append(f"- 表定义/说明: {table_comment}")
            lines.append(f"- 字段数量: {len(columns)}")

            table_record: Dict[str, Any] = {
                "schema": "",
                "name": table_name,
                "table_name": table_name,
                "row_count": None,
                "column_count": len(columns),
                "table_comment": table_comment,
                "business_domain": _infer_table_business_domain(table_name),
                "table_kind": _classify_table_kind(table_name, columns),
                "importance_score": _table_importance_score(table_name, None, columns, 0),
                "columns": [],
                "relationships": [],
            }

            if columns:
                lines.append("| 字段名 | 数据类型 | 可空 | 字段定义/说明 | 分区键 |")
                lines.append("| --- | --- | --- | --- | --- |")
                for col in columns:
                    col_name = str(col.name or "").strip()
                    col_type = str(col.type or "").strip()
                    col_comment = _escape_md_cell(col.comment or "")
                    is_part = "是" if col_name in partition_fields else "-"
                    lines.append(f"| {_escape_md_cell(col_name)} | {col_type} | 是 | {col_comment} | {is_part} |")
                    table_record["columns"].append({
                        "name": col_name,
                        "type": col_type,
                        "nullable": True,
                        "default": "",
                        "definition": str(col.comment or ""),
                        "is_pk": False,
                        "is_partition": col_name in partition_fields,
                    })
            lines.append("")
            table_records.append(table_record)
    except Exception as list_exc:
        lines.append(f"- 无法列出全部表: {str(list_exc)}")

    truncated_tables = total_tables > _ODPS_MAX_TABLES
    if truncated_tables:
        lines.append(f"*(已达 {_ODPS_MAX_TABLES} 张表上限，更多表请在 MaxCompute 控制台查看)*\n")

    lines.insert(3, f"- 表数量: {total_tables}{'（已截断）' if truncated_tables else ''}")
    lines.insert(4, f"- 字段总数: {total_columns}")
    lines.insert(5, "- 关系总数: 0（MaxCompute 无显式外键）")

    domain_groups = _build_domain_groups(table_records)
    return {
        "source_label": source_label,
        "database": project,
        "table_count": total_tables,
        "loaded_table_count": len(table_records),
        "column_count": total_columns,
        "relationship_count": 0,
        "tables": table_records,
        "relationships": [],
        "domain_groups": domain_groups,
        "large_graph": bool(truncated_tables or total_tables >= 100),
        "metadata_strategy": "maxcompute_batch_metadata",
        "physical_table_names": list(physical_names),
        "summary": f"{source_label} 共 {total_tables} 张表；已加载前 {len(table_records)} 张表的 {total_columns} 个字段",
        "context_text": "\n".join(lines).strip(),
    }


def _build_maxcompute_schema_graph(config: dict) -> Dict[str, Any]:
    """为 MaxCompute Project 构建关系图元数据，替代 SQLAlchemy inspect 路径。"""
    odps_client = _build_maxcompute_client(config)
    project = str(odps_client.project or config.get("database") or "").strip()
    source_label = f"maxcompute@{project}"

    tables: List[Dict[str, Any]] = []
    schema_name = _maxcompute_schema_name(config)
    physical_names = maxcompute_all_table_names(odps_client, schema=schema_name)
    truncated_tables = len(physical_names) > _ODPS_MAX_TABLES

    try:
        for table_name in physical_names[:_ODPS_MAX_TABLES]:
            table_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", table_name).strip("_")

            try:
                table_obj = _maxcompute_table_object(odps_client, table_name, schema_name)
                table_schema = _maxcompute_table_schema(table_obj)
                cols = list(getattr(table_schema, "columns", ()) or ())
                try:
                    partition_fields = {str(p.name).strip() for p in (getattr(table_schema, "partitions", ()) or [])}
                except Exception:
                    partition_fields = set()
            except Exception:
                cols = []
                partition_fields = set()

            table_columns = []
            for col in cols:
                col_name = str(col.name or "").strip()
                table_columns.append({
                    "name": col_name,
                    "type": str(col.type or ""),
                    "nullable": True,
                    "default": "",
                    "definition": str(col.comment or ""),
                    "is_pk": False,
                    "is_partition": col_name in partition_fields,
                })

            tables.append({
                "id": table_id,
                "schema": "",
                "name": table_name,
                "display_name": table_name,
                "row_count": None,
                "column_count": len(table_columns),
                "business_domain": _infer_table_business_domain(table_name),
                "table_kind": _classify_table_kind(table_name, table_columns),
                "importance_score": _table_importance_score(table_name, None, table_columns, 0),
                "columns": table_columns,
            })
    except Exception:
        pass

    domain_groups = _build_domain_groups(tables)
    return {
        "source_label": source_label,
        "db_type": "maxcompute",
        "database": project,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tables": tables,
        "total_table_count": len(physical_names),
        "relationships": [],
        "truncated": truncated_tables,
        "domain_groups": domain_groups,
        "large_graph": bool(truncated_tables or len(tables) >= 100),
        "metadata_strategy": "maxcompute_batch_metadata",
        "render_limit_hint": 120,
        "summary": f"{source_label} 共 {len(physical_names)} 张表，关系图加载 {len(tables)} 张{'（已截断）' if truncated_tables else ''}",
    }


def _build_current_database_knowledge(config: Dict[str, Any]) -> Dict[str, Any]:
    """读取当前账号 + Project 空间下所有表的数据字段信息，形成『当前可用数据知识』。

    与离线业务知识库/关系图快照独立：这里只做最朴素的数据库元数据枚举
    （表名、字段名、类型、注释、是否分区键），不做业务域推断，也独立存储，
    是「直接面向当前数据库、最确定能用」的一份字段级知识。
    """
    odps_client = _build_maxcompute_client(config)
    project = str(odps_client.project or config.get("database") or "").strip()
    endpoint = str(config.get("endpoint") or config.get("host") or "").strip()
    schema_name = _maxcompute_schema_name(config)

    physical_names = maxcompute_all_table_names(odps_client, schema=schema_name)
    total_tables = len(physical_names)
    truncated = total_tables > _CURRENT_KNOWLEDGE_MAX_TABLES

    tables: List[Dict[str, Any]] = []
    total_columns = 0
    failed_tables = 0
    for table_name in physical_names[:_CURRENT_KNOWLEDGE_MAX_TABLES]:
        try:
            table_obj = _maxcompute_table_object(odps_client, table_name, schema_name)
            table_schema = _maxcompute_table_schema(table_obj)
            cols = list(getattr(table_schema, "columns", ()) or ())
            try:
                partition_fields = {str(p.name).strip() for p in (getattr(table_schema, "partitions", ()) or [])}
            except Exception:
                partition_fields = set()
            table_comment = _maxcompute_comment(table_obj)
        except Exception as table_exc:
            failed_tables += 1
            tables.append({
                "name": table_name,
                "comment": "",
                "column_count": 0,
                "columns": [],
                "error": f"读取失败：{_format_db_error_raw(table_exc, 'maxcompute')}",
            })
            continue

        col_records = []
        for col in cols:
            col_name = str(col.name or "").strip()
            col_records.append({
                "name": col_name,
                "type": str(col.type or "").strip(),
                "comment": str(col.comment or "").strip(),
                "is_partition": col_name in partition_fields,
            })
        total_columns += len(col_records)
        tables.append({
            "name": table_name,
            "comment": table_comment,
            "column_count": len(col_records),
            "columns": col_records,
        })

    loaded_table_count = len(tables) - failed_tables
    return {
        "source_label": f"maxcompute@{project}",
        "db_type": "maxcompute",
        "project": project,
        "endpoint": endpoint,
        "schema": schema_name,
        "refreshed_at": datetime.now().isoformat(timespec="seconds"),
        "table_count": total_tables,
        "loaded_table_count": loaded_table_count,
        "failed_table_count": failed_tables,
        "column_count": total_columns,
        "truncated": truncated,
        "max_tables": _CURRENT_KNOWLEDGE_MAX_TABLES,
        "tables": tables,
    }


def _execute_sql_maxcompute(
    sql: str,
    workspace_dir: str,
    db_source: Dict[str, Any],
    max_rows: int = 50000,
    timeout_sec: int = 300,
) -> str:
    """通过 PyODPS 在 MaxCompute 上执行只读 SQL 并落盘。"""
    from sql_dataset_artifacts import materialize_sql_dataset, render_sql_preview, sql_artifact_notes

    config = db_source.get("config") if isinstance(db_source.get("config"), dict) else {}
    source_label = str(db_source.get("label") or db_source.get("id") or "maxcompute")

    try:
        odps_client = _build_maxcompute_client(config)
        started_at = time_module.time()

        result = _maxcompute_read_rows(odps_client, sql, config, max_rows)
        columns = list(result.columns)
        rows = [tuple(record.get(column) for column in columns) for record in result.rows]
        truncated = result.truncated

        elapsed_ms = int((time_module.time() - started_at) * 1000)
        generated_dir = Path(workspace_dir) / "generated"
        generated_dir.mkdir(parents=True, exist_ok=True)
        safe_source = re.sub(r"[^A-Za-z0-9_.-]+", "_", source_label).strip("_") or "maxcompute"
        output_path = uniquify_path(
            generated_dir / f"sql_result_{safe_source}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.parquet"
        )
        artifact = materialize_sql_dataset(
            rows, columns, output_path, source_id=db_source.get("id", source_label),
            dialect="maxcompute", sql=sql, truncated=truncated,
        )
        output_path = Path(artifact["output_path"])

        preview_text, preview_note, _preview_stats = render_sql_preview(columns, rows)
        if truncated:
            preview_note += f" 行数达到上限，仅物化前 {len(rows)} 行；需要完整明细时请先用更窄条件、聚合或分页 SQL 继续取数。"
        column_text = ", ".join(map(str, columns)) if columns else "(none)"

        return (
            f"[SQL OK] source={source_label}, dialect=maxcompute, rows={len(rows)}, "
            f"columns={len(columns)}, truncated={str(truncated).lower()}, duration_ms={elapsed_ms}, "
            f"sql_notes=reader:{result.reader_mode},tunnel_fallback:{str(result.tunnel_fallback).lower()}\n"
            f"[SQL Output] generated/{output_path.name}\n"
            f"{sql_artifact_notes(artifact)}"
            f"[SQL Columns] {column_text}\n"
            f"[SQL Preview Note] {preview_note}\n"
            f"[SQL Preview]\n{preview_text}"
        )
    except Exception as exc:
        return f"[SQL Error]: {str(exc)}"


# ========== 表目录：全部表名与字段名的本地索引，按字段名初判候选表 ==========

TABLE_CATALOG_ENABLED = str(os.getenv("DEEPANALYZE_TABLE_CATALOG", "1")).strip().lower() not in ("0", "false", "off", "no")
# 默认只接管 MaxCompute；关系型数据库源继续走原有上下文，需要时用环境变量打开，例如 maxcompute,postgresql。
TABLE_CATALOG_TYPES = frozenset(
    item.strip().lower() for item in os.getenv("DEEPANALYZE_TABLE_CATALOG_TYPES", "maxcompute").split(",") if item.strip()
)
TABLE_CATALOG_BATCH_METADATA = str(os.getenv("DEEPANALYZE_TABLE_CATALOG_BATCH_METADATA", "1")).strip().lower() not in (
    "0", "false", "off", "no",
)
try:
    TABLE_CATALOG_BATCH_ROWS = max(1, int(os.getenv("DEEPANALYZE_TABLE_CATALOG_BATCH_ROWS", "3000000") or 0))
except ValueError:
    TABLE_CATALOG_BATCH_ROWS = 3_000_000
TABLE_CATALOG_SERVICE = TableCatalogService(log=lambda message: print(f"[table-catalog] {message}"))
TABLE_CATALOG_MESSAGES = {
    "ready": "表目录已按字段名初判候选表",
    "building": "表目录的字段名仍在后台补齐，本轮按已知字段初判",
    "unavailable": "表目录正在后台建立，本轮保留原分析流程",
    "error": "表目录装配失败，保留原分析流程",
    "disabled": "表目录未启用，保留原分析流程",
}


def _maxcompute_catalog_record_value(record: Any, name: str) -> Any:
    try:
        return record[name]
    except Exception:
        try:
            return getattr(record, name)
        except Exception:
            return None


def _maxcompute_table_catalog_readers(source: Dict[str, Any]) -> IndexReaders:
    """表目录读取 MaxCompute 元数据的方式：表名清单、单表字段、批量元数据查询。只读元数据，不取业务数据。"""
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    schema_name = _maxcompute_schema_name(config)
    local = threading.local()

    def client() -> Any:
        existing = getattr(local, "client", None)
        if existing is None:
            existing = _build_maxcompute_client(config)
            local.client = existing
        return existing

    def list_names() -> Tuple[str, ...]:
        return maxcompute_all_table_names(client(), schema=schema_name)

    def read_structure(name: str) -> Dict[str, Any]:
        table = _maxcompute_table_object(client(), name, schema_name)
        schema = _maxcompute_table_schema(table)
        try:
            partitions = {str(item.name).strip() for item in (getattr(schema, "partitions", ()) or ())}
        except Exception:
            partitions = set()
        columns = [
            {"name": str(column.name or ""), "type": str(column.type or ""), "comment": str(column.comment or ""),
             "is_partition": str(column.name or "") in partitions}
            for column in (getattr(schema, "columns", ()) or ())
        ]
        structure: Dict[str, Any] = {"comment": _maxcompute_comment(table), "columns": columns}
        for attribute, key in (("size", "size"), ("last_data_modified_time", "modified")):
            try:
                value = getattr(table, attribute, None)
            except Exception:
                value = None
            if value:
                structure[key] = value
        return structure

    def iter_query_rows(sql: str, max_rows: int):
        """逐条产出查询结果，不在内存里攒全部行；读取方式与 _maxcompute_read_rows 一致，失败时回退。"""
        hints = {**build_maxcompute_sql_hints(config), "odps.namespace.schema": "true"}
        instance = client().execute_sql(sql, hints=hints)
        preference = _maxcompute_reader_preference(config)
        attempts = (
            (({"tunnel": True, "limit": True},), ({"tunnel": False},)) if preference is True else
            (({"tunnel": False},),) if preference is False else
            (({},), ({"tunnel": False},))
        )
        first_error: Optional[Exception] = None
        for (kwargs,) in attempts:
            try:
                with instance.open_reader(**dict(kwargs)) as reader:
                    for index, record in enumerate(reader):
                        if index >= max_rows:
                            return
                        yield record
                    return
            except Exception as exc:
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise first_error

    def batch_read(names: Sequence[str]) -> Dict[str, Any]:
        """用一条元数据查询批量取全项目的字段名。

        先试租户级 SYSTEM_CATALOG.INFORMATION_SCHEMA，再试项目级 Information_Schema；两者都要项目已授权，
        是否可用以实机为准。结果由调用方与逐张直读的抽查表核对，不一致就丢弃。
        """
        project = str(config.get("project") or config.get("database") or "").strip()
        if not project:
            raise ValueError("MaxCompute 连接缺少 Project 名称")
        quoted = project.replace("'", "''")
        wanted = {str(name) for name in names}
        structures: Dict[str, Dict[str, Any]] = {}
        variants = (
            ("tenant", "SYSTEM_CATALOG.INFORMATION_SCHEMA.columns", "SYSTEM_CATALOG.INFORMATION_SCHEMA.tables",
             f"table_catalog = '{quoted}'"),
            ("project", "Information_Schema.columns", "Information_Schema.tables", f"table_schema = '{quoted}'"),
        )
        columns_sql = (
            "SELECT table_name, column_name, data_type, column_comment, is_partition_key, ordinal_position "
            "FROM {view} WHERE {scope}"
        )
        last_error: Optional[Exception] = None
        tables_view = ""
        for level, view, tables_view, scope in variants:
            try:
                for record in iter_query_rows(columns_sql.format(view=view, scope=scope), TABLE_CATALOG_BATCH_ROWS):
                    table_name = str(_maxcompute_catalog_record_value(record, "table_name") or "").strip()
                    if table_name not in wanted:
                        continue
                    column_name = str(_maxcompute_catalog_record_value(record, "column_name") or "").strip()
                    if not column_name:
                        continue
                    structure = structures.setdefault(table_name, {"comment": "", "columns": []})
                    flag = _maxcompute_catalog_record_value(record, "is_partition_key")
                    try:
                        position = int(_maxcompute_catalog_record_value(record, "ordinal_position") or 0)
                    except (TypeError, ValueError):
                        position = 0
                    structure["columns"].append((
                        position, {"name": column_name, "type": str(_maxcompute_catalog_record_value(record, "data_type") or ""),
                                   "comment": str(_maxcompute_catalog_record_value(record, "column_comment") or ""),
                                   "is_partition": flag is True or str(flag).strip().lower() in ("true", "1")},
                    ))
            except Exception as exc:
                last_error = exc
                continue
            if structures:
                break
        if not structures:
            if last_error is not None:
                raise last_error
            return {}
        for structure in structures.values():
            structure["columns"] = [column for _position, column in sorted(structure["columns"], key=lambda item: item[0])]
        try:  # 表注释和规模取不到不影响字段索引
            for record in iter_query_rows(
                f"SELECT table_name, table_comment, data_length, last_modified_time FROM {tables_view} WHERE {scope}",
                TABLE_CATALOG_BATCH_ROWS,
            ):
                structure = structures.get(str(_maxcompute_catalog_record_value(record, "table_name") or "").strip())
                if structure is None:
                    continue
                structure["comment"] = str(_maxcompute_catalog_record_value(record, "table_comment") or "")
                size = _maxcompute_catalog_record_value(record, "data_length")
                if isinstance(size, int) and not isinstance(size, bool) and size > 0:
                    structure["size"] = size
                if _maxcompute_catalog_record_value(record, "last_modified_time"):
                    structure["modified"] = str(_maxcompute_catalog_record_value(record, "last_modified_time"))
        except Exception:
            pass
        return structures

    return IndexReaders(
        list_names=list_names, read_structure=read_structure, batch_read=batch_read,
        batch_enabled=TABLE_CATALOG_BATCH_METADATA,
    )


def _relational_table_catalog_readers(source: Dict[str, Any]) -> IndexReaders:
    """关系型数据库源的表目录读取：表名清单与单表字段都走只读元数据接口。"""
    db_type = normalize_db_type(source.get("db_type") or source.get("dbType"))
    config = source.get("config") if isinstance(source.get("config"), dict) else {}
    schema_name = str(config.get("schema") or "").strip() or None

    def list_names() -> List[str]:
        engine = build_db_engine(db_type, config)
        try:
            inspector = sqlalchemy_inspect(engine)
            names = [str(name) for name in inspector.get_table_names(schema=schema_name)]
            for view_name in inspector.get_view_names(schema=schema_name):
                if str(view_name) not in names:
                    names.append(str(view_name))
            return names
        finally:
            engine.dispose()

    def read_structure(name: str) -> Dict[str, Any]:
        engine = build_db_engine(db_type, config)
        try:
            inspector = sqlalchemy_inspect(engine)
            columns = [
                {"name": str(column.get("name") or ""), "type": str(column.get("type") or ""),
                 "comment": str(column.get("comment") or "")}
                for column in inspector.get_columns(name, schema=schema_name)
                if isinstance(column, dict) and column.get("name")
            ]
            comment = ""
            try:
                comment = str((inspector.get_table_comment(name, schema=schema_name) or {}).get("text") or "")
            except Exception:
                comment = ""
            return {"comment": comment, "columns": columns}
        finally:
            engine.dispose()

    return IndexReaders(list_names=list_names, read_structure=read_structure, batch_read=None)


def _table_catalog_readers_factory(source: Dict[str, Any]):
    """返回读取方式的工厂；不支持的数据源类型返回 None，调用方保持原有上下文路径。"""
    db_type = normalize_db_type(source.get("db_type") or source.get("dbType"))
    if not TABLE_CATALOG_ENABLED or db_type not in TABLE_CATALOG_TYPES:
        return None
    if db_type == "maxcompute":
        return lambda: _maxcompute_table_catalog_readers(source)
    if db_type in _NON_SQLALCHEMY_TYPES:
        return None
    return lambda: _relational_table_catalog_readers(source)


def _table_catalog_source(username: str, source_id: str) -> Optional[Dict[str, Any]]:
    """只用该账户已保存的数据源；请求里自带的连接配置不进入表目录。"""
    try:
        db_type, config, _label = _saved_database_preview_source(username, source_id)
    except (LookupError, ValueError):
        return None
    return {"id": source_id, "db_type": normalize_db_type(db_type), "config": config}


def _table_catalog_sources_for_analysis(username: str, active_sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sources: List[Dict[str, Any]] = []
    for item in active_sources:
        source_id = str(item.get("id") or "")
        if not source_id or any(existing["id"] == source_id for existing in sources):
            continue
        saved = _table_catalog_source(username, source_id)
        if saved is not None and _table_catalog_readers_factory(saved) is not None:
            sources.append(saved)
    return sources


def _table_catalog_field_matched_tables(username: Optional[str], config: Dict[str, Any], query: str) -> Optional[set]:
    """关键字对上的字段名所在的表。只读该账户已保存的同一连接的表目录，不在浏览接口里连数据库建索引。"""
    if not username or not str(query or "").strip():
        return None
    try:
        identity = _table_catalog_source_identity({"db_type": "maxcompute", "config": config})
        saved = _load_user_config(username, "database_connections.json", {"connections": []})
        for raw in (saved.get("connections") or []) if isinstance(saved, dict) else ():
            if not isinstance(raw, dict) or not raw.get("id"):
                continue
            db_type = normalize_db_type(raw.get("dbType") or raw.get("db_type") or "")
            if db_type != "maxcompute":
                continue
            candidate = {"id": str(raw["id"]), "db_type": db_type, "config": raw.get("config") or {}}
            if _table_catalog_source_identity(candidate) != identity:
                continue
            readers_factory = _table_catalog_readers_factory(candidate)
            if readers_factory is None:
                return None
            knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(username)
            catalog = TABLE_CATALOG_SERVICE.catalog_for(
                config_root=_get_user_config_dir(username), source=candidate, readers_factory=readers_factory,
                snapshot=_table_catalog_snapshot(username, candidate["id"]),
                knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp,
            )
            if catalog is None:
                return None
            from table_catalog import tables_matching_fields

            return {catalog.tables[index].name for index in tables_matching_fields(catalog, query)}
    except Exception:
        logging.getLogger(__name__).exception("Table catalog field search unavailable")
    return None


def _table_catalog_snapshot(username: str, source_id: str) -> Optional[Dict[str, Any]]:
    """该数据源已刷新的实测结构快照；只取令牌账户下、且 source_id 相符的那一份。"""
    try:
        from confirmed_dictionary_sources import available_snapshots

        for item in available_snapshots(Path(_get_user_config_dir(username))):
            if item.get("source_id") == source_id:
                return dict(item)
    except Exception:
        logging.getLogger(__name__).exception("Table catalog snapshot unavailable")
    return None


# ---- 表业务描述：用户资料整理出的业务说明，分析时作为关键指导 ----

TABLE_DESCRIPTION_MODEL_TIMEOUT_SECONDS = 120.0


def _table_description_store(username: str):
    from table_descriptions import DescriptionStore

    return DescriptionStore(Path(_get_user_config_dir(username)) / "table_descriptions")


def load_table_descriptions(username: str) -> Tuple[List[Any], Any]:
    """令牌账户的表业务描述。关闭、设了“仅用已确认”或读取失败时返回空，分析照常进行。"""
    import table_catalog as _tc

    try:
        store = _table_description_store(username)
        if not store.enabled():
            return [], ()
        confirmed_only = store.confirmed_only()
        items: List[Any] = []
        for row in store.all_tables():
            if confirmed_only and row.get("status") != "confirmed":
                continue
            items.append(_tc.TableDescription(
                name=str(row.get("name") or ""), business_name=str(row.get("business_name") or ""),
                aliases=tuple(str(alias) for alias in row.get("aliases") or ()),
                summary=str(row.get("summary") or ""), grain=str(row.get("grain") or ""),
                caliber=str(row.get("caliber") or ""), caveats=str(row.get("caveats") or ""),
                fields=tuple((str(field.get("name") or ""), str(field.get("meaning") or ""), str(field.get("codes") or ""))
                             for field in row.get("fields") or ()),
                status="confirmed" if row.get("status") == "confirmed" else "draft",
                bindings={str(binding.get("source_id") or ""): str(binding.get("physical") or "")
                          for binding in row.get("bindings") or ()},
            ))
        return items, store.stamp()
    except Exception:
        logging.getLogger(__name__).exception("Table descriptions unavailable")
        return [], []


def _saved_catalog_sources(username: str) -> List[Dict[str, Any]]:
    """该账户已保存的全部数据源（标识、类型、连接配置）；凭据只在这里和数据源读取处使用。"""
    saved = _load_user_config(username, "database_connections.json", {"connections": []})
    sources: List[Dict[str, Any]] = []
    for raw in (saved.get("connections") or []) if isinstance(saved, dict) else ():
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        sources.append({
            "id": str(raw["id"]), "db_type": normalize_db_type(raw.get("dbType") or raw.get("db_type") or ""),
            "config": raw.get("config") if isinstance(raw.get("config"), dict) else {},
        })
    return sources


def _source_table_names(username: str, source: Dict[str, Any], knowledge_entries: List[Any], knowledge_stamp: Any) -> List[str]:
    """这个数据源已知的物理表名：优先表目录的索引，没有目录时用已刷新的快照。不连数据库。"""
    snapshot = _table_catalog_snapshot(username, str(source.get("id") or ""))
    catalog = TABLE_CATALOG_SERVICE.catalog_for(
        config_root=_get_user_config_dir(username), source=source,
        readers_factory=_table_catalog_readers_factory(source), snapshot=snapshot,
        knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp,
    )
    if catalog is not None:
        return [table.name for table in catalog.tables]
    return [str(row.get("name") or "") for row in (snapshot or {}).get("tables") or []
            if isinstance(row, dict) and row.get("name")]


def table_description_links(owner: str, norms: List[str]) -> Dict[str, List[Dict[str, str]]]:
    """表描述与已保存数据源的物理表严格同名的地方（自动关联）。只读账户目录里的索引或快照。"""
    import table_catalog as _tc
    from table_catalog_service import source_display_label

    found: Dict[str, List[Dict[str, str]]] = {}
    wanted = [str(norm) for norm in norms if norm]
    if not wanted:
        return found
    probes = [_tc.TableDescription(name=norm) for norm in dict.fromkeys(wanted)]
    knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(owner)
    for source in _saved_catalog_sources(owner):
        names = _source_table_names(owner, source, knowledge_entries, knowledge_stamp)
        if not names:
            continue
        label = source_display_label(source)
        for physical, probe in _tc.attach_descriptions(names, probes).items():
            found.setdefault(probe.name, []).append(
                {"source_id": str(source["id"]), "physical": physical, "label": label})
    return found


def validate_table_description_link(owner: str, source_id: str, physical: str) -> None:
    """人工关联只认该账户已保存的数据源，以及这个数据源里确实已知的物理表。"""
    import table_catalog as _tc

    source = _table_catalog_source(owner, source_id)
    if source is None:
        raise ValueError("数据源不存在或不属于当前账户。")
    knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(owner)
    names = _source_table_names(owner, source, knowledge_entries, knowledge_stamp)
    if not names:
        raise ValueError("这个数据源还没有表名清单（表目录尚未建立，也没有刷新过结构），暂时不能手动关联。")
    if not _tc.attach_descriptions(names, [_tc.TableDescription(name=str(physical), physical=str(physical))]):
        raise ValueError("这个数据源里没有这张表，请先在“数据表检索”里确认表名。")


def table_description_source_label(owner: str, source_id: str) -> str:
    """表描述人工关联的数据源在页面上的名称；数据源不属于该账户时只返回标识。"""
    from table_catalog_service import source_display_label

    source = _table_catalog_source(owner, str(source_id or ""))
    return source_display_label(source) if source is not None else str(source_id)


def build_table_description_context(
    username: str, active_sources: List[Dict[str, Any]], queries: List[str], analysis_language: str,
) -> str:
    """「表业务描述」独立段：只收已经对应到本次所选数据源物理表的描述；没有相关的返回空串。"""
    import table_catalog as _tc
    from table_descriptions import build_context

    try:
        descriptions, _stamp = load_table_descriptions(username)
        if not descriptions:
            return ""
        sources: List[Dict[str, Any]] = []
        for item in active_sources:
            source_id = str(item.get("id") or "")
            if not source_id or any(existing["id"] == source_id for existing in sources):
                continue
            saved = _table_catalog_source(username, source_id)
            if saved is not None:
                sources.append(saved)
        knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(username)
        entries: List[Dict[str, Any]] = []
        seen = set()
        for source in sources[:5]:
            names = _source_table_names(username, source, knowledge_entries, knowledge_stamp)
            attached = _tc.attach_descriptions(names, _tc.for_source(descriptions, source.get("id")))
            for physical, item in attached.items():
                key = (str(source.get("id")), physical)
                if key not in seen:
                    seen.add(key)
                    entries.append({"physical": physical, "status": item.status, "content": _tc.description_content(item)})
        if not entries:
            return ""
        return build_context(
            entries, "\n".join(str(query) for query in queries if query)[:2000],
            english=normalize_analysis_language(analysis_language) == "en",
        )
    except Exception:
        logging.getLogger(__name__).exception("Table description context unavailable")
        return ""


def _table_description_model_name(owner: str) -> str:
    """页面显示用的整理模型名：该账户保存的解析模型。"""
    try:
        config, role_key = _resolve_saved_model_provider(owner, "parsing")
        return str(config.get("model") or "").strip() or ("默认模型" if role_key == "default" else "")
    except Exception:
        return ""


def complete_table_descriptions(owner: str, system: str, prompt: str) -> str:
    """用该账户保存的解析模型整理一段资料：一次有界调用，不重试，不保存凭据。"""
    from table_descriptions.extract import OrganizeError

    config, _role_key = _resolve_saved_model_provider(owner, "parsing")
    client, model, _ = get_runtime_llm(config)
    try:
        response = client.with_options(
            max_retries=0, timeout=TABLE_DESCRIPTION_MODEL_TIMEOUT_SECONDS,
        ).chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=0,
        )
        choice = response.choices[0] if response.choices else None
        if choice is None or choice.finish_reason not in ("stop", None):
            raise OrganizeError("模型没有完整返回（输出被截断），请把资料拆小一些后重试。")
        content = choice.message.content
        if not isinstance(content, str) or not content.strip():
            raise OrganizeError("模型没有返回内容，请检查解析模型的配置。")
        return content
    finally:
        client.close()


def _table_catalog_knowledge(username: str) -> Tuple[List[Any], Any, Optional[Callable[[str, int], list]]]:
    """离线业务知识里的表、字段释义。知识库禁用或不可用时返回空，分析照常进行。"""
    knowledge_dir = Path(_get_user_config_dir(username)) / "business_knowledge"
    stamp = []
    for name in ("knowledge.sqlite3", "knowledge.sqlite3-wal"):
        try:
            status = (knowledge_dir / name).stat()
            stamp.append((name, status.st_mtime_ns, status.st_size))
        except OSError:
            stamp.append((name,))
    entries: List[Any] = []
    search = None  # 知识检索回调；知识库禁用或不可用时为空
    try:
        store = KnowledgeStore(knowledge_dir)
        if store.is_enabled():
            entries = [
                _TableKnowledgeHint(str(row.get("table_name") or ""), str(row.get("field_name") or ""),
                                    str(row.get("description") or ""), str(row.get("data_type") or ""))
                for row in store.schema_entries(50_000, include_observed=False) if row.get("table_name")
            ]
            search = lambda query, limit: store.search(query, limit=min(int(limit), 50))  # noqa: E731
    except Exception:
        logging.getLogger(__name__).exception("Table catalog knowledge unavailable")
    # 表业务描述是账户级的：每次装配都刷新到表目录服务里，表描述变了目录和模型侧文件也会更新。
    descriptions, description_stamp = load_table_descriptions(username)
    TABLE_CATALOG_SERVICE.set_descriptions(_get_user_config_dir(username), descriptions, description_stamp)
    return entries, (tuple(stamp), description_stamp), search


def build_table_catalog_context(
    username: str, source: Dict[str, Any], queries: List[str], analysis_language: str, total_chars: Optional[int] = None,
) -> Dict[str, Any]:
    """装配一个数据源的表目录上下文。返回状态，由调用方决定是否回退；这里不抛异常。"""
    knowledge_entries, knowledge_stamp, knowledge_search = _table_catalog_knowledge(username)
    result = TABLE_CATALOG_SERVICE.context(
        config_root=_get_user_config_dir(username), source=source, queries=queries,
        english=normalize_analysis_language(analysis_language) == "en",
        readers_factory=_table_catalog_readers_factory(source),
        snapshot=_table_catalog_snapshot(username, str(source.get("id") or "")),
        knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp, knowledge_search=knowledge_search,
        total_chars=total_chars,
    )
    return {"text": result.text, "stats": result.stats, "status": result.status, "helper_dir": result.helper_dir}


def _earlier_user_queries(messages: List[Dict[str, Any]], limit: int = 3) -> List[str]:
    """最近几条用户原话（不含最后一条）。问题本身没有业务词时（例如“继续”），用它们找表。"""
    queries: List[str] = []
    for item in reversed(messages or []):
        if not isinstance(item, dict) or str(item.get("role") or "").strip().lower() != "user":
            continue
        fragment = _runtime_user_message_fragment(item.get("content"))
        if fragment and fragment not in queries:
            queries.append(fragment[:1000])
        if len(queries) >= limit + 1:
            break
    return queries[1: limit + 1]


def _table_catalog_python_prelude(helper_dir: str) -> str:
    """把表目录位置和查表函数预先放进模型代码的命名空间。读本地目录不算访问数据库。"""
    if not helper_dir:
        return ""
    return (
        "\n# 表目录（本地只读，不算访问数据库）：拿不准表时先查目录，结果用 print() 打印。"
        "\nimport os as _os\n"
        f"_os.environ['DEEPANALYZE_TABLE_CATALOG_DIR'] = {str(helper_dir)!r}\n"
        "try:\n"
        "    from table_catalog_helper import search_tables, describe_table, related_tables, search_knowledge\n"
        "except Exception:\n"
        "    pass\n"
    )


def _table_catalog_request_source(request: Request, body: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    owner = _require_dictionary_owner(request)
    source_id = str((body or {}).get("source_id") or "").strip()
    if not source_id:
        raise HTTPException(400, "请选择数据源。")
    source = _table_catalog_source(owner, source_id)
    if source is None:
        raise HTTPException(404, "数据源不存在或不属于当前账户。")
    return owner, source


@app.post("/api/table-catalog/search")
def search_table_catalog(request: Request, body: dict = Body(...)):
    """数据表检索：模糊匹配，并且/或者组合，可限定表名、字段或释义。只读账户目录里的索引。"""
    owner, source = _table_catalog_request_source(request, body)
    readers_factory = _table_catalog_readers_factory(source)
    if readers_factory is None:
        return {"ok": False, "error": "这类数据源暂不支持表目录检索", "total": 0, "offset": 0, "limit": 50, "items": []}
    knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(owner)
    limit = max(1, min(int(body.get("limit", 50) or 50), 200))
    offset = max(0, int(body.get("offset", 0) or 0))
    return TABLE_CATALOG_SERVICE.search(
        config_root=_get_user_config_dir(owner), source=source, query=str(body.get("query") or "")[:2000],
        expand=str(body.get("expand", "1")).strip().lower() not in ("0", "false", "off", "no"),
        limit=limit, offset=offset, readers_factory=readers_factory,
        snapshot=_table_catalog_snapshot(owner, source["id"]),
        knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp,
    )


@app.post("/api/table-catalog/describe")
def describe_table_catalog(request: Request, body: dict = Body(...)):
    """一张表的全部字段（名称、类型、是否分区、注释）。"""
    owner, source = _table_catalog_request_source(request, body)
    knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(owner)
    return TABLE_CATALOG_SERVICE.describe(
        config_root=_get_user_config_dir(owner), source=source, name=str(body.get("name") or "").strip()[:300],
        readers_factory=_table_catalog_readers_factory(source),
        snapshot=_table_catalog_snapshot(owner, source["id"]),
        knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp,
    )


@app.get("/api/table-catalog/progress")
def table_catalog_progress(request: Request, source_id: str = Query(""), start: int = Query(0)):
    """表目录的建索引进度；start=1 时启动后台补齐。"""
    owner = _require_dictionary_owner(request)
    source_id = source_id.strip()
    if not source_id:
        raise HTTPException(400, "请选择数据源。")
    source = _table_catalog_source(owner, source_id)
    if source is None:
        raise HTTPException(404, "数据源不存在或不属于当前账户。")
    knowledge_entries, knowledge_stamp, _search = _table_catalog_knowledge(owner)
    return TABLE_CATALOG_SERVICE.progress(
        config_root=_get_user_config_dir(owner), source=source,
        readers_factory=_table_catalog_readers_factory(source),
        snapshot=_table_catalog_snapshot(owner, source_id),
        knowledge_entries=knowledge_entries, knowledge_stamp=knowledge_stamp, start=bool(start),
    )


TABLE_DESCRIPTION_ORGANIZER: Any = None


def _table_description_organizer():
    """整理服务按需创建一次：模型调用用该账户保存的解析模型，服务端解析，浏览器不传密钥。"""
    global TABLE_DESCRIPTION_ORGANIZER
    if TABLE_DESCRIPTION_ORGANIZER is None:
        from table_descriptions import OrganizeService

        TABLE_DESCRIPTION_ORGANIZER = OrganizeService(
            store_for=_table_description_store, generate=complete_table_descriptions,
            model_name=_table_description_model_name, global_limit=2,
        )
    return TABLE_DESCRIPTION_ORGANIZER


from table_descriptions import create_router as create_table_description_router  # noqa: E402

app.include_router(create_table_description_router(
    _get_user_config_dir,
    get_current_user_from_token,
    _table_description_organizer(),
    lambda owner, norms: table_description_links(owner, norms),
    validate_table_description_link,
    _table_description_model_name,
    table_description_source_label,
))


# ========== /End MaxCompute 专用连接器 ==========

def _escape_md_cell(value: Any) -> str:
    text_value = str(value or "").replace("\n", " ").strip()
    if not text_value:
        return "-"
    return text_value.replace("|", "\\|")


def _quote_identifier(identifier: str, db_type: str) -> str:
    if db_type == "mysql":
        return f"`{identifier.replace('`', '``')}`"
    if db_type == "mssql":
        return f"[{identifier.replace(']', ']]')}]"
    return '"' + identifier.replace('"', '""') + '"'


def _build_qualified_table_name(schema_name: Optional[str], table_name: str, db_type: str) -> str:
    if schema_name:
        return f"{_quote_identifier(schema_name, db_type)}.{_quote_identifier(table_name, db_type)}"
    return _quote_identifier(table_name, db_type)


def _shorten_text(value: Any, max_len: int = 120) -> str:
    text_value = str(value or "").strip()
    if len(text_value) <= max_len:
        return text_value
    return text_value[: max_len - 1] + "…"


def _safe_iso_ts(value: Any) -> str:
    text_value = str(value or "").strip()
    if not text_value:
        return ""
    try:
        return datetime.fromisoformat(text_value).isoformat(timespec="seconds")
    except Exception:
        return text_value


_DB_METADATA_TABLE_LIMIT = 300
_DB_GRAPH_TABLE_LIMIT = 500
_DB_ROW_COUNT_SKIP_THRESHOLD = 80


def _infer_table_business_domain(table_name: Any, schema_name: Any = "") -> str:
    raw_name = str(table_name or "").strip()
    schema = str(schema_name or "").strip()
    name = raw_name.lower()
    if schema and schema.lower() not in {"public", "dbo", "default"}:
        return schema
    for separator in ("__", "_", "-", "."):
        if separator in raw_name:
            prefix = raw_name.split(separator, 1)[0].strip()
            if prefix and len(prefix) >= 2:
                return prefix.lower()
    for keyword, label in (
        ("order", "trade"), ("trade", "trade"), ("custom", "customs"), ("declare", "customs"),
        ("customer", "customer"), ("client", "customer"), ("product", "product"), ("goods", "product"),
        ("dim", "dimension"), ("fact", "fact"), ("ods", "ods"), ("dwd", "dwd"), ("dws", "dws"),
        ("tmp", "temporary"), ("temp", "temporary"), ("log", "log"),
    ):
        if keyword in name:
            return label
    return "general"


def _classify_table_kind(table_name: Any, columns: Optional[List[Any]] = None) -> str:
    name = str(table_name or "").lower()
    columns = columns or []
    if re.search(r"(^|[_\-.])(tmp|temp|bak|backup|stg|stage)([_\-.]|$)", name):
        return "temporary"
    if re.search(r"(^|[_\-.])(dim|dimension)([_\-.]|$)", name):
        return "dimension"
    if re.search(r"(^|[_\-.])(fact|fct|dwd|dws)([_\-.]|$)", name):
        return "fact"
    lower_columns = " ".join(str(getattr(col, "name", "") or (col.get("name") if isinstance(col, dict) else "")).lower() for col in columns)
    metric_tokens = ("amount", "qty", "quantity", "price", "count", "sum", "total", "tax")
    if any(token in lower_columns for token in metric_tokens):
        return "fact"
    return "table"


def _table_importance_score(table_name: Any, row_count: Any = None, columns: Optional[List[Any]] = None, relationship_count: int = 0) -> int:
    name = str(table_name or "").lower()
    score = int(relationship_count or 0) * 8
    if row_count is not None:
        try:
            score += min(30, max(0, len(str(int(row_count))) * 3))
        except Exception:
            pass
    columns = columns or []
    column_names = " ".join(str(getattr(col, "name", "") or (col.get("name") if isinstance(col, dict) else "")).lower() for col in columns)
    for token in ("main", "core", "fact", "dwd", "dws", "order", "trade", "custom", "declaration", "customer", "enterprise"):
        if token in name:
            score += 5
    for token in ("id", "code", "date", "amount", "quantity", "price"):
        if token in column_names:
            score += 2
    return score


def _build_domain_groups(table_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for table in table_records:
        domain = str(table.get("business_domain") or _infer_table_business_domain(table.get("name"), table.get("schema"))).strip() or "general"
        group = groups.setdefault(domain, {
            "domain": domain,
            "table_count": 0,
            "column_count": 0,
            "fact_count": 0,
            "dimension_count": 0,
            "temporary_count": 0,
            "core_tables": [],
        })
        group["table_count"] += 1
        group["column_count"] += int(table.get("column_count") or len(table.get("columns", []) or []) or 0)
        table_kind = str(table.get("table_kind") or "table")
        if table_kind == "fact":
            group["fact_count"] += 1
        elif table_kind == "dimension":
            group["dimension_count"] += 1
        elif table_kind == "temporary":
            group["temporary_count"] += 1
        core_tables = group.setdefault("core_tables", [])
        core_tables.append({
            "name": table.get("display_name") or table.get("name"),
            "importance_score": int(table.get("importance_score") or 0),
            "table_kind": table_kind,
        })

    output = []
    for group in groups.values():
        group["core_tables"] = sorted(
            group.get("core_tables", []),
            key=lambda item: int(item.get("importance_score") or 0),
            reverse=True,
        )[:8]
        output.append(group)
    return sorted(output, key=lambda item: int(item.get("table_count") or 0), reverse=True)


def upsert_database_knowledge_source(
    username: str,
    db_type: str,
    config: dict,
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:
    """把数据库快照持久化为用户级知识库条目。"""
    username = str(username or "default").strip() or "default"

    source_entry = {
        "source_label": str(snapshot.get("source_label", "") or ""),
        "db_type": normalize_db_type(db_type),
        "host": str(config.get("host", "") or "").strip(),
        "port": str(config.get("port", "") or "").strip(),
        "database": str(snapshot.get("database", "") or "").strip(),
        "table_count": int(snapshot.get("table_count", 0) or 0),
        "column_count": int(snapshot.get("column_count", 0) or 0),
        "relationship_count": int(snapshot.get("relationship_count", 0) or 0),
        "loaded_at": datetime.now().isoformat(timespec="seconds"),
        "tables": snapshot.get("tables", []),
        "physical_table_names": snapshot.get("physical_table_names", []),
        "relationships": snapshot.get("relationships", []),
        "summary": _shorten_text(snapshot.get("summary", ""), max_len=500),
    }

    kb_data = _load_user_config(username, "database_knowledge_base.json", {"sources": []})
    sources = kb_data.get("sources", [])
    if not isinstance(sources, list):
        sources = []

    source_label = source_entry["source_label"]
    source_db = source_entry["database"]
    source_host = source_entry["host"]
    source_port = source_entry["port"]
    replaced = False

    for idx, existing in enumerate(sources):
        if not isinstance(existing, dict):
            continue
        existing_label = str(existing.get("source_label", "") or "").strip()
        existing_db = str(existing.get("database", "") or "").strip()
        existing_host = str(existing.get("host", "") or "").strip()
        existing_port = str(existing.get("port", "") or "").strip()

        if (
            (source_label and existing_label == source_label)
            or (
                source_db
                and source_host == existing_host
                and source_port == existing_port
                and source_db == existing_db
            )
        ):
            sources[idx] = source_entry
            replaced = True
            break

    if not replaced:
        sources.append(source_entry)

    sources = sorted(
        [item for item in sources if isinstance(item, dict)],
        key=lambda item: _safe_iso_ts(item.get("loaded_at", "")),
        reverse=True,
    )[:30]

    kb_data["sources"] = sources
    _save_user_config(username, "database_knowledge_base.json", kb_data)
    return source_entry


def build_database_knowledge_context(
    username: str,
    user_query: str,
    preferred_source_labels: Optional[List[str]] = None,
    analysis_language: str = "zh-CN",
    max_tables: int = 6,
    max_columns_per_table: int = 10,
    max_chars: int = 2600,
    preferred_source_ids: Optional[List[str]] = None,
) -> str:
    """从数据库知识库检索与当前问题相关的结构化上下文。"""
    username = str(username or "default").strip() or "default"
    kb_data = _load_user_config(username, "database_knowledge_base.json", {"sources": []})
    raw_sources = kb_data.get("sources", [])
    if not isinstance(raw_sources, list) or not raw_sources:
        return ""

    sources = [item for item in raw_sources if isinstance(item, dict)]
    if not sources:
        return ""

    preferred_labels = set(
        str(item or "").strip()
        for item in (preferred_source_labels or [])
        if str(item or "").strip()
    )
    if preferred_source_ids is not None:
        selected_ids = {str(item or "").strip() for item in preferred_source_ids if str(item or "").strip()}
        if not selected_ids:
            return ""
        saved = _load_user_config(username, "database_connections.json", {"connections": []})
        legacy_labels = {
            str(item.get("label") or "").strip() for item in saved.get("connections", [])
            if isinstance(item, dict) and item.get("id") in selected_ids
        }
        sources = [item for item in sources if item.get("source_id") in selected_ids or (
            not item.get("source_id")
            and str(item.get("source_label") or "").strip() in legacy_labels)]
    elif preferred_labels:
        sources = [item for item in sources if str(item.get("source_label") or "").strip() in preferred_labels]
    else:
        sources = list(sources)
    if not sources:
        return ""

    query_text = str(user_query or "").lower()
    query_tokens = [
        token for token in re.findall(r"[a-zA-Z0-9_\u4e00-\u9fff]{2,}", query_text)
        if token
    ]

    def table_score(table_item: Dict[str, Any]) -> int:
        table_name = str(table_item.get("name", "") or "").lower()
        table_comment = str(table_item.get("table_comment", "") or "").lower()
        columns = table_item.get("columns", [])
        column_blob = " ".join(
            f"{str(col.get('name', '') or '')} {str(col.get('definition', '') or '')}"
            for col in columns
            if isinstance(col, dict)
        ).lower()

        if not query_tokens:
            return 1

        score = 0
        for token in query_tokens:
            if token in table_name:
                score += 6
            if token in table_comment:
                score += 3
            if token in column_blob:
                score += 2
        return score

    lines: List[str] = []
    if analysis_language == "en":
        lines.append("Database knowledge base retrieval context (possibly unauthorized, semantic reference only):")
    else:
        lines.append("数据库知识库检索上下文（可能未授权，仅语义参考）：")

    source_count = 0
    for source in sources:
        if source_count >= 2:
            break

        tables = source.get("tables", [])
        if not isinstance(tables, list):
            tables = []
        ranked_tables = sorted(
            [item for item in tables if isinstance(item, dict)],
            key=lambda item: (table_score(item), int(item.get("row_count") or 0)),
            reverse=True,
        )

        if not ranked_tables:
            continue

        source_label = str(source.get("source_label", "") or "").strip()
        table_count = int(source.get("table_count", len(tables)) or len(tables))
        column_count = int(source.get("column_count", 0) or 0)
        relationship_count = int(source.get("relationship_count", 0) or 0)

        lines.append(
            f"- 数据源: {source_label} (表{table_count}张, 字段{column_count}个, 关系{relationship_count}条)"
        )

        selected_tables = ranked_tables[:max_tables]
        for table in selected_tables:
            table_name = str(table.get("name", "") or "")
            row_count = table.get("row_count")
            table_comment = _shorten_text(table.get("table_comment", ""), max_len=80)

            if analysis_language == "en":
                table_line = f"  - Table: {table_name}, rows={row_count if row_count is not None else 'unknown'}"
            else:
                table_line = f"  - 表: {table_name}, 行数={row_count if row_count is not None else '未知'}"

            if table_comment:
                table_line += f", 说明={table_comment}"
            lines.append(table_line)

            columns = table.get("columns", [])
            if not isinstance(columns, list) or not columns:
                continue

            column_entries: List[str] = []
            for col in columns[:max_columns_per_table]:
                if not isinstance(col, dict):
                    continue
                col_name = str(col.get("name", "") or "")
                col_type = str(col.get("type", "") or "")
                col_def = _shorten_text(col.get("definition", ""), max_len=40)
                entry = f"{col_name}({col_type})"
                if col_def:
                    entry += f":{col_def}"
                column_entries.append(entry)

            if column_entries:
                if analysis_language == "en":
                    lines.append(f"    key columns: {', '.join(column_entries)}")
                else:
                    lines.append(f"    关键字段: {', '.join(column_entries)}")

        relationships = source.get("relationships", [])
        if isinstance(relationships, list) and relationships:
            selected_table_names = {
                str(table.get("name", "") or "").strip()
                for table in selected_tables
                if isinstance(table, dict)
            }

            def relationship_score(item: Dict[str, Any]) -> int:
                source_table = str(item.get("source_table", "") or "").lower()
                target_table = str(item.get("target_table", "") or "").lower()
                source_columns = " ".join(str(col or "") for col in item.get("source_columns", []) or []).lower()
                target_columns = " ".join(str(col or "") for col in item.get("target_columns", []) or []).lower()
                relationship_name = str(item.get("name", "") or "").lower()
                blob = f"{source_table} {target_table} {source_columns} {target_columns} {relationship_name}"
                score = 0
                if source_table in {name.lower() for name in selected_table_names} or target_table in {name.lower() for name in selected_table_names}:
                    score += 8
                for token in query_tokens:
                    if token in blob:
                        score += 3
                return score

            ranked_relationships = sorted(
                [item for item in relationships if isinstance(item, dict)],
                key=relationship_score,
                reverse=True,
            )

            rendered_relationships: List[str] = []
            seen_relationships: set[str] = set()
            selected_table_names_lower = {name.lower() for name in selected_table_names}
            for relationship in ranked_relationships:
                source_table = str(relationship.get("source_table", "") or "").strip()
                target_table = str(relationship.get("target_table", "") or "").strip()
                if not source_table or not target_table:
                    continue
                if selected_table_names_lower and source_table.lower() not in selected_table_names_lower and target_table.lower() not in selected_table_names_lower and query_tokens:
                    continue
                source_columns = ",".join(str(col or "") for col in relationship.get("source_columns", []) or []) or "?"
                target_columns = ",".join(str(col or "") for col in relationship.get("target_columns", []) or []) or "?"
                relationship_name = str(relationship.get("name", "") or "").strip()
                rendered = f"{source_table}.{source_columns} -> {target_table}.{target_columns}"
                if relationship_name:
                    rendered += f" ({relationship_name})"
                if rendered in seen_relationships:
                    continue
                seen_relationships.add(rendered)
                rendered_relationships.append(rendered)
                if len(rendered_relationships) >= 6:
                    break

            if rendered_relationships:
                if analysis_language == "en":
                    lines.append("    key relationships:")
                else:
                    lines.append("    关键关系:")
                for rendered in rendered_relationships:
                    lines.append(f"      - {rendered}")

        source_count += 1

    context_text = "\n".join(lines).strip()
    if len(context_text) > max_chars:
        context_text = context_text[: max_chars - 1] + "…"
    return context_text


_SESSION_CONTEXT_PRIORITY_COLUMNS = {
    "hscode",
    "hscode10",
    "hscode8",
    "commoditycode",
    "goodsname",
    "productname",
    "companyname",
    "enterprisecode",
    "declarationdate",
    "importdate",
    "exportdate",
    "origincountry",
    "destinationcountry",
    "quantity",
    "amount",
    "price",
    "taxamount",
    "trademode",
}


def _normalize_context_identifier(value: Any) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value or "").lower())


def _tokenize_context_query(value: Any) -> List[str]:
    tokens: List[str] = []
    seen: set[str] = set()
    for raw in re.findall(r"[a-zA-Z0-9_\u4e00-\u9fff]{2,}", str(value or "").lower()):
        token = _normalize_context_identifier(raw)
        if not token or token in seen:
            continue
        seen.add(token)
        tokens.append(token)
    return tokens


def _score_context_blob(blob: str, query_tokens: List[str]) -> int:
    if not query_tokens:
        return 1
    normalized_blob = _normalize_context_identifier(blob)
    score = 0
    for token in query_tokens:
        if token and token in normalized_blob:
            score += 3 if len(token) >= 4 else 1
    return score


def build_current_database_knowledge_context(
    username: str,
    user_query: str,
    analysis_language: str = "zh-CN",
    max_tables: int = 10,
    max_columns_per_table: int = 20,
    max_chars: int = 2600,
    preferred_source_ids: Optional[List[str]] = None,
) -> str:
    """Read physical snapshots only for selected, authenticated source IDs.

    Current MaxCompute metadata and existing full-schema synchronization snapshots
    share the source boundary; uploaded semantics cannot replace physical facts.
    """
    if not isinstance(username, str) or not username:
        return ""
    from confirmed_dictionary_sources import available_snapshots
    if not preferred_source_ids:
        return ""
    try:
        snapshots = tuple(item for item in available_snapshots(Path(_get_user_config_dir(username)))
                          if item["source_id"] in preferred_source_ids)
    except Exception:
        logging.getLogger(__name__).exception("Current database knowledge unavailable")
        return ""
    if not snapshots:
        return ""
    knowledge = {"source_label": ", ".join(item["source_label"] for item in snapshots),
                 "refreshed_at": ", ".join(str(item.get("refreshed_at") or "") for item in snapshots),
                 "truncated": any(item.get("truncated") for item in snapshots),
                 "tables": [{**table, "source_id": item["source_id"]} for item in snapshots for table in item.get("tables", ())]}
    tables = knowledge.get("tables")
    if not isinstance(tables, list) or not tables:
        return ""

    query_tokens = _tokenize_context_query(user_query)
    ranked: List[Tuple[int, Dict[str, Any]]] = []
    for table in tables:
        if not isinstance(table, dict):
            continue
        blob_parts = [str(table.get("name", "")), str(table.get("comment", ""))]
        columns = table.get("columns") if isinstance(table.get("columns"), (list, tuple)) else []
        blob_parts.append(
            " ".join(
                str(col.get("name", ""))
                for col in columns
                if isinstance(col, dict)
            )
        )
        ranked.append((_score_context_blob(" ".join(blob_parts), query_tokens), table))

    # 相关表优先，其余按表名稳定排序
    ranked.sort(key=lambda pair: (-pair[0], str(pair[1].get("name", ""))))

    lines: List[str] = []
    included = 0
    for _score, table in ranked:
        if included >= max_tables:
            break
        name = str(table.get("name", "") or "").strip()
        if not name:
            continue
        comment = str(table.get("comment", "") or "").strip()
        columns = table.get("columns") if isinstance(table.get("columns"), (list, tuple)) else []
        header = f"[{table.get('source_id', '')}] " + name + (f"（{comment}）" if comment else "")
        lines.append(f"- 表 {header}")
        if isinstance(columns, (list, tuple)) and columns:
            for col in columns[:max_columns_per_table]:
                if not isinstance(col, dict):
                    continue
                col_name = str(col.get("name", "") or "").strip()
                if not col_name:
                    continue
                col_type = str(col.get("type", "") or "").strip()
                col_comment = str(col.get("comment", "") or "").strip()
                is_partition = bool(col.get("is_partition"))
                parts = [col_name]
                if col_type:
                    parts.append(col_type)
                if is_partition:
                    parts.append("分区键")
                if col_comment:
                    parts.append(col_comment)
                lines.append(f"    - {' | '.join(parts)}")
        included += 1

    if not lines:
        return ""

    source_label = str(knowledge.get("source_label", "") or "").strip()
    refreshed_at = str(knowledge.get("refreshed_at", "") or "").strip()
    total_count = knowledge.get("table_count")
    truncated = bool(knowledge.get("truncated"))
    note_parts: List[str] = []
    if source_label:
        note_parts.append(f"来源 {source_label}")
    if refreshed_at:
        note_parts.append(f"刷新于 {refreshed_at}")
    if isinstance(total_count, int):
        note_parts.append(f"共 {total_count} 张表")
    if truncated:
        note_parts.append("已截断，仅含部分表")

    header = f"[当前可用数据知识·已绑定数据源快照]（{'；'.join(note_parts)}）以下为实际读取的表结构；访问权限和结构变化仍以本次查询结果为准："
    context_text = header + "\n" + "\n".join(lines)

    return trim_text_for_budget(context_text, max_chars=max_chars)


def build_loaded_session_database_context(
    loaded_db_context: Dict[str, Any],
    user_query: str,
    analysis_language: str = "zh-CN",
    max_tables: int = 6,
    max_columns_per_table: int = 12,
    max_chars: int = 2400,
) -> str:
    """将用户显式加载到 session 的数据库快照转为字段级事实上下文。"""
    if not isinstance(loaded_db_context, dict) or not loaded_db_context:
        return ""

    tables = loaded_db_context.get("tables")
    relationships = loaded_db_context.get("relationships")
    context_text = str(loaded_db_context.get("context_text", "") or "").strip()

    if not isinstance(tables, list) or not tables:
        return trim_text_for_budget(context_text, max_chars=max_chars) if context_text else ""

    query_tokens = _tokenize_context_query(user_query)

    def column_score(column: Dict[str, Any]) -> int:
        name = str(column.get("name", "") or "")
        definition = str(column.get("definition", "") or "")
        col_type = str(column.get("type", "") or "")
        normalized_name = _normalize_context_identifier(name)
        score = _score_context_blob(f"{name} {definition} {col_type}", query_tokens)
        if normalized_name in _SESSION_CONTEXT_PRIORITY_COLUMNS:
            score += 6
        return score or (2 if normalized_name in _SESSION_CONTEXT_PRIORITY_COLUMNS else 0)

    def table_score(table_item: Dict[str, Any]) -> int:
        table_name = str(table_item.get("name", "") or "")
        table_comment = str(table_item.get("table_comment", "") or "")
        columns = table_item.get("columns", []) or []
        score = _score_context_blob(f"{table_name} {table_comment}", query_tokens)
        for column in columns:
            if isinstance(column, dict):
                score += min(column_score(column), 6)
        return score or 1

    ranked_tables = sorted(
        [item for item in tables if isinstance(item, dict)],
        key=lambda item: (table_score(item), int(item.get("row_count") or 0)),
        reverse=True,
    )
    if not ranked_tables:
        return trim_text_for_budget(context_text, max_chars=max_chars) if context_text else ""

    selected_tables = ranked_tables[:max_tables]
    selected_table_names = {
        str(item.get("name", "") or "").strip()
        for item in selected_tables
        if isinstance(item, dict)
    }
    selected_table_names_lower = {name.lower() for name in selected_table_names if name}

    lines: List[str] = []
    if normalize_analysis_language(analysis_language) == "en":
        lines.append("Explicit database snapshot loaded in the current session:")
        lines.append(
            f"- Source: {str(loaded_db_context.get('source_label', '') or '').strip() or 'database'} "
            f"(tables={int(loaded_db_context.get('table_count', 0) or 0)}, "
            f"columns={int(loaded_db_context.get('column_count', 0) or 0)}, "
            f"relationships={int(loaded_db_context.get('relationship_count', 0) or 0)})"
        )
    else:
        lines.append("当前会话已显式加载的数据库结构事实：")
        lines.append(
            f"- 数据源: {str(loaded_db_context.get('source_label', '') or '').strip() or 'database'} "
            f"(表{int(loaded_db_context.get('table_count', 0) or 0)}张, "
            f"字段{int(loaded_db_context.get('column_count', 0) or 0)}个, "
            f"关系{int(loaded_db_context.get('relationship_count', 0) or 0)}条)"
        )

    for table in selected_tables:
        table_name = str(table.get("name", "") or "")
        table_comment = _shorten_text(table.get("table_comment", ""), max_len=80)
        row_count = table.get("row_count")
        if normalize_analysis_language(analysis_language) == "en":
            table_line = f"- Table: {table_name}, rows={row_count if row_count is not None else 'unknown'}"
        else:
            table_line = f"- 表: {table_name}, 行数={row_count if row_count is not None else '未知'}"
        if table_comment:
            table_line += f", 说明={table_comment}"
        lines.append(table_line)

        columns = [item for item in (table.get("columns", []) or []) if isinstance(item, dict)]
        ranked_columns = sorted(
            columns,
            key=lambda item: (
                column_score(item),
                int(item.get("null_count") is None),
            ),
            reverse=True,
        )
        chosen_columns = ranked_columns[:max_columns_per_table]
        if chosen_columns:
            lines.append("  key facts:" if normalize_analysis_language(analysis_language) == "en" else "  关键字段事实:")
        for column in chosen_columns:
            col_name = str(column.get("name", "") or "")
            col_type = str(column.get("type", "") or "")
            col_definition = _shorten_text(column.get("definition", ""), max_len=60)
            entry = f"    - {col_name}({col_type or '-'})"
            if col_definition:
                entry += f": {col_definition}"
            lines.append(entry)

    if isinstance(relationships, list) and relationships:
        rendered_relationships: List[str] = []
        seen_relationships: set[str] = set()
        for relationship in [item for item in relationships if isinstance(item, dict)]:
            source_table = str(relationship.get("source_table", "") or "").strip()
            target_table = str(relationship.get("target_table", "") or "").strip()
            if not source_table or not target_table:
                continue
            if selected_table_names_lower and source_table.lower() not in selected_table_names_lower and target_table.lower() not in selected_table_names_lower:
                continue
            source_columns = ",".join(str(col or "") for col in relationship.get("source_columns", []) or []) or "?"
            target_columns = ",".join(str(col or "") for col in relationship.get("target_columns", []) or []) or "?"
            rendered = f"{source_table}.{source_columns} -> {target_table}.{target_columns}"
            if rendered in seen_relationships:
                continue
            seen_relationships.add(rendered)
            rendered_relationships.append(rendered)
            if len(rendered_relationships) >= 8:
                break

        if rendered_relationships:
            lines.append("- Key relationships:" if normalize_analysis_language(analysis_language) == "en" else "- 关键关联:")
            for item in rendered_relationships:
                lines.append(f"  - {item}")

    context = "\n".join(lines).strip()
    return trim_text_for_budget(context, max_chars=max_chars)


def _normalize_source_labels(raw_source_labels: Any) -> List[str]:
    if not isinstance(raw_source_labels, list):
        return []

    normalized: List[str] = []
    seen: set[str] = set()
    for item in raw_source_labels:
        if isinstance(item, dict):
            candidate = str(
                item.get("source_label")
                or item.get("label")
                or item.get("database")
                or ""
            ).strip()
        else:
            candidate = str(item or "").strip()

        if not candidate:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        normalized.append(candidate)
    return normalized


def _normalize_data_dictionary_item(raw_item: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw_item, dict):
        return None

    table_name = str(
        raw_item.get("table")
        or raw_item.get("table_name")
        or raw_item.get("tableName")
        or ""
    ).strip()
    field_name = str(
        raw_item.get("field")
        or raw_item.get("column")
        or raw_item.get("field_name")
        or raw_item.get("column_name")
        or raw_item.get("fieldName")
        or ""
    ).strip()
    code_explanation = str(
        raw_item.get("code_explanation")
        or raw_item.get("schema_meaning")
        or raw_item.get("schema_definition")
        or raw_item.get("column_comment")
        or raw_item.get("comment")
        or raw_item.get("db_comment")
        or ""
    ).strip()
    ai_understanding = str(
        raw_item.get("ai_understanding")
        or raw_item.get("proposed_meaning")
        or raw_item.get("meaning")
        or raw_item.get("business_meaning")
        or raw_item.get("description")
        or raw_item.get("desc")
        or ""
    ).strip()

    if not table_name and not field_name and not ai_understanding and not code_explanation:
        return None

    source_label = str(
        raw_item.get("source_label")
        or raw_item.get("source")
        or raw_item.get("database")
        or ""
    ).strip()
    question = str(
        raw_item.get("question")
        or raw_item.get("confirm_question")
        or raw_item.get("uncertainty")
        or ""
    ).strip()
    confidence = str(raw_item.get("confidence") or raw_item.get("certainty") or "").strip().lower()
    analysis_usage = str(
        raw_item.get("analysis_usage")
        or raw_item.get("usage")
        or raw_item.get("use_case")
        or ""
    ).strip()

    aliases_raw = raw_item.get("aliases") or []
    aliases: List[str] = []
    if isinstance(aliases_raw, list):
        for alias_item in aliases_raw:
            alias_text = str(alias_item or "").strip()
            if alias_text and alias_text not in aliases:
                aliases.append(alias_text)

    raw_id = str(raw_item.get("id") or "").strip()
    if raw_id:
        item_id = raw_id
    else:
        id_seed = f"{source_label}|{table_name}|{field_name}|{ai_understanding}|{code_explanation}"
        item_id = hashlib.sha1(id_seed.encode("utf-8", errors="ignore")).hexdigest()[:16]

    return {
        "id": item_id,
        "source_label": source_label,
        "table": table_name,
        "field": field_name,
        "code_explanation": code_explanation,
        "ai_understanding": ai_understanding,
        "meaning": ai_understanding,
        "question": question,
        "confidence": confidence,
        "analysis_usage": analysis_usage,
        "aliases": aliases,
    }


_DATA_DICTIONARY_IMPORT_COLUMN_ALIASES = {
    "source_label": {
        "sourcelabel", "source", "datasource", "database", "db", "数据源", "来源", "库", "数据库", "连接名", "连接"
    },
    "table": {
        "table", "tablename", "tablename", "sheet", "sheetname", "数据表", "表", "表名", "工作表", "工作表名"
    },
    "field": {
        "field", "column", "fieldname", "columnname", "字段", "字段名", "列", "列名"
    },
    "code_explanation": {
        "codeexplanation", "schemaexplanation", "schemadefinition", "schemameaning", "columncomment", "comment", "dbcomment",
        "代码释义", "字段释义", "架构释义", "结构释义", "代码定义", "字段注释", "列注释", "注释"
    },
    "ai_understanding": {
        "aiunderstanding", "meaning", "semanticmeaning", "businessmeaning", "proposedmeaning", "description", "datadefinition",
        "字段定义", "数据定义", "语义定义", "业务含义", "含义", "理解", "ai理解", "ai关联理解", "ai关联理解的数据定义"
    },
    "question": {
        "question", "confirmquestion", "uncertainty", "remark", "remarks", "note", "notes", "问题", "待确认点", "备注", "说明"
    },
    "confidence": {
        "confidence", "certainty", "score", "置信度", "可信度"
    },
    "analysis_usage": {
        "analysisusage", "usage", "usecase", "purpose", "分析用途", "用途", "使用场景"
    },
}


def _normalize_data_dictionary_import_key(raw_key: Any) -> str:
    key_text = str(raw_key or "").strip().lower()
    return re.sub(r"[\s_\-:/\\|（）()【】\[\]·,.，。：；;]+", "", key_text)


def _canonical_data_dictionary_import_key(raw_key: Any) -> Optional[str]:
    normalized = _normalize_data_dictionary_import_key(raw_key)
    if not normalized:
        return None
    for canonical, aliases in _DATA_DICTIONARY_IMPORT_COLUMN_ALIASES.items():
        if normalized in aliases:
            return canonical
    return None


def _clean_data_dictionary_import_value(raw_value: Any) -> str:
    if raw_value is None:
        return ""
    try:
        if pd.isna(raw_value):
            return ""
    except Exception:
        pass
    return str(raw_value).strip()


def _normalize_imported_data_dictionary_row(
    raw_row: Dict[str, Any],
    default_source_label: str = "",
    default_table_name: str = "",
) -> Optional[Dict[str, Any]]:
    if not isinstance(raw_row, dict):
        return None

    normalized_row: Dict[str, Any] = {}
    for raw_key, raw_value in raw_row.items():
        canonical_key = _canonical_data_dictionary_import_key(raw_key)
        if not canonical_key:
            continue
        cleaned_value = _clean_data_dictionary_import_value(raw_value)
        if cleaned_value:
            normalized_row[canonical_key] = cleaned_value

    if default_source_label and not normalized_row.get("source_label"):
        normalized_row["source_label"] = default_source_label
    if default_table_name and not normalized_row.get("table"):
        normalized_row["table"] = default_table_name
    if normalized_row.get("ai_understanding") and not normalized_row.get("meaning"):
        normalized_row["meaning"] = normalized_row["ai_understanding"]

    if not any(normalized_row.get(field) for field in ("table", "field", "code_explanation", "ai_understanding", "meaning")):
        return None
    return normalized_row


def _decode_uploaded_text(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""

    encodings_to_try: List[str] = []
    detected_encoding = str((chardet.detect(raw_bytes) or {}).get("encoding") or "").strip()
    if detected_encoding:
        encodings_to_try.append(detected_encoding)
    encodings_to_try.extend(["utf-8-sig", "utf-8", "gb18030", "gbk"])

    seen: set[str] = set()
    for encoding in encodings_to_try:
        encoding_key = encoding.lower()
        if encoding_key in seen:
            continue
        seen.add(encoding_key)
        try:
            return raw_bytes.decode(encoding)
        except Exception:
            continue
    return raw_bytes.decode("utf-8", errors="ignore")


def _extract_data_dictionary_import_items(
    filename: str,
    raw_bytes: bytes,
    default_source_label: str = "",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    suffix = Path(filename or "").suffix.lower()
    imported_items: List[Dict[str, Any]] = []
    skipped_count = 0
    sheet_names: List[str] = []

    def append_rows(rows: List[Any], table_name: str = "") -> None:
        nonlocal skipped_count
        for row in rows:
            normalized = _normalize_imported_data_dictionary_row(
                row if isinstance(row, dict) else {},
                default_source_label=default_source_label,
                default_table_name=table_name,
            )
            if normalized:
                imported_items.append(normalized)
            else:
                skipped_count += 1

    if suffix == ".json":
        text = _decode_uploaded_text(raw_bytes)
        payload = json.loads(text)
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            append_rows(payload.get("items", []))
        elif isinstance(payload, dict) and isinstance(payload.get("entries"), list):
            append_rows(payload.get("entries", []))
        elif isinstance(payload, dict) and isinstance(payload.get("tables"), dict):
            for table_name, rows in payload.get("tables", {}).items():
                if isinstance(rows, list):
                    append_rows(rows, table_name=str(table_name or "").strip())
        elif isinstance(payload, list):
            append_rows(payload)
        elif isinstance(payload, dict):
            append_rows([payload])
        else:
            raise ValueError("JSON 数据字典格式不支持")
    elif suffix == ".csv":
        text = _decode_uploaded_text(raw_bytes)
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
        append_rows(frame.to_dict(orient="records"))
    elif suffix in {".xlsx", ".xls"}:
        workbook = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None, dtype=str)
        for sheet_name, frame in workbook.items():
            if frame is None:
                continue
            safe_sheet_name = str(sheet_name or "").strip()
            if safe_sheet_name:
                sheet_names.append(safe_sheet_name)
            default_table_name = ""
            normalized_sheet_key = _normalize_data_dictionary_import_key(safe_sheet_name)
            if normalized_sheet_key not in {"sheet", "sheet1", "sheet2", "sheet3"}:
                default_table_name = safe_sheet_name
            append_rows(frame.to_dict(orient="records"), table_name=default_table_name)
    else:
        raise ValueError("仅支持 csv、xlsx、xls、json 格式的数据字典导入")

    return imported_items, {
        "file_name": filename,
        "file_type": suffix or "unknown",
        "imported_count": len(imported_items),
        "skipped_count": skipped_count,
        "sheet_names": sheet_names,
    }


def upsert_confirmed_data_dictionary(
    username: str,
    session_id: str,
    source_labels: Any,
    dictionary_items: Any,
    selected_ids: Any = None,
) -> Dict[str, Any]:
    username = str(username or "default").strip() or "default"
    session_id = str(session_id or "").strip()
    normalized_sources = _normalize_source_labels(source_labels)
    default_source = normalized_sources[0] if normalized_sources else ""

    selected_id_set = {
        str(item or "").strip()
        for item in (selected_ids or [])
        if str(item or "").strip()
    }

    normalized_items: List[Dict[str, Any]] = []
    for raw_item in (dictionary_items or []):
        normalized = _normalize_data_dictionary_item(raw_item)
        if not normalized:
            continue
        if selected_id_set and normalized["id"] not in selected_id_set:
            continue
        if not normalized.get("source_label") and default_source:
            normalized["source_label"] = default_source
        normalized_items.append(normalized)

    if not normalized_items:
        return {
            "added_count": 0,
            "updated_count": 0,
            "total_count": len(_load_user_config(username, "data_dictionary_knowledge_base.json", {"entries": []}).get("entries", [])),
            "saved_item_ids": [],
            "source_labels": normalized_sources,
        }

    kb_data = _load_user_config(username, "data_dictionary_knowledge_base.json", {"entries": []})
    entries = kb_data.get("entries", [])
    if not isinstance(entries, list):
        entries = []

    now_iso = datetime.now().isoformat(timespec="seconds")
    added_count = 0
    updated_count = 0
    saved_item_ids: List[str] = []

    def _entry_key(item: Dict[str, Any]) -> str:
        return "|".join([
            str(item.get("source_label", "") or "").strip().lower(),
            str(item.get("table", "") or "").strip().lower(),
            str(item.get("field", "") or "").strip().lower(),
        ])

    for item in normalized_items:
        saved_item_ids.append(item["id"])
        candidate = {
            **item,
            "session_id": session_id,
            "confirmed_at": now_iso,
            "updated_at": now_iso,
        }
        key = _entry_key(candidate)
        matched_index = -1
        for idx, existing in enumerate(entries):
            if not isinstance(existing, dict):
                continue
            if _entry_key(existing) == key:
                matched_index = idx
                break

        if matched_index >= 0:
            existing_entry = entries[matched_index] if isinstance(entries[matched_index], dict) else {}
            if not candidate.get("code_explanation"):
                candidate["code_explanation"] = str(existing_entry.get("code_explanation") or "")
            if not candidate.get("ai_understanding"):
                candidate["ai_understanding"] = str(existing_entry.get("ai_understanding") or existing_entry.get("meaning") or "")
            if not candidate.get("meaning"):
                candidate["meaning"] = str(candidate.get("ai_understanding") or existing_entry.get("meaning") or "")
            if not candidate.get("question"):
                candidate["question"] = str(existing_entry.get("question") or "")
            if not candidate.get("confidence"):
                candidate["confidence"] = str(existing_entry.get("confidence") or "")
            if not candidate.get("analysis_usage"):
                candidate["analysis_usage"] = str(existing_entry.get("analysis_usage") or "")
            if not candidate.get("aliases"):
                candidate["aliases"] = list(existing_entry.get("aliases") or [])
            candidate["created_at"] = str(existing_entry.get("created_at") or existing_entry.get("confirmed_at") or now_iso)
            entries[matched_index] = candidate
            updated_count += 1
        else:
            candidate["created_at"] = now_iso
            entries.append(candidate)
            added_count += 1

    entries = sorted(
        [item for item in entries if isinstance(item, dict)],
        key=lambda item: _safe_iso_ts(item.get("updated_at") or item.get("confirmed_at") or ""),
        reverse=True,
    )[:800]
    kb_data["entries"] = entries
    _save_user_config(username, "data_dictionary_knowledge_base.json", kb_data)

    return {
        "added_count": added_count,
        "updated_count": updated_count,
        "total_count": len(entries),
        "saved_item_ids": saved_item_ids,
        "source_labels": normalized_sources,
    }


def build_confirmed_data_dictionary_context(
    username: str, user_query: str,
    preferred_source_labels: Optional[List[str]] = None,
    analysis_language: str = "zh-CN", max_items: int = 18, max_chars: int = 2600,
    preferred_source_ids: Optional[List[str]] = None,
) -> str:
    """Only selected physical sources grant access to deterministic fused semantics."""
    from confirmed_dictionary_sources import ensure_dictionary

    if not username or not preferred_source_ids:
        return ""
    root = Path(_get_user_config_dir(username))
    contexts = []
    for source_id in dict.fromkeys(preferred_source_ids):
        try:
            store, _ = ensure_dictionary(root, source_id)
            contexts = [*contexts, store.context([source_id], user_query, max_items, max_chars)]
        except LookupError:
            continue  # No physical snapshot: never promote legacy model guesses.
        except Exception:
            logging.getLogger(__name__).exception("Confirmed dictionary context unavailable")
    return "\n".join(value for value in contexts if value)[:max_chars]


def build_database_context_snapshot(db_type: str, config: dict) -> Dict[str, Any]:
    """提取数据库结构快照，用于注入分析上下文。"""
    normalized_type = normalize_db_type(db_type)
    protocol_type = get_db_protocol_type(normalized_type)
    config = config or {}

    # MaxCompute 走专用路径
    if normalized_type == "maxcompute":
        return _build_maxcompute_context_snapshot(config)
    if normalized_type == "dataworks":
        return _build_dataworks_context_snapshot(config)

    database_name = str(config.get("database", "") or "").strip()

    if normalized_type != "sqlite" and not database_name:
        raise ValueError("请先选择数据库名称后再导入上下文")

    from sqlalchemy import inspect

    engine = build_db_engine(normalized_type, config)
    inspector = inspect(engine)

    source_label = (
        f"{normalized_type}@{database_name}"
        if normalized_type == "sqlite"
        else f"{normalized_type}@{str(config.get('host', 'localhost') or 'localhost').strip()}:{str(config.get('port', '') or DB_DEFAULT_PORTS.get(normalized_type, '')).strip() or DB_DEFAULT_PORTS.get(normalized_type, '')}/{database_name}"
    )

    lines: List[str] = [
        "# 数据库知识库上下文快照",
        f"- 数据源: {source_label}",
        f"- 导入时间: {datetime.now().isoformat(timespec='seconds')}",
        "",
    ]

    table_targets: List[Tuple[Optional[str], str]] = []

    if protocol_type in ("postgresql", "mssql", "oracle"):
        try:
            schema_names = inspector.get_schema_names()
        except Exception:
            schema_names = []

        for schema_name in schema_names:
            if not schema_name:
                continue
            lower_schema = str(schema_name).lower()
            upper_schema = str(schema_name).upper()

            if protocol_type == "postgresql" and lower_schema in {"pg_catalog", "information_schema", "pg_toast"}:
                continue
            if protocol_type == "mssql" and upper_schema in {"INFORMATION_SCHEMA", "SYS"}:
                continue
            if protocol_type == "oracle" and upper_schema in {"SYS", "SYSTEM", "XDB", "MDSYS", "CTXSYS", "WMSYS"}:
                continue

            try:
                schema_tables = inspector.get_table_names(schema=schema_name)
            except Exception:
                schema_tables = []

            for table_name in schema_tables:
                table_targets.append((schema_name, table_name))
    else:
        try:
            base_tables = inspector.get_table_names()
        except Exception:
            base_tables = []
        for table_name in base_tables:
            table_targets.append((None, table_name))

    table_targets = sorted(table_targets, key=lambda item: ((item[0] or ""), item[1]))
    total_available_tables = len(table_targets)
    truncated_tables = total_available_tables > _DB_METADATA_TABLE_LIMIT
    if truncated_tables:
        table_targets = table_targets[:_DB_METADATA_TABLE_LIMIT]
    skip_row_counts = total_available_tables > _DB_ROW_COUNT_SKIP_THRESHOLD or _coerce_bool_property(config.get("skip_row_counts"))

    total_tables = 0
    total_columns = 0
    table_records: List[Dict[str, Any]] = []
    relationship_records: List[Dict[str, Any]] = []
    table_record_lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    table_display_lookup: Dict[Tuple[str, str], str] = {}

    with engine.connect() as conn:
        for schema_name, table_name in table_targets:
            total_tables += 1

            try:
                columns = inspector.get_columns(table_name, schema=schema_name)
            except Exception:
                columns = []

            total_columns += len(columns)

            try:
                pk_info = inspector.get_pk_constraint(table_name, schema=schema_name) or {}
                pk_columns = set(pk_info.get("constrained_columns") or [])
            except Exception:
                pk_columns = set()

            table_comment = ""
            try:
                comment_payload = inspector.get_table_comment(table_name, schema=schema_name) or {}
                table_comment = str(comment_payload.get("text") or "").strip()
            except Exception:
                table_comment = ""

            row_count: Optional[int] = None
            if not skip_row_counts:
                try:
                    qualified_table_name = _build_qualified_table_name(schema_name, table_name, protocol_type)
                    row_count_result = conn.execute(text(f"SELECT COUNT(*) AS cnt FROM {qualified_table_name}"))
                    row_count_value = row_count_result.scalar()
                    row_count = int(row_count_value) if row_count_value is not None else 0
                except Exception:
                    row_count = None

            display_table_name = f"{schema_name}.{table_name}" if schema_name else table_name
            lines.append(f"## 表: {display_table_name}")
            lines.append(f"- 数据量(行数): {row_count if row_count is not None else '未知'}")
            lines.append(f"- 字段数量: {len(columns)}")
            if table_comment:
                lines.append(f"- 表定义/说明: {table_comment}")

            table_record: Dict[str, Any] = {
                "schema": schema_name or "",
                "name": display_table_name,
                "table_name": table_name,
                "row_count": row_count,
                "column_count": len(columns),
                "table_comment": table_comment,
                "business_domain": _infer_table_business_domain(table_name, schema_name),
                "table_kind": _classify_table_kind(table_name, columns),
                "importance_score": _table_importance_score(table_name, row_count, columns, 0),
                "columns": [],
                "relationships": [],
            }
            table_key = (str(schema_name or "").strip(), table_name)
            table_record_lookup[table_key] = table_record
            table_display_lookup[table_key] = display_table_name

            if not columns:
                lines.append("- 字段信息: 无法读取")
                lines.append("")
                table_records.append(table_record)
                continue

            lines.append("| 字段名 | 数据类型 | 可空 | 默认值 | 字段定义/说明 | 主键 |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for column in columns:
                column_name = str(column.get("name") or "")
                column_type = _escape_md_cell(column.get("type") or "")
                nullable = "是" if column.get("nullable", True) else "否"
                default_value = _escape_md_cell(column.get("default") or "")
                definition_text = _escape_md_cell(column.get("comment") or column.get("definition") or "")
                is_pk = "是" if column_name in pk_columns else "-"
                lines.append(
                    f"| {_escape_md_cell(column_name)} | {column_type} | {nullable} | {default_value} | {definition_text} | {is_pk} |"
                )
                table_record["columns"].append(
                    {
                        "name": column_name,
                        "type": str(column.get("type") or ""),
                        "nullable": bool(column.get("nullable", True)),
                        "default": str(column.get("default") or ""),
                        "definition": str(column.get("comment") or column.get("definition") or ""),
                        "is_pk": column_name in pk_columns,
                    }
                )
            lines.append("")
            table_records.append(table_record)

        if table_targets:
            lines.append("## 表关系")
            relationship_line_count = 0
            for schema_name, table_name in table_targets:
                source_key = (str(schema_name or "").strip(), table_name)
                try:
                    foreign_keys = inspector.get_foreign_keys(table_name, schema=schema_name)
                except Exception:
                    foreign_keys = []

                for index, foreign_key in enumerate(foreign_keys or []):
                    referred_table = str(foreign_key.get("referred_table") or "").strip()
                    if not referred_table:
                        continue
                    referred_schema = foreign_key.get("referred_schema")
                    referred_schema_key = str(referred_schema if referred_schema is not None else (schema_name or "")).strip()
                    target_key = (referred_schema_key, referred_table)
                    source_display = table_display_lookup.get(source_key) or (f"{schema_name}.{table_name}" if schema_name else table_name)
                    target_display = table_display_lookup.get(target_key) or (f"{referred_schema_key}.{referred_table}" if referred_schema_key else referred_table)
                    constrained_columns = [str(item) for item in (foreign_key.get("constrained_columns") or [])]
                    referred_columns = [str(item) for item in (foreign_key.get("referred_columns") or [])]
                    relationship_name = str(foreign_key.get("name") or "").strip() or f"fk_{source_key[1]}_{target_key[1]}_{index}"
                    relationship_record = {
                        "name": relationship_name,
                        "source_table": source_display,
                        "source_columns": constrained_columns,
                        "target_table": target_display,
                        "target_columns": referred_columns,
                    }
                    relationship_records.append(relationship_record)
                    source_record = table_record_lookup.get(source_key)
                    if isinstance(source_record, dict):
                        source_record.setdefault("relationships", []).append(relationship_record)
                        source_record["importance_score"] = int(source_record.get("importance_score") or 0) + 8

                    source_column_text = ",".join(constrained_columns) or "?"
                    target_column_text = ",".join(referred_columns) or "?"
                    lines.append(
                        f"- {source_display}.{source_column_text} -> {target_display}.{target_column_text} ({relationship_name})"
                    )
                    relationship_line_count += 1

            if relationship_line_count == 0:
                lines.append("- 未探查到显式外键关系")
            lines.append("")

    engine.dispose()

    if truncated_tables:
        lines.append(f"*(大型数据库保护：本次仅导入前 {_DB_METADATA_TABLE_LIMIT} / {total_available_tables} 张表。请使用数据脉络搜索/业务域过滤继续定位。)*")
    if skip_row_counts:
        lines.append("*(大型数据库保护：已跳过逐表 COUNT(*)，避免对生产库造成额外压力。)*")

    domain_groups = _build_domain_groups(table_records)

    lines.insert(3, f"- 表数量: {total_available_tables}{'（已截断导入）' if truncated_tables else ''}")
    lines.insert(4, f"- 字段总数: {total_columns}")
    lines.insert(5, f"- 关系总数: {len(relationship_records)}")
    if domain_groups:
        lines.insert(6, "- 业务域分组: " + ", ".join(f"{item['domain']}({item['table_count']})" for item in domain_groups[:12]))

    return {
        "source_label": source_label,
        "database": database_name,
        "table_count": total_available_tables,
        "loaded_table_count": total_tables,
        "column_count": total_columns,
        "relationship_count": len(relationship_records),
        "tables": table_records,
        "relationships": relationship_records,
        "domain_groups": domain_groups,
        "truncated": truncated_tables,
        "large_graph": bool(total_available_tables >= 100),
        "metadata_strategy": "large_db_guarded" if (truncated_tables or skip_row_counts) else "full_metadata",
        "summary": f"{source_label} 共 {total_tables} 张表、{total_columns} 个字段、{len(relationship_records)} 条关系",
        "context_text": "\n".join(lines).strip(),
    }


def _sync_database_knowledge_source(
    username: str,
    db_type: str,
    config: dict,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    snapshot = build_database_context_snapshot(db_type, config)
    kb_entry = upsert_database_knowledge_source(username, db_type, config, snapshot)
    return snapshot, kb_entry


def _schema_table_id(schema_name: Optional[str], table_name: str) -> str:
    schema_part = str(schema_name or "default").strip() or "default"
    table_part = str(table_name or "table").strip() or "table"
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{schema_part}.{table_part}").strip("_")


def build_database_schema_graph(db_type: str, config: dict) -> Dict[str, Any]:
    """Build ChartDB-style table/relationship graph metadata from a live database."""
    normalized_type = normalize_db_type(db_type)
    protocol_type = get_db_protocol_type(normalized_type)
    config = config or {}

    # MaxCompute 走专用路径
    if normalized_type == "maxcompute":
        return _build_maxcompute_schema_graph(config)
    if normalized_type == "dataworks":
        return _build_dataworks_schema_graph(config)

    database_name = str(config.get("database", "") or "").strip()

    if normalized_type != "sqlite" and not database_name:
        raise ValueError("请先选择数据库名称后再生成关系图")

    from sqlalchemy import inspect

    engine = build_db_engine(normalized_type, config)
    inspector = inspect(engine)

    source_label = (
        f"{normalized_type}@{database_name}"
        if normalized_type == "sqlite"
        else f"{normalized_type}@{str(config.get('host', 'localhost') or 'localhost').strip()}:{str(config.get('port', '') or DB_DEFAULT_PORTS.get(normalized_type, '')).strip() or DB_DEFAULT_PORTS.get(normalized_type, '')}/{database_name}"
    )

    table_targets: List[Tuple[Optional[str], str]] = []
    if protocol_type in ("postgresql", "mssql", "oracle"):
        try:
            schema_names = inspector.get_schema_names()
        except Exception:
            schema_names = []

        for schema_name in schema_names:
            if not schema_name:
                continue
            lower_schema = str(schema_name).lower()
            upper_schema = str(schema_name).upper()
            if protocol_type == "postgresql" and lower_schema in {"pg_catalog", "information_schema", "pg_toast"}:
                continue
            if protocol_type == "mssql" and upper_schema in {"INFORMATION_SCHEMA", "SYS"}:
                continue
            if protocol_type == "oracle" and upper_schema in {"SYS", "SYSTEM", "XDB", "MDSYS", "CTXSYS", "WMSYS"}:
                continue
            try:
                schema_tables = inspector.get_table_names(schema=schema_name)
            except Exception:
                schema_tables = []
            for table_name in schema_tables:
                table_targets.append((schema_name, table_name))
    else:
        try:
            base_tables = inspector.get_table_names()
        except Exception:
            base_tables = []
        for table_name in base_tables:
            table_targets.append((None, table_name))

    table_targets = sorted(table_targets, key=lambda item: ((item[0] or ""), item[1]))
    total_available_tables = len(table_targets)
    truncated_tables = total_available_tables > _DB_GRAPH_TABLE_LIMIT
    if truncated_tables:
        table_targets = table_targets[:_DB_GRAPH_TABLE_LIMIT]
    skip_row_counts = total_available_tables > _DB_ROW_COUNT_SKIP_THRESHOLD or _coerce_bool_property(config.get("skip_row_counts"))
    tables: List[Dict[str, Any]] = []
    relationships: List[Dict[str, Any]] = []
    table_id_lookup: Dict[Tuple[str, str], str] = {}

    with engine.connect() as conn:
        for schema_name, table_name in table_targets:
            table_id = _schema_table_id(schema_name, table_name)
            schema_key = str(schema_name or "").strip()
            table_id_lookup[(schema_key, table_name)] = table_id
            display_name = f"{schema_name}.{table_name}" if schema_name else table_name

            try:
                columns = inspector.get_columns(table_name, schema=schema_name)
            except Exception:
                columns = []

            try:
                pk_info = inspector.get_pk_constraint(table_name, schema=schema_name) or {}
                pk_columns = set(pk_info.get("constrained_columns") or [])
            except Exception:
                pk_columns = set()

            row_count: Optional[int] = None
            if not skip_row_counts:
                try:
                    qualified_table_name = _build_qualified_table_name(schema_name, table_name, protocol_type)
                    row_count_value = conn.execute(text(f"SELECT COUNT(*) AS cnt FROM {qualified_table_name}")).scalar()
                    row_count = int(row_count_value) if row_count_value is not None else 0
                except Exception:
                    row_count = None

            table_columns = []
            for column in columns:
                column_name = str(column.get("name") or "")
                table_columns.append(
                    {
                        "name": column_name,
                        "type": str(column.get("type") or ""),
                        "nullable": bool(column.get("nullable", True)),
                        "default": str(column.get("default") or ""),
                        "definition": str(column.get("comment") or column.get("definition") or ""),
                        "is_pk": column_name in pk_columns,
                    }
                )

            tables.append(
                {
                    "id": table_id,
                    "schema": schema_key,
                    "name": table_name,
                    "display_name": display_name,
                    "row_count": row_count,
                        "column_count": len(table_columns),
                        "business_domain": _infer_table_business_domain(table_name, schema_name),
                        "table_kind": _classify_table_kind(table_name, table_columns),
                        "importance_score": _table_importance_score(table_name, row_count, table_columns, 0),
                    "columns": table_columns,
                }
            )

        for schema_name, table_name in table_targets:
            source_table_id = table_id_lookup.get((str(schema_name or "").strip(), table_name))
            if not source_table_id:
                continue

            try:
                foreign_keys = inspector.get_foreign_keys(table_name, schema=schema_name)
            except Exception:
                foreign_keys = []

            for index, foreign_key in enumerate(foreign_keys or []):
                referred_table = str(foreign_key.get("referred_table") or "").strip()
                if not referred_table:
                    continue
                referred_schema = foreign_key.get("referred_schema")
                referred_schema_key = str(referred_schema if referred_schema is not None else (schema_name or "")).strip()
                target_table_id = table_id_lookup.get((referred_schema_key, referred_table))
                if not target_table_id and not referred_schema_key:
                    target_table_id = table_id_lookup.get(("", referred_table))
                if not target_table_id:
                    continue

                constrained_columns = [str(item) for item in (foreign_key.get("constrained_columns") or [])]
                referred_columns = [str(item) for item in (foreign_key.get("referred_columns") or [])]
                fk_name = str(foreign_key.get("name") or "").strip()
                relationship_id = re.sub(
                    r"[^A-Za-z0-9_.-]+",
                    "_",
                    fk_name or f"fk_{source_table_id}_{target_table_id}_{index}",
                ).strip("_")

                relationships.append(
                    {
                        "id": relationship_id,
                        "name": fk_name or relationship_id,
                        "source_table_id": source_table_id,
                        "source_columns": constrained_columns,
                        "target_table_id": target_table_id,
                        "target_columns": referred_columns,
                        "relationship_type": "many_to_one",
                    }
                )
                for table_item in tables:
                    if table_item.get("id") in {source_table_id, target_table_id}:
                        table_item["importance_score"] = int(table_item.get("importance_score") or 0) + 8

    engine.dispose()

    domain_groups = _build_domain_groups(tables)

    return {
        "source_label": source_label,
        "db_type": normalized_type,
        "protocol_type": protocol_type,
        "database": database_name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tables": tables,
        "relationships": relationships,
        "domain_groups": domain_groups,
        "total_table_count": total_available_tables,
        "truncated": truncated_tables,
        "large_graph": bool(total_available_tables >= 100),
        "metadata_strategy": "large_db_guarded" if (truncated_tables or skip_row_counts) else "full_metadata",
        "render_limit_hint": 120,
        "summary": f"{source_label} 共 {total_available_tables} 张表、{len(relationships)} 条外键关系{'（前端默认分层展示）' if total_available_tables >= 100 else ''}",
    }


def _profile_workspace_file(file_path: Path, workspace_root: Path) -> Dict[str, Any]:
    relative_path = str(file_path.relative_to(workspace_root))
    profile: Dict[str, Any] = {
        "name": file_path.name,
        "path": relative_path,
        "size": file_path.stat().st_size if file_path.exists() else 0,
        "extension": file_path.suffix.lower().lstrip("."),
        "status": "listed",
        "columns": [],
        "row_count_sampled": None,
    }

    extension = file_path.suffix.lower()
    try:
        if extension == ".parquet":
            import pyarrow.parquet as pq
            with pq.ParquetFile(file_path) as dataset:
                names = dataset.schema_arrow.names[:80]
                batch = next(dataset.iter_batches(batch_size=1000, columns=names), None)
                count = batch.num_rows if batch is not None else 0
                return {**profile, "status": "profiled", "row_count_sampled": count,
                        "row_count": dataset.metadata.num_rows,
                        "column_count": len(dataset.schema_arrow),
                        "columns": [{"name": name, "dtype": str(dataset.schema_arrow.field(name).type),
                                     "non_null_sampled": count - batch.column(index).null_count if batch is not None else 0,
                                     "null_sampled": batch.column(index).null_count if batch is not None else 0,
                                     "sample_values": [str(value)[:80] for value in batch.column(index).slice(0, 3).to_pylist() if value is not None] if batch is not None else []}
                                    for index, name in enumerate(names)]}
        if extension in {".csv", ".tsv", ".txt"}:
            separator = "\t" if extension == ".tsv" else ","
            df = pd.read_csv(file_path, nrows=1000, sep=separator)
        elif extension in {".xlsx", ".xls"}:
            df = pd.read_excel(file_path, nrows=1000)
        elif extension == ".json":
            df = pd.read_json(file_path)
            if len(df) > 1000:
                df = df.head(1000)
        else:
            return profile

        profile["status"] = "profiled"
        profile["row_count_sampled"] = int(len(df))
        profile["column_count"] = int(len(df.columns))
        profile["columns"] = [
            {
                "name": str(column),
                "dtype": str(df[column].dtype),
                "non_null_sampled": int(df[column].notna().sum()),
                "null_sampled": int(df[column].isna().sum()),
                "sample_values": [str(value)[:80] for value in df[column].dropna().head(3).tolist()],
            }
            for column in df.columns[:80]
        ]
    except Exception as exc:
        profile["status"] = "profile_failed"
        profile["error"] = str(exc)[:240]
    return profile


def _collect_workspace_file_profiles(session_id: str, username: str) -> List[Dict[str, Any]]:
    workspace_root = Path(get_session_workspace(session_id, username)).resolve()
    profiles: List[Dict[str, Any]] = []
    excluded_dirs = {"generated", ".lib", "__pycache__"}

    for file_path in sorted(workspace_root.rglob("*")):
        if not file_path.is_file():
            continue
        relative_parts = file_path.relative_to(workspace_root).parts
        if any(part in excluded_dirs or part.startswith(".") for part in relative_parts):
            continue
        profiles.append(_profile_workspace_file(file_path, workspace_root))
        if len(profiles) >= 30:
            break
    return profiles


def _build_uploaded_file_analysis_context(
    file_profiles: List[Dict[str, Any]],
    db_graphs: List[Dict[str, Any]],
    analysis_language: str = "zh-CN",
    max_files: int = 8,
    max_columns_per_file: int = 12,
    max_chars: int = 2600,
) -> str:
    if not isinstance(file_profiles, list) or not file_profiles:
        return ""

    db_lookup: Dict[str, List[Dict[str, str]]] = {}
    for graph in db_graphs or []:
        if not isinstance(graph, dict):
            continue
        source_label = str(graph.get("source_label", "") or "").strip() or str(graph.get("db_type", "") or "database")
        for table in graph.get("tables", []) or []:
            if not isinstance(table, dict):
                continue
            table_name = str(table.get("display_name") or table.get("name") or "").strip()
            for column in table.get("columns", []) or []:
                if not isinstance(column, dict):
                    continue
                column_name = str(column.get("name", "") or "").strip()
                normalized = _normalize_context_identifier(column_name)
                if not normalized:
                    continue
                db_lookup.setdefault(normalized, []).append(
                    {
                        "source_label": source_label,
                        "table": table_name,
                        "column": column_name,
                        "definition": _shorten_text(column.get("definition", ""), max_len=40),
                    }
                )

    lines: List[str] = []
    lines.append("Uploaded file semantic context for this session:" if normalize_analysis_language(analysis_language) == "en" else "当前会话的上传文件语义上下文：")

    profiled_files = 0
    linked_fields = 0
    for profile in file_profiles[:max_files]:
        if not isinstance(profile, dict):
            continue
        path_text = str(profile.get("path") or profile.get("name") or "file").strip()
        status = str(profile.get("status") or "listed").strip()
        if normalize_analysis_language(analysis_language) == "en":
            lines.append(
                f"- File: {path_text} (status={status}, sampled_rows={profile.get('row_count_sampled') if profile.get('row_count_sampled') is not None else '-'}, columns={profile.get('column_count') or len(profile.get('columns', []) or [])})"
            )
        else:
            lines.append(
                f"- 文件: {path_text} (状态={status}, 采样行数={profile.get('row_count_sampled') if profile.get('row_count_sampled') is not None else '-'}, 字段数={profile.get('column_count') or len(profile.get('columns', []) or [])})"
            )

        columns = [item for item in (profile.get("columns", []) or []) if isinstance(item, dict)]
        if not columns:
            if profile.get("error"):
                lines.append(f"  - 画像说明: {str(profile.get('error') or '').strip()[:160]}")
            continue

        profiled_files += 1
        for column in columns[:max_columns_per_file]:
            column_name = str(column.get("name", "") or "").strip()
            normalized = _normalize_context_identifier(column_name)
            column_type = str(column.get("dtype", "") or "").strip()
            sample_values = ", ".join(str(item or "") for item in (column.get("sample_values", []) or [])[:3])
            column_line = (
                f"  - 字段: {column_name}({column_type or '-'})，非空样本={column.get('non_null_sampled')}, 示例={sample_values or '-'}"
                if normalize_analysis_language(analysis_language) != "en"
                else f"  - Column: {column_name}({column_type or '-'}) non_null_sample={column.get('non_null_sampled')}, examples={sample_values or '-'}"
            )

            matched_targets = []
            seen_targets: set[str] = set()
            for target in db_lookup.get(normalized, []):
                target_key = f"{target['source_label']}|{target['table']}|{target['column']}"
                if target_key in seen_targets:
                    continue
                seen_targets.add(target_key)
                matched_targets.append(target)
                if len(matched_targets) >= 2:
                    break

            if matched_targets:
                linked_fields += 1
                rendered_targets = []
                for target in matched_targets:
                    rendered = f"{target['source_label']}::{target['table']}.{target['column']}"
                    if target["definition"]:
                        rendered += f"({target['definition']})"
                    rendered_targets.append(rendered)
                if normalize_analysis_language(analysis_language) == "en":
                    column_line += f"; probable DB mapping: {'; '.join(rendered_targets)}"
                else:
                    column_line += f"；可能映射到数据库字段: {'；'.join(rendered_targets)}"

            lines.append(column_line)

    if normalize_analysis_language(analysis_language) == "en":
        lines.append(
            f"- Summary: profiled_files={profiled_files}, matched_file_fields={linked_fields}, database_sources={len(db_graphs or [])}"
        )
    else:
        lines.append(
            f"- 汇总: 已画像文件{profiled_files}个，命中数据库关联候选字段{linked_fields}个，关联数据库来源{len(db_graphs or [])}个"
        )

    return trim_text_for_budget("\n".join(lines).strip(), max_chars=max_chars)


def _build_data_profile_skill_markdown(
    username: str,
    session_id: str,
    db_graphs: List[Dict[str, Any]],
    file_profiles: List[Dict[str, Any]],
) -> str:
    generated_at = datetime.now().isoformat(timespec="seconds")
    lines: List[str] = [
        "# Data Exploration SKILL",
        "",
        "## Purpose",
        "",
        "This SKILL captures the current data landscape for subsequent customs risk analysis. Use it before analysis planning, SQL generation, feature engineering, anomaly detection, and report writing.",
        "",
        "## Runtime Context",
        "",
        f"- User: {username or 'default'}",
        f"- Session: {session_id or 'default'}",
        f"- Generated at: {generated_at}",
        "",
        "## Database Sources",
        "",
    ]

    if db_graphs:
        for graph in db_graphs:
            lines.extend(
                [
                    f"### {graph.get('source_label', 'database')}",
                    "",
                    f"- Type: {graph.get('db_type', '-')}",
                    f"- Tables: {len(graph.get('tables', []) or [])}",
                    f"- Relationships: {len(graph.get('relationships', []) or [])}",
                    "",
                ]
            )
            for table in (graph.get("tables", []) or [])[:20]:
                columns = table.get("columns", []) or []
                pk_columns = [col.get("name") for col in columns if col.get("is_pk")]
                key_columns = ", ".join(str(col.get("name")) for col in columns[:12])
                lines.append(
                    f"- `{table.get('display_name') or table.get('name')}`: rows={table.get('row_count', 'unknown')}, columns={len(columns)}, pk={', '.join(pk_columns) or '-'}, key fields={key_columns or '-'}"
                )
            if graph.get("relationships"):
                lines.extend(["", "Relationships:"])
                table_names = {table.get("id"): table.get("display_name") or table.get("name") for table in graph.get("tables", []) or []}
                for relationship in (graph.get("relationships", []) or [])[:30]:
                    source_name = table_names.get(relationship.get("source_table_id"), relationship.get("source_table_id"))
                    target_name = table_names.get(relationship.get("target_table_id"), relationship.get("target_table_id"))
                    lines.append(
                        f"- `{source_name}`.{','.join(relationship.get('source_columns', []) or [])} -> `{target_name}`.{','.join(relationship.get('target_columns', []) or [])}"
                    )
            lines.append("")
    else:
        lines.extend(["- No live database source was available for this report.", ""])

    lines.extend(["## Uploaded / Workspace Files", ""])
    if file_profiles:
        for profile in file_profiles:
            lines.extend(
                [
                    f"### {profile.get('path')}",
                    "",
                    f"- Size: {profile.get('size', 0)} bytes",
                    f"- Type: {profile.get('extension') or '-'}",
                    f"- Profile status: {profile.get('status')}",
                ]
            )
            if profile.get("row_count_sampled") is not None:
                lines.append(f"- Sampled rows: {profile.get('row_count_sampled')}")
            columns = profile.get("columns", []) or []
            if columns:
                lines.append("- Columns:")
                for column in columns[:30]:
                    sample_values = ", ".join(column.get("sample_values", []) or [])
                    lines.append(
                        f"  - `{column.get('name')}` ({column.get('dtype')}), non-null sample={column.get('non_null_sampled')}, examples={sample_values or '-'}"
                    )
            if profile.get("error"):
                lines.append(f"- Profiling note: {profile.get('error')}")
            lines.append("")
    else:
        lines.extend(["- No user-uploaded workspace data files were detected.", ""])

    lines.extend(
        [
            "## Analysis Contract",
            "",
            "When analyzing this workspace:",
            "",
            "1. Prefer the database relationship graph for join planning and entity grain decisions.",
            "2. Treat table primary keys, foreign keys, row counts, and high-null columns as first-order data quality signals.",
            "3. Reconcile uploaded files with database entities before feature engineering; identify duplicate keys, missing periods, and inconsistent code mappings.",
            "4. For customs risk analysis, prioritize import/export主体、商品编码、贸易方式、原产地/目的地、申报价格、数量、税则、许可证件、物流路径 and time-window anomalies.",
            "5. Before producing final conclusions, record assumptions about table joins, missing values, and derived fields.",
            "",
            "## Suggested Next Prompts",
            "",
            "- 基于 Data Exploration SKILL，识别当前数据中最适合开展风险画像的主表和关联表。",
            "- 根据字段完整性、关系图和样本值，为该数据集设计走私违规、逃证逃税、安全准入风险特征。",
            "- 生成一份分阶段分析计划：数据校验、指标构造、异常发现、证据链整理、报告输出。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


@app.post("/api/db/test")
async def test_db_connection(body: dict = Body(...)):
    """测试数据库连接"""
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        normalized_type = normalize_db_type(db_type)

        if normalized_type == "maxcompute":
            odps_client = _build_maxcompute_client(config)
            project = str(odps_client.project or "").strip()
            odps_client.get_project(project)
            try:
                table_page = discover_maxcompute_tables(
                    odps_client, limit=10, schema=_maxcompute_schema_name(config),
                )
                sampled_tables = list(table_page.names)
            except Exception as meta_exc:
                return {
                    "success": True,
                    "message": f"MaxCompute 认证成功，Project: {project}；但表元数据读取受限：{format_db_error(meta_exc, normalized_type)}",
                    "project": project,
                    "metadata_readable": False,
                    "query_ok": False,
                    "query_message": "表元数据不可读，未进行查询验证",
                }

            # 查询层验证：真正执行一条只读 SQL，验证「能否查询表数据」。
            # 之前测试连通只做到 list_tables，即使元数据受限也返回 success=True，
            # 导致用户看到“连接成功”却无法真正取数。此处补上真实取数探测。
            query_ok = False
            query_message = ""
            probe_sql = ""
            if sampled_tables:
                probe_sql = f"SELECT * FROM {_maxcompute_qualified_table(config, sampled_tables[0])} LIMIT 1;"
                try:
                    _maxcompute_read_rows(odps_client, probe_sql, config, max_rows=1)
                    query_ok = True
                    query_message = f"查询验证通过（表 {sampled_tables[0]} LIMIT 1 可取数）"
                except Exception as query_exc:
                    query_message = f"查询验证失败：{format_db_error(query_exc, normalized_type)}"
            else:
                query_message = "当前 Project 下未读取到表，跳过查询验证"

            table_note = f"，可读取 {table_page.total_available} 张表；样例：{'、'.join(sampled_tables[:3])}" if sampled_tables else "，当前未读取到表"
            message = f"MaxCompute 连接成功，Project: {project}{table_note}"
            if query_ok:
                message += "；查询取数验证通过"
            elif sampled_tables:
                message += "；但查询取数验证未通过（可读元数据，暂无法查数据）"
            return {
                "success": True,
                "message": message,
                "project": project,
                "metadata_readable": True,
                "query_ok": query_ok,
                "query_message": query_message,
                "probe_sql": probe_sql,
                "sampled_tables": sampled_tables,
                "table_count": table_page.total_available,
            }

        if normalized_type == "dataworks":
            message = _test_dataworks_connection(config)
            return {"success": True, "message": message}

        if normalized_type == "mongodb":
            try:
                import pymongo  # type: ignore
            except ImportError:
                raise ImportError("缺少 MongoDB 驱动，请安装 `pymongo`")
            host = str(config.get("host", "localhost") or "localhost").strip()
            port = int(str(config.get("port", "") or "").strip() or 27017)
            user = str(config.get("user", "") or "").strip() or None
            password = config.get("password") or None
            client = pymongo.MongoClient(
                host=host, port=port,
                username=user, password=str(password) if password else None,
                serverSelectionTimeoutMS=5000,
            )
            client.server_info()
            client.close()
            return {"success": True, "message": "MongoDB 连接成功"}

        engine = build_db_engine(db_type, config)
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        finally:
            engine.dispose()
        provider_note = DB_PROVIDER_NOTES.get(normalized_type, "")
        message = "Connection successful"
        if provider_note:
            message += f"。{provider_note}"
        return {"success": True, "message": message}
    except HTTPException:
        raise
    except Exception as e:
        print(f"DB Test Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.post("/api/db/list-databases")
async def list_databases(body: dict = Body(...)):
    """根据连接参数拉取数据库名称列表，用于前端数据库下拉选择。"""
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        databases = list_accessible_databases(db_type, config)
        return {"success": True, "databases": databases}
    except Exception as e:
        print(f"DB List Databases Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.post("/api/db/list-tables")
async def list_database_tables(body: dict = Body(...), request: Request = None, owner: str = ""):
    """List physical table names with bounded pagination, including large ODPS projects.

    关键字同时找表名和字段名。字段名来自该账户已保存的同一连接的表目录；没有目录时只找表名。
    """
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        query = str(body.get("query") or "").strip()[:200]
        offset = int(body.get("offset", 0) or 0)
        limit = max(1, min(int(body.get("limit", 200) or 200), 500))
        normalized_type = normalize_db_type(db_type)
        if normalized_type != "maxcompute":
            raise ValueError("当前表名分页接口仅用于 ODPS / MaxCompute 数据源。")
        # HTTP 请求只认令牌里的账户；MCP 服务在进程内调用时由 owner 参数给出账户。
        account = get_current_user_from_token(request) if request is not None else (owner or None)
        client = _build_maxcompute_client(config)
        names = maxcompute_all_table_names(client, schema=_maxcompute_schema_name(config))
        folded = query.casefold()
        matched = [name for name in names if folded in name.casefold()] if folded else list(names)
        field_matches = _table_catalog_field_matched_tables(account, config, query) if folded else None
        if field_matches:
            listed = set(matched)
            matched.extend(name for name in names if name in field_matches and name not in listed)
        page_names = matched[offset:offset + limit]
        return {
            "success": True,
            "tables": [{"name": name, "display_name": name} for name in page_names],
            "total_available": len(names),
            "total_matched": len(matched),
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(page_names) < len(matched),
            "field_search": bool(field_matches),
        }
    except Exception as e:
        print(f"DB List Tables Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.post("/api/db/context/load")
async def load_db_context_into_session(body: dict = Body(...)):
    """将当前数据库结构导入会话上下文，作为分析知识库。"""
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        session_id = str(body.get("session_id", "default") or "default")
        username = str(body.get("username", "default") or "default")

        workspace_dir = get_session_workspace(session_id, username)
        generated_dir = Path(workspace_dir) / "generated"
        generated_dir.mkdir(parents=True, exist_ok=True)

        source_fingerprint = build_db_context_cache_key(db_type, config)
        existing_context = SESSION_DB_CONTEXT.get((username, session_id), {})
        existing_context_text = str(existing_context.get("context_text", "") or "").strip()
        existing_snapshot_file = str(existing_context.get("snapshot_file", "") or "").strip()
        existing_snapshot_path = generated_dir / existing_snapshot_file if existing_snapshot_file else None
        existing_snapshot_exists = bool(existing_snapshot_path and existing_snapshot_path.exists())

        if (
            existing_context.get("source_fingerprint") == source_fingerprint
            and existing_context_text
            and (not existing_snapshot_file or existing_snapshot_exists)
        ):
            existing_snapshot_url = str(existing_context.get("snapshot_url", "") or "").strip()
            if not existing_snapshot_url and existing_snapshot_file:
                existing_snapshot_url = build_download_url(f"{username}/{session_id}/generated/{existing_snapshot_file}")

            loaded_at = str(existing_context.get("loaded_at", "") or "").strip() or datetime.now().isoformat(timespec="seconds")
            return {
                "success": True,
                "already_loaded": True,
                "message": "当前数据库上下文已生成，无需重复导入",
                "source_label": existing_context.get("source_label", ""),
                "table_count": existing_context.get("table_count", 0),
                "column_count": existing_context.get("column_count", 0),
                "relationship_count": existing_context.get("relationship_count", 0),
                "context_length": len(existing_context_text),
                "snapshot_file": existing_snapshot_file or None,
                "snapshot_url": existing_snapshot_url or None,
                "knowledge_summary": existing_context.get("knowledge_summary", ""),
                "loaded_at": loaded_at,
            }

        snapshot, kb_entry = await asyncio.to_thread(_sync_database_knowledge_source, username, db_type, config)
        context_text = snapshot.get("context_text", "")

        safe_db_name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(snapshot.get("database") or "database")).strip("_") or "database"
        base_name = f"Database_Context_{safe_db_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        md_path = _save_md(context_text, base_name, str(generated_dir))

        file_url = None
        if md_path:
            file_url = build_download_url(f"{username}/{session_id}/generated/{Path(md_path).name}")

        loaded_at = datetime.now().isoformat(timespec="seconds")

        SESSION_DB_CONTEXT[(username, session_id)] = {
            "context_text": context_text,
            "source_label": snapshot.get("source_label", ""),
            "table_count": snapshot.get("table_count", 0),
            "column_count": snapshot.get("column_count", 0),
            "relationship_count": snapshot.get("relationship_count", 0),
            "tables": snapshot.get("tables", []),
            "relationships": snapshot.get("relationships", []),
            "loaded_at": loaded_at,
            "snapshot_file": Path(md_path).name if md_path else "",
            "snapshot_url": file_url or "",
            "knowledge_summary": kb_entry.get("summary", ""),
            "source_fingerprint": source_fingerprint,
        }

        return {
            "success": True,
            "message": "数据库上下文已导入当前会话",
            "source_label": snapshot.get("source_label", ""),
            "table_count": snapshot.get("table_count", 0),
            "column_count": snapshot.get("column_count", 0),
            "relationship_count": snapshot.get("relationship_count", 0),
            "context_length": len(context_text),
            "snapshot_file": Path(md_path).name if md_path else None,
            "snapshot_url": file_url,
            "knowledge_summary": kb_entry.get("summary", ""),
            "loaded_at": loaded_at,
        }
    except Exception as e:
        print(f"DB Context Load Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.post("/api/db/schema/graph")
async def load_db_schema_graph(body: dict = Body(...)):
    """返回数据库表/字段/外键关系图，用于前端可视化。"""
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        graph = build_database_schema_graph(db_type, config)
        return {"success": True, "graph": graph, "message": graph.get("summary", "关系图已生成")}
    except Exception as e:
        print(f"DB Schema Graph Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.post("/api/data/profile-report")
async def create_data_profile_report(body: dict = Body(...)):
    """生成上传文件语义上下文与数据库关联概览，并刷新数据库知识库。"""
    try:
        session_id = str(body.get("session_id", "default") or "default")
        username = str(body.get("username", "default") or "default")
        selected_database_sources = body.get("selected_database_sources", [])

        db_graphs: List[Dict[str, Any]] = []
        refreshed_knowledge_sources: List[str] = []
        source_candidates: List[Dict[str, Any]] = []
        if isinstance(selected_database_sources, list):
            source_candidates.extend([item for item in selected_database_sources if isinstance(item, dict)])

        db_type = body.get("db_type")
        config = body.get("config")
        if db_type and isinstance(config, dict):
            source_candidates.append({"dbType": db_type, "config": config})

        seen_sources = set()
        primary_snapshot: Optional[Dict[str, Any]] = None
        primary_summary = ""
        for source in source_candidates[:5]:
            source_db_type = source.get("dbType") or source.get("db_type")
            source_config = source.get("config", {}) if isinstance(source.get("config", {}), dict) else {}
            source_key = json.dumps({"db_type": source_db_type, "config": source_config}, sort_keys=True, ensure_ascii=False)
            if source_key in seen_sources:
                continue
            seen_sources.add(source_key)

            try:
                snapshot, kb_entry = await asyncio.to_thread(_sync_database_knowledge_source, username, source_db_type, source_config)
                refreshed_knowledge_sources.append(
                    str(kb_entry.get("summary") or snapshot.get("summary") or source.get("label") or source_db_type or "database").strip()
                )
                if primary_snapshot is None:
                    primary_snapshot = snapshot
                    primary_fingerprint = build_db_context_cache_key(source_db_type, source_config)
                    primary_summary = str(kb_entry.get("summary") or snapshot.get("summary") or "").strip()
            except Exception as snapshot_error:
                refreshed_knowledge_sources.append(
                    f"{source.get('label') or source_db_type or 'database'}: {_format_db_error_raw(snapshot_error, source_db_type)}"
                )

            try:
                db_graphs.append(await asyncio.to_thread(build_database_schema_graph, source_db_type, source_config))
            except Exception as graph_error:
                db_graphs.append(
                    {
                        "source_label": source.get("label") or str(source_db_type or "database"),
                        "db_type": source_db_type,
                        "tables": [],
                        "relationships": [],
                        "error": _format_db_error_raw(graph_error, source_db_type),
                    }
                )

        if primary_snapshot is not None:
            SESSION_DB_CONTEXT[(username, session_id)] = {
                "source_fingerprint": primary_fingerprint,
                "context_text": primary_snapshot.get("context_text", ""),
                "source_label": primary_snapshot.get("source_label", ""),
                "table_count": primary_snapshot.get("table_count", 0),
                "column_count": primary_snapshot.get("column_count", 0),
                "relationship_count": primary_snapshot.get("relationship_count", 0),
                "tables": primary_snapshot.get("tables", []),
                "relationships": primary_snapshot.get("relationships", []),
                "loaded_at": datetime.now().isoformat(timespec="seconds"),
                "snapshot_file": "",
                "snapshot_url": "",
                "knowledge_summary": primary_summary,
            }

        file_profiles = _collect_workspace_file_profiles(session_id, username)
        profiled_files = [item for item in file_profiles if isinstance(item, dict) and (item.get("columns") or item.get("status") == "profiled")]
        if not profiled_files:
            return {
                "success": False,
                "message": "请先上传可画像的数据文件，再生成上传数据语义上下文。",
            }

        session_data_context = _build_uploaded_file_analysis_context(
            file_profiles=file_profiles,
            db_graphs=db_graphs,
            analysis_language="zh-CN",
        )
        SESSION_DATA_PROFILE_CONTEXT[session_id] = {
            "context_text": session_data_context,
            "file_count": len(file_profiles),
            "database_source_count": len(db_graphs),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }

        markdown = _build_data_profile_skill_markdown(username, session_id, db_graphs, file_profiles)

        workspace_dir = get_session_workspace(session_id, username)
        generated_dir = Path(workspace_dir) / "generated"
        generated_dir.mkdir(parents=True, exist_ok=True)
        existing_reports = sorted(generated_dir.glob("Data_Exploration_SKILL_*.md"), key=lambda path: path.stat().st_mtime, reverse=True)
        refreshed_count = len([item for item in refreshed_knowledge_sources if item and ": " not in item])
        knowledge_sync_summary = f"已刷新 {refreshed_count} 个数据库知识来源" if refreshed_count > 0 else "未刷新数据库知识来源"
        if existing_reports:
            latest_report = existing_reports[0]
            return {
                "success": True,
                "skipped": True,
                "message": f"{knowledge_sync_summary}，已刷新上传数据语义上下文，并沿用已有文档：{latest_report.name}。",
                "filename": latest_report.name,
                "file_url": build_download_url(f"{username}/{session_id}/generated/{latest_report.name}"),
                "database_source_count": len(db_graphs),
                "file_count": len(file_profiles),
                "knowledge_summaries": refreshed_knowledge_sources,
                "context_summary": _shorten_text(session_data_context, max_len=220),
                "summary": f"{knowledge_sync_summary}；已刷新 {len(file_profiles)} 个上传文件的语义上下文，并沿用已有文档：{latest_report.name}",
            }
        base_name = f"Data_Exploration_SKILL_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        md_path = _save_md(markdown, base_name, str(generated_dir))
        file_url = build_download_url(f"{username}/{session_id}/generated/{Path(md_path).name}")

        return {
            "success": True,
            "message": f"{knowledge_sync_summary}，上传数据语义上下文与关联文档已生成",
            "filename": Path(md_path).name,
            "file_url": file_url,
            "database_source_count": len(db_graphs),
            "file_count": len(file_profiles),
            "knowledge_summaries": refreshed_knowledge_sources,
            "context_summary": _shorten_text(session_data_context, max_len=220),
            "summary": f"{knowledge_sync_summary}；已整理 {len(file_profiles)} 个上传文件，并为 {len(db_graphs)} 个数据库来源生成关联线索",
        }
    except Exception as e:
        print(f"Data Profile Report Error: {e}")
        return {"success": False, "message": str(e)}


def _offline_business_table_names(username: Optional[str], query: str) -> Tuple[str, ...]:
    if not username or not str(query or "").strip():
        return ()
    try:
        store = KnowledgeStore(Path(_get_user_config_dir(username)) / "business_knowledge")
        hits = store.search(str(query).strip()[:1000], limit=50)
        names: List[str] = []
        for item in hits:
            table_name = str(item.get("table_name") or "").strip()
            description = str(item.get("description") or "")
            alias_match = re.search(r"对应离线业务表名=([^；\s]+)", description)
            names = [*names, *([table_name] if table_name else []), *([alias_match.group(1)] if alias_match else [])]
        return tuple(dict.fromkeys(names))
    except Exception:
        return ()


@app.post("/api/db/generate-sql")
async def generate_sql(request: Request, body: dict = Body(...)):
    """自然语言生成 SQL（自动获取真实数据库 Schema）"""
    try:
        db_type = body.get("db_type", "mysql")
        config = body.get("config", {})
        prompt = body.get("prompt", "")
        model_provider = body.get("model_provider")

        if not prompt:
            return {"success": False, "message": "Prompt is required"}

        # 尝试连接数据库，获取真实 schema
        schema_info = ""
        try:
            normalized_type = normalize_db_type(db_type)
            protocol_type = get_db_protocol_type(normalized_type)

            if normalized_type == "dataworks":
                return {
                    "success": False,
                    "message": "DataWorks 是数据开发/调度/血缘 API 集成入口，不直接执行 SQL。请连接对应 MaxCompute/RDS/PolarDB/ADS 数据源后生成查询。",
                }

            # MaxCompute 专用 schema 获取
            if normalized_type == "maxcompute":
                odps_client = _build_maxcompute_client(config)
                schema_name = _maxcompute_schema_name(config)
                physical_names = maxcompute_all_table_names(odps_client, schema=schema_name)
                username = get_current_user_from_token(request)
                business_names = _offline_business_table_names(username, prompt)
                selected_tables = select_relevant_table_names(
                    physical_names, prompt, business_names, limit=50,
                )
                schema_lines: List[str] = []
                for selected in selected_tables:
                    table_name = selected.physical_name
                    try:
                        cols = _maxcompute_columns(odps_client, table_name, schema_name)
                        partition_fields = _maxcompute_partition_names(odps_client, table_name, schema_name)
                    except Exception:
                        cols = []
                        partition_fields = set()
                    col_defs = [f"  {c.name} {c.type}" + (" PARTITION KEY" if str(c.name).strip() in partition_fields else "") for c in cols]
                    alias_note = f"；离线业务表名: {selected.business_name}" if selected.business_name else ""
                    schema_lines.append(f"-- 实际物理表: {table_name}{alias_note}\nCREATE TABLE {table_name} (\n" + ",\n".join(col_defs) + "\n);")
                schema_lines.append(
                    f"-- Project 共发现 {len(physical_names)} 张表；本次按需求和离线知识选择 {len(selected_tables)} 张候选表。"
                )
                schema_info = "\n\n".join(schema_lines)
            else:
                from sqlalchemy import inspect
                engine = build_db_engine(normalized_type, config)
                inspector = inspect(engine)
                tables = inspector.get_table_names()[:80]
                schema_lines_sql: List[str] = []
                for table_name in tables:
                    columns = inspector.get_columns(table_name)
                    col_defs = []
                    for col in columns:
                        col_type = str(col.get("type", "unknown"))
                        nullable = "NULL" if col.get("nullable", True) else "NOT NULL"
                        default = f" DEFAULT {col['default']}" if col.get("default") else ""
                        col_defs.append(f"  {col['name']} {col_type} {nullable}{default}")
                    pk = inspector.get_pk_constraint(table_name)
                    if pk and pk.get("constrained_columns"):
                        col_defs.append(f"  PRIMARY KEY ({', '.join(pk['constrained_columns'])})")
                    schema_lines_sql.append(f"CREATE TABLE {table_name} (\n" + ",\n".join(col_defs) + "\n);")
                schema_info = "\n\n".join(schema_lines_sql)
                if len(tables) >= 80:
                    schema_lines_sql.append("-- (大型数据库保护：仅展示前 80 张表，请通过数据脉络/上下文定位业务域后再细化 SQL)")
                engine.dispose()
        except Exception as e:
            print(f"Could not fetch schema from DB: {e}")
            schema_info = "(无法自动获取表结构，请确保连接信息正确)"

        methodology_line = ""
        try:
            normalized_prompt_type = normalize_db_type(db_type)
            if normalized_prompt_type == "maxcompute":
                methodology_line = """
    MaxCompute/ODPS 场景必须 SQL-first：先用 ODPS SQL 在分布式引擎端完成过滤、聚合、关联、采样，禁止生成全表拉取后再用 Python 处理的方案。
    Schema 中“实际物理表”才是 SQL 可引用的表名；若同时给出“离线业务表名”，它只用于理解业务含义，SQL 必须改用对应实际物理表名。
    使用 MaxCompute SQL 语法，不生成 MySQL/PostgreSQL 专属语法。只读预览应使用 LIMIT 控制返回行数。"""
        except Exception:
            pass

        if normalize_db_type(db_type) == "maxcompute":
            methodology_line += "\n" + build_sql_dialect_guidance(config)

        system_msg = f"""你是一个精通 SQL 的专家。请根据以下数据库 Schema 和用户需求，生成适用于 {db_type} 数据库的 SQL 查询语句。
    严格基于所提供的 Schema 生成查询，不要虚构不存在的表或列。
    每个 SQL 代码块必须只包含一条只读 SQL 语句；如果需要两条查询，请返回两个独立的 SQL 代码块，而不是把它们放进同一块。
    如果数据库是 PostgreSQL，涉及派生表达式聚合时，必须使用 CTE/子查询，或在 GROUP BY 中重复完整表达式；不要依赖 MySQL 风格的别名分组习惯。
    {methodology_line}
    只返回 SQL 代码块，不要有任何其他文字解释。
    代码块格式如下：
```sql
SELECT ...
```"""
        user_msg = f"数据库 Schema：\n{schema_info}\n\n用户需求：{prompt}"

        llm_client, llm_model, _ = get_runtime_llm(model_provider)
        response = llm_client.chat.completions.create(
            model=llm_model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg}
            ],
            temperature=0.1
        )

        sql_content = response.choices[0].message.content
        # 提取 SQL 代码块
        import re
        sql_match = re.search(r"```sql\n(.*?)\n```", sql_content, re.DOTALL)
        if sql_match:
            sql = sql_match.group(1).strip()
        else:
            sql = sql_content.strip().replace("```sql", "").replace("```", "")

        return {"success": True, "sql": sql}
    except Exception as e:
        print(f"Generate SQL Error: {e}")
        return {"success": False, "message": str(e)}


@app.post("/api/db/execute")
async def execute_db_sql(body: dict = Body(...)):
    """执行 SQL 预览或保存结果到工作区"""
    try:
        db_type = body.get("db_type")
        config = body.get("config", {})
        sql = body.get("sql")
        dataset_name = body.get("dataset_name", "query_result")
        mode = body.get("mode", "overwrite") # overwrite 或 append
        format = body.get("format", "csv") # csv、json 或 parquet
        if format not in {"csv", "json", "parquet"}:
            return {"success": False, "message": "不支持的数据格式"}
        if format == "parquet" and mode == "append":
            return {"success": False, "message": "Parquet 当前支持完整覆盖保存；追加请使用现有 CSV/JSON 模式。"}
        if Path(str(dataset_name)).name != str(dataset_name) or str(dataset_name) in {"", ".", ".."}:
            return {"success": False, "message": "数据集名称必须为文件名"}
        session_id = body.get("session_id", "default")
        username = body.get("username", "default")
        preview = bool(body.get("preview", False))
        max_rows = min(max(int(body.get("max_rows", 20) or 20), 1), 50000)
        execution_mode = str(body.get("execution_mode") or body.get("execute_mode") or "sync").strip().lower()

        if not sql:
            return {"success": False, "message": "SQL is required"}

        safe_sql = _validate_readonly_sql(sql)
        normalized_type = normalize_db_type(db_type)
        protocol_type = get_db_protocol_type(normalized_type)

        if normalized_type == "dataworks":
            return {"success": False, "message": "DataWorks 连接用于项目/调度/血缘 API 集成，不直接执行 SQL。请切换到 MaxCompute/RDS/PolarDB/ADS 数据源执行查询。"}

        # ---- MaxCompute 专用执行路径 ----
        if normalized_type == "maxcompute":
            odps_client = _build_maxcompute_client(config)
            hints = build_maxcompute_sql_hints(config)
            instance = odps_client.run_sql(safe_sql, hints=hints) if execution_mode == "async" else odps_client.execute_sql(safe_sql, hints=hints)
            if execution_mode == "async":
                logview = ""
                try:
                    logview = odps_client.get_logview_address(instance)
                except Exception:
                    logview = ""
                if preview:
                    return {
                        "success": True,
                        "preview": True,
                        "async": True,
                        "instance_id": getattr(instance, "id", ""),
                        "logview": logview,
                        "message": "MaxCompute SQL 已异步提交，可在 Logview 监控；如需读取结果请使用同步执行。",
                    }
                try:
                    instance.wait_for_success()
                except Exception as wait_error:
                    return {"success": False, "message": f"MaxCompute 异步任务执行失败: {wait_error}", "logview": logview}
            result_mc = read_maxcompute_instance_rows(
                instance, max_rows=max_rows, prefer_tunnel=_maxcompute_reader_preference(config),
            )
            columns_mc = list(result_mc.columns)
            rows = list(result_mc.rows)
            truncated_mc = result_mc.truncated
            if preview:
                return {"success": True, "preview": True, "columns": columns_mc,
                        "rows": rows, "row_count": len(rows), "truncated": truncated_mc,
                        "max_rows": max_rows, "reader_mode": result_mc.reader_mode,
                        "tunnel_fallback": result_mc.tunnel_fallback,
                        "message": "MaxCompute SQL 预览成功" + ("；Tunnel 不可达，已自动回退 Result 接口" if result_mc.tunnel_fallback else "")}
            if format == "parquet":
                from dataset_artifacts import write_dataset
                target = Path(get_session_workspace(session_id, username)) / f"{dataset_name}.parquet"
                artifact = write_dataset(
                    [tuple(row.get(name) for name in columns_mc) for row in rows], columns_mc, target,
                    {"dialect": "maxcompute", "truncated": truncated_mc}, csv_compat=False,
                )
                return {"success": True, "message": "MaxCompute 查询已保存为 Parquet",
                        "filename": target.name, "row_count": artifact["row_count"],
                        "columns": columns_mc, "truncated": truncated_mc}
            df_mc = pd.DataFrame(rows, columns=columns_mc if columns_mc else None)
            workspace_dir = get_session_workspace(session_id, username)
            file_ext = ".csv" if format == "csv" else ".json"
            filename = f"{dataset_name}{file_ext}"
            file_path = Path(workspace_dir) / filename
            if format == "csv":
                df_mc.to_csv(file_path, index=False, encoding="utf-8-sig")
            else:
                df_mc.to_json(file_path, orient="records", force_ascii=False, indent=2)
            return {"success": True, "message": f"MaxCompute 查询已保存到 {filename}",
                    "filename": filename, "row_count": len(df_mc), "columns": list(df_mc.columns),
                    "truncated": truncated_mc}

        effective_sql, _ = _normalize_sql_for_dialect(safe_sql, protocol_type)
        engine = build_db_engine(db_type, config)
        try:
            with engine.connect() as conn:
                result = conn.execute(text(effective_sql))
                columns = list(result.keys()) if result.returns_rows else []
                preview_rows: List[Dict[str, Any]] = []
                parquet_rows: List[Tuple[Any, ...]] = []
                truncated = False
                if result.returns_rows and preview:
                    fetched = result.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    preview_rows = [
                        dict(getattr(row, "_mapping", dict(zip(columns, tuple(row)))))
                        for row in fetched[:max_rows]
                    ]
                elif result.returns_rows and format == "parquet":
                    while True:
                        batch = result.fetchmany(8192)
                        if not batch:
                            break
                        parquet_rows.extend(tuple(row) for row in batch)

            if preview:
                return {
                    "success": True,
                    "preview": True,
                    "columns": columns,
                    "rows": preview_rows,
                    "row_count": len(preview_rows),
                    "truncated": truncated,
                    "max_rows": max_rows,
                    "message": "SQL 预览成功",
                }

            if format == "parquet":
                from dataset_artifacts import write_dataset, preview_dataset
                target = Path(get_session_workspace(session_id, username)) / f"{dataset_name}.parquet"
                artifact = write_dataset(parquet_rows, columns, target,
                                         {"dialect": normalized_type, "truncated": False}, csv_compat=False)
                sample = preview_dataset(target, max_rows=min(max_rows, 20))
                return {"success": True, "message": "查询已保存为 Parquet", "filename": target.name,
                        "row_count": artifact["row_count"], "columns": columns, "rows": sample["rows"],
                        "truncated": False, "preview_truncated": artifact["row_count"] > sample["preview_count"]}

            # 使用 pandas 执行查询并保存完整结果
            df = pd.read_sql(text(effective_sql), engine)
        finally:
            engine.dispose()

        workspace_dir = get_session_workspace(session_id, username)
        file_ext = ".csv" if format == "csv" else ".json"
        filename = f"{dataset_name}{file_ext}"
        file_path = Path(workspace_dir) / filename

        if mode == "append" and file_path.exists():
            if format == "csv":
                old_df = pd.read_csv(file_path)
                new_df = pd.concat([old_df, df], ignore_index=True)
                new_df.to_csv(file_path, index=False, encoding="utf-8-sig")
            else:
                old_df = pd.read_json(file_path)
                new_df = pd.concat([old_df, df], ignore_index=True)
                new_df.to_json(file_path, orient="records", force_ascii=False, indent=2)
        else:
            if format == "csv":
                df.to_csv(file_path, index=False, encoding="utf-8-sig")
            else:
                df.to_json(file_path, orient="records", force_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"Successfully executed and saved to {filename}",
            "filename": filename,
            "row_count": len(df),
            "columns": list(df.columns),
            "rows": df.head(min(max_rows, 20)).to_dict(orient="records"),
            "truncated": len(df) > min(max_rows, 20),
            "max_rows": min(max_rows, 20),
        }
    except Exception as e:
        print(f"Execute DB SQL Error: {e}")
        return {"success": False, "message": format_db_error(e, body.get("db_type"))}


@app.get("/api/kb/settings")
async def get_kb_settings():
    try:
        return {"success": True, "settings": load_kb_settings(raw=False)}
    except Exception as e:
        print(f"Get KB settings error: {e}")
        return {"success": False, "message": str(e)}


@app.post("/api/kb/settings")
async def update_kb_settings(body: dict = Body(...)):
    try:
        current = load_kb_settings(raw=True)
        merged = normalize_kb_settings_input(body, current)
        save_kb_settings(merged)
        return {"success": True, "settings": load_kb_settings(raw=False), "message": "知识库配置已保存"}
    except Exception as e:
        print(f"Save KB settings error: {e}")
        return {"success": False, "message": str(e)}


@app.post("/api/kb/test")
async def test_kb_settings(body: dict = Body(...)):
    try:
        provider = str(body.get("provider", "all") or "all").strip().lower()
        username = str(body.get("username") or "default").strip() or "default"
        payload_settings = body.get("settings")
        current = _load_effective_user_kb_settings(username, raw=True)
        merged = normalize_kb_settings_input(payload_settings, current) if isinstance(payload_settings, dict) else current

        available_providers = [
            connector_id
            for connector_id in KB_CONNECTOR_ORDER
            if bool(_get_kb_connector(merged, connector_id).get("enabled"))
        ]
        if provider == "all":
            providers = available_providers or ["onyx", "dify"]
        else:
            providers = [provider]
        results = []
        for item in providers:
            if item not in KB_CONNECTOR_TEMPLATES:
                return {"success": False, "message": f"Unsupported provider: {item}"}
            results.append(run_kb_provider_test(item, merged))

        for result in results:
            if result.get("success"):
                try:
                    discovery = discover_kb_connector_resources(result["provider"], merged)
                    if discovery.get("fields") or discovery.get("message"):
                        result["discovery"] = discovery
                except Exception as discovery_error:
                    result["discovery"] = {
                        "provider": result["provider"],
                        "fields": {},
                        "message": f"资源发现失败：{normalize_http_error(discovery_error)}",
                    }

        for result in results:
            merged.setdefault("test_status", {})[result["provider"]] = {
                "status": result["status"],
                "message": result["message"],
                "tested_at": result["tested_at"],
            }
        save_kb_settings(merged)

        success = all(result["success"] for result in results)
        response: Dict[str, Any] = {
            "success": success,
            "provider": provider,
            "results": results,
            "settings": load_kb_settings(raw=False),
        }
        if len(results) == 1:
            response.update(results[0])
        return response
    except Exception as e:
        print(f"Test KB settings error: {e}")
        return {"success": False, "message": str(e)}


@app.post("/api/kb/discover")
async def discover_kb_settings(body: dict = Body(...)):
    try:
        provider = str(body.get("provider", "all") or "all").strip().lower()
        username = str(body.get("username") or "default").strip() or "default"
        payload_settings = body.get("settings")
        current = _load_effective_user_kb_settings(username, raw=True)
        merged = normalize_kb_settings_input(payload_settings, current) if isinstance(payload_settings, dict) else current

        providers = KB_CONNECTOR_ORDER if provider == "all" else [provider]
        discoveries = []
        for item in providers:
            if item not in KB_CONNECTOR_TEMPLATES:
                return {"success": False, "message": f"Unsupported provider: {item}"}
            try:
                discoveries.append(discover_kb_connector_resources(item, merged))
            except Exception as error:
                discoveries.append(
                    {
                        "provider": item,
                        "fields": {},
                        "message": f"资源发现失败：{normalize_http_error(error)}",
                    }
                )

        return {
            "success": True,
            "provider": provider,
            "discoveries": discoveries,
            "settings": build_kb_settings_response(merged),
        }
    except Exception as e:
        print(f"Discover KB settings error: {e}")
        return {"success": False, "message": str(e)}


# ========== 用户本地配置持久化 API ==========

MODEL_PROVIDER_ROLE_KEYS = ("analysis", "vector", "parsing")


def _empty_model_provider_store() -> Dict[str, Any]:
    return {
        "providers": [],
        "selected_id": "",
        "roles": {
            role: {"providers": [], "selected_id": ""}
            for role in MODEL_PROVIDER_ROLE_KEYS
        },
    }


def _normalize_model_provider_store(data: Any) -> Dict[str, Any]:
    incoming = data if isinstance(data, dict) else {}
    normalized = _empty_model_provider_store()
    legacy_providers = incoming.get("providers", [])
    if not isinstance(legacy_providers, list):
        legacy_providers = []
    legacy_selected_id = str(incoming.get("selected_id", "") or "").strip()
    incoming_roles = incoming.get("roles", {}) if isinstance(incoming.get("roles", {}), dict) else {}

    for role in MODEL_PROVIDER_ROLE_KEYS:
        role_payload = incoming_roles.get(role, {}) if isinstance(incoming_roles.get(role), dict) else {}
        role_providers = role_payload.get("providers", legacy_providers if role == "analysis" else [])
        if not isinstance(role_providers, list):
            role_providers = []
        role_selected_id = str(
            role_payload.get("selected_id", legacy_selected_id if role == "analysis" else "") or ""
        ).strip()
        if not role_selected_id and role_providers:
            first = role_providers[0] if isinstance(role_providers[0], dict) else {}
            role_selected_id = str(first.get("id", "") or "").strip()
        normalized["roles"][role] = {
            "providers": deepcopy(role_providers),
            "selected_id": role_selected_id,
        }

    normalized["providers"] = deepcopy(normalized["roles"]["analysis"]["providers"])
    normalized["selected_id"] = str(normalized["roles"]["analysis"].get("selected_id", "") or "").strip()

    for key, value in incoming.items():
        if key not in normalized:
            normalized[key] = value

    return normalized


def _apply_model_provider_role_update(store: Dict[str, Any], role: str, payload: Dict[str, Any]) -> None:
    role_key = role if role in MODEL_PROVIDER_ROLE_KEYS else "analysis"
    current_role = store.get("roles", {}).get(role_key, {}) if isinstance(store.get("roles"), dict) else {}
    providers = payload.get("providers", current_role.get("providers", []))
    if not isinstance(providers, list):
        providers = []
    selected_id = str(payload.get("selected_id", current_role.get("selected_id", "")) or "").strip()
    if not selected_id and providers:
        first = providers[0] if isinstance(providers[0], dict) else {}
        selected_id = str(first.get("id", "") or "").strip()
    store["roles"][role_key] = {
        "providers": deepcopy(providers),
        "selected_id": selected_id,
    }
    store["providers"] = deepcopy(store["roles"]["analysis"]["providers"])
    store["selected_id"] = str(store["roles"]["analysis"].get("selected_id", "") or "").strip()


def _resolve_saved_model_provider(username: str, preferred_role: str = "analysis") -> Tuple[Dict[str, Any], str]:
    store = _normalize_model_provider_store(
        _load_user_config(username, "model_providers.json", {"providers": []})
    )
    target_roles: List[str] = []
    for role in [preferred_role, "analysis"]:
        role_key = role if role in MODEL_PROVIDER_ROLE_KEYS else "analysis"
        if role_key not in target_roles:
            target_roles.append(role_key)

    roles_payload = store.get("roles", {}) if isinstance(store.get("roles"), dict) else {}
    for role_key in target_roles:
        role_state = roles_payload.get(role_key, {}) if isinstance(roles_payload.get(role_key), dict) else {}
        providers = role_state.get("providers", []) if isinstance(role_state.get("providers"), list) else []
        selected_id = str(role_state.get("selected_id", "") or "").strip()
        if selected_id:
            for provider in providers:
                if isinstance(provider, dict) and str(provider.get("id", "") or "").strip() == selected_id:
                    return deepcopy(provider), role_key
        for provider in providers:
            if isinstance(provider, dict):
                return deepcopy(provider), role_key

    return {}, "default"


def _normalize_role_provider_map(payload: Any) -> Dict[str, Dict[str, Any]]:
    normalized: Dict[str, Dict[str, Any]] = {}
    if not isinstance(payload, dict):
        return normalized
    for role in MODEL_PROVIDER_ROLE_KEYS:
        provider = payload.get(role)
        if isinstance(provider, dict):
            normalized[role] = deepcopy(provider)
    return normalized


def _model_looks_embedding_only(provider: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(provider, dict):
        return False
    text = " ".join(
        str(provider.get(key) or "")
        for key in ("model", "label", "description")
    ).lower()
    if not text.strip():
        return False
    return any(token in text for token in ("embedding", "text-embedding", "bge", "multilingual-e5", " e5", "gte"))


CONFIG_SNAPSHOT_STORE_FILE = "config_snapshots.json"
CONFIG_SNAPSHOT_MAX_COUNT = 20

def _load_config_snapshots(username: str) -> Dict[str, Any]:
    data = _load_user_config(username, CONFIG_SNAPSHOT_STORE_FILE, {"snapshots": []})
    snapshots = data.get("snapshots", []) if isinstance(data, dict) else []
    if not isinstance(snapshots, list):
        snapshots = []
    return {"snapshots": snapshots}

def _save_config_snapshots(username: str, data: Dict[str, Any]) -> str:
    payload = {"snapshots": data.get("snapshots", []) if isinstance(data, dict) else []}
    return _save_user_config(username, CONFIG_SNAPSHOT_STORE_FILE, payload)

def _config_snapshot_summary(entry: Dict[str, Any]) -> Dict[str, Any]:
    files = entry.get("files", {}) if isinstance(entry.get("files"), dict) else {}
    return {
        "id": str(entry.get("id", "") or "").strip(),
        "name": str(entry.get("name", "") or "").strip(),
        "created_at": str(entry.get("created_at", "") or "").strip(),
        "updated_at": str(entry.get("updated_at", "") or "").strip(),
        "file_count": len(files),
        "paths": sorted(files.keys()),
    }

def _collect_config_snapshot_files(username: str, ui_state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    config_dir = Path(_get_user_config_dir(username))
    files: Dict[str, Any] = {}
    for child in config_dir.iterdir():
        if child.name == CONFIG_SNAPSHOT_STORE_FILE:
            continue
        if child.is_file() and child.suffix.lower() == ".json":
            files[child.name] = _load_json_file(str(child), {})

    case_finding_config_path = config_dir / "case_finding" / "config.json"
    if case_finding_config_path.exists():
        files["case_finding/config.json"] = _load_json_file(str(case_finding_config_path), {})

    normalized_ui_state = ui_state if isinstance(ui_state, dict) else {}
    if isinstance(normalized_ui_state.get("models"), dict):
        files["model_providers.json"] = normalized_ui_state.get("models")

    database_state = normalized_ui_state.get("database") if isinstance(normalized_ui_state.get("database"), dict) else {}
    saved_connections = database_state.get("saved_connections") if isinstance(database_state, dict) else []
    if isinstance(saved_connections, list):
        files["database_connections.json"] = {
            "connections": saved_connections,
        }

    knowledge_state = normalized_ui_state.get("knowledge") if isinstance(normalized_ui_state.get("knowledge"), dict) else {}
    persisted_knowledge = knowledge_state.get("persisted_settings") if isinstance(knowledge_state, dict) else None
    if isinstance(persisted_knowledge, dict):
        files["knowledge_settings.json"] = persisted_knowledge

    analysis_history_state = normalized_ui_state.get("analysis_history")
    if isinstance(analysis_history_state, dict):
        files["analysis_history_settings.json"] = analysis_history_state

    return files

def _restore_config_snapshot_files(username: str, files: Dict[str, Any]) -> List[str]:
    base_dir = Path(_get_user_config_dir(username)).resolve()
    restored_paths: List[str] = []
    for relative_path, payload in (files or {}).items():
        normalized_relative = str(relative_path or "").strip().lstrip("/")
        if not normalized_relative:
            continue
        destination = (base_dir / normalized_relative).resolve()
        if base_dir != destination and base_dir not in destination.parents:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        restored_paths.append(normalized_relative)
    return restored_paths

@app.get("/api/config/snapshots")
async def list_user_config_snapshots(username: str = Query("default")):
    data = _load_config_snapshots(username)
    snapshots = [
        _config_snapshot_summary(entry)
        for entry in data.get("snapshots", [])
        if isinstance(entry, dict)
    ]
    snapshots.sort(key=lambda item: item.get("updated_at") or item.get("created_at") or "", reverse=True)
    return {"success": True, "snapshots": snapshots}

@app.post("/api/config/snapshots")
async def save_user_config_snapshot(body: dict = Body(...)):
    username = body.get("username", "default")
    ui_state = body.get("ui_state") if isinstance(body.get("ui_state"), dict) else {}
    data = _load_config_snapshots(username)
    snapshots = [entry for entry in data.get("snapshots", []) if isinstance(entry, dict)]
    now = datetime.now().isoformat(timespec="seconds")
    snapshot_name = str(body.get("name", "") or "").strip() or f"配置快照 {now.replace('T', ' ')}"
    snapshot_id = str(body.get("id", "") or "").strip() or f"snapshot_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    files = _collect_config_snapshot_files(username, ui_state)
    entry = {
        "id": snapshot_id,
        "name": snapshot_name,
        "created_at": now,
        "updated_at": now,
        "files": files,
        "ui_state": ui_state,
    }
    snapshots = [item for item in snapshots if str(item.get("id", "") or "").strip() != snapshot_id]
    snapshots.insert(0, entry)
    if len(snapshots) > CONFIG_SNAPSHOT_MAX_COUNT:
        snapshots = snapshots[:CONFIG_SNAPSHOT_MAX_COUNT]
    _save_config_snapshots(username, {"snapshots": snapshots})
    return {
        "success": True,
        "snapshot": _config_snapshot_summary(entry),
        "message": "配置快照已保存",
    }

@app.post("/api/config/snapshots/{snapshot_id}/load")
async def load_user_config_snapshot(snapshot_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    data = _load_config_snapshots(username)
    snapshots = [entry for entry in data.get("snapshots", []) if isinstance(entry, dict)]
    target = next(
        (entry for entry in snapshots if str(entry.get("id", "") or "").strip() == str(snapshot_id or "").strip()),
        None,
    )
    if not target:
        raise HTTPException(status_code=404, detail="配置快照不存在")
    restored_paths = _restore_config_snapshot_files(username, target.get("files", {}))
    return {
        "success": True,
        "snapshot": _config_snapshot_summary(target),
        "ui_state": target.get("ui_state", {}),
        "restored_paths": restored_paths,
        "message": "配置快照已加载",
    }


@app.delete("/api/config/snapshots/{snapshot_id}")
async def delete_user_config_snapshot(snapshot_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    data = _load_config_snapshots(username)
    snapshots = [entry for entry in data.get("snapshots", []) if isinstance(entry, dict)]
    remaining = [
        entry
        for entry in snapshots
        if str(entry.get("id", "") or "").strip() != str(snapshot_id or "").strip()
    ]
    if len(remaining) == len(snapshots):
        raise HTTPException(status_code=404, detail="配置快照不存在")
    _save_config_snapshots(username, {"snapshots": remaining})
    return {
        "success": True,
        "snapshot_id": str(snapshot_id or "").strip(),
        "message": "配置快照已删除",
    }

@app.get("/api/config/models")
async def get_user_model_configs(username: str = Query("default")):
    """获取用户保存的模型提供商配置列表"""
    data = _normalize_model_provider_store(
        _load_user_config(username, "model_providers.json", {"providers": []})
    )
    return {
        "success": True,
        "providers": data.get("providers", []),
        "selected_id": str(data.get("selected_id", "") or "").strip(),
        "roles": data.get("roles", {}),
        "server_default_provider": {
            "base_url": API_BASE,
            "model": MODEL_PATH,
            "provider_type": DEFAULT_PROVIDER_TYPE,
            "has_api_key": bool(DEFAULT_PROVIDER_API_KEY),
        },
    }


@app.post("/api/config/models")
async def save_user_model_config(body: dict = Body(...)):
    """保存用户的模型提供商配置"""
    username = body.get("username", "default")
    existing = _normalize_model_provider_store(
        _load_user_config(username, "model_providers.json", {"providers": []})
    )
    incoming_roles = body.get("roles", {}) if isinstance(body.get("roles"), dict) else {}
    if incoming_roles:
        for role in MODEL_PROVIDER_ROLE_KEYS:
            if isinstance(incoming_roles.get(role), dict):
                _apply_model_provider_role_update(existing, role, incoming_roles[role])
    else:
        _apply_model_provider_role_update(
            existing,
            "analysis",
            {
                "providers": body.get("providers", []),
                "selected_id": body.get("selected_id", ""),
            },
        )
    path = _save_user_config(username, "model_providers.json", existing)
    return {
        "success": True,
        "path": path,
        "selected_id": str(existing.get("selected_id", "") or ""),
        "roles": existing.get("roles", {}),
        "message": "模型配置已保存到本地",
    }


@app.delete("/api/config/models")
async def delete_user_model_config(body: dict = Body(...)):
    """删除用户保存的某个模型配置"""
    username = body.get("username", "default")
    provider_id = body.get("id", "")
    role = str(body.get("role", "") or "").strip()
    data = _normalize_model_provider_store(
        _load_user_config(username, "model_providers.json", {"providers": []})
    )
    target_roles = [role] if role in MODEL_PROVIDER_ROLE_KEYS else list(MODEL_PROVIDER_ROLE_KEYS)
    for role_key in target_roles:
        providers = data.get("roles", {}).get(role_key, {}).get("providers", [])
        if not isinstance(providers, list):
            providers = []
        next_providers = [p for p in providers if isinstance(p, dict) and p.get("id") != provider_id]
        next_selected_id = str(data.get("roles", {}).get(role_key, {}).get("selected_id", "") or "").strip()
        if next_selected_id == provider_id:
            first = next_providers[0] if next_providers and isinstance(next_providers[0], dict) else {}
            next_selected_id = str(first.get("id", "") or "").strip()
        data["roles"][role_key] = {
            "providers": next_providers,
            "selected_id": next_selected_id,
        }
    data["providers"] = deepcopy(data["roles"]["analysis"]["providers"])
    data["selected_id"] = str(data["roles"]["analysis"].get("selected_id", "") or "").strip()
    _save_user_config(username, "model_providers.json", data)
    return {"success": True, "roles": data.get("roles", {}), "message": "已删除"}


@app.get("/api/config/databases")
async def get_user_db_configs(username: str = Query("default")):
    """获取用户保存的数据库连接配置列表"""
    data = _load_user_config(username, "database_connections.json", {"connections": []})
    return {"success": True, "connections": data.get("connections", [])}


@app.post("/api/config/databases")
async def save_user_db_config(body: dict = Body(...)):
    """保存用户的数据库连接配置（添加/更新）"""
    username = body.get("username", "default")
    from database_connection_store import update_connection
    saved = await asyncio.to_thread(update_connection, username, body.get("connection", {}),
                                    _load_user_config, _save_user_config)
    return {"success": True, **saved, "message": "数据库配置已保存到本地"}


@app.delete("/api/config/databases")
async def delete_user_db_config(body: dict = Body(...)):
    """删除用户保存的某个数据库连接配置"""
    username = body.get("username", "default")
    conn_id = body.get("id", "")
    from database_connection_store import delete_connection
    await asyncio.to_thread(delete_connection, username, conn_id, _load_user_config, _save_user_config)
    return {"success": True, "message": "已删除"}


# ---------------------------------------------------------------------------
# 数据源记忆（Data Source Memory）管理 API：查看 / 新增 / 启停 / 删除业务口径。
# ---------------------------------------------------------------------------

def _resolve_memory_username(request: Request, fallback: Optional[str] = None) -> str:
    token_user = canonicalize_username(get_current_user_from_token(request))
    if token_user:
        return token_user
    return canonicalize_username(fallback) or "default"


@app.get("/api/datasource-memory")
async def list_datasource_memory(
    request: Request,
    source_id: str = Query(""),
    username: str = Query("default"),
    only_active: bool = Query(False),
):
    """列出某数据源已沉淀的业务口径规则。"""
    if DATASOURCE_MEMORY_STORE is None:
        raise HTTPException(status_code=503, detail="datasource memory unavailable")
    resolved_user = _resolve_memory_username(request, username)
    source_id = str(source_id or "").strip()
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id is required")
    rules = DATASOURCE_MEMORY_STORE.list_rules(resolved_user, source_id, only_active=bool(only_active))
    meta = DATASOURCE_MEMORY_STORE.get_source_meta(resolved_user, source_id)
    return {"success": True, "source_id": source_id, "meta": meta, "rules": rules}


@app.post("/api/datasource-memory/rules")
async def upsert_datasource_memory_rule(request: Request, body: dict = Body(...)):
    """新增 / 更新一条业务口径规则。"""
    if DATASOURCE_MEMORY_STORE is None:
        raise HTTPException(status_code=503, detail="datasource memory unavailable")
    resolved_user = _resolve_memory_username(request, body.get("username"))
    source_id = str(body.get("source_id", "") or "").strip()
    rule = body.get("rule") if isinstance(body.get("rule"), dict) else body
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id is required")
    saved = DATASOURCE_MEMORY_STORE.upsert_rule(
        resolved_user,
        source_id,
        rule,
        source_label=body.get("source_label"),
        db_type=body.get("db_type"),
    )
    if not saved:
        raise HTTPException(status_code=400, detail="invalid rule (term and definition are required)")
    return {"success": True, "rule": saved}


@app.post("/api/datasource-memory/rules/{rule_id}/status")
async def set_datasource_memory_rule_status(rule_id: str, request: Request, body: dict = Body(...)):
    """启用 / 停用一条业务口径规则（ACTIVE / INACTIVE）。"""
    if DATASOURCE_MEMORY_STORE is None:
        raise HTTPException(status_code=503, detail="datasource memory unavailable")
    resolved_user = _resolve_memory_username(request, body.get("username"))
    source_id = str(body.get("source_id", "") or "").strip()
    status_value = str(body.get("status", "") or "").strip().upper()
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id is required")
    ok = DATASOURCE_MEMORY_STORE.set_rule_status(resolved_user, source_id, rule_id, status_value)
    if not ok:
        raise HTTPException(status_code=404, detail="rule not found or invalid status")
    return {"success": True, "rule_id": rule_id, "status": status_value}


@app.delete("/api/datasource-memory/rules/{rule_id}")
async def delete_datasource_memory_rule(rule_id: str, request: Request, body: dict = Body(default={})):
    """删除一条业务口径规则。"""
    if DATASOURCE_MEMORY_STORE is None:
        raise HTTPException(status_code=503, detail="datasource memory unavailable")
    payload = body if isinstance(body, dict) else {}
    resolved_user = _resolve_memory_username(request, payload.get("username"))
    source_id = str(payload.get("source_id", "") or "").strip()
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id is required")
    ok = DATASOURCE_MEMORY_STORE.delete_rule(resolved_user, source_id, rule_id)
    if not ok:
        raise HTTPException(status_code=404, detail="rule not found")
    return {"success": True, "rule_id": rule_id}


@app.get("/api/config/knowledge")
async def get_user_knowledge_settings(username: str = Query("default")):
    """获取用户的知识库设置（与 DB settings 合并）"""
    return {"success": True, "settings": _load_effective_user_kb_settings(username, raw=False)}


@app.get("/api/config/marketplace")
async def get_user_marketplace_catalog(username: str = Query("default")):
    catalog = _build_marketplace_catalog(username)
    return {"success": True, **catalog}


@app.post("/api/config/marketplace/install")
async def install_marketplace_item(body: dict = Body(...)):
    username = str(body.get("username") or "default").strip() or "default"
    item_type = _normalize_marketplace_item_type(body.get("item_type"))
    item_id = str(body.get("item_id") or "").strip()
    install_config = _parse_marketplace_config_payload(body.get("config"))
    permission_scopes = _parse_marketplace_config_payload(body.get("permission_scopes"))
    trace_id = str(body.get("trace_id") or "").strip()
    approve_high_risk_permissions = bool(body.get("approve_high_risk_permissions", False))
    notes = str(body.get("notes") or "").strip()
    if item_type not in {"tool", "skill"} or not item_id:
        raise HTTPException(status_code=400, detail="缺少合法的 item_type 或 item_id")
    item = _find_marketplace_item(username, item_type, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="市场条目不存在")

    api_install_state: Dict[str, Any] = {}
    effective_status = "installed"
    effective_notes = notes
    effective_permission_scopes = permission_scopes
    if item_type == "skill":
        try:
            api_install_state = _call_api_skill_marketplace_bridge(
                "install",
                {
                    "skill_id": item_id,
                    "config": install_config,
                    "permission_scopes": permission_scopes,
                    "trace_id": trace_id,
                    "approve_high_risk_permissions": approve_high_risk_permissions,
                },
            )
        except Exception as exc:
            raise _marketplace_bridge_http_exception("技能安装失败", exc)

        returned_scopes = api_install_state.get("permission_scopes")
        if isinstance(returned_scopes, dict):
            effective_permission_scopes = returned_scopes

        api_status = str(api_install_state.get("status") or "installed").strip().lower()
        if api_status == "pending_approval":
            effective_status = "disabled"
            effective_notes = (effective_notes + "；" if effective_notes else "") + "该技能处于待审批状态，审批后可启用"
        elif api_status == "disabled":
            effective_status = "disabled"

    record = _upsert_marketplace_install(
        username,
        item_type,
        item_id,
        effective_status,
        notes=effective_notes,
        config=install_config,
        permission_scopes=effective_permission_scopes,
        api_state=api_install_state,
    )
    action_message = f"{item['name']} 已标记为已安装"
    if item_type == "skill" and str(api_install_state.get("status") or "") == "pending_approval":
        action_message = f"{item['name']} 已安装，但当前处于待审批状态"
    return {
        "success": True,
        "install": record,
        "api_install": api_install_state,
        "catalog": _build_marketplace_catalog(username),
        "message": action_message,
    }


@app.post("/api/config/marketplace/status")
async def update_marketplace_item_status(body: dict = Body(...)):
    username = str(body.get("username") or "default").strip() or "default"
    item_type = _normalize_marketplace_item_type(body.get("item_type"))
    item_id = str(body.get("item_id") or "").strip()
    status = _normalize_marketplace_status(body.get("status"))
    if item_type not in {"tool", "skill"} or not item_id:
        raise HTTPException(status_code=400, detail="缺少合法的 item_type 或 item_id")
    if status not in {"installed", "disabled", "uninstalled"}:
        raise HTTPException(status_code=400, detail="状态仅支持 installed / disabled / uninstalled")
    item = _find_marketplace_item(username, item_type, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="市场条目不存在")

    api_install_state: Dict[str, Any] = {}
    if item_type == "skill":
        try:
            if status == "uninstalled":
                api_install_state = _call_api_skill_marketplace_bridge("uninstall", {"skill_id": item_id})
            else:
                api_skill_install_status = str(item.get("api_skill_install_status") or "").strip().lower()
                if api_skill_install_status not in {"installed", "disabled", "pending_approval"}:
                    seed_config = item.get("install_config") if isinstance(item.get("install_config"), dict) else {}
                    seed_permission_scopes = item.get("install_permission_scopes") if isinstance(item.get("install_permission_scopes"), dict) else {}
                    api_install_state = _call_api_skill_marketplace_bridge(
                        "install",
                        {
                            "skill_id": item_id,
                            "config": seed_config,
                            "permission_scopes": seed_permission_scopes,
                        },
                    )
                api_install_state = _call_api_skill_marketplace_bridge(
                    "status",
                    {
                        "skill_id": item_id,
                        "status": status,
                    },
                )
        except Exception as exc:
            raise _marketplace_bridge_http_exception("技能状态更新失败", exc)

    record = _upsert_marketplace_install(
        username,
        item_type,
        item_id,
        status,
        api_state=api_install_state,
    )
    action_text = {
        "installed": "已启用",
        "disabled": "已停用",
        "uninstalled": "已卸载",
    }.get(status, status)
    return {
        "success": True,
        "install": record,
        "api_install": api_install_state,
        "catalog": _build_marketplace_catalog(username),
        "message": f"{item['name']} {action_text}",
    }


@app.delete("/api/config/marketplace/install")
async def uninstall_marketplace_item(body: dict = Body(...)):
    username = str(body.get("username") or "default").strip() or "default"
    item_type = _normalize_marketplace_item_type(body.get("item_type"))
    item_id = str(body.get("item_id") or "").strip()
    if item_type not in {"tool", "skill"} or not item_id:
        raise HTTPException(status_code=400, detail="缺少合法的 item_type 或 item_id")
    item = _find_marketplace_item(username, item_type, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="市场条目不存在")

    api_install_state: Dict[str, Any] = {}
    if item_type == "skill":
        try:
            api_install_state = _call_api_skill_marketplace_bridge("uninstall", {"skill_id": item_id})
        except Exception as exc:
            raise _marketplace_bridge_http_exception("技能卸载失败", exc)

    record = _upsert_marketplace_install(
        username,
        item_type,
        item_id,
        "uninstalled",
        api_state=api_install_state,
    )
    return {
        "success": True,
        "install": record,
        "api_install": api_install_state,
        "catalog": _build_marketplace_catalog(username),
        "message": f"{item['name']} 已从安装列表移除",
    }


@app.post("/api/config/marketplace/skills/register")
async def register_marketplace_skill(body: dict = Body(...)):
    username = str(body.get("username") or "default").strip() or "default"
    skill = body.get("skill")
    try:
        registered = _register_custom_marketplace_skill(username, skill)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "success": True,
        "skill": registered,
        "catalog": _build_marketplace_catalog(username),
        "message": f"技能 {registered['name']} 已登记到 Skill Market",
    }


@app.post("/api/config/knowledge")
async def save_user_knowledge_settings(body: dict = Body(...)):
    """保存用户的知识库设置"""
    username = body.get("username", "default")
    settings = body.get("settings", {}) if isinstance(body.get("settings"), dict) else {}
    current = _load_effective_user_kb_settings(username, raw=True)
    normalized = normalize_kb_settings_input(settings, current) if settings else current
    _save_user_config(username, "knowledge_settings.json", normalized)
    return {
        "success": True,
        "settings": build_kb_settings_response(normalized),
        "message": "知识库配置已保存到本地",
    }


from business_knowledge.api_limits import make_rate_limiter as _make_dictionary_rate_limiter
_dictionary_rate_limit = _make_dictionary_rate_limiter()


def _require_dictionary_owner(request: Request, requested: str = "") -> str:
    from business_knowledge.identity import valid_username
    owner = get_current_user_from_token(request)
    if not valid_username(owner):
        raise HTTPException(401, "请先登录后再访问数据字典。")
    if requested and requested not in ("default", owner):
        raise HTTPException(403, "无权访问其他账户的数据字典。")
    _dictionary_rate_limit(owner, 240)
    return owner


@app.get("/api/config/data-dictionary")
async def get_user_data_dictionary(request: Request, username: str = Query("default"), limit: int = Query(200, ge=1, le=800)):
    username = _require_dictionary_owner(request, username)
    data = _load_user_config(username, "data_dictionary_knowledge_base.json", {"entries": []})
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        entries = []
    normalized_entries = [item for item in entries if isinstance(item, dict)]
    return {
        "success": True,
        "entries": normalized_entries[:limit],
        "total": len(normalized_entries),
    }


@app.post("/api/config/data-dictionary")
async def save_user_data_dictionary(request: Request, body: dict = Body(...)):
    username = _require_dictionary_owner(request, str(body.get("username") or ""))
    session_id = body.get("session_id", "")
    source_labels = body.get("source_labels", [])
    selected_ids = body.get("selected_ids", [])

    dictionary_items: Any = []
    raw_dictionary = body.get("dictionary", {})
    if isinstance(raw_dictionary, dict) and isinstance(raw_dictionary.get("items"), list):
        dictionary_items = raw_dictionary.get("items", [])
    elif isinstance(body.get("items"), list):
        dictionary_items = body.get("items", [])

    result = upsert_confirmed_data_dictionary(
        username=username,
        session_id=session_id,
        source_labels=source_labels,
        dictionary_items=dictionary_items,
        selected_ids=selected_ids,
    )
    return {
        "success": True,
        "result": result,
        "message": "数据字典理解已保存到本地知识库",
    }


@app.post("/api/config/data-dictionary/import")
async def import_user_data_dictionary(
    request: Request,
    file: UploadFile = File(...),
    username: str = Form("default"),
    session_id: str = Form(""),
    default_source_label: str = Form(""),
):
    username = _require_dictionary_owner(request, username)
    filename = str(file.filename or "").strip()
    if not filename:
        raise HTTPException(status_code=400, detail="缺少上传文件名")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="上传的数据字典文件为空")

    try:
        dictionary_items, import_meta = _extract_data_dictionary_import_items(
            filename=filename,
            raw_bytes=raw_bytes,
            default_source_label=str(default_source_label or "").strip(),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"数据字典导入失败: {exc}")

    if not dictionary_items:
        return {
            "success": False,
            "result": {
                "added_count": 0,
                "updated_count": 0,
                "total_count": len(_load_user_config(username, "data_dictionary_knowledge_base.json", {"entries": []}).get("entries", [])),
            },
            "import_meta": import_meta,
            "message": "未从上传文件中识别到可导入的数据字典条目",
        }

    result = upsert_confirmed_data_dictionary(
        username=username,
        session_id=session_id,
        source_labels=[default_source_label] if str(default_source_label or "").strip() else [],
        dictionary_items=dictionary_items,
    )
    return {
        "success": True,
        "result": result,
        "import_meta": import_meta,
        "message": f"已导入 {import_meta.get('imported_count', 0)} 条数据字典理解",
    }


@app.delete("/api/config/data-dictionary")
async def delete_user_data_dictionary(request: Request, body: dict = Body(...)):
    username = _require_dictionary_owner(request, str(body.get("username") or ""))
    raw_ids = body.get("ids", [])
    ids = {
        str(item or "").strip()
        for item in (raw_ids if isinstance(raw_ids, list) else [])
        if str(item or "").strip()
    }

    if not ids:
        return {
            "success": False,
            "message": "请提供需要删除的条目 id",
            "removed_count": 0,
        }

    data = _load_user_config(username, "data_dictionary_knowledge_base.json", {"entries": []})
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        entries = []

    normalized_entries = [item for item in entries if isinstance(item, dict)]
    remaining_entries = [
        item
        for item in normalized_entries
        if str(item.get("id", "") or "").strip() not in ids
    ]
    removed_count = len(normalized_entries) - len(remaining_entries)

    data["entries"] = remaining_entries
    _save_user_config(username, "data_dictionary_knowledge_base.json", data)

    return {
        "success": True,
        "message": f"已删除 {removed_count} 条数据字典理解记录",
        "removed_count": removed_count,
        "total": len(remaining_entries),
    }


@app.get("/api/config/current-database-knowledge")
async def get_current_database_knowledge(request: Request, username: str = Query("default")):
    username = _require_dictionary_owner(request, username)
    data = _load_user_config(username, "current_database_knowledge.json", None)
    if not isinstance(data, dict) or not data.get("tables"):
        return {"success": False, "message": "尚未生成当前可用数据知识", "knowledge": None}
    return {"success": True, "knowledge": data}


@app.post("/api/config/current-database-knowledge/refresh")
async def refresh_current_database_knowledge(request: Request, body: dict = Body(...)):
    username = _require_dictionary_owner(request, str(body.get("username") or ""))
    source_id = str(body.get("source_id") or "").strip()
    db_type = str(body.get("db_type") or "").strip()
    config = body.get("config") if isinstance(body.get("config"), dict) else {}

    _label = ""
    if source_id:
        try:
            db_type, config, _label = _saved_database_preview_source(username, source_id)
        except Exception as exc:
            return {"success": False, "message": f"未找到该数据库连接：{exc}"}

    if normalize_db_type(db_type) != "maxcompute":
        return {"success": False, "message": "当前可用数据知识暂仅支持 MaxCompute 数据源"}

    if not config:
        return {"success": False, "message": "缺少数据库连接配置"}

    try:
        knowledge = await asyncio.to_thread(_build_current_database_knowledge, config)
    except Exception as exc:
        return {"success": False, "message": f"读取数据库字段信息失败：{format_db_error(exc, 'maxcompute')}"}

    if source_id:
        knowledge = {**knowledge, "source_id": source_id, "source_label": _label or knowledge.get("source_label", "")}
        previous = _load_user_config(username, "current_database_knowledge_sources.json", {"sources": {}})
        snapshots = previous.get("sources", {}) if isinstance(previous, dict) else {}
        _save_user_config(username, "current_database_knowledge_sources.json", {"sources": {**snapshots, source_id: knowledge}})
    _save_user_config(username, "current_database_knowledge.json", knowledge)
    loaded = int(knowledge.get("loaded_table_count") or 0)
    failed = int(knowledge.get("failed_table_count") or 0)
    total = int(knowledge.get("table_count") or 0)
    columns = int(knowledge.get("column_count") or 0)
    notes: List[str] = []
    if knowledge.get("truncated"):
        notes.append(f"已截断，仅读取前 {_CURRENT_KNOWLEDGE_MAX_TABLES} 张表")
    if failed > 0:
        notes.append(f"{failed} 张表读取失败（详见面板中该表错误信息）")
    if total == 0:
        notes.append("当前 Project 下未读取到任何表：请确认 Project 名称、Schema 是否匹配，以及账号是否有读权限")
    suffix = f"（{'；'.join(notes)}）" if notes else ""
    return {
        "success": True,
        "message": f"已生成当前可用数据知识：{loaded} 张表 / {columns} 个字段{suffix}",
        "knowledge": knowledge,
    }


@app.delete("/api/config/current-database-knowledge")
async def delete_current_database_knowledge(request: Request, body: dict = Body(...)):
    username = _require_dictionary_owner(request, str(body.get("username") or ""))
    current = _load_user_config(username, "current_database_knowledge.json", {})
    source_id = str(current.get("source_id") or "")
    if source_id:
        saved = _load_user_config(username, "current_database_knowledge_sources.json", {"sources": {}})
        retained = {key: value for key, value in saved.get("sources", {}).items() if key != source_id}
        _save_user_config(username, "current_database_knowledge_sources.json", {"sources": retained})
    _save_user_config(username, "current_database_knowledge.json", {"tables": []})
    return {"success": True, "message": "已清空当前可用数据知识"}


@app.get("/api/config/analysis-history")
async def get_analysis_history_settings(request: Request, username: str = Query("default")):
    requester = _require_analysis_history_requester(request)
    target_username = _resolve_analysis_history_target_username(requester, username)
    settings = _load_analysis_history_settings(target_username)
    return {"success": True, "settings": settings, "username": target_username}


@app.post("/api/config/analysis-history")
async def save_analysis_history_settings(request: Request, body: dict = Body(...)):
    requester = _require_analysis_history_requester(request)
    target_username = _resolve_analysis_history_target_username(requester, body.get("username", requester))
    settings = _sanitize_analysis_history_settings(body.get("settings", {}))
    _save_user_config(target_username, "analysis_history_settings.json", settings)
    return {
        "success": True,
        "settings": settings,
        "username": target_username,
        "message": "分析历史配置已保存到本地",
    }


@app.get("/api/analysis/history")
async def list_analysis_history_runs(request: Request, username: str = Query("default"), limit: int = Query(30, ge=1, le=200)):
    requester = _require_analysis_history_requester(request)
    requester_is_superuser = is_builtin_superuser(requester)

    if requester_is_superuser:
        owner_usernames = _list_analysis_history_usernames_with_data()
        runs_all: List[Dict[str, Any]] = []
        for owner_username in owner_usernames:
            runs_all.extend(_load_analysis_history_runs_for_user(owner_username))
        runs_all = _sort_analysis_history_runs_desc(runs_all)
        stats = {
            "total": len(runs_all),
            "completed": sum(1 for item in runs_all if item.get("status") == "completed"),
            "failed": sum(1 for item in runs_all if item.get("status") == "failed"),
            "warning": sum(1 for item in runs_all if item.get("status") == "warning"),
        }
        return {
            "success": True,
            "settings": _load_analysis_history_settings(requester),
            "runs": runs_all[:limit],
            "stats": stats,
            "scope": "all",
            "requester": requester,
        }

    target_username = _resolve_analysis_history_target_username(requester, username)
    runs_all = _sort_analysis_history_runs_desc(_load_analysis_history_runs_for_user(target_username))
    stats = {
        "total": len(runs_all),
        "completed": sum(1 for item in runs_all if item.get("status") == "completed"),
        "failed": sum(1 for item in runs_all if item.get("status") == "failed"),
        "warning": sum(1 for item in runs_all if item.get("status") == "warning"),
    }
    return {
        "success": True,
        "settings": _load_analysis_history_settings(target_username),
        "runs": runs_all[:limit],
        "stats": stats,
        "scope": "self",
        "requester": requester,
    }


@app.get("/api/analysis/history/{run_id}")
async def get_analysis_history_run(run_id: str, request: Request, username: str = Query("default")):
    requester = _require_analysis_history_requester(request)
    requester_is_superuser = is_builtin_superuser(requester)

    owner_candidates: List[str] = []
    if requester_is_superuser:
        hinted_username = canonicalize_username(username)
        if hinted_username:
            owner_candidates.append(hinted_username)
        for owner_username in _list_analysis_history_usernames_with_data():
            if owner_username not in owner_candidates:
                owner_candidates.append(owner_username)
        if requester not in owner_candidates:
            owner_candidates.append(requester)
    else:
        owner_candidates.append(_resolve_analysis_history_target_username(requester, username))

    run_summary: Optional[Dict[str, Any]] = None
    owner_username = ""
    for candidate_username in owner_candidates:
        data = _normalize_analysis_history_index(candidate_username)
        found = next(
            (item for item in data.get("runs", []) if isinstance(item, dict) and item.get("run_id") == run_id),
            None,
        )
        if found:
            owner_username = candidate_username
            run_summary = _attach_analysis_history_owner(found, owner_username)
            break

    if not run_summary or not owner_username:
        raise HTTPException(status_code=404, detail="分析历史不存在")

    run_path = _get_analysis_history_run_path(owner_username, run_id)
    events: List[Dict[str, Any]] = []
    if os.path.exists(run_path):
        with open(run_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except Exception:
                    continue
                if isinstance(payload, dict):
                    events.append(payload)

    return {
        "success": True,
        "run": run_summary,
        "events": events,
        "settings": _load_analysis_history_settings(requester if requester_is_superuser else owner_username),
        "requester": requester,
        "scope": "all" if requester_is_superuser else "self",
    }


@app.delete("/api/analysis/history")
async def delete_analysis_history_entries(request: Request, body: dict = Body(...)):
    requester = _require_analysis_history_requester(request)
    requester_is_superuser = is_builtin_superuser(requester)
    requested_username = body.get("username", requester)

    requested_run_ids = {
        str(item or "").strip()
        for item in body.get("run_ids", [])
        if str(item or "").strip()
    }
    requested_session_ids = {
        str(item or "").strip()
        for item in body.get("session_ids", [])
        if str(item or "").strip()
    }

    if not requested_run_ids and not requested_session_ids:
        raise HTTPException(status_code=400, detail="请至少提供一个待删除的 session 或 run")

    if requester_is_superuser:
        owner_usernames = _list_analysis_history_usernames_with_data()
        if requester not in owner_usernames:
            owner_usernames.append(requester)
    else:
        owner_usernames = [_resolve_analysis_history_target_username(requester, requested_username)]

    removed_count = 0
    removed_run_ids: List[str] = []
    removed_session_ids: List[str] = []
    touched_usernames: List[str] = []

    for owner_username in owner_usernames:
        candidate_runs = _load_analysis_history_runs_for_user(owner_username)
        target_run_ids = set(requested_run_ids)
        if requested_session_ids:
            target_run_ids.update(
                str(item.get("run_id", "") or "")
                for item in candidate_runs
                if str(item.get("session_id", "") or "") in requested_session_ids
            )
        target_run_ids = {item for item in target_run_ids if item}
        if not target_run_ids:
            continue

        result = _delete_analysis_history_runs(owner_username, sorted(target_run_ids))
        if result.get("removed_count", 0) <= 0:
            continue

        removed_count += int(result.get("removed_count", 0))
        removed_run_ids.extend(result.get("removed_run_ids", []))
        removed_session_ids.extend(result.get("removed_session_ids", []))
        touched_usernames.append(owner_username)

    if removed_count <= 0:
        raise HTTPException(status_code=404, detail="未找到要删除的分析历史")

    normalized_run_ids = sorted(set(str(item or "").strip() for item in removed_run_ids if str(item or "").strip()))
    normalized_session_ids = sorted(set(str(item or "").strip() for item in removed_session_ids if str(item or "").strip()))
    normalized_users = sorted(set(str(item or "").strip() for item in touched_usernames if str(item or "").strip()))

    return {
        "success": True,
        "message": f"已删除 {removed_count} 条分析 run，覆盖 {len(normalized_session_ids)} 个 session",
        "removed_count": removed_count,
        "removed_run_ids": normalized_run_ids,
        "removed_session_ids": normalized_session_ids,
        "removed_usernames": normalized_users,
        "scope": "all" if requester_is_superuser else "self",
        "requester": requester,
    }


@app.get("/api/case-finding/config")
async def get_case_finding_config(username: str = Query("default")):
    config = case_finding_service.get_config(username)
    return {"success": True, "config": config}


def _require_local_handoff_client(request: Request) -> None:
    client_host = request.client.host if request.client else None
    if not is_loopback_client(client_host):
        raise HTTPException(status_code=403, detail="HaiSee 交接接口仅允许本机访问")


@app.post("/api/integrations/haisee/handoffs", status_code=201)
async def receive_haisee_handoff(request: Request, body: dict = Body(...)):
    _require_local_handoff_client(request)
    try:
        handoff_id = haisee_handoff_store.create(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"handoff_id": handoff_id}


@app.get("/api/integrations/haisee/handoffs/{handoff_id}")
async def get_haisee_handoff(handoff_id: str, request: Request):
    _require_local_handoff_client(request)
    handoff = haisee_handoff_store.get(handoff_id)
    if handoff is None:
        raise HTTPException(status_code=404, detail="交接任务不存在或已过期")
    return {
        "source_task_id": handoff.source_task_id,
        "title": handoff.title,
        "prompt": handoff.prompt,
    }


@app.post("/api/integrations/haisee/handoffs/{handoff_id}/consume")
async def consume_haisee_handoff(handoff_id: str, request: Request):
    _require_local_handoff_client(request)
    if not haisee_handoff_store.consume(handoff_id):
        raise HTTPException(status_code=404, detail="交接任务不存在或已过期")
    return {"success": True}


@app.post("/api/case-finding/config")
async def save_case_finding_config(body: dict = Body(...)):
    username = body.get("username", "default")
    config = case_finding_service.save_config(username, body.get("config", {}))
    return {"success": True, "config": config, "message": "监测预警配置已保存"}


@app.get("/api/case-finding/overview")
async def get_case_finding_overview(username: str = Query("default")):
    return {
        "success": True,
        "config": case_finding_service.get_config(username),
        "overview": case_finding_service.overview(username),
    }


@app.get("/api/case-finding/items")
async def list_case_finding_items(
    username: str = Query("default"),
    limit: int = Query(30, ge=1, le=500),
    q: str = Query(""),
):
    return {"success": True, "items": case_finding_service.list_items(username, limit=limit, query=q)}


@app.get("/api/case-finding/items/{item_id}")
async def get_case_finding_item_detail(item_id: str, username: str = Query("default")):
    try:
        item = case_finding_service.get_item_detail(username, item_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="未找到案件详情")
    return {"success": True, "item": item}


@app.get("/api/case-finding/tasks")
async def list_case_finding_tasks(username: str = Query("default"), limit: int = Query(30, ge=1, le=100)):
    return {"success": True, "tasks": case_finding_service.list_tasks(username, limit=limit)}


def _resolve_case_finding_connector(config: Dict[str, Any], connector_id: str) -> Dict[str, Any]:
    for connector in config.get("source_connectors", []):
        if isinstance(connector, dict) and str(connector.get("id") or "").strip() == connector_id:
            return connector
    return {}


def _extract_case_finding_connector_token(request: Request, body: Optional[dict]) -> str:
    if isinstance(body, dict):
        body_token = str(body.get("connector_token") or body.get("shared_token") or "").strip()
        if body_token:
            return body_token
    header_token = str(
        request.headers.get("x-casefinding-token")
        or request.headers.get("x-case-finding-token")
        or ""
    ).strip()
    if header_token:
        return header_token
    authorization = str(request.headers.get("authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return ""


@app.post("/api/case-finding/manual-analyze")
async def manual_analyze_case_finding_item(request: Request, body: dict = Body(...)):
    username = get_current_user_from_token(request)
    if not username:
        raise HTTPException(401, detail="请先登录后使用案件分析模型。")
    content = str(body.get("content") or body.get("text") or "").strip()
    selected_database_sources = body.get("selected_database_sources") if isinstance(body.get("selected_database_sources"), list) else []
    if not content:
        raise HTTPException(status_code=400, detail="请输入案件内容后再提交")
    if len(content) > 10000:
        raise HTTPException(status_code=400, detail="案件内容最多支持 10000 字")

    case_config = case_finding_service.get_config(username)
    source_context = case_finding_service.build_source_context(
        username,
        selected_database_sources=selected_database_sources,
        seed_payload={"content": content},
    )
    role_providers = {}

    try:
        configured_targets = [
            str(item.get("label") or item.get("id") or "").strip()
            for item in case_config.get("analysis_targets", [])
            if isinstance(item, dict) and str(item.get("label") or item.get("id") or "").strip()
        ]
        grounded_hint_lines: List[str] = []
        schema_lines = source_context.get("schema_lines") if isinstance(source_context.get("schema_lines"), list) else []
        if schema_lines:
            grounded_hint_lines.append("当前已连接数据源字段与含义：")
            grounded_hint_lines.extend(f"- {line}" for line in schema_lines[:4])
        target_hints = source_context.get("target_hints") if isinstance(source_context.get("target_hints"), list) else []
        if target_hints:
            grounded_hint_lines.append("分析方向必须仅从以下可直接落地的目标中选择：")
            grounded_hint_lines.extend(
                f"- {str((hint or {}).get('reason') or '').strip()}"
                for hint in target_hints[:5]
                if str((hint or {}).get("reason") or "").strip()
            )
        grounded_hint_text = "\n".join(grounded_hint_lines).strip()
        prompt_prefix = (
            "请将下面的案件文本解析为后续数据分析可直接使用的极简案件卡。\n"
            "你必须只输出一个 JSON 对象，不要输出代码块、解释或其他文字。\n"
            "JSON 字段要求：\n"
            "title: string，案件标题或线索主题；\n"
            "case_no: string，完整案件号/文号，必须保留原文全称；\n"
            "enterprise: string，企业全称；\n"
            "case_time: string，涉案时间或时间区间；\n"
            "customs_office: string，海关名称，可包含多个海关；\n"
            "illegal_behavior: string，只提取最关键的违法行为段原文，不要总结改写，不要混入法条和处罚依据；\n"
            "severity: integer，1-100 风险强度；\n"
            "violation_type: string，可选，用一句话概括违法行为类型；\n"
            "declaration_numbers: string[]，若出现报关单号则提取；\n"
            "declared_hs_codes: string[]，若出现“申报商品编号”为某编码则提取；\n"
            "actual_hs_codes: string[]，若出现“实际商品编号”为某编码则提取；\n"
            "keywords: string[]，仅保留 3-8 个与检索相关的关键词；\n"
            "entities: object，可包含 enterprise, commodity, hs_code, origin, port, declaration_no, supplier, importer。\n"
            f"系统当前优先方向：{'、'.join(configured_targets[:8]) if configured_targets else '价格异常、归类、证件、原产地、企业关系'}。\n"
        )
        prompt_suffix = (
            "如果原文没有明确字段，可留空，但不要编造具体编号、网址或事实。\n"
            "除 illegal_behavior 外，其余字段尽量简短。illegal_behavior 必须优先提取“经我关调查，当事人有以下违法行为：……”这类核心段落。\n\n"
            f"案件原文：\n{content}"
        )
        prompt = "".join([prompt_prefix, f"{grounded_hint_text}\n" if grounded_hint_text else "", prompt_suffix])
        candidate_roles = ["analysis"]

        def _run_manual_analysis_attempts(active_role_providers: Dict[str, Dict[str, Any]]):
            seen_signatures = set()
            local_attempt_notes: List[str] = []
            local_raw_result = ""
            local_normalized_provider: Dict[str, Any] = {}
            local_llm_model = ""
            local_provider_role = "analysis"
            saw_retryable_error = False

            for role_name in candidate_roles:
                candidate_attempts: List[Tuple[Dict[str, Any], str]] = []
                provided_candidate = active_role_providers.get(role_name)
                if isinstance(provided_candidate, dict) and provided_candidate:
                    candidate_attempts.append((deepcopy(provided_candidate), "request"))

                saved_candidate, resolved_role = _resolve_saved_model_provider(username, role_name)
                if resolved_role != "default" and isinstance(saved_candidate, dict) and saved_candidate:
                    candidate_attempts.append((deepcopy(saved_candidate), "saved"))

                if not candidate_attempts:
                    local_attempt_notes.append(f"{role_name}: 未配置模型")
                    continue

                for candidate_provider, candidate_source in candidate_attempts:
                    normalized_candidate = normalize_model_provider_config(candidate_provider)
                    signature = json.dumps(normalized_candidate, ensure_ascii=False, sort_keys=True)
                    if signature in seen_signatures:
                        continue
                    seen_signatures.add(signature)

                    note_prefix = role_name if candidate_source == "request" else f"{role_name}(saved)"

                    if role_name == "vector" and _model_looks_embedding_only(normalized_candidate):
                        local_attempt_notes.append(f"{note_prefix}: 当前模型为 embedding-only，跳过 chat 解析")
                        continue

                    try:
                        llm_client, local_llm_model, local_normalized_provider = get_runtime_llm(normalized_candidate)
                        response = _create_chat_completion_with_retry(
                            llm_client,
                            {
                                "model": local_llm_model,
                                "messages": [
                                    {
                                        "role": "system",
                                        "content": "你是海关监测预警任务解析助手，负责将自由文本整理成结构化任务要素，便于后续拆解分析目标、形成队列任务和独立报告。",
                                    },
                                    {"role": "user", "content": prompt},
                                ],
                                "temperature": 0.2,
                                "max_tokens": 1800,
                                "response_format": {"type": "json_object"},
                            },
                        )
                        try:
                            local_raw_result = str(response.choices[0].message.content or "").strip()
                        except Exception:
                            local_raw_result = ""

                        if local_raw_result:
                            try:
                                parsed_preview = _coerce_manual_analysis_payload(
                                    _extract_json_object_from_llm_output(local_raw_result)
                                )
                            except ValueError:
                                parsed_preview = {}

                            if not parsed_preview:
                                try:
                                    repaired_preview = _repair_manual_analysis_json_output(
                                        llm_client,
                                        local_llm_model,
                                        local_raw_result,
                                    )
                                    local_raw_result = json.dumps(
                                        _coerce_manual_analysis_payload(repaired_preview),
                                        ensure_ascii=False,
                                    )
                                except Exception as repair_exc:
                                    local_attempt_notes.append(f"{note_prefix}(repair): {normalize_http_error(repair_exc)[:180]}")

                        local_provider_role = role_name
                        break
                    except Exception as exc:
                        if _is_retryable_llm_exception(exc):
                            saw_retryable_error = True
                        local_attempt_notes.append(f"{note_prefix}: {normalize_http_error(exc)[:180]}")
                        local_raw_result = ""

                if local_raw_result:
                    break

            return (
                local_raw_result,
                local_normalized_provider,
                local_llm_model,
                local_provider_role,
                local_attempt_notes,
                saw_retryable_error,
            )

        raw_result, normalized_provider, llm_model, provider_role, attempt_notes, saw_retryable_error = _run_manual_analysis_attempts(role_providers)
        if not raw_result and role_providers:
            saved_only_result, saved_only_provider, saved_only_model, saved_only_role, saved_only_notes, saved_only_retryable = _run_manual_analysis_attempts({})
            if saved_only_result:
                raw_result = saved_only_result
                normalized_provider = saved_only_provider
                llm_model = saved_only_model
                provider_role = saved_only_role
            else:
                attempt_notes.extend(f"saved-only: {note}" for note in saved_only_notes)
                saw_retryable_error = saw_retryable_error or saved_only_retryable

        if not raw_result and saw_retryable_error:
            time_module.sleep(0.6)
            retry_result, retry_provider, retry_model, retry_role, retry_notes, _ = _run_manual_analysis_attempts({})
            if retry_result:
                raw_result = retry_result
                normalized_provider = retry_provider
                llm_model = retry_model
                provider_role = retry_role
            else:
                attempt_notes.extend(f"retry: {note}" for note in retry_notes)

        if not raw_result:
            joined_notes = "；".join(attempt_notes[:5]) or "未找到可用于结构化解析的模型"
            raise HTTPException(status_code=502, detail=f"手动案件解析失败：{joined_notes}")

        try:
            parsed = _coerce_manual_analysis_payload(_extract_json_object_from_llm_output(raw_result))
        except ValueError:
            parsed = {}

        analysis = case_finding_service.normalize_manual_analysis(content, parsed)
        analysis = case_finding_service.ground_analysis_with_source_context(analysis, case_config, source_context)
        analysis = case_finding_service.enrich_analysis_with_paradigm(analysis, case_config, source_context=source_context)
        feature_text = case_finding_service.render_manual_feature_summary(analysis)
        analysis_prompt = case_finding_service.build_manual_analysis_prompt(analysis, case_config, source_context=source_context)
        analysis["source_context"] = source_context
        analysis["feature_text"] = feature_text
        analysis["analysis_prompt"] = analysis_prompt
        fallback_used = provider_role != "analysis"
        role_label = {
            "vector": "向量",
            "parsing": "解析",
            "analysis": "分析",
        }.get(provider_role, provider_role)
        return {
            "success": True,
            "analysis": analysis,
            "feature_text": feature_text,
            "analysis_prompt": analysis_prompt,
            "provider": normalized_provider.get("label") or normalized_provider.get("providerType") or "model",
            "model": normalized_provider.get("model") or llm_model,
            "used_role": provider_role,
            "used_role_label": role_label,
            "fallback_used": fallback_used,
            "message": (
                f"案件内容已解析为案件要素及行为特征（已自动使用{role_label}模型）"
                if fallback_used else
                "案件内容已解析为案件要素及行为特征"
            ),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"手动案件解析失败：{normalize_http_error(exc)}")


@app.post("/api/case-finding/ingest")
async def ingest_case_finding_item(request: Request, body: dict = Body(...)):
    username = body.get("username", "default")
    source_id = str(body.get("source_id") or body.get("connector_id") or "").strip()
    if source_id:
        config = case_finding_service.get_config(username)
        connector = _resolve_case_finding_connector(config, source_id)
        if connector and str(connector.get("type") or "") == "webhook":
            shared_token = str(connector.get("shared_token") or "").strip()
            auth_mode = str(connector.get("auth_mode") or "").strip().lower()
            if auth_mode == "shared_token" and shared_token:
                provided_token = _extract_case_finding_connector_token(request, body)
                if provided_token != shared_token:
                    raise HTTPException(status_code=401, detail="案件推送令牌无效")
    try:
        result = case_finding_service.ingest(username, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/import/excel")
async def import_case_finding_excel_tasks(body: dict = Body(...)):
    username = body.get("username", "default")
    try:
        result = case_finding_service.import_specified_excel_tasks(username, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/import/excel-file")
async def import_case_finding_excel_file_tasks(
    file: UploadFile = File(...),
    username: str = Form("default"),
    session_id: str = Form("default"),
    selected_database_sources: str = Form("[]"),
):
    safe_username = str(username or "default").strip() or "default"
    safe_session_id = str(session_id or "default").strip() or "default"
    workspace_dir = Path(get_session_workspace(safe_session_id, safe_username))
    upload_dir = workspace_dir / "case_finding_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    original_name = Path(str(file.filename or "specified_tasks.xlsx")).name
    target_path = uniquify_path(upload_dir / original_name)
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Excel 模板文件过大，请控制在 50MB 以内")
    target_path.write_bytes(content)
    try:
        parsed_sources = json.loads(selected_database_sources or "[]")
    except Exception:
        parsed_sources = []
    try:
        result = case_finding_service.import_specified_excel_tasks(
            safe_username,
            {
                "username": safe_username,
                "session_id": safe_session_id,
                "workspace_file_path": target_path.relative_to(workspace_dir).as_posix(),
                "selected_database_sources": parsed_sources,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, "uploaded_file": target_path.name, **result}


@app.post("/api/case-finding/import/directory")
async def import_case_finding_directory_tasks(body: dict = Body(...)):
    username = body.get("username", "default")
    try:
        result = case_finding_service.scan_clue_directory(username, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/import/files")
async def import_case_finding_uploaded_files_tasks(
    files: List[UploadFile] = File(...),
    username: str = Form("default"),
    session_id: str = Form("default"),
    selected_database_sources: str = Form("[]"),
):
    safe_username = str(username or "default").strip() or "default"
    safe_session_id = str(session_id or "default").strip() or "default"
    workspace_dir = Path(get_session_workspace(safe_session_id, safe_username))
    upload_dir = workspace_dir / "case_finding_clues"
    upload_dir.mkdir(parents=True, exist_ok=True)
    relative_paths: List[str] = []
    uploaded_files: List[Dict[str, Any]] = []
    total_size = 0
    for file in files[:100]:
        original_name = Path(str(file.filename or "clue_document")).name
        target_path = uniquify_path(upload_dir / original_name)
        content = await file.read()
        if len(content) > 80 * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"线索材料过大：{original_name}，单文件请控制在 80MB 以内")
        total_size += len(content)
        if total_size > 300 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="线索材料总大小超过 300MB，请分批上传")
        target_path.write_bytes(content)
        relative_path = target_path.relative_to(workspace_dir).as_posix()
        relative_paths.append(relative_path)
        uploaded_files.append({"name": target_path.name, "path": relative_path, "size": len(content)})
    try:
        parsed_sources = json.loads(selected_database_sources or "[]")
    except Exception:
        parsed_sources = []
    try:
        result = case_finding_service.scan_clue_files(
            safe_username,
            {
                "username": safe_username,
                "session_id": safe_session_id,
                "workspace_file_paths": relative_paths,
                "selected_database_sources": parsed_sources,
                "max_files": 100,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, "uploaded_files": uploaded_files, **result}


@app.post("/api/case-finding/autonomous/generate")
async def generate_case_finding_autonomous_tasks(body: dict = Body(...)):
    username = body.get("username", "default")
    try:
        result = case_finding_service.generate_autonomous_monitoring_tasks(username, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.get("/api/case-finding/report-output-config")
async def get_case_finding_report_output_config(username: str = Query("default")):
    return {"success": True, "config": case_finding_service.get_report_output_config(username)}


@app.post("/api/case-finding/report-output-config")
async def save_case_finding_report_output_config(body: dict = Body(...)):
    username = str(body.get("username") or "default").strip() or "default"
    try:
        result = case_finding_service.save_report_output_config(username, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/connectors/{connector_id}/preview")
async def preview_case_finding_connector(connector_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    connector_override = body.get("connector") if isinstance(body, dict) and isinstance(body.get("connector"), dict) else None
    try:
        result = case_finding_service.preview_connector(
            username,
            connector_id,
            connector_override=connector_override,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="未找到指定的案件连接器")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/connectors/{connector_id}/run")
async def run_case_finding_connector(connector_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    selected_database_sources = body.get("selected_database_sources") if isinstance(body, dict) and isinstance(body.get("selected_database_sources"), list) else []
    try:
        result = case_finding_service.run_connector(
            username,
            connector_id,
            selected_database_sources=selected_database_sources,
            trigger="manual",
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="未找到指定的案件连接器")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/tasks/{task_id}/enqueue")
async def enqueue_case_finding_task(task_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    session_id = body.get("session_id", "") if isinstance(body, dict) else ""
    try:
        result = case_finding_service.enqueue_task(username, task_id, session_id=str(session_id or ""))
    except KeyError:
        raise HTTPException(status_code=404, detail="监测预警任务不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.post("/api/case-finding/tasks/{task_id}/pause")
async def pause_case_finding_task(task_id: str, body: Optional[dict] = Body(default=None)):
    username = body.get("username", "default") if isinstance(body, dict) else "default"
    try:
        result = case_finding_service.pause_task(username, task_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="监测预警任务不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


@app.delete("/api/case-finding/tasks/completed")
async def clear_completed_case_finding_tasks(username: str = Query("default")):
    result = case_finding_service.clear_completed_tasks(username)
    return {"success": True, **result}


@app.delete("/api/case-finding/tasks/{task_id}")
async def delete_case_finding_task(task_id: str, username: str = Query("default")):
    try:
        result = case_finding_service.delete_task(username, task_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="监测预警任务不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, **result}


_EXPORTABLE_CONFIG_FILES = (
    "model_providers.json",
    "database_connections.json",
    "knowledge_settings.json",
    "analysis_history_settings.json",
    "case_finding/config.json",
)


@app.get("/api/config/export")
async def export_user_config(username: str = Query("default")):
    """导出用户的核心配置（模型/数据库/知识库/分析历史）为一个 JSON 文件，供本地备份或迁移。

    仅导出体积很小的配置项，排除知识库本身（当前可用数据知识、离线业务知识库、
    数据字典知识库等大文件）与快照存储，便于在本地保存与跨环境加载。
    """
    config_dir = _get_user_config_dir(username)
    configs: Dict[str, Any] = {}
    for relative_name in _EXPORTABLE_CONFIG_FILES:
        file_path = os.path.join(config_dir, *relative_name.split("/"))
        try:
            if os.path.isfile(file_path):
                with open(file_path, "r", encoding="utf-8") as handle:
                    configs[relative_name] = json.load(handle)
        except Exception:
            configs[relative_name] = {}
    return {
        "format": "deepanalyze-config-export",
        "version": 1,
        "username": username,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "configs": configs,
    }


@app.post("/api/config/import")
async def import_user_config(body: Optional[dict] = Body(default=None)):
    """从本地导出的配置文件内容恢复用户的核心配置（仅接受白名单内的小配置项）。"""
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须为 JSON 对象")
    username = body.get("username") if isinstance(body.get("username"), str) and body.get("username") else "default"
    incoming = body.get("configs") if isinstance(body.get("configs"), dict) else body.get("files")
    if not isinstance(incoming, dict) or not incoming:
        raise HTTPException(status_code=400, detail="缺少 configs 字段")

    config_dir = Path(_get_user_config_dir(username)).resolve()
    restored: List[str] = []
    for relative_name, payload in incoming.items():
        normalized = str(relative_name or "").strip().lstrip("/")
        if normalized not in _EXPORTABLE_CONFIG_FILES:
            continue
        destination = (config_dir / normalized).resolve()
        if config_dir != destination and config_dir not in destination.parents:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        restored.append(normalized)

    return {
        "success": True,
        "restored": restored,
        "message": f"已从本地文件恢复 {len(restored)} 项配置",
    }


from confirmed_dictionary_api import create_router as create_confirmed_dictionary_router
app.include_router(create_confirmed_dictionary_router(_get_user_config_dir, get_current_user_from_token))

from dataset_api import create_dataset_router
from office_preview import create_office_router
from runtime_diagnostics import create_runtime_diagnostics_router
from tactics.routes import create_tactics_router, TacticsBodyLimitMiddleware
from tactics_runtime import complete_tactic
from user_workspace_api import create_user_workspace_router, UserWorkspaceBodyLimitMiddleware

app.add_middleware(UserWorkspaceBodyLimitMiddleware)
app.include_router(create_user_workspace_router(
    get_current_user_from_token,
    lambda owner, session: get_session_workspace(session, owner),
))

app.add_middleware(TacticsBodyLimitMiddleware)
app.include_router(create_tactics_router(
    get_current_user_from_token,
    lambda owner: Path(_get_user_config_dir(owner)) / "tactics",
    lambda owner, system, prompt: complete_tactic(
        owner, system, prompt, _resolve_saved_model_provider, get_runtime_llm,
    ),
))

app.include_router(create_dataset_router(
    get_current_user_from_token,
    lambda owner, session: get_session_workspace(session, owner),
))
app.include_router(create_office_router(
    get_current_user_from_token,
    lambda owner, session: get_session_workspace(session, owner),
))
app.include_router(create_runtime_diagnostics_router(
    root_for_user=lambda owner: Path(get_session_workspace("default", owner)).parent,
    resolve_user=get_current_user_from_token,
    version=(Path(__file__).resolve().parents[2] / "VERSION").read_text().strip(),
))


from analysis_execution_api import create_analysis_execution_router
app.include_router(create_analysis_execution_router(get_current_user_from_token, TASK_EXECUTION_STORE))




if __name__ == "__main__":
    print("🚀 启动后端服务...")
    print(f"   - API服务: http://localhost:{API_SERVER_PORT}")
    print(f"   - 文件服务: http://localhost:{HTTP_SERVER_PORT}")
    uvicorn.run(app, host="0.0.0.0", port=API_SERVER_PORT)
