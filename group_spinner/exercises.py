"""Random exercise selection and messages. No Telegram code."""

import random
from html import escape

from group_spinner import db
from group_spinner.i18n import t

NO_STUDENTS = t("en", "no_students")


def exercise_title(number, lang: str = "en") -> str:
    return t(lang, "exercise_title", number=number)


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


def announcement_text(pairs: list[tuple], lang: str = "en") -> str:
    if len(pairs) == 1:
        student, title = pairs[0]
        return t(
            lang,
            "exercise_single",
            title=escape(title),
            student=mention(student),
        )
    lines = [t(lang, "exercises_heading")]
    lines += [
        f"{escape(title)}: {mention(student)}" for student, title in pairs
    ]
    return "\n".join(lines)


def status_text(conn, chat_id: int, lang: str = "en") -> str:
    active = db.active_students(conn, chat_id)
    if not active:
        return t(lang, "no_students")
    round_no = db.exercise_round(conn, chat_id)
    if round_no == 0:
        return t(lang, "status_none", count=len(active))
    by_id = {student["user_id"]: student for student in active}
    picked = [
        (by_id[row["user_id"]], row["title"])
        for row in db.exercise_picks(conn, chat_id, round_no)
        if row["user_id"] in by_id
    ]
    picked_ids = {student["user_id"] for student, _ in picked}
    remaining = [student for student in active if student["user_id"] not in picked_ids]
    lines = [t(lang, "status_count", picked=len(picked), total=len(active))]
    if picked:
        lines.append("")
        lines.append(t(lang, "status_picked"))
        lines += [
            f"- <b>{escape(student['name'])}</b>: {escape(title)}"
            for student, title in picked
        ]
    if remaining:
        lines.append("")
        lines.append(t(lang, "status_not_picked"))
        lines += [f"- <b>{escape(student['name'])}</b>" for student in remaining]
    return "\n".join(lines)
