"""Project messages, spinning, and the draft/final group display."""

import logging
from html import escape

from telegram import InlineKeyboardMarkup, Update
from telegram.error import TelegramError

from group_spinner import db
from group_spinner.groups import check_size, make_groups
from group_spinner.i18n import t
from group_spinner.ui import button, edit, split_text, thread_of

log = logging.getLogger("group_spinner")

NO_PROJECT = t("en", "no_project")


def project_message(conn, project, lang: str = "en") -> str:
    count = len(db.participants(conn, project["id"]))
    return t(
        lang,
        "new_project_message",
        topic=escape(project["topic"]),
        taking_part=t(lang, "taking_part", count=count),
    )


def spin(conn, project, size: int | None, lang: str = "en") -> str | None:
    """Save a new random split. Return the reason if it is not possible."""
    people = db.participants(conn, project["id"])
    problem = check_size(size, len(people), lang)
    if problem is None:
        db.save_groups(conn, project["id"], size, make_groups(people, size))
    return problem


def groups_text(conn, project, lang: str = "en") -> str:
    groups = db.get_groups(conn, project["id"])
    title = t(lang, "final_groups" if project["status"] == "locked" else "draft_groups")
    lines = [
        t(lang, "groups_title", title=title, topic=escape(project["topic"])),
        t(
            lang,
            "groups_summary",
            students=sum(map(len, groups)),
            groups=len(groups),
        ),
    ]
    for number, names in enumerate(groups, start=1):
        lines += ["", f"<b>{t(lang, 'group_number', number=number)}</b>"]
        lines += [f"• {escape(name)}" for name in names]
    return "\n".join(lines)


def draft_buttons(project, earlier_ids: list[int], lang: str = "en") -> InlineKeyboardMarkup:
    """Return the draft buttons.

    A long result takes several messages. The buttons carry the IDs of the earlier
    ones, so that a later tap can update every part.
    """
    ids = ".".join(map(str, earlier_ids))

    def data(action: str) -> str:
        value = f"{action}:{project['id']}:{project['draft_no']}:{ids}"
        # Telegram allows 64 bytes. Only a result of about six messages goes over.
        return value if len(value) <= 64 else value[: -len(ids)]

    return InlineKeyboardMarkup(
        [
            [
                button(t(lang, "confirm_button"), data("confirm")),
                button(t(lang, "spin_again_button"), data("again")),
            ]
        ]
    )


async def show_groups(update: Update, context, project, old_ids: list[int], lang: str = "en") -> bool:
    """Show the groups, reusing old messages. Return False if an edit failed."""
    bot, chat_id = context.bot, update.effective_chat.id
    parts = split_text(groups_text(context.bot_data["db"], project, lang))
    ids: list[int] = []
    sent_now: list[int] = []
    complete = True
    try:
        for number, part in enumerate(parts, start=1):
            has_buttons = number == len(parts) and project["status"] == "draft"
            markup = draft_buttons(project, ids, lang) if has_buttons else None
            if number <= len(old_ids):
                message_id = old_ids[number - 1]
                complete &= await edit(bot, chat_id, message_id, part, markup)
            else:
                message = await bot.send_message(
                    chat_id,
                    part,
                    parse_mode="HTML",
                    message_thread_id=thread_of(update.effective_message),
                    reply_markup=markup,
                )
                message_id = message.message_id
                sent_now.append(message_id)
            ids.append(message_id)
    except TelegramError:
        # Do not leave a partial new result in the chat.
        for message_id in sent_now:
            try:
                await bot.delete_message(chat_id, message_id)
            except TelegramError as error:
                log.warning("Could not delete a partial result: %s", error)
        raise
    for message_id in old_ids[len(parts) :]:  # The new result needs fewer messages.
        try:
            await bot.delete_message(chat_id, message_id)
        except TelegramError as error:
            log.warning("Could not delete an old message: %s", error)
            await edit(bot, chat_id, message_id, t(lang, "see_groups_above"))
    return complete
