import sqlite3
import time
import uuid
from typing import Optional, Dict, Tuple, List

import numpy as np


# ─────────────────────────────────────────────
# Storage (SQLite)  — connection-per-call, WAL
# ─────────────────────────────────────────────
class Storage:
    def __init__(self, path: str):
        self.path = path
        self._init_db()

    def _conn(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _init_db(self):
        with self._conn() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS students (
                    id         TEXT PRIMARY KEY,
                    fio        TEXT NOT NULL,
                    grp        TEXT,
                    emb        BLOB,
                    emb_dim    INTEGER,
                    created_ts INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_students_fio ON students(fio);

                CREATE TABLE IF NOT EXISTS events (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts         INTEGER NOT NULL,
                    student_id TEXT NOT NULL,
                    fio        TEXT NOT NULL,
                    grp        TEXT,
                    score      REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
            """)
        # Migrations — safe to run repeatedly; silently skip if column exists
        for col_sql in [
            "ALTER TABLE events ADD COLUMN grp TEXT",
            "ALTER TABLE events ADD COLUMN liveness_status TEXT",
            "ALTER TABLE events ADD COLUMN match_score_raw REAL",
        ]:
            try:
                with self._conn() as con:
                    con.execute(col_sql)
            except Exception:
                pass

    # ── Students ──────────────────────────────
    def list_students(self, q: str = "") -> List[dict]:
        sql_base = "SELECT id,fio,grp,emb_dim,created_ts FROM students"
        args: tuple = ()
        if q.strip():
            like = f"%{q.strip()}%"
            sql_base += " WHERE fio LIKE ? OR grp LIKE ?"
            args = (like, like)
        sql_base += " ORDER BY fio"
        with self._conn() as con:
            rows = con.execute(sql_base, args).fetchall()
        return [
            {"id": r[0], "fio": r[1], "group": r[2],
             "has_face": bool(r[3]), "created_ts": r[4]}
            for r in rows
        ]

    def get_student(self, sid: str) -> Optional[dict]:
        with self._conn() as con:
            r = con.execute(
                "SELECT id,fio,grp,emb,emb_dim,created_ts FROM students WHERE id=?", (sid,)
            ).fetchone()
        if not r:
            return None
        emb = (np.frombuffer(r[3], dtype=np.float32, count=int(r[4])).copy()
               if r[3] is not None and r[4] else None)
        return {"id": r[0], "fio": r[1], "group": r[2], "emb": emb, "created_ts": r[5]}

    def add_student(self, fio: str, grp: Optional[str]) -> str:
        sid = str(uuid.uuid4())
        with self._conn() as con:
            con.execute(
                "INSERT INTO students(id,fio,grp,emb,emb_dim,created_ts) VALUES(?,?,?,?,?,?)",
                (sid, fio.strip(), (grp or "").strip() or None, None, None, int(time.time()))
            )
        return sid

    def update_student(self, sid: str, fio: str, grp: Optional[str]):
        with self._conn() as con:
            con.execute(
                "UPDATE students SET fio=?, grp=? WHERE id=?",
                (fio.strip(), (grp or "").strip() or None, sid)
            )

    def delete_student(self, sid: str):
        with self._conn() as con:
            con.execute("DELETE FROM students WHERE id=?", (sid,))

    def set_embedding(self, sid: str, emb: np.ndarray):
        emb = emb.astype(np.float32).reshape(-1)
        with self._conn() as con:
            con.execute(
                "UPDATE students SET emb=?, emb_dim=? WHERE id=?",
                (emb.tobytes(), int(emb.size), sid)
            )

    def embeddings_cache(self) -> Dict[str, Tuple[str, Optional[str], np.ndarray]]:
        with self._conn() as con:
            rows = con.execute("""
                SELECT id,fio,grp,emb,emb_dim FROM students
                WHERE emb IS NOT NULL AND emb_dim > 0
            """).fetchall()
        return {
            sid: (fio, grp, np.frombuffer(blob, dtype=np.float32, count=int(dim)).copy())
            for sid, fio, grp, blob, dim in rows
        }

    # ── Events ────────────────────────────────
    def add_event(self, sid: str, fio: str, score: float,
                  grp: Optional[str] = None,
                  liveness_status: str = "verified"):
        with self._conn() as con:
            con.execute(
                "INSERT INTO events(ts,student_id,fio,grp,score,liveness_status) "
                "VALUES(?,?,?,?,?,?)",
                (int(time.time()), sid, fio, grp, float(score), liveness_status)
            )

    def list_events(self, sid: Optional[str] = None, limit: int = 200) -> List[dict]:
        cols = "ts,student_id,fio,grp,score,liveness_status"
        if sid:
            sql  = f"SELECT {cols} FROM events WHERE student_id=? ORDER BY ts DESC LIMIT ?"
            args = (sid, limit)
        else:
            sql  = f"SELECT {cols} FROM events ORDER BY ts DESC LIMIT ?"
            args = (limit,)
        with self._conn() as con:
            rows = con.execute(sql, args).fetchall()
        return [
            {"ts": r[0], "student_id": r[1], "fio": r[2],
             "grp": r[3], "score": r[4],
             "liveness_status": r[5] or "verified"}
            for r in rows
        ]

    def event_stats(self) -> dict:
        """Return summary stats for the event log dashboard."""
        with self._conn() as con:
            total      = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            today_start = int(time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, 0)))
            today      = con.execute("SELECT COUNT(*) FROM events WHERE ts >= ?", (today_start,)).fetchone()[0]
            avg_sc     = con.execute("SELECT AVG(score) FROM events").fetchone()[0] or 0.0
            uniq       = con.execute("SELECT COUNT(DISTINCT student_id) FROM events").fetchone()[0]
        return {"total": total, "today": today, "avg_score": avg_sc, "unique_people": uniq}
