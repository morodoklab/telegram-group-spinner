"""Split logic and size validation. No Telegram or database code."""

import math
import random
import re

SIZE_MISSING = "Please add a group size, for example /spin 5."


def parse_size(text: str) -> int | None:
    """Return the group size, or None if the text is not one whole number."""
    text = text.strip()
    return int(text) if re.fullmatch(r"[+-]?\d{1,9}", text) else None


def check_size(size: int | None, count: int) -> str | None:
    """Return the reason why count students can't be split, or None if they can."""
    if size is None:
        return SIZE_MISSING
    if size < 2:
        return "Group size must be at least 2."
    if count < 3:
        return (
            f"Only {count} taking part so far. "
            "At least 3 students are needed to make groups."
        )
    if size >= count:
        return (
            f"Not possible: only {count} students are taking part, so I can't make "
            f"groups of {size}. Try a size from 2 to {count - 1}."
        )
    return None


def make_groups(students: list, size: int) -> list[list]:
    """Split students at random into even groups of at most size students."""
    shuffled = list(students)
    random.shuffle(shuffled)
    group_count = math.ceil(len(shuffled) / size)
    # Dealing one student at a time keeps group sizes within 1 of each other.
    return [shuffled[start::group_count] for start in range(group_count)]
