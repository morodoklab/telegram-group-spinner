<div align="center">

<img src="public/group-spinner-profile.svg" alt="Group Spinner logo" width="120">

# Group Spinner

A Telegram bot that splits a university class into random project groups and assigns exercises to random students.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Setup](#setup) · [Quick start](#quick-start) · [Commands](#commands)

</div>

## What it is

Group Spinner works inside one Telegram group, which is one class. Teachers run slash commands, and students join the class with one button. A "teacher" is any admin of the Telegram group.

Students join the class once. The bot remembers them and includes them in every project after that.

The bot speaks English and Khmer. Each class starts in English, and an admin switches it with `/language km`.

## Setup

You need Python 3.11 or later and a Telegram account.

Get [Python](https://www.python.org/downloads/). `pip` comes with it.

### 1. Create the bot in Telegram

1. Open a chat with [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a display name, such as `Group Spinner`, and a username that ends in `bot`.
3. BotFather replies with a token. Treat it like a password: anyone who has it controls your bot.

You don't need to change the bot's privacy mode.

### 2. Install

```sh
git clone https://github.com/morodoklab/telegram-group-spinner.git
cd telegram-group-spinner
python -m venv .venv
```

Activate the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- macOS and Linux: `source .venv/bin/activate`

Then install the packages with pip:

```sh
pip install -r requirements.txt
```

### 3. Add the token

Copy `.env.example` to `.env`, then put your token in it:

```
BOT_TOKEN=paste-your-token-here
```

Git ignores `.env`. Never commit it or share the token.

### 4. Run

```sh
python bot.py
```

The bot works for as long as the program is running. Press `Ctrl+C` to stop it. Run only one copy at a time with the same token.

### 5. Add the bot to the class group

1. In the Telegram group, choose **Add members** and search for your bot's username.
2. Recommended: make the bot an admin with every optional permission turned off. Telegram then reliably tells it when people enter or leave the group. The bot also works without admin rights, but it may miss those changes in large groups.
3. Send `/setupclass`.

## Quick start

Class and projects:

1. Each student taps **Join class** on the message posted by `/setupclass`.
2. A teacher sends `/newproject Mobile App Design`.
3. A teacher sends `/spin 5` to make groups of up to 5 students. Group sizes never differ by more than 1, so 23 students become 5, 5, 5, 4 and 4.
4. **Spin again** makes a new random split. **Confirm** locks the groups.

Exercises:

1. A teacher sends `/exercise Present chapter 3` to give one exercise to a random student.
2. Or a teacher sends `/exercise 1-10` to give **Exercise 1** to **Exercise 10** to different random students.
3. No student is picked again until everyone in the class has had a turn. `/exercise status` shows who was picked and who is left.
4. A teacher sends `/newsession` to start over: everyone can be picked again.

To leave out a student who is absent from a project, a teacher sends `/skip` with their student number from `/students`. Students can't skip a project themselves. The word `status` alone is reserved and can't be used as an exercise title.

## Commands

| Command | Who | What it does |
|---|---|---|
| `/setupclass` | Admins | Posts the **Join class** button. Sending it again keeps all students. |
| `/students` | Admins | Lists the class with student numbers, and marks who is skipping the current project. |
| `/remove 12` | Admins | Removes students from the class. They can tap **Join class** to return. |
| `/newproject <topic>` | Admins | Starts a project. It replaces the current project if that one isn't confirmed yet. |
| `/skip 4 7` | Admins | Leaves students out of the current project, for example when they're absent. |
| `/unskip 4 7` | Admins | Puts them back. |
| `/spin 5` | Admins | Makes draft groups of up to 5 students. Needs at least 3 students. |
| `/exercise <title>` | Admins | Gives one exercise to a random student. |
| `/exercise 1-10` | Admins | Gives Exercise 1 to Exercise 10 to different random students. |
| `/exercise status` | Admins | Shows who was picked and who is left. This word alone can't be used as an exercise title. |
| `/newsession` | Admins | Clears exercise picks so everyone can be picked again. |
| `/language` | Admins | Shows English and Khmer buttons to switch this class's language. `/language km` and `/language en` also work directly. |
| `/help`, `/start` | Everyone | Explains the steps. |

The numbers for `/remove`, `/skip` and `/unskip` come from `/students`.

## Good to know

- **People already in the group must tap Join class once.** Telegram doesn't let bots read a group's member list. After `/setupclass`, people who enter or leave the group are added or removed automatically.
- **Several bots in one group:** you may need to add the bot's username to a command, such as `/spin@YourBotUsername 5`.
- **The number on the Join class message can fall behind** when many students tap at once, because Telegram limits how often a message can be edited. Every join is still saved. Send `/students` to see the full list.
- **"The student list changed. Please spin again."** means someone joined, left, skipped or came back after the last spin.
- **Data:** everything is stored in `group_spinner.db`, next to `bot.py`. It holds Telegram group IDs, user IDs, names, project topics, groups and exercise picks. To back it up, stop the bot and copy the file. Deleting the file erases all classes.

## Tests

```sh
pytest
```

The tests don't need a token or an internet connection.

## License

[MIT](LICENSE)
