"""One PenPal at a time for one library (#249): two would overwrite each other's work, and the start clears what the other
one is still reading. The operating system locks a small file in the library and releases it when PenPal ends – also after
a crash. A folder that cannot be locked (some network drives) never keeps PenPal from starting."""
import contextlib
import errno
import logging
import sys
import time
from pathlib import Path

log = logging.getLogger("penpal")
LOCK = ".penpal-open"  # left out when the library is moved or encrypted: as another file it would no longer be locked
_held: dict[Path, object] = {}  # folder → its lock file, open as long as PenPal works there


def _lock(f) -> None:
    if sys.platform == "win32":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _in_use(e: OSError) -> bool:
    return e.errno in ((errno.EACCES, errno.EDEADLK) if sys.platform == "win32" else (errno.EWOULDBLOCK,))


def take(folder: Path, wait: float = 0) -> bool:
    """This PenPal works with the library in this folder from now on. False: another PenPal does – asked again for
    `wait` seconds, it may just be closing."""
    folder, end = Path(folder).resolve(), time.monotonic() + wait
    if folder in _held:
        return True
    try:
        folder.mkdir(parents=True, exist_ok=True)
        f = open(folder / LOCK, "ab")  # noqa: SIM115 – stays open
    except OSError as e:
        log.warning("the library cannot be locked: %s", e)
        return True
    while True:
        try:
            _lock(f)
            _held[folder] = f
            return True
        except OSError as e:
            if not _in_use(e):
                log.warning("the library cannot be locked: %s", e)
                f.close()
                return True
            if time.monotonic() >= end:
                f.close()
                return False
            time.sleep(0.1)


def leave(folder: Path) -> None:
    """The library is no longer (or not after all) in this folder: nothing of the lock stays behind."""
    f = _held.pop(Path(folder).resolve(), None)
    if f:
        f.close()
        with contextlib.suppress(OSError):
            (Path(folder) / LOCK).unlink(missing_ok=True)
