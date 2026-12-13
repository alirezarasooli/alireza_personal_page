
const $ = (id) => document.getElementById(id);

let currentCallId = null;

let mediaStream = null;
let audioContext = null;
let microphoneSource = null;
let processorNode = null;

let recordedBuffers = [];
let recordingSampleRate = 0;
let isRecording = false;

let busy = false;


function setStatus(id, message, type = "") {
    const element = $(id);

    element.textContent = message;
    element.className = "status " + type;
}


async function apiRequest(url, options = {}) {
    const response = await fetch(url, options);

    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error("Invalid server response.");
    }

    if (!response.ok) {
        throw new Error(data.detail || "Request failed.");
    }

    return data;
}


// Load system information.
async function loadHealth() {
    try {
        const data = await apiRequest("/api/health");

        setStatus(
            "systemStatus",
            `سیستم آنلاین است | Prompt: ${data.prompt_version} | Gemini: ${data.gemini_model}`,
            "success"
        );

    } catch (error) {
        setStatus(
            "systemStatus",
            "خطا در اتصال به سرور: " + error.message,
            "error"
        );
    }
}


// Load eligible numbers.
async function loadPhones() {
    try {
        const data = await apiRequest("/api/phones");

        const select = $("phoneSelect");
        const previousValue = select.value;

        select.innerHTML = "";

        const eligible = data.phones.filter(
            phone => phone.status === "eligible"
        );

        if (eligible.length === 0) {
            select.add(new Option(
                "شماره مجاز موجود نیست",
                ""
            ));

            return;
        }

        eligible.forEach(phone => {
            select.add(new Option(
                `${phone.number} (ID: ${phone.id})`,
                phone.number
            ));
        });

        if (eligible.some(p => p.number === previousValue)) {
            select.value = previousValue;
        }

    } catch (error) {
        setStatus(
            "phoneStatus",
            error.message,
            "error"
        );
    }
}


// Add a simulated phone.
async function addPhone() {
    const number = $("newPhone").value.trim();

    if (!number) {
        alert("شماره آزمایشی را وارد کنید.");
        return;
    }

    try {
        await apiRequest("/api/phones", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ number })
        });

        $("newPhone").value = "";

        $("phoneStatus").textContent =
            "شماره با موفقیت ثبت شد.";

        await loadPhones();

    } catch (error) {
        $("phoneStatus").textContent = error.message;
    }
}


// Play WAV returned by Gemini TTS.

async function playAudio(base64Audio) {

    if (!base64Audio) {
        return false;
    }

    const binary = atob(base64Audio);
    const bytes = new Uint8Array(binary.length);

    for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }

    const blob = new Blob(
        [bytes],
        { type: "audio/wav" }
    );

    const audio = $("replyAudio");

    if (audio.src) {
        URL.revokeObjectURL(audio.src);
    }

    audio.src = URL.createObjectURL(blob);
    audio.classList.remove("hidden");

    audio.load();

    try {

        await audio.play();

        return true;

    } catch (error) {

        console.warn("Automatic audio playback blocked:", error);

        $("recordStatus").textContent =
            "صدای دستیار آماده است. برای شنیدن پیام، دکمه پخش صوت را بزنید.";

        return false;
    }
}


async function speakOpening(text) {

    $("recordStatus").textContent =
        "در حال تولید صدای خوشامدگویی...";

    $("replyAudio").classList.add("hidden");

    try {

        const data = await apiRequest("/api/speech", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ text })
        });

        const played = await playAudio(
            data.audio_base64
        );

        if (played) {

            $("recordStatus").textContent =
                "پیام خوشامدگویی پخش شد. می‌توانید صحبت کنید.";

        } else {

            $("recordStatus").textContent =
                "پیام خوشامدگویی آماده است. برای شنیدن روی دکمه ▶ کلیک کنید.";
        }

    } catch (error) {

        $("recordStatus").textContent =
            "تولید صدای خوشامدگویی ناموفق بود: " + error.message;
    }
}



// Add messages to transcript.
function appendMessage(speaker, message) {
    const transcript = $("transcript");

    const box = document.createElement("div");

    box.className =
        "message " +
        (speaker === "Agent" ? "agent" : "person");

    const title = document.createElement("strong");

    title.textContent =
        speaker === "Agent" ? "دستیار" : "شخص";

    const text = document.createElement("div");

    text.textContent = message;

    box.appendChild(title);
    box.appendChild(text);

    transcript.appendChild(box);

    transcript.scrollTop = transcript.scrollHeight;
}


// Start a simulated call.

async function startCall() {

    if (currentCallId || busy) return;

    const number = $("phoneSelect").value;

    if (!number) {
        alert("ابتدا یک شماره مجاز انتخاب کنید.");
        return;
    }

    busy = true;

    $("startCallButton").disabled = true;

    setStatus(
        "callStatus",
        "در حال شروع تماس...",
        "info"
    );

    try {

        // Start call on backend.
        const data = await apiRequest(
            "/api/calls/start",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ number })
            }
        );

        currentCallId = data.call_id;

        $("results").classList.add("hidden");

        $("activeCall").classList.remove("hidden");

        $("transcript").innerHTML = "";

        $("callId").textContent = data.call_id;

        // Show opening message.
        appendMessage(
            "Agent",
            data.opening
        );

        $("callStatus").textContent =
            "تماس شبیه‌سازی‌شده فعال است.";

        $("callStatus").className =
            "status success";

        $("startCallButton").classList.add("hidden");

        // Generate and play greeting audio.
        await speakOpening(data.opening);

    } catch (error) {

        currentCallId = null;

        setStatus(
            "callStatus",
            "شروع تماس ناموفق بود: " + error.message,
            "error"
        );

    } finally {

        busy = false;

        $("startCallButton").disabled = false;
    }
}



// Choose browser-supported recording format.
function getRecordingOptions() {
    const candidates = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/ogg;codecs=opus"
    ];

    for (const type of candidates) {
        if (MediaRecorder.isTypeSupported(type)) {
            return { mimeType: type };
        }
    }

    return {};
}



// Convert raw PCM samples into a valid WAV file.
function encodeWav(samples, sampleRate) {

    const bytesPerSample = 2;
    const dataLength = samples.length * bytesPerSample;

    const buffer = new ArrayBuffer(44 + dataLength);
    const view = new DataView(buffer);

    function writeString(offset, value) {
        for (let i = 0; i < value.length; i++) {
            view.setUint8(offset + i, value.charCodeAt(i));
        }
    }

    // WAV header
    writeString(0, "RIFF");
    view.setUint32(4, 36 + dataLength, true);
    writeString(8, "WAVE");

    // Format chunk
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, sampleRate, true);

    view.setUint32(
        28,
        sampleRate * bytesPerSample,
        true
    );

    view.setUint16(32, bytesPerSample, true);
    view.setUint16(34, 16, true);

    // Data chunk
    writeString(36, "data");
    view.setUint32(40, dataLength, true);

    let offset = 44;

    for (let i = 0; i < samples.length; i++) {

        const sample = Math.max(
            -1,
            Math.min(1, samples[i])
        );

        const pcm = sample < 0
            ? sample * 0x8000
            : sample * 0x7FFF;

        view.setInt16(offset, pcm, true);

        offset += 2;
    }

    return new Blob(
        [buffer],
        { type: "audio/wav" }
    );
}


// Start microphone recording using Web Audio API.
async function startRecording() {

    if (!currentCallId || busy || isRecording) return;

    if (
        !navigator.mediaDevices ||
        !navigator.mediaDevices.getUserMedia
    ) {
        alert("مرورگر به میکروفون دسترسی ندارد.");
        return;
    }

    try {

        mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true
            }
        });

        const AudioContextClass =
            window.AudioContext || window.webkitAudioContext;

        audioContext = new AudioContextClass();

        await audioContext.resume();

        recordingSampleRate = audioContext.sampleRate;

        recordedBuffers = [];

        microphoneSource =
            audioContext.createMediaStreamSource(mediaStream);

        processorNode =
            audioContext.createScriptProcessor(4096, 1, 1);

        processorNode.onaudioprocess = (event) => {

            if (!isRecording) return;

            const input =
                event.inputBuffer.getChannelData(0);

            recordedBuffers.push(
                new Float32Array(input)
            );

            // Prevent microphone audio feedback.
            event.outputBuffer.getChannelData(0).fill(0);
        };

        microphoneSource.connect(processorNode);

        processorNode.connect(audioContext.destination);

        isRecording = true;

        $("recordButton").disabled = true;
        $("stopButton").disabled = false;

        $("recordStatus").textContent =
            "در حال ضبط صدا... صحبت کنید.";

    } catch (error) {

        if (mediaStream) {
            mediaStream.getTracks().forEach(
                track => track.stop()
            );
        }

        isRecording = false;

        $("recordButton").disabled = false;

        $("recordStatus").textContent =
            "خطا در دسترسی به میکروفون: " + error.message;
    }
}


// Stop recording.
async function stopRecording() {

    if (!isRecording) return;

    isRecording = false;

    if (processorNode) {
        processorNode.onaudioprocess = null;
        processorNode.disconnect();
        processorNode = null;
    }

    if (microphoneSource) {
        microphoneSource.disconnect();
        microphoneSource = null;
    }

    if (mediaStream) {

        mediaStream.getTracks().forEach(
            track => track.stop()
        );

        mediaStream = null;
    }

    if (audioContext) {

        const context = audioContext;
        audioContext = null;

        await context.close();
    }

    $("stopButton").disabled = true;

    $("recordStatus").textContent =
        "ضبط تمام شد. در حال تبدیل به WAV و ارسال...";

    await uploadRecording();
}


// Upload WAV audio to Whisper and Gemini.
async function uploadRecording() {

    if (!currentCallId || recordedBuffers.length === 0) {

        $("recordButton").disabled = false;

        $("recordStatus").textContent =
            "صدایی ضبط نشده است.";

        return;
    }

    busy = true;

    try {

        const totalLength = recordedBuffers.reduce(
            (total, chunk) => total + chunk.length,
            0
        );

        const samples = new Float32Array(totalLength);

        let offset = 0;

        for (const chunk of recordedBuffers) {

            samples.set(chunk, offset);

            offset += chunk.length;
        }

        // Create actual WAV instead of WebM.
        const wavBlob = encodeWav(
            samples,
            recordingSampleRate
        );

        if (wavBlob.size < 1000) {
            throw new Error("صدای ضبط‌شده خیلی کوتاه یا خالی است.");
        }

        const form = new FormData();

        form.append(
            "file",
            wavBlob,
            "recording.wav"
        );

        const data = await apiRequest(
            `/api/calls/${currentCallId}/turn`,
            {
                method: "POST",
                body: form
            }
        );

        // Show recognized user speech.
        appendMessage(
            "Person",
            data.heard_text
        );

        // Show Gemini response.
        appendMessage(
            "Agent",
            data.reply
        );

        // Play Gemini response.
        await playAudio(data.audio_base64);

        $("recordStatus").textContent =
            "پاسخ دریافت شد. می‌توانید دوباره صحبت کنید.";

    } catch (error) {

        $("recordStatus").textContent =
            "خطا در پردازش صدا: " + error.message;

    } finally {

        busy = false;

        recordedBuffers = [];

        $("recordButton").disabled = false;
        $("stopButton").disabled = true;
    }
}



// Finish conversation and save the intent.


async function finishCall() {

    if (!currentCallId) {

        alert("تماس فعالی برای پایان دادن وجود ندارد.");

        return;
    }

    if (busy) return;

    if (isRecording) {

        alert("ابتدا ضبط صدا را متوقف و ارسال کنید.");

        return;
    }

    busy = true;

    $("finishCallButton").disabled = true;

    $("recordButton").disabled = true;

    setStatus(
        "callStatus",
        "در حال استخراج اطلاعات و ذخیره نتیجه...",
        "info"
    );

    $("recordStatus").textContent =
        "در حال استخراج Intent، بررسی Safety Gate و ذخیره اطلاعات...";

    try {

        // 1. Finalize the call.
        const data = await apiRequest(
            `/api/calls/${currentCallId}/finish`,
            { method: "POST" }
        );

        const intent = data.intent;

        // 2. Show safety result.
        setStatus(
            "gateStatus",
            `Safety Gate: ${data.gate_passed ? "PASS" : "FAIL"} | ${data.gate_reason}`,
            data.gate_passed ? "success" : "error"
        );

        // 3. Display extracted intent.
        const fields = {

            "Phone": intent.phone,
            "Intent": intent.intent,
            "Make": intent.make,
            "Model": intent.model,
            "Body Type": intent.body_type,
            "Budget": intent.budget,
            "Complete": intent.complete

        };

        const grid = $("intentGrid");

        grid.innerHTML = "";

        Object.entries(fields).forEach(([key, value]) => {

            const item = document.createElement("div");

            item.className = "result-item";

            const label = document.createElement("small");

            label.textContent = key;

            const content = document.createElement("strong");

            content.textContent =
                value === null || value === undefined
                    ? "—"
                    : String(value);

            item.appendChild(label);

            item.appendChild(content);

            grid.appendChild(item);

        });

        // 4. Display database record.
        $("databaseResult").textContent =
            JSON.stringify({

                database_result: data.database_result,

                saved_record: data.saved_record

            }, null, 2);

        // 5. Display complete transcript.
        $("fullTranscript").textContent =
            data.transcript;

        $("results").classList.remove("hidden");

        // 6. Mark call as finished.
        setStatus(
            "callStatus",
            "تماس با موفقیت پایان یافت و نتیجه ثبت شد.",
            "success"
        );

        $("recordStatus").textContent =
            "تماس پایان یافته است. برای تماس جدید، یک شماره مجاز انتخاب کنید.";

        // 7. Clear active call ID.
        currentCallId = null;

        // 8. Reset microphone controls.
        isRecording = false;

        recordedBuffers = [];

        if (mediaStream) {

            mediaStream.getTracks().forEach(
                track => track.stop()
            );

            mediaStream = null;
        }

        if (audioContext) {

            const oldContext = audioContext;

            audioContext = null;

            await oldContext.close();
        }

        if (processorNode) {

            processorNode.disconnect();

            processorNode = null;
        }

        if (microphoneSource) {

            microphoneSource.disconnect();

            microphoneSource = null;
        }

        $("recordButton").disabled = false;

        $("stopButton").disabled = true;

        // 9. Hide the completed call section.
        $("activeCall").classList.add("hidden");

        // 10. Restore the new call button.
        $("startCallButton").classList.remove("hidden");

        $("startCallButton").disabled = false;

        // 11. Refresh eligible phone numbers.
        await loadPhones();

        // 12. Show final results.
        $("results").scrollIntoView({
            behavior: "smooth",
            block: "start"
        });

    } catch (error) {

        setStatus(
            "callStatus",
            "خطا در پایان تماس: " + error.message,
            "error"
        );

        $("recordStatus").textContent =
            "خطا در ثبت نتیجه: " + error.message;

    } finally {

        busy = false;

        $("finishCallButton").disabled = false;
    }
}



// Load daily scheduler status and execution history.
async function loadScheduler() {

    try {

        const status = await apiRequest(
            "/api/scheduler/status"
        );

        const runningText = status.running
            ? "فعال"
            : "غیرفعال";

        setStatus(
            "schedulerStatus",
            `وضعیت: ${runningText} | ساعت روزانه: ${status.daily_call_time} | منطقه زمانی: ${status.timezone} | اجرای بعدی: ${status.next_run_time || "نامشخص"}`,
            status.running ? "success" : "error"
        );

        const history = await apiRequest(
            "/api/scheduler/history"
        );

        $("schedulerHistory").textContent =
            JSON.stringify(history.history, null, 2);

    } catch (error) {

        setStatus(
            "schedulerStatus",
            "خطا در دریافت اطلاعات زمان‌بندی: " + error.message,
            "error"
        );
    }
}


// Run the daily job immediately for testing.
async function runSchedulerNow() {

    const button = $("runSchedulerButton");

    button.disabled = true;

    setStatus(
        "schedulerStatus",
        "Job در حال بررسی شماره‌های مجاز است...",
        "info"
    );

    try {

        const data = await apiRequest(
            "/api/scheduler/run-now",
            { method: "POST" }
        );

        const result = data.result;

        setStatus(
            "schedulerStatus",
            `Job با موفقیت اجرا شد. شماره‌های مجاز: ${result.eligible_count} | تماس‌های آغازشده: ${result.started_count} | ردشده: ${result.skipped_count} | خطا: ${result.failed_count}`,
            "success"
        );

        await loadScheduler();
        await loadPhones();

    } catch (error) {

        setStatus(
            "schedulerStatus",
            "اجرای Job ناموفق بود: " + error.message,
            "error"
        );

    } finally {

        button.disabled = false;
    }
}


// Button events.
$("refreshButton").addEventListener("click", async () => {
    await loadHealth();
    await loadPhones();
});

$("addPhoneButton").addEventListener(
    "click",
    addPhone
);

$("startCallButton").addEventListener(
    "click",
    startCall
);

$("recordButton").addEventListener(
    "click",
    startRecording
);

$("stopButton").addEventListener(
    "click",
    stopRecording
);

$("finishCallButton").addEventListener(
    "click",
    finishCall
);

$("runSchedulerButton").addEventListener(
    "click",
    runSchedulerNow
);

$("refreshSchedulerButton").addEventListener(
    "click",
    loadScheduler
);

// Initial loading.
loadHealth();
loadPhones();
loadScheduler();
