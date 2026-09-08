"""Local source extraction with bounded archives and stable page/paragraph anchors."""
from pathlib import Path
from io import BytesIO
import hashlib
import json
import os
import tempfile
import zipfile

from .store import identifier, now
from .formats import EXTENSIONS, TEXT_FORMATS, OFFICE_FORMATS

MAX_SOURCE_BYTES = 25 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024
MAX_TEXT_CHARS = 120000
MAX_PAGES = 300


def validate_filename(filename):
    if not isinstance(filename,str) or not filename or len(filename)>240:
        raise ValueError('文件名不合法')
    if Path(filename).name!=filename or '/' in filename or '\\' in filename or any(ord(c)<32 for c in filename):
        raise ValueError('文件名不能包含目录或控制字符')
    if Path(filename).suffix.lower() not in EXTENSIONS:
        raise ValueError('不支持此学习资料格式，请选择PDF、文字/表格/演示文档、OFD、HTML或纯文本。')


def validate_docx(data):
    from defusedxml import ElementTree
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos)>2000 or sum(i.file_size for i in infos)>MAX_EXPANDED_BYTES:
                raise ValueError('Word文件展开后过大')
            if 'word/document.xml' not in archive.namelist():
                raise ValueError('不是有效的DOCX文件')
            for item in infos:
                if item.flag_bits & 1 or 'vbaproject' in item.filename.lower():
                    raise ValueError('不支持加密或含宏的学习文章')
                if item.filename.endswith('.rels'):
                    root = ElementTree.fromstring(archive.read(item))
                    if any(rel.attrib.get('TargetMode')=='External' and not rel.attrib.get('Type','').endswith('/hyperlink') for rel in root):
                        raise ValueError('文章包含外部资源，请嵌入资源后重新上传')
    except (zipfile.BadZipFile,KeyError) as exc:
        raise ValueError('Word文件已损坏或格式不匹配') from exc


def _docx_segments(data):
    from docx import Document
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    validate_docx(data)
    document = Document(BytesIO(data))
    segments = ()
    for number, element in enumerate(document.element.body,1):
        if element.tag.endswith('}p'):
            text = Paragraph(element,document).text.strip()
        elif element.tag.endswith('}tbl'):
            text = '\n'.join(' | '.join(cell.text for cell in row.cells) for row in Table(element,document).rows)
        else:
            continue
        if text.strip():
            segments = (*segments, {'anchor':f'paragraph:{number}','text':text})
    return list(segments)


def _pdf_segments(data):
    import pypdfium2 as pdfium
    segments = ()
    try:
        pdf = pdfium.PdfDocument(data)
        try:
            if len(pdf)>MAX_PAGES:
                raise ValueError('PDF超过300页，请拆分成相关专题文章')
            for index in range(len(pdf)):
                page = pdf[index]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range().strip()
                finally:
                    textpage.close()
                    page.close()
                segments = (*segments,{'anchor':f'page:{index+1}','text':text})
        finally:
            pdf.close()
    except pdfium.PdfiumError as exc:
        raise ValueError('PDF无法读取，请检查加密或文件完整性') from exc
    empty = [s['anchor'] for s in segments if not s['text']]
    if empty:
        raise ValueError('PDF存在无可提取文字的页面（'+', '.join(empty[:8])+'）；请先提供文字版，当前不启用联网OCR')
    return list(segments)


def extract_segments(filename,data):
    validate_filename(filename)
    if not data or len(data)>MAX_SOURCE_BYTES:
        raise ValueError('每篇文章须为非空文件且不超过25MB')
    try:
        segments = _extract(Path(filename).suffix.lower(),data)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('无法读取文章，请检查文件格式与完整性') from exc
    size = sum(len(s['text']) for s in segments)
    if size==0:
        raise ValueError('文章没有可读取的文字；请提供文字版文章')
    if size>MAX_TEXT_CHARS:
        raise ValueError('文章文字超过12万字符，请按主题拆分；不会截断正文学习')
    return segments


def _extract(extension,data):
    if extension=='.pdf':
        return _pdf_segments(data)
    if extension=='.docx':
        return _docx_segments(data)
    if extension in TEXT_FORMATS:
        from .text_formats import extract_text
        return extract_text(extension,data)
    if extension in OFFICE_FORMATS:
        from .office_formats import extract_office
        return extract_office(extension,data)
    if extension=='.ofd':
        from .ofd_reader import extract_ofd
        return extract_ofd(data)
    if extension=='.eid':
        from .eid_conversion import convert_eid
        return _pdf_segments(convert_eid(data))
    raise ValueError('此格式没有本地读取器。')


def _write_blob(root,sha,extension,data):
    folder = root/'sources'
    folder.mkdir(parents=True,exist_ok=True)
    target = folder/(sha+extension)
    if target.is_symlink():
        raise ValueError('来源存储路径不合法')
    if target.is_file():
        if hashlib.sha256(target.read_bytes()).hexdigest()!=sha:
            raise ValueError('来源文件校验失败')
        return
    fd, name = tempfile.mkstemp(prefix='.upload-',dir=folder)
    try:
        with os.fdopen(fd,'wb') as handle:
            handle.write(data)
        os.replace(name,target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def prepare_source(filename,data,source_id=None):
    segments = extract_segments(filename,data)
    return {'id':source_id or identifier(),'filename':filename,
            'sha256':hashlib.sha256(data).hexdigest(),'size':len(data),
            'extension':Path(filename).suffix.lower(),'segments':segments,'created_at':now()}


def add_sources(store,files):
    """Validate a whole batch before making any sources visible."""
    prepared = tuple((prepare_source(filename,data),data) for filename,data in files)
    with store.connect() as db:
        for row,data in prepared:
            _write_blob(store.root,row['sha256'],row['extension'],data)
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?)',(row['id'],row['filename'],row['sha256'],row['size'],row['extension'],json.dumps(row['segments'],ensure_ascii=False),row['created_at']))
    return [row for row,_ in prepared]


def add_source(store,filename,data,source_id=None):
    if source_id is not None:
        raise ValueError('来源标识由系统生成')
    return add_sources(store,((filename,data),))[0]
