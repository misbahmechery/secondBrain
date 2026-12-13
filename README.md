# My Second Brain — Personal Knowledge Library

A local-first (and Vercel-deployable) personal knowledge library for YouTube videos and Meta AI Instagram Reel analyses, powered by Gemini multimodal understanding and semantic search.

## Prerequisites

- **Python 3.9+** (Python 3.11+ recommended)
- **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/)

## Local Setup (macOS)

1. **Create and activate the Python virtual environment:**
   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Open `backend/.env` and set your `GEMINI_API_KEY`.

4. **Run the server:**
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

5. **Open [http://localhost:8000](http://localhost:8000)** in your browser.

---

## Deploying to Vercel

This repo includes `api/index.py`, `vercel.json`, and root `requirements.txt` for Vercel's Python runtime.

1. Push this repository to GitHub (or use the Vercel CLI: `npm i -g vercel && vercel`).
2. In your Vercel project settings (**Settings → Environment Variables**), add:
   - `GEMINI_API_KEY` = your Gemini API key
   - *(Optional)* `GEMINI_MODEL` = `gemini-3.5-flash-lite`
   - *(Optional)* `EMBEDDING_MODEL` = `gemini-embedding-001`
3. Deploy!

> **Important Vercel Serverless Notes:**
> - **Ephemeral storage:** Vercel serverless functions have a read-only filesystem except `/tmp`, so when `VERCEL=1` is detected, SQLite and notes are stored in `/tmp/second_brain/`. Data in `/tmp` resets when serverless instances recycle or redeploy. For permanent cloud persistence, connect a hosted database (e.g., Postgres/pgvector or Turso) in a future update.
> - **Upload limit:** Vercel enforces a 4.5 MB request body limit on serverless functions, so large local `.mp4` uploads won't fit—YouTube URLs, Meta AI text imports, and semantic search work normally.
