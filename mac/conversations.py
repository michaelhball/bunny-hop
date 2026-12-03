"""Navigation targets only. Never read conversation bodies or forward prompt text."""
import json
import os
import re
from pathlib import Path

UUID = r"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}"
ROUTES = {
    "codex": ("com.openai.codex", "codex://threads/"),
    "claude": ("com.anthropic.claudefordesktop", "claude://claude.ai/chat/"),
}


def chat_target(link):
    for app, pattern in (("codex", r"codex://threads/"), ("claude", r"(?:https|claude)://claude\.ai/chat/")):
        match = re.fullmatch(pattern + "(" + UUID + ")/?", link.strip(), re.ASCII)
        if match:
            return {"app": app, "id": match[1].lower()}
    raise ValueError("Copy the link to an existing Codex or Claude chat on your Mac.")


def recent_codex():
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    names = {}
    try:
        with (root / "session_index.jsonl").open(encoding="utf-8") as rows:
            for row in rows:
                try:
                    item = json.loads(row)
                except ValueError:
                    continue
                if not isinstance(item, dict):
                    continue
                key, title = item.get("id"), item.get("thread_name")
                if isinstance(key, str) and re.fullmatch(UUID, key) and isinstance(title, str) and title.strip():
                    names[key] = (str(item.get("updated_at", "")), title)
    except FileNotFoundError:
        pass
    return [{"id": key, "name": names[key][1]} for key in
            sorted(names, key=lambda key: names[key][0], reverse=True)[:150]]
