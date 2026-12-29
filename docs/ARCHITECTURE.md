# Architecture

AgentTracker is one Python file, about 6,100 lines, and the standard library only. There is
no package to install, no service to run, and no network call anywhere in the code.

That is a deliberate decision: the app has to work on a laptop that has never seen a
`requirements.txt`, for a user whose only tool is a free tier.

## The shape of the program

```
src/agent_tracker.py
│
├── constants + paths          APP_NAME, VERSION, DEFAULT_LIMIT_HOURS, DATA_DIR, LOGO_*..
├── helpers                    fmt, parse_name, plural, wrap_px, send_to_recycle_bin, ...
├── theme                      PALETTES (light/dark), apply_theme, init_fonts, set_scale
├── widget layer               Round, Card, Btn, Pill, Switch, RoundEntry, ScrollArea, Tooltip
├── system integration         claim_instance, set_autostart, make_shortcut, make_chime
└── class App                  the application: dashboard, sidebar, cards, edge tab, reminder
```

Everything the user sees is drawn on `tkinter.Canvas` — the rounded cards, the progress
ring, the switches, the buttons. `tkinter`'s own widgets cannot do a rounded, borderless
card, so the drawing primitives are implemented once at the top of the file and reused
everywhere.

## The data model

All state lives in one JSON file, `%APPDATA%\AgentTracker\tracker_data.json`:

| Key | What it holds |
|---|---|
| `folder` | The task folder the app watches |
| `accounts` | The list of agents, e.g. `["Claude (GenAcademy)", "Qwen (mohammad)"]` |
| `tasks` | Keyed by `<account folder>/<file name>`; holds `name`, `account`, `added`, `done`, `notes`, `checklist` |
| `clocks` | Per account: `{"started": <epoch>, "reminded": <bool>, "snooze_until": <epoch>}` |
| `current` | Which task each account is working on right now |
| `limits` | Per-account limit in hours, when it differs from the default |
| `notes` | The ideas list (`{"text": ..., "done": ...}`) |
| `agent_notes` | Per-account checklists |
| `default_limit` | The fallback limit in hours (5) |
| `theme` | `auto`, `light` or `dark` |
| `widget_on`, `widget_pinned`, `widget_pos`, `widget_size` | The edge tab |
| `pinned` | Whether the dashboard stays on top |
| `autostart` | Whether the app starts with Windows |
| `sound_on` | Whether the chime plays |
| `geometry` | Where the dashboard was the last time it was closed |
| `installed`, `last_scan`, `activity` | Bookkeeping |

`save()` writes to a temporary file and replaces the original, so a crash mid-write cannot
leave a half-written file behind.

## The state machine of an agent

`App.state(worker)` returns one of three states, and everything on screen follows from it:

| State | Meaning | What the user sees |
|---|---|---|
| `idle` | The account has no unfinished task | A grey ring, "Idle", disabled buttons |
| `working` | A clock is running | An amber ring filling up, "2h 14m left" |
| `ready` | The limit window has passed | A green ring, "Free now", the card glows |

The reminder is driven by the same clock: `check_reminders()` compares `started + limit`
against the current time for every account and fires `notify()` once per account (and never
twice within two minutes).

## The timers

| Constant | Value | What it drives |
|---|---|---|
| `TICK_SECONDS` | 15 | Countdown redraw, reminder check, theme check |
| `SCAN_MINUTES` | 10 | Rescan of the task folder |
| `SNOOZE_MINUTES` | 15 | How long a "later" reminder waits |
| `RETENTION_DAYS` | 30 | How long a deleted task can be restored |
| `DEFAULT_LIMIT_HOURS` | 5 | The default limit window |
| `INSTANCE_PORT` | 48721 | The local socket that keeps a second copy from starting |

## The edge tab

A separate `tk.Toplevel` with `overrideredirect(True)` and `-topmost`, 5 pixels wide, placed
at the right edge of the screen. It is green while any agent is free. Moving the mouse near
it slides a second, borderless window out of the screen edge with the list of agents; moving
away slides it back. It is drawn with the same canvas primitives as the dashboard, so it
follows the theme.

## The reminder

A third borderless `tk.Toplevel` in the bottom-right corner, drawn on a canvas with rounded
corners. Windows' `transparentcolor` gives the rounded corners for free. It closes itself
after a few seconds; clicking it opens the dashboard.

## Scanning and organizing

`list_files()` walks the task folder and one level down (the account folders). `scan()`
diffs that against the known tasks, and keeps a task's notes, clock and order when the file
merely moved. `organize_files()` then moves every loose file whose name contains an agent
into that agent's folder.

The naming convention is the whole trick:

```
Update website with the new portfolio - Claude (GenAcademy).url
└──────── task name ─────────┘ └── agent ┘ └ account ┘
```

`parse_name()` splits on the last ` - `, so a task name may contain dashes.

## Single instance

`claim_instance()` tries to bind `127.0.0.1:48721`. If the port is taken, the new copy sends
`show`, `ping` or `quit` to the running one and exits. That is how double-clicking the icon
again opens the dashboard of the copy that is already running, and how the installer asks a
running copy to close before it replaces the files.

## Where to add the AI features

The seams are already in place:

- `notify()` is where a model could be asked for the next instruction.
- `other_tasks()` and `current_task()` are the queue a splitter would plan over.
- `checklist()` and `store_notes()` are where a generated checklist would live.
- `organize_files()` is where a generated split would be written to disk.

None of these touch the widgets, so a feature can be added without redesigning the interface.
