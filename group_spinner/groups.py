"""Split logic and size validation. No Telegram or database code."""

import math
import random
import re

from group_spinner.i18n import t

SIZE_MISSING = t("en", "size_missing")


def parse_size(text: str) -> int | None:
    """Return the group size, or None if the text is not one whole number."""
    text = text.strip()
    return int(text) if re.fullmatch(r"[+-]?\d{1,9}", text) else None


def check_size(size: int | None, count: int, lang: str = "en") -> str | None:
    """Return the reason why count students can't be split, or None if they can."""
    if size is None:
        return t(lang, "size_missing")
    if size < 2:
        return t(lang, "size_min")
    if count < 3:
        return t(lang, "not_enough", count=count)
    if size >= count:
        return t(lang, "impossible_size", count=count, size=size, max=count - 1)
    return None


def make_groups(students: list, size: int) -> list[list]:
    """Split students at random into even groups of at most size students."""
    shuffled = list(students)
    random.shuffle(shuffled)
    group_count = math.ceil(len(shuffled) / size)
    # Dealing one student at a time keeps group sizes within 1 of each other.
    return [shuffled[start::group_count] for start in range(group_count)]
