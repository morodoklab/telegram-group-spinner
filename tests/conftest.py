"""A fake Telegram: real updates go through the real app; only the network is replaced."""

import asyncio
import itertools
import json
from types import SimpleNamespace

import pytest
from telegram import Update
from telegram.request import BaseRequest

import bot
from group_spinner import db

CHAT = -100
TEACHER = 1
BOT_USER = {"id": 999, "is_bot": True, "first_name": "Spinner", "username": "TestSpinnerBot"}


def user(user_id, name=None, is_bot=False):
    return {"id": user_id, "is_bot": is_bot, "first_name": name or f"Student {user_id}"}


class FakeRequest(BaseRequest):
    def __init__(self):
        self.calls = []
        self.fail = {}  # API method -> (HTTP status, response body)
        self.message_ids = itertools.count(1000)

    @property
    def read_timeout(self):
        return 5

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **kwargs):
        name = url.rsplit("/", 1)[1]
        params = request_data.parameters if request_data else {}
        self.calls.append(SimpleNamespace(method=name, **params))
        if name in self.fail:
            status, body = self.fail[name]
            return status, json.dumps({"ok": False, **body}).encode()
        result = True
        if name == "getMe":
            result = BOT_USER
        elif name == "getChatAdministrators":
            flags = dict.fromkeys(
                "can_be_edited is_anonymous can_manage_chat can_delete_messages "
                "can_manage_video_chats can_restrict_members can_promote_members "
                "can_change_info can_invite_users can_post_stories can_edit_stories "
                "can_delete_stories".split(),
                False,
            )
            result = [{"status": "administrator", "user": user(TEACHER, "Teacher"), **flags}]
        elif name == "getChatMemberCount":
            result = 25
        elif name in ("sendMessage", "editMessageText"):
            result = {
                "message_id": params.get("message_id") or next(self.message_ids),
                "date": 0,
                "chat": {"id": params["chat_id"], "type": "supergroup"},
                "text": params["text"],
            }
        return 200, json.dumps({"ok": True, "result": result}).encode()


class Telegram:
    """Send updates to the bot and look at what it called."""

    def __init__(self):
        self.conn = db.connect(":memory:")
        self.request = FakeRequest()
        self.loop = asyncio.new_event_loop()
        self.app = bot.build_app("123:TEST", self.conn, request=self.request)
        self.loop.run_until_complete(self.app.initialize())
        self.request.calls.clear()
        self.update_ids = itertools.count(1)

    def close(self):
        self.loop.run_until_complete(self.app.shutdown())
        self.loop.close()
        self.conn.close()

    def update(self, **content):
        """Process one update and return the API calls it caused."""
        self.request.calls.clear()
        data = {"update_id": next(self.update_ids), **content}
        update = Update.de_json(data, self.app.bot)
        self.loop.run_until_complete(self.app.process_update(update))
        return list(self.request.calls)

    def message(self, sender=TEACHER, chat=CHAT, kind="message", **fields):
        chat_type = "private" if chat > 0 else "supergroup"
        base = {"message_id": 5, "date": 0, "chat": {"id": chat, "type": chat_type}}
        return self.update(**{kind: {**base, "from": user(sender), **fields}})

    def command(self, text, sender=TEACHER, **fields):
        """Send a command and return the text of the replies."""
        entity = {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
        calls = self.message(sender, text=text, entities=[entity], **fields)
        return "\n".join(c.text for c in calls if c.method == "sendMessage")

    def tap(self, data, sender, name=None, message_id=500):
        """Tap a button and return (popup text, message edits)."""
        message = {"message_id": message_id, "date": 1, "text": "x",
                   "chat": {"id": CHAT, "type": "supergroup"}}
        calls = self.update(callback_query={
            "id": "1", "from": user(sender, name), "chat_instance": "1",
            "data": data, "message": message,
        })
        popups = [c.text for c in calls if c.method == "answerCallbackQuery"]
        assert popups, "every tap must be answered"
        return popups[0], [c for c in calls if c.method == "editMessageText"]

    def join(self, *user_ids):
        self.command("/setupclass")
        for user_id in user_ids:
            self.tap("join", user_id)


@pytest.fixture
def tg():
    telegram = Telegram()
    yield telegram
    telegram.close()
