"""
MeetMind AI - Supabase meeting persistence.

Stores audio in the private `meeting-recordings` bucket and metadata,
transcripts, speakers, segments, summary, and action items in Postgres.

This module does not call Sarvam or any other AI API.
"""

from __future__ import annotations

import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

from database import get_supabase_client


BUCKET_NAME = "meeting-recordings"


def _current_user_id() -> str:
    user = st.session_state.get("user")
    user_id = getattr(user, "id", None) if user else None
    if not user_id:
        raise RuntimeError("You must be logged in before saving a meeting.")
    return str(user_id)


def _safe_filename(filename: str) -> str:
    # Keep only the basename and remove characters unsafe for storage paths.
    base = Path(filename or "meeting_recording").name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return safe or "meeting_recording"


def _insert_rows(client, table: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    response = client.table(table).insert(rows).execute()
    return response.data or []


def save_meeting_bundle(
    *,
    title: str,
    meeting_type: str,
    language_code: str,
    audio_bytes: bytes,
    filename: str,
    tenglish: str,
    english: str,
    speaker_entries: list[dict[str, Any]] | None = None,
    speaker_names: dict[str, str] | None = None,
    summary: str | None = None,
    action_items: list[dict[str, Any]] | None = None,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    duration_seconds: float | None = None,
) -> str:
    """
    Save a completed meeting and return its UUID.

    action_items, when provided, should be structured dictionaries:
      {"task": "...", "owner_name": "...", "owner_speaker_id": "...",
       "deadline": "YYYY-MM-DD" or None, "status": "pending", "notes": "..."}
    Only pass action items that have already been reviewed/confirmed.
    """
    if meeting_type not in {"live", "upload"}:
        raise ValueError("meeting_type must be 'live' or 'upload'.")
    if not audio_bytes:
        raise ValueError("The recording is empty.")
    if not (tenglish or "").strip() and not (english or "").strip():
        raise ValueError("At least one transcript must be present.")

    user_id = _current_user_id()
    client = get_supabase_client()
    now = datetime.now(timezone.utc)
    started_at = started_at or now
    ended_at = ended_at or now

    if duration_seconds is None:
        duration_seconds = max(0.0, (ended_at - started_at).total_seconds())

    safe_name = _safe_filename(filename)
    meeting_row = {
        "user_id": user_id,
        "title": (title or Path(safe_name).stem or "Untitled Meeting").strip(),
        "meeting_type": meeting_type,
        "language_code": language_code or "te-IN",
        "started_at": started_at.isoformat(),
        "ended_at": ended_at.isoformat(),
        "duration_seconds": max(0.0, float(duration_seconds)),
        "status": "completed",
        "summary": summary.strip() if summary and summary.strip() else None,
    }

    meeting_id = None
    storage_path = f"{user_id}/{safe_name}"
    audio_uploaded = False

    try:
        inserted = client.table("meetings").insert(meeting_row).execute()
        if not inserted.data:
            raise RuntimeError("Supabase did not return the new meeting record.")
        meeting_id = inserted.data[0]["id"]

        storage_path = f"{user_id}/{meeting_id}/{safe_name}"
        content_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"

        client.storage.from_(BUCKET_NAME).upload(
            path=storage_path,
            file=audio_bytes,
            file_options={"content-type": content_type, "upsert": "true"},
        )
        audio_uploaded = True

        client.table("recordings").insert({
            "meeting_id": meeting_id,
            "user_id": user_id,
            "file_name": safe_name,
            "storage_path": storage_path,
            "mime_type": content_type,
            "file_size_bytes": len(audio_bytes),
            "duration_seconds": max(0.0, float(duration_seconds)),
        }).execute()

        transcript_rows = []
        if tenglish and tenglish.strip():
            transcript_rows.append({
                "meeting_id": meeting_id,
                "user_id": user_id,
                "transcript_type": "tenglish",
                "content": tenglish.strip(),
            })
        if english and english.strip():
            transcript_rows.append({
                "meeting_id": meeting_id,
                "user_id": user_id,
                "transcript_type": "english",
                "content": english.strip(),
            })
        _insert_rows(client, "transcripts", transcript_rows)

        # Create one participant record for each distinct diarization speaker.
        speaker_entries = speaker_entries or []
        speaker_names = speaker_names or {}
        speaker_ids = []
        for entry in speaker_entries:
            sid = str(entry.get("speaker_id", "unknown"))
            if sid not in speaker_ids:
                speaker_ids.append(sid)

        participant_id_by_speaker: dict[str, str] = {}
        participant_rows = []
        for sid in speaker_ids:
            label = f"Speaker {int(sid) + 1}" if sid.isdigit() else f"Speaker {sid}"
            confirmed = (speaker_names.get(sid) or "").strip()
            participant_rows.append({
                "meeting_id": meeting_id,
                "user_id": user_id,
                "speaker_label": label,
                "confirmed_name": confirmed or None,
            })

        participants = _insert_rows(client, "participants", participant_rows)
        # The insert response follows the input row order.
        for sid, participant in zip(speaker_ids, participants):
            participant_id_by_speaker[sid] = participant["id"]

        segment_rows = []
        for entry in speaker_entries:
            text = str(entry.get("transcript", "") or "").strip()
            if not text:
                continue
            sid = str(entry.get("speaker_id", "unknown"))
            segment_rows.append({
                "meeting_id": meeting_id,
                "user_id": user_id,
                "participant_id": participant_id_by_speaker.get(sid),
                "start_time_seconds": max(
                    0.0, float(entry.get("start_time_seconds", 0) or 0)
                ),
                "end_time_seconds": max(
                    0.0, float(entry.get("end_time_seconds", 0) or 0)
                ),
                "content": text,
            })
        _insert_rows(client, "speaker_segments", segment_rows)

        # Save only reviewed, structured action items. Never infer owners here.
        action_rows = []
        for item in action_items or []:
            task = str(item.get("task", "") or "").strip()
            if not task:
                continue
            owner_speaker_id = item.get("owner_speaker_id")
            owner_participant_id = (
                participant_id_by_speaker.get(str(owner_speaker_id))
                if owner_speaker_id is not None else None
            )
            deadline = item.get("deadline") or None
            action_rows.append({
                "meeting_id": meeting_id,
                "user_id": user_id,
                "task": task,
                "owner_name": str(item.get("owner_name") or "Not specified"),
                "owner_participant_id": owner_participant_id,
                "deadline": deadline,
                "status": str(item.get("status") or "pending"),
                "notes": item.get("notes") or None,
            })
        _insert_rows(client, "action_items", action_rows)

        return str(meeting_id)

    except Exception:
        # Best-effort cleanup to avoid leaving an orphaned recording/meeting.
        if audio_uploaded:
            try:
                client.storage.from_(BUCKET_NAME).remove([storage_path])
            except Exception:
                pass
        if meeting_id:
            try:
                client.table("meetings").delete().eq("id", meeting_id).eq(
                    "user_id", user_id
                ).execute()
            except Exception:
                pass
        raise


def list_user_meetings(limit: int = 50) -> list[dict[str, Any]]:
    """Return recent meetings owned by the currently authenticated user."""
    user_id = _current_user_id()
    client = get_supabase_client()
    response = (
        client.table("meetings")
        .select(
            "id,user_id,title,meeting_type,language_code,started_at,"
            "ended_at,duration_seconds,status,created_at,summary"
        )
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(max(1, min(int(limit), 100)))
        .execute()
    )
    return response.data or []


def get_meeting_details(meeting_id: str) -> dict[str, Any]:
    """Fetch a meeting and its related rows, constrained to the signed-in user."""
    user_id = _current_user_id()
    client = get_supabase_client()

    meeting_response = (
        client.table("meetings")
        .select("*")
        .eq("id", meeting_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )
    meeting = meeting_response.data
    if not meeting:
        raise LookupError("Meeting not found or you do not have access.")

    result: dict[str, Any] = {"meeting": meeting}
    for table in (
        "recordings",
        "participants",
        "transcripts",
        "speaker_segments",
        "action_items",
    ):
        response = (
            client.table(table)
            .select("*")
            .eq("meeting_id", meeting_id)
            .eq("user_id", user_id)
            .execute()
        )
        result[table] = response.data or []

    return result
