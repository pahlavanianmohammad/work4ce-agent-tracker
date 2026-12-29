# Changelog

## 2.0.0 — current

The version in `installer/version_info.txt` and in the code (`VERSION = "2.0.0"`).

### Added

- **One clock per agent account**, with a per-agent limit (5 h by default, any value from
  0.5 h up) and a limit that can belong to a single task instead of the whole account.
- **The edge tab**: a thin line on the right edge of the screen that glows green while an
  agent is free, with a panel that slides out on hover and can be pinned open.
- **The reminder**: a soft chime plus a card in the bottom-right corner when a limit window
  ends, naming the agent and the task waiting for it.
- **The task folder**: point the app at a folder of task shortcuts, name them
  `Task - Agent (Account)`, and press **Scan & organize** to file every task under its
  account's folder.
- **Notes and checklists** per task and per agent, with a **Copy** button that turns the open
  notes into a numbered list.
- **Done and Deleted**: finished tasks move to `_removed`, can be restored with their notes
  for 30 days, and go to the Windows Recycle Bin afterwards.
- **Ideas**: a small list of what to build next, with `Ctrl+N` to add one.
- **Light and dark themes**, following Windows automatically in *Auto* mode.
- **Start with Windows**, quiet mode, a custom `reminder.wav`, and a task-specific limit.
- **Responsive layout**: on a narrow screen the sidebar folds into a **Menu** button.

### Notes

- Standard library only. No `pip install`, no network, no account, no telemetry.
- Data lives in `%APPDATA%\AgentTracker`; the program in `%LOCALAPPDATA%\Programs\AgentTracker`.
- The first version (1.0) installed a shortcut named `Agent Tracker`; 2.0 installs it as
  `AgentTracker` and removes the old shortcut during installation.

## 1.0 — the first shape

The idea, the architecture and the first working version: one agent, one countdown, one
reminder. Everything after that grew out of using it for real.
