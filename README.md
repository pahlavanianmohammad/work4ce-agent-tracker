<div align="center">

<img src="assets/agent_tracker_hd.ico" width="96" height="96" alt="AgentTracker logo">

# AgentTracker

**Know the moment your agents are free again.**

English · [فارسی](README.fa.md) · [中文](README.zh-CN.md)

</div>

---

> **Have you ever had the problem of not knowing when your limit in Claude, Qwen or ChatGPT is reset, so you can continue your previous work?**
>
> Well, I have. And if you want to live free and use these great premium applications, you need somebody to remind you.

![AgentTracker dashboard](assets/screenshots/01-dashboard.png)

---

## Why AgentTracker exists

Free tiers are generous, and that is exactly the problem. You open a task on Claude, 5 minutes later the agent is paused, and the clock that tells you *when* it wakes up is buried somewhere inside a browser tab you already closed.

So you do what every serious free-tier user does: **you build a workforce.**

Five Claude accounts, five different Gmail logins. A big task arrives, and you cut it into pieces. Piece one goes to the agent on Gmail 1, piece two to the agent on Gmail 2, piece three to the agent on Gmail 3 — and while those are running, you start the next piece somewhere else. Your accounts are not accounts. **They are workers**, and they can be numerous, spread over different mailboxes, on premium accounts.

The only thing missing is a manager. You are running a workforce you cannot see.

**AgentTracker is the manager.** One clock per agent account. It counts down, it watches the task folder, and the second an agent is free again it tells you — a soft chime, a small card in the corner of the screen, and the name of the agent and the task waiting for it. Click the card and you are back inside the exact conversation you left.

### The name of the idea

I do not write *workforce* the usual way. I write it the way I write my own folder:

**WORK + 4 + CE  →  Work4CE**

*"work" plus the number 4 plus C-E.* All of my agent tasks live in that folder (`Work4ce`), and the whole idea came out of it.

Your agents are your **workforce**. AgentTracker is the one and only tracker that can manage it.

---

## What it does

| | |
|---|---|
| **One clock per agent** | Every agent account gets its own countdown. 5 hours by default, and any agent can have its own limit — 6, 7, 8, 9 hours — or a limit for one single task. |
| **The edge tab** | A thin line on the right edge of your screen. It glows **green** while at least one agent is free. Touch it and the agent panel slides out; move away and it slides back. Pin it open if you like. |
| **The reminder** | When a limit window ends: a soft chime and a card in the bottom-right corner — *who* is free and *what* it has waiting. Click it to open the dashboard. |
| **Your task folder** | Point AgentTracker at the folder where your task shortcuts live. Name them `Task - Agent (Account)` and one press of **Scan & organize** files every task under its own agent folder. |
| **Notes and checklists** | Every agent card carries a note box. `+ Task` adds a checklist item to the current task, `+ Agent` to the whole account. **Copy** turns the open notes into a numbered list, ready to paste into the agent. |
| **Done and Deleted** | **Done** moves the task file into `_removed` and lists it at the bottom of the dashboard. **Restore** brings it back with its notes for 30 days; after that it goes to the Windows Recycle Bin. The app keeps its own copy too, so even a file you deleted by accident can be recovered. |
| **Quiet by default** | Starts with Windows, opens without a window, shows only the edge tab. Dashboard, sidebar, dark and light themes, your own `reminder.wav`. |
| **Offline, always** | No account, no sync, no telemetry. Your data stays in `%APPDATA%\AgentTracker`. It never phones home. |

---

## The screens

| | |
|---|---|
| ![Dashboard](assets/screenshots/01-dashboard.png) | **The dashboard.** Sidebar on the left (task folder, default limit, settings), your agents on the right. Each card shows a progress ring, the remaining time, the current task and the next step. |
| ![Edge tab](assets/screenshots/03-edge-panel.png) | **The edge tab.** The thin line at the right edge of the screen, and the panel that slides out of it: every agent, its state, and the time left. |
| ![Reminder](assets/screenshots/06-reminder.png) | **The reminder.** The agent is free, the task is named, the next step is right there. It closes itself; click it to open the dashboard. |
| ![Limit window](assets/screenshots/04-limit-window.png) | **The limit window.** How many hours can this agent work before it pauses? Set it for the agent, or for one task only. |
| ![Compact](assets/screenshots/02-compact.png) | **The compact layout.** On a narrow screen the sidebar folds into a **Menu** button and the agents keep the whole window. |
| ![Dark theme](assets/screenshots/07-dashboard-dark.png) | **The dark theme.** It follows Windows automatically in *Auto* mode. |
| ![About](assets/screenshots/05-about.png) | **About.** Version, the brainchild line, and where your data lives. |

---

## How it works

### 1. Name your tasks

Drop a shortcut into your task folder, named:

```
Update website with the new portfolio - Claude (GenAcademy).url
```

`Task name` - `Agent` `(` `Account` `)`. AgentTracker reads that name and knows the task belongs to the account `Claude (GenAcademy)`.

If a file name is unclear, the dashboard shows it under **needs a name**: press **Fix name** to accept the guess, or **Name it…** to type it yourself.

### 2. Scan and organize

**Scan & organize** (or `F5`) reads the folder and files every task under a folder named after its account. One folder per agent, everything in its place.

### 3. Work, and let the clock run

Each agent card gets a **Limit** button — 5 h by default, 6, 7, 8, 9… if that account works differently. Press **Restart 5h** when you deliberately start a fresh window on that agent, and **Done** when the task is finished.

### 4. Get the news

When the window closes, the agent is free. AgentTracker beeps, a card appears, and you go straight back to the work you had to leave.

---

## How it was built

Once I had the idea, I sat down and designed the architecture of the application in **Python** — the language that both I and AI are perfect at. Then I built, and built, and built, and iterated, and fixed, until it became the application you are looking at. All of it thanks to the power of Python and to the amazing ability of AI to execute what we ask of it.

**My role was the owner of the idea and the verifier of the code.** Not the writer of it. Every part that went into this app I checked myself — that it is secure, that it is not doing anything malicious, that it is not wasteful or slow. Once the design was rolled out, AI did the execution and helped me build it.

So this repository is not "look what a human typed". It is **"look what a human designed, verified and shipped with AI."**

If you are a student, a freelancer, or anyone who runs several AI accounts at once: this is the app I wished existed when I started.

---

## Architecture

The whole application is one Python file with the standard library only — no pip install, no cloud, no dependencies. `tkinter` for the interface, `json` for the data, `winreg` for the startup entry, `winsound` for the chime.

```mermaid
flowchart LR
    A["Task folder<br/>(shortcuts)"] -->|scan every 10 min| B["scan()"]
    B --> C["tracker_data.json<br/>accounts · tasks · clocks · notes"]
    C --> D["Dashboard<br/>agent cards"]
    C --> E["Edge tab<br/>+ slide-out panel"]
    C --> F["Reminder check<br/>every 15 s"]
    F -->|limit window over| G["Chime + card"]
    C --> H["organize_files()<br/>one folder per agent"]
    H --> A
```

| File | What it holds |
|---|---|
| `src/agent_tracker.py` | The application: theme, widgets, dashboard, edge tab, reminder, installer hooks. Standard library only, Python 3.8+. |
| `installer/install.py` | Copies the program to `%LOCALAPPDATA%\Programs\AgentTracker`, builds a standalone `AgentTracker.exe` with PyInstaller, creates the desktop and Start-menu shortcuts. |
| `installer/Install.bat` / `Uninstall.bat` | One-click install and uninstall. |

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).

---

## Install

**The easy way.** Download the release, unzip it, double-click **Install.bat**. It builds a standalone `AgentTracker.exe` with its own logo (one to three minutes, needs internet the first time for PyInstaller) and creates a desktop shortcut. If the build fails — no internet, an antivirus blocking it — it falls back to "Python mode", which works exactly the same.

**The plain way.** Python 3.8 or newer, standard library only:

```bash
python src/agent_tracker.py
```

On the first run it asks for the folder where your task shortcuts live.

### Where things are

| | |
|---|---|
| Program | `%LOCALAPPDATA%\Programs\AgentTracker` |
| Your data | `%APPDATA%\AgentTracker` — accounts, tasks, notes, ideas, `error.log` |
| Task folder | the folder you choose |

---

## Roadmap: adding AI to AgentTracker

AgentTracker is a manager for agents. The next step is a manager that also *thinks*.

**What I want to add next**

- **An instruction model** that reads the current task, the notes and the checklists, and writes the *next instruction* for the agent — so the "Next:" line is not something you type by hand any more.
- **A task splitter.** Give it the big task and your roster of accounts, and it proposes the split: which piece goes to which agent, in which order, so the free windows are used without you thinking about it.
- **Autonomous execution.** The edge tab knows which agent is free and what it is free *for*. With the right guardrails it could pick the next piece itself, prepare the prompt, and only ask you before it hands anything over.

**What I am curious about**

- Which model should sit behind the app: a local one, a free API, or the very same accounts you are already tracking?
- How much autonomy is useful before it becomes frightening? A suggestion you approve, or a piece of work that starts by itself?
- Should the split follow a template (like the agent description) or should the model invent the pieces freely?

**Any ideas, share them with me.** Open an issue, or just write to me. This is your project too.

---

## Contributing

Contributions are welcome — ideas, bug reports, translations, and code.

1. Fork the repository and create a branch.
2. Keep it standard library only. The app must run on a clean Python with no `pip install`.
3. Test on Windows with both a wide and a narrow screen; the layout is responsive.
4. Open a pull request and describe what you changed and why.

If you want to work on the AI features above, open an issue first and tell me your idea — I would rather design it with you than hand you a half-finished plan.

---

## License

MIT — see [LICENSE](LICENSE).

---

<div align="center">

**From yours truly, Pahlavavian**

[@pahlavanianmohammad](https://github.com/pahlavanianmohammad) · [pahlavanianmohammad@gmail.com](mailto:pahlavanianmohammad@gmail.com)

*"This is my answer to your prayers on fixing the freemium world and having your work finally done, to a great extent."*

</div>
