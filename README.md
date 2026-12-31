# MeetMind AI 🎙️

### AI-Powered Meeting Assistant for Telugu-English Conversations

MeetMind AI is an AI-powered meeting assistant designed to help users capture, transcribe, understand, and organize meetings conducted in Telugu, English, and Telugu-English mixed conversations (Tenglish).

It converts meeting audio into readable Roman-script Tenglish and English transcripts, generates meeting summaries, identifies decisions and action items, and allows users to revisit their meeting recordings and insights.

> **Project status:** Full-stack prototype. This repository contains the source code. No public live demo is provided.

---

## ✨ Features

### 🎤 Meeting Recording
- Record live meetings through the application.
- Upload previously recorded audio.
- Store meeting recordings securely.
- Reopen saved meetings and play their recordings.

### 📝 AI Transcription
- Generate Telugu-English mixed speech transcripts in Roman script (Tenglish).
- Generate English translations of meeting conversations.
- Process uploaded meeting recordings using Sarvam AI.
- Support speaker-aware transcription.

### 🧠 AI Meeting Insights
- Generate concise meeting summaries.
- Extract important decisions.
- Identify action items and tasks.
- Organize meeting information for easier review.

### 📊 Meeting Management
- View meeting history from the dashboard.
- Open individual meeting details.
- Track meeting duration and dashboard statistics.
- Search transcripts in both Tenglish and English.
- Navigate between matching transcript results.
- Rename speakers.
- Mark meetings as favourites.
- Export meeting information as PDF.
- Delete meetings.

### 🔐 Authentication and Data Protection
- Supabase authentication.
- User-specific meeting access.
- Row Level Security (RLS) for database access.
- Private Supabase Storage bucket for meeting recordings.
- Authenticated backend API requests.

---

## 🏗️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, TypeScript |
| Styling | Tailwind CSS |
| Icons | Lucide React |
| Build Tool | Vite |
| Backend | Python, FastAPI |
| Database | Supabase PostgreSQL |
| Authentication | Supabase Auth |
| File Storage | Supabase Storage |
| Speech-to-Text | Sarvam AI |
| Translation | Sarvam AI |
| AI Meeting Insights | Sarvam AI |
| API Communication | REST API |

---

## 🏛️ Architecture

```text
                 ┌──────────────────────┐
                 │       User           │
                 └──────────┬───────────┘
                            │
                            ▼
                 ┌──────────────────────┐
                 │   React Frontend     │
                 │   TypeScript + Vite  │
                 └──────────┬───────────┘
                            │
                 ┌──────────┴───────────┐
                 │                      │
                 ▼                      ▼
       ┌─────────────────┐    ┌─────────────────┐
       │  Supabase Auth  │    │   FastAPI       │
       │                 │    │   Backend       │
       └─────────────────┘    └────────┬────────┘
                                       │
                          ┌────────────┴────────────┐
                          │                         │
                          ▼                         ▼
                 ┌─────────────────┐      ┌─────────────────┐
                 │ Supabase        │      │ Sarvam AI       │
                 │ Database &      │      │ Transcription,  │
                 │ Storage         │      │ Translation &   │
                 │                 │      │ Insights        │
                 └─────────────────┘      └─────────────────┘
```

---

## 📁 Project Structure

```text
MeetMind-AI/
│
├── backend/
│   └── main.py
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── lib/
│   │       └── supabase.ts
│   ├── package.json
│   └── vite.config.ts
│
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

*The structure above highlights the main application files. Additional source files and folders may be present.*

---

## ⚙️ Getting Started

To run MeetMind AI locally, you need:

- Python 3.12 or a compatible Python version.
- Node.js and npm.
- A Supabase project.
- Your own Sarvam AI API key.
- Git.

### 1. Clone the repository

```bash
git clone https://github.com/gayathrimahadevoju-git/MeetMind-AI.git

cd MeetMind-AI
```

### 2. Set up the Python backend

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install the Python dependencies:

```bash
pip install -r requirements.txt
```

### 3. Configure backend environment variables

Create a `.env` file in the project root.

Add your own credentials:

```env
SUPABASE_URL=YOUR_SUPABASE_PROJECT_URL
SUPABASE_KEY=YOUR_SUPABASE_ANON_KEY
SARVAM_API_KEY=YOUR_SARVAM_API_KEY
```

Never commit your actual `.env` file or API keys to GitHub.

### 4. Configure the frontend

Navigate to the frontend directory:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Create a `.env.local` file inside the `frontend` directory:

```env
VITE_SUPABASE_URL=YOUR_SUPABASE_PROJECT_URL
VITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
VITE_API_URL=http://127.0.0.1:8000
```

Use credentials from your own Supabase project.

### 5. Configure Supabase

Create and configure your own Supabase project.

The application requires:

- Supabase Authentication.
- PostgreSQL tables for meetings, recordings, participants, transcripts, speaker segments and action items.
- Appropriate Row Level Security policies.
- A private Storage bucket named `meeting-recordings`.
- Policies that restrict users to their own data and recordings.

**Important:** The database schema, RLS policies and storage configuration must be set up in your Supabase project. Do not reuse another project's credentials or disable security policies to make the application work.

### 6. Run the backend

From the project root:

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

Backend API:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

### 7. Run the frontend

Open a second terminal:

```bash
cd frontend
npm run dev
```

Open the local application:

```text
http://localhost:5173
```

---

## 🔑 API and Configuration Notes

MeetMind AI uses Sarvam AI for speech processing and meeting insights.

Users running this project must provide their own:

- Sarvam AI API key.
- Supabase project URL.
- Supabase credentials.

Some AI operations consume API credits. Transcription, translation and meeting insight generation may involve billable API requests.

**Do not expose your API keys in frontend code, public repositories, screenshots, or shared configuration files.**

---

## 🧪 Testing and Validation

The prototype has undergone manual functional testing for:

- User authentication.
- Dashboard statistics.
- Meeting creation and management.
- Live recording and transcription.
- Tenglish and English transcript display.
- Meeting summaries and action items.
- Transcript search.
- Speaker renaming.
- Favourite meeting persistence.
- Recording playback.
- PDF export.
- Meeting deletion.
- Basic cross-account data isolation checks.

These are manual functional checks, not a comprehensive security audit or production-readiness certification.

---

## 🚧 Future Improvements

- Improved speaker diarization and speaker identification.
- More language and dialect support.
- Enhanced transcription accuracy.
- Better meeting analytics.
- Improved performance for longer recordings.
- Expanded automated testing.
- Additional deployment and operational safeguards.

---

## 👩‍💻 Author

**Gayathri Mahadevoju**

Computer Engineering Graduate | AI & Software Development

GitHub: [@gayathrimahadevoju-git](https://github.com/gayathrimahadevoju-git)

---

## 📄 License

This project is available for educational and development purposes. Add an explicit open-source license before granting others permission to reuse, modify or distribute the code.

---

<p align="center">
  **MeetMind AI — Making Telugu-English Meetings Easier to Understand.**
</p>
