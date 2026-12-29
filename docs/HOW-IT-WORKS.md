# How it works

This is the day-to-day manual: what you do, and what the app does in response.

## Installing

1. Unzip the release folder. Do not run anything from inside the zip.
2. Double-click **Install.bat**. It looks for Python with tkinter, copies the program to
   `%LOCALAPPDATA%\Programs\AgentTracker`, builds a standalone `AgentTracker.exe` with its
   own logo, creates the desktop and Start-menu shortcuts, and starts the app.
3. The first time, the app asks for **the folder where your task shortcuts live**.

If the build fails (no internet, an antivirus that removes the exe), the installer falls
back to *Python mode*: same behaviour, its own icon and taskbar button, but it runs through
`pythonw.exe`.

To remove it: double-click **Uninstall.bat**. It removes the program, the shortcuts and the
start-with-Windows entry, and asks before it touches your saved data.

## The first run

Choose your task folder. Anything inside it is a task; a subfolder named after an account
holds that account's tasks. AgentTracker starts scanning every ten minutes and on `F5`.

## Naming your tasks

```
Update website with the new portfolio - Claude (GenAcademy).url
```

- the part before the last ` - ` is the **task name**,
- the part after it is the **agent and its account**.

An account is one login. `Claude (GenAcademy)` and `Claude (mohammad)` are two different
workers, and they get two different clocks.

If a file name does not follow the convention, the dashboard lists it under **needs a name**,
and offers **Fix name** (accept the guess) or **Name it…** (write it yourself).

## Organizing

**Scan & organize** (`F5`) does two things:

1. it reads the folder and files every task under a subfolder named after its account,
2. it tells you how many files were moved and how many still need a name.

Files that you moved by hand keep their notes, their clock and their place in the list.

## The agent cards

Every card shows a ring that fills up as the limit window runs out, the remaining time, the
current task, and the *next* note in orange.

| Control | What it does |
|---|---|
| **Limit 5 h** | Opens the limit window: how many hours this agent may work before it pauses. You can set it for the account or for one task only. |
| **Restart 5h** | Starts a fresh window for this agent, right now. Use it when you deliberately begin a new session. |
| **Notes** | Opens the notes window: *what happened last time* and *what to do next time*. |
| **+ Task** / **+ Agent** | Adds a checklist item to the current task, or to the whole account. |
| **Copy** | Copies the open checklist as a numbered list, ready to paste into the agent. |
| **Done** | Finishes the task: the file moves to `_removed`, the task is listed under Deleted. |
| **✕** | Removes the account from the dashboard. |

The cards are ordered by how recently you touched them, so the agents you are working on
stay at the top.

## Notes that survive

A task's notes, checklist and clock belong to the task, not to the file name. Move the file
to another account's folder and the notes come with it. Delete the file by accident and
AgentTracker still has a copy.

## The edge tab

The app lives on the right edge of your screen as a thin line. It is **green** while at
least one agent is free. Move the mouse near it and the panel slides out with every agent
and its remaining time; click an agent to open its task. Move away and it slides back, or
pin it open with **pin**.

Closing the dashboard with the X does not close the app — it only hides the window. Use
**Quit**, or `Ctrl+Q`, to stop it completely.

## The reminder

When a limit window ends:

- a soft chime (put your own `reminder.wav` in the data folder to replace it),
- a card in the bottom-right corner: the agent, the task, and the next step,
- the edge line turns green.

The card closes itself after a few seconds. Click it to open the dashboard, or **Later** to
be reminded again in fifteen minutes.

## Finishing and restoring

**Done** (or the red ✕ in the agent's list of other tasks) moves the task file into the
`_removed` folder inside your task folder and lists the task under **Deleted**.

**Restore** brings it back with its notes, for 30 days. After that the file goes to the
Windows Recycle Bin — and because AgentTracker keeps a copy of every task file, even a file
that you deleted by hand can be restored.

## Keyboard

| Key | Action |
|---|---|
| `F5` | Scan and organize |
| `Ctrl+N` | New idea |
| `F1` | About |
| `F11` | Full screen |
| `Ctrl+Q` | Quit |

## Where things are

| | |
|---|---|
| Program | `%LOCALAPPDATA%\Programs\AgentTracker` |
| Your data | `%APPDATA%\AgentTracker` — `tracker_data.json`, `profile.json`, `error.log`, `reminders.log`, `startup.log` |
| Task folder | the folder you chose |

## When something goes wrong

- **"Python with tkinter was not found"** — install Python from python.org, tick *Add
  python.exe to PATH* and keep *tcl/tk and IDLE* ticked, then run `Install.bat` again.
- **"Something went wrong"** in the app — it keeps running and writes the details to
  `%APPDATA%\AgentTracker\error.log`.
- **A widget is lying on the desktop** — you are running an old version. End `AgentTracker`
  (or `pythonw`) in the Task Manager and run `Install.bat` again.
- **It does not start with Windows** — check `shell:startup` (Win+R): the shortcut has to
  point at *your* copy of the program. The app repairs it at every start.
