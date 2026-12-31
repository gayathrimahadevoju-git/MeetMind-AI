"""
MeetMind AI v0.9 — Unified Live + Upload Meeting Assistant

Features:
- Live microphone transcription in Roman-script Tenglish.
- Simultaneous local WAV capture of live audio.
- Upload existing audio recordings.
- Shared Sarvam Batch pipeline for Tenglish + English translation.
- Optional speaker diarization, manual speaker-name confirmation,
  speaker speaking-time estimates, and speaker-aware AI meeting notes.

Keep .env beside this file. Never share your API key.
"""

import io
import json
import os
import queue
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import requests
import streamlit as st
from dotenv import load_dotenv

from auth import signup, login, logout
from database import get_supabase_client

load_dotenv()
API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
STT_MODEL = "saaras:v4"
CHAT_MODEL = "sarvam-105b-conversations"

st.set_page_config(
    page_title="MeetMind AI | Meeting Assistant",
    page_icon="🎙️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Premium dark navy + electric purple visual system.
st.markdown("""
<style>
:root {
  --mm-bg: #080b18;
  --mm-panel: #11172a;
  --mm-panel-2: #171e35;
  --mm-border: rgba(148, 163, 184, .16);
  --mm-text: #f4f5ff;
  --mm-muted: #9aa5c2;
  --mm-purple: #8b5cf6;
  --mm-cyan: #22d3ee;
}
.stApp {
  background:
    radial-gradient(ellipse at 75% -10%, rgba(91, 33, 182, .22), transparent 38%),
    radial-gradient(ellipse at 0% 35%, rgba(34, 211, 238, .07), transparent 32%),
    var(--mm-bg);
  color: var(--mm-text);
}
[data-testid="stHeader"] { background: rgba(8, 11, 24, .82); }
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0d1224 0%, #090d1b 100%);
  border-right: 1px solid var(--mm-border);
}
[data-testid="stSidebar"] > div { padding-top: 1.4rem; }
.block-container { max-width: 1440px; padding-top: 2rem; padding-bottom: 3rem; }
h1, h2, h3 { color: var(--mm-text) !important; letter-spacing: -.035em; }
p, label, [data-testid="stMarkdownContainer"] { color: inherit; }
small, [data-testid="stCaptionContainer"] { color: var(--mm-muted) !important; }
[data-testid="stVerticalBlockBorderWrapper"] {
  background: linear-gradient(145deg, rgba(20, 27, 49, .94), rgba(13, 18, 34, .96));
  border: 1px solid var(--mm-border);
  border-radius: 18px;
  box-shadow: 0 14px 40px rgba(0,0,0,.18);
}
[data-testid="stMetric"] {
  background: rgba(23, 30, 53, .72);
  border: 1px solid var(--mm-border);
  padding: 16px 18px;
  border-radius: 15px;
}
[data-testid="stMetricValue"] { color: #fff !important; }
.stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
  border: 1px solid rgba(167, 139, 250, .38);
  border-radius: 11px;
  color: #fff;
  background: linear-gradient(110deg, #6d28d9, #8b5cf6);
  font-weight: 650;
  min-height: 2.7rem;
  transition: transform .15s ease, filter .15s ease;
}
.stButton > button:hover, .stFormSubmitButton > button:hover,
.stDownloadButton > button:hover { filter: brightness(1.13); transform: translateY(-1px); }
button[kind="secondary"] {
  background: rgba(30, 41, 69, .8) !important;
  border: 1px solid var(--mm-border) !important;
}
input, textarea, [data-baseweb="select"] > div {
  background: #10172b !important;
  border-color: rgba(148, 163, 184, .22) !important;
  border-radius: 10px !important;
  color: #f4f5ff !important;
}
[data-testid="stTabs"] button {
  color: var(--mm-muted);
  font-weight: 600;
}
[data-testid="stTabs"] button[aria-selected="true"] {
  color: #c4b5fd !important;
  border-bottom-color: var(--mm-purple) !important;
}
[data-testid="stAlert"] { border-radius: 13px; }
hr { border-color: var(--mm-border); }
.mm-brand {
  display:flex; align-items:center; gap:14px; margin: 0 0 1.6rem 0;
}
.mm-logo {
  width:52px; height:52px; display:flex; align-items:center; justify-content:center;
  border-radius:16px; font-size:27px;
  background:linear-gradient(145deg, rgba(139,92,246,.30), rgba(34,211,238,.13));
  border:1px solid rgba(167,139,250,.32);
  box-shadow:0 8px 30px rgba(109,40,217,.22);
}
.mm-brand h1 { margin:0; font-size:2rem; font-weight:800; }
.mm-brand p { margin:3px 0 0; color:var(--mm-muted); font-size:.9rem; }
.mm-eyebrow {
  color:#c4b5fd; text-transform:uppercase; letter-spacing:.16em;
  font-size:.72rem; font-weight:750;
}
.mm-hero {
  padding: 26px 30px; border-radius:22px; margin: 0 0 1.6rem;
  background:linear-gradient(115deg, rgba(109,40,217,.24), rgba(17,24,49,.88) 55%, rgba(8,145,178,.13));
  border:1px solid rgba(167,139,250,.22);
}
.mm-hero h2 { margin:.35rem 0 .4rem; font-size:1.75rem; }
.mm-hero p { color:var(--mm-muted); margin:0; }
.mm-pill {
  display:inline-block; padding:5px 10px; border-radius:999px;
  color:#c4b5fd; background:rgba(139,92,246,.13);
  border:1px solid rgba(167,139,250,.24); font-size:.75rem; font-weight:650;
}
</style>
""", unsafe_allow_html=True)

def render_brand():
    st.markdown(
        '<div class="mm-brand"><div class="mm-logo">🎙️</div>'
        '<div><h1>MeetMind AI</h1>'
        '<p>Understand every conversation. Capture every commitment.</p></div></div>',
        unsafe_allow_html=True,
    )

render_brand()


# -------------------- ACCOUNT AUTHENTICATION --------------------
if "user" not in st.session_state or not st.session_state.get("access_token"):
    st.markdown(
        '<div class="mm-hero"><div class="mm-eyebrow">MEETMIND AI · WORKSPACE</div>'
        '<h2>Your meetings, organized intelligently.</h2>'
        '<p>Live Tenglish transcription, speaker intelligence and clear action items.</p></div>',
        unsafe_allow_html=True,
    )
    login_tab, signup_tab = st.tabs(["Login", "Create account"])

    with login_tab:
        with st.form("meetmind_login_form"):
            email = st.text_input("Email address", key="login_email")
            password = st.text_input("Password", type="password", key="login_password")
            login_submitted = st.form_submit_button("Login", type="primary")
        if login_submitted:
            if not email.strip() or not password:
                st.error("Enter both your email and password.")
            else:
                ok, message = login(email.strip(), password)
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)

    with signup_tab:
        with st.form("meetmind_signup_form"):
            new_email = st.text_input("Email address", key="signup_email")
            new_password = st.text_input("Password (at least 6 characters)", type="password", key="signup_password")
            confirm_password = st.text_input("Confirm password", type="password", key="signup_confirm_password")
            signup_submitted = st.form_submit_button("Create account", type="primary")
        if signup_submitted:
            if not new_email.strip() or not new_password:
                st.error("Enter an email address and password.")
            elif len(new_password) < 6:
                st.error("Use a password with at least 6 characters.")
            elif new_password != confirm_password:
                st.error("The passwords do not match.")
            else:
                ok, message = signup(new_email.strip(), new_password)
                if ok:
                    st.success(message)
                    if st.session_state.get("user"):
                        st.rerun()
                else:
                    st.error(message)

    st.info("If email confirmation is enabled in Supabase, confirm your email before logging in.")
    st.stop()

# Restore the authenticated database role on every Streamlit rerun.
try:
    get_supabase_client().postgrest.auth(st.session_state["access_token"])
except Exception as exc:
    st.error(f"Could not restore your secure database session: {exc}")
    logout()
    st.stop()

with st.sidebar:
    st.caption(f"Signed in as: {st.session_state['user'].email}")
    if st.button("Log out", key="meetmind_logout"):
        logout()
        st.rerun()

# ---------------------------------------------------------------

if not API_KEY:
    st.error("SARVAM_API_KEY not found. Keep your existing .env file beside this Python file.")
    st.stop()

try:
    from av import AudioResampler
    from streamlit_webrtc import webrtc_streamer, WebRtcMode
    from websockets.sync.client import connect as ws_connect
    from sarvamai import SarvamAI
except Exception as exc:
    st.error(f"Missing dependency: {exc}. Install the packages in the setup instructions.")
    st.stop()

DEFAULTS = {
    "live_final_lines": [],
    "live_error": "",
    "live_status": "Waiting to start",
    "live_recording_wav": None,
    "live_recording_name": None,
    "live_recording_chunks": [],
    "live_capture_active": False,
    "live_meeting_started_at": None,
    "meeting_tenglish": "",
    "meeting_english": "",
    "meeting_entries": [],
    "meeting_filename": "",
    "meeting_kind": "",
    "meeting_summary": "",
    "meeting_processed": False,
}
for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value

with st.sidebar:
    st.header("Meeting settings")
    language_code = st.selectbox(
        "Expected language", ["te-IN", "unknown", "en-IN"], index=0,
        help="Choose te-IN for meetings mainly spoken in Telugu mixed with English."
    )
    speaker_count_choice = st.selectbox(
        "Number of speakers", ["Auto-detect"] + [str(n) for n in range(2, 21)], index=0
    )
    enable_diarization = st.checkbox(
        "Identify speakers after meeting", value=True,
        help="Uses diarization in the batch transcription job. Additional usage charges may apply."
    )
    st.caption("Live: Sarvam Realtime")
    st.caption("Post-meeting: Saaras v4 Batch + Sarvam 105B")

def build_ws_url():
    params = {
        "model": "saaras:v4", "language_code": "te-IN", "mode": "translit",
        "stream_type": "balanced", "encoding": "linear16", "sample_rate": "16000",
        "endpointing": "vad", "silence_duration_ms": "800", "min_speech_duration_ms": "250",
    }
    return "wss://api.sarvam.ai/speech-to-text-realtime/ws?" + urlencode(params)

def run_batch_transcription(client, audio_path: Path, output_dir: Path, mode: str, diarize: bool = False):
    job_kwargs = {"model": STT_MODEL, "mode": mode}
    if language_code != "unknown":
        job_kwargs["language_code"] = language_code
    if diarize:
        job_kwargs["with_diarization"] = True
        if speaker_count_choice != "Auto-detect":
            job_kwargs["num_speakers"] = int(speaker_count_choice)
    job = client.speech_to_text_job.create_job(**job_kwargs)
    job.upload_files(file_paths=[str(audio_path)])
    job.start()
    job.wait_until_complete()
    file_results = job.get_file_results()
    successful = file_results.get("successful", [])
    failed = file_results.get("failed", [])
    if not successful:
        details = "; ".join(x.get("error_message", "Unknown batch error") for x in failed)
        raise RuntimeError(f"Sarvam Batch API failed for '{mode}'. {details}")
    job.download_outputs(output_dir=str(output_dir))
    json_files = sorted(output_dir.glob("*.json"))
    if not json_files:
        raise RuntimeError(f"No JSON output returned for '{mode}'.")
    result = json.loads(json_files[0].read_text(encoding="utf-8"))
    transcript = result.get("transcript")
    if not isinstance(transcript, str) or not transcript.strip():
        raise RuntimeError(f"Sarvam returned an empty '{mode}' transcript.")
    return transcript.strip(), result

def process_meeting_audio(audio_bytes: bytes, filename: str, kind: str):
    client = SarvamAI(api_subscription_key=API_KEY)
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        audio_path = root / Path(filename).name
        audio_path.write_bytes(audio_bytes)
        translit_dir = root / "translit"
        translate_dir = root / "translate"
        translit_dir.mkdir()
        translate_dir.mkdir()
        with st.spinner("Step 1/2: Creating Roman-script Tenglish transcript and speaker timeline..."):
            tenglish, translit_result = run_batch_transcription(
                client, audio_path, translit_dir, "translit", enable_diarization
            )
        with st.spinner("Step 2/2: Creating the full English translation..."):
            english, _ = run_batch_transcription(
                client, audio_path, translate_dir, "translate", False
            )
    diarized = translit_result.get("diarized_transcript") or {}
    entries = diarized.get("entries") or []
    st.session_state.meeting_tenglish = tenglish
    st.session_state.meeting_english = english
    st.session_state.meeting_entries = entries
    st.session_state.meeting_filename = filename
    st.session_state.meeting_kind = kind
    st.session_state.meeting_summary = ""
    st.session_state.meeting_processed = True
    if enable_diarization and not entries:
        st.warning("Transcripts are ready, but Sarvam did not return speaker entries for this recording.")

def generate_meeting_summary():
    entries = st.session_state.meeting_entries
    source_name = st.session_state.meeting_filename
    speaker_lines = []
    for entry in entries:
        sid = str(entry.get("speaker_id", "unknown"))
        start = float(entry.get("start_time_seconds", 0) or 0)
        end = float(entry.get("end_time_seconds", 0) or 0)
        words = str(entry.get("transcript", "") or "").strip()
        if not words:
            continue
        default_label = f"Speaker {int(sid)+1}" if sid.isdigit() else f"Speaker {sid}"
        name = st.session_state.get(f"speaker_name_{source_name}_{sid}", default_label).strip()
        speaker_lines.append(f"[{start:.1f}s–{end:.1f}s] {name}: {words}")
    attributed = "\n".join(speaker_lines) or "Speaker diarization/name mapping was not available."
    system_prompt = (
        "You are MeetMind AI, a careful meeting-notes assistant. Use only facts supported by the transcripts. "
        "Do not invent people, tasks, decisions, dates, or deadlines. Assign an action-item owner only when "
        "the speaker explicitly accepts, commits to, or is clearly assigned that task. Merely discussing or "
        "asking about a task does not make someone its owner. If unclear, write 'Not specified'. Preserve "
        "confirmed names exactly. If no deadline is stated, write 'Not specified'. Do not reinterpret weekdays."
    )
    user_prompt = f"""Create professional meeting notes.
Use the English translation for meaning and the speaker-attributed original for ownership.

Return:
1. Meeting summary (3–5 bullets)
2. Key discussion points
3. Decisions (or 'None clearly stated')
4. Action items table: Task | Owner | Deadline | Status/Notes
5. Open questions and pending items

ENGLISH TRANSLATION:
{st.session_state.meeting_english}

SPEAKER-ATTRIBUTED ROMAN TENGlish:
{attributed}
"""
    payload = {
        "model": CHAT_MODEL,
        "messages": [{"role": "system", "content": system_prompt},
                     {"role": "user", "content": user_prompt}],
        "temperature": 0.2,
        "max_tokens": 3000,
    }
    with st.spinner("Generating speaker-aware meeting notes..."):
        response = requests.post(
            CHAT_URL,
            headers={"api-subscription-key": API_KEY, "Content-Type": "application/json"},
            json=payload, timeout=180
        )
    if not response.ok:
        raise RuntimeError(f"Sarvam chat API error ({response.status_code}): {response.text[:1000]}")
    result = response.json()
    choices = result.get("choices") or []
    message = (choices[0] or {}).get("message") if choices else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        content = "\n".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Sarvam returned no summary text.")
    st.session_state.meeting_summary = content.strip()

st.header("01  ·  Live meeting")
st.caption("Start your microphone. If connection takes time, wait a few seconds. MeetMind will transcribe and record once the WebRTC connection is established.")
ctx = webrtc_streamer(
    key="meetmind-live-unified-v09",
    mode=WebRtcMode.SENDONLY,
    audio_receiver_size=256,
    media_stream_constraints={"audio": True, "video": False},
    rtc_configuration={
        "iceServers": [
            {"urls": ["stun:stun.l.google.com:19302"]},
            {"urls": ["stun:stun1.l.google.com:19302"]},
        ]
    },
    async_processing=False,
)
status_box = st.empty()
partial_box = st.empty()
live_final_box = st.empty()

if ctx.state.playing:
    status_box.info("Connecting to Sarvam Realtime...")
    try:
        resampler = AudioResampler(format="s16", layout="mono", rate=16000)
        ws = ws_connect(
            build_ws_url(),
            additional_headers={"Api-Subscription-Key": API_KEY},
            open_timeout=20, close_timeout=5, max_size=2**20
        )
        ws.timeout = 0.01
        status_box.success("Live microphone connected. Speak now.")
        partial_text = ""
        last_refresh = 0.0
        final_lines = st.session_state.live_final_lines
        # Preserve captured audio across Streamlit reruns when Stop is clicked.
        if not st.session_state.live_capture_active:
            st.session_state.live_recording_chunks = []
            st.session_state.live_final_lines = []
            final_lines = st.session_state.live_final_lines
            st.session_state.live_capture_active = True
            st.session_state.live_meeting_started_at = datetime.now()
        while ctx.state.playing:
            try:
                frames = ctx.audio_receiver.get_frames(timeout=0.15)
            except queue.Empty:
                frames = []
            for frame in frames:
                for converted in resampler.resample(frame):
                    pcm = converted.to_ndarray().tobytes()
                    if pcm:
                        ws.send(pcm)
                        st.session_state.live_recording_chunks.append(pcm)
            while True:
                try:
                    raw = ws.recv(timeout=0.01)
                except TimeoutError:
                    break
                except Exception:
                    break
                try:
                    event = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    continue
                event_name = event.get("event")
                if event_name == "transcript.partial":
                    partial_text = str(event.get("text", "")).strip()
                elif event_name == "transcript.final":
                    text = str(event.get("text", "")).strip()
                    if text:
                        final_lines.append(text)
                        st.session_state.live_final_lines = final_lines
                    partial_text = ""
                elif event_name == "error":
                    raise RuntimeError(f"Sarvam realtime error {event.get('code','')}: {event.get('message','Unknown error')}")
            now = time.time()
            if now - last_refresh > 0.3:
                partial_box.markdown("**Live preview**\n\n" + (partial_text or "_Listening…_"))
                live_final_box.markdown("**Completed Roman-script Tenglish**\n\n" + ("\n\n".join(final_lines) or "_Your transcript appears here._"))
                last_refresh = now
        # WAV assembly is performed after the Stop-triggered Streamlit rerun.
        try:
            ws.send(json.dumps({"event": "end"}))
            ws.timeout = 1.0
            try:
                ws.recv()
            except Exception:
                pass
        finally:
            ws.close()
        status_box.success("Meeting stopped. Your recording is ready.")
    except Exception as exc:
        st.session_state.live_error = str(exc)
        status_box.error(f"Live meeting error: {exc}")
else:
    status_box.info(st.session_state.live_status)
    if st.session_state.live_final_lines:
        live_final_box.markdown("**Completed Roman-script Tenglish**\n\n" + "\n\n".join(st.session_state.live_final_lines))
    else:
        live_final_box.caption("No live transcript yet. Start the microphone above.")

# Stop causes Streamlit to rerun. Finalize the WAV outside the active-mic branch,
# using session_state so the audio frames are not lost during that rerun.
if (not ctx.state.playing) and st.session_state.live_capture_active:
    captured_chunks = st.session_state.live_recording_chunks
    if captured_chunks:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"".join(captured_chunks))
        st.session_state.live_recording_wav = buffer.getvalue()
        started_at = st.session_state.live_meeting_started_at or datetime.now()
        st.session_state.live_recording_name = f"meetmind_live_{started_at.strftime('%Y%m%d_%H%M%S')}.wav"
        st.session_state.live_status = "Meeting stopped — recording saved in this session."
    st.session_state.live_capture_active = False
    st.session_state.live_recording_chunks = []

if st.session_state.live_recording_wav:
    st.success("Live meeting recording captured.")
    st.download_button(
        "Download live recording (WAV)",
        data=st.session_state.live_recording_wav,
        file_name=st.session_state.live_recording_name or "meetmind_live_meeting.wav",
        mime="audio/wav",
        key="download_live_wav_v09"
    )
    if st.button("Analyze this live meeting", type="primary", key="analyze_live_v09"):
        try:
            process_meeting_audio(
                st.session_state.live_recording_wav,
                st.session_state.live_recording_name or "meetmind_live_meeting.wav",
                "Live meeting"
            )
            st.success("Live meeting processed. Review speakers, translation and AI notes below.")
        except Exception as exc:
            st.error(f"Post-meeting analysis failed: {exc}")

st.divider()
st.header("02  ·  Upload a recording")
st.caption("Upload an existing meeting recording and run the same post-meeting analysis.")
uploaded = st.file_uploader(
    "Choose an audio recording",
    type=["wav", "mp3", "m4a", "aac", "ogg", "flac", "webm"],
    key="previous_recording_upload_v09"
)
if uploaded:
    st.audio(uploaded)
    st.caption(f"{uploaded.name} • {uploaded.size / (1024*1024):.2f} MB")
    if st.button("Process uploaded recording", type="primary", key="process_upload_v09"):
        try:
            process_meeting_audio(uploaded.getvalue(), uploaded.name, "Uploaded recording")
            st.success("Recording processed. Review the results below.")
        except Exception as exc:
            st.error(f"Recording processing failed: {exc}")

st.divider()
if st.session_state.meeting_processed:
    st.header("03  ·  Meeting insights")
    st.caption(f"Source: {st.session_state.meeting_filename} • {st.session_state.meeting_kind}")

    tab1, tab2, tab3, tab4 = st.tabs(["Roman Tenglish", "English translation", "Speakers", "AI meeting notes"])
    with tab1:
        st.text_area("Original conversation — Roman-script Tenglish", st.session_state.meeting_tenglish, height=260)
        st.download_button(
            "Download Tenglish transcript",
            st.session_state.meeting_tenglish.encode("utf-8"),
            file_name="meetmind_tenglish.txt", mime="text/plain", key="dl_tenglish_v09"
        )
    with tab2:
        st.text_area("Full English translation", st.session_state.meeting_english, height=260)
        st.download_button(
            "Download English translation",
            st.session_state.meeting_english.encode("utf-8"),
            file_name="meetmind_english.txt", mime="text/plain", key="dl_english_v09"
        )
    with tab3:
        if st.session_state.meeting_entries:
            st.caption("Speaker labels are automated estimates. Confirm or edit each name; MeetMind will use these names in task ownership analysis.")
            ids = sorted(
                {str(e.get("speaker_id", "unknown")) for e in st.session_state.meeting_entries},
                key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else x)
            )
            labels = {}
            for sid in ids:
                display = int(sid) + 1 if sid.isdigit() else sid
                default = f"Speaker {display}"
                labels[sid] = st.text_input(
                    f"Confirmed name for {default}",
                    value=st.session_state.get(f"speaker_name_{st.session_state.meeting_filename}_{sid}", default),
                    key=f"speaker_name_{st.session_state.meeting_filename}_{sid}"
                )
            totals = {sid: 0.0 for sid in ids}
            diarized_lines = []
            for entry in st.session_state.meeting_entries:
                sid = str(entry.get("speaker_id", "unknown"))
                start = float(entry.get("start_time_seconds", 0) or 0)
                end = float(entry.get("end_time_seconds", 0) or 0)
                spoken = str(entry.get("transcript", "") or "").strip()
                if not spoken:
                    continue
                totals[sid] = totals.get(sid, 0.0) + max(0.0, end-start)
                diarized_lines.append(f"[{start:.1f}s–{end:.1f}s] {labels.get(sid, 'Speaker')}: {spoken}")
            st.subheader("Speaking time (estimated from diarized segments)")
            cols = st.columns(min(3, max(1, len(ids))))
            for idx, sid in enumerate(ids):
                with cols[idx % len(cols)]:
                    display_name = labels.get(sid, f"Speaker {sid}")
                    st.metric(display_name, f"{totals.get(sid,0):.1f} sec")
            st.subheader("Speaker-wise conversation")
            st.text_area("Timestamped speaker transcript", "\n".join(diarized_lines), height=260)
            st.download_button(
                "Download speaker-wise transcript",
                "\n".join(diarized_lines).encode("utf-8"),
                file_name="meetmind_speaker_transcript.txt", mime="text/plain", key="dl_speakers_v09"
            )
        else:
            st.info("No speaker segments are available. Enable speaker identification in the sidebar before processing.")
    with tab4:
        st.caption("Generate notes after checking speaker names. Owners are assigned only when the transcript supports the commitment.")
        if st.button("Generate AI summary, decisions and action items", type="primary", key="summary_v09"):
            try:
                generate_meeting_summary()
                st.success("AI meeting notes generated.")
            except Exception as exc:
                st.error(f"Summary generation failed: {exc}")
        if st.session_state.meeting_summary:
            st.markdown(st.session_state.meeting_summary)
            st.download_button(
                "Download complete meeting notes",
                (st.session_state.meeting_summary + "\n\nROMAN TENGlish:\n" + st.session_state.meeting_tenglish + "\n\nENGLISH:\n" + st.session_state.meeting_english).encode("utf-8"),
                file_name="meetmind_complete_meeting_notes.txt",
                mime="text/plain",
                key="dl_notes_v09"
            )

st.divider()
st.caption("MeetMind AI v0.9 • Live and uploaded meetings share the same post-meeting analysis pipeline.")
st.warning("Record or upload meetings only with participants' knowledge and consent. Review automated speaker labels, transcripts and AI-generated task owners before sharing.")
