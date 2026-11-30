"""I save settings and file history without storing document contents."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def utc():
    return datetime.now(timezone.utc).isoformat()


class HistoryRepository:

    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS scan(scan_id INTEGER PRIMARY KEY,selected_root TEXT NOT NULL,started_utc TEXT NOT NULL,completed_utc TEXT,status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS file_snapshot(file_id INTEGER PRIMARY KEY,scan_id INTEGER REFERENCES scan(scan_id),source_path TEXT NOT NULL,size_bytes INTEGER,modified_utc TEXT,sha256 TEXT,read_status TEXT,file_kind TEXT);
            CREATE TABLE IF NOT EXISTS proposal(proposal_id INTEGER PRIMARY KEY,file_id INTEGER UNIQUE REFERENCES file_snapshot(file_id),category TEXT,destination TEXT,proposed_action TEXT,rationale TEXT,validation_status TEXT);
            CREATE TABLE IF NOT EXISTS action_batch(batch_id INTEGER PRIMARY KEY,approved_utc TEXT,created_utc TEXT,execution_status TEXT);
            CREATE TABLE IF NOT EXISTS file_action(action_id INTEGER PRIMARY KEY,batch_id INTEGER REFERENCES action_batch(batch_id),file_id INTEGER REFERENCES file_snapshot(file_id),source_path TEXT,destination_path TEXT,before_sha256 TEXT,after_sha256 TEXT,status TEXT NOT NULL,error_code TEXT,undo_of_action_id INTEGER REFERENCES file_action(action_id),review_note TEXT,reviewed_utc TEXT,created_utc TEXT);
            CREATE TABLE IF NOT EXISTS app_setting(setting_key TEXT PRIMARY KEY,setting_value TEXT,updated_utc TEXT);
            PRAGMA user_version=1;
            """)
            columns = {r[1] for r in db.execute("PRAGMA table_info(file_action)")}
            if "created_utc" not in columns:
                db.execute("ALTER TABLE file_action ADD COLUMN created_utc TEXT")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def execute(self, sql, params=()):
        with self.connect() as db:
            return db.execute(sql, params).lastrowid

    def rows(self, sql, params=()):
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, params)]

    def history(self):
        return self.rows("SELECT * FROM file_action ORDER BY action_id DESC")

    def blocked(self):
        return bool(
            self.rows(
                "SELECT action_id FROM file_action WHERE status IN ('IntegrityFailure','RecoveryUnresolved') AND reviewed_utc IS NULL"
            )
        )

    def review(self, action_id, note):
        if not note.strip():
            raise ValueError("Record the observed outcome before continuing.")
        self.execute(
            "UPDATE file_action SET review_note=?,reviewed_utc=? WHERE action_id=?",
            (note.strip(), utc(), action_id),
        )
