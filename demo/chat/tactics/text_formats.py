"""Offline text/web extraction. HTML is data, never a browser or network request."""
import codecs
import csv
from io import StringIO
import re


def decode_text(data, declared=None):
    for bom, encoding in ((codecs.BOM_UTF32_LE, 'utf-32'), (codecs.BOM_UTF32_BE, 'utf-32'),
                          (codecs.BOM_UTF8, 'utf-8-sig'), (codecs.BOM_UTF16_LE, 'utf-16'),
                          (codecs.BOM_UTF16_BE, 'utf-16')):
        if data.startswith(bom):
            return _valid(data.decode(encoding))
    if declared:
        if declared not in ('utf-8','utf8','gb18030','gbk','gb2312','big5','big5hkscs',
                            'windows-1252','iso-8859-1','ascii'):
            raise ValueError('此HTML声明的编码暂不支持，请另存为UTF-8。')
        return _valid(data.decode(declared))
    for encoding in ('utf-8', 'gb18030'):
        try:
            return _valid(data.decode(encoding))
        except UnicodeError:
            continue
    raise ValueError('文本编码无法可靠识别，请另存为UTF-8后上传。')


def _valid(text):
    if any(ord(char)<32 and char not in '\t\n\r\f' for char in text):
        raise ValueError('文件含二进制或控制字符，不是可读取的纯文本。')
    return text


def extract_text(extension, data):
    declared = None
    if extension in ('.html', '.htm', '.xhtml'):
        match = re.search(br'<meta\b[^>]*charset\s*=\s*[\x22\x27]?\s*([a-zA-Z0-9_-]+)',data[:8192],re.I)
        declared = match[1].decode('ascii').lower() if match else None
    text = decode_text(data,declared)
    if extension in ('.html', '.htm', '.xhtml'):
        return _html(text)
    if extension in ('.csv', '.tsv'):
        rows = csv.reader(StringIO(text), delimiter='\t' if extension=='.tsv' else ',')
        return [{'anchor':f'row:{index}', 'text':' | '.join(row)}
                for index,row in enumerate(rows,1) if any(value.strip() for value in row)]
    return [{'anchor':f'line:{index}', 'text':line.rstrip()}
            for index,line in enumerate(text.splitlines(),1) if line.strip()]


def _html(text):
    from bs4 import BeautifulSoup, Comment
    soup = BeautifulSoup(text, 'html.parser')
    for element in soup(['script', 'style', 'template', 'noscript', 'iframe', 'object', 'embed', 'head']):
        element.decompose()
    for comment in soup.find_all(string=lambda value:isinstance(value,Comment)):
        comment.extract()
    for hidden in soup.select('[hidden], [aria-hidden="true"]'):
        hidden.decompose()
    for element in soup.find_all(style=True):
        if element.attrs is None:
            continue
        if re.search(r'(?:display\s*:\s*none|visibility\s*:\s*hidden)',element.get('style',''),re.I):
            element.decompose()
    # Keep table cells separated without executing CSS/JS or fetching linked files.
    for element in soup.find_all(['td','th']):
        element.append(' | ')
    lines = soup.get_text(separator='\n').splitlines()
    return [{'anchor':f'block:{index}', 'text':line.strip()}
            for index,line in enumerate(lines,1) if line.strip()]
