"""Safe terminal monitor that works on both UTF-8 and Windows cp1252 consoles."""
import sys
import time
from typing import Dict
from models import Junction, SignalState

# ANSI Terminal Colors
RESET = "\033[0m"
BOLD = "\033[1m"
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"
DIM = "\033[2m"


def _safe_print(text: str):
    try:
        print(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(enc, errors="replace").decode(enc, errors="replace"))


def log_event(category: str, title: str, details: Dict[str, object], color: str = CYAN):
    ts = time.strftime("%H:%M:%S")
    border = "=" * 72
    _safe_print(f"\n{color}{BOLD}+{border}+{RESET}")
    _safe_print(f"{color}{BOLD}| [{ts}] {category:<18} | {title:<41} |{RESET}")
    _safe_print(f"{color}{BOLD}+{border}+{RESET}")
    for k, v in details.items():
        val_str = str(v)
        if len(val_str) > 45:
            val_str = val_str[:42] + "..."
        _safe_print(f"{color}|{RESET} {BOLD}{str(k):<22}:{RESET} {val_str:<46} {color}|{RESET}")
    _safe_print(f"{color}{BOLD}+{border}+{RESET}")


def print_junction_board(junctions: Dict[str, Junction]):
    _safe_print(f"\n{BOLD}--- LIVE CORRIDOR SIGNAL MATRIX ---{RESET}")
    _safe_print(f"{'ID':<8} {'JUNCTION NAME':<32} {'STATE':<14} {'GREEN LANE':<12} {'TIMER / BONUS'}")
    _safe_print("-" * 86)
    for j in junctions.values():
        if j.state == SignalState.FLUSH:
            state_str = f"{GREEN}{BOLD}FLUSH (GREEN){RESET}"
            rem = max(0, int((j.flush_ends_at or 0) - time.time())) if j.flush_ends_at else j.flush_duration_sec
            timer_str = f"{j.flush_duration_sec}s flush ({rem}s left)"
        elif j.state == SignalState.RECOVERY:
            rem = max(0, int((j.recovery_ends_at or 0) - time.time()))
            state_str = f"{YELLOW}{BOLD}RECOVERY     {RESET}"
            timer_str = f"+{j.perpendicular_bonus_sec}s cross ({rem}s left)"
        else:
            state_str = f"{DIM}NORMAL       {RESET}"
            timer_str = "Standard cycle"

        vec = j.active_green_vector.value if j.active_green_vector else "AUTO"
        _safe_print(f"{j.id:<8} {j.name:<32} {state_str} {vec:<12} {timer_str}")
    _safe_print("-" * 86 + "\n")
