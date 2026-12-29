# Contributing

Thanks for being here. AgentTracker is small on purpose, and the bar for a change is the
same as it was for the original: **it must work on a clean Python, with nothing installed.**

## Rules

1. **Standard library only.** `tkinter`, `json`, `os`, `time`, `winsound`, `winreg` — that is
   the whole toolbox. A pull request that adds a dependency needs a very good reason, and
   the app must still start on a machine where `pip install` is not an option.
2. **Python 3.8+.** No walrus-only syntax in a hurry, no `match` statements.
3. **Windows first.** The edge tab, the startup shortcut, the Recycle Bin and the taskbar
   identity are Windows features. If you make them work elsewhere, keep them working on
   Windows.
4. **Test on a wide *and* a narrow screen.** The layout is responsive; the sidebar becomes a
   drop-down below a certain width.
5. **No data loss.** A task file may only be deleted with the user's permission, and the
   30-day restore window must keep working.

## How to contribute

1. Fork the repository, create a branch.
2. Make the change, keep it small and readable. The code is plain and commented in English;
   match that.
3. Run the app and try what you changed: `python src/agent_tracker.py`.
4. Open a pull request and describe what you changed and why.

## Reporting a bug

Open an issue and describe:

- what you did,
- what you expected,
- what happened instead,
- the contents of `%APPDATA%\AgentTracker\error.log` if the app wrote one.

A screenshot of the window helps more than a description.

## Ideas

Ideas are as welcome as code. The [roadmap](docs/ROADMAP.md) lists the AI work I want to do
next — open an issue before you start on any of it, so we can design it together instead of
me handing you a half-finished plan.

## Translations

The README exists in English, Persian and Chinese. If you want to add a language, or fix a
wording, you are welcome to do it — keep the same structure so the three stay in sync.

## License

By contributing, you agree that your contribution is licensed under the MIT license of this
repository.
