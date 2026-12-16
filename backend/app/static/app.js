let currentDetailId = null;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function platformIcon(platform) {
  if (platform === "instagram") return "instagram";
  if (platform === "youtube") return "youtube";
  if (platform === "note") return "file-text";
  if (platform === "voice") return "mic";
  return "file-video";
}

function refreshIcons() {
  if (window.lucide) window.lucide.createIcons();
}

function setNavActive(view) {
  const desktopHome = document.getElementById("navHome");
  const desktopPro = document.getElementById("navProactive");
  const desktopLib = document.getElementById("navLibrary");
  const mobHome = document.getElementById("mobHome");
  const mobPro = document.getElementById("mobProactive");
  const mobLib = document.getElementById("mobLibrary");

  const activeDesktop = "bg-white/[0.08] text-white";
  const inactiveDesktop = "text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.04]";
  desktopHome.className = `px-3 py-1.5 min-h-[36px] rounded-xl text-sm font-medium transition-colors ${view === "home" ? activeDesktop : inactiveDesktop}`;
  desktopPro.className = `px-3 py-1.5 min-h-[36px] rounded-xl text-sm font-medium transition-colors ${view === "proactive" ? activeDesktop : inactiveDesktop}`;
  desktopLib.className = `px-3 py-1.5 min-h-[36px] rounded-xl text-sm font-medium transition-colors ${view === "library" || view === "detail" ? activeDesktop : inactiveDesktop}`;

  const activeMob = "text-white";
  const inactiveMob = "text-zinc-500";
  mobHome.className = `flex flex-col items-center justify-center py-1.5 min-h-[44px] rounded-xl text-[11px] font-medium ${view === "home" ? activeMob : inactiveMob}`;
  mobPro.className = `flex flex-col items-center justify-center py-1.5 min-h-[44px] rounded-xl text-[11px] font-medium ${view === "proactive" ? activeMob : inactiveMob}`;
  mobLib.className = `flex flex-col items-center justify-center py-1.5 min-h-[44px] rounded-xl text-[11px] font-medium ${view === "library" || view === "detail" ? activeMob : inactiveMob}`;
}

function showView(view) {
  document.getElementById("viewHome").classList.toggle("hidden", view !== "home");
  document.getElementById("viewProactive").classList.toggle("hidden", view !== "proactive");
  document.getElementById("viewLibrary").classList.toggle("hidden", view !== "library");
  document.getElementById("viewDetail").classList.toggle("hidden", view !== "detail");
  setNavActive(view);
  if (view === "home") loadRecent();
  if (view === "proactive") {
    loadResurface();
    loadDigest();
  }
  if (view === "library") loadLibrary();
  window.scrollTo({ top: 0, behavior: "smooth" });
  refreshIcons();
}

function renderCardSkeletons(containerId, count = 3) {
  const el = document.getElementById(containerId);
  el.innerHTML = Array.from({ length: count })
    .map(
      () => `
    <div class="surface-card overflow-hidden">
      <div class="skeleton h-36 w-full rounded-none"></div>
      <div class="p-4 space-y-2.5">
        <div class="skeleton h-4 w-4/5"></div>
        <div class="skeleton h-3 w-1/2"></div>
        <div class="skeleton h-10 w-full"></div>
      </div>
    </div>`
    )
    .join("");
}

function renderVideoCards(containerId, videos) {
  const el = document.getElementById(containerId);
  if (!videos.length) {
    el.innerHTML = `
      <div class="col-span-full surface-card p-6 text-center text-sm text-zinc-400">
        No saved items yet. Paste a YouTube URL or Meta AI analysis above.
      </div>`;
    return;
  }
  el.innerHTML = videos
    .map(
      (v) => `
    <div onclick="openDetail(${v.id})" class="surface-card surface-card-interactive overflow-hidden cursor-pointer flex flex-col">
      ${
        v.thumbnail_url
          ? `<img src="${esc(v.thumbnail_url)}" alt="" class="w-full h-36 object-cover bg-zinc-900" />`
          : `<div class="h-36 bg-[#0B0B0D] border-b border-white/[0.06] flex items-center justify-center gap-2 text-zinc-500 text-xs font-medium">
               <i data-lucide="${platformIcon(v.platform)}" class="w-4 h-4 text-zinc-400"></i>
               <span>${v.platform === "instagram" ? "Instagram Reel" : "Saved Item"}</span>
             </div>`
      }
      <div class="p-4 flex-1 flex flex-col gap-2">
        <div class="font-medium text-sm text-zinc-100 leading-snug line-clamp-2">${esc(v.title)}</div>
        <div class="flex items-center gap-1.5 text-xs text-zinc-400">
          <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300 border border-white/[0.06]">
            <i data-lucide="${platformIcon(v.platform)}" class="w-3 h-3"></i>
            ${esc(v.platform || "youtube")}
          </span>
          <span class="truncate">${esc(v.channel_name || "Unknown creator")}</span>
        </div>
        <p class="text-xs text-zinc-400 line-clamp-3 leading-relaxed mt-0.5">${esc(v.short_summary)}</p>
      </div>
    </div>`
    )
    .join("");
  refreshIcons();
}

async function loadRecent() {
  renderCardSkeletons("recentGrid", 3);
  const res = await fetch("/api/videos?limit=6");
  const data = await res.json();
  renderVideoCards("recentGrid", data.videos || []);
}

async function loadLibrary() {
  renderCardSkeletons("libraryGrid", 6);
  const q = document.getElementById("libraryFilter").value.trim();
  const url = q ? `/api/videos?q=${encodeURIComponent(q)}` : "/api/videos";
  const res = await fetch(url);
  const data = await res.json();
  renderVideoCards("libraryGrid", data.videos || []);
}

function renderAnalysisBody(d) {
  const obsHtml = (d.visual_observations || []).length
    ? `<div class="sm:hidden space-y-2.5">` +
      d.visual_observations
        .map(
          (o) => `
          <div class="p-3.5 rounded-2xl bg-[#0D0D0F] border border-white/[0.06] space-y-1.5 text-xs">
            ${o.timestamp ? `<div class="font-mono text-zinc-400">${esc(o.timestamp)}</div>` : ""}
            <div class="text-zinc-200">${esc(o.observed_fact)}</div>
            ${o.interpretation ? `<div class="text-zinc-400">${esc(o.interpretation)}</div>` : ""}
            ${o.uncertainty_note ? `<div class="text-zinc-500">${esc(o.uncertainty_note)}</div>` : ""}
          </div>`
        )
        .join("") +
      `</div>
      <div class="hidden sm:block overflow-x-auto"><table class="w-full text-left text-sm border-collapse">
        <thead><tr class="border-b border-white/[0.08] text-zinc-400">
          <th class="py-2 pr-3 font-medium">Time</th>
          <th class="py-2 pr-3 font-medium">Observed Fact</th>
          <th class="py-2 pr-3 font-medium">Interpretation</th>
          <th class="py-2 font-medium">Cannot Determine</th>
        </tr></thead>
        <tbody class="divide-y divide-white/[0.06]">` +
      d.visual_observations
        .map(
          (o) => `
          <tr>
            <td class="py-2.5 pr-3 font-medium text-zinc-200 whitespace-nowrap">${esc(o.timestamp || "—")}</td>
            <td class="py-2.5 pr-3 text-zinc-200">${esc(o.observed_fact)}</td>
            <td class="py-2.5 pr-3 text-zinc-400">${esc(o.interpretation || "—")}</td>
            <td class="py-2.5 text-zinc-500">${esc(o.uncertainty_note || "—")}</td>
          </tr>`
        )
        .join("") +
      `</tbody></table></div>`
    : `<p class="text-sm text-zinc-500">None recorded.</p>`;

  const tsHtml = (d.useful_timestamps || []).length
    ? `<div class="space-y-2">` +
      d.useful_timestamps
        .map(
          (t) => `
        <div class="flex items-start gap-3 text-sm">
          <span class="px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.08] text-zinc-200 text-xs font-mono shrink-0">${esc(t.timestamp)}</span>
          <span class="text-zinc-300">${esc(t.description)}</span>
        </div>`
        )
        .join("") +
      `</div>`
    : `<p class="text-sm text-zinc-500">No timestamps.</p>`;

  return `
    <div class="flex flex-col sm:flex-row gap-5 items-start pb-6 border-b border-white/[0.08]">
      ${d.thumbnail_url ? `<img src="${esc(d.thumbnail_url)}" class="w-full sm:w-60 rounded-xl border border-white/10 object-cover bg-zinc-900" alt="" />` : ""}
      <div class="flex-1 space-y-2.5">
        <div class="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
          <span class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-white/[0.06] text-zinc-200 border border-white/[0.08]">
            <i data-lucide="${platformIcon(d.platform)}" class="w-3.5 h-3.5 text-zinc-300"></i>
            ${esc(d.platform || "youtube")}
          </span>
          ${d.channel_name ? `<span>Creator: <strong class="text-zinc-200 font-medium">${esc(d.channel_name)}</strong></span>` : ""}
          ${
            d.original_url
              ? `<a href="${esc(d.original_url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-zinc-200 hover:text-white font-medium underline underline-offset-4 decoration-white/25">
                   <span>Open on ${d.platform === "instagram" ? "Instagram" : "YouTube"}</span>
                   <i data-lucide="external-link" class="w-3.5 h-3.5"></i>
                 </a>`
              : ""
          }
        </div>
        <h2 class="text-lg sm:text-xl font-semibold text-zinc-100 leading-snug">${esc(d.title)}</h2>
        <p class="text-sm text-zinc-300 leading-relaxed">${esc(d.short_summary)}</p>
      </div>
    </div>

    <div class="space-y-6 pt-6">
      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Main Ideas</h3>
        <ul class="list-disc pl-5 space-y-1.5 text-sm text-zinc-300">
          ${(d.main_ideas || []).map((i) => `<li>${esc(i)}</li>`).join("") || "<li class='text-zinc-500'>None</li>"}
        </ul>
      </div>

      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Important Concepts</h3>
        <div class="flex flex-wrap gap-1.5">
          ${(d.important_concepts || []).map((c) => `<span class="px-2.5 py-1 rounded-lg bg-zinc-800/80 border border-white/[0.06] text-xs text-zinc-300">${esc(c)}</span>`).join("") || "<span class='text-sm text-zinc-500'>None</span>"}
        </div>
      </div>

      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Visual Description</h3>
        <p class="text-sm text-zinc-300 leading-relaxed">${esc(d.visual_description)}</p>
      </div>

      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Visual Observations</h3>
        ${obsHtml}
      </div>

      ${
        (d.design_or_engineering_insights || []).length
          ? `<div>
               <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Design & Engineering Insights</h3>
               <ul class="list-disc pl-5 space-y-1.5 text-sm text-zinc-300">${d.design_or_engineering_insights.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>
             </div>`
          : ""
      }

      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Useful Timestamps</h3>
        ${tsHtml}
      </div>

      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-zinc-400 mb-2">Tags</h3>
        <div class="flex flex-wrap gap-1.5">
          ${(d.searchable_tags || []).map((t) => `<span class="px-2.5 py-0.5 rounded-full bg-white/[0.05] border border-white/[0.08] text-xs text-zinc-400">#${esc(t)}</span>`).join("") || "<span class='text-sm text-zinc-500'>None</span>"}
        </div>
      </div>

      ${
        d.raw_imported_text
          ? `<details class="pt-2">
               <summary class="text-xs text-zinc-400 hover:text-zinc-200 cursor-pointer">Original Pasted Meta AI Text</summary>
               <pre class="mt-2 p-3.5 rounded-lg bg-zinc-950 border border-white/[0.08] text-xs text-zinc-400 whitespace-pre-wrap">${esc(d.raw_imported_text)}</pre>
             </details>`
          : ""
      }
    </div>
  `;
}

async function openDetail(id) {
  currentDetailId = id;
  const res = await fetch(`/api/videos/${id}`);
  if (!res.ok) return;
  const d = await res.json();
  document.getElementById("detailContent").innerHTML = renderAnalysisBody(d);
  const relPanel = document.getElementById("relatedPanel");
  const relList = document.getElementById("relatedList");
  relPanel.classList.add("hidden");
  relList.innerHTML = "";
  showView("detail");

  try {
    const relRes = await fetch(`/api/videos/${id}/related?limit=3`);
    if (relRes.ok) {
      const relData = await relRes.json();
      const items = relData.related || [];
      if (items.length) {
        relList.innerHTML = items
          .map(
            (r) => `
          <div onclick="openDetail(${r.id})" class="p-3.5 rounded-2xl bg-[#0D0D0F] border border-white/[0.08] hover:border-white/20 cursor-pointer transition-colors space-y-1">
            <div class="text-xs text-zinc-500">${esc(r.platform)}</div>
            <div class="text-sm font-medium text-zinc-200 line-clamp-2">${esc(r.title)}</div>
          </div>`
          )
          .join("");
        relPanel.classList.remove("hidden");
      }
    }
  } catch (e) {}
}

document.getElementById("deleteBtn").addEventListener("click", async () => {
  if (!currentDetailId) return;
  await fetch(`/api/videos/${currentDetailId}`, { method: "DELETE" });
  currentDetailId = null;
  showView("library");
});

function clearSaveBox() {
  document.getElementById("saveContent").value = "";
  document.getElementById("igUrlInput").value = "";
  document.getElementById("igUrlFallbackBox").classList.add("hidden");
  document.getElementById("saveStatus").textContent = "";
  document.getElementById("saveSuccess").classList.add("hidden");
  document.getElementById("saveError").classList.add("hidden");
}

document.getElementById("saveForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const content = document.getElementById("saveContent").value;
  const instagram_url = document.getElementById("igUrlInput").value.trim() || null;
  const btn = document.getElementById("saveBtn");
  const statusEl = document.getElementById("saveStatus");
  const okEl = document.getElementById("saveSuccess");
  const errEl = document.getElementById("saveError");

  btn.disabled = true;
  errEl.classList.add("hidden");
  okEl.classList.add("hidden");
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
        document.getElementById("igUrlFallbackBox").classList.remove("hidden");
        document.getElementById("igUrlInput").focus();
      }
      throw new Error(data.detail || `Error (${res.status})`);
    }

    statusEl.textContent = "";
    okEl.innerHTML = data.already_saved
      ? `Already in your library: <strong>${esc(data.title)}</strong>. <a href="#" onclick="openDetail(${data.id}); return false;" class="underline font-medium">View Details</a>`
      : `Analyzed & saved <strong>${esc(data.title)}</strong> (${esc(data.platform)}). <a href="#" onclick="openDetail(${data.id}); return false;" class="underline font-medium">View Details</a>`;
    okEl.classList.remove("hidden");
    document.getElementById("saveContent").value = "";
    document.getElementById("igUrlInput").value = "";
    document.getElementById("igUrlFallbackBox").classList.add("hidden");
    await loadRecent();
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("uploadForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fileInput = document.getElementById("videoFile");
  if (!fileInput.files.length) return;
  const btn = document.getElementById("fileBtn");
  const statusEl = document.getElementById("saveStatus");
  const okEl = document.getElementById("saveSuccess");
  const errEl = document.getElementById("saveError");

  btn.disabled = true;
  errEl.classList.add("hidden");
  okEl.classList.add("hidden");
  statusEl.textContent = "Uploading, analyzing with Gemini, and saving...";
  const formData = new FormData();
  formData.append("file", fileInput.files[0]);

  try {
    const res = await fetch("/api/analyze/video", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Error (${res.status})`);
    fileInput.value = "";
    statusEl.textContent = "";
    okEl.innerHTML = `Analyzed & saved <strong>${esc(data.title)}</strong>. <a href="#" onclick="openDetail(${data.id}); return false;" class="underline font-medium">View Details</a>`;
    okEl.classList.remove("hidden");
    await loadRecent();
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
});

async function executeSearch(query) {
  const btn = document.getElementById("searchBtn");
  const statusEl = document.getElementById("searchStatus");
  const errEl = document.getElementById("searchError");
  const skelEl = document.getElementById("searchSkeleton");
  const resultsEl = document.getElementById("searchResults");

  btn.disabled = true;
  errEl.classList.add("hidden");
  resultsEl.innerHTML = "";
  skelEl.classList.remove("hidden");
  statusEl.textContent = "Searching your saved library with Gemini...";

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
    resultsEl.innerHTML = matches
      .map(
        (m) => `
      <div class="surface-card surface-card-interactive p-4 flex flex-col sm:flex-row gap-4 items-start animate-in">
        ${m.thumbnail_url ? `<img src="${esc(m.thumbnail_url)}" alt="" class="w-full sm:w-40 h-24 object-cover rounded-lg border border-white/10 bg-zinc-900 shrink-0" />` : ""}
        <div class="flex-1 min-w-0 space-y-2">
          <div class="flex items-start justify-between gap-2">
            <a href="#" onclick="openDetail(${m.id}); return false;" class="font-medium text-sm sm:text-base text-zinc-100 hover:text-white transition-colors">${esc(m.title)}</a>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
            <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300">
              <i data-lucide="${platformIcon(m.platform)}" class="w-3 h-3 text-zinc-300"></i>
              ${esc(m.platform || "youtube")}
            </span>
            <span>${esc(m.channel_name || "Unknown creator")}</span>
            ${m.relevant_timestamp ? `<span class="px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.08] text-zinc-200 font-mono">${esc(m.relevant_timestamp)}</span>` : ""}
          </div>
          <div class="text-xs sm:text-sm text-zinc-300 bg-white/[0.03] border-l-2 border-white/30 px-3 py-2 rounded-r-lg">
            ${esc(m.match_explanation)}
          </div>
          <div class="flex items-center gap-3 text-xs pt-0.5">
            <a href="#" onclick="openDetail(${m.id}); return false;" class="text-zinc-300 hover:text-white font-medium">View Notes</a>
            ${
              m.original_url
                ? `<a href="${esc(m.original_url)}" target="_blank" rel="noopener noreferrer" class="text-zinc-300 hover:text-white inline-flex items-center gap-1 underline underline-offset-4 decoration-white/25">
                     <span>Open on ${m.platform === "instagram" ? "Instagram" : "YouTube"}</span>
                     <i data-lucide="external-link" class="w-3 h-3"></i>
                   </a>`
                : ""
            }
          </div>
        </div>
      </div>`
      )
      .join("");
    refreshIcons();
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    skelEl.classList.add("hidden");
    btn.disabled = false;
  }
}

document.getElementById("searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = document.getElementById("searchInput").value.trim();
  if (!query) return;
  await executeSearch(query);
});

// --- Command Bar (Cmd/Ctrl + K) ---
function openCommandBar() {
  document.getElementById("cmdModal").classList.remove("hidden");
  const input = document.getElementById("cmdInput");
  input.value = "";
  document.getElementById("cmdSearchAction").classList.add("hidden");
  setTimeout(() => input.focus(), 20);
  refreshIcons();
}

function closeCommandBar() {
  document.getElementById("cmdModal").classList.add("hidden");
}

function runCmdSearch() {
  const q = document.getElementById("cmdInput").value.trim();
  if (!q) return;
  closeCommandBar();
  showView("home");
  document.getElementById("searchInput").value = q;
  executeSearch(q);
}

function cmdJump(target) {
  closeCommandBar();
  if (target === "save") {
    showView("home");
    setTimeout(() => document.getElementById("saveContent").focus(), 60);
  } else {
    showView(target);
  }
}

document.getElementById("cmdInput").addEventListener("input", (e) => {
  const q = e.target.value.trim();
  const action = document.getElementById("cmdSearchAction");
  if (q) {
    document.getElementById("cmdQueryPreview").textContent = q;
    action.classList.remove("hidden");
  } else {
    action.classList.add("hidden");
  }
});

document.getElementById("cmdInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    runCmdSearch();
  }
});

document.getElementById("cmdModal").addEventListener("click", (e) => {
  if (e.target.id === "cmdModal") closeCommandBar();
});

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    const modal = document.getElementById("cmdModal");
    if (modal.classList.contains("hidden")) openCommandBar();
    else closeCommandBar();
  } else if (e.key === "Escape") {
    closeCommandBar();
  }
});

async function lockApp() {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.reload();
}

// --- Proactive Features ---
async function loadResurface() {
  const el = document.getElementById("resurfaceList");
  el.innerHTML = `<div class="skeleton h-24 w-full"></div>`;
  const res = await fetch("/api/proactive/resurface?limit=3");
  const data = await res.json();
  const cards = data.cards || [];
  if (!cards.length) {
    el.innerHTML = `<p class="text-xs text-zinc-500">Nothing due for resurface right now.</p>`;
    return;
  }
  el.innerHTML = cards
    .map(
      (c) => `
    <div id="resurf-${c.id}" class="p-4 rounded-2xl bg-[#0D0D0F] border border-white/[0.08] space-y-2.5">
      <div class="flex items-center justify-between gap-2 text-xs text-zinc-400">
        <span class="px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300">${esc(c.stage_label)}</span>
        <span class="truncate">${esc(c.platform)}</span>
      </div>
      <a href="#" onclick="openDetail(${c.id}); return false;" class="block font-medium text-sm text-zinc-100 hover:text-white">${esc(c.title)}</a>
      <p class="text-xs sm:text-sm text-zinc-300 leading-relaxed">${esc(c.key_idea)}</p>
      <div class="flex flex-wrap items-center gap-2 pt-1">
        <button type="button" onclick="sendResurfaceFeedback(${c.id}, 'got_it')" class="btn-accent px-3.5 py-1.5 text-xs">Got it</button>
        <button type="button" onclick="sendResurfaceFeedback(${c.id}, 'snooze')" class="btn-ghost px-3.5 py-1.5 text-xs">Snooze</button>
        <button type="button" onclick="sendResurfaceFeedback(${c.id}, 'not_useful')" class="btn-ghost px-3.5 py-1.5 text-xs text-zinc-400">Not useful</button>
      </div>
    </div>`
    )
    .join("");
}

async function sendResurfaceFeedback(id, action) {
  const card = document.getElementById(`resurf-${id}`);
  if (card) card.style.opacity = "0.4";
  await fetch(`/api/proactive/resurface/${id}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  await loadResurface();
}

document.getElementById("projectForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const project = document.getElementById("projectInput").value.trim();
  if (!project) return;
  const btn = document.getElementById("projectBtn");
  const statusEl = document.getElementById("projectStatus");
  const errEl = document.getElementById("projectError");
  const resEl = document.getElementById("projectResult");

  btn.disabled = true;
  errEl.classList.add("hidden");
  resEl.innerHTML = "";
  statusEl.textContent = "Searching your saved ideas...";

  try {
    const res = await fetch("/api/proactive/project", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project, top_k: 5 }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Error (${res.status})`);
    statusEl.textContent = "";
    const itemsHtml = (data.items || [])
      .map(
        (m) => `
      <div class="p-3.5 rounded-2xl bg-[#0D0D0F] border border-white/[0.08] space-y-1.5">
        <a href="#" onclick="openDetail(${m.id}); return false;" class="font-medium text-sm text-zinc-100 hover:text-white">${esc(m.title)}</a>
        <p class="text-xs text-zinc-300">${esc(m.how_it_helps)}</p>
        <div class="flex items-center gap-3 text-xs text-zinc-400">
          ${m.relevant_timestamp ? `<span class="font-mono">${esc(m.relevant_timestamp)}</span>` : ""}
          ${m.original_url ? `<a href="${esc(m.original_url)}" target="_blank" rel="noopener noreferrer" class="underline decoration-white/25 hover:text-white">Source</a>` : ""}
        </div>
      </div>`
      )
      .join("");
    resEl.innerHTML = `<p class="text-sm text-zinc-200 leading-relaxed">${esc(data.brief)}</p>${itemsHtml}`;
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
});

async function loadDigest() {
  const el = document.getElementById("digestBody");
  const res = await fetch("/api/proactive/digest");
  const data = await res.json();
  renderDigest(data.digest);
}

async function generateDigest() {
  const btn = document.getElementById("digestGenBtn");
  const el = document.getElementById("digestBody");
  btn.disabled = true;
  el.innerHTML = `<div class="skeleton h-16 w-full"></div>`;
  try {
    const res = await fetch("/api/proactive/digest/generate", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to generate digest");
    renderDigest(data.digest);
  } catch (err) {
    el.innerHTML = `<p class="text-xs text-red-400">${esc(err.message)}</p>`;
  } finally {
    btn.disabled = false;
  }
}

function renderDigest(d) {
  const el = document.getElementById("digestBody");
  if (!d) {
    el.innerHTML = `<p class="text-xs text-zinc-500">No digest generated yet.</p>`;
    return;
  }
  const conns = (d.connections || []).map((c) => `<li>${esc(c)}</li>`).join("");
  el.innerHTML = `
    <div class="text-xs text-zinc-500 mb-2">${esc(d.week_start)} to ${esc(d.week_end)} &middot; ${d.item_count} saved</div>
    <p class="text-sm text-zinc-200 leading-relaxed mb-3">${esc(d.summary)}</p>
    ${conns ? `<ul class="list-disc pl-5 space-y-1 text-xs sm:text-sm text-zinc-300">${conns}</ul>` : ""}
  `;
}

async function saveAsQuickNote() {
  const text = document.getElementById("saveContent").value.trim();
  if (!text) return;
  const btn = document.getElementById("saveNoteBtn");
  const statusEl = document.getElementById("saveStatus");
  const okEl = document.getElementById("saveSuccess");
  const errEl = document.getElementById("saveError");

  btn.disabled = true;
  errEl.classList.add("hidden");
  okEl.classList.add("hidden");
  statusEl.textContent = "Analyzing and saving note...";
  try {
    const res = await fetch("/api/capture/note", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to save note");
    statusEl.textContent = "";
    okEl.innerHTML = `Saved note <strong>${esc(data.title)}</strong>. <a href="#" onclick="openDetail(${data.id}); return false;" class="underline font-medium">View Details</a>`;
    okEl.classList.remove("hidden");
    document.getElementById("saveContent").value = "";
    await loadRecent();
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
}

let mediaRecorder = null;
let audioChunks = [];

async function toggleVoiceRecord() {
  const label = document.getElementById("voiceBtnLabel");
  const statusEl = document.getElementById("saveStatus");
  const okEl = document.getElementById("saveSuccess");
  const errEl = document.getElementById("saveError");

  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    label.textContent = "Voice";
    return;
  }

  errEl.classList.add("hidden");
  okEl.classList.add("hidden");

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    audioChunks = [];
    mediaRecorder = new MediaRecorder(stream);
    mediaRecorder.ondataavailable = (ev) => {
      if (ev.data.size > 0) audioChunks.push(ev.data);
    };
    mediaRecorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || "audio/webm" });
      statusEl.textContent = "Transcribing & saving voice note...";
      const fd = new FormData();
      fd.append("file", blob, "voice.webm");
      try {
        const res = await fetch("/api/capture/voice", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Voice upload failed");
        statusEl.textContent = "";
        okEl.innerHTML = `Saved voice note <strong>${esc(data.title)}</strong>. <a href="#" onclick="openDetail(${data.id}); return false;" class="underline font-medium">View Details</a>`;
        okEl.classList.remove("hidden");
        await loadRecent();
      } catch (err) {
        statusEl.textContent = "";
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    };
    mediaRecorder.start();
    label.textContent = "Stop";
    statusEl.textContent = "Recording... tap Stop when finished.";
  } catch (err) {
    errEl.textContent = "Microphone access denied or unavailable.";
    errEl.classList.remove("hidden");
  }
}

document.getElementById("chatForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = document.getElementById("chatInput").value.trim();
  if (!question) return;
  const btn = document.getElementById("chatBtn");
  const statusEl = document.getElementById("chatStatus");
  const errEl = document.getElementById("chatError");
  const resEl = document.getElementById("chatResult");

  btn.disabled = true;
  errEl.classList.add("hidden");
  resEl.innerHTML = "";
  statusEl.textContent = "Thinking...";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, top_k: 6 }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Error (${res.status})`);
    statusEl.textContent = "";
    const cits = (data.citations || [])
      .map(
        (c) => `
      <button type="button" onclick="openDetail(${c.id})" class="px-2.5 py-1 rounded-lg bg-[#0D0D0F] border border-white/[0.08] hover:border-white/20 text-xs text-zinc-300 transition-colors">
        ${esc(c.title)}
      </button>`
      )
      .join("");
    resEl.innerHTML = `
      <p class="text-sm text-zinc-200 leading-relaxed whitespace-pre-wrap">${esc(data.answer)}</p>
      ${cits ? `<div class="flex flex-wrap gap-1.5 pt-1">${cits}</div>` : ""}
    `;
  } catch (err) {
    statusEl.textContent = "";
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
});

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

async function togglePushNotifications() {
  const statusEl = document.getElementById("pushStatus");
  const btn = document.getElementById("pushBtn");
  statusEl.classList.remove("hidden");

  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    statusEl.textContent = "On iPhone, open via Safari → Share → Add to Home Screen (iOS 16.4+) to enable push.";
    return;
  }

  btn.disabled = true;
  try {
    const reg = await navigator.serviceWorker.ready;
    const existing = await reg.pushManager.getSubscription();
    if (existing) {
      await fetch("/api/push/unsubscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint: existing.endpoint }),
      });
      await existing.unsubscribe();
      btn.textContent = "Notifications";
      statusEl.textContent = "Notifications disabled.";
      return;
    }

    const vapidRes = await fetch("/api/push/vapid-public-key");
    const vapid = await vapidRes.json();
    if (!vapid.configured || !vapid.public_key) {
      statusEl.textContent = "VAPID keys not configured on server yet.";
      return;
    }

    const perm = await Notification.requestPermission();
    if (perm !== "granted") {
      statusEl.textContent = "Notification permission denied.";
      return;
    }

    const sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(vapid.public_key),
    });
    const subJson = sub.toJSON();
    await fetch("/api/push/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint: subJson.endpoint, keys: subJson.keys }),
    });
    btn.textContent = "Notifications On";
    statusEl.textContent = "Resurface reminders enabled.";
  } catch (err) {
    statusEl.textContent = err.message || "Could not update notifications.";
  } finally {
    btn.disabled = false;
  }
}

async function initApp() {
  setNavActive("home");
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").then(async (reg) => {
      if ("PushManager" in window) {
        const sub = await reg.pushManager.getSubscription();
        if (sub) {
          const btn = document.getElementById("pushBtn");
          if (btn) btn.textContent = "Notifications On";
        }
      }
    }).catch(() => {});
  }

  // Handle PWA Share Target params (?url=...&text=...)
  const params = new URLSearchParams(window.location.search);
  const sharedUrl = params.get("url") || "";
  const sharedText = params.get("text") || "";
  const combinedShare = [sharedUrl, sharedText].filter(Boolean).join("\n").trim();
  if (combinedShare) {
    document.getElementById("saveContent").value = combinedShare;
  }

  const authRes = await fetch("/api/auth/status");
  const authData = await authRes.json();
  if (authData.password_enabled) {
    document.getElementById("lockBtn").classList.remove("hidden");
  }
  loadRecent();
  refreshIcons();
}

initApp();
