"""Startup and wiring for Group Spinner."""

import asyncio
import logging
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
from telegram import (
    BotCommand,
    BotCommandScopeAllChatAdministrators,
    BotCommandScopeAllGroupChats,
    BotCommandScopeDefault,
    Update,
)
from telegram.error import InvalidToken, NetworkError, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from group_spinner import db
from group_spinner.handlers.callbacks import on_button
from group_spinner.handlers.commands import (
    exercise_command,
    help_command,
    new_project,
    new_session,
    private_command,
    remove_command,
    setup_class,
    skip_command,
    spin_command,
    students_command,
    unskip_command,
)
from group_spinner.handlers.members import (
    on_chat_member,
    on_left_message,
    on_members_message,
    on_migrate,
)

log = logging.getLogger("group_spinner")

BASE_DIR = Path(__file__).resolve().parent


PUBLIC_COMMANDS = [
    ("help", "Show the instructions"),
    ("start", "Start using the bot"),
]

ADMIN_COMMANDS = [
    ("setupclass", "Post the Join class button"),
    ("students", "List the class and student numbers"),
    ("remove", "Remove students: /remove 12"),
    ("newproject", "Start a project: /newproject Topic"),
    ("skip", "Leave students out: /skip 4 7"),
    ("unskip", "Put students back: /unskip 4 7"),
    ("spin", "Make groups: /spin 5"),
    ("exercise", "Give exercises: /exercise Title, /exercise 1-10 or /exercise status"),
    ("newsession", "Start a new exercise session"),
    ("help", "Show the instructions"),
]


async def set_commands(app: Application) -> None:
    """Register the menu shown when someone types / in Telegram."""
    public = [BotCommand(name, text) for name, text in PUBLIC_COMMANDS]
    admin = [BotCommand(name, text) for name, text in ADMIN_COMMANDS]
    try:
        await app.bot.set_my_commands(public, scope=BotCommandScopeDefault())
        await app.bot.set_my_commands(public, scope=BotCommandScopeAllGroupChats())
        await app.bot.set_my_commands(admin, scope=BotCommandScopeAllChatAdministrators())
    except TelegramError as error:
        # The menu is a convenience; the bot can still run without it.
        log.warning("Could not set the command menu: %s", error)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Error while handling an update", exc_info=context.error)


class RetryingRequest(HTTPXRequest):
    """Try again when a connection to Telegram can't be opened.

    Telegram never received such a request, so retrying cannot repeat an action.
    Other failures, such as a lost reply, are not retried for that reason.
    """

    ATTEMPTS = 3
    WAIT_SECONDS = 1

    async def do_request(self, *args, **kwargs) -> tuple[int, bytes]:
        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                return await super().do_request(*args, **kwargs)
            except NetworkError as error:
                never_sent = isinstance(
                    error.__cause__, (httpx.ConnectError, httpx.ConnectTimeout)
                )
                if not never_sent or attempt == self.ATTEMPTS:
                    raise
                log.info("Could not connect to Telegram; trying again")
                await asyncio.sleep(self.WAIT_SECONDS)


def build_app(token: str, conn, request=None) -> Application:
    builder = Application.builder().token(token)
    if request is not None:  # Tests replace the network layer here.
        builder = builder.request(request).get_updates_request(request)
    else:  # Polling for updates already has its own retries.
        builder = builder.request(
            RetryingRequest(
                connection_pool_size=256,
                connect_timeout=15,
                read_timeout=15,
                write_timeout=15,
            )
        )
    app = builder.post_init(set_commands).build()
    app.bot_data["db"] = conn

    # Only new messages: editing an old command must not run it again.
    new = filters.UpdateType.MESSAGE
    app.add_handler(CommandHandler(["start", "help"], help_command, new))
    app.add_handler(
        MessageHandler(new & filters.ChatType.PRIVATE & filters.COMMAND, private_command)
    )
    in_group = new & filters.ChatType.GROUPS
    for name, handler in {
        "setupclass": setup_class,
        "students": students_command,
        "remove": remove_command,
        "newproject": new_project,
        "skip": skip_command,
        "unskip": unskip_command,
        "spin": spin_command,
        "exercise": exercise_command,
        "newsession": new_session,
    }.items():
        app.add_handler(CommandHandler(name, handler, in_group))
    app.add_handler(CallbackQueryHandler(on_button))
    service = filters.StatusUpdate
    app.add_handler(MessageHandler(service.NEW_CHAT_MEMBERS, on_members_message))
    app.add_handler(MessageHandler(service.LEFT_CHAT_MEMBER, on_left_message))
    app.add_handler(MessageHandler(service.MIGRATE, on_migrate))
    app.add_handler(ChatMemberHandler(on_chat_member, ChatMemberHandler.CHAT_MEMBER))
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

    conn = db.connect(BASE_DIR / "group_spinner.db")
    try:
        build_app(token, conn).run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY, Update.CHAT_MEMBER]
        )
    except InvalidToken:
        # The original error text contains the token, so do not show it.
        sys.exit("Telegram rejected BOT_TOKEN. Check the value in .env.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
