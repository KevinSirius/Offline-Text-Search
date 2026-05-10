// ═══════════════════════════════════════════════════════════════
// Law Outline Search — Electron Frontend
// ═══════════════════════════════════════════════════════════════

const API = window.backendURL;
let allSections = [];

// ── Tab switching ────────────────────────────────────────────────
document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "list") buildList("");
  });
});

// ── Status bar ───────────────────────────────────────────────────
async function checkStatus() {
  try {
    const r = await fetch(`${API}/api/status`);
    const s = await r.json();
    const el = document.getElementById("status");
    if (s.loaded) {
      el.textContent = `${s.sections} sections · ${s.cases} cases · ${s.edges} edges`;
      el.className = "status";
      el.style.color = "#4ecdc4";
    } else {
      el.textContent = "No index loaded";
      el.className = "status muted";
    }
    return s;
  } catch { return null; }
}

// ═══════════════════════════════════════════════════════════════
// SETUP TAB
// ═══════════════════════════════════════════════════════════════

document.getElementById("index-path").value = "~/law_outline_index.json";

document.getElementById("btn-browse-dir").addEventListener("click", async () => {
  const dir = await window.electronAPI.selectDirectory();
  if (dir) document.getElementById("dir-path").value = dir;
});

document.getElementById("btn-browse-save").addEventListener("click", async () => {
  const file = await window.electronAPI.saveFile();
  if (file) document.getElementById("index-path").value = file;
});

document.getElementById("btn-load").addEventListener("click", async () => {
  const path = document.getElementById("index-path").value || "~/law_outline_index.json";
  try {
    const r = await fetch(`${API}/api/load`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
    const d = await r.json();
    if (d.error) { alert(d.error); return; }
    updateStatus(`Loaded: ${d.sections} sections, ${d.cases} cases, ${d.edges} edges`, "#4ecdc4");
    checkStatus();
  } catch (e) { alert("Failed to load: " + e.message); }
});

document.getElementById("btn-index").addEventListener("click", async () => {
  const dirPath = document.getElementById("dir-path").value.trim();
  const apiKey = document.getElementById("api-key").value.trim();
  const indexPath = document.getElementById("index-path").value.trim() || "~/law_outline_index.json";
  if (!dirPath) { alert("Please select an outline directory."); return; }
  if (!apiKey) { alert("Please enter your DeepSeek API key."); return; }

  const btn = document.getElementById("btn-index");
  btn.disabled = true; btn.textContent = "Indexing…";

  try {
    const r = await fetch(`${API}/api/index`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ directory: dirPath, api_key: apiKey, index_path: indexPath }) });
    const d = await r.json();
    if (d.error) { alert(d.error); btn.disabled = false; btn.textContent = "⚡ Index Outline"; return; }

    const poll = setInterval(async () => {
      try {
        const pr = await fetch(`${API}/api/index/progress`);
        const pd = await pr.json();
        document.getElementById("progress-bar").style.width = pd.pct + "%";
        document.getElementById("progress-msg").textContent = pd.msg;
        if (pd.error) {
          document.getElementById("progress-msg").textContent = "Error: " + pd.error;
          document.getElementById("progress-msg").style.color = "#e94560";
          clearInterval(poll); btn.disabled = false; btn.textContent = "⚡ Index Outline";
        }
        if (!pd.indexing) {
          clearInterval(poll); btn.disabled = false; btn.textContent = "⚡ Index Outline";
          if (!pd.error) checkStatus();
        }
      } catch {}
    }, 400);
  } catch (e) {
    alert("Failed to start indexing: " + e.message);
    btn.disabled = false; btn.textContent = "⚡ Index Outline";
  }
});

function updateStatus(msg, color) {
  const s = document.getElementById("status");
  s.textContent = msg;
  s.style.color = color || "";
}

// ═══════════════════════════════════════════════════════════════
// SEARCH TAB — graph with zoom, drag, selection, top-10
// ═══════════════════════════════════════════════════════════════

const searchCanvas = document.getElementById("search-canvas");
const searchCtx = searchCanvas.getContext("2d");
let searchTimeout = null;
let searchNodePositions = {};
let searchKwSections = {};
let searchKwNodes = [];      // keyword list for current graph
let lastSearchResults = [];
let searchZoom = 1.0;
let selectedKw = null;       // highlighted keyword
let panX = 0, panY = 0;     // drag offset
let dragging = false;
let dragStartX = 0, dragStartY = 0;
let dragStartPanX = 0, dragStartPanY = 0;

document.getElementById("search-input").addEventListener("input", () => {
  clearTimeout(searchTimeout);
  searchTimeout = setTimeout(runSearch, 180);
});

function resizeCanvas(canvas) {
  const rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width * window.devicePixelRatio;
  canvas.height = rect.height * window.devicePixelRatio;
  canvas.style.width = rect.width + "px";
  canvas.style.height = rect.height + "px";
  const ctx = canvas.getContext("2d");
  ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
  return { w: rect.width, h: rect.height };
}

window.addEventListener("resize", () => {
  if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
});

// ── Drag / pan ──────────────────────────────────────────────────

searchCanvas.addEventListener("mousedown", (e) => {
  dragging = true;
  dragStartX = e.clientX;
  dragStartY = e.clientY;
  dragStartPanX = panX;
  dragStartPanY = panY;
  searchCanvas.style.cursor = "grabbing";
});

window.addEventListener("mouseup", () => {
  if (dragging) {
    // If barely moved, treat as click (handled separately)
    dragging = false;
    searchCanvas.style.cursor = "default";
  }
});

window.addEventListener("mousemove", (e) => {
  if (!dragging) return;
  const dx = e.clientX - dragStartX;
  const dy = e.clientY - dragStartY;
  if (Math.abs(dx) > 2 || Math.abs(dy) > 2) {
    panX = dragStartPanX + dx;
    panY = dragStartPanY + dy;
    if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
  }
});

// ── Search ──────────────────────────────────────────────────────

async function runSearch() {
  const q = document.getElementById("search-input").value.trim();
  panX = 0; panY = 0; selectedKw = null;
  if (!q) { clearSearchGraph(); return; }

  try {
    const r = await fetch(`${API}/api/search?q=${encodeURIComponent(q)}`);
    const d = await r.json();
    lastSearchResults = d.results;
    // Also fetch all sections for the list tab
    if (!allSections.length) {
      try {
        const gr = await fetch(`${API}/api/graph`);
        const gd = await gr.json();
        // Store section IDs so the list tab can work
      } catch {}
    }
    renderSearchGraph(d.results);
  } catch {}
}

function clearSearchGraph() {
  const { w, h } = resizeCanvas(searchCanvas);
  searchCtx.clearRect(0, 0, w, h);
  document.getElementById("search-placeholder").style.display = "flex";
  document.getElementById("section-list").innerHTML = "";
  document.getElementById("section-content").innerHTML = "";
}

async function renderSearchGraph(results) {
  const { w, h } = resizeCanvas(searchCanvas);
  const ctx = searchCtx;
  ctx.clearRect(0, 0, w, h);

  const allSections = results.filter(r => r.type === "section");

  // Only use strong results for the graph — low-score noise dilutes keywords
  const topScore = results.length ? results[0].score : 0;
  const minScore = topScore * 0.5;
  const strongResults = results.filter(r => r.score >= minScore);
  const sections = strongResults.filter(r => r.type === "section");

  if (!results.length) {
    document.getElementById("search-placeholder").style.display = "flex";
    document.getElementById("search-placeholder").textContent = `No results for "${document.getElementById("search-input").value.trim()}"`;
    return;
  }
  document.getElementById("search-placeholder").style.display = "none";

  // Build keyword map — top 10 keywords only
  const kwSections = {};
  for (const s of sections) {
    for (const kw of (s.keywords || [])) {
      const kl = kw.toLowerCase();
      if (!kwSections[kl]) kwSections[kl] = [];
      kwSections[kl].push(s.id);
    }
  }
  searchKwSections = kwSections;

  const keywords = Object.entries(kwSections)
    .sort((a, b) => b[1].length - a[1].length)
    .slice(0, 10)
    .map(([kw]) => kw);
  searchKwNodes = keywords;

  if (!keywords.length) {
    document.getElementById("search-placeholder").style.display = "flex";
    document.getElementById("search-placeholder").textContent = "No keywords — re-index from Setup";
    showSections(sections);
    return;
  }

  const cx = w / 2 + panX, cy = h / 2 + panY;
  const R = Math.min(keywords.length * 14, Math.min(cx - 40, cy - 40) * 0.4) * searchZoom;

  const positions = {};
  const queryTerms = document.getElementById("search-input").value.trim().toLowerCase().split(/\s+/);

  // Place nodes
  const n = keywords.length;
  for (let i = 0; i < n; i++) {
    const angle = (2 * Math.PI * i / n) - (Math.PI / 2);
    positions[keywords[i]] = {
      x: cx + R * Math.cos(angle),
      y: cy + R * Math.sin(angle),
    };
  }
  searchNodePositions = positions;

  // Edges — only co-occurrences in ≥2 sections keep graph from being a hairball
  const edgeWts = {};
  for (const s of sections) {
    const kws = (s.keywords || []).map(k => k.toLowerCase()).filter(k => keywords.includes(k));
    for (const a of kws) for (const b of kws) {
      if (a < b) { const key = a + "::" + b; edgeWts[key] = (edgeWts[key] || 0) + 1; }
    }
  }
  const strongEdges = Object.entries(edgeWts)
    .filter(([, w]) => w >= 2)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 20);
  const maxW = Math.max(1, ...strongEdges.map(([, w]) => w));
  for (const [key, w] of strongEdges) {
    const [a, b] = key.split("::");
    if (!positions[a] || !positions[b]) continue;
    const alpha = 0.3 + 0.7 * (w / maxW);
    ctx.strokeStyle = `rgba(78, 205, 196, ${alpha})`;
    ctx.lineWidth = Math.max(0.5, 3 * w / maxW);
    ctx.beginPath(); ctx.moveTo(positions[a].x, positions[a].y); ctx.lineTo(positions[b].x, positions[b].y); ctx.stroke();
  }

  // Draw nodes
  for (const kw of keywords) {
    const { x, y } = positions[kw];
    const freq = (kwSections[kw] || []).length;
    const isMatch = queryTerms.some(qt => kw.includes(qt));
    const base = isMatch ? 18 : 10;           // query-matching keywords start larger
    const scale = isMatch ? 6 : 5;            // and grow faster per section
    const r = (base + Math.min(freq * scale, 30)) * searchZoom;
    const isSelected = kw === selectedKw;

    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    if (isSelected) {
      ctx.fillStyle = "#0d47a1";
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 3;
    } else if (isMatch) {
      ctx.fillStyle = "#1565c0";
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 2;
    } else {
      ctx.fillStyle = "#0d3b6e";
      ctx.strokeStyle = "#4ecdc4";
      ctx.lineWidth = 1;
    }
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#e8e8f0";
    ctx.font = `700 ${Math.min(8 + r / 3, 12)}px -apple-system, sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(kw.length > 16 ? kw.slice(0,14)+"…" : kw, x, y);
  }

  // Click handler — select keyword
  searchCanvas.onclick = (e) => {
    const rect = searchCanvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    for (const kw of keywords) {
      const { x, y } = positions[kw];
      const kwFreq = (kwSections[kw] || []).length;
      const kwIsMatch = queryTerms.some(qt => kw.includes(qt));
      const kwBase = kwIsMatch ? 18 : 10;
      const kwScale = kwIsMatch ? 6 : 5;
      const r = (kwBase + Math.min(kwFreq * kwScale, 30)) * searchZoom;
      if ((mx - x) ** 2 + (my - y) ** 2 <= r * r) {
        selectedKw = kw;
        renderSearchGraph(results);
        selectSearchKeyword(kw, allSections);
        return;
      }
    }
    // Clicked empty space — deselect
    selectedKw = null;
    renderSearchGraph(results);
    showSections(allSections);
  };

  // Show ALL results in the right panel, but use only strong ones for graph
  showSections(allSections.length ? allSections : results);
}

function showSections(sections) {
  const list = document.getElementById("section-list");
  list.innerHTML = "";
  for (const s of sections.slice(0, 10)) {
    const el = document.createElement("div");
    el.className = "section-link";
    el.textContent = "#".repeat(s.level || 1) + " " + s.title;
    el.onclick = () => showSectionContent(s, "section-content");
    list.appendChild(el);
  }
  if (sections.length) showSectionContent(sections[0], "section-content");
}

function selectSearchKeyword(kw, allSections) {
  const matches = allSections.filter(s => (s.keywords || []).some(k => k.toLowerCase() === kw));
  const list = document.getElementById("section-list");
  list.innerHTML = "";
  for (const s of matches.slice(0, 10)) {
    const el = document.createElement("div");
    el.className = "section-link";
    el.textContent = "#".repeat(s.level || 1) + " " + s.title;
    el.onclick = () => showSectionContent(s, "section-content", kw);
    list.appendChild(el);
  }
  if (matches.length) showSectionContent(matches[0], "section-content", kw);
}

function showSectionContent(s, targetId, highlight = "") {
  const el = document.getElementById(targetId);
  let html = `<div class="section-detail">`;
  html += `<h3>${"#".repeat(s.level || 1)} ${s.title}</h3>`;
  if (s.rules && s.rules.length) html += `<div class="meta">Rules: ${s.rules.join(" | ")}</div>`;
  if (s.summary) html += `<div class="summary">${s.summary}</div>`;
  if (s.content) {
    let rendered = renderMarkdown(s.content);
    if (highlight) {
      const hl = highlight.toLowerCase();
      const words = hl.split(/\s+/).filter(t => t.length > 1);
      const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

      // 1) Phrase match — the full highlight as a contiguous string
      if (words.length > 1) {
        const phraseRe = new RegExp(`(${esc(hl)})`, "gi");
        if (phraseRe.test(rendered)) {
          phraseRe.lastIndex = 0;
          rendered = rendered.replace(phraseRe, `<mark class="search-hl-phrase">$1</mark>`);
        }
      }

      // 2) Word match — individual words NOT already inside a phrase highlight
      for (const w of words) {
        // Skip words shorter than 2 chars or common stop words
        if (w.length < 2 || /^(the|and|for|its|was|has|not|but|all|can|may|his|her|are|had|our|has)$/i.test(w)) continue;
        // Only highlight outside existing <mark> tags
        const re = new RegExp(`(${esc(w)})(?![^<]*</mark>)`, "gi");
        rendered = rendered.replace(re, `<mark class="search-hl-word">$1</mark>`);
      }
    }
    html += `<div class="content" id="${targetId}-content">${rendered}</div>`;
  }
  html += `</div>`;
  el.innerHTML = html;

  // Scroll to first highlight (prefer phrase match)
  if (highlight) {
    requestAnimationFrame(() => {
      const first = el.querySelector("mark.search-hl-phrase") || el.querySelector("mark.search-hl-word");
      if (first) first.scrollIntoView({ block: "center", behavior: "smooth" });
    });
  }
}

function renderMarkdown(text) {
  return (text || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/^### (.+)$/gm, "<h5>$1</h5>")
    .replace(/^## (.+)$/gm, "<h4>$1</h4>")
    .replace(/^# (.+)$/gm, "<h4>$1</h4>")
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/\*(.+?)\*/g, "<i>$1</i>")
    .replace(/^- (.+)$/gm, "<li>$1</li>")
    .replace(/^(\d+)\. (.+)$/gm, "<li>$2</li>")
    .replace(/(<li>.*<\/li>\n?)+/g, "<ul>$&</ul>")
    .replace(/\n/g, "<br>");
}

// ── Zoom ────────────────────────────────────────────────────────

document.getElementById("search-zoom-in").addEventListener("click", () => {
  searchZoom = Math.min(searchZoom * 1.3, 3.0);
  if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
});
document.getElementById("search-zoom-out").addEventListener("click", () => {
  searchZoom = Math.max(searchZoom / 1.3, 0.3);
  if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
});
document.getElementById("search-zoom-reset").addEventListener("click", () => {
  searchZoom = 1.0; panX = 0; panY = 0;
  if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
});

searchCanvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  searchZoom = e.deltaY < 0 ? Math.min(searchZoom * 1.15, 3.0) : Math.max(searchZoom / 1.15, 0.3);
  if (lastSearchResults.length) renderSearchGraph(lastSearchResults);
}, { passive: false });

// ═══════════════════════════════════════════════════════════════
// LIST TAB — browse all sections, click to see detail
// ═══════════════════════════════════════════════════════════════

let listAllResults = [];

document.getElementById("list-search").addEventListener("input", (e) => {
  buildList(e.target.value.trim().toLowerCase());
});

document.getElementById("list-back").addEventListener("click", () => {
  document.getElementById("list-layout").style.display = "flex";
  document.getElementById("list-detail").style.display = "none";
});

async function buildList(filter) {
  document.getElementById("list-layout").style.display = "flex";
  document.getElementById("list-detail").style.display = "none";

  const container = document.getElementById("list-container");
  container.innerHTML = "";

  try {
    const r = await fetch(`${API}/api/search?q=${encodeURIComponent(filter || "law")}`);
    const d = await r.json();
    const results = d.results || [];

    if (!results.length) {
      container.innerHTML = `<div class="muted" style="padding:40px;text-align:center;">No index loaded. Load or create an index from Setup.</div>`;
      return;
    }

    const filtered = filter
      ? results.filter(r => {
          const title = (r.title || "").toLowerCase();
          const kws = (r.keywords || []).join(" ").toLowerCase();
          const content = (r.content || "").toLowerCase();
          return title.includes(filter) || kws.includes(filter) || content.includes(filter);
        })
      : results;

    listAllResults = filtered;

    for (const r of filtered) {
      const item = document.createElement("div");
      item.className = "list-item";
      let html = `<div class="li-title">${"#".repeat(r.level || 1)} ${r.title}</div>`;
      if (r.summary) html += `<div class="li-summary">${r.summary}</div>`;
      if (r.keywords && r.keywords.length) {
        html += `<div class="li-keywords">${r.keywords.map(k => `<span class="li-kw">${k}</span>`).join("")}</div>`;
      }
      if (r.content) {
        const preview = r.content.slice(0, 200).replace(/\n/g, " ");
        html += `<div class="li-content">${preview}${r.content.length > 200 ? "…" : ""}</div>`;
      }
      html += `<div class="li-meta">score: ${r.score} · ${r.provenance}</div>`;
      item.innerHTML = html;

      item.addEventListener("click", () => showListDetail(r));

      container.appendChild(item);
    }

    if (!filtered.length) {
      container.innerHTML = `<div class="muted" style="padding:40px;text-align:center;">No sections match "${filter}"</div>`;
    }
  } catch {
    container.innerHTML = `<div class="muted" style="padding:40px;text-align:center;">Could not load sections. Make sure the index is loaded.</div>`;
  }
}

function showListDetail(r) {
  document.getElementById("list-layout").style.display = "none";
  document.getElementById("list-detail").style.display = "flex";

  const el = document.getElementById("list-detail-content");
  let html = `<div class="section-detail">`;
  html += `<h3>${"#".repeat(r.level || 1)} ${r.title}</h3>`;
  if (r.summary) html += `<div class="summary">${r.summary}</div>`;
  if (r.rules && r.rules.length) html += `<div class="meta">Rules: ${r.rules.join(" | ")}</div>`;
  if (r.content) {
    html += `<div class="content" style="max-height:none;">${renderMarkdown(r.content)}</div>`;
  }
  html += `</div>`;
  el.innerHTML = html;
}

// ── Resize handle ───────────────────────────────────────────────

(function setupResize() {
  const handle = document.getElementById("search-resize");
  const pane = document.getElementById("search-detail");
  if (!handle || !pane) return;
  let resizing = false, startX = 0, startW = 0;

  handle.addEventListener("mousedown", (e) => {
    resizing = true; startX = e.clientX; startW = pane.offsetWidth;
    handle.classList.add("active");
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    e.preventDefault();
  });

  window.addEventListener("mousemove", (e) => {
    if (!resizing) return;
    const w = Math.min(600, Math.max(220, startW + startX - e.clientX));
    pane.style.width = w + "px";
  });

  window.addEventListener("mouseup", () => {
    if (!resizing) return;
    resizing = false;
    handle.classList.remove("active");
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
  });
})();

// ═══════════════════════════════════════════════════════════════
// INIT
// ═══════════════════════════════════════════════════════════════

(async function init() {
  const status = await checkStatus();
  if (status && !status.loaded) {
    try {
      const r = await fetch(`${API}/api/load`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: "~/law_outline_index.json" }) });
      const d = await r.json();
      if (d.ok) updateStatus(`Loaded: ${d.sections} sections, ${d.cases} cases, ${d.edges} edges`, "#4ecdc4");
    } catch {}
  }
})();
