"""Admin checks for commands and buttons."""

import asyncio
import logging
from functools import wraps

from telegram import Update
from telegram.error import NetworkError, TelegramError
from telegram.ext import ContextTypes

from group_spinner import db, ui
from group_spinner.i18n import t

log = logging.getLogger("group_spinner")

ADMINS_ONLY = t("en", "admins_only")
ADMIN_CHECK_FAILED = t("en", "admin_check_failed")
ADMIN_CHECK_ATTEMPTS = 3


async def is_admin(bot, chat_id: int, user_id: int) -> bool:
    # Reading the admin list changes nothing, so retrying after a timeout is safe.
    for attempt in range(1, ADMIN_CHECK_ATTEMPTS + 1):
        try:
            admins = await bot.get_chat_administrators(chat_id)
            break
        except NetworkError:
            if attempt == ADMIN_CHECK_ATTEMPTS:
                raise
            await asyncio.sleep(1)
    return any(admin.user.id == user_id for admin in admins)


def admin_command(handler):
    """Run a command handler only if a group admin sent the command."""

    @wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, sender = update.effective_chat, update.effective_message.sender_chat
        lang = db.get_language(context.bot_data["db"], chat.id)
        if sender is not None:
            # An admin posting anonymously sends messages as the group itself.
            allowed = sender.id == chat.id
        else:
            try:
                allowed = await is_admin(context.bot, chat.id, update.effective_user.id)
            except TelegramError as error:
                log.warning("Admin check failed: %s", error)
                await ui.reply(update, context, t(lang, "admin_check_failed"))
                return
        if not allowed:
            await ui.reply(update, context, t(lang, "admins_only"))
            return
        await handler(update, context)

    return wrapper
