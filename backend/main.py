import os
import re
import json
import tempfile
from pathlib import Path
from typing import Literal, Optional
from uuid import UUID, uuid4

from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    status,
    UploadFile,
    File,
    Form,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from supabase import create_client, Client


# =====================================================
# ENVIRONMENT CONFIGURATION
# =====================================================

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        "SUPABASE_URL or SUPABASE_KEY is missing from environment variables."
    )

STORAGE_BUCKET = "meeting-recordings"
MAX_AUDIO_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB
SIGNED_URL_EXPIRY_SECONDS = 60 * 60  # 1 hour

# Accept common browser-recording and uploaded-audio formats.
ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "audio/webm;codecs=opus",
    "audio/ogg",
    "audio/ogg;codecs=opus",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/m4a",
    "audio/aac",
    "audio/flac",
}


# =====================================================
# FASTAPI APPLICATION
# =====================================================

app = FastAPI(
    title="MeetMind AI API",
    description="Backend API for the MeetMind AI meeting assistant",
    version="1.3.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://meetmind-ai-frontend-eight.vercel.app",
    ],
    # Vite may choose another local port when 5173 is occupied.
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def log_api_requests(request, call_next):
    if request.url.path.startswith("/api/"):
        print(f"API REQUEST: {request.method} {request.url.path}", flush=True)
    try:
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            print(f"API RESPONSE: {request.method} {request.url.path} -> {response.status_code}", flush=True)
        return response
    except Exception as error:
        print(
            f"API UNHANDLED ERROR: {request.method} {request.url.path}: "
            f"{type(error).__name__}: {error}",
            flush=True,
        )
        raise



security = HTTPBearer()


# =====================================================
# REQUEST MODELS
# =====================================================

class MeetingCreate(BaseModel):
    title: str = Field(
        default="Untitled Meeting",
        min_length=1,
        max_length=200,
    )
    meeting_type: Literal["live", "upload"]
    language_code: str = Field(
        default="te-IN",
        min_length=2,
        max_length=20,
    )


class SpeakerRename(BaseModel):
    confirmed_name: str = Field(min_length=1, max_length=120)


class MeetingFavoriteUpdate(BaseModel):
    is_favorite: bool


class MeetingUpdate(BaseModel):
    title: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=200,
    )
    status: Optional[
        Literal["draft", "recording", "processing", "completed", "failed"]
    ] = None


# =====================================================
# AUTHENTICATION
# =====================================================

def get_authenticated_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    token = credentials.credentials

    try:
        supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
        response = supabase.auth.get_user(token)

        if not response or not response.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
            )

        # Keep the shared authentication dependency limited to user validation
        # and PostgREST. Storage authentication is applied only inside
        # Storage-specific endpoints so a Storage SDK issue cannot break
        # dashboard, meeting, or other database APIs.
        supabase.postgrest.auth(token)

        return {
            "user": response.user,
            "supabase": supabase,
            "access_token": token,
        }

    except HTTPException:
        raise
    except Exception as error:
        print(
            "AUTHENTICATION ERROR:",
            type(error).__name__,
            str(error),
            flush=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
        )


# =====================================================
# HELPERS
# =====================================================

def _safe_filename(filename: Optional[str]) -> str:
    raw_name = os.path.basename(filename or "recording.webm")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("._")
    return (cleaned or "recording.webm")[:180]


def _normalise_mime_type(content_type: Optional[str]) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def _extension_for(filename: str, mime_type: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext and re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
        return ext

    return {
        "audio/webm": ".webm",
        "audio/ogg": ".ogg",
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/mp4": ".m4a",
        "audio/m4a": ".m4a",
        "audio/aac": ".aac",
        "audio/flac": ".flac",
    }.get(mime_type, ".audio")


def _get_owned_meeting(supabase: Client, user_id: str, meeting_id: UUID):
    result = (
        supabase
        .from_("meetings")
        .select("id,status")
        .eq("id", str(meeting_id))
        .eq("user_id", user_id)
        .maybe_single()
        .execute()
    )
    if result is None or not result.data:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return result.data


def _set_storage_auth(supabase: Client, access_token: str) -> None:
    """Set the authenticated user's JWT for Supabase Storage requests."""
    storage_client = supabase.storage
    authorization = f"Bearer {access_token}"

    # Update the Storage SDK's request headers.
    storage_client._headers["Authorization"] = authorization

    # Also update the underlying HTTP client's headers.
    http_client = getattr(storage_client, "_client", None)
    if http_client is not None and hasattr(http_client, "headers"):
        http_client.headers["Authorization"] = authorization

def _get_owned_recording(
    supabase: Client,
    user_id: str,
    recording_id: UUID,
):
    result = (
        supabase
        .from_("recordings")
        .select("*")
        .eq("id", str(recording_id))
        .eq("user_id", user_id)
        .maybe_single()
        .execute()
    )
    if result is None or not result.data:
        raise HTTPException(status_code=404, detail="Recording not found")
    return result.data


# =====================================================
# HEALTH CHECK
# =====================================================

@app.get("/")
def home():
    return {
        "message": "MeetMind AI backend is running!",
        "status": "healthy",
    }


@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "service": "MeetMind AI",
        "version": app.version,
    }


# =====================================================
# CURRENT USER
# =====================================================

@app.get("/api/me")
def get_current_user(auth_data: dict = Depends(get_authenticated_user)):
    user = auth_data["user"]
    return {
        "authenticated": True,
        "user_id": user.id,
        "email": user.email,
    }


# =====================================================
# DASHBOARD STATISTICS
# =====================================================

@app.get("/api/dashboard")
def get_dashboard(auth_data: dict = Depends(get_authenticated_user)):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        meetings_result = (
            supabase
            .from_("meetings")
            .select("*")
            .eq("user_id", user.id)
            .order("created_at", desc=True)
            .execute()
        )
        meetings = meetings_result.data or []

        transcripts_result = (
            supabase
            .from_("transcripts")
            .select("id", count="exact", head=True)
            .eq("user_id", user.id)
            .execute()
        )
        transcript_count = transcripts_result.count or 0

        total_duration = sum(
            float(meeting.get("duration_seconds") or 0)
            for meeting in meetings
        )
        total_summaries = sum(
            1 for meeting in meetings
            if (meeting.get("summary") or "").strip()
        )

        recordings_result = (
            supabase
            .from_("recordings")
            .select("id", count="exact", head=True)
            .eq("user_id", user.id)
            .execute()
        )

        return {
            "success": True,
            "meetings": meetings,
            "statistics": {
                "total_meetings": len(meetings),
                "transcript_count": transcript_count,
                "total_duration_seconds": total_duration,
                "total_summaries": total_summaries,
                "recording_count": recordings_result.count or 0,
            },
        }

    except Exception as error:
        print("DASHBOARD ERROR:", repr(error), flush=True)
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve dashboard data",
        )


# =====================================================
# CREATE MEETING
# =====================================================

@app.post("/api/meetings", status_code=status.HTTP_201_CREATED)
def create_meeting(
    meeting: MeetingCreate,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    title = meeting.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Meeting title cannot be empty")

    try:
        result = (
            supabase
            .from_("meetings")
            .insert({
                "user_id": user.id,
                "title": title,
                "meeting_type": meeting.meeting_type,
                "language_code": meeting.language_code,
            })
            .select("*")
            .single()
            .execute()
        )
        return {"success": True, "meeting": result.data}

    except Exception as error:
        print("MEETING CREATE ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to create meeting")


# =====================================================
# GET ALL USER MEETINGS
# =====================================================

@app.get("/api/meetings")
def get_user_meetings(auth_data: dict = Depends(get_authenticated_user)):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        result = (
            supabase
            .from_("meetings")
            .select("*")
            .eq("user_id", user.id)
            .order("created_at", desc=True)
            .execute()
        )
        return {"success": True, "meetings": result.data or []}

    except Exception as error:
        print("MEETING LIST ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to retrieve meetings")


# =====================================================
# UPDATE MEETING FAVOURITE STATUS
# =====================================================

@app.patch("/api/meetings/{meeting_id}/favorite")
def update_meeting_favorite(
    meeting_id: UUID,
    payload: MeetingFavoriteUpdate,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        # Confirm ownership before changing the favourite flag.
        _get_owned_meeting(supabase, user.id, meeting_id)

        result = (
            supabase
            .from_("meetings")
            .update({"is_favorite": payload.is_favorite})
            .eq("id", str(meeting_id))
            .eq("user_id", user.id)
            .select("id,is_favorite")
            .maybe_single()
            .execute()
        )

        if result is None or not result.data:
            raise HTTPException(status_code=404, detail="Meeting not found")

        return {"success": True, "meeting": result.data}

    except HTTPException:
        raise
    except Exception as error:
        print("MEETING FAVOURITE UPDATE ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to update favourite status")


# =====================================================
# GET SINGLE MEETING
# =====================================================

@app.get("/api/meetings/{meeting_id}")
def get_meeting(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        result = (
            supabase
            .from_("meetings")
            .select("*")
            .eq("id", str(meeting_id))
            .eq("user_id", user.id)
            .maybe_single()
            .execute()
        )
        if not result or not result.data:
            raise HTTPException(status_code=404, detail="Meeting not found")
        return {"success": True, "meeting": result.data}

    except HTTPException:
        raise
    except Exception as error:
        print("MEETING RETRIEVAL ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to retrieve meeting")


# =====================================================
# UPDATE MEETING
# =====================================================

@app.patch("/api/meetings/{meeting_id}")
def update_meeting(
    meeting_id: UUID,
    update: MeetingUpdate,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    changes = update.model_dump(exclude_unset=True)

    if not changes:
        raise HTTPException(status_code=400, detail="No changes provided")

    if "title" in changes and changes["title"] is not None:
        changes["title"] = changes["title"].strip()
        if not changes["title"]:
            raise HTTPException(status_code=400, detail="Meeting title cannot be empty")

    try:
        result = (
            supabase
            .from_("meetings")
            .update(changes)
            .eq("id", str(meeting_id))
            .eq("user_id", user.id)
            .select("*")
            .maybe_single()
            .execute()
        )
        if result is None or not result.data:
            raise HTTPException(status_code=404, detail="Meeting not found")
        return {"success": True, "meeting": result.data}

    except HTTPException:
        raise
    except Exception as error:
        print("MEETING UPDATE ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to update meeting")


# =====================================================
# UPLOAD / SAVE AUDIO RECORDING
# =====================================================

@app.post("/api/meetings/{meeting_id}/recordings", status_code=status.HTTP_201_CREATED)
async def upload_recording(
    meeting_id: UUID,
    file: UploadFile = File(...),
    duration_seconds: Optional[float] = Form(default=None),
    auth_data: dict = Depends(get_authenticated_user),
):
    """
    Receives either a browser MediaRecorder Blob or an existing audio file.
    The file is stored privately at:
      <user_id>/<meeting_id>/<unique_filename>
    and its metadata is inserted into public.recordings.
    """
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    original_name = _safe_filename(file.filename)
    mime_type = _normalise_mime_type(file.content_type)

    if mime_type not in ALLOWED_AUDIO_MIME_TYPES:
        await file.close()
        raise HTTPException(
            status_code=415,
            detail=(
                "Unsupported audio type. Upload MP3, WAV, WebM, OGG, M4A, AAC, or FLAC."
            ),
        )

    if duration_seconds is not None and duration_seconds < 0:
        await file.close()
        raise HTTPException(status_code=400, detail="Duration cannot be negative")

    try:
        _set_storage_auth(supabase, auth_data["access_token"])
        _get_owned_meeting(supabase, user.id, meeting_id)

        # Read at most the configured limit plus one byte to detect oversized files.
        content = await file.read(MAX_AUDIO_SIZE_BYTES + 1)
        if not content:
            raise HTTPException(status_code=400, detail="The audio file is empty")
        if len(content) > MAX_AUDIO_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Audio file exceeds the 100 MB upload limit",
            )

        extension = _extension_for(original_name, mime_type)
        unique_name = f"{uuid4().hex}{extension}"
        storage_path = f"{user.id}/{meeting_id}/{unique_name}"

        try:
            supabase.storage.from_(STORAGE_BUCKET).upload(
                path=storage_path,
                file=content,
                file_options={
                    "content-type": mime_type,
                    "upsert": "false",
                },
            )
        except Exception as storage_error:
            print(
                "RECORDING STORAGE ERROR:",
                type(storage_error).__name__,
                repr(storage_error),
                flush=True,
            )
            raise HTTPException(
                status_code=502,
                detail="Unable to save the audio file to secure storage. "
                       "Check the FastAPI terminal for RECORDING STORAGE ERROR.",
            )

        try:
            inserted = (
                supabase
                .from_("recordings")
                .insert({
                    "meeting_id": str(meeting_id),
                    "user_id": user.id,
                    "file_name": original_name,
                    "storage_path": storage_path,
                    "mime_type": mime_type,
                    "file_size_bytes": len(content),
                    "duration_seconds": duration_seconds,
                })
                .select("*")
                .single()
                .execute()
            )
        except Exception as database_error:
            # Best-effort rollback so an orphaned private file is not left behind.
            try:
                supabase.storage.from_(STORAGE_BUCKET).remove([storage_path])
            except Exception as cleanup_error:
                print("RECORDING ROLLBACK ERROR:", repr(cleanup_error), flush=True)

            print("RECORDING DATABASE ERROR:", repr(database_error), flush=True)
            raise HTTPException(
                status_code=500,
                detail="Audio was uploaded but its recording record could not be saved",
            )

        # Keep the parent meeting duration in sync with the known recording
        # durations. Unknown upload durations remain unknown rather than being
        # treated as zero-length audio.
        known_recordings = (
            supabase.from_("recordings")
            .select("duration_seconds")
            .eq("meeting_id", str(meeting_id))
            .eq("user_id", user.id)
            .execute()
        )
        known_durations = [
            float(row["duration_seconds"])
            for row in (known_recordings.data or [])
            if row.get("duration_seconds") is not None
        ]
        if known_durations:
            supabase.from_("meetings").update({
                "duration_seconds": round(sum(known_durations))
            }).eq("id", str(meeting_id)).eq("user_id", user.id).execute()

        return {
            "success": True,
            "message": "Recording saved successfully",
            "recording": inserted.data,
        }

    except HTTPException:
        raise
    except Exception as error:
        print("RECORDING UPLOAD ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to save recording")
    finally:
        await file.close()


# =====================================================
# LIST RECORDINGS FOR A MEETING
# =====================================================

@app.get("/api/meetings/{meeting_id}/recordings")
def list_meeting_recordings(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        _get_owned_meeting(supabase, user.id, meeting_id)
        result = (
            supabase
            .from_("recordings")
            .select(
                "id,meeting_id,user_id,file_name,mime_type,file_size_bytes,"
                "duration_seconds,created_at"
            )
            .eq("meeting_id", str(meeting_id))
            .eq("user_id", user.id)
            .order("created_at", desc=True)
            .execute()
        )
        return {"success": True, "recordings": result.data or []}

    except HTTPException:
        raise
    except Exception as error:
        print("RECORDING LIST ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to retrieve recordings")


# =====================================================
# CREATE TEMPORARY PRIVATE PLAYBACK URL
# =====================================================

@app.get("/api/recordings/{recording_id}/playback")
def get_recording_playback_url(
    recording_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        _set_storage_auth(supabase, auth_data["access_token"])
        recording = _get_owned_recording(supabase, user.id, recording_id)
        signed = supabase.storage.from_(STORAGE_BUCKET).create_signed_url(
            recording["storage_path"],
            SIGNED_URL_EXPIRY_SECONDS,
        )

        # SDK versions may return signedURL or signedUrl.
        signed_url = (
            signed.get("signedURL")
            or signed.get("signedUrl")
            or signed.get("signed_url")
        )
        if not signed_url:
            raise RuntimeError("Supabase did not return a signed URL")

        return {
            "success": True,
            "url": signed_url,
            "expires_in": SIGNED_URL_EXPIRY_SECONDS,
        }

    except HTTPException:
        raise
    except Exception as error:
        print("RECORDING PLAYBACK ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to create playback URL")


# =====================================================
# DELETE SINGLE RECORDING
# =====================================================

@app.delete("/api/recordings/{recording_id}")
def delete_recording(
    recording_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]

    try:
        _set_storage_auth(supabase, auth_data["access_token"])
        recording = _get_owned_recording(supabase, user.id, recording_id)

        # Remove the private object first; keep the DB row if removal fails.
        supabase.storage.from_(STORAGE_BUCKET).remove(
            [recording["storage_path"]]
        )

        (
            supabase
            .from_("recordings")
            .delete()
            .eq("id", str(recording_id))
            .eq("user_id", user.id)
            .execute()
        )

        return {"success": True, "message": "Recording deleted successfully"}

    except HTTPException:
        raise
    except Exception as error:
        print("RECORDING DELETE ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to delete recording")


# =====================================================
# AI MEETING INSIGHTS (ONE CHAT COMPLETION PER MEETING)
# =====================================================

def _build_meeting_insights(client, english_transcript: str) -> dict:
    """Generate meeting summary, decisions and grounded action items in one chat call."""
    prompt = r'''You are analysing a real meeting transcript. Return ONLY valid JSON using this exact schema:
{
  "summary": "Concise factual English summary",
  "decisions": ["A decision explicitly agreed in the meeting"],
  "action_items": [
    {
      "task": "A concrete task or commitment",
      "owner_name": "Explicitly named owner or Not specified",
      "deadline": "YYYY-MM-DD or null",
      "deadline_text": "Exact relative or absolute deadline phrase from the transcript, or empty string",
      "owner_evidence": "Short quote or explanation from the transcript that supports the owner, or empty string",
      "notes": "Other useful context, or empty string"
    }
  ]
}

Extraction rules (follow all of them):
1. Extract actionable work, not general discussion, questions, or vague statements.
2. Treat explicit commitments and assignments as action items. Merge duplicate mentions of the same task.
3. Resolve a named addressee when the assignment is explicit. Example: "Vijaya, you handle the database and payment API" means the owner is Vijaya for those tasks.
4. Resolve pronouns only when the transcript gives a clear, unambiguous antecedent. If someone says "I will fix it", do NOT invent that speaker's name from an unrelated name elsewhere. Use "Not specified" unless the speaker's identity is explicitly established.
5. Do not assign a task to the person being spoken to unless the sentence clearly assigns it to them.
6. Capture relative deadlines exactly in deadline_text, such as "today evening", "tomorrow", or "by Thursday". Convert deadline to YYYY-MM-DD only when the actual calendar date can be calculated unambiguously from an explicit meeting date in the transcript. Otherwise deadline must be null. Never guess the meeting date or year.
7. If two different deadlines conflict (for example Thursday and Friday), preserve both in notes and mention the conflict in the summary. Do not silently choose one.
8. A promise to "update the team" is an action only when it is a clear commitment. Keep it separate from the underlying task only if it is a distinct deliverable.
9. Do not invent owners, deadlines, dates, decisions, or facts. Use "Not specified" and null when uncertain.
10. Keep each task concise and specific. Return empty arrays when none exist.

TRANSCRIPT:
''' + english_transcript[:60000]
    response = client.chat.completions_v2(
        model="sarvam-105b-conversations",
        messages=[
            {"role": "system", "content": "You are a careful meeting analyst. Ground every extracted owner and deadline in explicit transcript evidence. Never guess."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        max_tokens=3500,
    )
    raw = (response.choices[0].message.content or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("summary"), str):
        raise ValueError("The AI insights response did not match the expected JSON schema.")
    data.setdefault("decisions", [])
    data.setdefault("action_items", [])
    if not isinstance(data["decisions"], list) or not isinstance(data["action_items"], list):
        raise ValueError("The AI insights response contains invalid decisions or action items.")
    return data


def _build_action_item_rows(insights: dict, meeting_id: str, user_id: str) -> list:
    """
    Convert AI output to the existing action_items table safely.

    Relative deadlines are preserved verbatim in notes because the current
    Supabase deadline column is DATE. No calendar date or owner is inferred.
    """
    rows = []
    action_items = insights.get("action_items", [])
    if not isinstance(action_items, list):
        return rows

    def clean_optional_text(value) -> str:
        if value is None:
            return ""
        cleaned = str(value).strip()
        if cleaned.lower() in {"", "null", "none", "not specified", "unknown", "n/a"}:
            return ""
        return cleaned

    for item in action_items:
        if not isinstance(item, dict):
            continue

        task = clean_optional_text(item.get("task"))
        if not task:
            continue

        # Only a valid ISO calendar date may enter the DATE column.
        # Phrases such as "tomorrow" and "by Thursday" remain text below.
        deadline = clean_optional_text(item.get("deadline"))
        if deadline:
            try:
                from datetime import date
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline):
                    deadline = None
                else:
                    date.fromisoformat(deadline)
            except ValueError:
                deadline = None
        else:
            deadline = None

        deadline_text = clean_optional_text(item.get("deadline_text"))
        owner_evidence = clean_optional_text(item.get("owner_evidence"))
        extra_notes = clean_optional_text(item.get("notes"))

        note_parts = []
        if deadline_text:
            note_parts.append(f"Deadline mentioned: {deadline_text}")
        if owner_evidence:
            note_parts.append(f"Owner evidence: {owner_evidence}")
        if extra_notes:
            note_parts.append(extra_notes)

        owner = clean_optional_text(item.get("owner_name")) or "Not specified"

        rows.append({
            "meeting_id": meeting_id,
            "user_id": user_id,
            "task": task[:2000],
            "owner_name": owner[:200],
            "deadline": deadline,
            "status": "pending",
            "notes": "\n".join(note_parts)[:2000] or None,
        })

    return rows


# =====================================================
# TRANSCRIBE A SAVED RECORDING (SARVAM BATCH API)
# =====================================================

@app.post("/api/recordings/{recording_id}/transcribe")
def transcribe_saved_recording(
    recording_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    """Transcribe an already-saved private recording; never uploads it again."""
    if not SARVAM_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured on the backend.",
        )

    # Imported lazily so the rest of the API remains usable without the SDK.
    try:
        from sarvamai import SarvamAI
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="Sarvam SDK is missing. Install the 'sarvamai' package.",
        )

    user = auth_data["user"]
    supabase = auth_data["supabase"]
    _set_storage_auth(supabase, auth_data["access_token"])

    recording = _get_owned_recording(supabase, user.id, recording_id)
    meeting_id = recording["meeting_id"]

    # Prevent accidental duplicate paid processing from repeated clicks.
    existing = (
        supabase.from_("transcripts")
        .select("id")
        .eq("meeting_id", meeting_id)
        .eq("user_id", user.id)
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(
            status_code=409,
            detail="This meeting already has transcripts. Delete them before reprocessing to avoid duplicate API charges.",
        )

    try:
        # Atomically claim this meeting so concurrent clicks cannot launch
        # duplicate paid Sarvam jobs.
        claim = (
            supabase.from_("meetings")
            .update({"status": "processing"})
            .eq("id", meeting_id)
            .eq("user_id", user.id)
            .neq("status", "processing")
            .select("id")
            .execute()
        )
        if not claim.data:
            raise HTTPException(
                status_code=409,
                detail="This meeting is already being processed. Wait for it to finish before trying again.",
            )

        # Read the object already stored in the private Supabase bucket.
        audio_bytes = supabase.storage.from_(STORAGE_BUCKET).download(
            recording["storage_path"]
        )
        if not audio_bytes:
            raise RuntimeError("The saved recording is empty or unavailable.")

        client = SarvamAI(api_subscription_key=SARVAM_API_KEY)
        with tempfile.TemporaryDirectory(prefix="meetmind_stt_") as temp_dir:
            suffix = Path(recording["file_name"]).suffix or ".audio"
            audio_path = Path(temp_dir) / f"recording{suffix}"
            audio_path.write_bytes(audio_bytes)

            # Job 1: Roman-script Tenglish transcript with speaker diarization.
            tenglish_job = client.speech_to_text_job.create_job(
                model="saaras:v4",
                mode="translit",
                language_code="te-IN",
                with_diarization=True,
                timestamp_granularity="segment",
            )
            tenglish_job.upload_files(file_paths=[str(audio_path)])
            tenglish_job.start()
            tenglish_job.wait_until_complete(poll_interval=5, timeout=1800)
            tenglish_results = tenglish_job.get_file_results()
            if not tenglish_results.get("successful"):
                failed = tenglish_results.get("failed") or []
                raise RuntimeError(
                    "Tenglish transcription failed: "
                    + str(failed[0].get("error_message", "Unknown Sarvam error") if failed else "No successful output")
                )
            tenglish_dir = Path(temp_dir) / "tenglish"
            tenglish_dir.mkdir()
            tenglish_job.download_outputs(output_dir=str(tenglish_dir))
            tenglish_files = list(tenglish_dir.glob("*.json"))
            if not tenglish_files:
                raise RuntimeError("Sarvam did not return the Tenglish transcript JSON.")
            tenglish_data = json.loads(tenglish_files[0].read_text(encoding="utf-8"))

            # Job 2: English translation. This is a second billable batch job.
            english_job = client.speech_to_text_job.create_job(
                model="saaras:v4",
                mode="translate",
                language_code="te-IN",
            )
            english_job.upload_files(file_paths=[str(audio_path)])
            english_job.start()
            english_job.wait_until_complete(poll_interval=5, timeout=1800)
            english_results = english_job.get_file_results()
            if not english_results.get("successful"):
                failed = english_results.get("failed") or []
                raise RuntimeError(
                    "English translation failed: "
                    + str(failed[0].get("error_message", "Unknown Sarvam error") if failed else "No successful output")
                )
            english_dir = Path(temp_dir) / "english"
            english_dir.mkdir()
            english_job.download_outputs(output_dir=str(english_dir))
            english_files = list(english_dir.glob("*.json"))
            if not english_files:
                raise RuntimeError("Sarvam did not return the English transcript JSON.")
            english_data = json.loads(english_files[0].read_text(encoding="utf-8"))

        tenglish_text = (tenglish_data.get("transcript") or "").strip()
        english_text = (english_data.get("transcript") or "").strip()
        if not tenglish_text or not english_text:
            raise RuntimeError("Sarvam returned an empty transcript or translation.")

        # Save the two requested transcript variants in the existing schema.
        supabase.from_("transcripts").insert([
            {
                "meeting_id": meeting_id,
                "user_id": user.id,
                "transcript_type": "tenglish",
                "content": tenglish_text,
            },
            {
                "meeting_id": meeting_id,
                "user_id": user.id,
                "transcript_type": "english",
                "content": english_text,
            },
        ]).execute()

        # Persist speaker turns when Sarvam returns diarized segments.
        diarized = tenglish_data.get("diarized_transcript") or {}
        entries = diarized.get("entries") or []
        participant_ids = {}
        for entry in entries:
            speaker_id = str(entry.get("speaker_id", "unknown"))
            if speaker_id not in participant_ids:
                participant_result = (
                    supabase.from_("participants").insert({
                        "meeting_id": meeting_id,
                        "user_id": user.id,
                        "speaker_label": f"Speaker {speaker_id}",
                    }).select("id").single().execute()
                )
                participant_ids[speaker_id] = participant_result.data["id"]

            start_time = float(entry.get("start_time_seconds") or 0)
            end_time = float(entry.get("end_time_seconds") or start_time)
            segment_text = (entry.get("transcript") or "").strip()
            if segment_text and end_time >= start_time:
                supabase.from_("speaker_segments").insert({
                    "meeting_id": meeting_id,
                    "user_id": user.id,
                    "participant_id": participant_ids[speaker_id],
                    "start_time_seconds": start_time,
                    "end_time_seconds": end_time,
                    "content": segment_text,
                }).execute()

        # One combined LLM request for summary, decisions and action items.
        # If this optional step fails, keep the already-paid transcripts and diarization.
        insights_warning = None
        try:
            insights = _build_meeting_insights(client, english_text)
            decisions = [str(item).strip() for item in insights.get("decisions", []) if str(item).strip()]
            summary_parts = ["SUMMARY\n" + insights["summary"].strip()]
            if decisions:
                summary_parts.append("KEY DECISIONS\n" + "\n".join(f"- {item}" for item in decisions))
            supabase.from_("meetings").update({"summary": "\n\n".join(summary_parts)}).eq(
                "id", meeting_id
            ).eq("user_id", user.id).execute()

            action_rows = _build_action_item_rows(insights, meeting_id, user.id)
            if action_rows:
                supabase.from_("action_items").insert(action_rows).execute()
        except Exception as insights_error:
            insights_warning = "Transcription and speaker data were saved, but AI summary/action-item generation failed."
            print("MEETING INSIGHTS ERROR:", type(insights_error).__name__, repr(insights_error), flush=True)

        supabase.from_("meetings").update({"status": "completed"}).eq(
            "id", meeting_id
        ).eq("user_id", user.id).execute()

        return {
            "success": True,
            "message": "Transcription completed and saved.",
            "meeting_id": meeting_id,
            "tenglish_transcript": tenglish_text,
            "english_translation": english_text,
            "speaker_segments_saved": len(entries),
            "language_code": tenglish_data.get("language_code"),
            "insights_warning": insights_warning,
        }

    except HTTPException:
        raise
    except Exception as error:
        print("TRANSCRIPTION ERROR:", type(error).__name__, repr(error), flush=True)
        try:
            supabase.from_("meetings").update({"status": "failed"}).eq(
                "id", meeting_id
            ).eq("user_id", user.id).execute()
        except Exception as status_error:
            print("TRANSCRIPTION STATUS UPDATE ERROR:", repr(status_error), flush=True)
        raise HTTPException(
            status_code=502,
            detail="Transcription failed. Check the FastAPI terminal for TRANSCRIPTION ERROR.",
        )


@app.post("/api/meetings/{meeting_id}/refresh-insights")
def refresh_meeting_insights(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    """Reanalyse an already-saved English transcript; never reads or retranscribes audio."""
    if not SARVAM_API_KEY:
        raise HTTPException(status_code=503, detail="SARVAM_API_KEY is not configured on the backend.")

    try:
        from sarvamai import SarvamAI
    except ImportError:
        raise HTTPException(status_code=503, detail="Sarvam SDK is missing. Install the 'sarvamai' package.")

    user = auth_data["user"]
    supabase = auth_data["supabase"]
    _get_owned_meeting(supabase, user.id, meeting_id)

    transcript_result = (
        supabase.from_("transcripts")
        .select("content")
        .eq("meeting_id", str(meeting_id))
        .eq("user_id", user.id)
        .eq("transcript_type", "english")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not transcript_result.data:
        raise HTTPException(status_code=404, detail="No saved English transcript exists for this meeting.")

    english_text = (transcript_result.data[0].get("content") or "").strip()
    if not english_text:
        raise HTTPException(status_code=422, detail="The saved English transcript is empty.")

    # This performs ONE chat-completion request on saved text. It does not call
    # speech-to-text, download audio, or consume speech-transcription credits.
    try:
        client = SarvamAI(api_subscription_key=SARVAM_API_KEY)
        insights = _build_meeting_insights(client, english_text)
        decisions = [str(x).strip() for x in insights.get("decisions", []) if str(x).strip()]
        summary_parts = ["SUMMARY\n" + insights["summary"].strip()]
        if decisions:
            summary_parts.append("KEY DECISIONS\n" + "\n".join(f"- {x}" for x in decisions))
        action_rows = _build_action_item_rows(insights, str(meeting_id), user.id)

        # Replace previous AI-generated actions only after fresh analysis succeeded.
        # User-edited/manual action items are not distinguished in the current schema;
        # this endpoint therefore replaces all action items for this meeting.
        supabase.from_("action_items").delete().eq(
            "meeting_id", str(meeting_id)
        ).eq("user_id", user.id).execute()
        if action_rows:
            supabase.from_("action_items").insert(action_rows).execute()
        supabase.from_("meetings").update({
            "summary": "\n\n".join(summary_parts),
        }).eq("id", str(meeting_id)).eq("user_id", user.id).execute()

        return {
            "success": True,
            "message": "Meeting insights refreshed from the saved English transcript. Audio was not retranscribed.",
            "meeting_id": str(meeting_id),
            "action_items_saved": len(action_rows),
            "summary": insights["summary"],
            "decisions": decisions,
            "action_items": action_rows,
        }
    except HTTPException:
        raise
    except Exception as error:
        print("MEETING INSIGHTS REFRESH ERROR:", type(error).__name__, repr(error), flush=True)
        raise HTTPException(status_code=502, detail="Unable to refresh meeting insights. Check the FastAPI terminal.")


@app.get("/api/meetings/{meeting_id}/transcripts")
def get_meeting_transcripts(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    _get_owned_meeting(supabase, user.id, meeting_id)
    result = (
        supabase.from_("transcripts")
        .select("id,meeting_id,transcript_type,content,created_at")
        .eq("meeting_id", str(meeting_id))
        .eq("user_id", user.id)
        .order("created_at", desc=False)
        .execute()
    )
    return {"success": True, "transcripts": result.data or []}


@app.patch("/api/meetings/{meeting_id}/participants/{participant_id}")
def rename_meeting_speaker(
    meeting_id: UUID,
    participant_id: UUID,
    payload: SpeakerRename,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    _get_owned_meeting(supabase, user.id, meeting_id)
    name = payload.confirmed_name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Speaker name cannot be blank")
    result = (
        supabase.from_("participants")
        .update({"confirmed_name": name})
        .eq("id", str(participant_id))
        .eq("meeting_id", str(meeting_id))
        .eq("user_id", user.id)
        .execute()
    )
    if not result or not result.data:
        raise HTTPException(status_code=404, detail="Speaker not found")
    return {"success": True, "participant": result.data[0]}


# =====================================================
# MEETING INSIGHTS: SPEAKER ANALYTICS + ACTION ITEMS
# =====================================================

@app.get("/api/meetings/{meeting_id}/insights")
def get_meeting_insights(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    _get_owned_meeting(supabase, user.id, meeting_id)
    segments_result = (
        supabase.from_("speaker_segments")
        .select("participant_id,start_time_seconds,end_time_seconds,content")
        .eq("meeting_id", str(meeting_id)).eq("user_id", user.id).execute()
    )
    participants_result = (
        supabase.from_("participants")
        .select("id,speaker_label,confirmed_name")
        .eq("meeting_id", str(meeting_id)).eq("user_id", user.id).execute()
    )
    actions_result = (
        supabase.from_("action_items")
        .select("id,task,owner_name,deadline,status,notes,created_at")
        .eq("meeting_id", str(meeting_id)).eq("user_id", user.id)
        .order("created_at", desc=False).execute()
    )
    meeting_result = (
        supabase.from_("meetings").select("summary,status")
        .eq("id", str(meeting_id)).eq("user_id", user.id).single().execute()
    )
    people = {row["id"]: row for row in (participants_result.data or [])}
    totals = {}
    for segment in (segments_result.data or []):
        participant_id = segment.get("participant_id")
        person = people.get(participant_id, {})
        label = person.get("confirmed_name") or person.get("speaker_label") or "Unidentified speaker"
        duration = max(0.0, float(segment.get("end_time_seconds") or 0) - float(segment.get("start_time_seconds") or 0))
        item = totals.setdefault(label, {"participant_id": participant_id, "speaker": label, "speaking_seconds": 0.0, "segment_count": 0, "words": 0})
        item["speaking_seconds"] += duration
        item["segment_count"] += 1
        item["words"] += len((segment.get("content") or "").split())
    total_speaking = sum(item["speaking_seconds"] for item in totals.values())
    speakers = []
    for item in totals.values():
        item["speaking_seconds"] = round(item["speaking_seconds"], 2)
        item["contribution_percent"] = round((item["speaking_seconds"] / total_speaking * 100), 1) if total_speaking else 0
        speakers.append(item)
    speakers.sort(key=lambda row: row["speaking_seconds"], reverse=True)
    return {
        "success": True,
        "summary": meeting_result.data.get("summary"),
        "status": meeting_result.data.get("status"),
        "speakers": speakers,
        "action_items": actions_result.data or [],
    }


# =====================================================
# DELETE MEETING AND ITS RELATED DATA
# =====================================================

@app.delete("/api/meetings/{meeting_id}")
def delete_meeting(
    meeting_id: UUID,
    auth_data: dict = Depends(get_authenticated_user),
):
    user = auth_data["user"]
    supabase = auth_data["supabase"]
    meeting_id_str = str(meeting_id)

    try:
        _set_storage_auth(supabase, auth_data["access_token"])
        meeting = (
            supabase
            .from_("meetings")
            .select("id")
            .eq("id", meeting_id_str)
            .eq("user_id", user.id)
            .maybe_single()
            .execute()
        )
        if meeting is None or not meeting.data:
            raise HTTPException(status_code=404, detail="Meeting not found")

        recordings = (
            supabase
            .from_("recordings")
            .select("storage_path")
            .eq("meeting_id", meeting_id_str)
            .eq("user_id", user.id)
            .execute()
        )
        paths = [
            item["storage_path"]
            for item in (recordings.data or [])
            if item.get("storage_path")
        ]

        if paths:
            supabase.storage.from_(STORAGE_BUCKET).remove(paths)

        related_tables = [
            "action_items",
            "speaker_segments",
            "transcripts",
            "recordings",
            "participants",
        ]
        for table in related_tables:
            (
                supabase
                .from_(table)
                .delete()
                .eq("meeting_id", meeting_id_str)
                .eq("user_id", user.id)
                .execute()
            )

        (
            supabase
            .from_("meetings")
            .delete()
            .eq("id", meeting_id_str)
            .eq("user_id", user.id)
            .execute()
        )

        return {"success": True, "message": "Meeting deleted successfully"}

    except HTTPException:
        raise
    except Exception as error:
        print("MEETING DELETE ERROR:", repr(error), flush=True)
        raise HTTPException(status_code=500, detail="Unable to delete meeting")

