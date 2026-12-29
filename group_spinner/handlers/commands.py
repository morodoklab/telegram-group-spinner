"""Slash command handlers."""

import re

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from group_spinner import db
from group_spinner.auth import admin_command
from group_spinner.class_list import (
    change_report,
    find_students,
    join_keyboard,
    join_text,
    student_line,
)
from group_spinner.exercises import (
    announcement_text,
    assign_exercises,
    exercise_title,
    status_text,
)
from group_spinner.groups import parse_size
from group_spinner.i18n import LANGUAGE_NAMES, LANGUAGES, t
from group_spinner.menu import set_chat_commands
from group_spinner.projects import project_message, show_groups, spin
from group_spinner.ui import reply

TOPIC_LIMIT = 200
TOPIC_TOO_LONG = t("en", "topic_too_long", limit=TOPIC_LIMIT)
TITLE_TOO_LONG = t("en", "title_too_long", limit=TOPIC_LIMIT)
INVALID_RANGE = t("en", "invalid_range")

HELP = t("en", "help")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lang = db.get_language(context.bot_data["db"], update.effective_chat.id)
    await reply(update, context, t(lang, "help"))


async def private_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lang = db.get_language(context.bot_data["db"], update.effective_chat.id)
    await reply(update, context, t(lang, "this_command_only_in_group"))


@admin_command
async def setup_class(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    db.create_class(conn, chat_id)
    text = await join_text(context, chat_id, lang)
    await reply(update, context, text, join_keyboard(lang))


@admin_command
async def students_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    students = db.active_students(conn, chat_id)
    if not students:
        await reply(update, context, t(lang, "no_students"))
        return
    lines = [t(lang, "class_list_title", count=len(students))]
    project = db.current_project(conn, chat_id)
    skipped = db.skipped_ids(conn, project["id"]) if project else set()
    for student in students:
        mark = t(lang, "skipping_mark") if student["user_id"] in skipped else ""
        lines.append(student_line(student) + mark)
    await reply(update, context, "\n".join(lines))


@admin_command
async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    found, missing = find_students(conn, chat_id, context.args)
    if not found and not missing:
        await reply(update, context, t(lang, "add_student_numbers_remove"))
        return
    for student in found:
        db.deactivate_student(conn, chat_id, student["user_id"])
    await reply(
        update,
        context,
        change_report([(t(lang, "removed_from_class"), found)], missing, lang),
    )


@admin_command
async def new_project(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    topic = " ".join(context.args)
    if not topic:
        await reply(update, context, t(lang, "add_topic"))
        return
    if len(topic) > TOPIC_LIMIT:
        await reply(update, context, t(lang, "topic_too_long", limit=TOPIC_LIMIT))
        return
    project_id, replaced = db.create_project(conn, chat_id, topic)
    text = project_message(conn, db.get_project(conn, chat_id, project_id), lang)
    if replaced:
        text += "\n\n" + t(lang, "replaced_old_project")
    await reply(update, context, text)


async def change_skips(update: Update, context, skip: bool) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    project = db.current_project(conn, chat_id)
    if project is None:
        await reply(update, context, t(lang, "no_project"))
        return
    found, missing = find_students(conn, chat_id, context.args)
    if not found and not missing:
        example = "/skip 4 7" if skip else "/unskip 4 7"
        await reply(update, context, t(lang, "add_student_numbers_example", example=example))
        return
    changed, unchanged = [], []
    for student in found:
        did_change = db.set_skip(conn, project["id"], student["user_id"], skip)
        (changed if did_change else unchanged).append(student)
    sections = [
        (
            t(lang, "skipping_this_project" if skip else "back_in_this_project"),
            changed,
        ),
        (
            t(lang, "already_skipping" if skip else "already_taking_part"),
            unchanged,
        ),
    ]
    await reply(update, context, change_report(sections, missing, lang))


@admin_command
async def skip_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await change_skips(update, context, skip=True)


@admin_command
async def unskip_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await change_skips(update, context, skip=False)


@admin_command
async def spin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    project = db.current_project(conn, chat_id)
    if project is None:
        await reply(update, context, t(lang, "no_project"))
        return
    problem = spin(conn, project, parse_size(" ".join(context.args)), lang)
    if problem:
        await reply(update, context, problem)
        return
    project = db.get_project(conn, chat_id, project["id"])
    await show_groups(update, context, project, old_ids=[], lang=lang)


@admin_command
async def new_session(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    db.clear_exercise_picks(conn, chat_id)
    await reply(update, context, t(lang, "new_session_started"))


@admin_command
async def exercise_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    text = " ".join(context.args).strip()
    if text.lower() == "status":
        await reply(update, context, status_text(conn, chat_id, lang))
        return
    students = db.active_students(conn, chat_id)
    if not students:
        await reply(update, context, t(lang, "no_students"))
        return
    range_match = re.fullmatch(r"([0-9]+)-([0-9]+)", text)
    if range_match:
        start_digits, end_digits = (part.lstrip("0") or "0" for part in range_match.groups())
        if any(
            len(exercise_title(digits, lang)) > TOPIC_LIMIT
            for digits in (start_digits, end_digits)
        ):
            await reply(update, context, t(lang, "title_too_long", limit=TOPIC_LIMIT))
            return
        start, end = int(start_digits), int(end_digits)
        if start < 1 or start > end:
            await reply(update, context, t(lang, "invalid_range"))
            return
        count = end - start + 1
        if count > len(students):
            await reply(
                update,
                context,
                t(lang, "too_many_exercises", students=len(students), count=count),
            )
            return
        titles = [exercise_title(number, lang) for number in range(start, end + 1)]
    else:
        if not text:
            await reply(update, context, t(lang, "add_exercise_title"))
            return
        if len(text) > TOPIC_LIMIT:
            await reply(update, context, t(lang, "title_too_long", limit=TOPIC_LIMIT))
            return
        titles = [text]
    pairs, pick_ids = assign_exercises(conn, chat_id, titles)
    try:
        await reply(update, context, announcement_text(pairs, lang))
    except TelegramError:
        # The announcement never reached the chat, so undo the saved picks.
        db.delete_exercise_picks(conn, pick_ids)
        raise


@admin_command
async def language_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    lang = db.get_language(conn, chat_id)
    if not db.class_exists(conn, chat_id):
        await reply(update, context, t(lang, "no_class"))
        return
    choice = " ".join(context.args).strip().lower()
    if not choice:
        other = "km" if lang == "en" else "en"
        await reply(
            update,
            context,
            t(
                lang,
                "language_current",
                current=LANGUAGE_NAMES[lang][lang],
                other=other,
                other_name=LANGUAGE_NAMES[lang][other],
            ),
        )
        return
    if choice not in LANGUAGES:
        await reply(update, context, t(lang, "language_invalid"))
        return
    db.set_language(conn, chat_id, choice)
    await set_chat_commands(context.bot, chat_id, choice)
    await reply(
        update,
        context,
        t(choice, "language_set", language=LANGUAGE_NAMES[choice][choice]),
    )
