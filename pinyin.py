"""Create an offline Pinyin line for the simplified Chinese translation."""

import re

from pypinyin import Style, lazy_pinyin


_PUNCTUATION = r"[，。！？、,.!?;；:：）)]"


def pinyin_line(text: str) -> str:
    """Add tone marks and keep punctuation attached to the preceding word."""
    parts = lazy_pinyin(text, style=Style.TONE, tone_sandhi=True)
    line = " ".join(part for part in parts if part.strip())
    return re.sub(rf"\s+({_PUNCTUATION})", r"\1", line)
