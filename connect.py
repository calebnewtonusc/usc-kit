#!/usr/bin/env python3
"""
Connect these tools to the AI apps on this computer.

  python3 connect.py                   which apps it found
  python3 connect.py codex cursor      connect those
  python3 connect.py --remove codex    disconnect

Apps: claude-desktop, cursor, gemini, codex. It adds one entry called "school" to
the app's own settings, and keeps a copy of the old file next to it. Claude Code
has its own install, see the README.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
SERVER = str(Path(__file__).resolve().parent / "school_mcp.py")


def claude_desktop():
    if sys.platform == "darwin":
        return HOME / "Library/Application Support/Claude/claude_desktop_config.json"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", HOME / "AppData/Roaming")) / "Claude/claude_desktop_config.json"
    return HOME / ".config/Claude/claude_desktop_config.json"


FILES = {"claude-desktop": claude_desktop(), "cursor": HOME / ".cursor/mcp.json", "gemini": HOME / ".gemini/settings.json"}


def found(app):
    return bool(shutil.which("codex")) if app == "codex" else FILES[app].parent.is_dir()


def edit(file, remove):
    text = file.read_text(encoding="utf-8") if file.exists() else ""
    try:
        settings = json.loads(text) if text.strip() else {}
        servers = settings.setdefault("mcpServers", {})
        servers.pop("school", None)
    except (ValueError, AttributeError):
        sys.exit(f"{file} isn't plain JSON, so nothing was changed. Add this to its mcpServers yourself:\n"
                 + json.dumps({"school": {"command": sys.executable, "args": [SERVER]}}, indent=2))
    if not remove:
        servers["school"] = {"command": sys.executable, "args": [SERVER]}
    if text:
        shutil.copy(file, file.with_name(file.name + ".before-school"))
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    tmp.replace(file)


def main(argv):
    remove = "--remove" in argv
    apps = [a for a in argv if a != "--remove"]
    if any(a.startswith("-") or a not in (*FILES, "codex") for a in apps) or (remove and not apps):
        sys.exit(__doc__.strip())
    if not apps:
        for app in (*FILES, "codex"):
            print(f"{app:<16} {'found' if found(app) else 'not on this computer'}")
        print("\nConnect one like this: python3 connect.py codex")
        return
    for app in apps:
        if not found(app):
            sys.exit(f"{app} isn't on this computer. Install and open it once, then rerun.")
        if app == "codex":
            codex = shutil.which("codex")
            subprocess.run([codex, "mcp", "remove", "school"], capture_output=True)
            if not remove:
                subprocess.run([codex, "mcp", "add", "school", "--", sys.executable, SERVER], check=True)
        else:
            edit(FILES[app], remove)
        print(f"{'disconnected' if remove else 'connected'} {app}. Quit and reopen it.")


if __name__ == "__main__":
    main(sys.argv[1:])
