"""Replace bounded completion sections with the server's evidence-backed table."""
from __future__ import annotations

import re
from typing import NamedTuple, Optional, Tuple


_NUMBER = r'(?:[一二三四五六七八九十百零〇两]{1,12}|[0-9]{1,3})'
_NUMBER_PREFIX = re.compile(r'^[ \t]{0,3}(?P<number>' + _NUMBER + r')[、．.]')
_PLAIN_HEADING = re.compile(
    r'^[ \t]{0,3}' + _NUMBER + r'[、．.][ \t]*(?P<title>[^0-9 \t][^\n]{0,119})$'
)
_COVERAGE_TITLE = re.compile(
    r'^(?:' + _NUMBER + r'[、．.][ \t]*)?'
    r'(?:任务完成情况|任务验收情况|Task[ \t]+(?:completion|acceptance))'
    r'(?:[ \t]*[（(][^（）()\n]{1,40}[）)])?[ \t]*[：:]?$', re.I
)


class _Section(NamedTuple):
    start: int
    end: int
    level: int
    title: str
    number: Optional[Tuple[str, int]]
    plain: bool


def _numbering(line):
    match = _NUMBER_PREFIX.match(line)
    if not match:
        return None
    number = match.group('number')
    if number.isdecimal():
        return 'arabic', int(number)
    digits = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3,
              '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
    total, current = 0, 0
    for char in number:
        if char in ('十', '百'):
            total += (current or 1) * (10 if char == '十' else 100)
            current = 0
        else:
            current = digits[char]
    return 'chinese', total + current


def _section_title(line):
    markdown = re.fullmatch(r'[ \t]{0,3}(#{1,6})[ \t]+(.+)', line)
    if markdown:
        title = re.sub(r'[ \t]+#+[ \t]*$', '', markdown.group(2)).strip()
        return len(markdown.group(1)), title, _numbering(title), False
    numbered = _PLAIN_HEADING.fullmatch(line.rstrip())
    return (2, numbered.group('title').strip(), _numbering(line), True) if numbered else None


def _sections(report):
    result, fence = (), None
    for match in re.finditer(r'[^\n]*(?:\n|$)', report):
        line = match.group().rstrip('\r\n')
        marker = re.match(r'^[ \t]{0,3}(`{3,}|~{3,})', line)
        if fence:
            if re.fullmatch(r'[ \t]{0,3}' + re.escape(fence[0])
                            + '{' + str(fence[1]) + r',}[ \t]*', line):
                fence = None
            continue
        if marker:
            fence = (marker.group(1)[0], len(marker.group(1)))
            continue
        section = _section_title(line)
        if section:
            result = (*result, _Section(match.start(), match.end(), *section))
    return result


def _ends_section(section, following):
    if not section.plain:
        return not following.plain and following.level <= section.level
    if following.level != section.level or not following.plain:
        return following.level <= section.level
    return (following.number[0] == section.number[0]
            and following.number[1] > section.number[1])


def replace_task_coverage(report, coverage):
    """Remove model completion chapters and append one authoritative table at the end."""
    sections = _sections(report)
    result, position = '', 0
    for index, section in enumerate(sections):
        if section.start < position or not _COVERAGE_TITLE.fullmatch(section.title):
            continue
        following = next((item for item in sections[index + 1:] if _ends_section(section, item)), None)
        result += report[position:section.start]
        position = following.start if following else len(report)
    return (result + report[position:]).rstrip() + '\n\n' + coverage + '\n'
