
import json
import logging
import uuid

from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler

from database import (
    get_connection,
    get_eligible_numbers,
    start_call,
    TEHRAN_TZ
)

from conversation import PROMPT_VERSION


# Daily schedule configuration
DAILY_CALL_HOUR = 9
DAILY_CALL_MINUTE = 0

TIMEZONE_NAME = "Asia/Tehran"

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("car_preference_scheduler")


# Background scheduler
scheduler = BackgroundScheduler(
    timezone=TEHRAN_TZ
)


def run_daily_job():
    """
    Find eligible phone numbers and start one simulated
    call record for each eligible number.
    """

    run_id = str(uuid.uuid4())

    started_at = datetime.now(
        TEHRAN_TZ
    ).isoformat(timespec="seconds")

    scheduled_time = (
        f"{DAILY_CALL_HOUR:02d}:"
        f"{DAILY_CALL_MINUTE:02d}"
    )

    logger.info("Daily job started: %s", run_id)

    # Record the beginning of the job.
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO daily_job_runs (
                run_id,
                started_at,
                timezone,
                scheduled_time,
                mode,
                status
            )
            VALUES (?, ?, ?, ?, 'simulated', 'running')
        """, (
            run_id,
            started_at,
            TIMEZONE_NAME,
            scheduled_time
        ))

    started_count = 0
    skipped_count = 0
    failed_count = 0
    attempts = []

    try:
        # Retrieve only eligible numbers.
        eligible_numbers = get_eligible_numbers()

        eligible_count = len(eligible_numbers)

        logger.info(
            "Found %d eligible numbers.",
            eligible_count
        )

        for person in eligible_numbers:

            number = person["number"]
            phone_id = person["id"]

            attempted_at = datetime.now(
                TEHRAN_TZ
            ).isoformat(timespec="seconds")

            call_id = None

            try:
                # Create a simulated call in the database.
                call_id = start_call(
                    number,
                    prompt_version=PROMPT_VERSION
                )

                outcome = "started"

                reason = (
                    "Simulated call started. "
                    "Awaiting dashboard interaction."
                )

                started_count += 1

                logger.info(
                    "Simulated call started for %s",
                    number
                )

            except PermissionError as error:

                outcome = "skipped"
                reason = str(error)

                skipped_count += 1

            except Exception as error:

                outcome = "failed"
                reason = str(error)

                failed_count += 1

                logger.exception(
                    "Failed to start call for %s",
                    number
                )

            # Store the individual attempt.
            with get_connection() as conn:

                conn.execute("""
                    INSERT INTO daily_call_attempts (
                        run_id,
                        phone_number_id,
                        phone_number,
                        call_id,
                        attempted_at,
                        outcome,
                        reason
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    run_id,
                    phone_id,
                    number,
                    call_id,
                    attempted_at,
                    outcome,
                    reason
                ))

            attempts.append({
                "phone": number,
                "call_id": call_id,
                "outcome": outcome,
                "reason": reason
            })

        finished_at = datetime.now(
            TEHRAN_TZ
        ).isoformat(timespec="seconds")

        summary = {
            "run_id": run_id,
            "eligible_count": eligible_count,
            "started_count": started_count,
            "skipped_count": skipped_count,
            "failed_count": failed_count,
            "attempts": attempts
        }

        final_status = (
            "completed_with_errors"
            if failed_count > 0
            else "completed"
        )

        # Update the daily job history.
        with get_connection() as conn:

            conn.execute("""
                UPDATE daily_job_runs
                SET finished_at = ?,
                    eligible_count = ?,
                    started_count = ?,
                    skipped_count = ?,
                    failed_count = ?,
                    status = ?,
                    summary_json = ?
                WHERE run_id = ?
            """, (
                finished_at,
                eligible_count,
                started_count,
                skipped_count,
                failed_count,
                final_status,
                json.dumps(summary, ensure_ascii=False),
                run_id
            ))

        logger.info(
            "Daily job completed. Started=%d, Skipped=%d, Failed=%d",
            started_count,
            skipped_count,
            failed_count
        )

        return summary

    except Exception:

        finished_at = datetime.now(
            TEHRAN_TZ
        ).isoformat(timespec="seconds")

        with get_connection() as conn:
            conn.execute("""
                UPDATE daily_job_runs
                SET finished_at = ?,
                    status = 'failed'
                WHERE run_id = ?
            """, (finished_at, run_id))

        logger.exception("Daily job failed.")

        raise


def start_scheduler():

    if scheduler.running:
        return

    scheduler.add_job(
        run_daily_job,
        trigger="cron",
        hour=DAILY_CALL_HOUR,
        minute=DAILY_CALL_MINUTE,
        id="daily_simulated_calls",
        name="Daily simulated car preference calls",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600
    )

    scheduler.start()

    logger.info(
        "Scheduler started. Daily execution: %02d:%02d (%s)",
        DAILY_CALL_HOUR,
        DAILY_CALL_MINUTE,
        TIMEZONE_NAME
    )


def stop_scheduler():

    if scheduler.running:
        scheduler.shutdown(wait=False)

        logger.info("Scheduler stopped.")


def get_scheduler_status():

    job = scheduler.get_job(
        "daily_simulated_calls"
    ) if scheduler.running else None

    return {
        "running": scheduler.running,
        "mode": "simulated",
        "timezone": TIMEZONE_NAME,
        "daily_call_time": (
            f"{DAILY_CALL_HOUR:02d}:"
            f"{DAILY_CALL_MINUTE:02d}"
        ),
        "next_run_time": (
            job.next_run_time.isoformat()
            if job and job.next_run_time
            else None
        )
    }


def get_scheduler_history():

    with get_connection() as conn:

        runs = conn.execute("""
    SELECT *
    FROM daily_job_runs
    ORDER BY started_at DESC, rowid DESC
    LIMIT 5
""").fetchall()

        results = []

        for run in runs:

            run_data = dict(run)

            attempts = conn.execute("""
                SELECT *
                FROM daily_call_attempts
                WHERE run_id = ?
                ORDER BY id
            """, (run_data["run_id"],)).fetchall()

            run_data["attempts"] = [
                dict(item) for item in attempts
            ]

            results.append(run_data)

        return results
