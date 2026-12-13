from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from app.config import settings
from app.db.storage import init_db
from app.routers.analyze import router as analyze_router
from app.routers.library import router as library_router
from app.services.auth import (
    AUTH_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    is_password_enabled,
    verify_password,
    verify_session_token,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="My Second Brain",
    description="Personal knowledge library for YouTube videos and Meta AI Instagram analyses, powered by Gemini.",
    version="0.5.0",
    lifespan=lifespan,
)

init_db()

app.include_router(analyze_router)
app.include_router(library_router)


class LoginRequest(BaseModel):
    password: str


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and not path.startswith("/api/auth/"):
        if is_password_enabled():
            token = request.cookies.get(AUTH_COOKIE_NAME, "")
            if not verify_session_token(token):
                return JSONResponse(status_code=401, content={"detail": "Authentication required."})
    return await call_next(request)


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request):
    if not verify_password(payload.password):
        return JSONResponse(status_code=401, content={"detail": "Incorrect password."})
    token = create_session_token()
    resp = JSONResponse(content={"authenticated": True})
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse(content={"authenticated": False})
    resp.delete_cookie(key=AUTH_COOKIE_NAME)
    return resp


@app.get("/api/auth/status")
def auth_status(request: Request):
    enabled = is_password_enabled()
    token = request.cookies.get(AUTH_COOKIE_NAME, "")
    return {"password_enabled": enabled, "authenticated": verify_session_token(token)}


@app.get("/health")
def health_check():
    api_key_configured = bool(
        settings.gemini_api_key and settings.gemini_api_key != "your_gemini_api_key_here"
    )
    storage_mode = (
        "supabase_postgres"
        if settings.database_url.strip()
        else ("ephemeral_tmp" if settings.is_vercel else "local_disk")
    )
    return {
        "status": "ok",
        "model": settings.gemini_model,
        "embedding_model": settings.embedding_model,
        "api_key_configured": api_key_configured,
        "storage_mode": storage_mode,
    }


APP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>My Second Brain</title>
  <style>
    :root { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #111827; background: #f9fafb; }
    body { max-width: 960px; margin: 28px auto; padding: 0 20px; line-height: 1.55; }
    header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 22px; }
    h1 { font-size: 1.45rem; margin: 0; }
    nav { display: flex; gap: 8px; }
    nav button { background: #fff; color: #374151; border: 1px solid #d1d5db; padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 0.9rem; }
    nav button.active { background: #111827; color: #fff; border-color: #111827; }
    .card { background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 20px; margin-bottom: 18px; }
    .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    input[type="url"], input[type="text"], textarea { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid #d1d5db; border-radius: 8px; font-size: 0.95rem; font-family: inherit; }
    .row input[type="url"], .row input[type="text"] { flex: 1; min-width: 240px; width: auto; }
    textarea { resize: vertical; line-height: 1.5; }
    button.primary { background: #111827; color: #fff; border: none; padding: 10px 18px; border-radius: 8px; cursor: pointer; font-size: 0.92rem; }
    button.secondary { background: #4b5563; color: #fff; border: none; padding: 9px 14px; border-radius: 8px; cursor: pointer; font-size: 0.9rem; }
    button.danger { background: #dc2626; color: #fff; border: none; padding: 8px 12px; border-radius: 8px; cursor: pointer; font-size: 0.85rem; }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .status { margin-top: 10px; font-size: 0.9rem; color: #374151; }
    .success-box { color: #065f46; background: #ecfdf5; border: 1px solid #a7f3d0; padding: 10px 12px; border-radius: 8px; margin-top: 10px; font-size: 0.9rem; }
    .error { color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; padding: 12px; border-radius: 8px; margin-top: 10px; }
    .section-title { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; color: #6b7280; margin: 16px 0 8px; font-weight: 600; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; }
    .video-card { background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; overflow: hidden; cursor: pointer; transition: border-color 0.15s; display: flex; flex-direction: column; }
    .video-card:hover { border-color: #111827; }
    .video-card img { width: 100%; height: 148px; object-fit: cover; background: #f3f4f6; }
    .ig-placeholder { height: 148px; background: linear-gradient(135deg, #fdf2f8, #eff6ff); display: flex; align-items: center; justify-content: center; color: #4b5563; font-size: 0.88rem; font-weight: 600; }
    .video-card-body { padding: 12px; flex: 1; display: flex; flex-direction: column; gap: 6px; }
    .video-card-title { font-weight: 600; font-size: 0.95rem; line-height: 1.3; }
    .video-card-meta { font-size: 0.8rem; color: #6b7280; }
    .video-card-summary { font-size: 0.84rem; color: #374151; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
    .search-result { display: flex; gap: 14px; padding: 14px; border: 1px solid #e5e7eb; border-radius: 10px; margin-bottom: 12px; background: #fff; align-items: flex-start; }
    .search-result img { width: 160px; height: 92px; object-fit: cover; border-radius: 6px; flex-shrink: 0; background: #f3f4f6; }
    .badge { display: inline-block; background: #f3f4f6; padding: 2px 8px; border-radius: 999px; font-size: 0.78rem; margin: 2px 4px 2px 0; }
    .match-box { background: #eff6ff; border-left: 3px solid #2563eb; padding: 8px 10px; border-radius: 4px; font-size: 0.88rem; margin: 6px 0; }
    .detail-header { display: flex; gap: 18px; align-items: flex-start; flex-wrap: wrap; }
    .detail-thumb { width: 240px; border-radius: 8px; border: 1px solid #e5e7eb; object-fit: cover; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid #e5e7eb; vertical-align: top; }
    th { color: #6b7280; font-weight: 600; }
    pre.raw-text { background: #f9fafb; border: 1px solid #e5e7eb; padding: 12px; border-radius: 8px; white-space: pre-wrap; font-size: 0.85rem; }
    details { margin-top: 12px; font-size: 0.88rem; color: #4b5563; }
    summary { cursor: pointer; font-weight: 500; }
  </style>
</head>
<body>
  <header>
    <h1>My Second Brain</h1>
    <nav>
      <button id="navHome" class="active" onclick="showView('home')">Home</button>
      <button id="navLibrary" onclick="showView('library')">Library</button>
      <button id="lockBtn" style="display:none;" onclick="lockApp()">Lock</button>
    </nav>
  </header>

  <!-- HOME VIEW -->
  <section id="viewHome">
    <div class="card">
      <div class="section-title" style="margin-top:0;">Search Your Memory (Describe What You Need)</div>
      <form id="searchForm">
        <textarea id="searchInput" rows="3" placeholder="Explain your problem statement or describe what you're looking for in detail (e.g., I'm building a compact desk for a small room and I remember saving something about hiding power cables and folding it flat against the wall)..." required></textarea>
        <div class="row" style="margin-top:10px; justify-content:flex-end;">
          <button type="submit" id="searchBtn" class="primary">Find With Gemini</button>
        </div>
      </form>
      <div id="searchStatus" class="status"></div>
      <div id="searchError" class="error" style="display:none;"></div>
      <div id="searchResults" style="margin-top:14px;"></div>
    </div>

    <div class="card">
      <div class="section-title" style="margin-top:0;">Save to Second Brain (YouTube URL or Meta AI Instagram Analysis)</div>
      <form id="saveForm">
        <textarea id="saveContent" rows="4" placeholder="Paste a YouTube URL (https://youtube.com/watch?v=...) OR paste the full Meta AI response for an Instagram Reel..." required></textarea>

        <div id="igUrlFallbackBox" style="display:none; margin-top:10px;">
          <div class="section-title" style="margin-top:0; color:#b91c1c;">Instagram Reel URL Required</div>
          <input type="url" id="igUrlInput" placeholder="https://www.instagram.com/reel/..." />
        </div>

        <div class="row" style="margin-top:10px;">
          <button type="submit" id="saveBtn" class="primary">Analyze & Save</button>
          <button type="button" class="secondary" onclick="clearSaveBox()">Clear</button>
        </div>
      </form>

      <details>
        <summary>Fallback: Upload a local video file</summary>
        <form id="uploadForm" style="margin-top:10px;">
          <div class="row">
            <input type="file" id="videoFile" accept="video/*,.mp4,.mov,.webm,.mkv,.avi,.m4v" required />
            <button type="submit" id="fileBtn" class="secondary">Analyze & Save File</button>
          </div>
        </form>
      </details>

      <div id="saveStatus" class="status"></div>
      <div id="saveSuccess" class="success-box" style="display:none;"></div>
      <div id="saveError" class="error" style="display:none;"></div>
    </div>

    <div>
      <div class="section-title">Recently Saved</div>
      <div id="recentGrid" class="grid"></div>
    </div>
  </section>

  <!-- LIBRARY VIEW -->
  <section id="viewLibrary" style="display:none;">
    <div class="card">
      <div class="row">
        <input type="text" id="libraryFilter" placeholder="Filter saved videos by title, creator, or tag..." />
        <button type="button" class="secondary" onclick="loadLibrary()">Filter</button>
      </div>
    </div>
    <div id="libraryGrid" class="grid"></div>
  </section>

  <!-- VIDEO DETAIL VIEW -->
  <section id="viewDetail" style="display:none;">
    <div style="margin-bottom:12px; display:flex; justify-content:space-between; align-items:center;">
      <button type="button" class="secondary" onclick="showView('library')">← Back to Library</button>
      <button type="button" id="deleteBtn" class="danger">Delete</button>
    </div>
    <div class="card" id="detailContent"></div>
  </section>

  <script>
    let currentDetailId = null;

    function esc(str) {
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function showView(view) {
      document.getElementById("viewHome").style.display = view === "home" ? "block" : "none";
      document.getElementById("viewLibrary").style.display = view === "library" ? "block" : "none";
      document.getElementById("viewDetail").style.display = view === "detail" ? "block" : "none";
      document.getElementById("navHome").classList.toggle("active", view === "home");
      document.getElementById("navLibrary").classList.toggle("active", view === "library");
      if (view === "home") loadRecent();
      if (view === "library") loadLibrary();
    }

    function clearSaveBox() {
      document.getElementById("saveContent").value = "";
      document.getElementById("igUrlInput").value = "";
      document.getElementById("igUrlFallbackBox").style.display = "none";
      document.getElementById("saveStatus").textContent = "";
      document.getElementById("saveSuccess").style.display = "none";
      document.getElementById("saveError").style.display = "none";
    }

    function renderVideoCards(containerId, videos) {
      const el = document.getElementById(containerId);
      if (!videos.length) {
        el.innerHTML = `<p style="color:#6b7280; font-size:0.9rem;">No saved items yet. Paste a YouTube URL or Meta AI analysis above.</p>`;
        return;
      }
      el.innerHTML = videos.map(v => `
        <div class="video-card" onclick="openDetail(${v.id})">
          ${v.thumbnail_url
            ? `<img src="${esc(v.thumbnail_url)}" alt="" />`
            : `<div class="ig-placeholder">${v.platform === "instagram" ? "Instagram Reel" : "Saved Video"}</div>`}
          <div class="video-card-body">
            <div class="video-card-title">${esc(v.title)}</div>
            <div class="video-card-meta"><span class="badge">${esc(v.platform || "youtube")}</span> ${esc(v.channel_name || "Unknown creator")}</div>
            <div class="video-card-summary">${esc(v.short_summary)}</div>
          </div>
        </div>
      `).join("");
    }

    async function loadRecent() {
      const res = await fetch("/api/videos?limit=6");
      const data = await res.json();
      renderVideoCards("recentGrid", data.videos || []);
    }

    async function loadLibrary() {
      const q = document.getElementById("libraryFilter").value.trim();
      const url = q ? `/api/videos?q=${encodeURIComponent(q)}` : "/api/videos";
      const res = await fetch(url);
      const data = await res.json();
      renderVideoCards("libraryGrid", data.videos || []);
    }

    function renderAnalysisBody(d) {
      const obsHtml = (d.visual_observations || []).length
        ? `<table><thead><tr><th>Time</th><th>Observed Fact</th><th>Interpretation</th><th>Cannot Determine</th></tr></thead><tbody>` +
          d.visual_observations.map(o =>
            `<tr><td><strong>${esc(o.timestamp || "—")}</strong></td><td>${esc(o.observed_fact)}</td><td>${esc(o.interpretation || "—")}</td><td>${esc(o.uncertainty_note || "—")}</td></tr>`
          ).join("") + `</tbody></table>`
        : "<p>None recorded.</p>";

      const tsHtml = (d.useful_timestamps || []).length
        ? `<table><thead><tr><th>Time</th><th>Note</th></tr></thead><tbody>` +
          d.useful_timestamps.map(t => `<tr><td><strong>${esc(t.timestamp)}</strong></td><td>${esc(t.description)}</td></tr>`).join("") +
          `</tbody></table>`
        : "<p>No timestamps.</p>";

      return `
        <div class="detail-header">
          ${d.thumbnail_url ? `<img src="${esc(d.thumbnail_url)}" class="detail-thumb" alt="" />` : ""}
          <div style="flex:1;">
            <h2 style="margin:0 0 6px 0;">${esc(d.title)}</h2>
            <div style="color:#4b5563; font-size:0.9rem; margin-bottom:10px;">
              <span class="badge">${esc(d.platform || "youtube")}</span>
              ${d.channel_name ? `Creator: <strong>${esc(d.channel_name)}</strong> &middot; ` : ""}
              ${d.original_url ? `<a href="${esc(d.original_url)}" target="_blank" rel="noopener noreferrer">Open on ${d.platform === "instagram" ? "Instagram" : "YouTube"} ↗</a>` : ""}
            </div>
            <p style="margin:0;">${esc(d.short_summary)}</p>
          </div>
        </div>

        <div class="section-title">Main Ideas</div>
        <ul>${(d.main_ideas || []).map(i => `<li>${esc(i)}</li>`).join("") || "<li>None</li>"}</ul>

        <div class="section-title">Important Concepts</div>
        <div>${(d.important_concepts || []).map(c => `<span class="badge">${esc(c)}</span>`).join("") || "None"}</div>

        <div class="section-title">Visual Description</div>
        <p>${esc(d.visual_description)}</p>

        <div class="section-title">Visual Observations (Facts vs. Interpretations)</div>
        ${obsHtml}

        ${(d.design_or_engineering_insights || []).length ? `
          <div class="section-title">Design & Engineering Insights</div>
          <ul>${d.design_or_engineering_insights.map(i => `<li>${esc(i)}</li>`).join("")}</ul>
        ` : ""}

        <div class="section-title">Useful Timestamps</div>
        ${tsHtml}

        <div class="section-title">Tags</div>
        <div>${(d.searchable_tags || []).map(t => `<span class="badge">#${esc(t)}</span>`).join("") || "None"}</div>

        ${d.raw_imported_text ? `
          <details>
            <summary>Original Pasted Meta AI Text</summary>
            <pre class="raw-text">${esc(d.raw_imported_text)}</pre>
          </details>
        ` : ""}
      `;
    }

    async function openDetail(id) {
      currentDetailId = id;
      const res = await fetch(`/api/videos/${id}`);
      if (!res.ok) return;
      const d = await res.json();
      document.getElementById("detailContent").innerHTML = renderAnalysisBody(d);
      showView("detail");
    }

    document.getElementById("deleteBtn").addEventListener("click", async () => {
      if (!currentDetailId) return;
      await fetch(`/api/videos/${currentDetailId}`, { method: "DELETE" });
      currentDetailId = null;
      showView("library");
    });

    // --- Unified Save (YouTube URL or Meta AI Instagram Text) ---
    document.getElementById("saveForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const content = document.getElementById("saveContent").value;
      const instagram_url = document.getElementById("igUrlInput").value.trim() || null;
      const btn = document.getElementById("saveBtn");
      const statusEl = document.getElementById("saveStatus");
      const okEl = document.getElementById("saveSuccess");
      const errEl = document.getElementById("saveError");

      btn.disabled = true;
      errEl.style.display = "none";
      okEl.style.display = "none";
      statusEl.textContent = "Analyzing with Gemini and saving to your Second Brain...";

      try {
        const res = await fetch("/api/analyze/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content, instagram_url }),
        });
        const data = await res.json();
        if (!res.ok) {
          if (data.missing_url) {
            document.getElementById("igUrlFallbackBox").style.display = "block";
            document.getElementById("igUrlInput").focus();
          }
          throw new Error(data.detail || `Error (${res.status})`);
        }

        statusEl.textContent = "";
        okEl.innerHTML = data.already_saved
          ? `Already in your library: <strong>${esc(data.title)}</strong>. <a href="#" onclick="openDetail(${data.id}); return false;">View Details</a>`
          : `Analyzed & saved <strong>${esc(data.title)}</strong> (${esc(data.platform)})! <a href="#" onclick="openDetail(${data.id}); return false;">View Details</a>`;
        okEl.style.display = "block";
        document.getElementById("saveContent").value = "";
        document.getElementById("igUrlInput").value = "";
        document.getElementById("igUrlFallbackBox").style.display = "none";
        await loadRecent();
      } catch (err) {
        statusEl.textContent = "";
        errEl.textContent = err.message;
        errEl.style.display = "block";
      } finally {
        btn.disabled = false;
      }
    });

    // --- Manual Upload Fallback ---
    document.getElementById("uploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fileInput = document.getElementById("videoFile");
      if (!fileInput.files.length) return;
      const btn = document.getElementById("fileBtn");
      const statusEl = document.getElementById("saveStatus");
      const okEl = document.getElementById("saveSuccess");
      const errEl = document.getElementById("saveError");

      btn.disabled = true;
      errEl.style.display = "none";
      okEl.style.display = "none";
      statusEl.textContent = "Uploading, analyzing with Gemini, and saving...";
      const formData = new FormData();
      formData.append("file", fileInput.files[0]);

      try {
        const res = await fetch("/api/analyze/video", { method: "POST", body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `Error (${res.status})`);
        fileInput.value = "";
        statusEl.textContent = "";
        okEl.innerHTML = `Analyzed & saved <strong>${esc(data.title)}</strong>! <a href="#" onclick="openDetail(${data.id}); return false;">View Details</a>`;
        okEl.style.display = "block";
        await loadRecent();
      } catch (err) {
        statusEl.textContent = "";
        errEl.textContent = err.message;
        errEl.style.display = "block";
      } finally {
        btn.disabled = false;
      }
    });

    // --- Problem-Statement Semantic Search ---
    document.getElementById("searchForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const query = document.getElementById("searchInput").value.trim();
      if (!query) return;
      const btn = document.getElementById("searchBtn");
      const statusEl = document.getElementById("searchStatus");
      const errEl = document.getElementById("searchError");
      const resultsEl = document.getElementById("searchResults");

      btn.disabled = true;
      errEl.style.display = "none";
      resultsEl.innerHTML = "";
      statusEl.textContent = "Gemini is reading your problem statement and searching your library...";

      try {
        const res = await fetch("/api/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query, top_k: 5 }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `Search failed (${res.status})`);

        const matches = data.results || [];
        if (!matches.length) {
          statusEl.textContent = "No matching items found in your saved library.";
          return;
        }
        statusEl.textContent = `Found ${matches.length} relevant ${matches.length === 1 ? "item" : "items"}:`;
        resultsEl.innerHTML = matches.map(m => `
          <div class="search-result">
            ${m.thumbnail_url ? `<img src="${esc(m.thumbnail_url)}" alt="" />` : ""}
            <div style="flex:1;">
              <div style="font-weight:600; font-size:1rem;">
                <a href="#" onclick="openDetail(${m.id}); return false;" style="color:#111827; text-decoration:none;">${esc(m.title)}</a>
              </div>
              <div style="font-size:0.82rem; color:#6b7280; margin-top:2px;">
                <span class="badge">${esc(m.platform || "youtube")}</span>
                ${esc(m.channel_name || "Unknown creator")}
                ${m.relevant_timestamp ? ` &middot; <span class="badge">Timestamp ${esc(m.relevant_timestamp)}</span>` : ""}
              </div>
              <div class="match-box">${esc(m.match_explanation)}</div>
              <div style="font-size:0.85rem;">
                <a href="#" onclick="openDetail(${m.id}); return false;">View Notes</a>
                ${m.original_url ? ` &middot; <a href="${esc(m.original_url)}" target="_blank" rel="noopener noreferrer">Open on ${m.platform === "instagram" ? "Instagram" : "YouTube"} ↗</a>` : ""}
              </div>
            </div>
          </div>
        `).join("");
      } catch (err) {
        statusEl.textContent = "";
        errEl.textContent = err.message;
        errEl.style.display = "block";
      } finally {
        btn.disabled = false;
      }
    });

    async function lockApp() {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.reload();
    }

    async function initApp() {
      const authRes = await fetch("/api/auth/status");
      const authData = await authRes.json();
      if (authData.password_enabled) {
        document.getElementById("lockBtn").style.display = "inline-block";
      }
      loadRecent();
    }

    initApp();
  </script>
</body>
</html>
"""


LOCK_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Unlock — My Second Brain</title>
  <style>
    :root { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #111827; background: #f9fafb; }
    body { display: flex; align-items: center; justify-content: center; min-height: 90vh; margin: 0; padding: 20px; }
    .card { background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 28px; width: 100%; max-width: 360px; box-shadow: 0 4px 16px rgba(0,0,0,0.04); }
    h1 { font-size: 1.3rem; margin: 0 0 6px 0; }
    p { color: #6b7280; font-size: 0.9rem; margin: 0 0 18px 0; }
    input[type="password"] { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid #d1d5db; border-radius: 8px; font-size: 1rem; margin-bottom: 12px; }
    button { width: 100%; background: #111827; color: #fff; border: none; padding: 10px 16px; border-radius: 8px; cursor: pointer; font-size: 0.95rem; }
    button:disabled { opacity: 0.5; }
    .error { color: #b91c1c; font-size: 0.88rem; margin-top: 10px; display: none; }
  </style>
</head>
<body>
  <div class="card">
    <h1>My Second Brain</h1>
    <p>Enter your password to unlock your library.</p>
    <form id="loginForm">
      <input type="password" id="pw" placeholder="Password" autofocus required />
      <button type="submit" id="btn">Unlock</button>
    </form>
    <div id="err" class="error"></div>
  </div>
  <script>
    document.getElementById("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("btn");
      const err = document.getElementById("err");
      const password = document.getElementById("pw").value;
      btn.disabled = true;
      err.style.display = "none";
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Incorrect password.");
        window.location.reload();
      } catch (e2) {
        err.textContent = e2.message;
        err.style.display = "block";
        btn.disabled = false;
      }
    });
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def app_ui(request: Request):
    if is_password_enabled():
        token = request.cookies.get(AUTH_COOKIE_NAME, "")
        if not verify_session_token(token):
            return HTMLResponse(content=LOCK_HTML)
    return HTMLResponse(content=APP_HTML)
