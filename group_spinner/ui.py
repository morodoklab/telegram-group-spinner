"""Telegram message helpers: sending, editing, splitting, and buttons."""

import logging

from telegram import InlineKeyboardButton, Update
from telegram.error import TelegramError

log = logging.getLogger("group_spinner")

MESSAGE_LIMIT = 4096
POPUP_LIMIT = 200


def _length(value: str) -> int:
    """Count characters the way Telegram does: UTF-16 code units."""
    return len(value.encode("utf-16-le")) // 2


def _split_long_line(line: str, limit: int) -> list[str]:
    """Cut a line into parts that each fit the limit, never splitting a character."""
    chunks, current, size = [], [], 0
    for character in line:
        width = 2 if ord(character) > 0xFFFF else 1
        if current and size + width > limit:
            chunks.append("".join(current))
            current, size = [], 0
        current.append(character)
        size += width
    chunks.append("".join(current))
    return chunks


def split_text(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split text at line breaks so that each part fits in one Telegram message.

    Lines longer than the limit are cut into smaller parts. HTML tags must not
    span lines.
    """
    parts, current = [], ""
    for line in text.split("\n"):
        pieces = _split_long_line(line, limit) if _length(line) > limit else [line]
        for piece in pieces:
            joined = f"{current}\n{piece}" if current else piece
            if current and _length(joined) > limit:
                parts.append(current)
                current = piece
            else:
                current = joined
    parts.append(current)
    return parts


def thread_of(message) -> int | None:
    """Return the forum topic a message is in, so replies stay in that topic."""
    if getattr(message, "is_topic_message", False):
        return message.message_thread_id
    return None


async def reply(update: Update, context, text: str, markup=None) -> None:
    """Send HTML text to the chat, with any buttons on the last message."""
    parts = split_text(text)
    for number, part in enumerate(parts, start=1):
        await context.bot.send_message(
            update.effective_chat.id,
            part,
            parse_mode="HTML",
            message_thread_id=thread_of(update.effective_message),
            reply_markup=markup if number == len(parts) else None,
        )


async def answer(query, text: str, alert: bool = False) -> None:
    """Answer a button tap. An expired tap must not undo work already saved."""
    try:
        await query.answer(text[:POPUP_LIMIT], show_alert=alert)
    except TelegramError as error:
        log.warning("Could not answer a button tap: %s", error)


async def edit(bot, chat_id: int, message_id: int, text: str, markup=None) -> bool:
    """Edit a message. Log a failure and return False instead of raising."""
    try:
        await bot.edit_message_text(
            text, chat_id, message_id, parse_mode="HTML", reply_markup=markup
        )
    except TelegramError as error:
        if "message is not modified" in str(error).lower():
            return True
        log.warning("Could not edit a message: %s", error)
        return False
    return True


def button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)
