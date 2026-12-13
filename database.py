
import sqlite3
import uuid
import json

from pathlib import Path
from datetime import datetime, date
from zoneinfo import ZoneInfo


import os

BASE_DIR = Path(__file__).resolve().parent

DB_PATH = Path(
    os.getenv(
        "DB_PATH",
        str(BASE_DIR / "car_agent.db")
    )
)

DB_PATH.parent.mkdir(
    parents=True,
    exist_ok=True
)

TEHRAN_TZ = ZoneInfo("Asia/Tehran")


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    with get_connection() as conn:

        # Table 1: Phone numbers
        conn.execute("""
            CREATE TABLE IF NOT EXISTS phone_numbers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'eligible'
                    CHECK(status IN ('eligible', 'answered', 'opt-out')),
                last_called_date TEXT,
                created_at TEXT NOT NULL
            )
        """)

        # Table 2: Call history
        conn.execute("""
            CREATE TABLE IF NOT EXISTS call_logs (
                call_id TEXT PRIMARY KEY,
                phone_number_id INTEGER NOT NULL,
                called_at TEXT NOT NULL,
                call_date TEXT NOT NULL,
                prompt_version TEXT NOT NULL,
                transcript TEXT DEFAULT '',
                intent_json TEXT,
                gate_result TEXT,
                db_written INTEGER NOT NULL DEFAULT 0,
                no_write_reason TEXT,
                call_status TEXT NOT NULL DEFAULT 'in_progress',
                completed_at TEXT,

                FOREIGN KEY(phone_number_id)
                    REFERENCES phone_numbers(id)
            )
        """)

        # Table 3: Saved car preferences
        conn.execute("""
            CREATE TABLE IF NOT EXISTS preference_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                call_id TEXT NOT NULL UNIQUE,
                phone_number TEXT NOT NULL,
                prompt_version TEXT NOT NULL,

                intent TEXT NOT NULL
                    CHECK(intent IN ('prefer', 'none', 'opt-out', 'unclear')),

                make TEXT,
                model TEXT,
                body_type TEXT,
                budget TEXT,

                complete INTEGER NOT NULL
                    CHECK(complete IN (0, 1)),

                created_at TEXT NOT NULL,

                FOREIGN KEY(call_id)
                    REFERENCES call_logs(call_id)
            )
        """)


        # Table 4: Daily scheduler execution history
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_job_runs (
                run_id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                timezone TEXT NOT NULL,
                scheduled_time TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'simulated',
                eligible_count INTEGER NOT NULL DEFAULT 0,
                started_count INTEGER NOT NULL DEFAULT 0,
                skipped_count INTEGER NOT NULL DEFAULT 0,
                failed_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'running',
                summary_json TEXT
            )
        """)

        # Table 5: Individual attempts made by each daily job
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_call_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                phone_number_id INTEGER NOT NULL,
                phone_number TEXT NOT NULL,
                call_id TEXT,
                attempted_at TEXT NOT NULL,
                outcome TEXT NOT NULL
                    CHECK(outcome IN ('started', 'skipped', 'failed')),
                reason TEXT,

                FOREIGN KEY(run_id)
                    REFERENCES daily_job_runs(run_id),

                FOREIGN KEY(phone_number_id)
                    REFERENCES phone_numbers(id),

                FOREIGN KEY(call_id)
                    REFERENCES call_logs(call_id)
            )
        """)


    print("Database initialized successfully.")


def add_phone_number(number):
    number = number.strip()

    if not number:
        raise ValueError("Phone number cannot be empty.")

    with get_connection() as conn:
        cursor = conn.execute("""
            INSERT INTO phone_numbers (number, status, created_at)
            VALUES (?, 'eligible', ?)
        """, (
            number,
            datetime.now(TEHRAN_TZ).isoformat(timespec="seconds")
        ))

        return cursor.lastrowid


def list_phone_numbers():
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT id, number, status, last_called_date
            FROM phone_numbers
            ORDER BY id
        """).fetchall()

        return [dict(row) for row in rows]


def get_eligible_numbers():
    today = datetime.now(TEHRAN_TZ).date().isoformat()

    with get_connection() as conn:

        # Answered numbers become eligible again on a new day.
        conn.execute("""
            UPDATE phone_numbers
            SET status = 'eligible'
            WHERE status = 'answered'
              AND last_called_date < ?
        """, (today,))

        rows = conn.execute("""
            SELECT id, number
            FROM phone_numbers
            WHERE status = 'eligible'
              AND (
                  last_called_date IS NULL
                  OR last_called_date != ?
              )
            ORDER BY id
        """, (today,)).fetchall()

        return [dict(row) for row in rows]


def start_call(number, prompt_version="v1"):
    today = datetime.now(TEHRAN_TZ).date().isoformat()
    now = datetime.now(TEHRAN_TZ).isoformat(timespec="seconds")
    call_id = str(uuid.uuid4())

    with get_connection() as conn:

        person = conn.execute("""
            SELECT *
            FROM phone_numbers
            WHERE number = ?
        """, (number,)).fetchone()

        if person is None:
            raise PermissionError("Number is not on the eligible list.")

        if person["status"] == "opt-out":
            raise PermissionError("This person opted out.")

        if person["last_called_date"] == today:
            raise PermissionError("This number was already called today.")

        if person["status"] == "answered":
            conn.execute("""
                UPDATE phone_numbers
                SET status = 'eligible'
                WHERE id = ?
            """, (person["id"],))

        conn.execute("""
            UPDATE phone_numbers
            SET last_called_date = ?
            WHERE id = ?
        """, (today, person["id"]))

        conn.execute("""
            INSERT INTO call_logs (
                call_id,
                phone_number_id,
                called_at,
                call_date,
                prompt_version
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            call_id,
            person["id"],
            now,
            today,
            prompt_version
        ))

    return call_id



def finish_call(
    call_id,
    transcript,
    intent_data,
    gate_passed,
    gate_reason=None
):
    now = datetime.now(TEHRAN_TZ).isoformat(
        timespec="seconds"
    )

    intent = intent_data.get("intent")
    complete = intent_data.get("complete") is True

    allowed_intents = {
        "prefer",
        "none",
        "opt-out",
        "unclear"
    }

    if intent not in allowed_intents:
        raise ValueError("Invalid intent.")

    with get_connection() as conn:

        call = conn.execute("""
            SELECT
                call_logs.*,
                phone_numbers.number
            FROM call_logs
            JOIN phone_numbers
                ON phone_numbers.id = call_logs.phone_number_id
            WHERE call_id = ?
        """, (call_id,)).fetchone()

        if call is None:
            raise ValueError("Call not found.")

        if call["call_status"] != "in_progress":
            raise ValueError("Call has already been completed.")

        # IMPORTANT: Initialize before every conditional branch.
        db_written = 0

        # Decide whether the preference can be saved.
        should_write = (
            gate_passed
            and complete
            and intent in {"prefer", "none"}
        )

        # Determine the exact reason for writing or not writing.
        if not gate_passed:
            reason = gate_reason or "Safety gate failed."

        elif intent == "opt-out":
            reason = "Person requested not to be contacted again."

        elif intent == "unclear":
            reason = "Car preference is unclear."

        elif not complete:
            reason = "Intent is incomplete."

        else:
            reason = None

        # Save the preference when all conditions pass.
        if should_write:

            conn.execute("""
                INSERT INTO preference_records (
                    call_id,
                    phone_number,
                    prompt_version,
                    intent,
                    make,
                    model,
                    body_type,
                    budget,
                    complete,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                call_id,
                call["number"],
                call["prompt_version"],
                intent,
                intent_data.get("make"),
                intent_data.get("model"),
                intent_data.get("body_type"),
                intent_data.get("budget"),
                1,
                now
            ))

            db_written = 1

        # Update phone status.
        new_status = (
            "opt-out" if intent == "opt-out"
            else "answered"
        )

        conn.execute("""
            UPDATE phone_numbers
            SET status = ?
            WHERE id = ?
        """, (
            new_status,
            call["phone_number_id"]
        ))

        # Update call history.
        conn.execute("""
            UPDATE call_logs
            SET transcript = ?,
                intent_json = ?,
                gate_result = ?,
                db_written = ?,
                no_write_reason = ?,
                call_status = 'completed',
                completed_at = ?
            WHERE call_id = ?
        """, (
            transcript,
            json.dumps(intent_data, ensure_ascii=False),
            "PASS" if gate_passed else "FAIL",
            db_written,
            reason,
            now,
            call_id
        ))

    return {
        "call_id": call_id,
        "gate_result": "PASS" if gate_passed else "FAIL",
        "db_written": bool(db_written),
        "reason": reason
    }



if __name__ == "__main__":
    init_db()
