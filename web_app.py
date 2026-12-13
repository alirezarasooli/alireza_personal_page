from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from fastapi import (
    FastAPI,
    HTTPException,
    UploadFile,
    File
)
from contextlib import asynccontextmanager
from datetime import datetime

from database import TEHRAN_TZ

from scheduler import (
    start_scheduler,
    stop_scheduler,
    run_daily_job,
    get_scheduler_status,
    get_scheduler_history
)

from fastapi.responses import JSONResponse
from pydantic import BaseModel

from database import (
    init_db,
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

from audio_services import (
    transcribe_audio,
    synthesize_speech
)


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Start daily scheduler.
    start_scheduler()

    yield

    # Stop scheduler when server shuts down.
    stop_scheduler()


app = FastAPI(
    title="Car Preference Voice Agent",
    description="Gemini-powered car preference survey",
    version="1.0",
    lifespan=lifespan
)


# Active simulated conversations.
ACTIVE_CALLS = {}


# Initialize database.
init_db()

# Register one default simulated number.
DEFAULT_PHONE = "SIMULATED-WEB-001"

existing = list_phone_numbers()

if not any(p["number"] == DEFAULT_PHONE for p in existing):
    add_phone_number(DEFAULT_PHONE)


class PhoneRequest(BaseModel):
    number: str


class StartCallRequest(BaseModel):
    number: str


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "prompt_version": PROMPT_VERSION,
        "gemini_model": "gemini-3.8-flash",
        "whisper_model": "gapgpt/whisper-1",
        "tts_model": "gemini-3.8-flash-tts"
    }


@app.get("/api/phones")
def get_phones():
    return {
        "phones": list_phone_numbers()
    }


@app.post("/api/phones")
def create_phone(request: PhoneRequest):

    number = request.number.strip()

    if not number:
        raise HTTPException(
            status_code=400,
            detail="Phone number cannot be empty."
        )

    try:
        phone_id = add_phone_number(number)

    except Exception as error:
        if "UNIQUE constraint failed" in str(error):
            raise HTTPException(
                status_code=409,
                detail="This number is already registered."
            )

        raise HTTPException(
            status_code=500,
            detail="Could not register phone number."
        )

    return {
        "id": phone_id,
        "number": number,
        "status": "eligible"
    }



@app.post("/api/calls/start")
def start_simulated_call(request: StartCallRequest):

    number = request.number.strip()

    if any(
        conversation.phone_number == number
        for conversation in ACTIVE_CALLS.values()
    ):
        raise HTTPException(
            status_code=409,
            detail="This number already has an active session."
        )

    try:
        # Find the registered phone.
        with get_connection() as conn:

            person = conn.execute("""
                SELECT id, status
                FROM phone_numbers
                WHERE number = ?
            """, (number,)).fetchone()

        if person is None:
            raise PermissionError(
                "Number is not on the registered list."
            )

        if person["status"] == "opt-out":
            raise PermissionError(
                "This person opted out."
            )

        today = datetime.now(
            TEHRAN_TZ
        ).date().isoformat()

        # Reuse an existing scheduled call if available.
        with get_connection() as conn:

            pending = conn.execute("""
                SELECT call_id
                FROM call_logs
                WHERE phone_number_id = ?
                  AND call_date = ?
                  AND call_status = 'in_progress'
                ORDER BY called_at DESC
                LIMIT 1
            """, (
                person["id"],
                today
            )).fetchone()

        if pending:

            call_id = pending["call_id"]
            scheduled_call_reused = True

        else:

            call_id = start_call(
                number,
                prompt_version=PROMPT_VERSION
            )

            scheduled_call_reused = False

        conversation = CarPreferenceConversation(number)

        opening = conversation.start()

        ACTIVE_CALLS[call_id] = conversation

        return {
            "call_id": call_id,
            "phone": number,
            "prompt_version": PROMPT_VERSION,
            "opening": opening,
            "scheduled_call_reused": scheduled_call_reused
        }

    except PermissionError as error:

        raise HTTPException(
            status_code=403,
            detail=str(error)
        )

    except HTTPException:
        raise

    except Exception as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )



@app.post("/api/calls/{call_id}/turn")
def process_audio_turn(
    call_id: str,
    file: UploadFile = File(...)
):

    conversation = ACTIVE_CALLS.get(call_id)

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Active call not found."
        )

    audio_bytes = file.file.read()

    content_type = file.content_type or "application/octet-stream"

    allowed_types = {
        "audio/webm",
        "audio/ogg",
        "audio/wav",
        "audio/mpeg",
        "audio/mp4",
        "audio/x-m4a"
    }

    # MediaRecorder may append codecs to the MIME type.
    normalized_type = content_type.split(";")[0].strip().lower()

    if normalized_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio type: {content_type}"
        )

    try:
        # 1. Convert audio to text.
        user_text = transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "recording.webm",
            content_type=normalized_type
        )

        # 2. Send transcript to Gemini.
        reply = conversation.reply(user_text)

        # 3. Convert reply into audio.
        audio = synthesize_speech(reply)

    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"Audio processing failed: {error}"
        )

    return {
        "heard_text": user_text,
        "reply": reply,
        "audio_base64": audio
    }


@app.post("/api/calls/{call_id}/finish")
def end_simulated_call(call_id: str):

    conversation = ACTIVE_CALLS.get(call_id)

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Active call not found."
        )

    try:
        # 1. Get the entire transcript.
        transcript = conversation.get_transcript()

        # 2. Extract intent from the full conversation.
        intent_data = conversation.extract_intent()

        # 3. Run the safety gate.
        gate_passed, gate_reason = check_safety_gate(
            conversation.phone_number,
            intent_data,
            transcript
        )

        # 4. Save result to SQLite.
        database_result = finish_call(
            call_id=call_id,
            transcript=transcript,
            intent_data=intent_data,
            gate_passed=gate_passed,
            gate_reason=gate_reason
        )

        # 5. Read saved preference.
        with get_connection() as conn:

            row = conn.execute("""
                SELECT *
                FROM preference_records
                WHERE call_id = ?
            """, (call_id,)).fetchone()

            saved_record = dict(row) if row else None

        del ACTIVE_CALLS[call_id]

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not finish call: {error}"
        )

    return {
        "call_id": call_id,
        "transcript": transcript,
        "intent": intent_data,
        "gate_passed": gate_passed,
        "gate_reason": gate_reason,
        "database_result": database_result,
        "saved_record": saved_record
    }


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)


@app.get("/api/scheduler/status")
def scheduler_status_api():
    return get_scheduler_status()


@app.get("/api/scheduler/history")
def scheduler_history_api():
    return {
        "history": get_scheduler_history()
    }


@app.post("/api/scheduler/run-now")
def scheduler_run_now_api():

    try:
        result = run_daily_job()

        return {
            "success": True,
            "result": result
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Daily job failed: {error}"
        )



class SpeechRequest(BaseModel):
    text: str


@app.post("/api/speech")
def generate_speech(request: SpeechRequest):

    if not request.text.strip():
        raise HTTPException(
            status_code=400,
            detail="Speech text cannot be empty."
        )

    try:
        audio = synthesize_speech(request.text)

        return {
            "audio_base64": audio
        }

    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail=f"TTS failed: {error}"
        )
