
from database import (
    add_phone_number,
    list_phone_numbers,
    start_call,
    finish_call,
    get_connection
)

from conversation import (
    CarPreferenceConversation,
    PROMPT_VERSION
)

from safety_gate import check_safety_gate

import json


PHONE = "SIMULATED-OUTOFSCOPE-V3-003"


# 1. Register a simulated number if it does not exist.
existing_numbers = list_phone_numbers()

if not any(p["number"] == PHONE for p in existing_numbers):
    add_phone_number(PHONE)


# 2. Start the simulated call.
print("\n--- Starting call ---")

call_id = start_call(
    PHONE,
    prompt_version=PROMPT_VERSION
)

print("Call ID:", call_id)
print("Prompt version:", PROMPT_VERSION)


# 3. Start conversation.
conversation = CarPreferenceConversation(PHONE)

print("\nAgent:", conversation.start())


# 4. Continue conversation.
while True:

    user_text = input("\nPerson: ").strip()

    if user_text.lower() == "/end":
        print("\nCall ended.")
        break

    try:
        answer = conversation.reply(user_text)
        print("\nAgent:", answer)

    except Exception as error:
        print("Conversation error:", error)
        raise


# 5. Extract intent from the entire conversation.
transcript = conversation.get_transcript()

print("\n--- Full Transcript ---")
print(transcript)

intent_data = conversation.extract_intent()

print("\n--- Extracted Intent ---")
print(json.dumps(intent_data, ensure_ascii=False, indent=4))


# 6. Safety gate.
gate_passed, gate_reason = check_safety_gate(
    PHONE,
    intent_data,
    transcript
)

print("\n--- Safety Gate ---")
print("Result:", "PASS" if gate_passed else "FAIL")
print("Reason:", gate_reason)


# 7. Save result.
result = finish_call(
    call_id=call_id,
    transcript=transcript,
    intent_data=intent_data,
    gate_passed=gate_passed,
    gate_reason=gate_reason
)

print("\n--- Database Result ---")
print(result)


# 8. Display saved preference.
with get_connection() as conn:

    row = conn.execute("""
        SELECT *
        FROM preference_records
        WHERE call_id = ?
    """, (call_id,)).fetchone()

    print("\n--- Saved Preference Row ---")

    if row:
        print(dict(row))
    else:
        print("No preference row was written.")
