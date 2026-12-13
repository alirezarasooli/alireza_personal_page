
from database import (
    start_call,
    finish_call,
    get_eligible_numbers
)

import sqlite3
from database import DB_PATH


# 1. Start a simulated call
print("\n--- Starting simulated call ---")

call_id = start_call(
    "SIMULATED-001",
    prompt_version="v1"
)

print("Call ID:", call_id)


# 2. Check eligible numbers
print("\n--- Checking eligible numbers ---")

eligible = get_eligible_numbers()
print("Eligible numbers:", eligible)


# 3. Try calling the same number again
print("\n--- Testing duplicate call prevention ---")

try:
    start_call("SIMULATED-001")
except PermissionError as error:
    print("Call blocked:", error)


# 4. Simulate a clear car preference
print("\n--- Finishing simulated call ---")

transcript = """
Agent: What car do you prefer?
Person: I prefer a Toyota Corolla Hybrid.
My budget is around 30000 dollars.
"""

intent_data = {
    "intent": "prefer",
    "make": "Toyota",
    "model": "Corolla",
    "body_type": None,
    "budget": "30000 USD",
    "complete": True
}

result = finish_call(
    call_id=call_id,
    transcript=transcript,
    intent_data=intent_data,
    gate_passed=True
)

print("Result:", result)


# 5. Verify saved database record
print("\n--- Checking saved preference ---")

with sqlite3.connect(DB_PATH) as conn:
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT *
        FROM preference_records
    """).fetchall()

    for row in rows:
        print(dict(row))
