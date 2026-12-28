"""Encryption at rest (DSGVO Art. 32): everything PenPal stores about pupils can be kept encrypted.

* AES-256-GCM (library `cryptography`), one random data key.
* The key lives in the config folder (readable only for this user account) – NOT next to the data, so a copy of
  the data folder (USB stick, cloud sync, backup) is unreadable without it. A key is never deleted or written over:
  when another one takes its place, it stays next to it (data-<time>.key) and still opens what it once locked (#240).
* Reading recognises both encrypted and plain files, so data can be switched over at any time and nothing is
  left half-converted. Writing encrypts while encryption is switched on.
* Pictures and documents are decrypted in memory only – no plain temporary files.
* Exports (Word, PDF, Excel, print) stay readable: they are meant to be handed out.
"""

import errno
import io
import itertools
import os
import time
from pathlib import Path

from . import config, instance

MAGIC = b"PPENC1\n"
_cache: dict = {}


def _key_file() -> Path:
    return config.config_dir() / "data.key"


def _is_key(data: bytes) -> bool:
    return len(data) == 32


def _keys() -> list[bytes | None]:
    """The key in use first (None: not there), then those another one took the place of."""
    if "keys" not in _cache:
        def read(f):
            data = f.read_bytes() if f.exists() else b""
            return data if _is_key(data) else None
        _cache["keys"] = [read(_key_file()), *filter(None, map(read, sorted(config.config_dir().glob("data-*.key"))))]
    return _cache["keys"]


def has_key() -> bool:
    try:
        return _is_key(_key_file().read_bytes())
    except FileNotFoundError:
        return False


def enabled() -> bool:
    return bool(config.load().get("encrypt")) and has_key()


def _key() -> bytes:
    if _keys()[0] is None:
        raise FileNotFoundError("the key for the encrypted data is not on this computer")
    return _keys()[0]


def _put_key(data: bytes) -> None:
    """The key in use from now on. What lay in its place is copied aside first – at every moment both are safe."""
    f = _key_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and f.read_bytes() != data:
        aside = f.with_name(f"data-{time.time_ns()}.key")
        config.write_safely(aside, f.read_bytes(), private=True)
    config.write_safely(f, data, private=True)
    _cache.clear()


def create_key() -> None:
    if not has_key():
        _put_key(os.urandom(32))


def encrypt(data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(_key()).encrypt(nonce, data, None)


def _open(key: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    body = data[len(MAGIC):]
    return AESGCM(key).decrypt(body[:12], body[12:], None)


def decrypt(data: bytes) -> bytes:
    if not data.startswith(MAGIC):
        return data  # plain file (written before encryption was switched on)
    from cryptography.exceptions import InvalidTag
    keys = [k for k in _keys() if k]
    for k in keys[:-1]:
        try:
            return _open(k, data)
        except InvalidTag:
            continue
    return _open(keys[-1] if keys else _key(), data)


def is_encrypted(path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


# ------------------------------------------------------------------ the one way PenPal reads and writes its data

def read_bytes(path) -> bytes:
    return decrypt(Path(path).read_bytes())


class KeyMissing(Exception):
    """The library is encrypted and its key is not here: nothing is saved, neither readable nor under another key (#240)."""


def write_bytes(path, data: bytes) -> None:
    """Whole or not at all, through to the disk – a power cut leaves the file as it was or as it should be (#31, #240)."""
    from . import library
    if key_missing(library.root()):
        raise KeyMissing("KeyMissing")
    data = encrypt(data) if enabled() else data  # before opening: a failure here leaves the old file as it is
    if Path(path).suffix != ".tmp":
        return config.write_safely(path, data)
    with open(path, "wb") as f:  # the caller puts it in its place itself
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def read_text(path, encoding: str = "utf-8", errors: str = "strict") -> str:
    return read_bytes(path).decode(encoding, errors)


def write_text(path, text: str, encoding: str = "utf-8") -> None:
    write_bytes(path, text.encode(encoding))


def open_image(path):
    from PIL import Image
    return Image.open(io.BytesIO(read_bytes(path)))


def save_image(img, path, fmt: str = "JPEG", **kw) -> None:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    write_bytes(path, buf.getvalue())


def copy_in(src, target) -> None:
    """Store a file the teacher brought in (photo, document) – encrypted if switched on."""
    write_bytes(target, read_bytes(src))  # decrypt first: the source may already be one of PenPal's own files


# ------------------------------------------------------------------ switching the whole library over

EXPORT_DIRS = {"results", "Texte", "Druck", "Rueckmeldung", "Protokoll"}  # handed-out files (also the tester report) stay readable


def _data_files(root: Path):
    """Every stored file that is (or could be) encrypted – not what was handed out, not what is just being written."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in EXPORT_DIRS]
        yield from (Path(folder) / n for n in names if not n.endswith((".tmp", ".conv")) and n != instance.LOCK)


def key_missing(root: Path) -> bool:
    """Is the library encrypted and its key not on this computer (new installation, other computer)? Told by the files
    themselves. Asked with every state of the window, so they are only looked at again when a key or the folder changed."""
    if config.load().get("encrypt") and not has_key():
        return True
    now = (str(root), [(f.name, f.stat().st_mtime_ns) for f in sorted(config.config_dir().glob("data*.key"))])
    if _cache.get("missing", (None,))[0] != now:
        _cache.pop("keys", None)
        _cache["missing"] = (now, _look_for_locked(root))
    return _cache["missing"][1]


def _look_for_locked(root: Path) -> bool:
    if not any(_keys()):
        return any(map(is_encrypted, _candidates(root)))
    # a key is here: does it belong to this library? One readable class is enough – what else cannot be read (damaged,
    # locked with another key) is named to the teacher and does not block the rest
    locked, others = False, 0
    for f in _candidates(root):
        is_class = f.name == "class.json"
        if not is_encrypted(f):
            if is_class:
                return False
        elif _opens(f, _keys()):
            return False
        else:
            locked, others = locked or is_class, others + (not is_class)
            if others >= 5:
                break
    return locked


def _candidates(root: Path):
    return itertools.chain(root.glob("*/class.json"), _data_files(root))  # the classes first: small, and always there


def _opens(f: Path, keys: list) -> bool:
    raw = f.read_bytes()
    for k in filter(None, keys):
        try:
            _open(k, raw)
            return True
        except Exception:  # noqa: BLE001 – another key, or a damaged file
            continue
    return False


def any_file(root: Path, encrypted: bool) -> bool:
    """Is there an encrypted (or a readable) stored file? Stops at the first one, reads only the first bytes."""
    return any(is_encrypted(f) == encrypted for f in _candidates(root))


def convert_all(root: Path, encrypt_now: bool, progress=None, lock=None) -> tuple[int, list[str]]:
    """Encrypt (or decrypt) every stored file of the library. Returns (files changed, files that failed). Each file is
    switched under the library's lock, so a save happening at the same moment is never lost. Files locked with an
    earlier key get the one in use: the key the teacher saves then opens everything."""
    import contextlib
    lock = lock or contextlib.nullcontext()
    if encrypt_now:
        create_key()
    several = len([k for k in _keys() if k]) > 1
    for f in root.rglob("*.conv"):  # left by a power cut; the file itself is still there
        if f.with_name(f.name[:-len(".conv")]).exists():
            f.unlink()
    files = list(_data_files(root))
    n, failed = 0, []
    for i, f in enumerate(files):
        with lock:
            try:
                raw = f.read_bytes()
                if raw.startswith(MAGIC) == encrypt_now and not (encrypt_now and several and not _opens(f, [_key()])):
                    continue
                data = decrypt(raw)
                config.write_safely(f, encrypt(data) if encrypt_now else data, part=".conv")
                n += 1
            except FileNotFoundError:
                if f.exists():
                    failed.append(str(f.relative_to(root)))  # else deleted meanwhile
            except Exception as e:
                if isinstance(e, OSError) and e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
                    raise  # drive full: the next ones would fail as well – the next start goes on
                failed.append(str(f.relative_to(root)))
        if progress:
            progress(i + 1, len(files))
    return n, failed


def export_key(dest_dir: str) -> str:
    """A copy of the key for safekeeping (without it encrypted data cannot be read). Another key saved there before
    is kept."""
    n, target = 2, Path(dest_dir) / "PenPal-Schluessel.key"
    while target.exists() and target.read_bytes() != _key():
        target = target.with_name(f"PenPal-Schluessel ({n}).key")
        n += 1
    config.write_safely(target, _key())
    return str(target)


def import_key(path: str, root: Path | None = None) -> bool:
    """Load a saved key – only if it really opens stored data (a wrong key would make everything unreadable). True: it
    took the place of another key, which stays next to it."""
    from cryptography.exceptions import InvalidTag
    data = Path(path).read_bytes()
    if not _is_key(data):
        raise ValueError("not a PenPal key")
    locked = 0
    for f in filter(is_encrypted, _candidates(root) if root else []):
        if _opens(f, [data]):
            break
        locked += 1
        if locked >= 200:  # a large library is not read through to the end for a key that does not fit
            raise InvalidTag
    else:
        if locked:
            raise InvalidTag
    before = _keys()[0]
    _put_key(data)
    return before not in (None, data)


# ------------------------------------------------------------------ backups to take away (USB stick)

def lock_with_password(data: bytes, password: str) -> bytes:
    """A backup protected by a password (scrypt + AES-GCM) – can be opened on any computer with PenPal."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    salt, nonce = os.urandom(16), os.urandom(12)
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())
    return b"PPPWD1\n" + salt + nonce + AESGCM(key).encrypt(nonce, data, None)


def unlock_with_password(data: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if not data.startswith(b"PPPWD1\n"):
        return data
    body = data[7:]
    salt, nonce = body[:16], body[16:28]
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())
    return AESGCM(key).decrypt(nonce, body[28:], None)


def needs_password(path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(7) == b"PPPWD1\n"
    except OSError:
        return False
