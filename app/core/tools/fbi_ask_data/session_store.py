"""会话 ID 持久化（替代源 skill 的 chat_bi_session_id.md）。

存储位置 var/fbi_ask_data/session.json，threading.Lock 保护并发读写，1 小时过期。
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Tuple

# parents: [0]=fbi_ask_data, [1]=tools, [2]=core, [3]=app, [4]=repo_root
_REPO_ROOT = Path(__file__).resolve().parents[4]
_SESSION_DIR = _REPO_ROOT / "var" / "fbi_ask_data"
_SESSION_FILE = _SESSION_DIR / "session.json"

_LOCK = threading.Lock()


def read_session() -> Tuple[str, str]:
    """返回 (session_id, created_at)；缺失或损坏返回 ('', '')。"""
    with _LOCK:
        if not _SESSION_FILE.exists():
            return "", ""
        try:
            with open(_SESSION_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("session_id", ""), data.get("created_at", "")
        except (OSError, json.JSONDecodeError):
            return "", ""


def write_session(session_id: str) -> None:
    """原子写入 {session_id, created_at}。"""
    payload = {
        "session_id": session_id,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _LOCK:
        _SESSION_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _SESSION_FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, _SESSION_FILE)


def is_session_expired(created_at: str, expire_hours: int = 1) -> bool:
    if not created_at:
        return True
    try:
        created = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return True
    elapsed = (datetime.now() - created).total_seconds()
    return elapsed > expire_hours * 3600
