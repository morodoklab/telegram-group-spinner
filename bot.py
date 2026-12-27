"""Telegram handlers and startup for Group Spinner."""

import logging
import os
import sys
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.error import InvalidToken, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

log = logging.getLogger("group_spinner")

BASE_DIR = Path(__file__).resolve().parent
MESSAGE_LIMIT = 4096

ADMINS_ONLY = "Only group admins can do this."
ADMIN_CHECK_FAILED = "I couldn't check who the group admins are. Please try again."
HELP = """I split a class into random, even project groups.

Once per class
1. A group admin sends /setupclass.
2. Each student taps Join class once.

For every project
1. An admin sends /newproject Mobile App Design. Everyone in the class is included. \
Anyone not taking part taps Skip this project.
2. An admin sends /spin 5 to make groups of up to 5 students.
3. Spin again makes a new random split. Confirm locks the groups.

Other admin commands
/students - show the class list and student numbers
/remove 12 - remove students from the class
/skip 4 7 - leave students out of the current project
/unskip 4 7 - put them back"""


# --- Sending messages ---


def split_text(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split text at line breaks so that each part fits in one Telegram message.

    Every line must be shorter than the limit, and HTML tags must not span lines.
    """

    def length(value: str) -> int:
        return len(value.encode("utf-16-le")) // 2  # Telegram counts UTF-16 units

    parts, current = [], ""
    for line in text.split("\n"):
        joined = f"{current}\n{line}" if current else line
        if current and length(joined) > limit:
            parts.append(current)
            current = line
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


# --- Admin checks ---


async def is_admin(bot, chat_id: int, user_id: int) -> bool:
    admins = await bot.get_chat_administrators(chat_id)
    return any(admin.user.id == user_id for admin in admins)


def admin_command(handler):
    """Run a command handler only if a group admin sent the command."""

    @wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, sender = update.effective_chat, update.effective_message.sender_chat
        if sender is not None:
            # An admin posting anonymously sends messages as the group itself.
            allowed = sender.id == chat.id
        else:
            try:
                allowed = await is_admin(context.bot, chat.id, update.effective_user.id)
            except TelegramError as error:
                log.warning("Admin check failed: %s", error)
                await reply(update, context, ADMIN_CHECK_FAILED)
                return
        if not allowed:
            await reply(update, context, ADMINS_ONLY)
            return
        await handler(update, context)

    return wrapper


# --- Commands ---


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, context, HELP)


async def private_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, context, "This command only works in a group.")


@admin_command
async def setup_class(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, context, "Class setup is coming soon.")


# --- Startup ---


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Error while handling an update", exc_info=context.error)


def build_app(token: str, request=None) -> Application:
    builder = Application.builder().token(token)
    if request is not None:  # Tests replace the network layer here.
        builder = builder.request(request).get_updates_request(request)
    app = builder.build()

    # Only new messages: editing an old command must not run it again.
    new = filters.UpdateType.MESSAGE
    app.add_handler(CommandHandler(["start", "help"], help_command, new))
    app.add_handler(
        MessageHandler(new & filters.ChatType.PRIVATE & filters.COMMAND, private_command)
    )
    in_group = new & filters.ChatType.GROUPS
    for name, handler in {
        "setupclass": setup_class,
    }.items():
        app.add_handler(CommandHandler(name, handler, in_group))
    app.add_error_handler(on_error)
    return app


class RedactingFormatter(logging.Formatter):
    """Keep the bot token out of the logs, including tracebacks."""

    def __init__(self, token: str) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self.token, "[token hidden]")


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        sys.exit("BOT_TOKEN is missing. Copy .env.example to .env and add your bot token.")

    console = logging.StreamHandler()
    console.setFormatter(RedactingFormatter(token))
    logging.basicConfig(level=logging.INFO, handlers=[console])
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Its request logs show the token.

    try:
        build_app(token).run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY, Update.CHAT_MEMBER]
        )
    except InvalidToken:
        # The original error text contains the token, so do not show it.
        sys.exit("Telegram rejected BOT_TOKEN. Check the value in .env.")


if __name__ == "__main__":
    main()
