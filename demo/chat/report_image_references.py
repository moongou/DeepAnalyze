"""Recognize authored Markdown images before adding missing report charts."""
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt


def _image_targets(markdown):
    targets = ()
    for token in MarkdownIt('commonmark').parse(markdown):
        if token.type != 'inline':
            continue
        images = tuple(child.attrGet('src') for child in token.children or ()
                       if child.type == 'image' and child.attrGet('src'))
        # Existing PDF/Word parsers also accept standalone paths with raw spaces.
        fallback = tuple(match.group(1).strip().strip('<>')
                         for line in token.content.splitlines()
                         if (match := re.fullmatch(r'\s*!\[[^\]]*\]\((.+)\)\s*', line)))
        targets = (*targets, *images, *fallback)
    return targets


def _same_image(reference, image_name, generated_dir):
    parsed = urlsplit(reference)
    local_hosts = ('localhost', '127.0.0.1', '::1')
    if parsed.netloc and parsed.hostname not in local_hosts:
        return False
    path = Path(unquote(parsed.path))
    if generated_dir is None:
        return path.name == Path(image_name).name
    root = Path(generated_dir).resolve()
    expected = (root / image_name).resolve()
    if str(path).startswith('/workspace-files/'):
        public_path = Path(*root.parts[-3:]) / image_name
        return path.as_posix()[len('/workspace-files/'):] == public_path.as_posix()
    if parsed.scheme in ('http', 'https'):
        return path.is_absolute() and path.resolve() == expected
    if parsed.scheme not in ('', 'file'):
        return False
    if path.is_absolute():
        return path.resolve() == expected
    candidates = (root / path, root.parent / path)
    existing = tuple(candidate.resolve() for candidate in candidates if candidate.is_file())
    return expected in existing if existing else path.as_posix() == Path(image_name).as_posix()


def referenced_images(markdown, image_names, generated_dir=None):
    """Compare real destinations, excluding ordinary links and fenced examples.

    Without a workspace context, filenames are the available identity. With a
    generated directory, different existing paths sharing a filename stay distinct.
    No image content is fetched or Markdown text changed.
    """
    targets = _image_targets(markdown)
    return {str(name).strip().lower() for name in image_names
            if any(_same_image(target, str(name).strip(), generated_dir) for target in targets)}
