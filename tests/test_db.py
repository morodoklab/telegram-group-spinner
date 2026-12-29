import sqlite3

import pytest

from group_spinner import db

CHAT = -100


@pytest.fixture
def conn():
    connection = db.connect(":memory:")
    db.create_class(connection, CHAT)
    for user_id in range(1, 6):
        db.add_student(connection, CHAT, user_id, f"Student {user_id}")
    yield connection
    connection.close()


def ids(rows):
    return [row["user_id"] for row in rows]


def spin(conn, project_id, size=2):
    people = db.participants(conn, project_id)
    db.save_groups(conn, project_id, size, [people[i : i + size] for i in range(0, len(people), size)])


def test_setting_up_a_class_again_keeps_students(conn):
    db.create_class(conn, CHAT)
    assert len(db.active_students(conn, CHAT)) == 5


def test_joining_twice_saves_one_record_and_refreshes_the_name(conn):
    assert db.add_student(conn, CHAT, 1, "New name") is False
    assert len(db.active_students(conn, CHAT)) == 5
    assert db.get_student(conn, CHAT, 1)["name"] == "New name"


def test_returning_student_keeps_their_number_and_numbers_are_not_reused(conn):
    db.deactivate_student(conn, CHAT, 5)
    db.add_student(conn, CHAT, 6, "Student 6")
    assert db.get_student(conn, CHAT, 6)["student_no"] == 6
    assert db.add_student(conn, CHAT, 5, "Student 5") is True
    assert db.get_student(conn, CHAT, 5)["student_no"] == 5


def test_numbers_are_separate_for_each_class(conn):
    db.create_class(conn, -200)
    db.add_student(conn, -200, 9, "Other")
    assert db.get_student(conn, -200, 9)["student_no"] == 1


def test_students_are_in_every_project_and_a_skip_affects_only_one(conn):
    first, replaced = db.create_project(conn, CHAT, "First")
    assert not replaced
    assert db.set_skip(conn, first, 2, True) is True
    assert db.set_skip(conn, first, 2, True) is False
    assert ids(db.participants(conn, first)) == [1, 3, 4, 5]

    second, replaced = db.create_project(conn, CHAT, "Second")
    assert replaced
    assert db.get_project(conn, CHAT, first)["status"] == "cancelled"
    assert db.current_project(conn, CHAT)["id"] == second
    assert ids(db.participants(conn, second)) == [1, 2, 3, 4, 5]


def test_inactive_students_do_not_take_part(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    db.deactivate_student(conn, CHAT, 3)
    assert ids(db.participants(conn, project_id)) == [1, 2, 4, 5]


def test_spin_replaces_all_groups(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    spin(conn, project_id)
    db.set_skip(conn, project_id, 1, True)
    spin(conn, project_id)
    project = db.get_project(conn, CHAT, project_id)
    assert (project["status"], project["draft_no"], project["group_size"]) == ("draft", 2, 2)
    assert db.get_groups(conn, project_id) == [["Student 2", "Student 3"], ["Student 4", "Student 5"]]


def test_failed_save_keeps_the_old_groups(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    spin(conn, project_id)
    before = db.get_groups(conn, project_id)
    student = db.get_student(conn, CHAT, 1)
    with pytest.raises(sqlite3.IntegrityError):
        db.save_groups(conn, project_id, 2, [[student, student]])
    assert db.get_groups(conn, project_id) == before
    assert db.get_project(conn, CHAT, project_id)["draft_no"] == 1


@pytest.mark.parametrize("change", ["join", "leave", "skip", "return"])
def test_lock_refuses_when_participants_changed(conn, change):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    db.set_skip(conn, project_id, 5, True)
    spin(conn, project_id)
    if change == "join":
        db.add_student(conn, CHAT, 6, "Student 6")
    elif change == "leave":
        db.deactivate_student(conn, CHAT, 1)
    else:
        db.set_skip(conn, project_id, 1 if change == "skip" else 5, change == "skip")
    assert db.lock_project(conn, project_id) is False
    assert db.get_project(conn, CHAT, project_id)["status"] == "draft"


def test_locked_groups_cannot_change(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    spin(conn, project_id)
    before = db.get_groups(conn, project_id)
    assert db.lock_project(conn, project_id) is True
    db.deactivate_student(conn, CHAT, 1)
    with pytest.raises(ValueError):
        spin(conn, project_id)
    assert db.get_groups(conn, project_id) == before
    assert db.current_project(conn, CHAT) is None


def test_projects_are_only_visible_in_their_own_chat(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    assert db.get_project(conn, -200, project_id) is None


def test_changing_the_chat_id_keeps_everything(conn):
    project_id, _ = db.create_project(conn, CHAT, "Topic")
    assert db.change_chat_id(conn, CHAT, -100200) is True
    assert db.change_chat_id(conn, CHAT, -100200) is False
    assert not db.class_exists(conn, CHAT)
    assert len(db.active_students(conn, -100200)) == 5
    assert db.current_project(conn, -100200)["id"] == project_id
    assert len(db.participants(conn, project_id)) == 5


def test_data_survives_a_restart(tmp_path):
    path = tmp_path / "test.db"
    first = db.connect(path)
    db.create_class(first, CHAT)
    db.add_student(first, CHAT, 1, "Dara")
    first.close()
    second = db.connect(path)
    assert ids(db.active_students(second, CHAT)) == [1]
    second.close()


def test_language_defaults_to_english_without_a_class(conn):
    assert db.get_language(conn, -999) == "en"


def test_language_is_saved_and_follows_a_chat_id_change(tmp_path):
    path = tmp_path / "test.db"
    first = db.connect(path)
    db.create_class(first, CHAT)
    assert db.get_language(first, CHAT) == "en"
    db.set_language(first, CHAT, "km")
    assert db.change_chat_id(first, CHAT, -100200) is True
    first.close()
    second = db.connect(path)
    assert db.get_language(second, -100200) == "km"
    assert len(db.active_students(second, -100200)) == 0
    second.close()


def test_old_database_gets_a_language_column(tmp_path):
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute(
        "CREATE TABLE classes (chat_id INTEGER PRIMARY KEY, created_at TEXT NOT NULL)"
    )
    raw.execute("INSERT INTO classes VALUES (?, ?)", (CHAT, "2026-01-01T00:00:00+00:00"))
    raw.commit()
    raw.close()
    conn = db.connect(path)
    assert db.get_language(conn, CHAT) == "en"
    db.set_language(conn, CHAT, "km")
    assert db.get_language(conn, CHAT) == "km"
    conn.close()


def test_unknown_language_is_rejected_by_the_database(conn):
    with pytest.raises(sqlite3.IntegrityError):
        db.set_language(conn, CHAT, "fr")

