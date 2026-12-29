"""Class join message and student lookup helpers."""

import logging
from html import escape

from telegram import InlineKeyboardMarkup
from telegram.error import TelegramError

from group_spinner import db
from group_spinner.i18n import t
from group_spinner.ui import button

log = logging.getLogger("group_spinner")

NO_CLASS = t("en", "no_class")


def join_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[button(t(lang, "join_button"), "join")]])


async def join_text(context, chat_id: int, lang: str = "en") -> str:
    """Return the Join class message with the current count."""
    joined = t(
        lang, "joined_count", count=len(db.active_students(context.bot_data["db"], chat_id))
    )
    try:
        members = await context.bot.get_chat_member_count(chat_id) - 1  # Not this bot.
        joined += t(lang, "joined_with_members", members=members)
    except TelegramError as error:
        log.warning("Could not count group members: %s", error)
    return t(lang, "join_text", joined=joined)


def student_line(student) -> str:
    return f"{student['student_no']}. {escape(student['name'])}"


def find_students(conn, chat_id: int, args: list[str]) -> tuple[list, list[str]]:
    """Find active students by number. Also return the numbers that were not found."""
    by_number = {str(s["student_no"]): s for s in db.active_students(conn, chat_id)}
    numbers = list(dict.fromkeys(" ".join(args).replace(",", " ").split()))
    found = [by_number[number] for number in numbers if number in by_number]
    return found, [number for number in numbers if number not in by_number]


def change_report(sections: list[tuple[str, list]], missing: list[str], lang: str = "en") -> str:
    """Describe which students changed and which numbers were not found."""
    blocks = [
        f"<b>{title}</b>\n" + "\n".join(student_line(student) for student in students)
        for title, students in sections
        if students
    ]
    if missing:
        blocks.append(t(lang, "not_found", numbers=escape(", ".join(missing)[:500])))
    return "\n\n".join(blocks)
