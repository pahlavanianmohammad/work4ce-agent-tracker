"""
AgentTracker - installer  (started by Install.bat)

* copies the program to  %LOCALAPPDATA%\\Programs\\AgentTracker
* builds a standalone AgentTracker.exe with its own logo (needs internet once, for PyInstaller);
  if that is not possible it falls back to a "Python mode" shortcut that works the same way
* creates a desktop shortcut and a Start-menu shortcut with the logo
* starts the program

`python install.py --uninstall` removes the program and the shortcuts again.
Standard library only.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback

APP_NAME = "AgentTracker"
OLD_NAME = "Agent Tracker"                  # shortcut name used by version 1.0
EXE_NAME = "AgentTracker.exe"
SCRIPT_NAME = "agent_tracker.py"
ICON_NAME = "agent_tracker_hd.ico"
VERSION_FILE = "version_info.txt"
INSTANCE_PORT = 48721                       # same port the program uses to detect a running copy

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                           "Programs", "AgentTracker")
DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AgentTracker")


def find_file(name):
    """Where a program file lives.

    In the released zip everything sits next to this script. In the repository the
    program is in ../src and the icon in ../assets, so both places are accepted.
    """
    for folder in (HERE, os.path.join(HERE, "..", "src"), os.path.join(HERE, "..", "assets")):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return os.path.join(HERE, name)


def say(text=""):
    print(text, flush=True)


# ------------------------------------------------------------------ helpers
def ask_running_copy(command=b"quit"):
    """Ask a running AgentTracker to quit (so its files can be replaced). True if it answered."""
    try:
        conn = socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1.5)
        conn.settimeout(1.5)
        conn.sendall(command)
        answered = conn.recv(8) == b"ok"
        conn.close()
        return answered
    except OSError:
        return False


def special_folder(name, fallback):
    """The real Desktop / Start-menu folder (also works when the Desktop is in OneDrive)."""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('%s')" % name],
            universal_newlines=True, timeout=60).strip()
        if out and os.path.isdir(out):
            return out
    except Exception:
        pass
    return fallback


def make_shortcut(lnk_path, target, arguments, workdir, icon):
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:AT_LNK);"
        "$s.TargetPath = $env:AT_TARGET;"
        "$s.Arguments = $env:AT_ARGS;"
        "$s.WorkingDirectory = $env:AT_WORKDIR;"
        "$s.IconLocation = $env:AT_ICON;"
        "$s.Description = 'AgentTracker';"
        "$s.Save()"
    )
    env = dict(os.environ, AT_LNK=lnk_path, AT_TARGET=target, AT_ARGS=arguments,
               AT_WORKDIR=workdir, AT_ICON=icon)
    subprocess.check_call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-Command", script], env=env)


def pythonw_path():
    """pythonw.exe = Python without a black console window."""
    candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return candidate if os.path.exists(candidate) else sys.executable


def build_exe(workdir):
    """Build the standalone .exe with PyInstaller. Returns its path, or None if anything fails."""
    say("      installing the build tool (PyInstaller)...")
    if subprocess.call([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        "pyinstaller"]) != 0:
        return None
    say("      building (this takes one to three minutes, please wait)...")
    dist = os.path.join(workdir, "dist")
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
               "--windowed", "--log-level", "WARN", "--name", "AgentTracker",
               "--icon", find_file(ICON_NAME),
               "--version-file", find_file(VERSION_FILE),
               "--distpath", dist, "--workpath", os.path.join(workdir, "work"),
               "--specpath", workdir, find_file(SCRIPT_NAME)]
    if subprocess.call(command) != 0:
        return None
    exe = os.path.join(dist, EXE_NAME)
    return exe if os.path.exists(exe) else None


def launch(command):
    """Start the program on its own, so closing this window does not close it."""
    flags = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(command, creationflags=flags if os.name == "nt" else 0, close_fds=True)


# ------------------------------------------------------------------ install
def install():
    say("=" * 60)
    say("  %s - installer" % APP_NAME)
    say("=" * 60)
    for needed in (SCRIPT_NAME, ICON_NAME, VERSION_FILE):
        if not os.path.exists(find_file(needed)):
            say("\nMissing file: %s\nPlease unzip the whole folder first, then run Install.bat again." % needed)
            return 1

    say("\n[1/4] Closing a running copy, if there is one...")
    if ask_running_copy(b"quit"):
        time.sleep(2.5)

    say("[2/4] Copying the program to:\n      %s" % INSTALL_DIR)
    os.makedirs(INSTALL_DIR, exist_ok=True)
    for name in (SCRIPT_NAME, ICON_NAME):
        shutil.copy2(find_file(name), os.path.join(INSTALL_DIR, name))
    for name in ("tracker_data.json", "new_files.log"):          # data of an older version
        old, new = os.path.join(HERE, name), os.path.join(DATA_DIR, name)
        if os.path.exists(old) and not os.path.exists(new):
            os.makedirs(DATA_DIR, exist_ok=True)
            shutil.copy2(old, new)

    say("[3/4] Making the standalone app (own logo, no Python window)...")
    installed_exe = None
    workdir = tempfile.mkdtemp(prefix="agenttracker_build_")
    try:
        built = build_exe(workdir)
        if built:
            target_exe = os.path.join(INSTALL_DIR, EXE_NAME)
            shutil.copy2(built, target_exe)
            installed_exe = target_exe
    except Exception:
        installed_exe = None
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    script_path = os.path.join(INSTALL_DIR, SCRIPT_NAME)
    icon_path = os.path.join(INSTALL_DIR, ICON_NAME)
    if installed_exe:
        target, arguments, icon, command = installed_exe, "", installed_exe + ",0", [installed_exe]
        say("      done: standalone AgentTracker.exe")
    else:
        target, arguments, icon = pythonw_path(), '"%s"' % script_path, icon_path
        command = [target, script_path]
        say("      The standalone .exe could not be built (no internet, or the build tool failed).")
        say("      No problem: installing in Python mode. It works the same.")

    say("[4/4] Creating the shortcuts...")
    home = os.path.expanduser("~")
    desktop = special_folder("Desktop", os.path.join(home, "Desktop"))
    programs = special_folder("Programs", os.path.join(
        os.environ.get("APPDATA") or home, "Microsoft", "Windows", "Start Menu", "Programs"))
    made = []
    for folder, label in ((desktop, "Desktop"), (programs, "Start menu")):
        try:
            os.makedirs(folder, exist_ok=True)
            make_shortcut(os.path.join(folder, APP_NAME + ".lnk"), target, arguments, INSTALL_DIR, icon)
            old_lnk = os.path.join(folder, OLD_NAME + ".lnk")
            if os.path.exists(old_lnk):
                os.remove(old_lnk)               # replace the shortcut of version 1.0
            made.append(label)
        except Exception:
            say("      could not create the %s shortcut" % label)
    say("      shortcuts: " + (", ".join(made) if made else "none"))

    launch(command)
    say("")
    say("=" * 60)
    say("  Installed.  AgentTracker is starting now.")
    if "Desktop" in made:
        say("  From now on, use the \"%s\" icon on your desktop." % APP_NAME)
    say("  It also starts with Windows from now on (switch it off in the sidebar).")
    say("  The first time it asks for your task folder.")
    say("  Look for the small widget on your desktop (top right).")
    say("=" * 60)
    return 0


# ---------------------------------------------------------------- uninstall
def uninstall():
    say("=" * 60)
    say("  %s - uninstall" % APP_NAME)
    say("=" * 60)
    if ask_running_copy(b"quit"):
        time.sleep(2.5)
    home = os.path.expanduser("~")
    folders = [special_folder("Desktop", os.path.join(home, "Desktop")),
               special_folder("Programs", os.path.join(home, "AppData", "Roaming", "Microsoft",
                                                       "Windows", "Start Menu", "Programs"))]
    for folder in folders:
        for name in (APP_NAME, OLD_NAME):
            lnk = os.path.join(folder, name + ".lnk")
            if os.path.exists(lnk):
                os.remove(lnk)
                say("removed shortcut: %s" % lnk)
    startup = special_folder("Startup", os.path.join(os.environ.get("APPDATA") or home, "Microsoft",
                                                     "Windows", "Start Menu", "Programs", "Startup"))
    for name in (APP_NAME, OLD_NAME):                     # the start-with-Windows shortcut
        lnk = os.path.join(startup, name + ".lnk")
        if os.path.exists(lnk):
            os.remove(lnk)
            say("removed the start-with-Windows shortcut")
    try:                                                  # the "Start with Windows" setting
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "AgentTracker")
            say("removed the 'Start with Windows' setting")
    except Exception:
        pass
    if os.path.isdir(INSTALL_DIR):
        shutil.rmtree(INSTALL_DIR, ignore_errors=True)
        say("removed the program files")
    if os.path.isdir(DATA_DIR):
        answer = input("\nAlso delete your saved data (accounts, notes, ideas)?\n"
                       "Type YES to delete it, or just press Enter to keep it: ")
        if answer.strip().upper() == "YES":
            shutil.rmtree(DATA_DIR, ignore_errors=True)
            say("removed your data")
        else:
            say("your data was kept in: %s" % DATA_DIR)
    say("\nUninstalled.")
    return 0


def main():
    try:
        return uninstall() if "--uninstall" in sys.argv else install()
    except Exception:
        say("\nSomething went wrong:\n")
        say(traceback.format_exc())
        say("Please take a photo or screenshot of this window and send it to me.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
