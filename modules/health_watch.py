"""
Quiet "heads-up" checks. Read-only: measures the computer and reports; never changes anything.
Each item carries a ready-made question the person can send to Pingpal with one click, so the
AI (not a script) decides what to do about it.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional

DISK_WARN_FREE_PCT = 10
DISK_INFO_FREE_PCT = 20
UPTIME_INFO_DAYS = 14
MEMORY_INFO_PCT = 90


def check_health(psutil_module: Any = None, disk_path: Optional[str] = None, now: Optional[float] = None) -> List[Dict[str, Any]]:
    try:
        psutil = psutil_module or __import__("psutil")
    except ImportError:
        return []
    items: List[Dict[str, Any]] = []

    try:
        usage = psutil.disk_usage(disk_path or os.path.abspath(os.sep))
        free_pct = 100.0 - float(usage.percent)
        free_gb = usage.free / (1024 ** 3)
        if free_pct < DISK_INFO_FREE_PCT:
            items.append({
                "id": "disk", "level": "warn" if free_pct < DISK_WARN_FREE_PCT else "info",
                "title": "Your disk is getting full" if free_pct >= DISK_WARN_FREE_PCT else "Your disk is almost full",
                "detail": f"Only {free_gb:.0f} GB ({free_pct:.0f}%) is free. Computers slow down and updates fail when the disk fills up.",
                "ask_prompt": f"My disk only has {free_pct:.0f}% free. What can I safely clear to get space back?",
            })
    except Exception:
        pass

    try:
        days = ((now if now is not None else time.time()) - psutil.boot_time()) / 86400.0
        if days >= UPTIME_INFO_DAYS:
            items.append({
                "id": "uptime", "level": "info", "title": "It's been a while since a restart",
                "detail": f"This computer hasn't restarted in {int(days)} days. A restart clears many small problems and finishes updates.",
                "ask_prompt": f"My computer hasn't been restarted in {int(days)} days. Should I restart it, and is it safe right now?",
            })
    except Exception:
        pass

    try:
        mem = psutil.virtual_memory()
        if float(mem.percent) >= MEMORY_INFO_PCT:
            items.append({
                "id": "memory", "level": "info", "title": "Memory is nearly full",
                "detail": f"{mem.percent:.0f}% of memory is in use, which can make everything feel slow.",
                "ask_prompt": "My computer is using almost all of its memory. What is using it, and what can I close?",
            })
    except Exception:
        pass

    items.sort(key=lambda i: 0 if i["level"] == "warn" else 1)
    return items
