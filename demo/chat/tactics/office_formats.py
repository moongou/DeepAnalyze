"""Bounded offline Office text extraction; never evaluate macros or formulas."""
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import tempfile
from zipfile import ZipFile
from defusedxml import ElementTree as XML

EXTENSIONS = {'.doc', '.rtf', '.ppt', '.pptx', '.xls', '.xlsx', '.odt', '.ods', '.odp'}
MAX_MEMBERS = 2000
MAX_EXPANDED = 100 * 1024 * 1024
MAX_CELLS = 100000
MAX_TEXT = 120000
ODF_TYPES = {'.odt': 'text', '.ods': 'spreadsheet', '.odp': 'presentation'}


def _archive(data, required):
    archive = ZipFile(BytesIO(data))
    try:
        entries = archive.infolist()
        names = tuple(item.filename for item in entries)
        if required not in names or len(set(names)) != len(names):
            raise ValueError('文档格式与后缀不匹配，或包含重复条目')
        if len(entries) > MAX_MEMBERS or sum(i.file_size for i in entries) > MAX_EXPANDED:
            raise ValueError('Office文档展开后过大，请拆分')
        for item in entries:
            name = item.filename.lower()
            path = PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or '\\' in name or item.flag_bits & 1:
                raise ValueError('文档包含不合法路径或加密内容')
            if any(x in name for x in ('vbaproject', '/embeddings/', 'scripts/', 'basic/')):
                raise ValueError('学习文章不支持宏或嵌入式对象，请导出文字版')
            if name.endswith('.rels'):
                root = XML.fromstring(archive.read(item))
                if any(r.get('TargetMode', '').lower() == 'external' and not r.get('Type', '').endswith('/hyperlink') for r in root):
                    raise ValueError('文档包含外部资源，请嵌入资源后上传')
        return archive
    except Exception:
        archive.close()
        raise


def _legacy(extension, data):
    if extension == '.rtf':
        if not data.lstrip().startswith(b'{\\rtf'):
            raise ValueError('不是有效RTF文件')
        if re.search(rb'\\(?:object|objdata|field|filetbl)\b', data, re.I):
            raise ValueError('RTF含对象或外链域，请导出DOCX或PDF')
        return
    from xlrd.compdoc import CompDoc
    if not data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        raise ValueError('旧版Office格式与后缀不匹配')
    compound = CompDoc(data)
    names = {entry.name.lower() for entry in compound.dirlist}
    expected = {'.doc': {'worddocument'}, '.ppt': {'powerpoint document'}, '.xls': {'workbook', 'book'}}
    if not names.intersection(expected[extension]):
        raise ValueError('旧版Office格式与后缀不匹配')
    if any('vba' in name or name in {'macros', 'encryptedpackage'} for name in names):
        raise ValueError('不支持含宏或加密的学习文章')


def _converted(extension, data):
    from office_conversion import convert_office, OfficePreviewError
    from .documents import _pdf_segments
    _legacy(extension, data)
    try:
        with tempfile.TemporaryDirectory(prefix='tactics-office-') as folder:
            source = Path(folder) / ('source' + extension)
            source.write_bytes(data)
            return _pdf_segments(convert_office(source).read_bytes())
    except OfficePreviewError as exc:
        raise ValueError(str(exc)) from exc


def _shape_text(shape):
    if hasattr(shape, 'shapes'):
        return '\n'.join(_shape_text(child) for child in shape.shapes)
    if shape.has_table:
        return '\n'.join(' | '.join(cell.text for cell in row.cells) for row in shape.table.rows)
    return shape.text_frame.text if shape.has_text_frame else ''


def _presentation(data):
    from pptx import Presentation
    with _archive(data, 'ppt/presentation.xml'):
        pass
    presentation = Presentation(BytesIO(data))
    if len(presentation.slides) > 300:
        raise ValueError('幻灯片超过300页，请拆分')
    result = ()
    for index, slide in enumerate(presentation.slides, 1):
        texts = tuple(_shape_text(shape) for shape in slide.shapes)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            texts = (*texts, '讲者备注：' + slide.notes_slide.notes_text_frame.text)
        text = '\n'.join(part for part in texts if part.strip())
        if not text.strip():
            raise ValueError(f'幻灯片{index}无可读文字，图片语义暂不支持')
        result = _append(result, f'slide:{index}', text)
    return list(result)


def _append(result, anchor, text):
    if len(text) + sum(len(item['text']) for item in result) > MAX_TEXT:
        raise ValueError('文章文字超过12万字符，请拆分；不会截断正文学习')
    return (*result, {'anchor': anchor, 'text': text})


def _value(value, number_format=''):
    if value is None:
        return ''
    if isinstance(value, (int, float)) and not isinstance(value, bool) and re.fullmatch('0+', number_format or ''):
        if value == int(value):
            return str(int(value)).zfill(len(number_format))
    return str(value)


def _xlsx(data):
    from openpyxl import load_workbook
    with _archive(data, 'xl/workbook.xml'):
        pass
    book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    result, count = (), 0
    try:
        for sheet in book.worksheets:
            if (sheet.max_row or 0) * (sheet.max_column or 0) > MAX_CELLS:
                raise ValueError('工作表范围超过10万个单元格，请拆分或清理空白范围')
            for index, row in enumerate(sheet.iter_rows(), 1):
                count += len(row)
                if count > MAX_CELLS:
                    raise ValueError('工作簿超过10万个单元格，请拆分')
                values = tuple(('公式（未重算）：' + str(c.value)) if c.data_type == 'f' else _value(c.value, c.number_format) for c in row)
                if any(values):
                    result = _append(result, f'sheet:{sheet.title}:row:{index}', ' | '.join(values))
        return list(result)
    finally:
        book.close()


def _xls(data):
    import xlrd
    _legacy('.xls', data)
    book = xlrd.open_workbook(file_contents=data, on_demand=True, formatting_info=True)
    result, count = (), 0
    try:
        for sheet in book.sheets():
            count += sheet.nrows * sheet.ncols
            if count > MAX_CELLS:
                raise ValueError('工作簿超过10万个单元格，请拆分')
            for index in range(sheet.nrows):
                values = tuple(_xls_value(book, cell) for cell in sheet.row(index))
                if any(values):
                    result = _append(result, f'sheet:{sheet.name}:row:{index + 1}', ' | '.join(values))
        return [{'anchor': 'workbook:notice', 'text': '旧版XLS读取保存时的值，公式未重算；请确认文件已在Office中计算并保存。'}, *result] if result else []
    finally:
        book.release_resources()


def _xls_value(book, cell):
    import xlrd
    if cell.ctype == xlrd.XL_CELL_DATE:
        return xlrd.xldate_as_datetime(cell.value, book.datemode).isoformat()
    format_key = book.xf_list[cell.xf_index].format_key
    number_format = book.format_map[format_key].format_str
    return _value(cell.value, number_format)


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _odf(extension, data):
    with _archive(data, 'content.xml') as archive:
        mime = archive.read('mimetype').decode('ascii').strip()
        if mime != 'application/vnd.oasis.opendocument.' + ODF_TYPES[extension]:
            raise ValueError('开放文档格式与后缀不匹配')
        root = XML.fromstring(archive.read('content.xml'))
        for element in root.iter():
            if _local(element.tag) in {'script', 'event-listener', 'object', 'object-ole'}:
                raise ValueError('开放文档含脚本或嵌入对象，请导出文字版')
            for key, value in element.attrib.items():
                if _local(key) == 'href' and _local(element.tag) != 'a' and (':' in value or value.startswith('/')):
                    raise ValueError('开放文档包含外部资源')
        if extension == '.ods':
            return _ods(root)
        tags = {'page'} if extension == '.odp' else {'p', 'h'}
        nodes = tuple(e for e in root.iter() if _local(e.tag) in tags)
        return [{'anchor': f'{"slide" if extension == ".odp" else "paragraph"}:{index}', 'text': ''.join(node.itertext()).strip()} for index, node in enumerate(nodes, 1) if ''.join(node.itertext()).strip()]


def _ods(root):
    table_ns = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
    result = ()
    for sheet in root.iter(table_ns + 'table'):
        name = sheet.get(table_ns + 'name', 'Sheet')
        row_number = 1
        for row in sheet.iter(table_ns + 'table-row'):
            repeat = int(row.get(table_ns + 'number-rows-repeated', '1'))
            if repeat < 1:
                raise ValueError('工作表重复行数量不合法')
            values = tuple(_odf_cell(cell, table_ns) for cell in row if _local(cell.tag) in {'table-cell', 'covered-table-cell'})
            text = ' | '.join(values)
            if text.strip(' |'):
                if repeat > 10000 or row_number + repeat > MAX_CELLS:
                    raise ValueError('工作表重复行过多，请拆分')
                for index in range(repeat):
                    result = _append(result, f'sheet:{name}:row:{row_number+index}', text)
            row_number += repeat
    return list(result)


def _odf_cell(cell, ns):
    repeats = int(cell.get(ns + 'number-columns-repeated', '1'))
    text = ''.join(cell.itertext()).strip()
    formula = cell.get(ns + 'formula')
    if formula:
        text = f'{text} [公式（未重算）：{formula}]'
    if repeats < 1 or repeats > MAX_CELLS:
        raise ValueError('工作表重复列过多，请拆分')
    if not text and repeats > 1000:
        return f'[空白列×{repeats}]'
    if len(text) * repeats > MAX_TEXT:
        raise ValueError('工作表文字过多，请拆分')
    return ' | '.join((text,) * repeats)


def extract_office(extension, data):
    """Return stable source anchors. Caller enforces upload and total text limits."""
    if extension not in EXTENSIONS:
        raise ValueError('不支持该Office格式')
    try:
        if extension in {'.doc', '.rtf', '.ppt'}:
            return _converted(extension, data)
        readers = {'.pptx': _presentation, '.xlsx': _xlsx, '.xls': _xls}
        return readers[extension](data) if extension in readers else _odf(extension, data)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Office文件损坏、加密或格式不匹配，请重新导出') from exc
