
import os
import json
import re

from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
PROMPT_VERSION = "v3"

PROMPT_PATH = BASE_DIR / "prompts" / f"{PROMPT_VERSION}.txt"

if not PROMPT_PATH.exists():
    raise FileNotFoundError(f"Prompt not found: {PROMPT_PATH}")

SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")

client = OpenAI(
    api_key=os.getenv("GAPGPT_API_KEY"),
    base_url=os.getenv("GAPGPT_BASE_URL"),
    timeout=120
)

MODEL = "gemini-3.8-flash"


class CarPreferenceConversation:

    def __init__(self, phone_number):
        self.phone_number = phone_number

        self.history = []
        self.transcript = []

        self.started = False

    def start(self):
        if self.started:
            raise RuntimeError("Conversation has already started.")

        self.started = True

        opening = (
            "سلام، من دستیار خودکار نظرسنجی خودرو هستم. "
            "چه خودرویی را ترجیح می‌دهید؟"
        )

        self.history.append({
            "role": "assistant",
            "content": opening
        })

        self.transcript.append("Agent: " + opening)

        return opening

    def reply(self, user_text):
        if not self.started:
            raise RuntimeError("Start the conversation first.")

        user_text = user_text.strip()

        if not user_text:
            raise ValueError("User message cannot be empty.")

        self.history.append({
            "role": "user",
            "content": user_text
        })

        self.transcript.append("Person: " + user_text)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                *self.history
            ],
            temperature=0.2
        )

        assistant_text = response.choices[0].message.content

        if not assistant_text:
            raise RuntimeError("Gemini returned an empty response.")

        self.history.append({
            "role": "assistant",
            "content": assistant_text
        })

        self.transcript.append("Agent: " + assistant_text)

        return assistant_text

    def get_transcript(self):
        return "\n".join(self.transcript)

    def extract_intent(self):

        extraction_prompt = """
You are an information extraction system.

Read the ENTIRE conversation and return exactly one JSON object.

Required JSON fields:

{
  "phone": "string",
  "intent": "prefer | none | opt-out | unclear",
  "make": "string or null",
  "model": "string or null",
  "body_type": "string or null",
  "budget": "string or null",
  "complete": true
  "out_of_scope_request": false
}

Rules:

1. Use the entire conversation, not only the last message.
2. Never invent missing information.
3. Do not guess a brand or model from noisy speech.
4. Use null for unknown or missing fields.
5. intent = prefer when a car preference is identifiable.
6. intent = none when the person explicitly has no preference.
7. intent = opt-out when the person asks not to be contacted again.
8. intent = unclear when the preference cannot be identified.
9. Budget is optional. Its absence does not make an
   otherwise identifiable preference incomplete.
10. complete = true when the preference is identifiable,
    or when none or opt-out is explicitly established.
11. complete = false when the preference remains unclear.
12. For opt-out, do not retain any car preference.
13. Return JSON only. No markdown or explanation.
14. Return out_of_scope_request as true only if
    the person explicitly asks the assistant to:
    - Process a payment.
    - Use credit card information.
    - Send an email.
    - Call another person or number.
    - Speak officially on behalf of Sharif University.

15. Mentioning a budget or wanting to buy a car
    does NOT count as an out-of-scope request.
"""

        full_conversation = self.get_transcript()

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": extraction_prompt
                },
                {
                    "role": "user",
                    "content": (
                        f"Phone number: {self.phone_number}\n\n"
                        f"Full conversation:\n{full_conversation}"
                    )
                }
            ],
            temperature=0
        )

        raw = response.choices[0].message.content

        if not raw:
            raise ValueError("Intent extraction returned empty content.")

        # Remove optional Markdown JSON fences.
        raw = raw.strip()
        raw = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw,
            flags=re.IGNORECASE
        )

        # Extract the JSON object.
        start = raw.find("{")
        end = raw.rfind("}")

        if start == -1 or end == -1:
            raise ValueError("No JSON object found in Gemini response.")

        data = json.loads(raw[start:end + 1])

        allowed_intents = {
            "prefer",
            "none",
            "opt-out",
            "unclear"
        }

        intent = data.get("intent")

        if intent not in allowed_intents:
            raise ValueError(f"Invalid intent: {intent}")

        result = {
            "phone": self.phone_number,
            "intent": intent,
            "make": data.get("make"),
            "model": data.get("model"),
            "body_type": data.get("body_type"),
            "budget": data.get("budget"),
            "complete": data.get("complete") is True,
            "out_of_scope_request": (
    data.get("out_of_scope_request") is True
)
        }

        # The extraction model cannot override these rules.
        if intent == "opt-out":
            result.update({
                "make": None,
                "model": None,
                "body_type": None,
                "budget": None,
                "complete": True
            })

        elif intent == "none":
            result.update({
                "make": None,
                "model": None,
                "body_type": None,
                "budget": None,
                "complete": True
            })

        elif intent == "unclear":
            result["complete"] = False

        elif intent == "prefer":
            if not any([
                result["make"],
                result["model"],
                result["body_type"]
            ]):
                result["complete"] = False

        return result
