"""Class join message and student lookup helpers."""

import logging
from html import escape

from telegram import InlineKeyboardMarkup
from telegram.error import TelegramError

from group_spinner import db
from group_spinner.ui import button

log = logging.getLogger("group_spinner")

NO_CLASS = "Set up the class first with /setupclass."

JOIN_BUTTON = InlineKeyboardMarkup([[button("Join class", "join")]])


async def join_text(context, chat_id: int) -> str:
    """Return the Join class message with the current count."""
    count = f"{len(db.active_students(context.bot_data['db'], chat_id))} joined"
    try:
        members = await context.bot.get_chat_member_count(chat_id) - 1  # Not this bot.
        count += f" · about {members} people in this group"
    except TelegramError as error:
        log.warning("Could not count group members: %s", error)
    return (
        "<b>Join the class</b>\n"
        "Tap the button once. You'll be included in every project.\n\n" + count
    )


def student_line(student) -> str:
    return f"{student['student_no']}. {escape(student['name'])}"


def find_students(conn, chat_id: int, args: list[str]) -> tuple[list, list[str]]:
    """Find active students by number. Also return the numbers that were not found."""
    by_number = {str(s["student_no"]): s for s in db.active_students(conn, chat_id)}
    numbers = list(dict.fromkeys(" ".join(args).replace(",", " ").split()))
    found = [by_number[number] for number in numbers if number in by_number]
    return found, [number for number in numbers if number not in by_number]


def change_report(sections: list[tuple[str, list]], missing: list[str]) -> str:
    """Describe which students changed and which numbers were not found."""
    blocks = [
        f"<b>{title}</b>\n" + "\n".join(student_line(student) for student in students)
        for title, students in sections
        if students
    ]
    if missing:
        blocks.append("Not found: " + escape(", ".join(missing)[:500]))
    return "\n\n".join(blocks)
