"""Inline button handlers: Join class, Spin again, and Confirm."""

import logging
from functools import wraps

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from group_spinner import db
from group_spinner.auth import is_admin
from group_spinner.class_list import join_keyboard, join_text
from group_spinner.i18n import LANGUAGE_NAMES, LANGUAGES, t
from group_spinner.menu import set_chat_commands
from group_spinner.projects import show_groups, spin
from group_spinner.ui import answer, edit

log = logging.getLogger("group_spinner")

SKIP_REMOVED = t("en", "skip_removed")
OLD_MESSAGE = t("en", "old_message")


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    action, *values = query.data.split(":")
    user = query.from_user
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    try:
        db.refresh_name(conn, chat_id, user.id, user.full_name)
        await BUTTONS[action](update, context, *values)
    except Exception:
        # Always answer, or the button keeps loading for the user.
        await answer(query, t(lang, "something_went_wrong"), alert=True)
        raise


async def on_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await answer(query, t(lang, "no_class"), alert=True)
        return
    if not db.add_student(conn, chat_id, query.from_user.id, query.from_user.full_name):
        await answer(query, t(lang, "already_in_class"))
        return
    await answer(query, t(lang, "joined_class"))
    text = await join_text(context, chat_id, lang)
    await edit(context.bot, chat_id, query.message.message_id, text, join_keyboard(lang))


async def on_old_skip(update: Update, context: ContextTypes.DEFAULT_TYPE, *values: str) -> None:
    """Refuse the Skip button still shown on messages from an earlier version."""
    lang = db.get_language(context.bot_data["db"], update.effective_chat.id)
    await answer(update.callback_query, t(lang, "skip_removed"), alert=True)


def admin_button(handler):
    """Run a draft button only for admins, and only on the project's newest draft."""

    @wraps(handler)
    async def wrapper(update, context, project_id: str, draft_no: str, ids: str = "") -> None:
        query, chat_id = update.callback_query, update.effective_chat.id
        lang = db.get_language(context.bot_data["db"], chat_id)
        try:
            allowed = await is_admin(context.bot, chat_id, query.from_user.id)
        except TelegramError as error:
            log.warning("Admin check failed: %s", error)
            await answer(query, t(lang, "admin_check_failed"), alert=True)
            return
        if not allowed:
            await answer(query, t(lang, "admins_only"), alert=True)
            return
        project = db.get_project(context.bot_data["db"], chat_id, int(project_id))
        if (
            project is None
            or project["status"] not in ("draft", "locked")
            or project["draft_no"] != int(draft_no)
        ):
            await answer(query, t(lang, "old_message"), alert=True)
            return
        message_ids = [int(value) for value in ids.split(".") if value]
        await handler(update, context, project, message_ids + [query.message.message_id])

    return wrapper


@admin_button
async def on_spin_again(update, context, project, message_ids: list[int]) -> None:
    query, conn = update.callback_query, context.bot_data["db"]
    lang = db.get_language(conn, update.effective_chat.id)
    if project["status"] == "locked":
        await answer(query, t(lang, "old_message"), alert=True)
        return
    problem = spin(conn, project, project["group_size"], lang)
    if problem:
        await answer(query, problem, alert=True)
        return
    project = db.get_project(conn, update.effective_chat.id, project["id"])
    if await show_groups(update, context, project, message_ids, lang):
        await answer(query, t(lang, "new_groups_ready"))
    else:
        await answer(
            query, t(lang, "could_not_update_spin", size=project["group_size"]), alert=True
        )


@admin_button
async def on_confirm(update, context, project, message_ids: list[int]) -> None:
    query, conn = update.callback_query, context.bot_data["db"]
    lang = db.get_language(conn, update.effective_chat.id)
    # A locked project can still show this button if the last edit failed. Tapping it
    # again shows the final groups; it never changes them.
    if project["status"] == "draft" and not db.lock_project(conn, project["id"]):
        await answer(query, t(lang, "student_list_changed"), alert=True)
        return
    project = db.get_project(conn, update.effective_chat.id, project["id"])
    if await show_groups(update, context, project, message_ids, lang):
        await answer(query, t(lang, "groups_final"))
    else:
        await answer(query, t(lang, "groups_saved_but_not_updated"), alert=True)


async def on_language(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str) -> None:
    query, conn = update.callback_query, context.bot_data["db"]
    chat_id = update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    try:
        allowed = await is_admin(context.bot, chat_id, query.from_user.id)
    except TelegramError as error:
        log.warning("Admin check failed: %s", error)
        await answer(query, t(lang, "admin_check_failed"), alert=True)
        return
    if not allowed:
        await answer(query, t(lang, "admins_only"), alert=True)
        return
    if code not in LANGUAGES:
        await answer(query, t(lang, "old_message"), alert=True)
        return
    db.set_language(conn, chat_id, code)
    await set_chat_commands(context.bot, chat_id, code)
    message = t(code, "language_set", language=LANGUAGE_NAMES[code][code])
    await answer(query, message)
    await edit(context.bot, chat_id, query.message.message_id, message)


BUTTONS = {
    "join": on_join,
    "skip": on_old_skip,
    "again": on_spin_again,
    "confirm": on_confirm,
    "lang": on_language,
}
