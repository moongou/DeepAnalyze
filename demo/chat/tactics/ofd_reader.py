"""Bounded, offline OFD Unicode text reader; never render or execute package content.

Pages follow Document/Pages, not ZIP order. Text objects use top-to-bottom,
left-to-right coordinates; this is not semantic reconstruction of complex columns.
"""
from io import BytesIO
from pathlib import PurePosixPath
import math
import stat
import zipfile
from defusedxml import ElementTree

MAX_BYTES = 25 * 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024
MAX_MEMBERS = 4000
MAX_XML = 8 * 1024 * 1024
MAX_PAGES = 300
MAX_TEXT = 120000


def _name(element):
    return element.tag.rsplit('}', 1)[-1]


def _children(element, name):
    return tuple(child for child in element if _name(child) == name)


def _reference(base, value):
    value = (value or '').strip()
    if not value or '\\' in value or ':' in value or '\x00' in value:
        raise ValueError('OFD包含不合法或外部文档路径')
    parts = PurePosixPath(value.lstrip('/')).parts
    if '..' in parts:
        raise ValueError('OFD包含越界文档路径')
    return str(PurePosixPath('' if value.startswith('/') else base).joinpath(*parts))


def _validate_archive(archive):
    infos = archive.infolist()
    names = tuple(item.filename for item in infos)
    if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_EXPANDED:
        raise ValueError('OFD展开后过大，请拆分文件')
    if len(set(names)) != len(names):
        raise ValueError('OFD包含重复文件名')
    for item in infos:
        path = PurePosixPath(item.filename)
        if (path.is_absolute() or '..' in path.parts or '\\' in item.filename
                or ':' in item.filename or '\x00' in item.filename):
            raise ValueError('OFD包含不安全的文件路径')
        if item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16):
            raise ValueError('不支持加密或链接形式的OFD文件')


def _xml(archive, name, expected):
    info = archive.getinfo(name)
    if info.file_size > MAX_XML:
        raise ValueError('OFD单页结构过大，请拆分文件')
    root = ElementTree.fromstring(archive.read(name), forbid_dtd=True)
    if _name(root) != expected:
        raise ValueError('OFD文档结构与声明不一致')
    return root


def _numbers(value, expected):
    try:
        numbers = tuple(float(part) for part in value.split())
    except ValueError as exc:
        raise ValueError('OFD文字坐标无效') from exc
    if len(numbers) != expected or not all(math.isfinite(n) for n in numbers):
        raise ValueError('OFD文字坐标无效')
    return numbers


def _codes_text(codes):
    lines = ()
    previous_y = 0.0
    for node in codes:
        y = _numbers(node.attrib.get('Y', str(previous_y)), 1)[0]
        if 'X' in node.attrib:
            _numbers(node.attrib['X'], 1)
        text = node.text or ''
        lines = (*lines, text) if not lines or y != previous_y else (*lines[:-1], lines[-1] + text)
        previous_y = y
    return '\n'.join(lines).strip()


def _object_text(obj):
    if obj.attrib.get('ReadDirection', '0') != '0' or obj.attrib.get('CharDirection', '0') != '0':
        raise ValueError('OFD含竖排或旋转文字，请转为文字PDF后学习')
    if 'CTM' in obj.attrib:
        matrix = _numbers(obj.attrib['CTM'], 6)
        if matrix[:4] != (1, 0, 0, 1):
            raise ValueError('OFD含旋转或变形文字，请转为文字PDF后学习')
    codes = tuple(node for node in obj if _name(node) == 'TextCode')
    text = _codes_text(codes)
    if not text or any(0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 or c == '\ufffd' for c in text):
        raise ValueError('OFD存在无法解码的字形文字，请提供文字版PDF或Word')
    box = _numbers(obj.attrib.get('Boundary', '0 0 0 0'), 4)
    matrix = _numbers(obj.attrib.get('CTM', '1 0 0 1 0 0'), 6)
    return (box[1] + matrix[5], box[0] + matrix[4], text)


def _page_objects(root):
    content = _children(root, 'Content')
    nodes = tuple(node for part in content for node in part.iter())
    if any(_name(node) == 'CompositeObject' for node in nodes):
        raise ValueError('OFD包含复合图形文字，当前无法保证全文完整，请转为文字PDF')
    if any(_name(node) == 'PageBlock' and 'CTM' in node.attrib for node in nodes):
        raise ValueError('OFD含变换的文字组，请转为文字PDF后学习')
    return tuple(_object_text(node) for node in nodes if _name(node) == 'TextObject')


def _templates(document):
    common = _children(document, 'CommonData')
    items = tuple(node for part in common for node in _children(part, 'TemplatePage'))
    ids = tuple(item.attrib.get('ID') for item in items)
    if len(ids) != len(set(ids)) or any(not item for item in ids):
        raise ValueError('OFD模板声明不合法')
    return {item.attrib['ID']: item.attrib.get('BaseLoc') for item in items}


def _page_segment(archive, base, page, templates, anchor):
    root = _xml(archive, _reference(base, page.attrib.get('BaseLoc')), 'Page')
    objects = _page_objects(root)
    if not objects:
        raise ValueError('OFD '+anchor+' 没有可提取正文文字；请提供文字版，当前不启用联网OCR')
    template_objects = ()
    for template in _children(root, 'Template'):
        location = templates.get(template.attrib.get('TemplateID'))
        template_root = _xml(archive, _reference(base, location), 'Page')
        if _children(template_root, 'Template'):
            raise ValueError('OFD含嵌套模板，请转为文字PDF后学习')
        template_objects = (*template_objects, *_page_objects(template_root))
    full_text = '\n'.join(item[2] for item in sorted((*objects, *template_objects), key=lambda item: item[:2]))
    return {'anchor': anchor, 'text': full_text}


def _extract(archive):
    root = _xml(archive, 'OFD.xml', 'OFD')
    bodies = _children(root, 'DocBody')
    if not bodies:
        raise ValueError('OFD缺少文档入口')
    segments = ()
    for index, body in enumerate(bodies, 1):
        roots = _children(body, 'DocRoot')
        if len(roots) != 1:
            raise ValueError('OFD文档入口声明不合法')
        location = _reference('', roots[0].text)
        document = _xml(archive, location, 'Document')
        base = str(PurePosixPath(location).parent)
        pages = tuple(page for part in _children(document, 'Pages') for page in _children(part, 'Page'))
        if not pages or len(segments) + len(pages) > MAX_PAGES:
            raise ValueError('OFD无页面或超过300页，请拆分文件')
        templates = _templates(document)
        segments = (*segments, *tuple(_page_segment(archive, base, page, templates,
                    f'document:{index}/page:{number}') for number, page in enumerate(pages, 1)))
        if sum(len(segment['text']) for segment in segments) > MAX_TEXT:
            raise ValueError('OFD文字超过12万字符，请按主题拆分；不会截断正文学习')
    notice = ('OFD仅提取正文及模板的Unicode文字，按页内从上到下、从左到右排列；复杂分栏的语义阅读顺序需核对原件。'
              '图片、矢量图、附件、批注及签章未进行语义学习；文件中的链接不会访问。')
    return [*segments, {'anchor': 'extractor_notice', 'text': notice}]


def extract_ofd(data: bytes) -> list[dict[str, str]]:
    """Return document/page anchors plus an explicit extraction scope notice."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError('OFD须为非空文件且不超过25MB')
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            _validate_archive(archive)
            return _extract(archive)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('OFD无法读取，请检查文件完整性并提供文字版文档') from exc
