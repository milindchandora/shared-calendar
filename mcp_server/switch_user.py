"""Switch which user Claude Desktop acts as (one-PC demos with two Google accounts).

Usage:  python switch_user.py A      (or B)

Reads USER_A_KEY / USER_B_KEY from mcp_server/.env.users (git-ignored) and writes the chosen
key into Claude Desktop's claude_desktop_config.json. Restart Claude Desktop afterwards.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def config_paths() -> list[Path]:
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    found = list(Path(local, "Claude-Data").glob("*/claude_desktop_config.json")) if local else []
    found += [p for p in [Path(roaming, "Claude", "claude_desktop_config.json"),
                          Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"] if p.exists()]
    return found


def read_keys() -> dict[str, str]:
    keys = {}
    for line in (HERE / ".env.users").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    return keys


def main() -> int:
    who = (sys.argv[1] if len(sys.argv) > 1 else "").upper()
    if who not in ("A", "B"):
        print(__doc__)
        return 2
    key = read_keys().get(f"USER_{who}_KEY", "")
    if not key.startswith("sk_cal_"):
        print(f"USER_{who}_KEY in mcp_server/.env.users is missing or not an sk_cal_ key.")
        return 1
    paths = config_paths()
    if not paths:
        print("Could not find claude_desktop_config.json. Open Claude Desktop > Settings > Developer > Edit Config once.")
        return 1
    for p in paths:
        cfg = json.loads(p.read_text(encoding="utf-8-sig"))
        cfg.setdefault("mcpServers", {}).setdefault("shared-calendar", {}).setdefault("env", {})["CALENDAR_API_KEY"] = key
        p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        print(f"Claude Desktop now acts as User {who}  ->  {p}")
    print("Now fully quit Claude Desktop (tray icon > Quit) and reopen it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
