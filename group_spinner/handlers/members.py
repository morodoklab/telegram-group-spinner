"""Keep the class list up to date as people enter, leave, or the group migrates."""

import logging

from telegram import ChatMember, Update
from telegram.ext import ContextTypes

from group_spinner import db

log = logging.getLogger("group_spinner")

# Telegram can report one person through both a service message and a chat_member
# update. Adding or removing the same person twice is harmless.


def person_entered(conn, chat_id: int, user) -> None:
    if not user.is_bot and db.class_exists(conn, chat_id):
        db.add_student(conn, chat_id, user.id, user.full_name)


async def on_members_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    for user in update.effective_message.new_chat_members:
        person_entered(context.bot_data["db"], update.effective_chat.id, user)


async def on_left_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_message.left_chat_member
    db.deactivate_student(context.bot_data["db"], update.effective_chat.id, user.id)


def in_chat(member) -> bool:
    if member.status == ChatMember.RESTRICTED:
        return member.is_member
    return member.status not in (ChatMember.LEFT, ChatMember.BANNED)


async def on_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    change, conn = update.chat_member, context.bot_data["db"]
    was_in, is_in = in_chat(change.old_chat_member), in_chat(change.new_chat_member)
    user = change.new_chat_member.user
    # Ignore changes such as a promotion, which would bring back a removed student.
    if is_in and not was_in:
        person_entered(conn, change.chat.id, user)
    elif was_in and not is_in:
        db.deactivate_student(conn, change.chat.id, user.id)


async def on_migrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Follow a group that became a supergroup and got a new chat ID."""
    message = update.effective_message
    # Telegram sends a message in the old chat and another in the new one.
    old_id = message.migrate_from_chat_id or message.chat.id
    new_id = message.migrate_to_chat_id or message.chat.id
    if db.change_chat_id(context.bot_data["db"], old_id, new_id):
        log.info("Class moved to a new chat ID")
