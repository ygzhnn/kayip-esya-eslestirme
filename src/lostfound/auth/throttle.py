import threading
import time

MAX_FAILS = 10
WINDOW = 15 * 60

_fails: dict[tuple[str, str], list[float]] = {}
_lock = threading.Lock()


def is_blocked(key: tuple[str, str]) -> bool:
    """Son 15 dakikada çok hatalı giriş denendi mi?"""
    now = time.monotonic()
    with _lock:
        for k in [k for k, times in _fails.items() if now - times[-1] > WINDOW]:
            del _fails[k]
        return sum(now - t <= WINDOW for t in _fails.get(key, [])) >= MAX_FAILS


def add_fail(key: tuple[str, str]) -> None:
    with _lock:
        _fails[key] = [*_fails.get(key, []), time.monotonic()][-MAX_FAILS:]


def reset(key: tuple[str, str]) -> None:
    with _lock:
        _fails.pop(key, None)
