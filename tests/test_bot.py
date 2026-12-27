import logging

import pytest

import bot
import db
from conftest import CHAT


def test_help_works_in_private_and_group(tg):
    assert "/newproject" in tg.command("/help", chat=50)
    assert "/newproject" in tg.command("/start", sender=7)


def test_other_commands_in_private_say_group_only(tg):
    assert tg.command("/spin 5", chat=50) == "This command only works in a group."


def test_anonymous_admin_is_an_admin(tg):
    group = {"id": CHAT, "type": "supergroup"}
    assert tg.command("/setupclass", sender=1087968824, sender_chat=group) != bot.ADMINS_ONLY
    channel = {"id": -555, "type": "channel"}
    assert tg.command("/setupclass", sender=136817688, sender_chat=channel) == bot.ADMINS_ONLY


def test_failed_admin_check_does_not_run_the_command(tg):
    tg.request.fail["getChatAdministrators"] = (400, {"description": "Bad Request: oops"})
    assert tg.command("/setupclass") == bot.ADMIN_CHECK_FAILED


def test_edited_command_is_not_run_again(tg):
    assert tg.command("/setupclass", kind="edited_message", edit_date=1) == ""


def test_split_text_keeps_every_line():
    text = "\n".join(f"line {i} \U0001f600" for i in range(1000))
    parts = bot.split_text(text)
    assert len(parts) > 1
    assert "\n".join(parts) == text
    assert all(len(p.encode("utf-16-le")) // 2 <= 4096 for p in parts)


def test_missing_token_exits_with_a_clear_message(monkeypatch):
    monkeypatch.setattr(bot, "load_dotenv", lambda path: None)
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="BOT_TOKEN is missing"):
        bot.main()


def test_token_is_hidden_in_logs():
    record = logging.LogRecord("x", logging.INFO, "", 0, "url/bot%s/getMe", ("1:SECRET",), None)
    assert "SECRET" not in bot.RedactingFormatter("1:SECRET").format(record)


# --- Class list ---


def test_join_once_then_already_in_class(tg):
    text = tg.command("/setupclass")
    assert "0 joined · about 24 people in this group" in text

    popup, edits = tg.tap("join", 11)
    assert popup == "You're in. You won't need to join again."
    assert "1 joined" in edits[0].text

    popup, edits = tg.tap("join", 11)
    assert popup == "You're already in this class."
    assert not edits
    assert "1 joined" in tg.command("/setupclass")


def test_count_is_shown_without_member_count_if_that_fails(tg):
    tg.request.fail["getChatMemberCount"] = (400, {"description": "Bad Request: oops"})
    assert tg.command("/setupclass").endswith("0 joined")


def test_join_is_saved_when_telegram_refuses_the_edit_and_the_answer(tg):
    tg.command("/setupclass")
    tg.request.fail["editMessageText"] = (
        429, {"description": "Too Many Requests", "parameters": {"retry_after": 9}})
    tg.request.fail["answerCallbackQuery"] = (400, {"description": "Bad Request: query is too old"})
    tg.tap("join", 11)
    assert "1. Student 11" in tg.command("/students")


def test_students_lists_escaped_names(tg):
    tg.command("/setupclass")
    tg.tap("join", 11, name="<b>Dara & Co")
    assert "1. &lt;b&gt;Dara &amp; Co" in tg.command("/students")


def test_remove_reports_changes_and_missing_numbers(tg):
    assert tg.command("/remove 1") == bot.NO_CLASS
    assert tg.command("/students") == bot.NO_CLASS
    tg.join(11, 12, 13)
    assert "for example /remove 12" in tg.command("/remove")
    text = tg.command("/remove 2 99 abc")
    assert "2. Student 12" in text
    assert "Not found: 99, abc" in text
    assert "Student 12" not in tg.command("/students")
    assert tg.command("/remove 2") == "Not found: 2"

    tg.tap("join", 12)  # Returning keeps the old number.
    assert "2. Student 12" in tg.command("/students")


def test_long_class_list_is_split(tg):
    tg.join()
    for user_id in range(100):
        tg.tap("join", 1000 + user_id, name="N" * 60)
    calls = tg.message(text="/students", entities=[{"type": "bot_command", "offset": 0, "length": 9}])
    parts = [c.text for c in calls if c.method == "sendMessage"]
    assert len(parts) == 2
    assert "\n".join(parts).count("N" * 60) == 100


ADMIN_COMMANDS = ["/setupclass", "/students", "/remove 1", "/newproject X", "/skip 1", "/unskip 1", "/spin 2"]


@pytest.mark.parametrize("command", ADMIN_COMMANDS)
def test_non_admins_cannot_use_admin_commands(tg, command):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    before = list(tg.conn.iterdump())
    assert tg.command(command, sender=11) == bot.ADMINS_ONLY
    assert list(tg.conn.iterdump()) == before


# --- Projects ---


def current_id(tg):
    return db.current_project(tg.conn, CHAT)["id"]


def test_newproject_checks(tg):
    assert tg.command("/newproject Topic") == bot.NO_CLASS
    tg.join(11)
    assert tg.command("/newproject").startswith("Please add a topic")
    assert "under 200" in tg.command("/newproject " + "x" * 201)
    assert db.current_project(tg.conn, CHAT) is None


def test_students_who_joined_once_are_in_every_project(tg):
    tg.join(11, 12, 13)
    text = tg.command("/newproject A & B")
    assert "A &amp; B" in text and "3 taking part" in text and "replaced" not in text
    tg.tap(f"skip:{current_id(tg)}", 11)
    for topic in ("Second", "Third"):
        text = tg.command(f"/newproject {topic}")
        assert "3 taking part" in text and "replaced" in text


def test_skip_button_toggles(tg):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    data = f"skip:{current_id(tg)}"
    popup, edits = tg.tap(data, 11)
    assert "You're skipping" in popup and "2 taking part" in edits[0].text
    assert "1. Student 11 (skipping this project)" in tg.command("/students")
    popup, edits = tg.tap(data, 11)
    assert "You're back" in popup and "3 taking part" in edits[0].text


def test_skip_button_refuses_outsiders_and_closed_projects(tg):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    data = f"skip:{current_id(tg)}"
    assert tg.tap(data, 77)[0] == "You're not in the class list. Tap Join class first."
    tg.command("/remove 1")
    assert tg.tap(data, 11)[0] == "You're not in the class list. Tap Join class first."
    tg.command("/newproject Another")
    assert tg.tap(data, 12)[0] == "This project is closed."


def test_skip_and_unskip_commands(tg):
    tg.join(11, 12, 13)
    assert tg.command("/skip 1") == bot.NO_PROJECT
    tg.command("/newproject Topic")
    assert "for example /skip 4 7" in tg.command("/skip")
    assert "for example /unskip 4 7" in tg.command("/unskip")
    text = tg.command("/skip 1, 2 9")
    assert "Student 11" in text and "Student 12" in text and "Not found: 9" in text
    assert "Already skipping" in tg.command("/skip 1")
    assert "Back in this project" in tg.command("/unskip 1")
    assert [s["user_id"] for s in db.participants(tg.conn, current_id(tg))] == [11, 13]


def test_tapping_a_button_refreshes_the_name(tg):
    tg.join(11)
    tg.command("/newproject Topic")
    tg.tap(f"skip:{current_id(tg)}", 11, name="New Name")
    assert "1. New Name" in tg.command("/students")


# --- Spin ---


def start(tg, count, topic="Topic"):
    tg.join(*range(11, 11 + count))
    tg.command(f"/newproject {topic}")
    return current_id(tg)


@pytest.mark.parametrize(
    "count, command, expected",
    [
        (5, "/spin", "Please add a group size, for example /spin 5."),
        (5, "/spin five", "Please add a group size, for example /spin 5."),
        (5, "/spin 1", "Group size must be at least 2."),
        (1, "/spin 1", "Group size must be at least 2."),
        (2, "/spin 2", "Only 2 taking part so far. At least 3 students are needed to make groups."),
        (5, "/spin 5", "Not possible: only 5 students are taking part, so I can't make groups of 5. "
                       "Try a size from 2 to 4."),
        (5, "/spin 10", "Not possible: only 5 students are taking part, so I can't make groups of 10. "
                        "Try a size from 2 to 4."),
    ],
)
def test_spin_checks(tg, count, command, expected):
    project_id = start(tg, count)
    assert tg.command(command) == expected
    assert db.get_groups(tg.conn, project_id) == []


def test_spin_without_a_project(tg):
    assert tg.command("/spin") == bot.NO_PROJECT


def test_spin_posts_a_draft_without_skipped_or_removed_students(tg):
    project_id = start(tg, 7, "A & B")
    tg.tap(f"skip:{project_id}", 11)
    tg.command("/remove 2")
    text = tg.command("/spin@TestSpinnerBot 3")
    assert "Draft groups: A &amp; B" in text and "5 students in 2 groups" in text
    names = [name for group in db.get_groups(tg.conn, project_id) for name in group]
    assert sorted(names) == [f"Student {n}" for n in range(13, 18)]
    assert all(name in text for name in names)


def test_failed_spin_keeps_the_draft(tg):
    project_id = start(tg, 5)
    tg.command("/spin 2")
    before = db.get_groups(tg.conn, project_id)
    for command in ("/spin", "/spin 1", "/spin 5", "/spin 10"):
        tg.command(command)
    assert db.get_groups(tg.conn, project_id) == before
    assert db.get_project(tg.conn, CHAT, project_id)["draft_no"] == 1
