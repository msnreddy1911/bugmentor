/* BugMentor AI Frontend Controller */

(function () {
  "use strict";

  const STORAGE_KEY = "bugmentor_gemini_key";

  const state = {
    activeView: "debugger",
    currentSession: null,
    selectedImageFile: null,
    samples: [],
    serverApiConfigured: false,
  };

  const $ = (id) => document.getElementById(id);

  const els = {
    navTabs: document.querySelectorAll(".nav-tab"),
    views: {
      debugger: $("view-debugger"),
      history: $("view-history"),
      patterns: $("view-patterns"),
    },
    navSessionCount: $("navSessionCount"),
    navPatternCount: $("navPatternCount"),
    apiIndicator: $("apiIndicator"),

    // Input controls
    sampleSelect: $("sampleSelect"),
    sessionTitle: $("sessionTitle"),
    codeLanguage: $("codeLanguage"),
    codeInput: $("codeInput"),
    errorInput: $("errorInput"),
    lineCountMeta: $("lineCountMeta"),
    imageDropzone: $("imageDropzone"),
    imageInput: $("imageInput"),
    dropzonePrompt: $("dropzonePrompt"),
    imagePreviewWrap: $("imagePreviewWrap"),
    imagePreviewImg: $("imagePreviewImg"),
    imageFileName: $("imageFileName"),
    removeImageBtn: $("removeImageBtn"),
    formError: $("formError"),
    clearBtn: $("clearBtn"),
    debugBtn: $("debugBtn"),

    // Output controls
    outputToolbar: $("outputToolbar"),
    resolveCurrentBtn: $("resolveCurrentBtn"),
    copyFixBtn: $("copyFixBtn"),
    loadingBar: $("loadingBar"),
    outputEmpty: $("outputEmpty"),
    outputContent: $("outputContent"),
    engineNotice: $("engineNotice"),
    outMistakeTag: $("outMistakeTag"),
    outCategory: $("outCategory"),
    outRootCause: $("outRootCause"),
    outImageBox: $("outImageBox"),
    outImageLink: $("outImageLink"),
    outImageThumb: $("outImageThumb"),
    outExplanation: $("outExplanation"),
    toggleHintBtn: $("toggleHintBtn"),
    outHint: $("outHint"),
    hintPlaceholder: $("hintPlaceholder"),
    toggleFixBtn: $("toggleFixBtn"),
    outFixedCode: $("outFixedCode"),
    fixPlaceholder: $("fixPlaceholder"),
    outTipBox: $("outTipBox"),
    outTipText: $("outTipText"),

    // History view
    statTotalSessions: $("statTotalSessions"),
    statResolvedSessions: $("statResolvedSessions"),
    histSearch: $("histSearch"),
    histLangFilter: $("histLangFilter"),
    histResolvedOnly: $("histResolvedOnly"),
    historyTableBody: $("historyTableBody"),
    historyEmpty: $("historyEmpty"),

    // Patterns view
    statTopMistake: $("statTopMistake"),
    patternsGrid: $("patternsGrid"),
    patternsEmpty: $("patternsEmpty"),

    // Modal & toast
    openSettingsBtn: $("openSettingsBtn"),
    settingsModal: $("settingsModal"),
    closeSettingsBtn: $("closeSettingsBtn"),
    serverKeyNote: $("serverKeyNote"),
    apiKeyInput: $("apiKeyInput"),
    saveApiKeyBtn: $("saveApiKeyBtn"),
    clearApiKeyBtn: $("clearApiKeyBtn"),
    toast: $("toast"),
  };

  let toastTimer = null;

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.add("hidden"), 2800);
  }

  function escapeHtml(str) {
    const d = document.createElement("div");
    d.textContent = str == null ? "" : String(str);
    return d.innerHTML;
  }

  function getSavedApiKey() {
    return (localStorage.getItem(STORAGE_KEY) || "").trim();
  }

  function updateApiIndicator() {
    const active = Boolean(getSavedApiKey() || state.serverApiConfigured);
    els.apiIndicator.classList.toggle("connected", active);
    els.openSettingsBtn.title = active
      ? "Gemini API key configured"
      : "No API key set (using local fallback mode)";
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    const localKey = getSavedApiKey();
    if (localKey) {
      headers["X-Gemini-Key"] = localKey;
    }
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const norm = iso.includes("T") ? iso : iso.replace(" ", "T") + "Z";
    const dt = new Date(norm);
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }

  function setError(msg) {
    if (!msg) {
      els.formError.textContent = "";
      els.formError.classList.add("hidden");
    } else {
      els.formError.textContent = msg;
      els.formError.classList.remove("hidden");
    }
  }

  function updateLineCount() {
    const val = els.codeInput.value;
    const lines = val ? val.split("\n").length : 0;
    els.lineCountMeta.textContent = `${lines} ${lines === 1 ? "line" : "lines"}`;
  }

  // IMAGE ATTACHMENT HANDLING
  function attachImageFile(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setError("Please select a valid image file (PNG, JPG, WEBP, or GIF).");
      return;
    }
    setError("");
    state.selectedImageFile = file;
    els.imageFileName.textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;

    const reader = new FileReader();
    reader.onload = (e) => {
      els.imagePreviewImg.src = e.target.result;
      els.dropzonePrompt.classList.add("hidden");
      els.imagePreviewWrap.classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  }

  function clearAttachedImage() {
    state.selectedImageFile = null;
    els.imageInput.value = "";
    els.imagePreviewImg.src = "";
    els.imagePreviewWrap.classList.add("hidden");
    els.dropzonePrompt.classList.remove("hidden");
  }

  // NAVIGATION
  function switchView(viewName) {
    state.activeView = viewName;
    els.navTabs.forEach((t) => t.classList.toggle("active", t.dataset.view === viewName));
    Object.entries(els.views).forEach(([k, sec]) => sec.classList.toggle("active", k === viewName));

    if (viewName === "history") loadHistory();
    if (viewName === "patterns") loadPatterns();
  }

  // LOAD STATS & SAMPLES
  async function loadStats() {
    try {
      const s = await apiFetch("/api/stats");
      els.navSessionCount.textContent = s.total_sessions;
      els.navPatternCount.textContent = s.total_patterns;
      els.statTotalSessions.textContent = s.total_sessions;
      els.statResolvedSessions.textContent = s.resolved_sessions;
      els.statTopMistake.textContent = s.top_mistake || "—";
      state.serverApiConfigured = Boolean(s.server_api_configured);
      els.serverKeyNote.classList.toggle("hidden", !state.serverApiConfigured);
      updateApiIndicator();
    } catch (err) {
      console.error("Failed to load stats:", err);
    }
  }

  async function loadSamples() {
    try {
      const data = await apiFetch("/api/samples");
      state.samples = data.samples || [];
      state.samples.forEach((sample) => {
        const opt = document.createElement("option");
        opt.value = sample.id;
        opt.textContent = sample.label;
        els.sampleSelect.appendChild(opt);
      });
    } catch (err) {
      console.error("Failed to load samples:", err);
    }
  }

  // RENDER DIAGNOSIS OUTPUT
  function setHintVisible(show) {
    els.outHint.classList.toggle("hidden", !show);
    els.hintPlaceholder.classList.toggle("hidden", show);
    els.toggleHintBtn.textContent = show ? "Hide Hint" : "Reveal Hint";
  }

  function setFixVisible(show) {
    els.outFixedCode.classList.toggle("hidden", !show);
    els.fixPlaceholder.classList.toggle("hidden", show);
    els.toggleFixBtn.textContent = show ? "Hide Fixed Code" : "Reveal Fixed Code";
  }

  function renderSession(session) {
    state.currentSession = session;
    els.outputEmpty.classList.add("hidden");
    els.outputContent.classList.remove("hidden");
    els.outputToolbar.classList.remove("hidden");
    els.toggleHintBtn.classList.remove("hidden");
    els.toggleFixBtn.classList.remove("hidden");

    els.engineNotice.classList.toggle("hidden", session.engine !== "offline_fallback");

    els.resolveCurrentBtn.textContent = session.is_resolved ? "Resolved ✓" : "Mark Resolved";
    els.resolveCurrentBtn.classList.toggle("resolved", Boolean(session.is_resolved));

    els.outMistakeTag.textContent = session.mistake_tag || "General Bug";
    els.outCategory.textContent = session.mistake_category || "Runtime";
    els.outRootCause.textContent = session.root_cause || "";
    els.outExplanation.textContent = session.explanation || "";
    els.outHint.textContent = session.progressive_hint || "";
    els.outFixedCode.textContent = session.fixed_code || "";

    if (session.image_url) {
      els.outImageThumb.src = session.image_url;
      els.outImageLink.href = session.image_url;
      els.outImageBox.classList.remove("hidden");
    } else {
      els.outImageBox.classList.add("hidden");
    }

    if (session.prevention_tip) {
      els.outTipText.textContent = session.prevention_tip;
      els.outTipBox.classList.remove("hidden");
    } else {
      els.outTipBox.classList.add("hidden");
    }

    // Hide hint and fix initially so the student learns actively
    setHintVisible(false);
    setFixVisible(false);
  }

  // SUBMIT DEBUG REQUEST (CODE + ERROR + OPTIONAL IMAGE)
  async function handleDebug() {
    setError("");
    const code = els.codeInput.value.trim();
    const errorMsg = els.errorInput.value.trim();

    if (!code && !errorMsg && !state.selectedImageFile) {
      setError("Please paste code, enter an error message, or attach a screenshot first.");
      return;
    }

    els.debugBtn.disabled = true;
    els.debugBtn.querySelector(".btn-label").textContent = "Diagnosing...";
    els.loadingBar.classList.remove("hidden");

    try {
      const formData = new FormData();
      formData.append("title", els.sessionTitle.value.trim());
      formData.append("language", els.codeLanguage.value);
      formData.append("code", code);
      formData.append("error_message", errorMsg);
      if (state.selectedImageFile) {
        formData.append("image", state.selectedImageFile);
      }

      const data = await apiFetch("/api/debug", {
        method: "POST",
        body: formData,
      });

      renderSession(data.session);
      els.sessionTitle.value = data.session.title;
      await loadStats();
      showToast("Debug session archived to SQLite.");
    } catch (err) {
      setError(err.message);
    } finally {
      els.debugBtn.disabled = false;
      els.debugBtn.querySelector(".btn-label").textContent = "Diagnose & Save";
      els.loadingBar.classList.add("hidden");
    }
  }

  // BUG HISTORY VIEW
  async function loadHistory() {
    const params = new URLSearchParams();
    if (els.histSearch.value.trim()) params.set("q", els.histSearch.value.trim());
    if (els.histLangFilter.value !== "All") params.set("language", els.histLangFilter.value);
    if (els.histResolvedOnly.checked) params.set("resolved", "1");

    try {
      const data = await apiFetch(`/api/sessions?${params.toString()}`);
      renderHistoryRows(data.sessions || []);
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderHistoryRows(sessions) {
    if (sessions.length === 0) {
      els.historyTableBody.innerHTML = "";
      els.historyEmpty.classList.remove("hidden");
      return;
    }

    els.historyEmpty.classList.add("hidden");
    els.historyTableBody.innerHTML = sessions
      .map(
        (s) => `
          <tr>
            <td>
              <button class="row-title-btn" data-action="open" data-id="${s.id}" type="button">${escapeHtml(s.title)}</button>
              ${s.image_url ? '<span class="shot-badge">IMG</span>' : ""}
              <div class="row-snippet">${escapeHtml(s.root_cause)}</div>
            </td>
            <td><span class="lang-badge">${escapeHtml(s.language)}</span></td>
            <td><span class="pattern-badge">${escapeHtml(s.mistake_tag)}</span></td>
            <td>
              <span class="status-badge ${s.is_resolved ? "resolved" : "open"}">
                ${s.is_resolved ? "Resolved" : "Open"}
              </span>
            </td>
            <td class="mono-meta">${formatDate(s.created_at)}</td>
            <td class="align-right">
              <button class="btn btn-ghost btn-xs" data-action="open" data-id="${s.id}" type="button">Open</button>
              <button class="btn btn-danger-ghost btn-xs" data-action="delete" data-id="${s.id}" type="button">Delete</button>
            </td>
          </tr>
        `
      )
      .join("");
  }

  async function openSession(id) {
    try {
      const data = await apiFetch(`/api/sessions/${id}`);
      const s = data.session;
      els.sessionTitle.value = s.title;
      els.codeLanguage.value = s.language;
      els.codeInput.value = s.code;
      els.errorInput.value = s.error_message;
      clearAttachedImage();
      updateLineCount();
      renderSession(s);
      switchView("debugger");
    } catch (err) {
      showToast(err.message);
    }
  }

  async function toggleResolveSession(id) {
    try {
      const data = await apiFetch(`/api/sessions/${id}/resolve`, { method: "PATCH" });
      if (state.currentSession && state.currentSession.id === id) {
        state.currentSession.is_resolved = data.is_resolved;
        els.resolveCurrentBtn.textContent = data.is_resolved ? "Resolved ✓" : "Mark Resolved";
        els.resolveCurrentBtn.classList.toggle("resolved", data.is_resolved);
      }
      await loadStats();
      if (state.activeView === "history") loadHistory();
      showToast(data.is_resolved ? "Marked as resolved." : "Reopened session.");
    } catch (err) {
      showToast(err.message);
    }
  }

  async function removeSession(id) {
    if (!window.confirm("Delete this debug session from the SQLite database?")) return;
    try {
      await apiFetch(`/api/sessions/${id}`, { method: "DELETE" });
      if (state.currentSession && state.currentSession.id === id) {
        state.currentSession = null;
        els.outputContent.classList.add("hidden");
        els.outputToolbar.classList.add("hidden");
        els.toggleHintBtn.classList.add("hidden");
        els.toggleFixBtn.classList.add("hidden");
        els.outputEmpty.classList.remove("hidden");
      }
      await loadStats();
      await loadHistory();
      showToast("Session deleted.");
    } catch (err) {
      showToast(err.message);
    }
  }

  // COMMON MISTAKES VIEW
  async function loadPatterns() {
    try {
      const data = await apiFetch("/api/patterns");
      renderPatterns(data.patterns || []);
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderPatterns(patterns) {
    if (patterns.length === 0) {
      els.patternsGrid.innerHTML = "";
      els.patternsEmpty.classList.remove("hidden");
      return;
    }

    els.patternsEmpty.classList.add("hidden");
    const maxCount = Math.max(...patterns.map((p) => p.occurrence_count || 1), 1);

    els.patternsGrid.innerHTML = patterns
      .map((p) => {
        const pct = Math.max(12, Math.round(((p.occurrence_count || 1) / maxCount) * 100));
        return `
          <article class="pattern-card">
            <div class="pattern-top">
              <h3 class="pattern-name">${escapeHtml(p.tag_name)}</h3>
              <span class="pattern-count">${p.occurrence_count}x</span>
            </div>
            <div class="bar-track" aria-hidden="true">
              <div class="bar-fill" style="width: ${pct}%;"></div>
            </div>
            <p class="pattern-tip">${escapeHtml(p.prevention_tip || "Review edge cases and validate assumptions.")}</p>
            <div class="pattern-foot">
              <span>Category: ${escapeHtml(p.category)}</span>
              <span>Latest: ${escapeHtml(p.latest_session_title || "—")}</span>
            </div>
          </article>
        `;
      })
      .join("");
  }

  // EVENT BINDINGS
  function bindEvents() {
    els.navTabs.forEach((tab) => {
      tab.addEventListener("click", () => switchView(tab.dataset.view));
    });

    $("brandHome").addEventListener("click", (e) => {
      e.preventDefault();
      switchView("debugger");
    });

    els.codeInput.addEventListener("input", updateLineCount);
    const submitOnCtrlEnter = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        handleDebug();
      }
    };
    els.codeInput.addEventListener("keydown", submitOnCtrlEnter);
    els.errorInput.addEventListener("keydown", submitOnCtrlEnter);

    // Sample loader
    els.sampleSelect.addEventListener("change", () => {
      const found = state.samples.find((s) => s.id === els.sampleSelect.value);
      if (!found) return;
      els.sessionTitle.value = found.title;
      els.codeLanguage.value = found.language;
      els.codeInput.value = found.code;
      els.errorInput.value = found.error_message;
      updateLineCount();
      setError("");
      els.sampleSelect.value = "";
    });

    // Dropzone click, drag-drop, and clipboard paste
    els.imageDropzone.addEventListener("click", (e) => {
      if (e.target.closest("#removeImageBtn")) return;
      els.imageInput.click();
    });
    els.imageDropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        els.imageInput.click();
      }
    });
    els.imageInput.addEventListener("change", (e) => {
      if (e.target.files[0]) attachImageFile(e.target.files[0]);
    });
    els.imageDropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      els.imageDropzone.classList.add("dragover");
    });
    els.imageDropzone.addEventListener("dragleave", () => {
      els.imageDropzone.classList.remove("dragover");
    });
    els.imageDropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      els.imageDropzone.classList.remove("dragover");
      if (e.dataTransfer.files[0]) attachImageFile(e.dataTransfer.files[0]);
    });
    document.addEventListener("paste", (e) => {
      if (state.activeView !== "debugger") return;
      const items = e.clipboardData ? e.clipboardData.items : [];
      for (const item of items) {
        if (item.type && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) {
            attachImageFile(file);
            showToast("Screenshot attached from clipboard.");
          }
          break;
        }
      }
    });
    els.removeImageBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      clearAttachedImage();
    });

    // Clear & Diagnose
    els.clearBtn.addEventListener("click", () => {
      els.sessionTitle.value = "";
      els.codeInput.value = "";
      els.errorInput.value = "";
      clearAttachedImage();
      setError("");
      updateLineCount();
    });
    els.debugBtn.addEventListener("click", handleDebug);

    // Output interactions
    els.toggleHintBtn.addEventListener("click", () => {
      setHintVisible(els.outHint.classList.contains("hidden"));
    });
    els.toggleFixBtn.addEventListener("click", () => {
      setFixVisible(els.outFixedCode.classList.contains("hidden"));
    });
    els.resolveCurrentBtn.addEventListener("click", () => {
      if (state.currentSession) toggleResolveSession(state.currentSession.id);
    });
    els.copyFixBtn.addEventListener("click", async () => {
      if (!state.currentSession) return;
      try {
        await navigator.clipboard.writeText(state.currentSession.fixed_code || "");
        showToast("Corrected code copied to clipboard.");
      } catch {
        showToast("Clipboard permission unavailable.");
      }
    });

    // History filters & table delegation
    let histTimer = null;
    els.histSearch.addEventListener("input", () => {
      clearTimeout(histTimer);
      histTimer = setTimeout(loadHistory, 180);
    });
    els.histLangFilter.addEventListener("change", loadHistory);
    els.histResolvedOnly.addEventListener("change", loadHistory);

    els.historyTableBody.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-action]");
      if (!btn) return;
      const id = Number(btn.dataset.id);
      if (btn.dataset.action === "open") openSession(id);
      if (btn.dataset.action === "delete") removeSession(id);
    });

    // API Settings modal
    els.openSettingsBtn.addEventListener("click", () => {
      els.apiKeyInput.value = getSavedApiKey();
      els.settingsModal.classList.remove("hidden");
      els.apiKeyInput.focus();
    });
    const closeModal = () => els.settingsModal.classList.add("hidden");
    els.closeSettingsBtn.addEventListener("click", closeModal);
    els.settingsModal.addEventListener("click", (e) => {
      if (e.target === els.settingsModal) closeModal();
    });
    els.saveApiKeyBtn.addEventListener("click", () => {
      const val = els.apiKeyInput.value.trim();
      if (val) {
        localStorage.setItem(STORAGE_KEY, val);
        showToast("Gemini API key saved in browser.");
      } else {
        localStorage.removeItem(STORAGE_KEY);
        showToast("Switched to local fallback mode.");
      }
      updateApiIndicator();
      closeModal();
    });
    els.clearApiKeyBtn.addEventListener("click", () => {
      localStorage.removeItem(STORAGE_KEY);
      els.apiKeyInput.value = "";
      updateApiIndicator();
      showToast("Saved API key removed.");
      closeModal();
    });
  }

  async function init() {
    bindEvents();
    updateLineCount();
    await Promise.all([loadStats(), loadSamples()]);
  }

  init();
})();
