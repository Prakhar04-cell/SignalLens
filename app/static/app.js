/* SignalLens Frontend Controller (Vanilla ES6, zero build dependency) */

const STORAGE_KEY = "signallens-color-scheme";

const VERDICT_ICONS = {
  Authentic: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M20 6 9 17l-5-5"/></svg>`,
  Manipulated: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M12 9v4M12 17h.01"/><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/></svg>`,
  Synthetic: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 9h6v6H9z"/></svg>`,
  Unverifiable: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 5 0c0 1.5-2.5 2-2.5 4M12 17h.01"/></svg>`,
};

const OVERLAY_CAPTIONS = {
  original_data_url: "Resized input frame submitted to the vision + OpenCV forensics stage.",
  ela_heatmap_data_url: "JPEG Error Level Analysis (Q=90) residual heatmap. Localized bright spots indicate mismatched recompression history (splicing/editing).",
  canny_edges_data_url: "OpenCV Laplacian/Canny edge variance overlay. Dense clustered edges or rigid lattices highlight pasted boundaries or synthetic artifacts.",
  fft_spectrum_data_url: "2D FFT centered log-magnitude spectrum. Bright off-axis peaks indicate periodic generative upsampling or grid artifacts.",
  anomaly_overlay_data_url: "Composite anomaly blend combining amplified ELA residuals and high-pass Laplacian energy overlaid onto the original frame.",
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
  sourceBadge: document.getElementById("source-badge"),
  cacheBadge: document.getElementById("cache-badge"),
  emptyResult: document.getElementById("empty-result"),
  resultContent: document.getElementById("result-content"),
  verdictBanner: document.getElementById("verdict-banner"),
  verdictIcon: document.getElementById("verdict-icon"),
  verdictValue: document.getElementById("verdict-value"),
  latencyChip: document.getElementById("latency-chip"),
  hashChip: document.getElementById("hash-chip"),
  downloadPdfBtn: document.getElementById("download-pdf-btn"),
  openDsaReportBtn: document.getElementById("open-dsa-report-btn"),
  verdictSummary: document.getElementById("verdict-summary"),
  confidenceValue: document.getElementById("confidence-value"),
  confidenceMeter: document.getElementById("confidence-meter"),
  uncertaintyValue: document.getElementById("uncertainty-value"),
  uncertaintyMeter: document.getElementById("uncertainty-meter"),
  opencvEngineBadge: document.getElementById("opencv-engine-badge"),
  overlayUnavailable: document.getElementById("overlay-unavailable"),
  overlayViewer: document.getElementById("overlay-viewer"),
  overlayTabs: Array.from(document.querySelectorAll("#overlay-viewer .overlay-tab")),
  forensicTabpanel: document.getElementById("forensic-tabpanel"),
  forensicPreviewImg: document.getElementById("forensic-preview-img"),
  forensicPreviewCaption: document.getElementById("forensic-preview-caption"),
  opencvDimsHint: document.getElementById("opencv-dims-hint"),
  opencvMetricsGrid: document.getElementById("opencv-metrics-grid"),
  opencvSignalsBox: document.getElementById("opencv-signals-box"),
  stageTraceList: document.getElementById("stage-trace-list"),
  topSignalsList: document.getElementById("top-signals-list"),
  graphMetricsSummary: document.getElementById("graph-metrics-summary"),
  graphConflictsBox: document.getElementById("graph-conflicts-box"),
  historySearch: document.getElementById("history-search"),
  verdictFilter: document.getElementById("verdict-filter"),
  refreshHistoryBtn: document.getElementById("refresh-history-btn"),
  historyTbody: document.getElementById("history-tbody"),
  openClaimsBtn: document.getElementById("open-claims-btn"),
  closeClaimsBtn: document.getElementById("close-claims-btn"),
  claimsDialog: document.getElementById("claims-dialog"),
  modalTabs: Array.from(document.querySelectorAll(".modal-tab")),
  modalPanels: Array.from(document.querySelectorAll(".modal-tabpanel")),
  dsaCacheDetail: document.getElementById("dsa-cache-detail"),
  dsaStatsGrid: document.getElementById("dsa-stats-grid"),
  dsaDequeBars: document.getElementById("dsa-deque-bars"),
  dsaGraphSvgWrap: document.getElementById("dsa-graph-svg-wrap"),
  dsaAdjacencyPre: document.getElementById("dsa-adjacency-pre"),
  dsaHeapTbody: document.getElementById("dsa-heap-tbody"),
  referenceClaimsList: document.getElementById("reference-claims-list"),
};

let currentPresetFile = null;
let previewObjectUrl = null;
let currentOverlays = {};
let activeSubmissionUid = null;
let lastReportData = null;
let searchDebounceTimer = null;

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

/* ---------- Forensic Overlay Tablist Controller ---------- */
function selectOverlayTab(selectedTab, { focus = false } = {}) {
  if (!selectedTab || selectedTab.disabled) return;
  for (const tab of els.overlayTabs) {
    const isSel = tab === selectedTab;
    tab.setAttribute("aria-selected", isSel ? "true" : "false");
    tab.tabIndex = isSel ? 0 : -1;
  }
  const key = selectedTab.dataset.overlayKey;
  const dataUrl = currentOverlays[key] || "";
  if (dataUrl) {
    els.forensicPreviewImg.src = dataUrl;
    els.forensicPreviewImg.alt = `${selectedTab.textContent} forensic visualization`;
    els.forensicPreviewCaption.textContent = OVERLAY_CAPTIONS[key] || "";
    els.forensicTabpanel.setAttribute("aria-labelledby", selectedTab.id);
  }
  if (focus) selectedTab.focus();
}

for (const tab of els.overlayTabs) {
  tab.addEventListener("click", () => selectOverlayTab(tab));
  tab.addEventListener("keydown", (e) => {
    const enabled = els.overlayTabs.filter((t) => !t.disabled);
    const idx = enabled.indexOf(tab);
    if (idx < 0) return;
    let nextIdx = null;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % enabled.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + enabled.length) % enabled.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = enabled.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      selectOverlayTab(enabled[nextIdx], { focus: true });
    }
  });
}

/* ---------- Modal Tablist Controller ---------- */
function selectModalTab(selectedTab) {
  for (const tab of els.modalTabs) {
    const isSel = tab === selectedTab;
    tab.setAttribute("aria-selected", isSel ? "true" : "false");
    tab.tabIndex = isSel ? 0 : -1;
  }
  const targetId = selectedTab.dataset.dialogPanel;
  for (const panel of els.modalPanels) {
    panel.hidden = panel.id !== targetId;
  }
}

for (const tab of els.modalTabs) {
  tab.addEventListener("click", () => selectModalTab(tab));
}

function renderForensicsSection(data) {
  const f = data.forensics || {};
  const available = Boolean(f.opencv_available);
  const ver = f.opencv_version && f.opencv_version !== "unavailable" ? `OpenCV ${f.opencv_version}` : "NumPy Fallback";
  els.opencvEngineBadge.textContent = available ? ver : "OpenCV Unavailable (Fallback)";

  currentOverlays = f.overlays || {};
  const hasAnyOverlay = Object.values(currentOverlays).some((val) => typeof val === "string" && val.startsWith("data:image/"));

  if (!hasAnyOverlay) {
    els.overlayViewer.hidden = true;
    els.overlayUnavailable.hidden = false;
  } else {
    els.overlayUnavailable.hidden = true;
    els.overlayViewer.hidden = false;
    let preferredTab = null;
    for (const tab of els.overlayTabs) {
      const hasThis = Boolean(currentOverlays[tab.dataset.overlayKey]);
      tab.disabled = !hasThis;
      if (hasThis && tab.dataset.overlayKey === "anomaly_overlay_data_url") {
        preferredTab = tab;
      }
      if (hasThis && !preferredTab) {
        preferredTab = tab;
      }
    }
    selectOverlayTab(preferredTab || els.overlayTabs[0]);
  }

  const m = f.metrics || {};
  els.opencvDimsHint.textContent =
    m.image_width && m.image_height ? `Analyzed frame: ${m.image_width}x${m.image_height}px` : "No image frame metrics";

  els.opencvMetricsGrid.textContent = "";
  const metricDefs = [
    ["Laplacian Var", m.laplacian_variance !== undefined ? Number(m.laplacian_variance).toFixed(1) : "—"],
    ["Sharpness Jump", m.laplacian_block_jump !== undefined ? `${Number(m.laplacian_block_jump).toFixed(2)}x` : "—"],
    ["Canny Density", m.canny_edge_density !== undefined ? `${(Number(m.canny_edge_density) * 100).toFixed(2)}%` : "—"],
    ["Edge Cluster Jump", m.canny_block_jump !== undefined ? `${Number(m.canny_block_jump).toFixed(2)}x` : "—"],
    ["Chroma/Luma Ratio", m.chroma_luma_ratio !== undefined ? Number(m.chroma_luma_ratio).toFixed(2) : "—"],
    ["Chroma Jump", m.chroma_block_jump !== undefined ? `${Number(m.chroma_block_jump).toFixed(2)}x` : "—"],
    ["ELA Outlier Ratio", m.ela_outlier_ratio !== undefined ? `${Number(m.ela_outlier_ratio).toFixed(2)}x` : "—"],
    ["2D FFT Peak Z", m.fft_peak_zscore !== undefined ? Number(m.fft_peak_zscore).toFixed(2) : "—"],
    ["Noise Floor MAD", m.noise_mad !== undefined ? Number(m.noise_mad).toFixed(2) : "—"],
    ["HSV Sat Mean", m.hsv_saturation_mean !== undefined ? Number(m.hsv_saturation_mean).toFixed(1) : "—"],
  ];

  for (const [label, val] of metricDefs) {
    const box = document.createElement("div");
    box.className = "cv-metric-box";
    const lbl = document.createElement("span");
    lbl.className = "cv-metric-label";
    lbl.textContent = label;
    const strong = document.createElement("strong");
    strong.className = "cv-metric-val";
    strong.textContent = val;
    box.append(lbl, strong);
    els.opencvMetricsGrid.appendChild(box);
  }

  els.opencvSignalsBox.textContent = "";
  const cvSignals = f.opencv_signals || [];
  if (cvSignals.length === 0) {
    const span = document.createElement("span");
    span.className = "field-hint";
    span.textContent = "No directional OpenCV signals recorded for this submission.";
    els.opencvSignalsBox.appendChild(span);
  } else {
    for (const sig of cvSignals) {
      const chip = document.createElement("span");
      chip.className = "pill";
      chip.title = sig.detail || "";
      chip.textContent = `${sig.label} (${sig.polarity}, ${Number(sig.contribution).toFixed(2)})`;
      els.opencvSignalsBox.appendChild(chip);
    }
  }
}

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
    const cvTag = data.opencv_available ? `OpenCV ${data.opencv_version}` : "No OpenCV";
    els.healthText.textContent = `API Online · ${cvTag} · ${data.text_backend} · Cache ${hitPct}%`;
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

function renderResult(data, { fromHistory = false } = {}) {
  lastReportData = data;
  activeSubmissionUid = data.submission_uid || null;
  els.emptyResult.hidden = true;
  els.resultContent.hidden = false;

  els.verdictBanner.dataset.verdict = data.verdict;
  els.verdictIcon.innerHTML = VERDICT_ICONS[data.verdict] || VERDICT_ICONS.Unverifiable;
  els.verdictValue.textContent = data.verdict;
  els.latencyChip.textContent = `${Number(data.processing_ms).toFixed(2)} ms`;
  els.hashChip.textContent = `sha256: ${String(data.sha256_hash || "").slice(0, 14)}…`;
  els.verdictSummary.textContent = data.summary || "";

  els.sourceBadge.hidden = false;
  els.sourceBadge.textContent = fromHistory
    ? `History Record · ${data.filename || data.submission_uid}`
    : `Live Submission · ${data.filename || data.submission_uid}`;

  els.cacheBadge.hidden = false;
  els.cacheBadge.textContent = data.cache_hit
    ? `SHA-256 Cache Hit (${Number(data.cache_lookup_ms || 0).toFixed(3)} ms)`
    : "Fresh Queue Pipeline Run";

  const confPct = Math.round((Number(data.confidence) || 0) * 100);
  const uncertPct = Math.round((Number(data.uncertainty) || 0) * 100);
  els.confidenceValue.textContent = `${confPct}%`;
  els.confidenceMeter.value = confPct;
  els.uncertaintyValue.textContent = `${uncertPct}%`;
  els.uncertaintyMeter.value = uncertPct;

  renderForensicsSection(data);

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

/* ---------- Forensic PDF Report Download ---------- */
async function downloadForensicPdf() {
  if (!lastReportData) return;
  els.downloadPdfBtn.disabled = true;
  const origLabel = els.downloadPdfBtn.textContent;
  els.downloadPdfBtn.textContent = "Generating PDF…";
  try {
    let res;
    if (activeSubmissionUid) {
      res = await fetch(`/submissions/${encodeURIComponent(activeSubmissionUid)}/pdf`);
    }
    if (!res || !res.ok) {
      res = await fetch("/reports/pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(lastReportData),
      });
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `signallens-${activeSubmissionUid || "report"}.pdf`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    announce("Forensic PDF verification certificate downloaded.");
  } catch (err) {
    showError(`PDF export failed: ${err.message}`);
  } finally {
    els.downloadPdfBtn.disabled = false;
    els.downloadPdfBtn.textContent = origLabel;
  }
}

els.downloadPdfBtn.addEventListener("click", downloadForensicPdf);

/* ---------- DSA Architecture & Graph Visualizer Rendering ---------- */
function renderGraphSvg(report) {
  const wrap = els.dsaGraphSvgWrap;
  wrap.textContent = "";

  const g = report?.graph_summary || {};
  let nodes = Array.isArray(g.nodes) && g.nodes.length > 0 ? g.nodes : [];
  if (nodes.length === 0 && report?.top_signals?.length) {
    nodes = report.top_signals.map((s) => ({
      signal_key: s.signal_key,
      modality: s.modality,
      label: s.label,
      polarity: s.polarity,
      contribution: s.contribution,
    }));
  }

  if (nodes.length === 0) {
    const p = document.createElement("p");
    p.className = "field-hint";
    p.textContent = "Run or inspect a submission to visualize cross-modality SignalGraph nodes and edges.";
    wrap.appendChild(p);
    els.dsaAdjacencyPre.textContent = "{}";
    return;
  }

  let edges = Array.isArray(g.edges) && g.edges.length > 0 ? g.edges : (g.conflicts || []).map((c) => ({ ...c, relation: "conflicts_with" }));

  const lanes = { metadata: [], vision: [], text: [], fusion: [] };
  for (const n of nodes) {
    const mod = lanes[n.modality] ? n.modality : "fusion";
    lanes[mod].push(n);
  }

  const laneOrder = ["metadata", "vision", "text"].filter((m) => lanes[m].length > 0);
  if (lanes.fusion.length > 0) laneOrder.push("fusion");

  const width = 760;
  const maxRows = Math.max(1, ...laneOrder.map((m) => lanes[m].length));
  const height = Math.max(220, 74 + maxRows * 68);
  const colPositions = {};
  laneOrder.forEach((mod, i) => {
    colPositions[mod] = ((i + 0.5) / Math.max(1, laneOrder.length)) * width;
  });

  const coords = {};
  for (const mod of laneOrder) {
    const group = lanes[mod];
    const x = colPositions[mod];
    group.forEach((node, idx) => {
      const y = 62 + ((idx + 0.5) / Math.max(1, group.length)) * (height - 84);
      coords[node.signal_key] = { x, y, node };
    });
  }

  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Cross-modality SignalGraph visualization");
  svg.classList.add("graph-svg");

  // Lane headers
  for (const mod of laneOrder) {
    const lbl = document.createElementNS(svgNS, "text");
    lbl.setAttribute("x", String(colPositions[mod]));
    lbl.setAttribute("y", "24");
    lbl.setAttribute("text-anchor", "middle");
    lbl.setAttribute("fill", "currentColor");
    lbl.setAttribute("font-size", "12");
    lbl.setAttribute("font-weight", "700");
    lbl.textContent = mod.toUpperCase();
    svg.appendChild(lbl);
  }

  // Edges
  for (const e of edges) {
    const p1 = coords[e.source];
    const p2 = coords[e.target];
    if (!p1 || !p2) continue;
    const isConflict = e.relation === "conflicts_with";

    const line = document.createElementNS(svgNS, "line");
    line.setAttribute("x1", String(p1.x));
    line.setAttribute("y1", String(p1.y));
    line.setAttribute("x2", String(p2.x));
    line.setAttribute("y2", String(p2.y));
    line.setAttribute("stroke", isConflict ? "#dc2626" : "#2563eb");
    line.setAttribute("stroke-width", isConflict ? "2.4" : "1.6");
    line.setAttribute("stroke-opacity", isConflict ? "0.9" : "0.55");
    if (isConflict) line.setAttribute("stroke-dasharray", "6 4");
    svg.appendChild(line);

    const mx = (p1.x + p2.x) / 2;
    const my = (p1.y + p2.y) / 2;
    const wt = document.createElementNS(svgNS, "text");
    wt.setAttribute("x", String(mx));
    wt.setAttribute("y", String(my - 4));
    wt.setAttribute("text-anchor", "middle");
    wt.setAttribute("fill", isConflict ? "#dc2626" : "#64748b");
    wt.setAttribute("font-size", "10");
    wt.setAttribute("font-weight", "700");
    wt.textContent = `${isConflict ? "CONFLICT" : "SUPPORT"} ${Number(e.weight || 0).toFixed(2)}`;
    svg.appendChild(wt);
  }

  const polColors = {
    authentic: "#059669",
    manipulated: "#d97706",
    synthetic: "#7c3aed",
    unverifiable: "#64748b",
  };

  // Nodes
  for (const key of Object.keys(coords)) {
    const { x, y, node } = coords[key];
    const strokeCol = polColors[node.polarity] || "#64748b";
    const groupEl = document.createElementNS(svgNS, "g");

    const rect = document.createElementNS(svgNS, "rect");
    rect.setAttribute("x", String(x - 86));
    rect.setAttribute("y", String(y - 22));
    rect.setAttribute("width", "172");
    rect.setAttribute("height", "44");
    rect.setAttribute("rx", "8");
    rect.setAttribute("fill", "var(--bg-surface)");
    rect.setAttribute("stroke", strokeCol);
    rect.setAttribute("stroke-width", "2.2");

    const t1 = document.createElementNS(svgNS, "text");
    t1.setAttribute("x", String(x));
    t1.setAttribute("y", String(y - 3));
    t1.setAttribute("text-anchor", "middle");
    t1.setAttribute("fill", "currentColor");
    t1.setAttribute("font-size", "10.5");
    t1.setAttribute("font-weight", "700");
    const shortKey = node.signal_key.length > 24 ? node.signal_key.slice(0, 22) + "…" : node.signal_key;
    t1.textContent = shortKey;

    const t2 = document.createElementNS(svgNS, "text");
    t2.setAttribute("x", String(x));
    t2.setAttribute("y", String(y + 13));
    t2.setAttribute("text-anchor", "middle");
    t2.setAttribute("fill", strokeCol);
    t2.setAttribute("font-size", "10");
    t2.setAttribute("font-weight", "600");
    t2.textContent = `${node.polarity} (${Number(node.contribution || 0).toFixed(2)})`;

    groupEl.append(rect, t1, t2);
    svg.appendChild(groupEl);
  }

  wrap.appendChild(svg);

  // Adjacency List representation
  if (g.adjacency_list && Object.keys(g.adjacency_list).length > 0) {
    const lines = Object.entries(g.adjacency_list).map(([src, nbrs]) => {
      if (!nbrs.length) return `${src} -> []`;
      const rhs = nbrs.map((e) => `(${e.target}, ${e.relation}, w=${Number(e.weight).toFixed(2)})`).join(", ");
      return `${src} -> [${rhs}]`;
    });
    els.dsaAdjacencyPre.textContent = lines.join("\n");
  } else {
    els.dsaAdjacencyPre.textContent = JSON.stringify(g, null, 2);
  }
}

function renderDsaVisualizer(statsPayload, report) {
  const cache = statsPayload?.cache || {};
  const db = statsPayload?.db || {};

  // 1. SHA-256 Cache State
  if (report) {
    const statusText = report.cache_hit
      ? `O(1) CACHE HIT (${Number(report.cache_lookup_ms || 0).toFixed(3)} ms)`
      : `CACHE MISS -> STORED (${Number(report.cache_lookup_ms || 0).toFixed(3)} ms lookup)`;
    els.dsaCacheDetail.textContent =
      `Active Key: ${report.sha256_hash} | Lookup Status: ${statusText}`;
  } else {
    els.dsaCacheDetail.textContent =
      "No submission active yet — showing global SHA256HashCache & SQLite occupancy.";
  }

  els.dsaStatsGrid.textContent = "";
  const cards = [
    ["HashCache Size", `${cache.size ?? 0} / ${cache.capacity ?? 0}`],
    ["Non-Empty Buckets", `${cache.non_empty_buckets ?? 0} / ${cache.bucket_count ?? 0}`],
    ["Load Factor", `${Number(cache.load_factor ?? 0).toFixed(3)}`],
    ["Hit Rate", `${Math.round((cache.hit_rate ?? 0) * 100)}% (${cache.hits ?? 0}H / ${cache.misses ?? 0}M)`],
    ["Collisions / Evictions", `${cache.collisions ?? 0} / ${cache.evictions ?? 0}`],
    ["OpenCV Engine", statsPayload?.opencv_available ? `v${statsPayload.opencv_version}` : "Fallback"],
    ["Text Backend", statsPayload?.text_backend || "numpy-tfidf"],
    ["SQLite Rows", `${db.submissions ?? 0} sub / ${db.signals ?? 0} sig`],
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

  // 2. FIFO Deque Pipeline Timing Bars
  els.dsaDequeBars.textContent = "";
  const stages = report?.stage_trace || [];
  if (stages.length === 0) {
    const p = document.createElement("p");
    p.className = "field-hint";
    p.textContent = "Analyze or inspect a submission to view per-stage FIFO deque latency bars.";
    els.dsaDequeBars.appendChild(p);
  } else {
    const maxDur = Math.max(0.1, ...stages.map((s) => Number(s.duration_ms || 0)));
    for (const st of stages) {
      const row = document.createElement("div");
      row.className = "deque-bar-row";
      const head = document.createElement("div");
      head.className = "deque-bar-head";
      const left = document.createElement("strong");
      left.textContent = `#${st.queue_position || ""} ${st.stage.toUpperCase()} (${st.status})`;
      const right = document.createElement("span");
      right.className = "mono";
      right.textContent = `${Number(st.duration_ms || 0).toFixed(2)} ms · ${st.signal_count} signal(s)`;
      head.append(left, right);

      const track = document.createElement("div");
      track.className = "deque-track";
      const fill = document.createElement("div");
      fill.className = "deque-fill";
      const pct = Math.max(4, Math.round((Number(st.duration_ms || 0) / maxDur) * 100));
      fill.style.inlineSize = `${pct}%`;
      track.appendChild(fill);

      row.append(head, track);
      els.dsaDequeBars.appendChild(row);
    }
  }

  // 3. Cross-Modality SignalGraph SVG + Adjacency List
  renderGraphSvg(report);

  // 4. Max-Heap Priority Queue Table
  els.dsaHeapTbody.textContent = "";
  const sigs = report?.top_signals || [];
  if (sigs.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 7;
    td.textContent = "No Max-Heap signals available yet.";
    tr.appendChild(td);
    els.dsaHeapTbody.appendChild(tr);
  } else {
    for (const s of sigs) {
      const tr = document.createElement("tr");
      const cells = [
        `#${s.rank_order}`,
        `${s.label} (${s.signal_key})`,
        s.modality,
        s.polarity,
        Number(s.score).toFixed(3),
        Number(s.weight).toFixed(2),
        Number(s.contribution).toFixed(4),
      ];
      cells.forEach((val, idx) => {
        const cell = document.createElement(idx === 0 ? "th" : "td");
        if (idx === 0) cell.scope = "row";
        if (idx >= 4) cell.className = "mono";
        cell.textContent = val;
        tr.appendChild(cell);
      });
      els.dsaHeapTbody.appendChild(tr);
    }
  }
}

async function openDsaInspectorModal() {
  selectModalTab(els.modalTabs[0]);
  els.claimsDialog.showModal();
  try {
    const [statsRes, claimsRes] = await Promise.all([fetch("/stats"), fetch("/claims")]);
    const st = statsRes.ok ? await statsRes.json() : {};
    renderDsaVisualizer(st, lastReportData);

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
    els.dsaCacheDetail.textContent = `Could not fetch DSA telemetry: ${err.message}`;
  }
}

function highlightActiveHistoryRow() {
  for (const row of els.historyTbody.querySelectorAll("tr[data-uid]")) {
    const active = row.dataset.uid === activeSubmissionUid;
    row.classList.toggle("is-active-row", active);
  }
}

async function loadHistory() {
  const verdict = els.verdictFilter.value;
  const query = els.historySearch.value.trim();
  const params = new URLSearchParams({ limit: "30" });
  if (verdict) params.set("verdict", verdict);
  if (query) params.set("q", query);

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
      tr.dataset.uid = item.submission_uid;
      if (item.submission_uid === activeSubmissionUid) {
        tr.classList.add("is-active-row");
      }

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
    if (data.claim_text) {
      els.claimInput.value = data.claim_text;
    }
    renderResult(data, { fromHistory: true });
    highlightActiveHistoryRow();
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
    renderResult(payload, { fromHistory: false });
    announce(
      `Analysis complete: ${payload.verdict}, confidence ${Math.round(payload.confidence * 100)}%, ` +
      `uncertainty ${Math.round(payload.uncertainty * 100)}%.`
    );
    await Promise.all([loadHistory(), refreshHealth()]);
    highlightActiveHistoryRow();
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
els.historySearch.addEventListener("input", () => {
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(loadHistory, 220);
});

els.openClaimsBtn.addEventListener("click", openDsaInspectorModal);
els.openDsaReportBtn.addEventListener("click", openDsaInspectorModal);
els.closeClaimsBtn.addEventListener("click", () => {
  els.claimsDialog.close();
});

/* ---------- Bootstrap ---------- */
syncThemeLabel();
refreshHealth();
loadSamplePresets();
loadHistory();
