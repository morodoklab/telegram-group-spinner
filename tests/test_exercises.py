import re

import pytest

from conftest import CHAT, user
from group_spinner import db
from group_spinner.class_list import NO_CLASS
from group_spinner.exercises import NO_STUDENTS, assign_exercises
from group_spinner.handlers.commands import INVALID_RANGE


def ids_in(text):
    return re.findall(r"tg://user\?id=(\d+)", text)


def test_exercise_only_works_in_groups(tg):
    assert tg.command("/exercise 1", chat=50) == "This command only works in a group."


def test_exercise_requires_a_class(tg):
    for command in ("/exercise Present chapter 3", "/exercise 1-2", "/exercise status"):
        assert tg.command(command) == NO_CLASS


def test_exercise_with_empty_class(tg):
    tg.command("/setupclass")
    for command in ("/exercise Present chapter 3", "/exercise 1-2", "/exercise status"):
        assert tg.command(command) == NO_STUDENTS


def test_single_title_validation(tg):
    tg.join(11, 12, 13)
    assert tg.command("/exercise") == (
        "Please add an exercise title, for example /exercise Present chapter 3."
    )
    assert tg.command("/exercise " + "x" * 201) == "Please keep the title to 200 characters or fewer."
    assert db.exercise_round(tg.conn, CHAT) == 0
    text = tg.command("/exercise " + "x" * 200)
    assert f"<b>Exercise: {'x' * 200}</b>" in text
    assert db.exercise_round(tg.conn, CHAT) == 1


def test_single_exercise_mentions_one_student(tg):
    tg.join(11, 12, 13)
    text = tg.command("/exercise Present chapter 3")
    ids = ids_in(text)
    assert len(ids) == 1 and ids[0] in {"11", "12", "13"}
    user_id = int(ids[0])
    assert text == (
        "<b>Exercise: Present chapter 3</b>\n"
        f'<a href="tg://user?id={user_id}">Student {user_id}</a>, '
        "this exercise is yours."
    )
    rows = db.exercise_picks(tg.conn, CHAT, 1)
    assert [(row["user_id"], row["title"]) for row in rows] == [
        (user_id, "Present chapter 3")
    ]


def test_names_and_titles_are_escaped(tg):
    tg.command("/setupclass")
    tg.tap("join", 11, name="<b>Dara & Co")
    text = tg.command("/exercise <b>Midterm & Final")
    assert "<b>Exercise: &lt;b&gt;Midterm &amp; Final</b>" in text
    assert '<a href="tg://user?id=11">&lt;b&gt;Dara &amp; Co</a>' in text


def test_range_assigns_numbered_exercises_to_distinct_students(tg):
    tg.join(11, 12, 13, 14, 15)
    text = tg.command("/exercise 1-3")
    lines = text.splitlines()
    assert lines[0] == "<b>Exercises</b>"
    ids = ids_in(text)
    assert len(ids) == 3 and len(set(ids)) == 3
    for number, line in zip((1, 2, 3), lines[1:]):
        assert line.startswith(f'Exercise {number}: <a href="tg://user?id=')
    rows = db.exercise_picks(tg.conn, CHAT, 1)
    assert [row["title"] for row in rows] == ["Exercise 1", "Exercise 2", "Exercise 3"]
    assert len({row["user_id"] for row in rows}) == 3


def test_range_uses_given_start_and_end(tg):
    tg.join(11, 12, 13, 14, 15)
    text = tg.command("/exercise 3-5")
    titles = [line.split(":", 1)[0] for line in text.splitlines()[1:]]
    assert titles == ["Exercise 3", "Exercise 4", "Exercise 5"]


@pytest.mark.parametrize("range_text", ["10-1", "0-3"])
def test_invalid_range_is_rejected(tg, range_text):
    tg.join(11, 12, 13)
    assert tg.command(f"/exercise {range_text}") == INVALID_RANGE
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []


@pytest.mark.parametrize(
    "range_text",
    [
        "1-" + "9" * 4080,
        "1" + "0" * 250 + "-" + "1" + "0" * 250 + "1",
    ],
)
def test_range_numbers_that_make_too_long_titles_are_rejected(tg, range_text):
    tg.join(11, 12, 13)
    assert tg.command(f"/exercise {range_text}") == "Please keep the title to 200 characters or fewer."
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []


def test_failed_announcement_rolls_back_the_picks(tg):
    tg.join(11, 12, 13)
    tg.request.fail["sendMessage"] = (400, {"description": "Bad Request: oops"})
    tg.command("/exercise Present chapter 3")
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []
    tg.request.fail.clear()
    text = tg.command("/exercise Present chapter 3")
    assert len(ids_in(text)) == 1
    assert db.exercise_round(tg.conn, CHAT) == 1
    assert len(db.exercise_picks(tg.conn, CHAT, 1)) == 1


def test_assign_exercises_rejects_more_titles_than_students(tg):
    tg.join(11, 12)
    with pytest.raises(ValueError, match="Not enough active students"):
        assign_exercises(tg.conn, CHAT, ["Exercise 1", "Exercise 2", "Exercise 3"])
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []


def test_range_larger_than_class_saves_nothing(tg):
    tg.join(11, 12, 13)
    assert tg.command("/exercise 1-4") == (
        "There are only 3 students in the class, so I can't assign 4 different students."
    )
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []


def test_everyone_picked_once_before_new_round(tg):
    tg.join(11, 12, 13, 14, 15)
    first = ids_in(tg.command("/exercise 1-3"))
    fourth = ids_in(tg.command("/exercise 4"))
    fifth = ids_in(tg.command("/exercise 5"))
    assert len(first) == 3 and len(set(first)) == 3
    assert len(fourth) == 1 and fourth[0] not in first
    last = fifth[0]
    assert last not in first and last != fourth[0]
    assert set(first + fourth + fifth) == {"11", "12", "13", "14", "15"}
    assert db.exercise_round(tg.conn, CHAT) == 1

    next_id = ids_in(tg.command("/exercise 6"))[0]
    assert next_id != last
    assert db.exercise_round(tg.conn, CHAT) == 2
    assert len(db.exercise_picks(tg.conn, CHAT, 2)) == 1


def test_one_student_class_can_be_picked_again_next_round(tg):
    tg.join(11)
    assert ids_in(tg.command("/exercise First")) == ["11"]
    assert ids_in(tg.command("/exercise Second")) == ["11"]
    assert db.exercise_round(tg.conn, CHAT) == 2


def test_batch_crosses_round_boundary_without_repeating(tg):
    tg.join(11, 12, 13, 14)
    tg.command("/exercise First")
    tg.command("/exercise Second")
    assert len(db.exercise_picks(tg.conn, CHAT, 1)) == 2

    batch_ids = ids_in(tg.command("/exercise 1-4"))
    assert len(batch_ids) == 4 and set(batch_ids) == {"11", "12", "13", "14"}
    assert db.exercise_round(tg.conn, CHAT) == 2
    assert len(db.exercise_picks(tg.conn, CHAT, 1)) == 4
    assert len(db.exercise_picks(tg.conn, CHAT, 2)) == 2


def test_new_student_is_eligible_in_current_round(tg):
    tg.join(11, 12, 13)
    first = ids_in(tg.command("/exercise First"))
    tg.tap("join", 15, name="New Student")
    batch = ids_in(tg.command("/exercise 2-4"))
    assert len(batch) == 3 and len(set(batch)) == 3
    assert set(first + batch) == {"11", "12", "13", "15"}
    assert len(db.exercise_picks(tg.conn, CHAT, 1)) == 4


def test_removed_and_left_students_are_not_picked(tg):
    tg.join(11, 12, 13, 14)
    tg.command("/remove 1")
    tg.message(12, left_chat_member=user(12))
    text = tg.command("/exercise 1-2")
    assert set(ids_in(text)) == {"13", "14"}


def test_status_before_any_pick(tg):
    tg.join(11, 12, 13)
    assert tg.command("/exercise status") == (
        "No exercises assigned yet. 3 students in the class."
    )


def test_status_lists_picked_students_and_titles(tg):
    tg.join(11, 12, 13, 14, 15)
    tg.command("/exercise 1-2")
    text = tg.command("/exercise status")
    rows = db.exercise_picks(tg.conn, CHAT, 1)
    lines = text.splitlines()
    assert lines[0] == "2 of 5 picked"
    assert lines[1] == ""
    assert lines[2] == "Picked:"
    expected = [
        f"- <b>Student {row['user_id']}</b>: {row['title']}" for row in rows
    ]
    assert lines[3:3 + len(expected)] == expected
    picked_ids = {row["user_id"] for row in rows}
    left_start = lines.index("Not picked yet:")
    assert lines[left_start + 1:] == [
        f"- <b>Student {student['user_id']}</b>"
        for student in db.active_students(tg.conn, CHAT)
        if student["user_id"] not in picked_ids
    ]

    before = list(tg.conn.iterdump())
    assert tg.command("/exercise Status") == text
    assert list(tg.conn.iterdump()) == before


def test_status_word_only_is_reserved_as_title(tg):
    tg.join(11, 12, 13)
    text = tg.command("/exercise Status report")
    assert text.startswith("<b>Exercise: Status report</b>\n")


def test_status_excludes_a_picked_student_who_leaves(tg):
    tg.join(11, 12, 13)
    tg.command("/exercise 1-2")
    gone_row, kept_row = db.exercise_picks(tg.conn, CHAT, 1)
    gone, kept = gone_row["user_id"], kept_row["user_id"]
    student_no = db.get_student(tg.conn, CHAT, gone)["student_no"]
    tg.command(f"/remove {student_no}")

    text = tg.command("/exercise status")
    assert "1 of 2 picked" in text
    picked_section, left_section = text.split("Not picked yet:")
    assert f"Student {gone}" not in text
    assert f"<b>Student {kept}</b>: Exercise 2" in picked_section
    assert "Exercise 1" not in text
    assert f"Student {kept}" not in left_section

    tg.tap("join", gone)
    text = tg.command("/exercise status")
    assert "2 of 3 picked" in text
    assert f"<b>Student {gone}</b>: Exercise 1" in text
    assert "Not picked yet:" in text


def test_newsession_requires_a_group_and_a_class(tg):
    assert tg.command("/newsession", chat=50) == "This command only works in a group."
    assert tg.command("/newsession") == NO_CLASS


def test_newsession_clears_picks_and_keeps_the_project(tg):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    project_id = db.current_project(tg.conn, CHAT)["id"]
    tg.command("/exercise 1-3")
    assert db.exercise_round(tg.conn, CHAT) == 1

    assert tg.command("/newsession") == "New session started. Everyone is eligible again."
    assert db.exercise_round(tg.conn, CHAT) == 0
    assert db.exercise_picks(tg.conn, CHAT, 1) == []
    assert db.current_project(tg.conn, CHAT)["id"] == project_id
    assert tg.command("/exercise status") == (
        "No exercises assigned yet. 3 students in the class."
    )

    text = tg.command("/exercise 1-3")
    assert set(ids_in(text)) == {"11", "12", "13"}
    assert db.exercise_round(tg.conn, CHAT) == 1


def test_picks_survive_reopening_and_chat_id_change(tmp_path):
    path = tmp_path / "test.db"
    first = db.connect(path)
    db.create_class(first, CHAT)
    for user_id in (11, 12, 13):
        db.add_student(first, CHAT, user_id, f"Student {user_id}")
    assign_exercises(first, CHAT, ["Exercise 1", "Exercise 2"])
    assert db.change_chat_id(first, CHAT, -100200) is True
    first.close()

    second = db.connect(path)
    assert db.exercise_round(second, -100200) == 1
    rows = db.exercise_picks(second, -100200, 1)
    assert [row["title"] for row in rows] == ["Exercise 1", "Exercise 2"]
    assert db.exercise_picks(second, CHAT, 1) == []
    second.close()
