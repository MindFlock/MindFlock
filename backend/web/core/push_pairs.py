"""The push keys of paired phones (``relay/CONTRACT.md`` §2, §4.1; T-151).

One record per paired phone that set up push, keyed by the computer's own
phone id (the ``id`` of :mod:`backend.web.core.mobile_access`'s record, the
pair answer's ``phone_id``). The pair call (:mod:`backend.web.core.mobile_pair`)
adds one in row 9 of §2.7 alone; the sender (T-153) reads and updates them.

**Where.** ``phone_push.json`` beside ``phones.json`` (so under the MindFlock
home; ``MINDFLOCK_PHONE_PUSH_FILE`` overrides), mode 0600, written whole and
atomically (tmp + ``os.replace``). Every change is read-modify-write under
this process's lock and the inter-process lock of
:func:`backend.web.core.title_store.file_lock` (``phone_push.json.lock``), so
two servers on one home never drop each other's records. Never in
``settings.json``. No key, token, uid or record content is ever logged, put
in an event, an error or a ``repr``: :class:`PushPair` hides them.

**A damaged file** (not JSON, not an object, a record that does not parse)
never breaks pairing or start-up: the log says so in one line with no
content, and the phones it held are paired without push. A record whose
keys do not parse keeps its proving state but has no keys (``push`` False).

**Fields of a record** (:class:`PushPair`):

* ``phone_id``: the computer's id of the phone (the key of the store).
* ``phone_uid``: the phone's own id, 32 lowercase hex, checked by its key
  proof at pairing (§2.9). A later pairing with push carrying the same uid
  replaces this one (:func:`add`).
* ``private_key``: the computer's X25519 private key for this phone, 32 raw
  bytes. Its public key is :meth:`PushPair.computer_public`.
* ``aead_key``: the lock key every note to this phone is sealed with (§3).
* ``sender_token``: 64 lowercase hex, the credential presented to the relay.
* ``gone``: a ``/v1/send`` was answered ``410``: hold this phone's pushes
  (only the proving ``clear`` goes) until the phone's word or a ``202``.
* ``unproven``: "needs proving" (§4.1). True at pairing; set by the word
  ``proven: false``, by a ``404 not_registered`` or ``410``, and at switching
  on; cleared only by a ``/v1/send`` answered ``202``.
* ``tried_at``, ``retry_in``: the next proving ``clear`` is due ``retry_in``
  seconds after ``tried_at`` (wall clock); ``tried_at`` None: due at once. A
  clock before ``tried_at`` makes it due at once.
* ``heard_at``: the last ``202``, word from the phone, pairing or switching
  on; tries stop 30 days after it.
* ``activities``: Live Activity id (32 hex) -> the last ``seq`` sent for it,
  so a restart never reuses a number (§3.3).
* ``version_message``: show the person the version message for this phone
  (the phone, or the pairing, said its notification code is another
  version, §2.7 rows 4 and 5). Such a record may have no keys.
* ``created``: when the record was made.
* ``quiet_until``: a ``429`` said to send nothing more to this pairing
  before this time (wall clock; ``Retry-After``); None: no pause.
* ``last_ok_at``: when the relay last accepted a ``/v1/send`` (``202``).
* ``last_problem``: the code of the last thing that went wrong
  (:data:`backend.web.core.push_sender.PROBLEMS`), ``""`` after a ``202``.
* ``off_seen``: the sender saw the relay switch off while this pairing had
  keys; when it next sees it on, the pairing needs proving, due at once
  (§6), even across a restart.
* ``off_at``: when the switch was last seen off for this phone (wall clock,
  refreshed at most every ``push_sender.OFF_REFRESH_S`` while off); None
  while it was never seen off.
* ``on_at``: when the switch was last seen going on for this phone (wall
  clock); None: never.
* ``off_from``: while off, the latest moment the switch was known on before
  (wall clock; 0: never known on); None while on.
* ``windows``: the switch's closed off periods for this phone, ``[from, to]``
  (from: ``off_from``; to: the latest moment known off before it was seen
  on), the last :data:`MAX_WINDOWS`. A card whose ``since`` falls in one
  (after its from, up to its to) opened while the switch was off: backlog, never pushed (§6.3). Any other
  card is new, also one that opened while on and waited past an off period
  (addons/notify_app, rule 1). An old period dropped makes its cards new,
  never the other way.
* ``cards``: card id -> the answer id of the card on this phone (core.card_answer
  ``answer_id``), written **before** the call, so a card is never pushed twice
  in one stay in the list whatever the answer was. Kept until its clear is
  owed. At most :data:`MAX_KEPT`.
* ``asks``: card id -> a digest of the question a pushed card asks (its
  session, kind, headline and Yes/No), so the same question under a new id
  after a restart replaces the notification instead of ringing again.
* ``clears``: answer id -> the tries made of the ``clear`` it is owed (at
  most three, addons/notify_app), written before each try.
* ``left``: answer id -> when it left this phone (its clear came due), the
  last hour's at most: a card that comes back is pushed again quietly, at
  most three times an hour.
* ``follows``: Live Activity id -> ``{"session", "shown", "at"}`` and, once
  it is ending, ``"end"`` (the tries of its end): the session this phone
  follows with it, a digest of the state last sent and when it started
  (core.phone_follow). At most :data:`MAX_FOLLOWS`.

**The two hooks** the sender (T-153) completes; each is called with no lock
held, never raises out of here, and must not block (schedule the work):

* :func:`on_unregister` ``(record)``: a pairing with keys ended (signed out,
  replaced in row 9, or forgotten when the phone list was full). The record
  is already gone from the store; it carries the old ``sender_token`` for the
  one ``/v1/unregister`` (only while the switch is on). Called once.
* :func:`on_word` ``(phone_id)``: the phone said it registered
  (``POST /api/mobile/push/registered``); the record was updated first.

:func:`switch_on` is the relay switch every answer to an app phone carries
(``X-MindFlock-Push``); the sender completes it too.
"""

from __future__ import annotations

import builtins
import copy
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from backend.web.core import push_e2e

FILE_NAME = "phone_push.json"
_FORMAT = 1
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX32 = re.compile(r"[0-9a-f]{32}")
#: Live Activities kept per phone at most (the relay holds 8 per pairing).
MAX_ACTIVITIES = 64
#: Cards on one phone at once at most: what is pushed while that many cards
#: still in the list are on it waits (addons/notify_app).
MAX_CARDS = 64
#: Cards, owed clears and left cards remembered per phone, at most each.
MAX_KEPT = 256
#: The closed off periods a pairing keeps (``windows``).
MAX_WINDOWS = 8
#: Sessions one phone follows at most (the relay's Live Activities per pairing).
MAX_FOLLOWS = 8
_CARD_ID = re.compile(r"[0-9A-Za-z_.:-]{1,120}")
_SHOWN = re.compile(r"[0-9a-f]{0,40}")
_DIGITS = re.compile(r"[0-9]{1,12}")

_LOCK = threading.RLock()
_CACHE: Dict[str, object] = {"path": None, "sig": None, "phones": {}}


# --- the record ------------------------------------------------------------------


@dataclass
class PushPair:
    """One paired phone's push record. See the module docs for each field.
    ``repr`` shows the phone id and the proving state, never a key, the token
    or the uid."""

    phone_id: str
    phone_uid: str = field(default="", repr=False)
    private_key: bytes = field(default=b"", repr=False)
    aead_key: bytes = field(default=b"", repr=False)
    sender_token: str = field(default="", repr=False)
    gone: bool = False
    unproven: bool = True
    tried_at: Optional[float] = None
    retry_in: float = 0.0
    heard_at: Optional[float] = None
    activities: Dict[str, int] = field(default_factory=dict, repr=False)
    version_message: bool = False
    created: float = 0.0
    quiet_until: Optional[float] = None
    last_ok_at: Optional[float] = None
    last_problem: str = ""
    off_seen: bool = False
    cards: Dict[str, str] = field(default_factory=dict, repr=False)
    asks: Dict[str, str] = field(default_factory=dict, repr=False)
    clears: Dict[str, int] = field(default_factory=dict, repr=False)
    left: Dict[str, List[float]] = field(default_factory=dict, repr=False)
    off_at: Optional[float] = None
    on_at: Optional[float] = None
    off_from: Optional[float] = None
    windows: List[List[float]] = field(default_factory=list, repr=False)
    follows: Dict[str, Dict[str, str]] = field(default_factory=dict, repr=False)

    @property
    def push(self) -> bool:
        """Whether this phone has push keys here."""
        return bool(self.private_key and self.aead_key and self.sender_token)

    def keys(self) -> push_e2e.PushKeys:
        """The lock key and sender token, for sealing and the relay."""
        return push_e2e.PushKeys(aead_key=self.aead_key, sender_token=self.sender_token)

    def computer_public(self) -> bytes:
        return push_e2e.public_bytes(push_e2e.private_from_bytes(self.private_key))

    def drop_keys(self) -> None:
        """Forget the keys, the token and what only they mean."""
        self.private_key, self.aead_key, self.sender_token = b"", b"", ""
        self.activities, self.cards, self.follows = {}, {}, {}
        self.asks, self.clears, self.left = {}, {}, {}
        self.off_at, self.off_from, self.windows, self.on_at = None, None, [], None
        self.gone, self.unproven, self.tried_at, self.retry_in = False, False, None, 0.0
        self.quiet_until, self.last_problem, self.off_seen = None, "", False

    def backlog(self, since) -> bool:
        """Whether a card that opened at ``since`` opened while the switch
        was off for this phone (a closed off period); no ``since``: no."""
        if isinstance(since, bool) or not isinstance(since, (int, float)):
            return False
        return any(f < since <= t for f, t in self.windows)

    def __str__(self) -> str:  # the same as repr: nothing secret
        return repr(self)

    def _doc(self) -> dict:
        return {
            "phone_uid": self.phone_uid,
            "private_key": self.private_key.hex(),
            "aead_key": self.aead_key.hex(),
            "sender_token": self.sender_token,
            "gone": self.gone,
            "unproven": self.unproven,
            "tried_at": self.tried_at,
            "retry_in": self.retry_in,
            "heard_at": self.heard_at,
            "activities": dict(self.activities),
            "version_message": self.version_message,
            "created": self.created,
            "quiet_until": self.quiet_until,
            "last_ok_at": self.last_ok_at,
            "last_problem": self.last_problem,
            "off_seen": self.off_seen,
            "cards": dict(self.cards),
            "asks": dict(self.asks),
            "clears": dict(self.clears),
            "left": {a: list(t) for a, t in self.left.items()},
            "off_at": self.off_at,
            "on_at": self.on_at,
            "off_from": self.off_from,
            "windows": [list(w) for w in self.windows],
            "follows": {a: dict(f) for a, f in self.follows.items()},
        }


def _num(value, default=None) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def _ids(raw, limit: int, value=_CARD_ID) -> Dict[str, str]:
    """A ``{card id: id}`` map from JSON: the last ``limit`` well-formed
    entries."""
    if not isinstance(raw, dict):
        return {}
    return {
        c: a
        for c, a in list(raw.items())[-limit:]
        if isinstance(c, str)
        and isinstance(a, str)
        and _CARD_ID.fullmatch(c)
        and value.fullmatch(a)
    }


def _from_doc(pid: str, doc: dict) -> Tuple[PushPair, bool]:
    """A record from its JSON, and whether its keys were damaged."""
    rec = PushPair(phone_id=pid)
    uid = doc.get("phone_uid")
    rec.phone_uid = uid if isinstance(uid, str) and _HEX32.fullmatch(uid) else ""
    raw = [doc.get(k) for k in ("private_key", "aead_key", "sender_token")]
    has_any = any(raw)
    if builtins.all(isinstance(v, str) and _HEX64.fullmatch(v) for v in raw):
        rec.private_key = bytes.fromhex(raw[0])
        rec.aead_key = bytes.fromhex(raw[1])
        rec.sender_token = raw[2]
    damaged = has_any and not rec.push
    rec.gone = doc.get("gone") is True
    rec.unproven = doc.get("unproven") is not False
    rec.tried_at = _num(doc.get("tried_at"))
    rec.retry_in = _num(doc.get("retry_in"), 0.0) or 0.0
    rec.heard_at = _num(doc.get("heard_at"))
    acts = doc.get("activities")
    if isinstance(acts, dict):
        rec.activities = {
            str(a): int(s)
            for a, s in list(acts.items())[:MAX_ACTIVITIES]
            if isinstance(a, str)
            and _HEX32.fullmatch(a)
            and isinstance(s, int)
            and not isinstance(s, bool)
            and s >= 0
        }
    rec.version_message = doc.get("version_message") is True
    rec.created = _num(doc.get("created"), 0.0) or 0.0
    rec.quiet_until = _num(doc.get("quiet_until"))
    rec.last_ok_at = _num(doc.get("last_ok_at"))
    problem = doc.get("last_problem")
    rec.last_problem = problem if isinstance(problem, str) and len(problem) < 40 else ""
    rec.off_seen = doc.get("off_seen") is True
    rec.cards = _ids(doc.get("cards"), MAX_KEPT)
    rec.asks = {
        c: d
        for c, d in _ids(doc.get("asks"), MAX_KEPT, value=_SHOWN).items()
        if c in rec.cards
    }
    clears = doc.get("clears")
    if isinstance(clears, dict):
        rec.clears = {
            a: n
            for a, n in list(clears.items())[-MAX_KEPT:]
            if isinstance(a, str)
            and _CARD_ID.fullmatch(a)
            and isinstance(n, int)
            and not isinstance(n, bool)
            and 0 <= n < 100
        }
    left = doc.get("left")
    if isinstance(left, dict):
        for a, times in list(left.items())[-MAX_KEPT:]:
            if isinstance(a, str) and _CARD_ID.fullmatch(a) and isinstance(times, list):
                ok = [float(t) for t in times[-8:] if _num(t) is not None]
                if ok:
                    rec.left[a] = ok
    rec.off_at = _num(doc.get("off_at"))
    rec.on_at = _num(doc.get("on_at"))
    rec.off_from = _num(doc.get("off_from"))
    windows = doc.get("windows")
    if isinstance(windows, list):
        for w in windows[-MAX_WINDOWS:]:
            if isinstance(w, list) and len(w) == 2:
                f, t = _num(w[0]), _num(w[1])
                if f is not None and t is not None and f <= t:
                    rec.windows.append([f, t])
    follows = doc.get("follows")
    if isinstance(follows, dict):
        for a, f in list(follows.items())[:MAX_FOLLOWS]:
            if not (isinstance(a, str) and _HEX32.fullmatch(a) and isinstance(f, dict)):
                continue
            session, shown = f.get("session"), f.get("shown", "")
            at, end = f.get("at", "0"), f.get("end")
            if (
                isinstance(session, str)
                and 0 < len(session) <= 200
                and isinstance(shown, str)
                and _SHOWN.fullmatch(shown)
                and isinstance(at, str)
                and _DIGITS.fullmatch(at)
            ):
                rec.follows[a] = {"session": session, "shown": shown, "at": at}
                if isinstance(end, str) and _DIGITS.fullmatch(end):
                    rec.follows[a]["end"] = end
    if not rec.push:
        rec.drop_keys()
    return rec, damaged


# --- the file --------------------------------------------------------------------


def path() -> str:
    """``phone_push.json`` beside the paired-phone store (``phones.json``)."""
    env = os.environ.get("MINDFLOCK_PHONE_PUSH_FILE", "").strip()
    if env:
        return env
    from backend.web.core import mobile_access as _ma

    return os.path.join(os.path.dirname(_ma._phones_path()) or ".", FILE_NAME)


def _log(fmt: str, *args) -> None:
    try:
        from backend import log as _log_mod

        if _log_mod.ErrorLog is not None:
            _log_mod.ErrorLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


def _signature(p: str):
    """The file's identity; None when it is not there. Raises OSError when
    it can't be looked at now (that says nothing about what it holds)."""
    try:
        st = os.stat(p)
    except (FileNotFoundError, NotADirectoryError):
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _read(p: str) -> Dict[str, PushPair]:
    """Every record in the file at ``p``; ``{}`` when it is missing or
    damaged (said in the log, without its content). Raises OSError when it is
    there but can't be read now: that says nothing about what it holds."""
    try:
        with open(p, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return {}
    try:
        doc = json.loads(raw.decode("utf-8"))
        phones = doc.get("phones") if isinstance(doc, dict) else None
        if not isinstance(phones, dict):
            raise ValueError("not a store")
    except (ValueError, UnicodeDecodeError):
        _log(
            "phone push store damaged (%v bytes); phones stay paired without push",
            len(raw),
        )
        return {}
    out: Dict[str, PushPair] = {}
    bad = 0
    for pid, rec in phones.items():
        if not isinstance(pid, str) or not pid or not isinstance(rec, dict):
            bad += 1
            continue
        out[pid], damaged = _from_doc(pid, rec)
        bad += damaged
    if bad:
        _log(
            "phone push store: %v record(s) damaged; those phones stay paired without push",
            bad,
        )
    return out


def _load(strict: bool = False) -> Dict[str, PushPair]:
    """The store as this process last saw it, re-read when the file
    changed. Call under ``_LOCK``. ``{}`` when the path can't be resolved, or
    the file can't be read now: that is not kept, the next call reads again
    (``strict``: raises the OSError instead)."""
    try:
        p = path()
    except Exception:  # noqa: BLE001
        return {}
    try:
        sig = _signature(p)
    except OSError as err:  # not "missing": not known
        _CACHE["sig"] = None
        if strict:
            raise
        _log("phone push store can't be read now (%v)", type(err).__name__)
        return {}
    if _CACHE["path"] != p or _CACHE["sig"] != sig or sig is None:
        try:
            phones = _read(p) if sig is not None else {}
        except OSError as err:
            _CACHE["sig"] = None
            if strict:
                raise
            _log("phone push store can't be read now (%v)", type(err).__name__)
            return {}
        _CACHE.update(path=p, sig=sig, phones=phones)
    return _CACHE["phones"]  # type: ignore[return-value]


def _write(phones: Dict[str, PushPair]) -> None:
    from backend.fsutil import atomic_write_json

    p = path()
    atomic_write_json(
        p,
        {"v": _FORMAT, "phones": {pid: r._doc() for pid, r in phones.items()}},
        indent=None,
        mode=0o600,
    )
    try:
        sig = _signature(p)
    except OSError:
        sig = None  # read again next time
    _CACHE.update(path=p, sig=sig, phones=phones)


def _change(fn: Callable[[Dict[str, PushPair]], object]):
    """Read-modify-write: ``fn(phones)`` changes a copy of the store and
    returns what the caller gets; the copy is written when it differs. Under
    the process lock and the inter-process lock. Raises OSError when the
    file can't be written (nothing changed then)."""
    from backend.web.core import title_store

    p = path()
    with _LOCK, title_store.file_lock(p):
        _CACHE["sig"] = None  # another process may have written: re-read now
        # A file that is there but can't be read now (no free handle, a lost
        # permission) is not an empty store: writing would drop every phone's
        # keys. A damaged one reads, and is replaced.
        before = _load(strict=True)
        phones = copy.deepcopy(before)
        out = fn(phones)
        if {k: v._doc() for k, v in phones.items()} != {
            k: v._doc() for k, v in before.items()
        }:
            _write(phones)
        return out


# --- the API ---------------------------------------------------------------------


def get(phone_id: str) -> Optional[PushPair]:
    """Phone ``phone_id``'s record (a copy), or None. Never raises."""
    try:
        with _LOCK:
            rec = _load().get(str(phone_id))
            return copy.deepcopy(rec) if rec is not None else None
    except Exception:  # noqa: BLE001
        return None


def read(phone_id: str) -> Optional[PushPair]:
    """Like :func:`get`, but a store that is there and can't be read now
    raises OSError instead of answering None: "no such phone" is then not
    known."""
    with _LOCK:
        rec = _load(strict=True).get(str(phone_id))
        return copy.deepcopy(rec) if rec is not None else None


def rename_session(old: str, new: str) -> None:
    """Session ``old`` is called ``new`` now (core.rename's registry): every
    follow of it follows ``new``. Nothing is written when nothing follows
    ``old``. Raises OSError when the store can't be read or saved."""
    old, new = str(old), str(new)
    with _LOCK:
        known = _load(strict=True)
        if not any(
            f.get("session") == old for r in known.values() for f in r.follows.values()
        ):
            return

    def go(phones):
        for rec in phones.values():
            for f in rec.follows.values():
                if f.get("session") == old:
                    f["session"] = new

    _change(go)


def all() -> Dict[str, PushPair]:  # noqa: A001 - the name the sender uses
    """Every record (copies), keyed by phone id; those without keys too
    (``push`` False). Never raises."""
    try:
        with _LOCK:
            return copy.deepcopy(_load())
    except Exception:  # noqa: BLE001
        return {}


def update(
    phone_id: str, fn: Callable[[PushPair], Optional[PushPair]]
) -> Optional[PushPair]:
    """Change phone ``phone_id``'s record: ``fn(record)`` changes it in place
    (or returns a new one), under the locks; the result is written and a
    copy returned. None when there is no such record (``fn`` not called).
    ``fn`` must not call this module. Raises OSError when it can't save."""
    pid = str(phone_id)

    def go(phones):
        rec = phones.get(pid)
        if rec is None:
            return None
        new = fn(rec)
        if isinstance(new, PushPair):
            rec = new
        rec.phone_id = pid
        phones[pid] = rec
        return copy.deepcopy(rec)

    return _change(go)


def add(
    phone_id: str,
    *,
    phone_uid: bytes,
    private,
    keys: push_e2e.PushKeys,
    now: Optional[float] = None,
) -> Tuple[PushPair, List[PushPair]]:
    """Record a pairing made with push (row 9 of §2.7): needs proving, due at
    once, heard now. Every other record with the same ``phone_uid`` is
    removed in the same write and handed to :func:`on_unregister` once
    (§2.9); the caller revokes those phones' credentials. Returns the new
    record and the replaced ones. Raises OSError when it can't save."""
    now = time.time() if now is None else float(now)
    pid, uid = str(phone_id), bytes(phone_uid).hex()
    rec = PushPair(
        phone_id=pid,
        phone_uid=uid,
        private_key=push_e2e.private_bytes(private),
        aead_key=keys.aead_key,
        sender_token=keys.sender_token,
        unproven=True,
        tried_at=None,
        heard_at=now,
        created=now,
    )

    def go(phones):
        old = [
            phones.pop(k)
            for k in [k for k, r in phones.items() if k != pid and r.phone_uid == uid]
        ]
        phones[pid] = copy.deepcopy(rec)
        return old

    replaced = _change(go)
    for old in replaced:
        if old.push:
            _call_unregister(old)
    return copy.deepcopy(rec), replaced


def delete(phone_id: str) -> Optional[PushPair]:
    """Phone ``phone_id`` was signed out (from Settings, by itself, replaced,
    or forgotten): its record goes, and if it had keys :func:`on_unregister`
    gets it once. Returns the record, or None when there was none. Never
    raises: a store that can't be written is said in the log."""
    pid = str(phone_id)
    try:
        rec = _change(lambda phones: phones.pop(pid, None))
    except Exception as err:  # noqa: BLE001
        _log(
            "phone push store: could not forget a signed-out phone (%v)",
            type(err).__name__,
        )
        return None
    if rec is not None and rec.push:
        _call_unregister(rec)
    return rec


def note_version(phone_id: str, now: Optional[float] = None) -> None:
    """Show the version message for this phone (§2.7 row 4): a record with
    no keys, only the flag; a record with keys keeps them. Never raises."""
    pid = str(phone_id)
    now = time.time() if now is None else float(now)

    def go(phones):
        rec = phones.get(pid) or PushPair(phone_id=pid, unproven=False, created=now)
        if not rec.push:
            rec.drop_keys()
        rec.version_message = True
        phones[pid] = rec

    try:
        _change(go)
    except Exception as err:  # noqa: BLE001
        _log(
            "phone push store: could not save the version message (%v)",
            type(err).__name__,
        )


def registered(
    phone_id: str, proven: bool, now: Optional[float] = None
) -> Optional[PushPair]:
    """The phone's word after a register answered 200 (§4.1; what the
    reference ``ComputerClient.phone_registered`` does to its state): ends a
    hold after a 410 and restarts the 30 days; ``proven: false`` also sets
    "needs proving", due at once. ``proven: true`` changes nothing more.
    None when the phone has no push keys here. Raises OSError on a failed
    save."""
    now = time.time() if now is None else float(now)
    pid = str(phone_id)

    def go(phones):
        rec = phones.get(pid)
        if rec is None or not rec.push:
            return None
        rec.gone, rec.heard_at = False, now
        if not proven:
            rec.unproven, rec.tried_at = True, None
        return copy.deepcopy(rec)

    return _change(go)


def no_push(phone_id: str, reason: str) -> None:
    """The phone said "no push" for this pairing (§2.7): its keys and token
    go and no unregister is owed (it never registered). ``reason ==
    "version"`` keeps a record with :attr:`PushPair.version_message`. Raises
    OSError on a failed save."""
    pid = str(phone_id)

    def go(phones):
        rec = phones.get(pid)
        if reason != "version":
            phones.pop(pid, None)
            return
        rec = rec or PushPair(phone_id=pid, created=time.time())
        rec.drop_keys()
        rec.version_message = True
        phones[pid] = rec

    _change(go)


def has_push(phone_id: str) -> bool:
    rec = get(phone_id)
    return bool(rec and rec.push)


# --- what the sender completes ---------------------------------------------------


def relay_address() -> str:
    """The relay's base URL this computer knows (the setting
    ``notifications.app_push_relay`` or ``MINDFLOCK_PUSH_RELAY``), checked;
    ``""`` when none is set or the one set is refused
    (:func:`backend.web.core.push_sender.relay_address`)."""
    from backend.web.core import push_sender

    return push_sender.relay_address()


def switch_on() -> bool:
    """The relay switch as every answer to an app phone reports it
    (``X-MindFlock-Push``): on only while the setting is on AND a relay
    address is known (LANE3-PHONE-API §1). Called on every such answer: no
    file read per call (:func:`backend.web.core.push_sender.switch_on`)."""
    from backend.web.core import push_sender

    return push_sender.switch_on()


#: The header every HTTP answer to a paired phone of kind "app" carries.
HEADER = "X-MindFlock-Push"


def header_value() -> Optional[str]:
    """``"on"`` or ``"off"`` (:func:`switch_on`), or None when the switch
    can't be read: no header then, which the phone reads as "no news",
    never as off."""
    try:
        return "on" if switch_on() else "off"
    except Exception:  # noqa: BLE001
        return None


def on_unregister(record: PushPair) -> None:
    """Hook: a pairing with keys ended; send its one ``/v1/unregister`` with
    ``record.sender_token`` while the switch is on (scheduled, never waited
    for: :meth:`backend.web.core.push_sender.Sender.unregister`)."""
    from backend.web.core import push_sender

    push_sender.sender().unregister(record)


def on_word(phone_id: str) -> None:
    """Hook: the phone said it registered; its record is updated. Sends the
    proving ``clear`` if one is due (scheduled, never waited for:
    :meth:`backend.web.core.push_sender.Sender.word`)."""
    from backend.web.core import push_sender

    push_sender.sender().word(phone_id)


def _call_unregister(record: PushPair) -> None:
    try:
        on_unregister(record)
    except Exception as err:  # noqa: BLE001
        _log("phone push: the unregister hook failed (%v)", type(err).__name__)


def call_word(phone_id: str) -> None:
    try:
        on_word(phone_id)
    except Exception as err:  # noqa: BLE001
        _log("phone push: the word hook failed (%v)", type(err).__name__)
