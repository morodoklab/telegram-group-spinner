import asyncio
import json
import logging

import httpx
import pytest
from telegram.error import NetworkError

import bot
from conftest import CHAT, user
from group_spinner import db
from group_spinner.auth import ADMIN_CHECK_FAILED, ADMINS_ONLY
from group_spinner.class_list import NO_CLASS
from group_spinner.handlers.callbacks import OLD_MESSAGE, SKIP_REMOVED
from group_spinner.projects import NO_PROJECT
from group_spinner.ui import split_text


def test_help_works_in_private_and_group(tg):
    assert "/newproject" in tg.command("/help", chat=50)
    assert "/newproject" in tg.command("/start", sender=7)


def test_other_commands_in_private_say_group_only(tg):
    assert tg.command("/spin 5", chat=50) == "This command only works in a group."


def test_anonymous_admin_is_an_admin(tg):
    group = {"id": CHAT, "type": "supergroup"}
    assert tg.command("/setupclass", sender=1087968824, sender_chat=group) != ADMINS_ONLY
    channel = {"id": -555, "type": "channel"}
    assert tg.command("/setupclass", sender=136817688, sender_chat=channel) == ADMINS_ONLY


def test_command_menu_shows_admin_commands_to_admins(tg):
    tg.loop.run_until_complete(bot.set_commands(tg.app))
    menus = {}
    for call in tg.request.calls:
        if call.method == "setMyCommands":
            scope = call.scope
            commands = call.commands
            if isinstance(scope, str):
                scope = json.loads(scope)
            if isinstance(commands, str):
                commands = json.loads(commands)
            menus[scope["type"]] = [item["command"] for item in commands]
    assert menus["default"] == ["help", "start"]
    assert menus["all_group_chats"] == ["help", "start"]
    assert menus["all_chat_administrators"] == [
        "setupclass",
        "students",
        "remove",
        "newproject",
        "skip",
        "unskip",
        "spin",
        "exercise",
        "newsession",
        "language",
        "help",
    ]


def test_failed_admin_check_does_not_run_the_command(tg):
    tg.request.fail["getChatAdministrators"] = (400, {"description": "Bad Request: oops"})
    assert tg.command("/setupclass") == ADMIN_CHECK_FAILED


def test_edited_command_is_not_run_again(tg):
    assert tg.command("/setupclass", kind="edited_message", edit_date=1) == ""


def test_split_text_keeps_every_line():
    text = "\n".join(f"line {i} \U0001f600" for i in range(1000))
    parts = split_text(text)
    assert len(parts) > 1
    assert "\n".join(parts) == text
    assert all(len(p.encode("utf-16-le")) // 2 <= 4096 for p in parts)


def test_split_text_cuts_a_line_longer_than_the_limit():
    for text in ("x" * 5000, "\U0001f600" * 3000):
        parts = split_text(text)
        assert len(parts) > 1
        assert "".join(parts) == text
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
    assert tg.command("/remove 1") == NO_CLASS
    assert tg.command("/students") == NO_CLASS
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


ADMIN_COMMANDS = [
    "/setupclass", "/students", "/remove 1", "/newproject X",
    "/skip 1", "/unskip 1", "/spin 2", "/exercise 1", "/newsession",
    "/language km",
]


@pytest.mark.parametrize("command", ADMIN_COMMANDS)
def test_non_admins_cannot_use_admin_commands(tg, command):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    before = list(tg.conn.iterdump())
    assert tg.command(command, sender=11) == ADMINS_ONLY
    assert list(tg.conn.iterdump()) == before


# --- Projects ---


def current_id(tg):
    return db.current_project(tg.conn, CHAT)["id"]


def test_newproject_checks(tg):
    assert tg.command("/newproject Topic") == NO_CLASS
    tg.join(11)
    assert tg.command("/newproject").startswith("Please add a topic")
    assert "200 characters or fewer" in tg.command("/newproject " + "x" * 201)
    assert db.current_project(tg.conn, CHAT) is None


def test_students_who_joined_once_are_in_every_project(tg):
    tg.join(11, 12, 13)
    text = tg.command("/newproject A & B")
    assert "A &amp; B" in text and "3 taking part" in text and "replaced" not in text
    tg.command("/skip 1")
    for topic in ("Second", "Third"):
        text = tg.command(f"/newproject {topic}")
        assert "3 taking part" in text and "replaced" in text


def test_students_cannot_skip_a_project_themselves(tg):
    tg.join(11, 12, 13)
    calls = tg.message(
        text="/newproject Topic", entities=[{"type": "bot_command", "offset": 0, "length": 11}]
    )
    sent = [c for c in calls if c.method == "sendMessage"]
    assert len(sent) == 1 and not hasattr(sent[0], "reply_markup")

    # The button on a message from an earlier version changes nothing.
    before = list(tg.conn.iterdump())
    assert tg.tap(f"skip:{current_id(tg)}", 11) == (SKIP_REMOVED, [])
    assert list(tg.conn.iterdump()) == before


def test_skip_and_unskip_commands(tg):
    tg.join(11, 12, 13)
    assert tg.command("/skip 1") == NO_PROJECT
    tg.command("/newproject Topic")
    assert "for example /skip 4 7" in tg.command("/skip")
    assert "for example /unskip 4 7" in tg.command("/unskip")
    text = tg.command("/skip 1, 2 9")
    assert "Student 11" in text and "Student 12" in text and "Not found: 9" in text
    assert "1. Student 11 (skipping this project)" in tg.command("/students")
    assert "Already skipping" in tg.command("/skip 1")
    assert "Back in this project" in tg.command("/unskip 1")
    assert [s["user_id"] for s in db.participants(tg.conn, current_id(tg))] == [11, 13]


def test_tapping_a_button_refreshes_the_name(tg):
    tg.join(11)
    tg.tap("join", 11, name="New Name")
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
    assert tg.command("/spin") == NO_PROJECT


def test_spin_posts_a_draft_without_skipped_or_removed_students(tg):
    project_id = start(tg, 7, "A & B")
    tg.command("/skip 1")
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


# --- Spin again and Confirm ---

CHANGED = "The student list changed. Please spin again."


def status(tg, project_id):
    return db.get_project(tg.conn, CHAT, project_id)["status"]


def test_spin_again_then_confirm(tg):
    project_id = start(tg, 10)
    tg.command("/spin 3")
    popup, edits = tg.tap(f"again:{project_id}:1:", 1, message_id=600)
    assert popup == "New groups are ready."
    assert edits[0].message_id == 600
    labels = [b["callback_data"] for b in edits[0].reply_markup["inline_keyboard"][0]]
    assert labels == [f"confirm:{project_id}:2:", f"again:{project_id}:2:"]

    groups = db.get_groups(tg.conn, project_id)
    popup, edits = tg.tap(labels[0], 1, message_id=600)
    assert status(tg, project_id) == "locked"
    assert "Final groups" in edits[0].text
    assert not hasattr(edits[0], "reply_markup")

    # Nothing can change locked groups.
    assert tg.tap(labels[1], 1)[0] == OLD_MESSAGE
    assert tg.command("/spin 2") == NO_PROJECT
    tg.command("/remove 1")
    tg.tap(labels[0], 1)
    assert db.get_groups(tg.conn, project_id) == groups


def test_old_buttons_do_nothing(tg):
    project_id = start(tg, 5)
    tg.command("/spin 2")
    tg.command("/spin 3")
    before = list(tg.conn.iterdump())
    for action in ("confirm", "again"):
        popup, edits = tg.tap(f"{action}:{project_id}:1:", 1)
        assert popup == OLD_MESSAGE and not edits
    assert list(tg.conn.iterdump()) == before

    tg.command("/newproject Another")
    assert tg.tap(f"confirm:{project_id}:2:", 1)[0] == OLD_MESSAGE
    assert status(tg, project_id) == "cancelled"


def test_non_admins_cannot_use_admin_buttons(tg):
    project_id = start(tg, 5)
    tg.command("/spin 2")
    before = list(tg.conn.iterdump())
    for action in ("confirm", "again"):
        assert tg.tap(f"{action}:{project_id}:1:", 11) == (ADMINS_ONLY, [])
    assert list(tg.conn.iterdump()) == before


@pytest.mark.parametrize("change", ["join", "leave", "skip", "return"])
def test_confirm_refuses_when_the_list_changed(tg, change):
    project_id = start(tg, 6)
    tg.command("/skip 6")
    tg.command("/spin 2")
    if change == "join":
        tg.tap("join", 50)
    elif change == "leave":
        tg.command("/remove 1")
    else:
        tg.command("/skip 1" if change == "skip" else "/unskip 6")
    assert tg.tap(f"confirm:{project_id}:1:", 1) == (CHANGED, [])
    assert status(tg, project_id) == "draft"
    tg.tap(f"again:{project_id}:1:", 1)
    tg.tap(f"confirm:{project_id}:2:", 1)
    assert status(tg, project_id) == "locked"


def test_spin_again_repeats_the_size_checks(tg):
    project_id = start(tg, 5)
    tg.command("/spin 4")
    before = db.get_groups(tg.conn, project_id)
    tg.command("/skip 1")
    popup, edits = tg.tap(f"again:{project_id}:1:", 1)
    assert popup.startswith("Not possible: only 4 students") and not edits
    assert db.get_groups(tg.conn, project_id) == before


def test_confirm_can_be_retried_if_the_edit_failed(tg):
    project_id = start(tg, 5)
    tg.command("/spin 2")
    tg.request.fail["editMessageText"] = (400, {"description": "Bad Request: oops"})
    assert "Tap Confirm again" in tg.tap(f"confirm:{project_id}:1:", 1)[0]
    tg.request.fail.clear()
    assert "Final groups" in tg.tap(f"confirm:{project_id}:1:", 1)[1][0].text


def test_long_results_update_every_message(tg):
    tg.join()
    for user_id in range(100):
        tg.tap("join", 1000 + user_id, name="N" * 60)
    tg.command("/newproject Topic")
    calls = tg.message(
        text="/spin 5", entities=[{"type": "bot_command", "offset": 0, "length": 5}]
    )
    sent = [c for c in calls if c.method == "sendMessage"]
    assert len(sent) == 2
    assert not hasattr(sent[0], "reply_markup")
    confirm, again = sent[1].reply_markup["inline_keyboard"][0]
    assert all(len(b["callback_data"].encode()) <= 64 for b in (confirm, again))

    first_id = int(again["callback_data"].split(":")[3])
    _, edits = tg.tap(again["callback_data"], 1, message_id=first_id + 1)
    assert [e.message_id for e in edits] == [first_id, first_id + 1]
    data = edits[1].reply_markup["inline_keyboard"][0][0]["callback_data"]
    _, edits = tg.tap(data, 1, message_id=first_id + 1)
    assert "Final groups" in edits[0].text and len(edits) == 2
    assert not any(hasattr(e, "reply_markup") for e in edits)


def test_unexpected_errors_still_answer_the_tap(tg):
    assert "Something went wrong" in tg.tap("unknown", 1)[0]


def test_failed_long_spin_removes_the_partial_result(tg, monkeypatch):
    tg.join()
    for user_id in range(100):
        tg.tap("join", 1000 + user_id, name="N" * 60)
    tg.command("/newproject Topic")
    bot_class = type(tg.app.bot)
    original = bot_class.send_message
    attempts = []
    first_ids = []

    async def flaky(bot, *args, **kwargs):
        attempts.append(1)
        if len(attempts) == 2:
            raise NetworkError("connection lost")
        message = await original(bot, *args, **kwargs)
        first_ids.append(message.message_id)
        return message

    monkeypatch.setattr(bot_class, "send_message", flaky)
    entity = {"type": "bot_command", "offset": 0, "length": 5}
    calls = tg.message(text="/spin 5", entities=[entity])
    assert len(attempts) == 2
    deleted = [c for c in calls if c.method == "deleteMessage"]
    assert [c.message_id for c in deleted] == first_ids


# --- Automatic class list updates ---


def member_change(tg, person, old, new):
    def member(status):
        extra = {"until_date": 0} if status == "kicked" else {}
        if status in ("restricted_in", "restricted_out"):
            flags = ("can_send_messages can_send_audios can_send_documents can_send_photos "
                     "can_send_videos can_send_video_notes can_send_voice_notes can_send_polls "
                     "can_send_other_messages can_add_web_page_previews can_change_info "
                     "can_invite_users can_pin_messages can_manage_topics can_edit_tag "
                     "can_react_to_messages").split()
            extra = {"until_date": 0, "is_member": status == "restricted_in",
                     **dict.fromkeys(flags, False)}
            status = "restricted"
        return {"status": status, "user": person, **extra}

    tg.update(chat_member={
        "chat": {"id": CHAT, "type": "supergroup"}, "from": user(1), "date": 0,
        "old_chat_member": member(old), "new_chat_member": member(new),
    })


def active_ids(tg):
    return [s["user_id"] for s in db.active_students(tg.conn, CHAT)]


def test_new_people_are_added_once_through_both_updates(tg):
    tg.join(11)
    tg.message(20, new_chat_members=[user(20), user(21), user(99, is_bot=True)])
    member_change(tg, user(20), "left", "member")
    member_change(tg, user(98, is_bot=True), "left", "member")
    assert active_ids(tg) == [11, 20, 21]


def test_people_who_leave_are_deactivated_through_either_update(tg):
    tg.join(11, 12, 13, 14)
    tg.message(11, left_chat_member=user(11))
    member_change(tg, user(11), "member", "left")
    member_change(tg, user(12), "member", "kicked")
    member_change(tg, user(13), "restricted_in", "restricted_out")
    assert active_ids(tg) == [14]
    member_change(tg, user(11), "left", "member")
    assert "1. Student 11" in tg.command("/students")


def test_other_member_changes_do_not_bring_back_a_removed_student(tg):
    tg.join(11, 12)
    tg.command("/remove 1")
    member_change(tg, user(11), "member", "restricted_in")
    assert active_ids(tg) == [12]


def test_nothing_is_saved_in_groups_without_a_class(tg):
    tg.message(20, new_chat_members=[user(20)])
    tg.message(20, left_chat_member=user(20))
    member_change(tg, user(20), "left", "member")
    assert not db.class_exists(tg.conn, CHAT)
    assert active_ids(tg) == []


def test_locked_groups_stay_when_a_student_leaves(tg):
    project_id = start(tg, 5)
    tg.command("/spin 2")
    tg.tap(f"confirm:{project_id}:1:", 1)
    groups = db.get_groups(tg.conn, project_id)
    tg.message(11, left_chat_member=user(11))
    assert db.get_groups(tg.conn, project_id) == groups


def test_becoming_a_supergroup_keeps_the_class_and_project(tg):
    project_id = start(tg, 5)
    new_chat = -1001234
    tg.message(1, migrate_to_chat_id=new_chat)
    tg.message(1, chat=new_chat, migrate_from_chat_id=CHAT)
    assert db.current_project(tg.conn, new_chat)["id"] == project_id
    assert "5 students in 3 groups" in tg.command("/spin 2", chat=new_chat)


# --- Connection problems ---


@pytest.mark.parametrize(
    "error, failures, attempts, works",
    [
        (httpx.ConnectError, 2, 3, True),
        (httpx.ConnectTimeout, 1, 2, True),
        (httpx.ConnectError, 9, 3, False),
        (httpx.ReadTimeout, 1, 1, False),  # Telegram may have received this one.
        (httpx.ReadError, 1, 1, False),
    ],
)
def test_only_failed_connections_are_retried(monkeypatch, error, failures, attempts, works):
    calls = []

    async def send(self, *args, **kwargs):
        calls.append(1)
        if len(calls) <= failures:
            raise error("failed")
        return httpx.Response(200, content=b"{}")

    monkeypatch.setattr(httpx.AsyncClient, "request", send)
    monkeypatch.setattr(bot.RetryingRequest, "WAIT_SECONDS", 0)

    async def run():
        request = bot.RetryingRequest()
        await request.initialize()
        try:
            return await request.do_request("https://example.invalid", "POST")
        finally:
            await request.shutdown()

    if works:
        assert asyncio.run(run()) == (200, b"{}")
    else:
        with pytest.raises(NetworkError):
            asyncio.run(run())
    assert len(calls) == attempts
