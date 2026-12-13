

import os
import wave

from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GAPGPT_API_KEY"),
    base_url=os.getenv("GAPGPT_BASE_URL"),
    timeout=120
)

text = (
    "سلام! برای یک نظرسنجی درباره علاقه‌مندی به خودرو "
    "با شما تماس گرفته‌ام. چه خودرویی را ترجیح می‌دهید؟"
)


# Step 1: Generate audio
try:
    print("--- Testing Gemini TTS ---")

    response = client.audio.speech.create(
        model="gemini-3.8-flash-tts",
        voice="Kore",
        input=text
    )

    audio_bytes = response.content

    if not audio_bytes:
        raise ValueError("The generated audio is empty.")

    print("Audio size:", len(audio_bytes), "bytes")
    print("Audio header:", audio_bytes[:12])

except Exception as error:
    print("TTS failed:", type(error).__name__, error)
    raise SystemExit(1)


# Step 2: Detect actual audio format
if audio_bytes.startswith(b"RIFF") and audio_bytes[8:12] == b"WAVE":
    extension = ".wav"
    mime_type = "audio/wav"

elif (
    audio_bytes.startswith(b"ID3")
    or (
        len(audio_bytes) >= 2
        and audio_bytes[0] == 0xFF
        and (audio_bytes[1] & 0xE0) == 0xE0
    )
):
    extension = ".mp3"
    mime_type = "audio/mpeg"

else:
    Path("audio_debug.bin").write_bytes(audio_bytes)

    print("Unknown audio format!")
    print("Header hex:", audio_bytes[:32].hex())
    print("Saved raw output to audio_debug.bin")

    raise SystemExit(1)


audio_path = Path("tts_test" + extension)
audio_path.write_bytes(audio_bytes)

print("\nDetected format:", extension)
print("Audio saved:", audio_path.resolve())


# Step 3: Validate WAV if applicable
if extension == ".wav":
    try:
        with wave.open(str(audio_path), "rb") as wav:
            frames = wav.readframes(wav.getnframes())

            expected_size = (
                wav.getnframes()
                * wav.getnchannels()
                * wav.getsampwidth()
            )

            print("Sample rate:", wav.getframerate())
            print("Channels:", wav.getnchannels())

            if len(frames) != expected_size:
                raise ValueError("WAV audio is incomplete.")

            print("WAV validation successful!")

    except Exception as error:
        print("WAV validation failed:", error)
        raise SystemExit(1)


# Step 4: Transcribe audio using Whisper
try:
    print("\n--- Testing Whisper ---")

    with audio_path.open("rb") as audio_file:
        transcription = client.audio.transcriptions.create(
            model="gapgpt/whisper-1",
            file=(
                audio_path.name,
                audio_file,
                mime_type
            )
        )

    print("\nTranscription successful!")
    print("Recognized text:")
    print(transcription.text)

except Exception as error:
    print("\nTranscription failed!")
    print(type(error).__name__, error)
