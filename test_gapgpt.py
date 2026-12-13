
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

api_key = os.getenv("GAPGPT_API_KEY")
base_url = os.getenv("GAPGPT_BASE_URL")

if not api_key or not base_url:
    raise ValueError("API key or base URL is missing.")

client = OpenAI(
    api_key=api_key,
    base_url=base_url
)

try:
    models = client.models.list()

    print("Connected to GapGPT successfully!")
    print("\nAvailable Gemini and audio models:\n")

    for model in models.data:
        name = model.id.lower()

        if "gemini" in name or "whisper" in name:
            print(model.id)

except Exception as error:
    print("Connection failed:", error)
