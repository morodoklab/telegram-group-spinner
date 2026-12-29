"""Inline button handlers: Join class, Spin again, and Confirm."""

import logging
from functools import wraps

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from group_spinner import db
from group_spinner.auth import ADMIN_CHECK_FAILED, ADMINS_ONLY, is_admin
from group_spinner.class_list import JOIN_BUTTON, NO_CLASS, join_text
from group_spinner.projects import show_groups, spin
from group_spinner.ui import answer, edit

log = logging.getLogger("group_spinner")

SKIP_REMOVED = "Only a teacher can leave a student out of a project."
OLD_MESSAGE = "This is an old message"


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    action, *values = query.data.split(":")
    user = query.from_user
    try:
        db.refresh_name(
            context.bot_data["db"], update.effective_chat.id, user.id, user.full_name
        )
        await BUTTONS[action](update, context, *values)
    except Exception:
        # Always answer, or the button keeps loading for the user.
        await answer(query, "Something went wrong. Please try again.", alert=True)
        raise


async def on_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await answer(query, NO_CLASS, alert=True)
        return
    if not db.add_student(conn, chat_id, query.from_user.id, query.from_user.full_name):
        await answer(query, "You're already in this class.")
        return
    await answer(query, "You're in. You won't need to join again.")
    text = await join_text(context, chat_id)
    await edit(context.bot, chat_id, query.message.message_id, text, JOIN_BUTTON)


async def on_old_skip(update: Update, context: ContextTypes.DEFAULT_TYPE, *values: str) -> None:
    """Refuse the Skip button still shown on messages from an earlier version."""
    await answer(update.callback_query, SKIP_REMOVED, alert=True)


def admin_button(handler):
    """Run a draft button only for admins, and only on the project's newest draft."""

    @wraps(handler)
    async def wrapper(update, context, project_id: str, draft_no: str, ids: str = "") -> None:
        query, chat_id = update.callback_query, update.effective_chat.id
        try:
            allowed = await is_admin(context.bot, chat_id, query.from_user.id)
        except TelegramError as error:
            log.warning("Admin check failed: %s", error)
            await answer(query, ADMIN_CHECK_FAILED, alert=True)
            return
        if not allowed:
            await answer(query, ADMINS_ONLY, alert=True)
            return
        project = db.get_project(context.bot_data["db"], chat_id, int(project_id))
        if (
            project is None
            or project["status"] not in ("draft", "locked")
            or project["draft_no"] != int(draft_no)
        ):
            await answer(query, OLD_MESSAGE, alert=True)
            return
        message_ids = [int(value) for value in ids.split(".") if value]
        await handler(update, context, project, message_ids + [query.message.message_id])

    return wrapper


@admin_button
async def on_spin_again(update, context, project, message_ids: list[int]) -> None:
    query, conn = update.callback_query, context.bot_data["db"]
    if project["status"] == "locked":
        await answer(query, OLD_MESSAGE, alert=True)
        return
    problem = spin(conn, project, project["group_size"])
    if problem:
        await answer(query, problem, alert=True)
        return
    project = db.get_project(conn, update.effective_chat.id, project["id"])
    if await show_groups(update, context, project, message_ids):
        await answer(query, "New groups are ready.")
    else:
        text = f"I couldn't update this message. Send /spin {project['group_size']} instead."
        await answer(query, text, alert=True)


@admin_button
async def on_confirm(update, context, project, message_ids: list[int]) -> None:
    query, conn = update.callback_query, context.bot_data["db"]
    # A locked project can still show this button if the last edit failed. Tapping it
    # again shows the final groups; it never changes them.
    if project["status"] == "draft" and not db.lock_project(conn, project["id"]):
        await answer(query, "The student list changed. Please spin again.", alert=True)
        return
    project = db.get_project(conn, update.effective_chat.id, project["id"])
    if await show_groups(update, context, project, message_ids):
        await answer(query, "The groups are final.")
    else:
        text = "The groups are saved, but I couldn't update this message. Tap Confirm again soon."
        await answer(query, text, alert=True)


BUTTONS = {
    "join": on_join,
    "skip": on_old_skip,
    "again": on_spin_again,
    "confirm": on_confirm,
}
