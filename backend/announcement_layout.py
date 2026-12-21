"""Wrap and paginate announcement text while retaining the FreeShow styles."""

import re
import unicodedata

try:
    from PIL import ImageFont
except ImportError:
    ImageFont = None


FONT_SIZE = 105
BODY_WIDTH = 1820
BODY_HEIGHT = 733.21
# Reserve room for Trebuchet MS / substitute-font differences and the
# renderer's default line spacing. Keep the existing 105 px text size.
TEXT_WIDTH = BODY_WIDTH * .92
ROWS_PER_SLIDE = int(BODY_HEIGHT / (FONT_SIZE * 1.25))


def text_measure():
    if ImageFont is not None:
        for font_name in ('trebuc.ttf', 'Trebuchet MS.ttf', 'DejaVuSans.ttf', 'LiberationSans-Regular.ttf'):
            try:
                font = ImageFont.truetype(font_name, FONT_SIZE)
                return font.getlength
            except OSError:
                continue

    def estimate(text):
        return FONT_SIZE * sum(
            0 if unicodedata.combining(char) else
            1.0 if unicodedata.east_asian_width(char) in ('W', 'F') or char in 'MW@%' else
            .35 if char in ' ilI.,:;!|\'' else .68
            for char in text
        )

    return estimate


def _styled_slice(line, start, end):
    parts = []
    offset = 0
    for part in line['text']:
        next_offset = offset + len(part['value'])
        if offset < end and start < next_offset:
            value = part['value'][max(start - offset, 0):min(end - offset, next_offset - offset)]
            parts.append({**part, 'value': value})
        offset = next_offset
    return {**line, 'text': parts}


def wrap_line(line, measure):
    text = ''.join(part['value'] for part in line['text'])
    if measure(text) <= TEXT_WIDTH:
        return [line]

    wrapped = []
    start = end = 0
    for token in re.finditer(r'\S+\s*|\s+', text):
        limit = token.end()
        if end > start and measure(text[start:limit]) > TEXT_WIDTH:
            wrapped.append(_styled_slice(line, start, end))
            start = end
        # A single unusually long word may exceed the text box on its own.
        while measure(text[start:limit]) > TEXT_WIDTH:
            cut = start + 1
            while cut < limit and measure(text[start:cut + 1]) <= TEXT_WIDTH:
                cut += 1
            wrapped.append(_styled_slice(line, start, cut))
            start = cut
        end = limit
    if start < end:
        wrapped.append(_styled_slice(line, start, end))
    return wrapped


def paginate_lines(lines):
    measure = text_measure()
    pages = []
    page = []
    for line in lines:
        wrapped = wrap_line(line, measure)
        # Keep a service announcement together when it fits on a slide.
        if page and len(page) + len(wrapped) > ROWS_PER_SLIDE:
            pages.append(page)
            page = []
        while len(wrapped) > ROWS_PER_SLIDE:
            pages.append(wrapped[:ROWS_PER_SLIDE])
            wrapped = wrapped[ROWS_PER_SLIDE:]
        page.extend(wrapped)
    if page or not pages:
        pages.append(page)
    return pages
