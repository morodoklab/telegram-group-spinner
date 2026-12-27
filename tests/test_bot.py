import logging

import pytest

import bot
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


ADMIN_COMMANDS = ["/setupclass", "/students", "/remove 1"]


@pytest.mark.parametrize("command", ADMIN_COMMANDS)
def test_non_admins_cannot_use_admin_commands(tg, command):
    tg.join(11, 12, 13)
    before = list(tg.conn.iterdump())
    assert tg.command(command, sender=11) == bot.ADMINS_ONLY
    assert list(tg.conn.iterdump()) == before
