
import { useEffect, useRef, useState } from 'react'
import type { Session } from '@supabase/supabase-js'
import { jsPDF } from 'jspdf'
import {
  LayoutDashboard,
  Mic,
  History,
  FileText,
  Star,
  Settings,
  Search,
  Plus,
  Clock,
  Users,
  AudioLines,
  ArrowUpRight,
  Sparkles,
  LogOut,
  Trash2,
  ArrowLeft,
  RefreshCw,
  Play,
  Pause,
  Square,
  Upload,
  Headphones,
} from 'lucide-react'

import Auth from './Auth'
import { supabase } from './lib/supabase'
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

type SavedTranscript = { id: string; transcript_type: 'tenglish' | 'english'; content: string; created_at: string }
type MeetingInsights = {
  summary: string | null
  status: string
  speakers: Array<{ participant_id: string; speaker: string; speaking_seconds: number; contribution_percent: number; segment_count: number; words: number }>
  action_items: Array<{ id: string; task: string; owner_name: string | null; deadline: string | null; status: string; notes: string | null }>
}

type Meeting = {
  id: string
  user_id: string
  title: string
  started_at: string | null
  duration_seconds: number | null
  status: string
  summary: string | null
  meeting_type?: 'live' | 'upload'
  created_at?: string | null
  is_favorite?: boolean
}

const navigation = [
  { label: 'Dashboard', icon: LayoutDashboard, active: true },
  { label: 'New Recording', icon: Mic, active: false },
  { label: 'Meetings', icon: History, active: false },
  { label: 'Favourites', icon: Star, active: false },
  { label: 'Settings', icon: Settings, active: false },
]

const formatDuration = (seconds: number | null) => {
  if (seconds === null) return 'Not available'

  if (seconds < 60) return `${Math.round(seconds)} sec`
  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = Math.round(seconds % 60)
  return remainingSeconds ? `${minutes} min ${remainingSeconds} sec` : `${minutes} min`
}

const countTextMatches = (content: string, query: string) => {
  if (!query.trim()) return 0
  return content.match(new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'))?.length ?? 0
}

const highlightTranscript = (content: string, query: string) => {
  const cleaned = query.trim()
  if (!cleaned) return content
  const escaped = cleaned.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const parts = content.split(new RegExp(`(${escaped})`, 'gi'))
  let matchIndex = 0
  return parts.map((part, index) => {
    if (part.toLowerCase() === cleaned.toLowerCase()) {
      const current = matchIndex++
      return <mark key={index} data-transcript-match={current} className="rounded bg-yellow-300 px-0.5 text-black">{part}</mark>
    }
    return <span key={index}>{part}</span>
  })
}

const formatMeetingDate = (date: string | null) => {
  if (!date) return 'Date unavailable'

  const parsedDate = new Date(date)
  if (Number.isNaN(parsedDate.getTime())) return 'Date unavailable'

  return parsedDate.toLocaleString()
}

function App() {
  const [backendStatus, setBackendStatus] = useState('Checking...')
  const [session, setSession] = useState<Session | null>(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [signingOut, setSigningOut] = useState(false)
  const displayName =
    session?.user.user_metadata?.full_name ||
    session?.user.email?.split('@')[0] ||
    'User'

  const userEmail = session?.user.email || ''
  const currentUserId = session?.user.id ?? null

  const [meetings, setMeetings] = useState<Meeting[]>([])
  const [meetingsLoading, setMeetingsLoading] = useState(true)
  const [meetingsError, setMeetingsError] = useState('')

  const [transcriptCount, setTranscriptCount] = useState<number | null>(null)
  const [showCreateMeeting, setShowCreateMeeting] = useState(false)
  const [newMeetingTitle, setNewMeetingTitle] = useState('')
  const [newMeetingType, setNewMeetingType] = useState<'live' | 'upload'>('live')
  const [creatingMeeting, setCreatingMeeting] = useState(false)
  const [createMeetingError, setCreateMeetingError] = useState('')
  const [activePage, setActivePage] = useState('Dashboard')
  const [selectedMeeting, setSelectedMeeting] = useState<Meeting | null>(null)
  const [deletingMeetingId, setDeletingMeetingId] = useState<string | null>(null)
  const [recorderState, setRecorderState] = useState<'idle' | 'recording' | 'paused' | 'saving'>('idle')
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [recordingError, setRecordingError] = useState('')
  const [recordingMessage, setRecordingMessage] = useState('')
  const [uploadingAudio, setUploadingAudio] = useState(false)
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [recordings, setRecordings] = useState<Array<{id:string;file_name:string;mime_type:string|null;file_size_bytes:number|null;duration_seconds:number|null;created_at:string}>>([])
  const [loadingRecordings, setLoadingRecordings] = useState(false)
  const [transcribingRecordingId, setTranscribingRecordingId] = useState<string | null>(null)
  const [transcriptionMessage, setTranscriptionMessage] = useState('')
  const [transcripts, setTranscripts] = useState<SavedTranscript[]>([])
  const [loadingTranscripts, setLoadingTranscripts] = useState(false)
  const [transcriptSearch, setTranscriptSearch] = useState('')
  const [meetingInsights, setMeetingInsights] = useState<MeetingInsights | null>(null)
  const [loadingInsights, setLoadingInsights] = useState(false)
  const [refreshingInsights, setRefreshingInsights] = useState(false)
  const [insightsRefreshMessage, setInsightsRefreshMessage] = useState('')
  const [playbackUrl, setPlaybackUrl] = useState('')
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const recordingChunksRef = useRef<Blob[]>([])
  const recordingStartedAtRef = useRef<number | null>(null)
  const accumulatedSecondsRef = useRef(0)

  useEffect(() => {
    return () => {
      const recorder = mediaRecorderRef.current
      if (recorder && recorder.state !== 'inactive') recorder.stop()
    }
  }, [])

  // Authentication
  useEffect(() => {
    let active = true

    // Subscribe first so an auth change cannot be missed while the initial
    // session is being read.
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, newSession) => {
      if (active) {
        setSession(newSession)
        setAuthLoading(false)
      }
    })

    const getInitialSession = async () => {
      const { data, error } = await supabase.auth.getSession()

      if (!active) return

      if (error) {
        console.error('Session error:', error.message)
      }

      setSession(data.session)
      setAuthLoading(false)
    }

    void getInitialSession()

    return () => {
      active = false
      subscription.unsubscribe()
    }
  }, [])

  
// Fetch dashboard data through FastAPI using the active Supabase session.
  useEffect(() => {
    if (!currentUserId) {
      setMeetings([])
      setTranscriptCount(null)
      setMeetingsError('')
      setMeetingsLoading(false)
      setBackendStatus('Disconnected')
      return
    }

    let cancelled = false

    const fetchDashboardData = async () => {
      setMeetings([])
      setTranscriptCount(null)
      setMeetingsLoading(true)
      setMeetingsError('')
      setBackendStatus('Checking...')

      try {
        const {
          data: { session: activeSession },
          error: sessionError,
        } = await supabase.auth.getSession()

        if (sessionError || !activeSession) {
          throw new Error('Your session has expired. Please sign in again.')
        }

        const response = await fetch(`${API_BASE_URL}/api/dashboard`, {
          headers: {
            Authorization: `Bearer ${activeSession.access_token}`,
          },
        })

        if (!response.ok) {
          const errorBody = await response.json().catch(() => ({}))
          throw new Error(
            errorBody.detail || 'Unable to load dashboard data.'
          )
        }

        const result = await response.json()

        if (!result.success) {
          throw new Error('Dashboard data could not be retrieved.')
        }

        if (cancelled) return

        setMeetings(result.meetings ?? [])
        setTranscriptCount(result.statistics?.transcript_count ?? 0)
        setBackendStatus('healthy')
      } catch (error) {
        console.error('Dashboard API error:', error)

        if (!cancelled) {
          setBackendStatus('Disconnected')
          setMeetingsError(
            error instanceof Error
              ? error.message
              : 'Something went wrong while loading your dashboard.'
          )
          setMeetings([])
          setTranscriptCount(null)
        }
      } finally {
        if (!cancelled) {
          setMeetingsLoading(false)
        }
      }
    }

    void fetchDashboardData()

    return () => {
      cancelled = true
    }
  }, [currentUserId])


  // Keep the visible recording timer in sync while capture is active.
  useEffect(() => {
    if (recorderState !== 'recording') return
    const timer = window.setInterval(() => {
      const startedAt = recordingStartedAtRef.current
      if (startedAt !== null) {
        setRecordingSeconds(accumulatedSecondsRef.current + Math.floor((Date.now() - startedAt) / 1000))
      }
    }, 500)
    return () => window.clearInterval(timer)
  }, [recorderState])

  // Logout
  
const handleLogout = async () => {
  if (signingOut) return

  setSigningOut(true)

  try {
    const { error } = await supabase.auth.signOut()

    if (error) {
      throw error
    }

    // Immediately clear the old account from the React UI.
    setSession(null)
    setMeetings([])
    setTranscriptCount(null)
    setMeetingsError('')
  } catch (error) {
    console.error('Logout error:', error)
  } finally {
    setSigningOut(false)
  }
}


const getAccessToken = async () => {
  const { data, error } = await supabase.auth.getSession()
  if (error || !data.session) {
    throw new Error('Your session has expired. Please sign in again.')
  }
  return data.session.access_token
}

const handleCreateMeeting = async (meetingType: 'live' | 'upload' = 'live') => {
  const title = newMeetingTitle.trim()
  if (!title) {
    setCreateMeetingError('Please enter a meeting title.')
    return
  }
  if (!currentUserId || creatingMeeting) return

  setCreatingMeeting(true)
  setCreateMeetingError('')
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        title,
        meeting_type: meetingType,
        language_code: 'te-IN',
      }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) {
      throw new Error(result.detail || 'Unable to create meeting.')
    }

    const createdMeeting = result.meeting as Meeting
    setMeetings((previous) => [createdMeeting, ...previous])
    setNewMeetingTitle('')
    setShowCreateMeeting(false)
    setActivePage('New Recording')
    setSelectedMeeting(createdMeeting)
  } catch (error) {
    console.error('Meeting creation error:', error)
    setCreateMeetingError(
      error instanceof Error ? error.message : 'Unable to create meeting.'
    )
  } finally {
    setCreatingMeeting(false)
  }
}

const loadRecordings = async (meetingId: string) => {
  setLoadingRecordings(true)
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${meetingId}/recordings`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to load recordings.')
    setRecordings(result.recordings ?? [])
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Unable to load recordings.')
  } finally {
    setLoadingRecordings(false)
  }
}

const loadTranscripts = async (meetingId: string) => {
  setLoadingTranscripts(true)
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${meetingId}/transcripts`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to load transcripts.')
    setTranscripts(result.transcripts ?? [])
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Unable to load transcripts.')
  } finally {
    setLoadingTranscripts(false)
  }
}

const loadMeetingInsights = async (meetingId: string) => {
  setLoadingInsights(true)
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${meetingId}/insights`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to load meeting insights.')
    setMeetingInsights(result as MeetingInsights)
  } catch (error) {
    console.error('Meeting insights error:', error)
    setMeetingInsights(null)
  } finally {
    setLoadingInsights(false)
  }
}

const renameSpeaker = async (participantId: string, currentName: string) => {
  if (!selectedMeeting) return
  const confirmedName = window.prompt('Enter this speaker’s name:', currentName)
  if (confirmedName === null) return
  const cleanedName = confirmedName.trim()
  if (!cleanedName) {
    setRecordingError('Speaker name cannot be blank.')
    return
  }
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${selectedMeeting.id}/participants/${participantId}`, {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmed_name: cleanedName }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to rename speaker.')
    await loadMeetingInsights(selectedMeeting.id)
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Unable to rename speaker.')
  }
}

const exportMeetingPdf = () => {
  if (!selectedMeeting) return
  const pdf = new jsPDF({ unit: 'mm', format: 'a4' })
  const pageHeight = pdf.internal.pageSize.getHeight()
  const left = 16
  const maxWidth = 178
  let y = 18
  const addText = (value: string, size = 10, bold = false) => {
    pdf.setFont('helvetica', bold ? 'bold' : 'normal')
    pdf.setFontSize(size)
    const lines = pdf.splitTextToSize(value || 'Not available', maxWidth)
    const lineHeight = size * 0.48
    if (y + lines.length * lineHeight > pageHeight - 16) { pdf.addPage(); y = 18 }
    pdf.text(lines, left, y)
    y += lines.length * lineHeight + 4
  }
  addText('MeetMind AI — Meeting Report', 18, true)
  addText(selectedMeeting.title, 14, true)
  addText(`Date: ${formatMeetingDate(selectedMeeting.created_at || selectedMeeting.started_at)}`)
  addText(`Status: ${selectedMeeting.status} | Duration: ${formatDuration(selectedMeeting.duration_seconds)}`)
  addText('SUMMARY & KEY DECISIONS', 12, true)
  addText(meetingInsights?.summary || selectedMeeting.summary || 'No summary available.')
  addText('TRANSCRIPTS', 12, true)
  for (const transcript of transcripts) {
    addText(transcript.transcript_type === 'tenglish' ? 'Original · Roman-script Tenglish' : 'English translation', 10, true)
    addText(transcript.content)
  }
  addText('SPEAKERS', 12, true)
  for (const speaker of meetingInsights?.speakers || []) {
    addText(`${speaker.speaker}: ${Math.round(speaker.speaking_seconds)} seconds; ${speaker.contribution_percent}% contribution; ${speaker.segment_count} turns; ${speaker.words} words`)
  }
  addText('ACTION ITEMS', 12, true)
  for (const item of meetingInsights?.action_items || []) {
    addText(`${item.task} | Owner: ${item.owner_name || 'Not specified'} | Deadline: ${item.deadline || 'Not specified'} | Status: ${item.status}`)
  }
  const safeTitle = selectedMeeting.title.replace(/[^a-z0-9-_]+/gi, '_').slice(0, 60) || 'meeting'
  pdf.save(`${safeTitle}_report.pdf`)
}

const refreshSavedMeetingInsights = async () => {
  if (!selectedMeeting || refreshingInsights) return
  if (!transcripts.some((item) => item.transcript_type === 'english')) {
    setInsightsRefreshMessage('An English transcript is required before refreshing meeting insights.')
    return
  }
  const confirmed = window.confirm('Refresh the summary, decisions and action items using the already-saved English transcript? This makes one Sarvam chat request. The audio will NOT be retranscribed.')
  if (!confirmed) return

  setRefreshingInsights(true)
  setInsightsRefreshMessage('Refreshing meeting insights from the saved transcript…')
  setRecordingError('')
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${selectedMeeting.id}/refresh-insights`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to refresh meeting insights.')
    setInsightsRefreshMessage(`Insights refreshed. ${result.action_items_saved ?? 0} action items saved. Audio was not retranscribed.`)
    await Promise.all([loadMeetingInsights(selectedMeeting.id), refreshDashboard()])
  } catch (error) {
    setInsightsRefreshMessage('')
    setRecordingError(error instanceof Error ? error.message : 'Unable to refresh meeting insights.')
  } finally {
    setRefreshingInsights(false)
  }
}

const transcribeSavedRecording = async (recordingId: string) => {
  if (!selectedMeeting || transcribingRecordingId) return
  if (transcripts.length > 0) {
    setTranscriptionMessage('Transcripts already exist for this meeting. Reprocessing is disabled to prevent duplicate API charges.')
    return
  }
  const confirmed = window.confirm('This will send the saved audio to Sarvam for Tenglish transcription and English translation. It uses two billable transcription jobs. Continue?')
  if (!confirmed) return
  setTranscribingRecordingId(recordingId)
  setRecordingError('')
  setTranscriptionMessage('Transcription is running. Keep this page open; longer recordings may take several minutes.')
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/recordings/${recordingId}/transcribe`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Transcription failed.')
    setTranscriptionMessage(result.insights_warning || 'Transcription, speaker analysis and meeting insights saved successfully.')
    await Promise.all([loadTranscripts(selectedMeeting.id), loadMeetingInsights(selectedMeeting.id), refreshDashboard()])
  } catch (error) {
    setTranscriptionMessage('')
    setRecordingError(error instanceof Error ? error.message : 'Transcription failed.')
  } finally {
    setTranscribingRecordingId(null)
  }
}

useEffect(() => {
  if (selectedMeeting?.id) {
    void loadRecordings(selectedMeeting.id)
    void loadTranscripts(selectedMeeting.id)
    void loadMeetingInsights(selectedMeeting.id)
  } else {
    setRecordings([])
    setTranscripts([])
    setMeetingInsights(null)
  }
}, [selectedMeeting?.id])

const uploadAudioBlob = async (blob: Blob, fileName: string, duration: number) => {
  if (!selectedMeeting) throw new Error('Create or select a meeting first.')
  const token = await getAccessToken()
  const formData = new FormData()
  const safeType = blob.type || 'audio/webm'
  formData.append('file', new File([blob], fileName, { type: safeType }))
  formData.append('duration_seconds', String(duration))
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/api/meetings/${selectedMeeting.id}/recordings`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: formData,
    })
  } catch (networkError) {
    console.error('Recording upload network error:', networkError)
    throw new Error('Cannot reach the MeetMind backend. Confirm that the FastAPI server is running and the API URL is configured correctly.')
  }
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.detail || 'Unable to save audio recording.')
  await loadRecordings(selectedMeeting.id)
  await refreshDashboard()
  setRecordingMessage('Recording saved securely.')
}

const startMicrophoneRecording = async () => {
  setRecordingError('')
  setRecordingMessage('')
  if (!selectedMeeting) {
    setCreateMeetingError('Create a meeting first, then start recording.')
    setShowCreateMeeting(true)
    return
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    setRecordingError('This browser does not support microphone recording. Try the latest Chrome or Edge.')
    return
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']
    const mimeType = preferredTypes.find((type) => MediaRecorder.isTypeSupported(type))
    const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    recordingChunksRef.current = []
    accumulatedSecondsRef.current = 0
    recordingStartedAtRef.current = Date.now()
    setRecordingSeconds(0)
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) recordingChunksRef.current.push(event.data)
    }
    recorder.onerror = () => setRecordingError('The browser encountered an error while recording.')
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop())
      const blob = new Blob(recordingChunksRef.current, { type: recorder.mimeType || 'audio/webm' })
      const duration = accumulatedSecondsRef.current
      if (blob.size === 0) {
        setRecorderState('idle')
        setRecordingError('No audio was captured. Please try again.')
        return
      }
      setRecorderState('saving')
      try {
        const extension = (recorder.mimeType || '').includes('mp4') ? 'm4a' : 'webm'
        await uploadAudioBlob(blob, `meeting-recording-${Date.now()}.${extension}`, duration)
      } catch (error) {
        setRecordingError(error instanceof Error ? error.message : 'Recording could not be saved.')
      } finally {
        setRecorderState('idle')
        recordingStartedAtRef.current = null
      }
    }
    mediaRecorderRef.current = recorder
    recorder.start(1000)
    setRecorderState('recording')
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Microphone permission was denied or unavailable.')
  }
}

const pauseMicrophoneRecording = () => {
  const recorder = mediaRecorderRef.current
  if (!recorder || recorder.state !== 'recording') return
  if (recordingStartedAtRef.current !== null) {
    accumulatedSecondsRef.current += Math.floor((Date.now() - recordingStartedAtRef.current) / 1000)
    recordingStartedAtRef.current = null
  }
  setRecordingSeconds(accumulatedSecondsRef.current)
  recorder.pause()
  setRecorderState('paused')
}

const resumeMicrophoneRecording = () => {
  const recorder = mediaRecorderRef.current
  if (!recorder || recorder.state !== 'paused') return
  recordingStartedAtRef.current = Date.now()
  recorder.resume()
  setRecorderState('recording')
}

const stopMicrophoneRecording = () => {
  const recorder = mediaRecorderRef.current
  if (!recorder || (recorder.state !== 'recording' && recorder.state !== 'paused')) return
  if (recorder.state === 'recording' && recordingStartedAtRef.current !== null) {
    accumulatedSecondsRef.current += Math.floor((Date.now() - recordingStartedAtRef.current) / 1000)
    recordingStartedAtRef.current = null
  }
  setRecordingSeconds(accumulatedSecondsRef.current)
  recorder.stop()
}

const uploadSelectedAudio = async () => {
  if (!audioFile || !selectedMeeting || uploadingAudio) return
  setUploadingAudio(true)
  setRecordingError('')
  setRecordingMessage('')
  try {
    const token = await getAccessToken()
    const formData = new FormData()
    const audioDuration = await new Promise<number>((resolve) => {
      const objectUrl = URL.createObjectURL(audioFile)
      const audio = new Audio()
      audio.preload = 'metadata'
      audio.onloadedmetadata = () => { const duration = Number.isFinite(audio.duration) ? audio.duration : 0; URL.revokeObjectURL(objectUrl); resolve(duration) }
      audio.onerror = () => { URL.revokeObjectURL(objectUrl); resolve(0) }
      audio.src = objectUrl
    })
    if (audioDuration > 0) formData.append('duration_seconds', String(audioDuration))
    formData.append('file', audioFile)
    let response: Response
    try {
      response = await fetch(`${API_BASE_URL}/api/meetings/${selectedMeeting.id}/recordings`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: formData,
      })
    } catch (networkError) {
      console.error('Audio upload network error:', networkError)
      throw new Error('Cannot reach the MeetMind backend. Confirm that the FastAPI server is running and the API URL is configured correctly.')
    }
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Audio upload failed.')
    setAudioFile(null)
    setRecordingMessage('Audio file uploaded and saved securely. Transcription is the next processing step.')
    await loadRecordings(selectedMeeting.id)
    await refreshDashboard()
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Audio upload failed.')
  } finally {
    setUploadingAudio(false)
  }
}

const openRecordingPlayback = async (recordingId: string) => {
  setRecordingError('')
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/recordings/${recordingId}/playback`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to open recording.')
    setPlaybackUrl(result.url)
  } catch (error) {
    setRecordingError(error instanceof Error ? error.message : 'Unable to open recording.')
  }
}

const formatClock = (seconds: number) => {
  const mins = Math.floor(seconds / 60).toString().padStart(2, '0')
  const secs = (seconds % 60).toString().padStart(2, '0')
  return `${mins}:${secs}`
}

const handleDeleteMeeting = async (meetingId: string) => {
  const confirmed = window.confirm(
    'Delete this meeting and its associated records? This cannot be undone.'
  )
  if (!confirmed || deletingMeetingId) return

  setDeletingMeetingId(meetingId)
  try {
    const token = await getAccessToken()
    const response = await fetch(
      `${API_BASE_URL}/api/meetings/${meetingId}`,
      {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      }
    )
    const result = await response.json().catch(() => ({}))
    if (!response.ok) {
      throw new Error(result.detail || 'Unable to delete meeting.')
    }
    setMeetings((previous) => previous.filter((item) => item.id !== meetingId))
    if (selectedMeeting?.id === meetingId) setSelectedMeeting(null)
  } catch (error) {
    console.error('Meeting deletion error:', error)
    window.alert(error instanceof Error ? error.message : 'Unable to delete meeting.')
  } finally {
    setDeletingMeetingId(null)
  }
}

const toggleMeetingFavorite = async (meeting: Meeting) => {
  const nextFavorite = !meeting.is_favorite
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/meetings/${meeting.id}/favorite`, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ is_favorite: nextFavorite }),
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to update favourite.')

    setMeetings((previous) => previous.map((item) =>
      item.id === meeting.id ? { ...item, is_favorite: nextFavorite } : item
    ))
    setSelectedMeeting((previous) => previous?.id === meeting.id
      ? { ...previous, is_favorite: nextFavorite }
      : previous
    )
  } catch (error) {
    console.error('Favourite update error:', error)
    window.alert(error instanceof Error ? error.message : 'Unable to update favourite.')
  }
}

const refreshDashboard = async () => {
  if (!currentUserId) return
  setMeetingsLoading(true)
  setMeetingsError('')
  try {
    const token = await getAccessToken()
    const response = await fetch(`${API_BASE_URL}/api/dashboard`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || 'Unable to refresh dashboard.')
    setMeetings(result.meetings ?? [])
    setTranscriptCount(result.statistics?.transcript_count ?? 0)
    setBackendStatus('healthy')
  } catch (error) {
    setMeetingsError(error instanceof Error ? error.message : 'Refresh failed.')
  } finally {
    setMeetingsLoading(false)
  }
}

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#080914] text-white">
        Checking your account...
      </div>
    )
  }

  if (!session) {
    return <Auth />
  }

  // Calculate statistics from real records
  const totalMeetings = meetings.length

  const totalSeconds = meetings.reduce(
    (total, meeting) => total + (meeting.duration_seconds ?? 0),
    0
  )

  const hoursRecorded = (totalSeconds / 3600).toFixed(2)

  const totalSummaries = meetings.filter(
    (meeting) => meeting.summary?.trim()
  ).length

  const statistics = [
    { label: 'Total Meetings', value: totalMeetings, icon: Users },
    { label: 'Hours Recorded', value: hoursRecorded, icon: Clock },
    {
      label: 'Transcripts',
      value: transcriptCount === null ? '—' : transcriptCount,
      icon: FileText,
    },
    { label: 'AI Summaries', value: totalSummaries, icon: Sparkles },
  ]

  return (
    <div className="min-h-screen bg-[#080914] text-slate-100">

      {/* Sidebar */}
      <aside className="fixed left-0 top-0 hidden h-screen w-64 flex-col border-r border-white/10 bg-[#0c0d1b] p-6 md:flex">

        <div className="mb-8 flex shrink-0 items-center gap-3">
          <div className="rounded-xl bg-purple-600 p-2">
            <AudioLines size={25} />
          </div>
          <div>
            <h1 className="text-xl font-bold">
              MeetMind<span className="text-purple-400"> AI</span>
            </h1>
            <p className="text-xs text-slate-500">
              Intelligent meetings
            </p>
          </div>
        </div>

        <p className="mb-4 shrink-0 text-xs font-semibold uppercase tracking-widest text-slate-500">
          Workspace
        </p>

        <nav className="flex-1 space-y-2">
          {navigation.map((item) => (
            <button
              key={item.label}
              onClick={() => {
                setActivePage(item.label)
                setSelectedMeeting(null)
              }}
              className={`flex w-full items-center gap-3 rounded-xl px-4 py-3 text-sm transition ${
                activePage === item.label
                  ? 'bg-purple-600/20 text-purple-300'
                  : 'text-slate-400 hover:bg-white/5 hover:text-white'
              }`}
            >
              <item.icon size={19} />
              {item.label}
            </button>
          ))}
        </nav>

        <div className="mt-5 shrink-0 rounded-xl border border-white/10 bg-white/5 p-4">
          <div className="flex items-center gap-2">
            <Sparkles size={17} className="text-purple-400" />
            <span className="text-sm font-semibold">
              MeetMind AI
            </span>
          </div>
          <p className="mt-2 text-xs text-slate-400">
            Your conversations, understood.
          </p>
        </div>
      </aside>

      {/* Main Dashboard */}
      <main className="min-h-screen px-5 py-8 md:ml-64 md:px-10">

        {/* Header */}
        <header className="mb-10 flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm text-slate-400">
              Your workspace
            </p>

            <h2 className="mt-1 text-3xl font-bold">
              {selectedMeeting ? selectedMeeting.title : activePage}
            </h2>
            <p className="mt-2 text-sm text-purple-300">
              Welcome, {displayName}
            </p>

            <p className="text-xs text-slate-500">
              {userEmail}
            </p>

            <p className="mt-2 text-sm text-slate-400">
              Backend:{' '}
              <span className="text-emerald-400">
                {backendStatus}
              </span>
            </p>
          </div>

          <div className="flex items-center gap-3">
            <button className="rounded-xl border border-white/10 p-3 text-slate-400 hover:bg-white/5">
              <Search size={19} />
            </button>

            <button
  onClick={() => {
    setCreateMeetingError('')
    setShowCreateMeeting(true)
  }}
  className="flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold shadow-lg shadow-purple-900/30 transition hover:bg-purple-500"
>
  <Plus size={18} />
  New Meeting
</button>

            <button
              onClick={handleLogout}
              disabled={signingOut}
              className="flex items-center gap-2 rounded-xl border border-white/10 px-4 py-3 text-sm text-slate-300 transition hover:bg-white/5 disabled:opacity-50"
            >
              <LogOut size={17} />
              {signingOut ? 'Signing out...' : 'Logout'}
            </button>
          </div>
        </header>

        {activePage === 'Dashboard' && !selectedMeeting && (
          <>
        {/* Real Statistics */}
        <section className="mb-8 grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {statistics.map((stat) => (
            <div
              key={stat.label}
              className="rounded-2xl border border-white/10 bg-[#111222] p-5"
            >
              <div className="mb-5 flex items-center justify-between">
                <span className="text-sm text-slate-400">
                  {stat.label}
                </span>
                <stat.icon size={19} className="text-purple-400" />
              </div>

              <p className="text-3xl font-bold">
                {meetingsLoading ? '...' : stat.value}
              </p>
            </div>
          ))}
        </section>

        {/* Hero Section */}
        <section className="mb-8 overflow-hidden rounded-2xl border border-purple-500/20 bg-gradient-to-r from-[#211443] to-[#111326] p-7 md:p-9">
          <div className="max-w-2xl">
            <div className="mb-4 flex items-center gap-2 text-sm font-medium text-purple-300">
              <AudioLines size={18} />
              YOUR AI MEETING ASSISTANT
            </div>

            <h3 className="text-2xl font-bold md:text-3xl">
              Every conversation has something worth remembering.
            </h3>

            <p className="mt-3 text-sm leading-6 text-slate-300">
              Record meetings, capture live Tenglish conversations
              and turn them into useful insights.
            </p>

            <button onClick={() => setActivePage('New Recording')} className="mt-6 flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold hover:bg-purple-500">
              <Mic size={18} />
              Start Recording
              <ArrowUpRight size={17} />
            </button>
          </div>
        </section>

        {/* Recent Meetings */}
        <section className="rounded-2xl border border-white/10 bg-[#111222] p-6">
          <div className="mb-6">
            <h3 className="text-lg font-semibold">
              Recent Meetings
            </h3>
            <p className="mt-1 text-sm text-slate-500">
              Your latest conversations
            </p>
          </div>

          {meetingsLoading ? (
            <p className="py-8 text-center text-sm text-slate-400">
              Loading your meetings...
            </p>
          ) : meetingsError ? (
            <p className="py-8 text-center text-sm text-red-400">
              {meetingsError}
            </p>
          ) : meetings.length === 0 ? (
            <div className="py-12 text-center">
              <FileText
                size={36}
                className="mx-auto mb-4 text-slate-500"
              />
              <h4 className="font-semibold text-slate-200">
                No meetings yet
              </h4>
              <p className="mt-2 text-sm text-slate-400">
                Your saved meetings will appear here.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {meetings.map((meeting) => (
                <div
                  key={meeting.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-white/5 bg-white/[0.02] p-4 transition hover:border-purple-500/30"
                >
                  <div className="flex items-center gap-4">
                    <div className="rounded-xl bg-purple-500/10 p-3 text-purple-400">
                      <FileText size={21} />
                    </div>

                    <div>
                      <h4 className="font-medium">
                        {meeting.title}
                      </h4>
                      <p className="mt-1 text-xs text-slate-500">
                        {formatMeetingDate(meeting.started_at)}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3 text-xs text-slate-400">
                    <span>{formatDuration(meeting.duration_seconds)}</span>
                    <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-emerald-400">
                      {meeting.status}
                    </span>
                    <button
                      type="button"
                      title={`Delete ${meeting.title}`}
                      aria-label={`Delete meeting ${meeting.title}`}
                      disabled={deletingMeetingId !== null}
                      onClick={() => void handleDeleteMeeting(meeting.id)}
                      className="rounded-lg p-2 text-red-400 transition hover:bg-red-500/10 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

          </>
        )}

        {activePage === 'Meetings' && !selectedMeeting && (
          <section className="rounded-2xl border border-white/10 bg-[#111222] p-6">
            <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-semibold">All Meetings</h3>
                <p className="mt-1 text-sm text-slate-500">Meetings saved to your workspace</p>
              </div>
              <button onClick={refreshDashboard} className="flex items-center gap-2 rounded-xl border border-white/10 px-4 py-2 text-sm text-slate-300 hover:bg-white/5">
                <RefreshCw size={16} /> Refresh
              </button>
            </div>
            {meetingsLoading ? (
              <p className="py-8 text-center text-slate-400">Loading meetings...</p>
            ) : meetingsError ? (
              <p className="py-8 text-center text-red-400">{meetingsError}</p>
            ) : meetings.length === 0 ? (
              <div className="py-12 text-center text-slate-400">
                <FileText size={34} className="mx-auto mb-3" />
                <p className="font-medium text-slate-200">No meetings yet</p>
                <p className="mt-1 text-sm">Create a meeting to get started.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {meetings.map((meeting) => (
                  <div key={meeting.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/5 bg-white/[0.02] p-4">
                    <button onClick={() => setSelectedMeeting(meeting)} className="flex min-w-0 flex-1 items-center gap-3 text-left hover:text-purple-300">
                      <FileText className="shrink-0 text-purple-400" size={21} />
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{meeting.title}</span>
                        <span className="mt-1 block text-xs text-slate-500">{formatMeetingDate(meeting.created_at || meeting.started_at)}</span>
                      </span>
                    </button>
                    <div className="flex items-center gap-3 text-xs text-slate-400">
                      <span>{formatDuration(meeting.duration_seconds)}</span>
                      <span className="rounded-full bg-white/5 px-3 py-1">{meeting.status}</span>
                      <button type="button" title={meeting.is_favorite ? 'Remove from favourites' : 'Add to favourites'} aria-label={meeting.is_favorite ? `Remove ${meeting.title} from favourites` : `Add ${meeting.title} to favourites`} onClick={() => void toggleMeetingFavorite(meeting)} className={`rounded-lg p-2 transition hover:bg-yellow-400/10 ${meeting.is_favorite ? 'text-yellow-400' : 'text-slate-500 hover:text-yellow-400'}`}>
                        <Star size={17} fill={meeting.is_favorite ? 'currentColor' : 'none'} />
                      </button>
                      <button
                        title="Delete meeting"
                        disabled={deletingMeetingId !== null}
                        onClick={() => void handleDeleteMeeting(meeting.id)}
                        className="rounded-lg p-2 text-red-400 hover:bg-red-500/10 disabled:opacity-40"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {selectedMeeting && (
          <section className="rounded-2xl border border-white/10 bg-[#111222] p-6">
            <button onClick={() => setSelectedMeeting(null)} className="mb-6 flex items-center gap-2 text-sm text-purple-300 hover:text-white">
              <ArrowLeft size={16} /> Back to meetings
            </button>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs uppercase tracking-widest text-slate-500">Meeting details</p>
                <h3 className="mt-2 text-2xl font-semibold">{selectedMeeting.title}</h3>
                <p className="mt-2 text-sm text-slate-400">{formatMeetingDate(selectedMeeting.created_at || selectedMeeting.started_at)}</p>
              </div>
              <div className="flex items-center gap-3">
                <span className="rounded-full bg-purple-500/10 px-3 py-1 text-sm text-purple-300">{selectedMeeting.status}</span>
                <button
                  type="button"
                  disabled={deletingMeetingId !== null}
                  onClick={() => void handleDeleteMeeting(selectedMeeting.id)}
                  className="flex items-center gap-2 rounded-lg border border-red-500/30 px-3 py-2 text-xs text-red-300 transition hover:bg-red-500/10 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Trash2 size={15} />
                  {deletingMeetingId === selectedMeeting.id ? 'Deleting…' : 'Delete meeting'}
                </button>
                <button type="button" onClick={() => void toggleMeetingFavorite(selectedMeeting)} className={`rounded-lg border px-3 py-2 text-xs transition ${selectedMeeting.is_favorite ? 'border-yellow-400/40 text-yellow-300 hover:bg-yellow-400/10' : 'border-white/10 text-slate-300 hover:bg-white/5'}`}>
                  <Star size={14} className="mr-1 inline" fill={selectedMeeting.is_favorite ? 'currentColor' : 'none'} />
                  {selectedMeeting.is_favorite ? 'Saved' : 'Add favourite'}
                </button>
                <button type="button" onClick={exportMeetingPdf} className="rounded-lg border border-purple-400/30 px-3 py-2 text-xs text-purple-300 hover:bg-purple-500/10">Export PDF</button>
              </div>
            </div>
            <div className="mt-6 grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl bg-white/[0.03] p-4">
                <p className="text-sm text-slate-400">Meeting type</p>
                <p className="mt-2 font-medium">{selectedMeeting.meeting_type || 'Not specified'}</p>
              </div>
              <div className="rounded-xl bg-white/[0.03] p-4">
                <p className="text-sm text-slate-400">Duration</p>
                <p className="mt-2 font-medium">{formatDuration(selectedMeeting.duration_seconds)}</p>
              </div>
            </div>
            <section className="mt-6 rounded-xl border border-white/10 bg-white/[0.02] p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h4 className="font-semibold">Saved recordings</h4>
                  <p className="mt-1 text-xs text-slate-500">Play the original audio saved with this meeting.</p>
                </div>
                <button type="button" onClick={() => void loadRecordings(selectedMeeting.id)} className="text-xs text-purple-300 hover:text-white">
                  <RefreshCw size={14} className="mr-1 inline" /> Refresh
                </button>
              </div>
              {loadingRecordings ? (
                <p className="text-sm text-slate-400">Loading recordings…</p>
              ) : recordings.length === 0 ? (
                <p className="text-sm text-slate-500">No recordings saved for this meeting.</p>
              ) : (
                <div className="space-y-3">
                  {recordings.map((recording) => (
                    <div key={recording.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white/[0.03] p-4">
                      <div className="min-w-0">
                        <p className="break-all text-sm font-medium">{recording.file_name}</p>
                        <p className="mt-1 text-xs text-slate-500">
                          {recording.file_size_bytes ? `${(recording.file_size_bytes / (1024 * 1024)).toFixed(1)} MB` : 'Size unavailable'}
                          {' · '}
                          {recording.duration_seconds == null ? 'Duration unavailable' : formatClock(Math.round(recording.duration_seconds))}
                        </p>
                      </div>
                      <button type="button" onClick={() => void openRecordingPlayback(recording.id)} className="flex items-center gap-2 rounded-lg border border-purple-400/30 px-3 py-2 text-xs text-purple-300 hover:bg-purple-500/10">
                        <Headphones size={15} /> Play
                      </button>
                    </div>
                  ))}
                </div>
              )}
              {playbackUrl && (
                <audio className="mt-5 w-full" controls src={playbackUrl}>
                  Your browser does not support audio playback.
                </audio>
              )}
            </section>
            <div className="mt-6 rounded-xl bg-white/[0.03] p-4">
              <p className="text-sm font-medium">AI summary and key decisions</p>
              <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-300">{meetingInsights?.summary || selectedMeeting.summary || 'Summary will appear after transcription and analysis.'}</p>
            </div>
            <section className="mt-6 rounded-xl border border-white/10 bg-white/[0.02] p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h4 className="font-semibold">Meeting transcripts</h4>
                  <p className="mt-1 text-xs text-slate-500">Your original Roman-script Tenglish and its English translation.</p>
                </div>
                {loadingTranscripts && <span className="text-xs text-slate-400">Loading transcripts…</span>}
              </div>
              {transcripts.length > 0 && (
                <>
                <input value={transcriptSearch} onChange={(event) => setTranscriptSearch(event.target.value)} placeholder="Search words or phrases in transcripts…" className="mb-2 w-full rounded-xl border border-white/10 bg-[#080914] px-4 py-3 text-sm text-white outline-none focus:border-purple-500" />
                {transcriptSearch.trim() && (() => {
                  const totalMatches = transcripts.reduce((total, item) => total + countTextMatches(item.content, transcriptSearch), 0)
                  return <div className="mb-4 flex flex-wrap items-center gap-3 text-xs text-slate-400"><span>{totalMatches} match{totalMatches === 1 ? '' : 'es'} found across transcripts</span>{totalMatches > 0 && <><button type="button" onClick={() => { const matches = document.querySelectorAll('[data-transcript-match]'); const active = Math.max(0, Array.from(matches).findIndex((node) => node.classList.contains('ring-2'))); const next = (active - 1 + matches.length) % matches.length; matches.forEach((node) => node.classList.remove('ring-2', 'ring-purple-400')); matches[next]?.classList.add('ring-2', 'ring-purple-400'); matches[next]?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }} className="rounded border border-white/15 px-2 py-1 hover:bg-white/5">Previous</button><button type="button" onClick={() => { const matches = document.querySelectorAll('[data-transcript-match]'); const active = Array.from(matches).findIndex((node) => node.classList.contains('ring-2')); const next = (active + 1) % matches.length; matches.forEach((node) => node.classList.remove('ring-2', 'ring-purple-400')); matches[next]?.classList.add('ring-2', 'ring-purple-400'); matches[next]?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }} className="rounded border border-white/15 px-2 py-1 hover:bg-white/5">Next</button></>}</div>
                })()}
                </>
              )}
              {transcripts.length > 0 ? (
                <div className="space-y-4">
                  {(['tenglish', 'english'] as const).map((transcriptType) => {
                    const transcript = transcripts.find((item) => item.transcript_type === transcriptType)
                    if (!transcript) return null
                    return (
                      <div key={transcript.id} className="rounded-xl border border-white/10 bg-[#111222] p-4">
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                          <h5 className="font-semibold text-purple-300">
                            {transcriptType === 'tenglish' ? 'Original · Roman-script Tenglish' : 'English translation'}
                          </h5>
                          <button
                            type="button"
                            onClick={() => {
                              void navigator.clipboard.writeText(transcript.content).catch((error) => {
                                console.error('Transcript copy failed:', error)
                                setRecordingError('Could not copy the transcript. Check browser clipboard permissions.')
                              })
                            }}
                            className="text-xs text-slate-400 hover:text-white"
                          >
                            Copy
                          </button>
                        </div>
                        <p className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-200">{highlightTranscript(transcript.content, transcriptSearch)}</p>
                      </div>
                    )
                  })}
                </div>
              ) : !loadingTranscripts ? (
                <p className="text-sm text-slate-500">No saved transcripts found for this meeting. Open New Recording to check the saved transcription results.</p>
              ) : null}
            </section>
            <div className="mt-6 grid gap-5 lg:grid-cols-2">
              <div className="rounded-xl border border-white/10 bg-white/[0.02] p-4">
                <h4 className="font-semibold">Speaker analytics</h4>
                {loadingInsights ? <p className="mt-3 text-sm text-slate-500">Loading speaker data…</p> : meetingInsights?.speakers.length ? <div className="mt-4 space-y-4">{meetingInsights.speakers.map((speaker) => <div key={speaker.speaker}><div className="flex items-center justify-between gap-3 text-sm"><span className="flex items-center gap-2 font-medium">{speaker.speaker}<button type="button" onClick={() => void renameSpeaker(speaker.participant_id, speaker.speaker)} className="text-xs text-purple-300 hover:text-white">Rename</button></span><span className="text-purple-300">{speaker.contribution_percent}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-purple-500" style={{ width: `${Math.min(100, speaker.contribution_percent)}%` }} /></div><p className="mt-1 text-xs text-slate-500">{Math.floor(speaker.speaking_seconds / 60)}m {Math.round(speaker.speaking_seconds % 60)}s · {speaker.segment_count} speaking turns · {speaker.words} words</p></div>)}</div> : <p className="mt-3 text-sm text-slate-500">Speaker analytics will appear after diarization.</p>}
              </div>
              <div className="rounded-xl border border-white/10 bg-white/[0.02] p-4">
                <h4 className="font-semibold">Action items</h4>
                {meetingInsights?.action_items.length ? <div className="mt-3 space-y-3">{meetingInsights.action_items.map((item) => <div key={item.id} className="rounded-lg bg-white/[0.03] p-3"><p className="text-sm text-slate-200">{item.task}</p><p className="mt-2 text-xs text-slate-400">Owner: {item.owner_name || 'Not specified'} · Deadline: {
                              item.deadline ||
                              item.notes?.match(/Deadline mentioned:\s*([^\n]+)/i)?.[1] ||
                              'Not specified'
                            }</p><p className="mt-1 text-xs text-purple-300">{item.status.replace('_', ' ')}</p></div>)}</div> : <p className="mt-3 text-sm text-slate-500">No action items have been extracted yet.</p>}
              </div>
            </div>
          </section>
        )}

        {activePage === 'New Recording' && (
          <section className="space-y-6">
            <div className="rounded-2xl border border-purple-500/20 bg-gradient-to-br from-[#211443] to-[#111326] p-7">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-3 text-purple-300"><Mic size={22} /><span className="text-sm font-semibold tracking-wide">RECORDING STUDIO</span></div>
                  <h3 className="mt-3 text-2xl font-bold">Capture or upload a meeting</h3>
                  <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">Record from your microphone or upload an existing audio file. Audio is stored in your private Supabase bucket.</p>
                </div>
                {!selectedMeeting && <button onClick={() => { setCreateMeetingError(''); setNewMeetingTitle(''); setShowCreateMeeting(true) }} className="flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold hover:bg-purple-500"><Plus size={18} /> Create meeting</button>}
              </div>
              {selectedMeeting && (
                <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 bg-black/20 p-4">
                  <div><p className="text-xs text-slate-400">CURRENT MEETING</p><p className="mt-1 font-semibold">{selectedMeeting.title}</p></div>
                  <button onClick={() => { setSelectedMeeting(null); setPlaybackUrl(''); setRecordingError(''); setRecordingMessage('') }} className="rounded-lg border border-white/15 px-3 py-2 text-xs text-slate-300 hover:bg-white/5">Choose another meeting</button>
                </div>
              )}
            </div>

            {selectedMeeting && (
              <div className="grid gap-6 lg:grid-cols-2">
                <div className="rounded-2xl border border-white/10 bg-[#111222] p-6">
                  <div className="flex items-center gap-2"><Mic className="text-purple-400" size={20}/><h4 className="font-semibold">Live microphone recording</h4></div>
                  <div className="my-7 text-center">
                    <p className="font-mono text-5xl font-semibold tracking-wider">{formatClock(recordingSeconds)}</p>
                    <p className="mt-2 text-xs text-slate-500">{recorderState === 'recording' ? 'Recording in progress' : recorderState === 'paused' ? 'Recording paused' : recorderState === 'saving' ? 'Saving securely…' : 'Ready to record'}</p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-3">
                    {recorderState === 'idle' && <button onClick={() => void startMicrophoneRecording()} className="flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold hover:bg-purple-500"><Play size={17}/> Start recording</button>}
                    {recorderState === 'recording' && <button onClick={pauseMicrophoneRecording} className="flex items-center gap-2 rounded-xl border border-white/15 px-5 py-3 text-sm hover:bg-white/5"><Pause size={17}/> Pause</button>}
                    {recorderState === 'paused' && <button onClick={resumeMicrophoneRecording} className="flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold hover:bg-purple-500"><Play size={17}/> Resume</button>}
                    {(recorderState === 'recording' || recorderState === 'paused') && <button onClick={stopMicrophoneRecording} className="flex items-center gap-2 rounded-xl bg-red-600 px-5 py-3 text-sm font-semibold hover:bg-red-500"><Square size={16}/> Stop & save</button>}
                    {recorderState === 'saving' && <span className="text-sm text-purple-300">Uploading recording…</span>}
                  </div>
                  <p className="mt-5 text-center text-xs text-slate-500">Keep this tab open until the recording has finished saving.</p>
                </div>

                <div className="rounded-2xl border border-white/10 bg-[#111222] p-6">
                  <div className="flex items-center gap-2"><Upload className="text-purple-400" size={20}/><h4 className="font-semibold">Upload existing audio</h4></div>
                  <p className="mt-2 text-sm text-slate-400">Supported: MP3, WAV, WebM, OGG, M4A, AAC and FLAC. Maximum 100 MB.</p>
                  <input type="file" accept="audio/*,.mp3,.wav,.webm,.ogg,.m4a,.aac,.flac" onChange={(event) => setAudioFile(event.target.files?.[0] ?? null)} className="mt-6 block w-full text-sm text-slate-300 file:mr-4 file:rounded-lg file:border-0 file:bg-purple-600 file:px-4 file:py-2 file:font-semibold file:text-white hover:file:bg-purple-500"/>
                  {audioFile && <p className="mt-3 break-all text-xs text-slate-300">{audioFile.name} · {(audioFile.size / (1024 * 1024)).toFixed(1)} MB</p>}
                  <button disabled={!audioFile || uploadingAudio} onClick={() => void uploadSelectedAudio()} className="mt-5 flex items-center gap-2 rounded-xl bg-purple-600 px-5 py-3 text-sm font-semibold hover:bg-purple-500 disabled:cursor-not-allowed disabled:opacity-50"><Upload size={17}/>{uploadingAudio ? 'Uploading…' : 'Upload audio'}</button>
                </div>
              </div>
            )}

            {recordingError && <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">{recordingError}</div>}
            {recordingMessage && <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-300">{recordingMessage}</div>}

            {selectedMeeting && (
              <div className="rounded-2xl border border-white/10 bg-[#111222] p-6">
                <div className="flex items-center justify-between gap-3"><h4 className="font-semibold">Saved recordings</h4><button onClick={() => void loadRecordings(selectedMeeting.id)} className="text-xs text-purple-300 hover:text-white"><RefreshCw size={14} className="mr-1 inline"/> Refresh</button></div>
                {loadingRecordings ? <p className="mt-4 text-sm text-slate-400">Loading recordings…</p> : recordings.length === 0 ? <p className="mt-4 text-sm text-slate-500">No recordings saved for this meeting yet.</p> : <div className="mt-4 space-y-3">{recordings.map((recording) => <div key={recording.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white/[0.03] p-4"><div className="min-w-0"><p className="break-all text-sm font-medium">{recording.file_name}</p><p className="mt-1 text-xs text-slate-500">{recording.file_size_bytes ? `${(recording.file_size_bytes / (1024 * 1024)).toFixed(1)} MB` : 'Size unavailable'} · {recording.duration_seconds == null ? 'Duration unavailable' : formatClock(Math.round(recording.duration_seconds))}</p></div><div className="flex flex-wrap items-center gap-2"><button onClick={() => void openRecordingPlayback(recording.id)} className="flex items-center gap-2 rounded-lg border border-purple-400/30 px-3 py-2 text-xs text-purple-300 hover:bg-purple-500/10"><Headphones size={15}/> Play</button><button disabled={!!transcribingRecordingId || transcripts.length > 0} onClick={() => void transcribeSavedRecording(recording.id)} className="flex items-center gap-2 rounded-lg bg-purple-600 px-3 py-2 text-xs font-semibold text-white hover:bg-purple-500 disabled:cursor-not-allowed disabled:opacity-50">{transcribingRecordingId === recording.id ? 'Transcribing…' : transcripts.length > 0 ? 'Already transcribed' : 'Transcribe'}</button></div></div>)}</div>}
                {playbackUrl && <audio className="mt-5 w-full" controls src={playbackUrl}>Your browser does not support audio playback.</audio>}
                {transcriptionMessage && <div className="mt-4 rounded-xl border border-purple-400/20 bg-purple-500/10 p-4 text-sm text-purple-200">{transcriptionMessage}</div>}
                {loadingTranscripts ? <p className="mt-5 text-sm text-slate-400">Loading transcripts…</p> : transcripts.length > 0 && <div className="mt-6 space-y-4"><h4 className="font-semibold">Transcription results</h4>{transcripts.map((transcript) => <div key={transcript.id} className="rounded-xl border border-white/10 bg-white/[0.03] p-4"><div className="mb-3 flex items-center justify-between gap-3"><h5 className="font-semibold text-purple-300">{transcript.transcript_type === 'tenglish' ? 'Original · Roman-script Tenglish' : 'English translation'}</h5><button onClick={() => void navigator.clipboard.writeText(transcript.content)} className="text-xs text-slate-400 hover:text-white">Copy</button></div><p className="whitespace-pre-wrap text-sm leading-7 text-slate-200">{transcript.content}</p></div>)}</div>}
                {meetingInsights && <div className="mt-6 grid gap-5 lg:grid-cols-2"><div className="rounded-xl border border-white/10 bg-white/[0.02] p-4"><h4 className="font-semibold">Speaker contribution</h4>{meetingInsights.speakers.length ? <div className="mt-3 space-y-3">{meetingInsights.speakers.map((speaker) => <div key={speaker.speaker}><div className="flex justify-between text-sm"><span>{speaker.speaker}</span><span className="text-purple-300">{speaker.contribution_percent}%</span></div><div className="mt-1 h-2 rounded-full bg-white/10"><div className="h-2 rounded-full bg-purple-500" style={{width: `${Math.min(100, speaker.contribution_percent)}%`}} /></div><p className="mt-1 text-xs text-slate-500">{Math.round(speaker.speaking_seconds)} seconds speaking · {speaker.segment_count} turns</p></div>)}</div> : <p className="mt-3 text-sm text-slate-500">No speaker segments available.</p>}</div><div className="rounded-xl border border-white/10 bg-white/[0.02] p-4"><div className="flex flex-wrap items-center justify-between gap-3"><h4 className="font-semibold">Action items</h4><button disabled={refreshingInsights || !transcripts.some((item) => item.transcript_type === 'english')} onClick={() => void refreshSavedMeetingInsights()} className="rounded-lg border border-purple-400/30 px-3 py-2 text-xs text-purple-300 hover:bg-purple-500/10 disabled:cursor-not-allowed disabled:opacity-50">{refreshingInsights ? 'Refreshing…' : 'Improve extraction'}</button></div>{meetingInsights.action_items.length ? <div className="mt-3 space-y-3">{meetingInsights.action_items.map((item) => <div key={item.id} className="rounded-lg bg-white/[0.03] p-3"><p className="text-sm">{item.task}</p><p className="mt-1 text-xs text-slate-400">Owner: {item.owner_name || 'Not specified'} · Deadline: {
                              item.deadline ||
                              item.notes?.match(/Deadline mentioned:\s*([^\n]+)/i)?.[1] ||
                              'Not specified'
                            }</p>{item.notes && <p className="mt-2 whitespace-pre-wrap text-xs text-slate-500">{item.notes}</p>}</div>)}</div> : <p className="mt-3 text-sm text-slate-500">No action items extracted.</p>}{insightsRefreshMessage && <p className="mt-3 text-xs text-purple-300">{insightsRefreshMessage}</p>}</div></div>}
              </div>
            )}
          </section>
        )}

        {activePage === 'Favourites' && (
          <section className="rounded-2xl border border-white/10 bg-[#111222] p-6">
            <div className="mb-6">
              <div className="flex items-center gap-2">
                <Star className="text-purple-400" size={22} />
                <h3 className="text-lg font-semibold">Favourite meetings</h3>
              </div>
              <p className="mt-1 text-sm text-slate-500">Meetings you have saved for quick access.</p>
            </div>
            {meetingsLoading ? (
              <p className="py-8 text-center text-sm text-slate-400">Loading favourites...</p>
            ) : meetingsError ? (
              <p className="py-8 text-center text-sm text-red-400">{meetingsError}</p>
            ) : meetings.filter((meeting) => meeting.is_favorite).length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/10 px-5 py-10 text-center">
                <Star size={34} className="mx-auto mb-3 text-slate-500" />
                <p className="font-medium text-slate-200">No favourite meetings yet</p>
                <p className="mt-1 text-sm text-slate-400">Open Meetings and select the star beside a meeting to save it here.</p>
                <button onClick={() => setActivePage('Meetings')} className="mt-4 rounded-lg bg-purple-600 px-4 py-2 text-sm font-semibold hover:bg-purple-500">Browse meetings</button>
              </div>
            ) : (
              <div className="space-y-3">
                {meetings.filter((meeting) => meeting.is_favorite).map((meeting) => (
                  <div key={meeting.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/5 bg-white/[0.02] p-4">
                    <button onClick={() => setSelectedMeeting(meeting)} className="flex min-w-0 flex-1 items-center gap-3 text-left hover:text-purple-300">
                      <FileText className="shrink-0 text-purple-400" size={21} />
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{meeting.title}</span>
                        <span className="mt-1 block text-xs text-slate-500">{formatMeetingDate(meeting.created_at || meeting.started_at)} · {formatDuration(meeting.duration_seconds)}</span>
                      </span>
                    </button>
                    <button type="button" title="Remove from favourites" aria-label={`Remove ${meeting.title} from favourites`} onClick={() => void toggleMeetingFavorite(meeting)} className="rounded-lg p-2 text-yellow-400 transition hover:bg-yellow-400/10">
                      <Star size={19} fill="currentColor" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {activePage === 'Settings' && (
          <section className="rounded-2xl border border-white/10 bg-[#111222] p-8">
            <Settings className="text-purple-400" size={28} />
            <h3 className="mt-4 text-xl font-semibold">Account settings</h3>
            <div className="mt-5 space-y-3 text-sm">
              <div className="rounded-xl bg-white/[0.03] p-4"><span className="text-slate-500">Name</span><p className="mt-1">{displayName}</p></div>
              <div className="rounded-xl bg-white/[0.03] p-4"><span className="text-slate-500">Email</span><p className="mt-1">{userEmail}</p></div>
              <p className="text-xs text-slate-500">Account details are read-only in this version.</p>
            </div>
          </section>
        )}

      
      </main>

      {showCreateMeeting && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-md rounded-2xl border border-white/10 bg-[#111222] p-6 shadow-2xl">
            <h3 className="text-xl font-bold text-white">
              Create a new meeting
            </h3>

            <p className="mt-2 text-sm text-slate-400">
              Give your meeting a name to get started.
            </p>

            <select value={newMeetingType} onChange={(event) => setNewMeetingType(event.target.value as 'live' | 'upload')} className="mt-4 w-full rounded-xl border border-white/10 bg-[#080914] px-4 py-3 text-white outline-none focus:border-purple-500">
              <option value="live">Live meeting</option>
              <option value="upload">Recorded audio upload</option>
            </select>
            <input
              type="text"
              value={newMeetingTitle}
              onChange={(event) => setNewMeetingTitle(event.target.value)}
              placeholder="Enter meeting title"
              maxLength={150}
              className="mt-5 w-full rounded-xl border border-white/10 bg-[#080914] px-4 py-3 text-white outline-none focus:border-purple-500"
            />

            {createMeetingError && (
              <p className="mt-3 text-sm text-red-400">
                {createMeetingError}
              </p>
            )}

            <div className="mt-6 flex justify-end gap-3">
              <button
                onClick={() => {
                  setShowCreateMeeting(false)
                  setNewMeetingTitle('')
                  setCreateMeetingError('')
                }}
                disabled={creatingMeeting}
                className="rounded-xl border border-white/10 px-4 py-2 text-sm text-slate-300 hover:bg-white/5"
              >
                Cancel
              </button>

              <button
                onClick={() => void handleCreateMeeting(newMeetingType)}
                disabled={creatingMeeting}
                className="rounded-xl bg-purple-600 px-5 py-2 text-sm font-semibold text-white hover:bg-purple-500 disabled:opacity-50"
              >
                {creatingMeeting ? 'Creating...' : 'Create Meeting'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default App
