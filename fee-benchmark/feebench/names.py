"""Name normalization for unit bases, fee types, groups, and alternate names."""
from __future__ import annotations

import re
import string


class NameNorm:
    """Uniqueness keys. Alternate-name matching ignores case, punctuation, and extra spaces."""

    _PUNCT = str.maketrans("", "", string.punctuation)

    @staticmethod
    def display(value: str | None) -> str:
        return " ".join((value or "").split())

    @staticmethod
    def casefold_trim(value: str | None) -> str:
        return NameNorm.display(value).casefold()

    @staticmethod
    def alias_key(value: str | None) -> str:
        text = (value or "").translate(NameNorm._PUNCT)
        text = re.sub(r"\s+", " ", text).strip()
        return text.casefold()
