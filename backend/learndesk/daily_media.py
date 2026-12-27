"""每日文章配图只来自当前归档正文，不能用接口浏览目录或请求外部图片。"""
from io import BytesIO
from pathlib import Path
import re
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG
from urllib.parse import unquote, urlencode

from PIL import Image

from . import daily_archive as archive

MAX_BYTES = 8 * 1024 * 1024
FORMATS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}
EMBED = re.compile(r'!\[[^\]\n]*\]\(([^()\n]+)\)')
FILENAME = re.compile(r'配图/([^./\\\s<>:"|?*%()\x00-\x1f][^/\\<>:"|?*%()\x00-\x1f]{0,190}\.(?:png|jpe?g|webp))', re.I)
DEVICE = re.compile(r'(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *\.', re.I)


def _names(doc):
    text = archive.article_markup(doc['body'])
    for value in EMBED.findall(text):
        try:
            name = unquote(value, errors='strict')
        except UnicodeDecodeError:
            continue
        match = FILENAME.fullmatch(name)
        if match and not DEVICE.match(match[1]):
            yield name


def _path(source, name):
    path = archive.local_file(Path(source) / '文章' / name)
    info = path.stat(follow_symlinks=False)
    if (not S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= MAX_BYTES
            or getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('配图不符合本机文件要求。')
    return path


def _check_image(stream, fmt, decode):
    try:
        with Image.open(stream, formats=[fmt]) as image:
            if (image.format != fmt or image.width * image.height > 16_000_000
                    or getattr(image, 'is_animated', False)):
                raise ValueError('仅支持大小合适的静态配图。')
            if decode:
                image.load()
    except (Image.DecompressionBombError, SyntaxError, EOFError) as error:
        raise ValueError('配图无法读取。') from error


def images(source, doc):
    result = {}
    for name in dict.fromkeys(_names(doc)):
        try:
            path = _path(source, name)
            with path.open('rb') as stream:
                _check_image(stream, FORMATS[path.suffix.lower()], False)
        except (ValueError, OSError):
            continue
        query = urlencode(dict(issue=doc['issue'], channel=doc['channel'], name=name))
        result[name] = f"/api/daily/{doc['date']}/image?{query}"
    return result


def read_image(source, doc, channel, name):
    if channel != doc['channel'] or name not in _names(doc):
        raise ValueError('正文未引用该配图。')
    path = _path(source, name)
    fmt = FORMATS[path.suffix.lower()]
    with path.open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('配图过大。')
    _check_image(BytesIO(data), fmt, True)
    return data, 'image/' + fmt.lower()
