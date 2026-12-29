"""Telegram command menus, shown in the language of each class."""

import logging

from telegram import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeChatAdministrators,
    InlineKeyboardMarkup,
)
from telegram.error import TelegramError

from group_spinner.i18n import LANGUAGE_NAMES, LANGUAGES, t
from group_spinner.ui import button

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


def language_text(lang: str) -> str:
    return t(lang, "language_choose", current=LANGUAGE_NAMES[lang][lang])


def language_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Offer English and Khmer, marking the one in use."""
    return InlineKeyboardMarkup(
        [
            [
                button(
                    ("✓ " if code == lang else "") + LANGUAGE_NAMES[code][code],
                    f"lang:{code}",
                )
                for code in LANGUAGES
            ]
        ]
    )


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
