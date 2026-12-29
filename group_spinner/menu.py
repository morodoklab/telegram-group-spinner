"""Telegram command menus, shown in the language of each class."""

import logging

from telegram import BotCommand, BotCommandScopeChat, BotCommandScopeChatAdministrators
from telegram.error import TelegramError

from group_spinner.i18n import t

log = logging.getLogger("group_spinner")

PUBLIC_COMMANDS = ["help", "start"]

ADMIN_COMMANDS = [
    "setupclass",
    "students",
    "remove",
    "newproject",
    "skip",
    "unskip",
    "spin",
    "exercise",
    "newsession",
    "language",
    "help",
]


def commands(names: list[str], lang: str) -> list[BotCommand]:
    return [BotCommand(name, t(lang, f"cmd_{name}")) for name in names]


async def set_chat_commands(bot, chat_id: int, lang: str) -> None:
    """Show the menu in the class language to this chat and its admins."""
    try:
        await bot.set_my_commands(
            commands(PUBLIC_COMMANDS, lang),
            scope=BotCommandScopeChat(chat_id=chat_id),
        )
        await bot.set_my_commands(
            commands(ADMIN_COMMANDS, lang),
            scope=BotCommandScopeChatAdministrators(chat_id=chat_id),
        )
    except TelegramError as error:
        log.warning("Could not set the command menu: %s", error)
