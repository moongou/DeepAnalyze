"""Deterministic, lossless slide planning from report Markdown; no model calls."""
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re
import unicodedata

from markdown_it import MarkdownIt

BODY_LIMIT = 520
LINE_LIMIT = 10
TITLE_LIMIT = 50


def _chunks(text, limit=BODY_LIMIT):
    """Bound both text density and explicit line count without dropping characters."""
    while text:
        end = min(len(text), limit)
        rows, width = 1.0, 0.0
        for index, char in enumerate(text[:end]):
            if char == '\n':
                rows, width = rows + 1.5, 0.0
            else:
                width += 1 if unicodedata.east_asian_width(char) in ('W','F') else .6
                if width > 44:
                    rows, width = rows + 1, width - 44
            if rows > LINE_LIMIT:
                end = max(1,index)
                break
        if end < len(text):
            boundaries = tuple(m.end() for m in re.finditer(r'[。；！？\n]', text[:end]))
            if boundaries and boundaries[-1] > end // 2:
                end = boundaries[-1]
        yield text[:end]
        text = text[end:]


def _text_pages(title, body):
    return tuple({'kind': 'text', 'title': title[:TITLE_LIMIT], 'body': chunk,
                  'notes': title + '\n\n' + chunk, 'continuation': index}
                 for index, chunk in enumerate(_chunks(body)) if chunk.strip())


def _asset(reference, output_path):
    """Resolve explicit local references only; never fetch remote resources."""
    if urlsplit(reference).scheme not in ('', 'file'):
        raise ValueError('PPTX 图表必须使用已保存的本地文件，不支持联网图片。')
    raw = unquote(urlsplit(reference).path) if reference.startswith('file:') else unquote(reference)
    path = Path(raw)
    output_dir = Path(output_path).resolve().parent
    roots = (output_dir, output_dir.parent) if output_dir.name == 'generated' else (output_dir, output_dir/'generated')
    candidates = (path,) if path.is_absolute() else tuple(root/path for root in roots)
    # Only remove duplicated leading generated components, never guess basenames.
    normalized = path
    while not normalized.is_absolute() and normalized.parts[:1] == ('generated',):
        normalized = Path(*normalized.parts[1:])
        candidates = (*candidates, output_dir/normalized)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    raise FileNotFoundError(f'PPTX 图表未找到：{reference}')


def _inline_text(token):
    text, link = '', ''
    for child in token.children or ():
        if child.type in ('text', 'code_inline', 'html_inline'):
            text += child.content
        elif child.type in ('softbreak', 'hardbreak'):
            text += '\n'
        elif child.type == 'link_open':
            link = child.attrGet('href') or ''
        elif child.type == 'link_close' and link:
            text += f'（{link}）'
            link = ''
    return text


def _table_pages(tokens, title):
    rows, row = (), ()
    for token in tokens:
        if token.type == 'tr_open':
            row = ()
        elif token.type == 'inline':
            row = (*row, _inline_text(token))
        elif token.type == 'tr_close':
            rows = (*rows, row)
    if not rows:
        return ()
    headers, data = rows[0], rows[1:]
    if len(headers) <= 5 and all(len(cell) <= 36 for row in rows for cell in row):
        return tuple({'kind':'table', 'title':title[:TITLE_LIMIT], 'headers':headers,
                      'rows':data[i:i+6], 'continuation': i//6,
                      'notes':title+'\n'+'\n'.join(' | '.join(r) for r in (headers,*data[i:i+6]))}
                     for i in range(0, max(1,len(data)), 6))
    # Wide/verbose tables become labelled records; values and empty cells stay aligned.
    return tuple(page for index, row in enumerate(data) for page in _text_pages(
        title, f'记录 {index+1}\n'+'\n'.join(f'{header}：{row[i] if i < len(row) else ""}'
                                            for i,header in enumerate(headers))))


def plan_deck(markdown, output_path, title):
    """Preserve source order, claims and limitations. Paginate instead of summarize."""
    tokens = MarkdownIt('commonmark').enable('table').parse(markdown or '')
    pages = ({'kind':'cover', 'title':title, 'body':'专项分析 · 证据与研判', 'notes':title},)
    heading, pending, index = title, '', 0
    while index < len(tokens):
        token = tokens[index]
        if token.type in ('heading_open','table_open'):
            pages = (*pages, *_text_pages(heading, pending))
            pending = ''
        if token.type == 'heading_open':
            heading = _inline_text(tokens[index+1])
            if len(heading) > TITLE_LIMIT:
                pending = heading + '\n'
            index += 3
            continue
        if token.type == 'table_open':
            end = next(j for j in range(index+1,len(tokens)) if tokens[j].type=='table_close')
            pages = (*pages, *_table_pages(tokens[index:end+1], heading))
            index = end+1
            continue
        if token.type == 'inline':
            text = _inline_text(token)
            if text.strip():
                pending += ('\n\n' if pending else '') + text
            images = tuple(child for child in token.children or () if child.type=='image')
            if images:
                pending = pending.rstrip('\n')
                last_line = pending.split('\n')[-1]
                figure_caption = last_line if re.match(r'^图\s*[\d一二三四五六七八九十]+[：:、.\s]', last_line) else ''
                if figure_caption:
                    pending = pending[:-len(figure_caption)].rstrip('\n')
                context = pending if len(pending) <= 120 else ''
                pages = (*pages, *_text_pages(heading, pending if not context else ''))
                pending = ''
                pages = (*pages, *({'kind':'image', 'title':heading[:TITLE_LIMIT],
                                    'image':_asset(img.attrGet('src'),output_path),
                                    'body':context if image_index == 0 else '',
                                    'caption':(figure_caption or img.content)[:90],
                                    'notes':heading+'\n'+context+'\n'+figure_caption+'\n'+img.content}
                                   for image_index,img in enumerate(images)))
                pages = (*pages, *(page for img in images if len(img.content)>90
                                   for page in _text_pages(heading,img.content)))
                if len(figure_caption) > 90:
                    pages = (*pages, *_text_pages(heading, figure_caption))
        elif token.type in ('fence','code_block','html_block'):
            pending += ('\n\n' if pending else '') + token.content
        index += 1
    return (*pages, *_text_pages(heading, pending))
