"""Random exercise selection and messages. No Telegram code."""

import random
from html import escape

from group_spinner import db

NO_STUDENTS = "Nobody has joined the class yet."


def assign_exercises(conn, chat_id: int, titles: list[str]) -> tuple[list[tuple], list[int]]:
    """Pick a different active student for each title and save the picks.

    Return the (student, title) pairs and the IDs of the saved picks.
    Raise ValueError if there are not enough active students for the titles.
    """
    students = db.active_students(conn, chat_id)
    if len(titles) > len(students):
        raise ValueError("Not enough active students for the requested exercises.")
    round_no = db.exercise_round(conn, chat_id) or 1
    picked = {row["user_id"] for row in db.exercise_picks(conn, chat_id, round_no)}
    last_picked = db.last_exercise_pick(conn, chat_id)
    used_in_batch: set[int] = set()
    pairs = []
    picks = []

    for title in titles:
        eligible = [
            student
            for student in students
            if student["user_id"] not in picked
            and student["user_id"] not in used_in_batch
        ]
        if not eligible:
            round_no += 1
            picked = set()
            eligible = [
                student
                for student in students
                if student["user_id"] not in used_in_batch
                and not (len(students) > 1 and student["user_id"] == last_picked)
            ]
        student = random.choice(eligible)
        user_id = student["user_id"]
        picked.add(user_id)
        used_in_batch.add(user_id)
        last_picked = user_id
        pairs.append((student, title))
        picks.append((round_no, user_id, title))

    pick_ids = db.save_exercise_picks(conn, chat_id, picks)
    return pairs, pick_ids


def mention(student) -> str:
    name = escape(student["name"])
    return f'<a href="tg://user?id={student["user_id"]}">{name}</a>'


def announcement_text(pairs: list[tuple]) -> str:
    if len(pairs) == 1:
        student, title = pairs[0]
        return (
            f"<b>Exercise: {escape(title)}</b>\n"
            f"{mention(student)}, this exercise is yours."
        )
    lines = ["<b>Exercises</b>"]
    lines += [
        f"{escape(title)}: {mention(student)}" for student, title in pairs
    ]
    return "\n".join(lines)


def status_text(conn, chat_id: int) -> str:
    active = db.active_students(conn, chat_id)
    if not active:
        return NO_STUDENTS
    round_no = db.exercise_round(conn, chat_id)
    if round_no == 0:
        return (
            "<b>Exercise status</b>\n"
            f"No exercises assigned yet. {len(active)} students in the class."
        )
    by_id = {student["user_id"]: student for student in active}
    picked = [
        (by_id[row["user_id"]], row["title"])
        for row in db.exercise_picks(conn, chat_id, round_no)
        if row["user_id"] in by_id
    ]
    picked_ids = {student["user_id"] for student, _ in picked}
    remaining = [student for student in active if student["user_id"] not in picked_ids]
    lines = [f"Exercise round {round_no}: {len(picked)} of {len(active)} picked"]
    if picked:
        lines.append("")
        lines.append("Picked:")
        lines += [
            f"{student['student_no']}. {escape(student['name'])}: {escape(title)}"
            for student, title in picked
        ]
    if remaining:
        lines.append("")
        lines.append("Not picked yet:")
        lines += [
            f"{student['student_no']}. {escape(student['name'])}"
            for student in remaining
        ]
    return "\n".join(lines)
