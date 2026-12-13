
import os
import base64

from io import BytesIO
from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

client = OpenAI(
    api_key=os.getenv("GAPGPT_API_KEY"),
    base_url=os.getenv("GAPGPT_BASE_URL"),
    timeout=120
)

WHISPER_MODEL = "gapgpt/whisper-1"
TTS_MODEL = "gemini-3.8-flash-tts"


def transcribe_audio(audio_bytes, filename, content_type):

    if not audio_bytes:
        raise ValueError("Audio file is empty.")

    if len(audio_bytes) > 20 * 1024 * 1024:
        raise ValueError("Audio file is too large. Maximum: 20 MB.")

    audio_file = BytesIO(audio_bytes)

    response = client.audio.transcriptions.create(
        model=WHISPER_MODEL,
        file=(
            filename,
            audio_file,
            content_type
        )
    )

    transcript = response.text.strip()

    if not transcript:
        raise ValueError("No speech was recognized.")

    return transcript


def synthesize_speech(text):

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    response = client.audio.speech.create(
        model=TTS_MODEL,
        voice="Kore",
        input=text
    )

    audio_bytes = response.content

    # Gemini TTS should return a WAV file.
    if not audio_bytes.startswith(b"RIFF"):
        raise ValueError("TTS returned an invalid WAV file.")

    if audio_bytes[8:12] != b"WAVE":
        raise ValueError("Invalid WAV header.")

    return base64.b64encode(audio_bytes).decode("ascii")
