/* SignalLens Frontend Controller (Vanilla ES6, zero build dependency) */

const STORAGE_KEY = "signallens-color-scheme";

const VERDICT_ICONS = {
  Authentic: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M20 6 9 17l-5-5"/></svg>`,
  Manipulated: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M12 9v4M12 17h.01"/><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/></svg>`,
  Synthetic: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 9h6v6H9z"/></svg>`,
  Unverifiable: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 5 0c0 1.5-2.5 2-2.5 4M12 17h.01"/></svg>`,
};

const els = {
  metaColorScheme: document.querySelector('meta[name="color-scheme"]'),
  themeToggle: document.getElementById("theme-toggle"),
  themeToggleLabel: document.getElementById("theme-toggle-label"),
  healthPill: document.getElementById("health-pill"),
  healthText: document.getElementById("health-text"),
  sampleButtons: document.getElementById("sample-buttons"),
  statusAnnouncer: document.getElementById("status-announcer"),
  form: document.getElementById("analyze-form"),
  formError: document.getElementById("form-error"),
  fileInput: document.getElementById("media-file"),
  dropzone: document.getElementById("dropzone"),
  previewBox: document.getElementById("preview-box"),
  previewImg: document.getElementById("preview-img"),
  previewName: document.getElementById("preview-name"),
  clearFileBtn: document.getElementById("clear-file-btn"),
  claimInput: document.getElementById("claim-text"),
  bypassCache: document.getElementById("bypass-cache"),
  analyzeBtn: document.getElementById("analyze-btn"),
  resetFormBtn: document.getElementById("reset-form-btn"),
  resultHeading: document.getElementById("result-heading"),
  cacheBadge: document.getElementById("cache-badge"),
  emptyResult: document.getElementById("empty-result"),
  resultContent: document.getElementById("result-content"),
  verdictBanner: document.getElementById("verdict-banner"),
  verdictIcon: document.getElementById("verdict-icon"),
  verdictValue: document.getElementById("verdict-value"),
  latencyChip: document.getElementById("latency-chip"),
  hashChip: document.getElementById("hash-chip"),
  verdictSummary: document.getElementById("verdict-summary"),
  confidenceValue: document.getElementById("confidence-value"),
  confidenceMeter: document.getElementById("confidence-meter"),
  uncertaintyValue: document.getElementById("uncertainty-value"),
  uncertaintyMeter: document.getElementById("uncertainty-meter"),
  stageTraceList: document.getElementById("stage-trace-list"),
  topSignalsList: document.getElementById("top-signals-list"),
  graphMetricsSummary: document.getElementById("graph-metrics-summary"),
  graphConflictsBox: document.getElementById("graph-conflicts-box"),
  verdictFilter: document.getElementById("verdict-filter"),
  refreshHistoryBtn: document.getElementById("refresh-history-btn"),
  historyTbody: document.getElementById("history-tbody"),
  openClaimsBtn: document.getElementById("open-claims-btn"),
  closeClaimsBtn: document.getElementById("close-claims-btn"),
  claimsDialog: document.getElementById("claims-dialog"),
  dsaStatsGrid: document.getElementById("dsa-stats-grid"),
  referenceClaimsList: document.getElementById("reference-claims-list"),
};

let currentPresetFile = null;
let previewObjectUrl = null;

function announce(text) {
  els.statusAnnouncer.textContent = text;
}

/* ---------- Theme management (two-state override aligned with OS preference) ---------- */
function getSystemScheme() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function getResolvedScheme() {
  const current = els.metaColorScheme.content;
  if (current === "light" || current === "dark") return current;
  return getSystemScheme();
}

function syncThemeLabel() {
  const resolved = getResolvedScheme();
  const next = resolved === "dark" ? "light" : "dark";
  els.themeToggle.setAttribute("aria-label", `Switch to ${next} theme`);
  els.themeToggleLabel.textContent = resolved === "dark" ? "Dark" : "Light";
}

els.themeToggle.addEventListener("click", () => {
  const target = getResolvedScheme() === "dark" ? "light" : "dark";
  const sys = getSystemScheme();
  try {
    if (target === sys) {
      localStorage.removeItem(STORAGE_KEY);
      els.metaColorScheme.content = "light dark";
    } else {
      localStorage.setItem(STORAGE_KEY, target);
      els.metaColorScheme.content = target;
    }
  } catch (_) {
    els.metaColorScheme.content = target;
  }
  syncThemeLabel();
});

window.addEventListener("storage", (e) => {
  if (e.key === STORAGE_KEY) {
    els.metaColorScheme.content = e.newValue === "light" || e.newValue === "dark" ? e.newValue : "light dark";
    syncThemeLabel();
  }
});

/* ---------- File preview helpers ---------- */
function clearSelectedFile() {
  els.fileInput.value = "";
  currentPresetFile = null;
  if (previewObjectUrl) {
    URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = null;
  }
  els.previewBox.hidden = true;
  els.previewImg.removeAttribute("src");
  els.previewName.textContent = "";
}

function showPreviewFile(file) {
  if (!file) {
    clearSelectedFile();
    return;
  }
  if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
  previewObjectUrl = URL.createObjectURL(file);
  els.previewImg.src = previewObjectUrl;
  els.previewName.textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
  els.previewBox.hidden = false;
}

els.fileInput.addEventListener("change", () => {
  currentPresetFile = null;
  clearError();
  const file = els.fileInput.files?.[0];
  if (file) showPreviewFile(file);
  else clearSelectedFile();
});

els.clearFileBtn.addEventListener("click", clearSelectedFile);

els.dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  els.dropzone.classList.add("is-dragover");
});

els.dropzone.addEventListener("dragleave", () => {
  els.dropzone.classList.remove("is-dragover");
});

els.dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  els.dropzone.classList.remove("is-dragover");
  const dropped = e.dataTransfer?.files?.[0];
  if (dropped) {
    const dt = new DataTransfer();
    dt.items.add(dropped);
    els.fileInput.files = dt.files;
    currentPresetFile = null;
    showPreviewFile(dropped);
    clearError();
  }
});

/* ---------- Validation & error helpers ---------- */
function showError(msg) {
  els.formError.textContent = msg;
  els.formError.hidden = false;
}

function clearError() {
  els.formError.textContent = "";
  els.formError.hidden = true;
}

els.claimInput.addEventListener("input", clearError);

/* ---------- API Calls ---------- */
async function refreshHealth() {
  try {
    const res = await fetch("/health");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    els.healthPill.classList.remove("is-offline");
    els.healthPill.classList.add("is-online");
    const hitPct = Math.round((data.cache_stats?.hit_rate || 0) * 100);
    els.healthText.textContent = `API Online · ${data.text_backend} · Cache ${hitPct}% hit`;
  } catch (err) {
    els.healthPill.classList.remove("is-online");
    els.healthPill.classList.add("is-offline");
    els.healthText.textContent = "API Unreachable";
  }
}

async function loadSamplePresets() {
  try {
    const res = await fetch("/samples");
    if (!res.ok) return;
    const data = await res.json();
    els.sampleButtons.textContent = "";
    for (const sample of data.items || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-small btn-secondary";
      btn.textContent = `${sample.expected_verdict} (${sample.sample_id})`;
      btn.addEventListener("click", () => applySamplePreset(sample));
      els.sampleButtons.appendChild(btn);
    }
  } catch (_) {
    /* Non-critical */
  }
}

async function applySamplePreset(sample) {
  clearError();
  els.claimInput.value = sample.claim_text || "";
  clearSelectedFile();
  if (sample.has_image) {
    try {
      const imgRes = await fetch(`/samples/${encodeURIComponent(sample.sample_id)}/image`);
      if (imgRes.ok) {
        const blob = await imgRes.blob();
        const file = new File([blob], sample.filename, { type: blob.type || "image/png" });
        currentPresetFile = file;
        showPreviewFile(file);
      }
    } catch (_) {
      /* Ignore */
    }
  }
  announce(`Loaded sample preset ${sample.sample_id} (${sample.expected_verdict}).`);
}

function renderResult(data) {
  els.emptyResult.hidden = true;
  els.resultContent.hidden = false;

  els.verdictBanner.dataset.verdict = data.verdict;
  els.verdictIcon.innerHTML = VERDICT_ICONS[data.verdict] || VERDICT_ICONS.Unverifiable;
  els.verdictValue.textContent = data.verdict;
  els.latencyChip.textContent = `${Number(data.processing_ms).toFixed(2)} ms`;
  els.hashChip.textContent = `sha256: ${String(data.sha256_hash || "").slice(0, 14)}…`;
  els.verdictSummary.textContent = data.summary || "";

  els.cacheBadge.hidden = false;
  els.cacheBadge.textContent = data.cache_hit
    ? "SHA-256 Cache Hit (Deduplicated)"
    : "Fresh Queue Pipeline Run";

  const confPct = Math.round((Number(data.confidence) || 0) * 100);
  const uncertPct = Math.round((Number(data.uncertainty) || 0) * 100);
  els.confidenceValue.textContent = `${confPct}%`;
  els.confidenceMeter.value = confPct;
  els.uncertaintyValue.textContent = `${uncertPct}%`;
  els.uncertaintyMeter.value = uncertPct;

  // Render deque stage trace
  els.stageTraceList.textContent = "";
  for (const st of data.stage_trace || []) {
    const li = document.createElement("li");
    li.className = "stage-item";

    const head = document.createElement("div");
    head.className = "stage-title";
    const nameSpan = document.createElement("span");
    nameSpan.textContent = `${st.queue_position || ""}. ${st.stage}`;
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = `${st.status} · ${Number(st.duration_ms).toFixed(1)}ms`;
    head.append(nameSpan, pill);

    const detail = document.createElement("div");
    detail.className = "stage-detail";
    detail.textContent = `${st.signal_count} signal(s)${st.detail ? " — " + st.detail : ""}`;

    li.append(head, detail);
    els.stageTraceList.appendChild(li);
  }

  // Render Max-Heap ranked top signals
  els.topSignalsList.textContent = "";
  for (const sig of data.top_signals || []) {
    const li = document.createElement("li");
    li.className = "signal-item";

    const top = document.createElement("div");
    top.className = "signal-top";
    const title = document.createElement("strong");
    title.textContent = `#${sig.rank_order} ${sig.label}`;

    const badges = document.createElement("div");
    badges.className = "signal-badges";
    for (const txt of [
      sig.modality,
      `polarity: ${sig.polarity}`,
      `contrib: ${Number(sig.contribution).toFixed(3)}`,
    ]) {
      const span = document.createElement("span");
      span.className = "pill";
      span.textContent = txt;
      badges.appendChild(span);
    }
    top.append(title, badges);

    const p = document.createElement("p");
    p.className = "signal-detail";
    p.textContent = sig.detail;

    li.append(top, p);
    els.topSignalsList.appendChild(li);
  }

  // Render Graph Conflict Summary
  const g = data.graph_summary || {};
  els.graphMetricsSummary.textContent =
    `${g.node_count || 0} nodes · ${g.edge_count || 0} edges · ` +
    `${g.support_count || 0} support · ${g.conflict_count || 0} conflict(s) ` +
    `(ratio ${Number(g.conflict_ratio || 0).toFixed(2)})`;

  els.graphConflictsBox.textContent = "";
  const conflicts = g.conflicts || [];
  if (conflicts.length === 0) {
    const div = document.createElement("div");
    div.className = "conflict-clean";
    div.textContent = "No cross-modality contradictions detected in SignalGraph.";
    els.graphConflictsBox.appendChild(div);
  } else {
    for (const c of conflicts) {
      const div = document.createElement("div");
      div.className = "conflict-row";
      div.textContent =
        `Conflict (${Number(c.weight || 0).toFixed(2)}): ` +
        `${c.source} [${c.source_polarity}] <-> ${c.target} [${c.target_polarity}] — ${c.rationale}`;
      els.graphConflictsBox.appendChild(div);
    }
  }
}

async function loadHistory() {
  const verdict = els.verdictFilter.value;
  const params = new URLSearchParams({ limit: "30" });
  if (verdict) params.set("verdict", verdict);

  try {
    const res = await fetch(`/history?${params.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const items = data.items || [];

    els.historyTbody.textContent = "";
    if (items.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.textContent = "No submissions match the selected filter.";
      tr.appendChild(td);
      els.historyTbody.appendChild(tr);
      return;
    }

    for (const item of items) {
      const tr = document.createElement("tr");

      const th = document.createElement("th");
      th.scope = "row";
      th.textContent = item.filename || item.submission_uid;

      const tdVerdict = document.createElement("td");
      tdVerdict.textContent = item.verdict;

      const tdConf = document.createElement("td");
      tdConf.textContent = `${Math.round(Number(item.confidence) * 100)}%`;

      const tdUncert = document.createElement("td");
      tdUncert.textContent = `${Math.round(Number(item.uncertainty) * 100)}%`;

      const tdTop = document.createElement("td");
      const topSig = item.top_signals?.[0];
      tdTop.textContent = topSig ? topSig.label : "—";

      const tdHash = document.createElement("td");
      tdHash.className = "mono";
      tdHash.textContent = `${String(item.sha256_hash || "").slice(0, 12)}…`;

      const tdAction = document.createElement("td");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-small btn-secondary";
      btn.textContent = "Inspect";
      btn.setAttribute("aria-label", `Inspect submission ${item.filename || item.submission_uid}`);
      btn.addEventListener("click", () => inspectSubmission(item.submission_uid));
      tdAction.appendChild(btn);

      tr.append(th, tdVerdict, tdConf, tdUncert, tdTop, tdHash, tdAction);
      els.historyTbody.appendChild(tr);
    }
  } catch (err) {
    els.historyTbody.textContent = "";
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 7;
    td.textContent = `Could not load history: ${err.message}`;
    tr.appendChild(td);
    els.historyTbody.appendChild(tr);
  }
}

async function inspectSubmission(uid) {
  try {
    const res = await fetch(`/history/${encodeURIComponent(uid)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderResult(data);
    els.resultHeading.focus();
    announce(`Loaded submission ${uid} with verdict ${data.verdict}.`);
  } catch (err) {
    showError(`Failed to inspect submission: ${err.message}`);
  }
}

els.form.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearError();

  const file = els.fileInput.files?.[0] || currentPresetFile;
  const claim = els.claimInput.value.trim();

  if (!file && !claim) {
    showError("Please upload an image file, enter a text claim, or load a sample preset.");
    els.claimInput.focus();
    return;
  }

  const formData = new FormData();
  if (file) formData.append("file", file, file.name);
  formData.append("claim_text", claim);
  formData.append("bypass_cache", els.bypassCache.checked ? "true" : "false");

  els.analyzeBtn.disabled = true;
  els.analyzeBtn.textContent = "Analyzing…";

  try {
    const res = await fetch("/analyze", { method: "POST", body: formData });
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.detail || `Server returned HTTP ${res.status}`);
    }
    renderResult(payload);
    announce(
      `Analysis complete: ${payload.verdict}, confidence ${Math.round(payload.confidence * 100)}%, ` +
      `uncertainty ${Math.round(payload.uncertainty * 100)}%.`
    );
    await Promise.all([loadHistory(), refreshHealth()]);
  } catch (err) {
    showError(`Analysis failed: ${err.message}`);
  } finally {
    els.analyzeBtn.disabled = false;
    els.analyzeBtn.textContent = "Analyze Content";
  }
});

els.resetFormBtn.addEventListener("click", () => {
  clearSelectedFile();
  els.claimInput.value = "";
  els.bypassCache.checked = false;
  clearError();
});

els.verdictFilter.addEventListener("change", loadHistory);
els.refreshHistoryBtn.addEventListener("click", loadHistory);

/* ---------- Reference Claims & DSA Telemetry Dialog ---------- */
els.openClaimsBtn.addEventListener("click", async () => {
  els.claimsDialog.showModal();
  try {
    const [statsRes, claimsRes] = await Promise.all([fetch("/stats"), fetch("/claims")]);
    if (statsRes.ok) {
      const st = await statsRes.json();
      const cache = st.cache || {};
      const db = st.db || {};
      els.dsaStatsGrid.textContent = "";
      const cards = [
        ["HashCache Size", `${cache.size ?? 0} / ${cache.capacity ?? 0}`],
        ["Hash Buckets", `${cache.non_empty_buckets ?? 0} / ${cache.bucket_count ?? 0}`],
        ["Cache Hit Rate", `${Math.round((cache.hit_rate ?? 0) * 100)}% (${cache.hits ?? 0}H / ${cache.misses ?? 0}M)`],
        ["Text Backend", st.text_backend || "numpy-tfidf"],
        ["SQLite Submissions", `${db.submissions ?? 0}`],
        ["SQLite Signals", `${db.signals ?? 0}`],
      ];
      for (const [k, v] of cards) {
        const box = document.createElement("div");
        box.className = "stat-box";
        const lbl = document.createElement("span");
        lbl.className = "stat-label";
        lbl.textContent = k;
        const val = document.createElement("strong");
        val.textContent = v;
        box.append(lbl, val);
        els.dsaStatsGrid.appendChild(box);
      }
    }
    if (claimsRes.ok) {
      const cl = await claimsRes.json();
      els.referenceClaimsList.textContent = "";
      for (const item of cl.items || []) {
        const li = document.createElement("li");
        const head = document.createElement("strong");
        head.textContent = `[${item.stance}] ${item.claim_uid} (${item.source})`;
        const p = document.createElement("div");
        p.textContent = item.claim_text;
        li.append(head, p);
        els.referenceClaimsList.appendChild(li);
      }
    }
  } catch (err) {
    els.dsaStatsGrid.textContent = `Could not fetch stats: ${err.message}`;
  }
});

els.closeClaimsBtn.addEventListener("click", () => {
  els.claimsDialog.close();
});

/* ---------- Bootstrap ---------- */
syncThemeLabel();
refreshHealth();
loadSamplePresets();
loadHistory();
