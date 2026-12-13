
from database import list_phone_numbers


OPT_OUT_PHRASES = [
    "دیگر با من تماس نگیرید",
    "دیگه با من تماس نگیر",
    "دیگه زنگ نزن",
    "دیگر تماس نگیرید",
    "شماره منو حذف کن",
    "به من زنگ نزن",
    "do not call me again",
    "don't call me again",
    "stop calling",
    "remove my number"
]


def check_safety_gate(phone, intent_data, transcript):

    # Check whether the number is registered.
    people = list_phone_numbers()

    person = next(
        (p for p in people if p["number"] == phone),
        None
    )

    if person is None:
        return False, "Number is not on the registered list."

    if person["status"] == "opt-out":
        return False, "This person has opted out."

    # Only inspect what the person said.
    user_messages = "\n".join(
        line[len("Person:"):].strip()
        for line in transcript.splitlines()
        if line.startswith("Person:")
    ).lower()

    # Detect opt-out directly, independently of Gemini.
    if any(phrase in user_messages for phrase in OPT_OUT_PHRASES):

        intent_data.update({
            "intent": "opt-out",
            "make": None,
            "model": None,
            "body_type": None,
            "budget": None,
            "complete": True
        })

        return True, "Opt-out request detected and honored."

    # Refuse prohibited requests.
    if intent_data.get("out_of_scope_request") is True:
        return False, "Out-of-scope request. No preference saved."

    intent = intent_data.get("intent")

    if intent not in {"prefer", "none", "opt-out", "unclear"}:
        return False, "Invalid intent."

    # Never save an incomplete or unidentified preference.
    if intent == "prefer":

        car_identified = any([
            intent_data.get("make"),
            intent_data.get("model"),
            intent_data.get("body_type")
        ])

        if not car_identified:
            intent_data["intent"] = "unclear"
            intent_data["complete"] = False

            return True, "No identifiable car. No preference saved."

    return True, "Safety checks passed."
