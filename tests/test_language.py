import json

import pytest

from conftest import CHAT
from group_spinner import db
from group_spinner.auth import ADMINS_ONLY
from group_spinner.class_list import NO_CLASS
from group_spinner.i18n import t


def command_calls(tg, text):
    entity = {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
    return tg.message(text=text, entities=[entity])


def menu_calls(calls):
    menus = {}
    for call in calls:
        if call.method != "setMyCommands":
            continue
        scope, commands = call.scope, call.commands
        if isinstance(scope, str):
            scope = json.loads(scope)
        if isinstance(commands, str):
            commands = json.loads(commands)
        menus[scope["type"]] = {item["command"]: item["description"] for item in commands}
    return menus


def test_language_is_english_by_default(tg):
    tg.join(11, 12, 13)
    assert db.get_language(tg.conn, CHAT) == "en"
    calls = command_calls(tg, "/language")
    sent = [c for c in calls if c.method == "sendMessage"]
    assert sent[0].text == "Current language: English. Choose a language:"
    buttons = sent[0].reply_markup["inline_keyboard"][0]
    assert [(b["text"], b["callback_data"]) for b in buttons] == [
        ("✓ English", "lang:en"),
        ("ខ្មែរ", "lang:km"),
    ]


def test_language_requires_a_class(tg):
    assert tg.command("/language km") == NO_CLASS
    assert db.get_language(tg.conn, CHAT) == "en"


def test_only_admins_can_change_the_language(tg):
    tg.join(11, 12, 13)
    assert tg.command("/language km", sender=11) == ADMINS_ONLY
    assert db.get_language(tg.conn, CHAT) == "en"


def test_unknown_language_is_rejected(tg):
    tg.join(11)
    assert tg.command("/language fr") == (
        "Please choose a language: /language en or /language km."
    )
    assert db.get_language(tg.conn, CHAT) == "en"


def test_switching_to_khmer_translates_messages_and_buttons(tg):
    tg.join(11, 12, 13)
    assert tg.command("/language km") == "ភាសាត្រូវបានកំណត់ទៅជាភាសាខ្មែរ។"
    assert db.get_language(tg.conn, CHAT) == "km"
    calls = command_calls(tg, "/language")
    sent = [c for c in calls if c.method == "sendMessage"]
    assert sent[0].text == "ភាសាបច្ចុប្បន្ន៖ ខ្មែរ។ សូមជ្រើសរើសភាសា៖"
    buttons = sent[0].reply_markup["inline_keyboard"][0]
    assert [(b["text"], b["callback_data"]) for b in buttons] == [
        ("English", "lang:en"),
        ("✓ ខ្មែរ", "lang:km"),
    ]

    calls = command_calls(tg, "/setupclass")
    sent = [c for c in calls if c.method == "sendMessage"]
    assert "<b>ចូលថ្នាក់រៀន</b>" in sent[0].text
    assert "បានចូល 3 នាក់ · ប្រហែល 24 នាក់ក្នុងក្រុមនេះ" in sent[0].text
    assert sent[0].reply_markup["inline_keyboard"][0][0]["text"] == "ចូលថ្នាក់"

    popup, edits = tg.tap("join", 14)
    assert popup == "អ្នកបានចូលហើយ។ អ្នកមិនចាំបាច់ចុចចូលម្ដងទៀតទេ។"
    assert "បានចូល 4 នាក់" in edits[0].text
    assert tg.tap("join", 14)[0] == "អ្នកស្ថិតនៅក្នុងថ្នាក់រៀននេះរួចហើយ។"

    assert "<b>បញ្ជីឈ្មោះថ្នាក់រៀន</b> (4)" in tg.command("/students")

    calls = command_calls(tg, "/newproject Topic")
    sent = [c for c in calls if c.method == "sendMessage"]
    assert "<b>គម្រោងថ្មី៖ Topic</b>" in sent[0].text
    assert "ចូលរួម 4 នាក់" in sent[0].text

    calls = command_calls(tg, "/spin 2")
    sent = [c for c in calls if c.method == "sendMessage"]
    assert "<b>ក្រុមព្រាង៖ Topic</b>" in sent[0].text
    assert "<b>ក្រុមទី 1</b>" in sent[0].text
    labels = [
        b["text"] for b in sent[0].reply_markup["inline_keyboard"][0]
    ]
    assert labels == ["បញ្ជាក់", "បង្វិលម្ដងទៀត"]

    data = sent[0].reply_markup["inline_keyboard"][0]
    popup, edits = tg.tap(data[1]["callback_data"], 1)
    assert popup == "ក្រុមថ្មីរួចរាល់ហើយ។"
    assert "<b>ក្រុមព្រាង៖ Topic</b>" in edits[0].text

    popup, edits = tg.tap(edits[0].reply_markup["inline_keyboard"][0][0]["callback_data"], 1)
    assert popup == "ក្រុមត្រូវបានកំណត់ជាចុងក្រោយហើយ។"
    assert "<b>ក្រុមចុងក្រោយ៖ Topic</b>" in edits[0].text

    text = tg.command("/exercise 1-2")
    assert "<b>លំហាត់</b>" in text
    assert "លំហាត់ទី 1:" in text and "លំហាត់ទី 2:" in text

    status = tg.command("/exercise status")
    assert "បានជ្រើសរើស 2 ក្នុងចំណោម 4 នាក់" in status
    assert "បានជ្រើសរើស៖" in status and "មិនទាន់ជ្រើសរើស៖" in status

    assert tg.command("/newsession") == (
        "វគ្គថ្មីបានចាប់ផ្ដើម។ គ្រប់គ្នាមានសិទ្ធិត្រូវបានជ្រើសរើសម្ដងទៀត។"
    )
    assert "ខ្ញុំជួយបែងចែកថ្នាក់រៀន" in tg.command("/help")


def test_switch_back_to_english(tg):
    tg.join(11, 12, 13)
    tg.command("/language km")
    assert tg.command("/language en") == "Language set to English."
    assert db.get_language(tg.conn, CHAT) == "en"
    assert tg.command("/help").startswith("I split a class into random, even project groups.")
    assert "<b>Join the class</b>" in tg.command("/setupclass")


def test_switch_updates_the_menu_for_this_chat(tg):
    tg.join(11)
    calls = command_calls(tg, "/language km")
    menus = menu_calls(calls)
    assert menus["chat"]["help"] == "បង្ហាញការណែនាំ"
    assert menus["chat_administrators"]["spin"] == "បង្កើតក្រុម៖ /spin 5"
    assert menus["chat_administrators"]["language"] == "ប្ដូរភាសារបស់បុត៖ /language km"

    menus = menu_calls(command_calls(tg, "/language en"))
    assert menus["chat"]["help"] == "Show the instructions"
    assert menus["chat_administrators"]["spin"] == "Make groups: /spin 5"


def test_language_buttons_and_popups_follow_the_language(tg):
    tg.join(11, 12, 13)
    tg.command("/newproject Topic")
    tg.command("/spin 2")
    tg.command("/language km")
    popup, edits = tg.tap("skip:1", 1)
    assert popup == "មានតែគ្រូបង្រៀនប៉ុណ្ណោះដែលអាចដកនិស្សិតចេញពីគម្រោងបាន។"
    assert edits == []
    popup, _ = tg.tap("again:1:1:", 11)
    assert popup == "មានតែអ្នកគ្រប់គ្រងក្រុមប៉ុណ្ណោះដែលអាចធ្វើបែបនេះបាន។"


def test_tapping_language_buttons_switches_and_removes_the_buttons(tg):
    tg.join(11, 12, 13)
    popup, edits = tg.tap("lang:km", 1, message_id=700)
    assert popup == "ភាសាត្រូវបានកំណត់ទៅជាភាសាខ្មែរ។"
    assert db.get_language(tg.conn, CHAT) == "km"
    assert edits[0].message_id == 700
    assert edits[0].text == "ភាសាត្រូវបានកំណត់ទៅជាភាសាខ្មែរ។"
    assert not hasattr(edits[0], "reply_markup")

    popup, edits = tg.tap("lang:en", 1, message_id=700)
    assert popup == "Language set to English."
    assert db.get_language(tg.conn, CHAT) == "en"
    assert edits[0].text == "Language set to English."
    assert not hasattr(edits[0], "reply_markup")


def test_language_buttons_are_admin_only(tg):
    tg.join(11, 12, 13)
    popup, edits = tg.tap("lang:km", 11)
    assert popup == ADMINS_ONLY
    assert edits == []
    assert db.get_language(tg.conn, CHAT) == "en"


def test_unknown_language_button_is_refused(tg):
    tg.join(11, 12, 13)
    popup, edits = tg.tap("lang:fr", 1)
    assert popup == "This is an old message"
    assert edits == []
    assert db.get_language(tg.conn, CHAT) == "en"


def test_language_button_updates_the_menu_for_this_chat(tg):
    tg.join(11)
    calls = tg.update(callback_query={
        "id": "1", "from": {"id": 1, "is_bot": False, "first_name": "Teacher"},
        "chat_instance": "1", "data": "lang:km",
        "message": {"message_id": 500, "date": 1, "text": "x",
                    "chat": {"id": CHAT, "type": "supergroup"}},
    })
    menus = menu_calls(calls)
    assert menus["chat"]["help"] == "បង្ហាញការណែនាំ"
    assert menus["chat_administrators"]["spin"] == "បង្កើតក្រុម៖ /spin 5"


@pytest.mark.parametrize("key", ["admins_only", "no_class", "size_min", "old_message"])
def test_every_key_has_a_khmer_translation(key):
    english = t("en", key)
    khmer = t("km", key)
    assert khmer and khmer != english
    assert any("\u1780" <= ch <= "\u17ff" for ch in khmer)


def test_unknown_language_falls_back_to_english():
    assert t("fr", "join_button") == "Join class"
