"""Telegram handlers and startup for Group Spinner."""

import asyncio
import logging
import os
import sys
from functools import wraps
from html import escape
from pathlib import Path

import httpx
from dotenv import load_dotenv
from telegram import ChatMember, InlineKeyboardButton, InlineKeyboardMarkup, Update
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

import db
from groups import check_size, make_groups, parse_size

log = logging.getLogger("group_spinner")

BASE_DIR = Path(__file__).resolve().parent
MESSAGE_LIMIT = 4096
POPUP_LIMIT = 200
TOPIC_LIMIT = 200

ADMINS_ONLY = "Only group admins can do this."
OLD_MESSAGE = "This is an old message"
ADMIN_CHECK_FAILED = "I couldn't check who the group admins are. Please try again."
NO_CLASS = "Set up the class first with /setupclass."
NO_PROJECT = "There's no open project. Start one with /newproject."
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


# --- Class list ---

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


# --- Projects ---


def project_message(conn, project) -> tuple[str, InlineKeyboardMarkup]:
    count = len(db.participants(conn, project["id"]))
    text = (
        f"<b>New project: {escape(project['topic'])}</b>\n"
        f"{count} taking part\n\n"
        "Everyone in the class is included. Not taking part? Tap the button. "
        "Tap it again to come back."
    )
    return text, InlineKeyboardMarkup(
        [[button("Skip this project", f"skip:{project['id']}")]]
    )


# --- Groups ---


def spin(conn, project, size: int | None) -> str | None:
    """Save a new random split. Return the reason if it is not possible."""
    people = db.participants(conn, project["id"])
    problem = check_size(size, len(people))
    if problem is None:
        db.save_groups(conn, project["id"], size, make_groups(people, size))
    return problem


def groups_text(conn, project) -> str:
    groups = db.get_groups(conn, project["id"])
    title = "Final groups" if project["status"] == "locked" else "Draft groups"
    lines = [
        f"<b>{title}: {escape(project['topic'])}</b>",
        f"{sum(map(len, groups))} students in {len(groups)} groups",
    ]
    for number, names in enumerate(groups, start=1):
        lines += ["", f"<b>Group {number}</b>"]
        lines += [f"• {escape(name)}" for name in names]
    return "\n".join(lines)


def draft_buttons(project, earlier_ids: list[int]) -> InlineKeyboardMarkup:
    """Return the draft buttons.

    A long result takes several messages. The buttons carry the IDs of the earlier
    ones, so that a later tap can update every part.
    """
    ids = ".".join(map(str, earlier_ids))

    def data(action: str) -> str:
        value = f"{action}:{project['id']}:{project['draft_no']}:{ids}"
        # Telegram allows 64 bytes. Only a result of about six messages goes over.
        return value if len(value) <= 64 else value[: -len(ids)]

    return InlineKeyboardMarkup(
        [[button("Confirm", data("confirm")), button("Spin again", data("again"))]]
    )


async def show_groups(update: Update, context, project, old_ids: list[int]) -> bool:
    """Show the groups, reusing old messages. Return False if an edit failed."""
    bot, chat_id = context.bot, update.effective_chat.id
    parts = split_text(groups_text(context.bot_data["db"], project))
    ids: list[int] = []
    complete = True
    for number, part in enumerate(parts, start=1):
        has_buttons = number == len(parts) and project["status"] == "draft"
        markup = draft_buttons(project, ids) if has_buttons else None
        if number <= len(old_ids):
            message_id = old_ids[number - 1]
            complete &= await edit(bot, chat_id, message_id, part, markup)
        else:
            message = await bot.send_message(
                chat_id,
                part,
                parse_mode="HTML",
                message_thread_id=thread_of(update.effective_message),
                reply_markup=markup,
            )
            message_id = message.message_id
        ids.append(message_id)
    for message_id in old_ids[len(parts) :]:  # The new result needs fewer messages.
        try:
            await bot.delete_message(chat_id, message_id)
        except TelegramError as error:
            log.warning("Could not delete an old message: %s", error)
            await edit(bot, chat_id, message_id, "(See the groups above.)")
    return complete


# --- Commands ---


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, context, HELP)


async def private_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, context, "This command only works in a group.")


@admin_command
async def setup_class(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    db.create_class(conn, chat_id)
    text = await join_text(context, chat_id)
    await reply(update, context, text, JOIN_BUTTON)


@admin_command
async def students_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await reply(update, context, NO_CLASS)
        return
    students = db.active_students(conn, chat_id)
    if not students:
        await reply(update, context, "Nobody has joined the class yet.")
        return
    lines = [f"<b>Class list</b> ({len(students)})"]
    project = db.current_project(conn, chat_id)
    skipped = db.skipped_ids(conn, project["id"]) if project else set()
    for student in students:
        mark = " (skipping this project)" if student["user_id"] in skipped else ""
        lines.append(student_line(student) + mark)
    await reply(update, context, "\n".join(lines))


@admin_command
async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await reply(update, context, NO_CLASS)
        return
    found, missing = find_students(conn, chat_id, context.args)
    if not found and not missing:
        await reply(update, context, "Please add student numbers, for example /remove 12.")
        return
    for student in found:
        db.deactivate_student(conn, chat_id, student["user_id"])
    await reply(update, context, change_report([("Removed from the class", found)], missing))


@admin_command
async def new_project(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await reply(update, context, NO_CLASS)
        return
    topic = " ".join(context.args)
    if not topic:
        await reply(
            update, context, "Please add a topic, for example /newproject Mobile App Design."
        )
        return
    if len(topic) > TOPIC_LIMIT:
        await reply(update, context, f"Please keep the topic under {TOPIC_LIMIT} characters.")
        return
    project_id, replaced = db.create_project(conn, chat_id, topic)
    text, markup = project_message(conn, db.get_project(conn, chat_id, project_id))
    if replaced:
        text += "\n\nThis replaced the old project, which is now cancelled."
    await reply(update, context, text, markup)


async def change_skips(update: Update, context, skip: bool) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    project = db.current_project(conn, chat_id)
    if project is None:
        await reply(update, context, NO_PROJECT)
        return
    found, missing = find_students(conn, chat_id, context.args)
    if not found and not missing:
        example = "/skip 4 7" if skip else "/unskip 4 7"
        await reply(update, context, f"Please add student numbers, for example {example}.")
        return
    changed, unchanged = [], []
    for student in found:
        did_change = db.set_skip(conn, project["id"], student["user_id"], skip)
        (changed if did_change else unchanged).append(student)
    sections = [
        ("Skipping this project" if skip else "Back in this project", changed),
        ("Already skipping" if skip else "Already taking part", unchanged),
    ]
    await reply(update, context, change_report(sections, missing))


@admin_command
async def skip_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await change_skips(update, context, skip=True)


@admin_command
async def unskip_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await change_skips(update, context, skip=False)


@admin_command
async def spin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    project = db.current_project(conn, chat_id)
    if project is None:
        await reply(update, context, NO_PROJECT)
        return
    problem = spin(conn, project, parse_size(" ".join(context.args)))
    if problem:
        await reply(update, context, problem)
        return
    project = db.get_project(conn, chat_id, project["id"])
    await show_groups(update, context, project, old_ids=[])


# --- Buttons ---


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


async def on_skip(update: Update, context: ContextTypes.DEFAULT_TYPE, project_id: str) -> None:
    query = update.callback_query
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    project = db.get_project(conn, chat_id, int(project_id))
    if project is None or project["status"] not in ("open", "draft"):
        await answer(query, "This project is closed.", alert=True)
        return
    student = db.get_student(conn, chat_id, query.from_user.id)
    if student is None or not student["active"]:
        await answer(query, "You're not in the class list. Tap Join class first.", alert=True)
        return
    if db.set_skip(conn, project["id"], student["user_id"], True):
        await answer(query, "You're skipping this project. Tap again to come back.")
    else:
        db.set_skip(conn, project["id"], student["user_id"], False)
        await answer(query, "You're back in this project.")
    text, markup = project_message(conn, project)
    await edit(context.bot, chat_id, query.message.message_id, text, markup)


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
async def on_spin_again(update: Update, context, project, message_ids: list[int]) -> None:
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
async def on_confirm(update: Update, context, project, message_ids: list[int]) -> None:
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
    "skip": on_skip,
    "again": on_spin_again,
    "confirm": on_confirm,
}


# --- Keeping the class list up to date ---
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


# --- Startup ---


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
        builder = builder.request(RetryingRequest(connection_pool_size=256))
    app = builder.build()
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
