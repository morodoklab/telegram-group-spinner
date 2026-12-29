"""Slash command handlers."""

import re

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from group_spinner import db
from group_spinner.auth import admin_command
from group_spinner.class_list import (
    JOIN_BUTTON,
    NO_CLASS,
    change_report,
    find_students,
    join_text,
    student_line,
)
from group_spinner.exercises import (
    NO_STUDENTS,
    announcement_text,
    assign_exercises,
    status_text,
)
from group_spinner.groups import parse_size
from group_spinner.projects import NO_PROJECT, project_message, show_groups, spin
from group_spinner.ui import reply

TOPIC_LIMIT = 200
TOPIC_TOO_LONG = f"Please keep the topic to {TOPIC_LIMIT} characters or fewer."
TITLE_TOO_LONG = f"Please keep the title to {TOPIC_LIMIT} characters or fewer."
INVALID_RANGE = (
    "Please use a range like /exercise 1-10 with the first number not larger than the second."
)

HELP = """I split a class into random, even project groups.

Once per class
1. A group admin sends /setupclass.
2. Each student taps Join class once.

For every project
1. An admin sends /newproject Mobile App Design. Everyone in the class is included. \
Only admins can leave someone out, with /skip.
2. An admin sends /spin 5 to make groups of up to 5 students.
3. Spin again makes a new random split. Confirm locks the groups.

Random exercises
1. An admin sends /exercise Present chapter 3 to give one exercise to a random student.
2. Or /exercise 1-10 gives Exercise 1 to Exercise 10 to different students.
3. /exercise status shows who has been picked. \
A title cannot be just the word status.
4. /newsession starts over: everyone can be picked again.

Other admin commands
/students - show the class list and student numbers
/remove 12 - remove students from the class
/skip 4 7 - leave students out of the current project
/unskip 4 7 - put them back"""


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
        await reply(update, context, NO_STUDENTS)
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
        await reply(update, context, TOPIC_TOO_LONG)
        return
    project_id, replaced = db.create_project(conn, chat_id, topic)
    text = project_message(conn, db.get_project(conn, chat_id, project_id))
    if replaced:
        text += "\n\nThis replaced the old project, which is now cancelled."
    await reply(update, context, text)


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


@admin_command
async def new_session(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await reply(update, context, NO_CLASS)
        return
    db.clear_exercise_picks(conn, chat_id)
    await reply(update, context, "New session started. Everyone is eligible again.")


@admin_command
async def exercise_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn, chat_id = context.bot_data["db"], update.effective_chat.id
    if not db.class_exists(conn, chat_id):
        await reply(update, context, NO_CLASS)
        return
    text = " ".join(context.args).strip()
    if text.lower() == "status":
        await reply(update, context, status_text(conn, chat_id))
        return
    students = db.active_students(conn, chat_id)
    if not students:
        await reply(update, context, NO_STUDENTS)
        return
    range_match = re.fullmatch(r"([0-9]+)-([0-9]+)", text)
    if range_match:
        start_digits, end_digits = (part.lstrip("0") or "0" for part in range_match.groups())
        if any(
            len(f"Exercise {digits}") > TOPIC_LIMIT for digits in (start_digits, end_digits)
        ):
            await reply(update, context, TITLE_TOO_LONG)
            return
        start, end = int(start_digits), int(end_digits)
        if start < 1 or start > end:
            await reply(update, context, INVALID_RANGE)
            return
        count = end - start + 1
        if count > len(students):
            await reply(
                update,
                context,
                f"There are only {len(students)} students in the class, so I can't "
                f"assign {count} different students.",
            )
            return
        titles = [f"Exercise {number}" for number in range(start, end + 1)]
    else:
        if not text:
            await reply(
                update,
                context,
                "Please add an exercise title, for example /exercise Present chapter 3.",
            )
            return
        if len(text) > TOPIC_LIMIT:
            await reply(update, context, TITLE_TOO_LONG)
            return
        titles = [text]
    pairs, pick_ids = assign_exercises(conn, chat_id, titles)
    try:
        await reply(update, context, announcement_text(pairs))
    except TelegramError:
        # The announcement never reached the chat, so undo the saved picks.
        db.delete_exercise_picks(conn, pick_ids)
        raise
