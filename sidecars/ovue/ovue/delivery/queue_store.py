"""Private, durable storage for Antigravity delivery attempts."""

from contextlib import contextmanager
import fcntl
import os
import sqlite3
import stat
from uuid import uuid4


class QueueError(Exception):
    """The queue could not complete a storage operation."""


class QueueStore:
    def __init__(self, path, create=True):
        if not path or not os.path.isabs(path):
            raise QueueError("Queue path must be absolute")
        self.path = path
        parent = os.path.dirname(path)
        try:
            if create:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            directory = os.lstat(parent)
            if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                    or stat.S_IMODE(directory.st_mode) & 0o077):
                raise QueueError("Queue directory must be private and owned by the service user")
            self._private_file(path, create)
        except OSError:
            raise QueueError("Queue storage is unavailable") from None
        if create:
            with self._connection() as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                        id TEXT NOT NULL UNIQUE,
                        recipient TEXT NOT NULL,
                        prompt TEXT,
                        sent_at TEXT NOT NULL,
                        state TEXT NOT NULL CHECK (state IN
                            ('pending', 'sending', 'uncertain', 'delivered', 'discarded')),
                        reason TEXT
                    )
                """)
                db.execute("CREATE INDEX IF NOT EXISTS recipient_sequence ON messages(recipient, sequence)")

    @staticmethod
    def _private_file(path, create):
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        if create:
            flags |= os.O_CREAT
        fd = os.open(path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) & 0o077):
                raise QueueError("Queue files must be private and owned by the service user")
        finally:
            os.close(fd)

    def acquire_worker(self):
        path = self.path + ".lock"
        try:
            self._private_file(path, True)
            fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                raise QueueError("Another Ovue worker owns this queue") from None
            return fd
        except OSError:
            raise QueueError("Queue worker lock is unavailable") from None

    @staticmethod
    def release_worker(fd):
        os.close(fd)

    @contextmanager
    def _connection(self):
        try:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA secure_delete=ON")
                with db:
                    yield db
            finally:
                db.close()
        except sqlite3.Error:
            raise QueueError("Queue storage is unavailable") from None

    def enqueue(self, recipient, prompt, sent_at):
        message_id = str(uuid4())
        with self._connection() as db:
            db.execute("INSERT INTO messages(id, recipient, prompt, sent_at, state) VALUES (?, ?, ?, ?, 'pending')",
                       (message_id, recipient, prompt, sent_at))
        return message_id

    def recover(self):
        with self._connection() as db:
            db.execute("UPDATE messages SET state='uncertain', reason='worker_restarted' WHERE state='sending'")

    def heads(self):
        with self._connection() as db:
            rows = db.execute("""
                SELECT id, recipient FROM messages AS m
                WHERE state='pending' AND NOT EXISTS (
                    SELECT 1 FROM messages AS earlier
                    WHERE earlier.recipient=m.recipient AND earlier.sequence < m.sequence
                    AND earlier.state IN ('pending', 'sending', 'uncertain')
                ) ORDER BY sequence
            """).fetchall()
            return [dict(row) for row in rows]

    def claim(self, message_id):
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""
                UPDATE messages SET state='sending', reason=NULL
                WHERE id=? AND state='pending' AND NOT EXISTS (
                    SELECT 1 FROM messages AS earlier
                    WHERE earlier.recipient=messages.recipient AND earlier.sequence < messages.sequence
                    AND earlier.state IN ('pending', 'sending', 'uncertain')
                )
            """, (message_id,)).rowcount
            if not changed:
                return None
            return db.execute("SELECT recipient, prompt FROM messages WHERE id=?", (message_id,)).fetchone()

    def release(self, message_id):
        """Return a claimed entry to pending before any send was attempted."""
        with self._connection() as db:
            db.execute("UPDATE messages SET state='pending' WHERE id=? AND state='sending'", (message_id,))

    def finish(self, message_id, confirmed):
        with self._connection() as db:
            if confirmed:
                db.execute("UPDATE messages SET state='delivered', prompt=NULL, reason=NULL WHERE id=? AND state='sending'",
                           (message_id,))
            else:
                db.execute("UPDATE messages SET state='uncertain', reason='send_not_confirmed' WHERE id=? AND state='sending'",
                           (message_id,))

    @staticmethod
    def _public(row):
        return dict(row) if row is not None else None

    def status(self, message_id):
        with self._connection() as db:
            row = db.execute("SELECT id, recipient, sent_at, state, reason FROM messages WHERE id=?",
                             (message_id,)).fetchone()
            return self._public(row)

    def recent(self):
        with self._connection() as db:
            rows = db.execute("SELECT id, recipient, sent_at, state, reason FROM messages WHERE state IN ('pending', 'sending', 'uncertain') ORDER BY sequence").fetchall()
            return [self._public(row) for row in rows]

    def resolve(self, message_id, decision):
        if decision not in ("delivered", "discard", "retry"):
            raise QueueError("Unknown resolution")
        with self._connection() as db:
            if decision == "retry":
                sql = "UPDATE messages SET state='pending', reason=NULL WHERE id=? AND state='uncertain'"
            else:
                state = "delivered" if decision == "delivered" else "discarded"
                allowed = "state IN ('uncertain', 'pending')" if decision == "discard" else "state='uncertain'"
                sql = f"UPDATE messages SET state='{state}', prompt=NULL, reason=NULL WHERE id=? AND {allowed}"
            return bool(db.execute(sql, (message_id,)).rowcount)
