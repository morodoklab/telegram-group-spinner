# Group Spinner

A Telegram bot that splits a university class into random, even project groups and shows the result to everyone in the class group chat.

Students join the class **once**. The bot remembers them and includes them in every project after that.

## How it works

**Once per class**

1. A teacher sends `/setupclass`. The bot posts a **Join class** button.
2. Each student taps **Join class** once.

**For every project**

1. A teacher sends `/newproject Mobile App Design`. Everyone in the class is included. To leave out someone who is absent, the teacher sends `/skip` with their student number. Students can't skip a project themselves.
2. A teacher sends `/spin 5` to make groups of **up to** 5 students. Group sizes never differ by more than 1, so 23 students become 5, 5, 5, 4 and 4.
3. **Spin again** makes a new random split. **Confirm** locks the groups.

A "teacher" is any admin of the Telegram group. One Telegram group is one class.

**For exercises (separate from projects)**

1. A teacher sends `/exercise Present chapter 3` to give one exercise to a random student.
2. Or a teacher sends `/exercise 1-10` to give **Exercise 1** to **Exercise 10** to different random students.
3. No student is picked again until everyone in the class has had a turn. `/exercise status` shows who was picked and who is left. The word `status` alone is reserved and can't be used as an exercise title.
4. A teacher sends `/newsession` to start over: everyone can be picked again.

## Setup

You need Python 3.11 or later and a Telegram account.

### 1. Create the bot in Telegram

1. Open a chat with [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a display name, such as `Group Spinner`, and a username that ends in `bot`.
3. BotFather replies with a token. Treat it like a password: anyone who has it controls your bot.

You don't need to change the bot's privacy mode.

### 2. Install

```
git clone https://github.com/morodoklab/telegram-group-spinner.git
cd telegram-group-spinner
python -m venv .venv
```

Activate the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- macOS and Linux: `source .venv/bin/activate`

Then install the packages:

```
pip install -r requirements.txt
```

### 3. Add the token

Make a copy of `.env.example` named `.env`, then put your token in it:

```
BOT_TOKEN=paste-your-token-here
```

Git ignores `.env`. Never commit it or share the token.

### 4. Run

```
python bot.py
```

The bot works for as long as this program is running. Press `Ctrl+C` to stop it. Run only one copy at a time with the same token.

### 5. Add the bot to your class group

1. In the Telegram group, choose **Add members** and search for your bot's username.
2. Recommended: make the bot an admin with every optional permission turned off. Telegram then reliably tells it when people enter or leave the group. The bot also works without admin rights, but it may miss some of those changes in large groups.
3. Send `/setupclass`.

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
| `/help`, `/start` | Everyone | Explains the steps. |

The numbers for `/remove`, `/skip` and `/unskip` come from `/students`.

## Good to know

- **People already in the group must tap Join class once.** Telegram doesn't let bots read a group's member list. After `/setupclass`, people who enter or leave the group are added or removed automatically.
- **Several bots in one group:** you may need to add the bot's username to a command, such as `/spin@YourBotUsername 5`.
- **The number on the Join class message can fall behind** when many students tap at once, because Telegram limits how often a message can be edited. Every join is still saved. Send `/students` to see the full list.
- **"The student list changed. Please spin again."** means someone joined, left, skipped or came back after the last spin.

## Data

Everything is stored in `group_spinner.db`, next to `bot.py`. It holds Telegram group IDs, user IDs, names, project topics, groups and exercise picks. To back it up, stop the bot and copy the file. Deleting the file erases all classes.

## Tests

```
pytest
```

The tests don't need a token or an internet connection.

## License

[MIT](LICENSE)
