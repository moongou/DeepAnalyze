"""Resolve literal artifact references without guessing filenames or changing cwd."""
import ast
from pathlib import Path


def _artifact_path(value: str, root: Path) -> str:
    generated = root / 'generated'
    relative = Path(value)
    if '..' in relative.parts:
        return value
    if relative.is_absolute():
        try:
            relative = relative.relative_to(generated)
        except ValueError:
            return value
    elif relative.parts and relative.parts[0] == 'generated':
        relative = Path(*relative.parts[1:])
    elif len(relative.parts) == 1 and (generated / relative).is_file() and not (root / relative).exists():
        pass
    else:
        return value
    # Preserve real nested files. An unrelated nested directory must not hide
    # an existing report at the canonical path.
    while relative.parts and relative.parts[0] == 'generated':
        candidate = Path(*relative.parts[1:])
        if (generated / relative).exists():
            break
        if (generated / 'generated').exists() and not (generated / candidate).is_file():
            break
        relative = candidate
    result = generated / relative
    if not result.resolve().is_relative_to(root.resolve()):
        return value
    return str(result)


def resolve_artifact_path(value, workspace: str):
    """Resolve at the IO boundary, preserving buffers, descriptors and other paths."""
    if not isinstance(value, (str, Path)):
        return value
    fixed = _artifact_path(str(value), Path(workspace))
    if fixed == str(value):
        return value
    return Path(fixed) if isinstance(value, Path) else fixed


_PATH_ARGUMENTS = {
    'open': 'file', 'read_csv': 'filepath_or_buffer', 'read_table': 'filepath_or_buffer',
    'read_parquet': 'path', 'read_excel': 'io', 'read_json': 'path_or_buf',
    'savefig': 'fname', 'to_csv': 'path_or_buf', 'to_parquet': 'path',
    'to_excel': 'excel_writer', 'to_json': 'path_or_buf',
    'exists': 'path', 'isfile': 'path', 'isdir': 'path', 'getsize': 'filename',
    'getmtime': 'filename', 'listdir': 'path', 'scandir': 'path', 'glob': 'pathname', 'stat': 'path',
}


def normalize_artifact_literals(code: str, workspace: Path) -> str:
    """Normalize actual IO path arguments, never business strings or comparisons."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    lines = code.splitlines(keepends=True)
    offsets = tuple(sum(len(line.encode('utf-8')) for line in lines[:i]) for i in range(len(lines)))
    arguments = tuple(
        argument
        for node in ast.walk(tree) if isinstance(node, ast.Call)
        for name in (node.func.attr if isinstance(node.func, ast.Attribute)
                     else node.func.id if isinstance(node.func, ast.Name) else '',)
        if name in _PATH_ARGUMENTS
        # Path.glob takes a relative pattern, unlike glob.glob's pathname.
        if name != 'glob' or isinstance(node.func, ast.Name) or (
            isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
            and node.func.value.id == 'glob')
        if name != 'open' or isinstance(node.func, ast.Name) or (
            isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
            and node.func.value.id == 'builtins')
        for argument in ([node.args[0]] if node.args else
                         [kw.value for kw in node.keywords if kw.arg == _PATH_ARGUMENTS[name]])
    )
    receivers = tuple(node.func.value for node in ast.walk(tree)
                      if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                      and node.func.attr in {'exists', 'is_file', 'is_dir', 'read_text', 'write_text',
                                            'read_bytes', 'write_bytes', 'open', 'stat'})
    data = code.encode('utf-8')
    spans = tuple((offsets[n.lineno - 1] + n.col_offset,
                   offsets[n.end_lineno - 1] + n.end_col_offset) for n in (*arguments, *receivers))
    # Keep outer IO expressions if nested calls overlap.
    outer = tuple((a, b) for a, b in spans if not any(c <= a and d >= b and (c, d) != (a, b) for c, d in spans))
    for start, end in sorted(set(outer), reverse=True):
        original = data[start:end]
        if b"__import__('artifact_paths').resolve_artifact_path(" in original:
            continue
        wrapper = b"__import__('artifact_paths').resolve_artifact_path(" + original
        wrapper += (", " + repr(str(Path(workspace).resolve())) + ")").encode('utf-8')
        data = data[:start] + wrapper + data[end:]
    return data.decode('utf-8')


def build_artifact_context(workspace: Path, limit: int = 20) -> str:
    generated = Path(workspace).resolve() / 'generated'
    try:
        files = tuple(sorted((p for p in generated.glob('*') if p.is_file() and not p.is_symlink()
                              and p.suffix.lower() in {'.csv', '.parquet', '.json', '.xlsx', '.md', '.pdf', '.docx', '.png', '.jpg', '.svg'}),
                             key=lambda p: p.stat().st_mtime, reverse=True))
        lines = tuple(f'- {p.name}: {p} ({p.stat().st_size} bytes)' for p in files[:limit])
    except OSError:
        lines = ('产物清单暂不可用，请使用已确认的执行输出路径或重新列目录。',)
    return ('当前会话产物路径约定：cwd是工作区，generated是其子目录。以下为实际存在的文件（最近更新最多20个，不是全部文件）。'
            '绝对路径直接读写，不再添加generated前缀；缺文件先列目录或重新执行原有受限SQL，不要猜文件名或因此读取全部业务表到内存。\n'
            'SQL数据集优先读取.parquet：pd.read_parquet(path, engine="pyarrow", dtype_backend="pyarrow")；'
            '金额保留Decimal，业务代码保留字符串，禁止为方便而全表转float。需要绘图时仅转换绘图列。'
            '同名CSV为兼容交换文件，不能靠CSV自动推断代码、金额类型；.metadata.json记录来源、字段类型及截断限制。'
            'Parquet依赖已随离线镜像提供，缺失时报告组件问题，不在线安装。\n'
            + '\n'.join(lines))[:5000]
