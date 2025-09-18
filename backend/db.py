"""SQLite helpers for caching aircraft metadata and logbook entries."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = str(Path(__file__).resolve().parent / "aircraft_cache.db")
CACHE_EXPIRY_HOURS = 24
_SQL_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


def _ensure_directory(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def _now_str() -> str:
    return datetime.now(timezone.utc).strftime(_SQL_TIMESTAMP_FORMAT)


def _parse_timestamp(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.strptime(value, _SQL_TIMESTAMP_FORMAT)
        return parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)


class AircraftDatabase:
    """Thin wrapper around the SQLite cache used by the tracker."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or DB_PATH
        _ensure_directory(self.db_path)
        self.connection = sqlite3.connect(
            self.db_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=NORMAL")
        self.connection.execute("PRAGMA busy_timeout=30000")
        self._lock = threading.Lock()
        self._retry_delay = 0.05
        self._max_retries = 5
        self.create_tables()

    def _ensure_column(self, table: str, column: str, definition: str) -> bool:
        with self._lock:
            cursor = self.connection.execute(f"PRAGMA table_info({table})")
            existing = {row['name'] for row in cursor.fetchall()}
        if column in existing:
            return False
        base_type = definition.split()[0]
        try:
            self._execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        except sqlite3.OperationalError as exc:
            if 'non-constant default' in str(exc).lower():
                self._execute(f"ALTER TABLE {table} ADD COLUMN {column} {base_type}")
            else:
                raise
        return True

    def __enter__(self) -> "AircraftDatabase":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            try:
                self.connection.close()
            except sqlite3.ProgrammingError:
                pass

    def _execute(self, query: str, params: tuple = ()) -> sqlite3.Cursor:
        last_error: Optional[Exception] = None
        for attempt in range(self._max_retries):
            with self._lock:
                try:
                    cursor = self.connection.cursor()
                    cursor.execute(query, params)
                    self.connection.commit()
                    return cursor
                except sqlite3.OperationalError as exc:
                    if "locked" in str(exc).lower() and attempt < self._max_retries - 1:
                        last_error = exc
                        time.sleep(self._retry_delay)
                        continue
                    raise
        if last_error:
            raise last_error
        raise RuntimeError("Failed to execute SQL after retries")

    def create_tables(self) -> None:
        self._execute(
            """
            CREATE TABLE IF NOT EXISTS logbook (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aircraft_type TEXT NOT NULL,
                image_url TEXT,
                spotted_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        added_spotted = self._ensure_column('logbook', 'spotted_at', 'TEXT DEFAULT CURRENT_TIMESTAMP')
        if added_spotted:
            self._execute("UPDATE logbook SET spotted_at = COALESCE(spotted_at, ?)", (_now_str(),))

        self._execute(
            """
            CREATE TABLE IF NOT EXISTS aircraft_cache (
                icao24 TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                cached_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        added_cached = self._ensure_column('aircraft_cache', 'cached_at', 'TEXT DEFAULT CURRENT_TIMESTAMP')
        if added_cached:
            self._execute("UPDATE aircraft_cache SET cached_at = COALESCE(cached_at, ?)", (_now_str(),))

        self._execute(
            """
            CREATE TABLE IF NOT EXISTS aircraft (
                icao24 TEXT PRIMARY KEY,
                image_url TEXT,
                type TEXT,
                last_updated TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        added_last_updated = self._ensure_column('aircraft', 'last_updated', 'TEXT DEFAULT CURRENT_TIMESTAMP')
        if added_last_updated:
            self._execute("UPDATE aircraft SET last_updated = COALESCE(last_updated, ?)", (_now_str(),))

        self._execute(
            """
            CREATE TABLE IF NOT EXISTS unidentified_aircraft_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                logged_at TEXT DEFAULT CURRENT_TIMESTAMP,
                icao24 TEXT NOT NULL,
                raw_type TEXT,
                simplified_type TEXT,
                manufacturer TEXT,
                type_name TEXT,
                data_source TEXT,
                raw_api_response TEXT,
                callsign TEXT,
                registration TEXT,
                operator TEXT,
                additional_data TEXT
            )
            """
        )
        added_logged_at = self._ensure_column('unidentified_aircraft_log', 'logged_at', 'TEXT DEFAULT CURRENT_TIMESTAMP')
        if added_logged_at:
            self._execute("UPDATE unidentified_aircraft_log SET logged_at = COALESCE(logged_at, ?)", (_now_str(),))

        # Index creation is best-effort for compatibility with legacy databases
        for statement in (
            "CREATE INDEX IF NOT EXISTS idx_logbook_spotted_at ON logbook(spotted_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_aircraft_cached_at ON aircraft_cache(cached_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_aircraft_last_updated ON aircraft(last_updated DESC)",
        ):
            try:
                self._execute(statement)
            except sqlite3.OperationalError:
                pass


    def add_to_logbook(self, aircraft_type: str, image_url: Optional[str]) -> None:
        self._execute(
            """
            INSERT INTO logbook (aircraft_type, image_url, spotted_at)
            VALUES (?, ?, ?)
            """,
            (aircraft_type, image_url or "", _now_str()),
        )

    def get_logbook(self, since: Optional[str] = None) -> List[Dict[str, Any]]:
        if since:
            if isinstance(since, str):
                try:
                    parsed_since = datetime.fromisoformat(since)
                except ValueError:
                    parsed_since = datetime.now(timezone.utc)
            else:
                parsed_since = since or datetime.now(timezone.utc)
            if parsed_since.tzinfo is None:
                parsed_since = parsed_since.replace(tzinfo=timezone.utc)
            since_value = parsed_since.strftime(_SQL_TIMESTAMP_FORMAT)
            cursor = self._execute(
                """
                SELECT id, aircraft_type, image_url, spotted_at
                FROM logbook
                WHERE spotted_at > ?
                ORDER BY spotted_at DESC
                """,
                (since_value,),
            )
        else:
            cursor = self._execute(
                """
                SELECT id, aircraft_type, image_url, spotted_at
                FROM logbook
                ORDER BY spotted_at DESC
                """,
            )
        return [dict(row) for row in cursor.fetchall()]


    def save_aircraft_to_cache(self, record: Dict[str, Any]) -> None:
        normalized = (record.get("icao24") or "").lower()
        payload = json.dumps(record)
        timestamp = _now_str()
        self._execute(
            """
            INSERT INTO aircraft_cache (icao24, data, cached_at)
            VALUES (?, ?, ?)
            ON CONFLICT(icao24) DO UPDATE SET
                data = excluded.data,
                cached_at = excluded.cached_at
            """,
            (normalized, payload, timestamp),
        )
        self._execute(
            """
            INSERT INTO aircraft (icao24, image_url, type, last_updated)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(icao24) DO UPDATE SET
                image_url = excluded.image_url,
                type = excluded.type,
                last_updated = excluded.last_updated
            """,
            (
                normalized,
                record.get("image_url", ""),
                record.get("type") or record.get("aircraft_type", ""),
                timestamp,
            ),
        )

    def get_aircraft_from_cache(self, icao24: str) -> Optional[Dict[str, Any]]:
        if not icao24:
            return None
        normalized = icao24.lower()
        cursor = self._execute(
            """
            SELECT data, cached_at
            FROM aircraft_cache
            WHERE icao24 = ?
            """,
            (normalized,),
        )
        row = cursor.fetchone()
        if row is None:
            return None

        cached_at = _parse_timestamp(row["cached_at"])
        if cached_at < datetime.now(timezone.utc) - timedelta(hours=CACHE_EXPIRY_HOURS):
            self.cleanup_old_cache(hours=CACHE_EXPIRY_HOURS)
            return None

        data = json.loads(row["data"])
        data.setdefault("icao24", normalized)
        if "type" not in data and "aircraft_type" in data:
            data["type"] = data["aircraft_type"]
        data.setdefault("last_updated", row["cached_at"])
        return data

    def cleanup_old_cache(self, *, hours: int = CACHE_EXPIRY_HOURS) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        cutoff_str = cutoff.strftime(_SQL_TIMESTAMP_FORMAT)
        self._execute(
            "DELETE FROM aircraft_cache WHERE datetime(cached_at) < datetime(?)",
            (cutoff_str,),
        )
        self._execute(
            "DELETE FROM aircraft WHERE datetime(last_updated) < datetime(?)",
            (cutoff_str,),
        )

    def log_unidentified_aircraft(self, record: Dict[str, Any]) -> None:
        self._execute(
            """
            INSERT INTO unidentified_aircraft_log (
                icao24,
                raw_type,
                simplified_type,
                manufacturer,
                type_name,
                data_source,
                raw_api_response,
                callsign,
                registration,
                operator,
                additional_data,
                logged_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("icao24", ""),
                record.get("raw_type", ""),
                record.get("simplified_type", ""),
                record.get("manufacturer", ""),
                record.get("type_name", ""),
                record.get("data_source", ""),
                record.get("raw_api_response", ""),
                record.get("callsign", ""),
                record.get("registration", ""),
                record.get("operator", ""),
                record.get("additional_data", ""),
                _now_str(),
            ),
        )


def init_db(db_path: Optional[str] = None) -> None:
    with AircraftDatabase(db_path):
        pass


def add_to_logbook(aircraft_type: str, image_url: Optional[str]) -> None:
    with AircraftDatabase(DB_PATH) as db:
        db.add_to_logbook(aircraft_type, image_url)


def get_logbook(since: Optional[str] = None) -> List[Dict[str, Any]]:
    with AircraftDatabase(DB_PATH) as db:
        return db.get_logbook(since)


def add_to_cache(icao24: str, data: Dict[str, Any]) -> None:
    record = dict(data)
    record.setdefault("icao24", icao24.lower())
    if "type" not in record and "aircraft_type" in record:
        record["type"] = record["aircraft_type"]
    with AircraftDatabase(DB_PATH) as db:
        db.save_aircraft_to_cache(record)


def save_aircraft_to_cache(record: Dict[str, Any]) -> None:
    with AircraftDatabase(DB_PATH) as db:
        db.save_aircraft_to_cache(record)


def get_aircraft_from_cache(icao24: str) -> Optional[Dict[str, Any]]:
    with AircraftDatabase(DB_PATH) as db:
        return db.get_aircraft_from_cache(icao24)


def cleanup_old_cache(hours: int = CACHE_EXPIRY_HOURS) -> None:
    with AircraftDatabase(DB_PATH) as db:
        db.cleanup_old_cache(hours=hours)


__all__ = [
    "AircraftDatabase",
    "DB_PATH",
    "CACHE_EXPIRY_HOURS",
    "init_db",
    "add_to_logbook",
    "get_logbook",
    "add_to_cache",
    "save_aircraft_to_cache",
    "get_aircraft_from_cache",
    "cleanup_old_cache",
]
