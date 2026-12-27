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
