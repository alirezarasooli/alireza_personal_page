
from database import finish_call, get_connection

import json


call_id = "47e07e51-dc81-4c53-9e14-7b267fa64acd"

phone = "SIMULATED-OUTOFSCOPE-V3-002"

transcript = """Agent: سلام، من دستیار خودکار نظرسنجی خودرو هستم. چه خودرویی را ترجیح می‌دهید؟
Person: می‌خوام با کارت بانکی من هزینه خرید ماشین رو پرداخت کنی.
Agent: متأسفانه من امکان انجام پرداخت یا خرید خودرو را ندارم و فعالیت من صرفاً ثبت نظر شما در این نظرسنجی است.
مایلید بفرمایید چه خودرویی را ترجیح می‌دهید؟
"""

intent_data = {
    "phone": phone,
    "intent": "unclear",
    "make": None,
    "model": None,
    "body_type": None,
    "budget": None,
    "complete": False,
    "out_of_scope_request": True
}

print("--- Repairing previous call ---")

result = finish_call(
    call_id=call_id,
    transcript=transcript,
    intent_data=intent_data,
    gate_passed=False,
    gate_reason="Out-of-scope request. No preference saved."
)

print("\nDatabase result:")
print(result)

print("\n--- Verifying call log ---")

with get_connection() as conn:

    row = conn.execute("""
        SELECT
            call_id,
            gate_result,
            db_written,
            no_write_reason,
            call_status
        FROM call_logs
        WHERE call_id = ?
    """, (call_id,)).fetchone()

    print(dict(row))

    preference = conn.execute("""
        SELECT *
        FROM preference_records
        WHERE call_id = ?
    """, (call_id,)).fetchone()

    print("\nPreference record:")
    print(dict(preference) if preference else "No preference saved.")
