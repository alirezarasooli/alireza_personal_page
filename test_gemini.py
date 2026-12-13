
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GAPGPT_API_KEY"),
    base_url=os.getenv("GAPGPT_BASE_URL"),
    timeout=60
)

try:
    print("Testing Gemini 3.8 Flash...\n")

    response = client.chat.completions.create(
        model="gemini-3.8-flash",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a friendly car preference "
                    "survey assistant. Speak Persian."
                )
            },
            {
                "role": "user",
                "content": "سلام. من ماشین تویوتا کرولا هیبریدی را دوست دارم."
            }
        ],
        temperature=0.2
    )

    answer = response.choices[0].message.content

    print("Gemini response:")
    print(answer)

    print("\nGemini API test successful!")

except Exception as error:
    print("\nGemini API test failed!")
    print(type(error).__name__, error)
