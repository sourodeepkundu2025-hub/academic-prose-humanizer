/* Academic Prose Humanizer v2.1 — Local Scholarly Web Studio Frontend
 * Pure vanilla JavaScript (zero external CDNs, zero inline handlers, zero XSS).
 * Session API keys remain strictly in memory (`state.sessionProviders`) and are never persisted.
 */

(function () {
  "use strict";

  const VIEW_META = {
    humanizer: {
      title: "Humanizer Studio",
      subtitle: "Dual-pane closed-loop eradication with SHA-256 locks, multi-draft switcher, and D1–D10 shields.",
    },
    detector: {
      title: "AI Detector",
      subtitle: "Sentence-level Mode B risk diagnostics, ranked Most-AI/Most-Human jump cards, and Purple-Spin alerts.",
    },
    turnitin: {
      title: "Turnitin Report Studio",
      subtitle: "Auto-ingest Cyan/Purple AI PDFs, Similarity PDFs, or JSON maps with monotonic SHA-256 locking.",
    },
    grammar: {
      title: "Grammar & Style Checker",
      subtitle: "Academic register, LaTeX syntax linter, and sentinel-shielded 1-click safe auto-fixes with Undo.",
    },
    similarity: {
      title: "Originality / Similarity Guard",
      subtitle: "Word k-shingle containment and exact contiguous overlap detection against reference corpora.",
    },
    batch: {
      title: "Batch Queue",
      subtitle: "Parallel multi-section humanization, detection, or grammar audits with isolated error reporting.",
    },
    history: {
      title: "History & Provider Settings",
      subtitle: "Searchable local SQLite workspace history, offline neural status, and session-only LLM overrides.",
    },
  };

  const PROVIDER_SHORT_LABELS = {
    deterministic_offline: "Offline Engine",
    ollama: "Ollama Local",
    openai_compat: "OpenAI-Compat",
    gemini: "Gemini API",
    openai: "OpenAI API",
    anthropic: "Claude API",
  };

  const SAMPLE_ACADEMIC_DRAFT = [
    "In order to optimize multi-center glioblastoma prognosis, it is worth noting that our study delves into a comprehensive, multifaceted radiomics pipeline that plays a pivotal role in clinical triage (1).",
    "",
    "The framework achieves an AUROC of 0.8745 (95% CI: 0.8412–0.9078, p < 0.001) across N = 1,576 patients evaluated under TRIPOD+AI and CLAIM 2024 standards, demonstrating that machine-precision feature extraction yields consistent calibration.",
    "",
    "Furthermore, the proposed model leverages zero-budget conformal-set escalation in order to streamline decision-making workflows, underscoring its seamless clinical utility while utilising both T1Gd and FLAIR biomarkers.",
  ].join("\n");

  const SAMPLE_LOCKED_SENTENCE =
    "The framework achieves an AUROC of 0.8745 (95% CI: 0.8412–0.9078, p < 0.001) across N = 1,576 patients evaluated under TRIPOD+AI and CLAIM 2024 standards, demonstrating that machine-precision feature extraction yields consistent calibration.";

  const SAMPLE_GRAMMAR_TEXT =
    "It is worth noting that we delve into the the revolutionary Multi-Center Clinical Pipeline using both optimise and optimize routines across patients. the calibration didn't remain stable despite missing $x_1 + x_2 syntax and double  spaces , highlighting groundbreaking performance.";

  const SAMPLE_SIM_DRAFT =
    "Conformal prediction provides distribution-free coverage guarantees for clinical risk stratification across heterogeneous multi-center oncology cohorts without relying on parametric Gaussian assumptions.";

  const SAMPLE_SIM_REFS = [
    {
      title: "Reference A (Oncology Conformal Methods)",
      text: "Recent studies show that conformal prediction provides distribution-free coverage guarantees for clinical risk stratification across diverse hospital deployments and imaging scanners.",
    },
    {
      title: "Reference B (Parametric Calibration Baseline)",
      text: "Traditional logistic recalibration relies on asymptotic normality rather than finite-sample exchangeability across heterogeneous multi-center oncology cohorts without relying on parametric Gaussian assumptions.",
    },
  ];

  const SAMPLE_BATCH_TEXT = [
    "In order to delve into quantum kernel calibration, this study leverages a comprehensive framework that plays a pivotal role in mitigating readout noise on ibm_kingston.",
    "---",
    "Furthermore, the algorithm utilises an innovative multi-stage optimization pipeline, underscoring seamless convergence across five-fold cross-validation benchmarks.",
    "---",
    "Observed Brier scores averaged 0.142 across 120 validation episodes, whereas classical RBF-SVM baselines recorded 0.139 under matched preprocessing.",
  ].join("\n");

  const DEMO_TURNITIN_JSON = {
    schema_version: "demo_turnitin_map",
    sentences: [
      {
        sentence_id: "T0001",
        plain_text:
          "In order to optimize multi-center glioblastoma prognosis, it is worth noting that our study delves into a comprehensive, multifaceted radiomics pipeline that plays a pivotal role in clinical triage (1).",
        cyan_pct: 92.0,
        purple_pct: 0.0,
        similarity_pct: 0.0,
        label: "CYAN",
        lock_status: "EDITABLE_AI_GENERATED",
      },
      {
        sentence_id: "T0002",
        plain_text: SAMPLE_LOCKED_SENTENCE,
        cyan_pct: 0.0,
        purple_pct: 0.0,
        similarity_pct: 0.0,
        label: "WHITE",
        lock_status: "LOCKED_CLEAN",
      },
      {
        sentence_id: "T0003",
        plain_text:
          "Furthermore, the proposed model leverages zero-budget conformal-set escalation in order to streamline decision-making workflows, underscoring its seamless clinical utility while utilising both T1Gd and FLAIR biomarkers.",
        cyan_pct: 12.0,
        purple_pct: 84.0,
        similarity_pct: 0.0,
        label: "PURPLE",
        lock_status: "EDITABLE_AI_PARAPHRASED",
      },
      {
        sentence_id: "T0004",
        plain_text:
          "Conformal prediction provides distribution-free coverage guarantees for clinical risk stratification across heterogeneous cohorts.",
        cyan_pct: 0.0,
        purple_pct: 0.0,
        similarity_pct: 68.0,
        label: "SIMILARITY",
        lock_status: "EDITABLE_SIMILARITY",
      },
    ],
  };

  // In-memory application state (session credentials NEVER leave RAM)
  const state = {
    activeView: "humanizer",
    providers: [],
    sessionProviders: {}, // { [providerId]: { model, base_url, api_key } }
    outputMode: "diff", // 'diff' | 'clean'
    lastHumanize: null,
    drafts: [],
    activeDraftIndex: 0,
    checkpoints: [],
    protectedTerms: [],
    uploadedDocx: null, // { filename, content_base64, table_count, omath_count }
    handoffPacket: null,
    activeSentenceCtx: null, // { index, text }
    lastDetect: null,
    detectMode: "zero_ml",
    neuralOracleStatus: null,
    activeTurnitinMap: null,
    pendingTurnitinFile: null,
    turnitinFilter: "ALL",
    lastGrammar: null,
    grammarUndoStack: [],
    lastBatch: null,
    historyEntries: [],
    syncScrollLock: false,
  };

  // ---------------------------------------------------------------------------
  // Utility & Safe DOM Helpers (Zero innerHTML with user strings -> 0 XSS)
  // ---------------------------------------------------------------------------
  function $(id) {
    return document.getElementById(id);
  }

  function clearEl(el) {
    if (!el) return;
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function makeEmptySm(message) {
    const div = document.createElement("div");
    div.className = "empty-state-sm";
    div.textContent = message;
    return div;
  }

  function toast(message, kind) {
    const stack = $("toast-stack");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind ? " toast-" + kind : "");
    el.textContent = String(message || "");
    stack.appendChild(el);
    window.setTimeout(function () {
      el.remove();
    }, 3600);
  }

  async function apiRequest(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, opts);
    let data = null;
    try {
      data = await resp.json();
    } catch (_err) {
      throw new Error("Server returned non-JSON response (HTTP " + resp.status + ")");
    }
    if (!resp.ok || (data && data.ok === false && typeof data.error === "string")) {
      throw new Error((data && data.error) || "Request failed (HTTP " + resp.status + ")");
    }
    return data;
  }

  // Abbreviation-aware sentence splitter (fixes GAP-22 naive regex over-count)
  function splitSentencesClient(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) return [];
    const abbrevRe =
      /\b(et\s+al|e\.g|i\.e|vs|cf|etc|Fig|Figs|Tab|Sec|Eq|Dr|Prof|Mr|Mrs|Ms|No|Vol|approx|Ref|Refs)\./gi;
    const placeholder = "\u0001";
    const masked = trimmed
      .replace(abbrevRe, function (m) {
        return m.slice(0, -1) + placeholder;
      })
      .replace(/(\d)\.(\d)/g, "$1" + placeholder + "$2");
    return masked
      .split(/(?<=[.!?])\s+(?=[A-Z0-9"\u201C(\[\\])|\n\s*\n+/)
      .map(function (s) {
        return s.replace(/\u0001/g, ".").trim();
      })
      .filter(Boolean);
  }

  function countWordsAndSentences(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) return { words: 0, sents: 0, chars: 0 };
    const words = trimmed.split(/\s+/).filter(Boolean).length;
    const sents = splitSentencesClient(trimmed).length;
    return { words: words, sents: sents, chars: trimmed.length };
  }

  function downloadFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType || "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function downloadBase64Binary(filename, base64Str, mimeType) {
    const binStr = window.atob(base64Str);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i += 1) {
      bytes[i] = binStr.charCodeAt(i);
    }
    downloadFile(filename, bytes, mimeType || "application/octet-stream");
  }

  function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        resolve();
      } catch (err) {
        reject(err);
      } finally {
        ta.remove();
      }
    });
  }

  function fmtNum(val, digits) {
    if (val === null || val === undefined || val === "" || Number.isNaN(Number(val))) return "--";
    return Number(val).toFixed(digits === undefined ? 1 : digits);
  }

  function formatVerdictLabel(verdict) {
    const map = {
      likely_human: "Likely Human",
      borderline: "Borderline / Watch",
      likely_ai: "Likely AI",
      likely_ai_paraphrased: "AI-Paraphrased (Purple Spin)",
    };
    return map[verdict] || verdict || "Unknown";
  }

  function badgeClassForVerdict(verdict) {
    if (verdict === "likely_human") return "badge-emerald";
    if (verdict === "borderline") return "badge-amber";
    if (verdict === "likely_ai_paraphrased") return "badge-purple";
    if (verdict === "likely_ai") return "badge-cyan";
    return "badge-neutral";
  }

  // Preserves child `.btn-label` spans/icons (fixes GAP-22)
  function setButtonBusy(btn, busy, busyLabel) {
    if (!btn) return;
    const labelTarget = btn.querySelector(".btn-label") || btn;
    if (busy) {
      btn.dataset.prevText = labelTarget.textContent;
      btn.disabled = true;
      labelTarget.textContent = busyLabel || "Working...";
    } else {
      btn.disabled = false;
      if (btn.dataset.prevText) {
        labelTarget.textContent = btn.dataset.prevText;
      }
    }
  }

  function readFileAsText(file) {
    return new Promise(function (resolve, reject) {
      const reader = new FileReader();
      reader.onload = function () {
        resolve(String(reader.result || ""));
      };
      reader.onerror = function () {
        reject(new Error("Failed to read file."));
      };
      reader.readAsText(file);
    });
  }

  function readFileAsBase64(file) {
    return new Promise(function (resolve, reject) {
      const reader = new FileReader();
      reader.onload = function () {
        const res = String(reader.result || "");
        const idx = res.indexOf(",");
        resolve(idx >= 0 ? res.slice(idx + 1) : res);
      };
      reader.onerror = function () {
        reject(new Error("Failed to read binary file."));
      };
      reader.readAsDataURL(file);
    });
  }

  // Unified manuscript loader supporting .tex / .md / .txt AND binary .docx (GAP-28a)
  async function loadManuscriptFile(file, targetEl, opts) {
    if (!file || !targetEl) return;
    const options = opts || {};
    if (file.size > 25 * 1024 * 1024) {
      toast("File exceeds the 25 MB upload limit.", "error");
      return;
    }
    const lower = (file.name || "").toLowerCase();
    if (lower.endsWith(".docx")) {
      const b64 = await readFileAsBase64(file);
      const res = await apiRequest("/api/docx/extract", {
        method: "POST",
        body: { filename: file.name, content_base64: b64 },
      });
      targetEl.value = res.text || "";
      if (options.trackDocx) {
        state.uploadedDocx = {
          filename: res.filename || file.name,
          content_base64: b64,
          table_count: res.table_count || 0,
          omath_count: res.omath_count || 0,
        };
        updateDocxBadge();
      }
      if (typeof options.onLoaded === "function") options.onLoaded(res.text || "");
      const extras = [];
      if (res.table_count) extras.push(res.table_count + " table(s)");
      if (res.omath_count) extras.push(res.omath_count + " equation(s)");
      toast(
        "Imported " +
          (res.filename || file.name) +
          " (" +
          (res.non_empty_paragraph_count || 0) +
          " paragraphs" +
          (extras.length ? ", " + extras.join(" & ") + " shielded" : "") +
          ").",
        "success"
      );
      return;
    }

    const txt = await readFileAsText(file);
    targetEl.value = txt;
    if (options.trackDocx) {
      state.uploadedDocx = null;
      updateDocxBadge();
    }
    if (typeof options.onLoaded === "function") options.onLoaded(txt);
    toast("Loaded " + file.name, "success");
  }

  function updateDocxBadge() {
    const badge = $("hum-docx-badge");
    const nameEl = $("hum-docx-name");
    if (!badge || !nameEl) return;
    if (state.uploadedDocx) {
      nameEl.textContent = state.uploadedDocx.filename;
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }
  }

  // ---------------------------------------------------------------------------
  // Navigation, Theme, Layout Resizers & Server Bootstrap
  // ---------------------------------------------------------------------------
  function switchView(viewName) {
    if (!VIEW_META[viewName]) return;
    state.activeView = viewName;

    document.querySelectorAll(".nav-item").forEach(function (btn) {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    document.querySelectorAll(".studio-view").forEach(function (sec) {
      sec.classList.toggle("active", sec.id === "view-" + viewName);
    });

    $("topbar-title").textContent = VIEW_META[viewName].title;
    $("topbar-subtitle").textContent = VIEW_META[viewName].subtitle;
    $("sidebar").classList.remove("open");

    if (viewName === "history") {
      loadHistory();
      loadProviders();
      loadNeuralStatus();
    }
  }

  function initTheme() {
    let saved = "light";
    try {
      saved = window.localStorage.getItem("prose_studio_theme") || "light";
    } catch (_err) {
      saved = "light";
    }
    applyTheme(saved === "dark" ? "dark" : "light");
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("theme-toggle-label").textContent = theme === "dark" ? "Light" : "Dark";
    try {
      window.localStorage.setItem("prose_studio_theme", theme);
    } catch (_err) {
      // Ignore storage restrictions
    }
  }

  function initResizableLayout() {
    // 1. Restore saved dual-pane column ratio (GAP-20)
    const dual = $("hum-dual-pane");
    const resizer = $("hum-split-resizer");
    function setSplitRatio(pct) {
      const clamped = Math.max(25, Math.min(75, Number(pct) || 50));
      if (dual) {
        dual.style.setProperty("--split-left", clamped.toFixed(2) + "%");
        dual.style.setProperty("--split-right", (100 - clamped).toFixed(2) + "%");
      }
      try {
        window.localStorage.setItem("prose_studio_split_pct", String(clamped.toFixed(2)));
      } catch (_err) {
        // Ignore storage restrictions
      }
    }
    try {
      const savedSplit = window.localStorage.getItem("prose_studio_split_pct");
      if (savedSplit) setSplitRatio(parseFloat(savedSplit));
    } catch (_err) {
      // Ignore
    }

    if (dual && resizer) {
      resizer.addEventListener("pointerdown", function (ev) {
        ev.preventDefault();
        resizer.classList.add("dragging");
        if (resizer.setPointerCapture) resizer.setPointerCapture(ev.pointerId);
        const rect = dual.getBoundingClientRect();

        function onMove(moveEv) {
          if (rect.width <= 0) return;
          const pct = ((moveEv.clientX - rect.left) / rect.width) * 100;
          setSplitRatio(pct);
        }
        function onUp() {
          resizer.classList.remove("dragging");
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
        }
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
      });

      resizer.addEventListener("dblclick", function () {
        setSplitRatio(50);
      });

      resizer.addEventListener("keydown", function (ev) {
        const cur = parseFloat(dual.style.getPropertyValue("--split-left")) || 50;
        if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          setSplitRatio(cur - 3);
        } else if (ev.key === "ArrowRight") {
          ev.preventDefault();
          setSplitRatio(cur + 3);
        } else if (ev.key === "Home" || ev.key === "Enter") {
          ev.preventDefault();
          setSplitRatio(50);
        }
      });
    }

    // 2. Collapsible + resizable sidebar (GAP-20)
    const sidebar = $("sidebar");
    const collapseBtn = $("btn-sidebar-collapse");
    const sbResizer = $("sidebar-resizer");

    try {
      if (window.localStorage.getItem("prose_studio_sidebar_collapsed") === "1") {
        sidebar.classList.add("collapsed");
      }
      const savedW = window.localStorage.getItem("prose_studio_sidebar_w");
      if (savedW) {
        document.documentElement.style.setProperty("--sidebar-w", Math.max(175, Math.min(310, Number(savedW))) + "px");
      }
    } catch (_err) {
      // Ignore
    }

    if (collapseBtn) {
      collapseBtn.addEventListener("click", function () {
        const isCollapsed = sidebar.classList.toggle("collapsed");
        try {
          window.localStorage.setItem("prose_studio_sidebar_collapsed", isCollapsed ? "1" : "0");
        } catch (_err) {
          // Ignore
        }
      });
    }

    if (sbResizer) {
      sbResizer.addEventListener("pointerdown", function (ev) {
        ev.preventDefault();
        sidebar.classList.remove("collapsed");
        sbResizer.classList.add("dragging");

        function onMove(moveEv) {
          const w = Math.max(175, Math.min(310, Math.round(moveEv.clientX)));
          document.documentElement.style.setProperty("--sidebar-w", w + "px");
          try {
            window.localStorage.setItem("prose_studio_sidebar_w", String(w));
          } catch (_err) {
            // Ignore
          }
        }
        function onUp() {
          sbResizer.classList.remove("dragging");
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
        }
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
      });
    }
  }

  function renderNeuralOracleStatus(status) {
    state.neuralOracleStatus = status || null;
    const avail = Boolean(status && status.available);
    const label = avail ? "Hybrid Neural Ready" : "Zero-ML (13f)";
    const badgeCls = avail ? "badge badge-emerald" : "badge badge-neutral";
    const tip = (status && (status.reason || status.setup_hint)) || "Calibrated Zero-ML mode active.";

    const topPill = $("topbar-neural-pill");
    if (topPill) {
      topPill.className = badgeCls;
      topPill.textContent = avail ? "Hybrid Neural" : "Zero-ML";
      topPill.title = tip;
    }
    const detPill = $("det-neural-pill");
    if (detPill) {
      detPill.className = badgeCls;
      detPill.textContent = label;
      detPill.title = tip;
    }
    const cfgBadge = $("cfg-neural-badge");
    if (cfgBadge) {
      cfgBadge.className = badgeCls;
      cfgBadge.textContent = avail ? "Ready (" + (status.backend || "local") + ")" : "Zero-ML Fallback";
    }
    const cfgReason = $("cfg-neural-reason");
    if (cfgReason) {
      cfgReason.textContent = tip + (status && status.setup_hint && !avail ? " " + status.setup_hint : "");
    }
  }

  async function loadNeuralStatus() {
    try {
      const st = await apiRequest("/api/neural/status");
      renderNeuralOracleStatus(st);
    } catch (_err) {
      renderNeuralOracleStatus({ available: false, reason: "Using calibrated Zero-ML (13f)." });
    }
  }

  async function checkHealthAndBootstrap() {
    const dot = $("server-status-dot");
    const txt = $("server-status-text");
    try {
      const health = await apiRequest("/api/health");
      dot.className = "status-dot online";
      txt.textContent = "Localhost " + (health.host || "127.0.0.1") + ":" + (health.port || "8765");
      if (health.version) {
        $("app-version").textContent = "v" + health.version;
      }
      if (health.offline_proxy_disclaimer) {
        $("hum-proxy-notice").textContent = "Offline Proxy Notice: " + health.offline_proxy_disclaimer;
        $("det-proxy-notice").textContent = "Offline Proxy Notice: " + health.offline_proxy_disclaimer;
      }
      if (health.neural_oracle) {
        renderNeuralOracleStatus(health.neural_oracle);
      } else {
        loadNeuralStatus();
      }
      if (Array.isArray(health.providers) && health.providers.length > 0) {
        updateProvidersUI(health.providers);
      } else {
        await loadProviders();
      }
    } catch (err) {
      dot.className = "status-dot offline";
      txt.textContent = "Server unreachable";
      toast("Could not reach local Studio API: " + err.message, "error");
    }
  }

  async function loadProviders() {
    try {
      const data = await apiRequest("/api/providers");
      updateProvidersUI(data.providers || []);
    } catch (err) {
      toast("Failed to load providers: " + err.message, "error");
    }
  }

  function updateProvidersUI(providers) {
    state.providers = providers;
    const selects = [$("hum-provider"), $("batch-provider"), $("cfg-provider")];
    selects.forEach(function (sel) {
      if (!sel) return;
      const prev = sel.value;
      clearEl(sel);
      providers.forEach(function (p) {
        const opt = document.createElement("option");
        opt.value = p.id;
        const override = state.sessionProviders[p.id];
        const readyTag =
          p.configured || (override && override.api_key)
            ? ""
            : p.kind === "cloud_llm"
            ? " [key needed]"
            : "";
        opt.textContent = (p.label || p.id) + readyTag;
        sel.appendChild(opt);
      });
      if (prev && providers.some(function (p) { return p.id === prev; })) {
        sel.value = prev;
      }
    });

    updateSidebarProviderLabel();
    renderProviderCards();
  }

  // Short non-clipping provider indicator (fixes GAP-21)
  function updateSidebarProviderLabel() {
    const pid = $("hum-provider").value || "deterministic_offline";
    const found = state.providers.find(function (p) {
      return p.id === pid;
    });
    const el = $("sidebar-provider-indicator");
    el.textContent = PROVIDER_SHORT_LABELS[pid] || (found ? found.label : pid);
    el.title = found ? found.label : pid;
  }

  function getSessionOverrideFor(providerId) {
    const ov = state.sessionProviders[providerId] || {};
    const out = {};
    if (ov.model) out.model = ov.model;
    if (ov.base_url) out.base_url = ov.base_url;
    if (ov.api_key) out.api_key = ov.api_key;
    return out;
  }

  function renderProviderCards() {
    const grid = $("providers-cards");
    if (!grid) return;
    clearEl(grid);
    state.providers.forEach(function (p) {
      const card = document.createElement("div");
      card.className = "provider-card";

      const head = document.createElement("div");
      head.className = "provider-card-head";

      const name = document.createElement("span");
      name.className = "provider-name";
      name.textContent = p.label || p.id;

      const ov = state.sessionProviders[p.id];
      const hasSessionKey = Boolean(ov && ov.api_key);
      const badge = document.createElement("span");
      if (hasSessionKey) {
        badge.className = "badge badge-cobalt";
        badge.textContent = "Session Key";
      } else if (p.configured) {
        badge.className = "badge badge-emerald";
        badge.textContent = p.kind === "offline" ? "Built-In" : "Configured";
      } else {
        badge.className = "badge badge-amber";
        badge.textContent = "Unconfigured";
      }

      head.appendChild(name);
      head.appendChild(badge);
      card.appendChild(head);

      const meta = document.createElement("div");
      meta.className = "meta-micro";
      const parts = [p.kind || "provider"];
      if (p.default_model) parts.push("model: " + p.default_model);
      if (p.env_var) parts.push("env: " + p.env_var);
      meta.textContent = parts.join(" · ");
      card.appendChild(meta);

      if (p.notes) {
        const notes = document.createElement("div");
        notes.className = "provider-notes";
        notes.textContent = p.notes;
        card.appendChild(notes);
      }

      grid.appendChild(card);
    });
  }

  // ---------------------------------------------------------------------------
  // VIEW 1: HUMANIZER STUDIO (Pin Terms, Multi-Draft, Checkpoints, Click-to-Rewrite, Handoff)
  // ---------------------------------------------------------------------------
  function updateHumanizerCounters() {
    const c = countWordsAndSentences($("hum-input").value);
    $("hum-input-counters").textContent = c.words + "w · " + c.sents + "s";
  }

  function updateLockedBadge() {
    const lines = $("hum-locked-sentences")
      .value.split("\n")
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);
    $("locked-count-badge").textContent = String(lines.length);
  }

  function setHumanizerExportButtons(enabled) {
    $("btn-hum-rerun").disabled = !enabled;
    $("btn-hum-copy").disabled = !enabled;
    $("btn-hum-save-checkpoint").disabled = !enabled;
    $("btn-hum-export-txt").disabled = !enabled;
    $("btn-hum-export-tex").disabled = !enabled;
    $("btn-hum-export-docx").disabled = !enabled;
    $("btn-hum-export-json").disabled = !enabled;
  }

  // Interactive + Pin Term Freeze Chips (GAP-24)
  function renderProtectedTermChips() {
    const host = $("hum-freeze-chips");
    if (!host) return;
    clearEl(host);
    state.protectedTerms.forEach(function (term) {
      const chip = document.createElement("span");
      chip.className = "freeze-chip";
      chip.title = "Protected verbatim via sentinel freeze & D3 gate";

      const txt = document.createElement("span");
      txt.textContent = term;

      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "freeze-chip-x";
      rm.setAttribute("aria-label", "Unpin " + term);
      rm.textContent = "\u00D7";
      rm.addEventListener("click", function () {
        state.protectedTerms = state.protectedTerms.filter(function (t) {
          return t !== term;
        });
        renderProtectedTermChips();
      });

      chip.appendChild(txt);
      chip.appendChild(rm);
      host.appendChild(chip);
    });
  }

  function addProtectedTerm(rawTerm) {
    const cleaned = String(rawTerm || "").trim();
    if (!cleaned) return;
    if (state.protectedTerms.indexOf(cleaned) !== -1) {
      toast("Term '" + cleaned + "' is already pinned.", "info");
      return;
    }
    state.protectedTerms.push(cleaned);
    renderProtectedTermChips();
    toast("Pinned protected term: " + cleaned, "success");
  }

  function setActiveTurnitinMap(manifest, label) {
    state.activeTurnitinMap = manifest || null;
    const pill = $("topbar-turnitin-pill");
    const badge = $("nav-turnitin-badge");
    if (manifest) {
      const summary = manifest.studio_summary || {};
      const flaggedCount =
        (summary.cyan_count || 0) + (summary.purple_count || 0) + (summary.similarity_count || 0);
      $("topbar-turnitin-text").textContent =
        (label || manifest.report_format || "Turnitin Map") +
        " (" +
        flaggedCount +
        " flagged, " +
        (summary.white_locked_count || 0) +
        " locked)";
      pill.classList.remove("hidden");
      badge.textContent = String(flaggedCount);
      badge.classList.remove("hidden");
    } else {
      pill.classList.add("hidden");
      badge.classList.add("hidden");
    }
  }

  // Active Draft helpers (GAP-23)
  function getActiveDraft() {
    if (state.drafts.length > 0 && state.drafts[state.activeDraftIndex]) {
      return state.drafts[state.activeDraftIndex];
    }
    if (state.lastHumanize) {
      return {
        label: "Draft 1",
        strategy: "primary",
        humanized_text: state.lastHumanize.humanized_text || "",
        diff_tokens: state.lastHumanize.diff_tokens || [],
        after_score_0_100: state.lastHumanize.after_detect ? state.lastHumanize.after_detect.score_0_100 : null,
        risk_delta: state.lastHumanize.risk_delta,
        d1_d10_passed: state.lastHumanize.preservation_report
          ? state.lastHumanize.preservation_report.all_invariants_passed
          : true,
      };
    }
    return null;
  }

  function updateDraftCheckpointBadge() {
    const dCount = state.drafts.length;
    const cCount = state.checkpoints.length;
    $("checkpoint-count-badge").textContent = String(cCount);
    const pill = $("tel-checkpoint-pill");
    if (pill) {
      pill.textContent = dCount + (dCount === 1 ? " draft" : " drafts") + " · " + cCount + " ckpt";
      pill.className = cCount > 0 || dCount > 1 ? "badge badge-cobalt" : "badge badge-neutral";
    }
  }

  function renderDraftSwitcher() {
    const bar = $("hum-draft-switcher");
    if (!bar) return;
    clearEl(bar);
    if (state.drafts.length <= 1) {
      bar.classList.add("hidden");
      updateDraftCheckpointBadge();
      return;
    }
    bar.classList.remove("hidden");
    state.drafts.forEach(function (d, idx) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "draft-pill" + (idx === state.activeDraftIndex ? " active" : "");
      const sc = d.after_score_0_100 !== undefined ? d.after_score_0_100 : d.mode_b_score;
      const strat = d.strategy ? " · " + d.strategy : "";
      btn.title = (d.label || "Draft " + (idx + 1)) + strat + " (Mode B: " + fmtNum(sc, 1) + ")";

      if (d.d1_d10_passed !== false) {
        const dot = document.createElement("span");
        dot.className = "draft-pass-dot";
        btn.appendChild(dot);
      }
      const txt = document.createElement("span");
      txt.textContent = (d.label || "Draft " + (idx + 1)) + " · " + fmtNum(sc, 1);
      btn.appendChild(txt);

      btn.addEventListener("click", function () {
        selectDraft(idx);
      });
      bar.appendChild(btn);
    });
    updateDraftCheckpointBadge();
  }

  function selectDraft(idx) {
    if (idx < 0 || idx >= state.drafts.length) return;
    state.activeDraftIndex = idx;
    const d = state.drafts[idx];
    if (state.lastHumanize) {
      state.lastHumanize.humanized_text = d.humanized_text || d.text || "";
      state.lastHumanize.diff_tokens = Array.isArray(d.diff_tokens) ? d.diff_tokens : [];
      if (state.lastHumanize.after_detect && d.after_score_0_100 !== undefined) {
        state.lastHumanize.after_detect.score_0_100 = d.after_score_0_100;
      }
      if (d.risk_delta !== undefined) {
        state.lastHumanize.risk_delta = d.risk_delta;
      }
    }
    closeSentencePopover();
    renderDraftSwitcher();
    renderHumanizerOutput();
    if (state.lastHumanize) {
      renderHumanizerTelemetry(state.lastHumanize);
    }
  }

  function renderCheckpointsList() {
    const list = $("checkpoints-list");
    if (!list) return;
    clearEl(list);
    updateDraftCheckpointBadge();
    if (state.checkpoints.length === 0) {
      list.appendChild(makeEmptySm('No checkpoints saved yet. Click "Save" in Humanized Output to snapshot a draft.'));
      return;
    }
    state.checkpoints.forEach(function (cp, idx) {
      const row = document.createElement("div");
      row.className = "checkpoint-row";

      const info = document.createElement("div");
      const strong = document.createElement("strong");
      strong.textContent = cp.label + " ";
      const meta = document.createElement("span");
      meta.className = "meta-micro";
      meta.textContent =
        cp.timestamp + " · " + cp.words + " words · Mode B " + fmtNum(cp.score, 1) + "/100";
      info.appendChild(strong);
      info.appendChild(meta);

      const btns = document.createElement("div");
      btns.className = "action-buttons";

      const restoreBtn = document.createElement("button");
      restoreBtn.type = "button";
      restoreBtn.className = "btn-secondary btn-xs";
      restoreBtn.textContent = "Restore";
      restoreBtn.addEventListener("click", function () {
        $("hum-input").value = cp.input_text;
        updateHumanizerCounters();
        state.lastHumanize = JSON.parse(JSON.stringify(cp.snapshot));
        state.drafts = Array.isArray(state.lastHumanize.drafts) ? state.lastHumanize.drafts : [];
        state.activeDraftIndex = Math.min(cp.draftIndex || 0, Math.max(0, state.drafts.length - 1));
        renderDraftSwitcher();
        renderHumanizerOutput();
        renderHumanizerTelemetry(state.lastHumanize);
        setHumanizerExportButtons(true);
        toast("Restored " + cp.label + ".", "success");
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-ghost btn-xs";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", function () {
        state.checkpoints.splice(idx, 1);
        renderCheckpointsList();
      });

      btns.appendChild(restoreBtn);
      btns.appendChild(delBtn);
      row.appendChild(info);
      row.appendChild(btns);
      list.appendChild(row);
    });
  }

  function saveCurrentCheckpoint() {
    if (!state.lastHumanize) return;
    const active = getActiveDraft();
    const outTxt = active ? active.humanized_text : state.lastHumanize.humanized_text || "";
    const counts = countWordsAndSentences(outTxt);
    const afterSc =
      active && active.after_score_0_100 !== undefined && active.after_score_0_100 !== null
        ? active.after_score_0_100
        : state.lastHumanize.after_detect
        ? state.lastHumanize.after_detect.score_0_100
        : null;
    const now = new Date();
    const ts =
      String(now.getHours()).padStart(2, "0") +
      ":" +
      String(now.getMinutes()).padStart(2, "0") +
      ":" +
      String(now.getSeconds()).padStart(2, "0");

    state.checkpoints.unshift({
      id: "ckpt_" + Date.now(),
      label: "Checkpoint #" + (state.checkpoints.length + 1) + " (" + (active ? active.label : "Draft 1") + ")",
      timestamp: ts,
      words: counts.words,
      score: afterSc,
      input_text: $("hum-input").value,
      draftIndex: state.activeDraftIndex,
      snapshot: JSON.parse(JSON.stringify(state.lastHumanize)),
    });
    renderCheckpointsList();
    toast("Saved session checkpoint (" + counts.words + " words).", "success");
  }

  // Per-Sentence Hover Sync & Click-to-Rewrite Popover (GAP-25)
  function closeSentencePopover() {
    const pop = $("sent-rewrite-popover");
    if (pop) pop.classList.add("hidden");
    state.activeSentenceCtx = null;
    document.querySelectorAll("#hum-output .out-sent.active-sent").forEach(function (el) {
      el.classList.remove("active-sent");
    });
  }

  function syncHoverToSourceInput(sentIdx, totalSents) {
    const inEl = $("hum-input");
    if (!inEl || !$("hum-scroll-sync").checked) return;
    const srcRange = inEl.scrollHeight - inEl.clientHeight;
    if (srcRange > 0 && totalSents > 1) {
      state.syncScrollLock = true;
      inEl.scrollTop = (sentIdx / (totalSents - 1)) * srcRange;
      window.requestAnimationFrame(function () {
        state.syncScrollLock = false;
      });
    }
  }

  async function fetchSentenceAlternatives(sentIdx, sentText) {
    const active = getActiveDraft();
    const fullText = (active && active.humanized_text) || (state.lastHumanize && state.lastHumanize.humanized_text) || "";
    if (!fullText.trim()) return;

    const statusEl = $("sent-pop-status");
    const altsEl = $("sent-pop-alts");
    clearEl(altsEl);
    statusEl.textContent = "Generating 1–3 D1–D10 verified alternatives...";

    const providerId = $("hum-provider").value || "deterministic_offline";
    const overrides = getSessionOverrideFor(providerId);
    const lockedLines = $("hum-locked-sentences")
      .value.split("\n")
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);

    try {
      const res = await apiRequest("/api/rewrite-sentence", {
        method: "POST",
        body: Object.assign(
          {
            text: fullText,
            sentence_index: sentIdx,
            sentence_text: sentText,
            provider: providerId,
            readability: $("hum-readability").value,
            purpose: $("hum-purpose").value,
            strength: $("hum-strength").value,
            voice_policy: $("hum-voice").value,
            protected_terms: state.protectedTerms,
            locked_sentences: lockedLines.length > 0 ? lockedLines : null,
            n_alternatives: 3,
          },
          overrides
        ),
      });

      const alts = Array.isArray(res.alternatives) ? res.alternatives : [];
      if (res.locked) {
        statusEl.textContent = "This sentence is SHA-256 locked and protected from modification.";
        return;
      }
      if (alts.length === 0) {
        statusEl.textContent = "No alternative passed all D1–D10 preservation shields; original phrasing retained.";
        return;
      }
      statusEl.textContent =
        "Baseline seam risk " + fmtNum(res.before_score_0_100, 1) + "/100 · Click Replace to apply:";

      alts.forEach(function (alt, aIdx) {
        const card = document.createElement("div");
        card.className = "sent-alt-card";

        const head = document.createElement("div");
        head.className = "sent-alt-head";

        const metaGroup = document.createElement("div");
        metaGroup.className = "pane-title-group";

        const stratBadge = document.createElement("span");
        stratBadge.className = "badge badge-cobalt";
        stratBadge.textContent = alt.strategy || "Option " + (aIdx + 1);

        const scBadge = document.createElement("span");
        const delta = Number(alt.risk_delta || 0);
        scBadge.className = "badge " + (delta <= 0 ? "badge-emerald" : "badge-amber");
        scBadge.textContent =
          "Mode B " + fmtNum(alt.after_score_0_100, 1) + " (" + (delta > 0 ? "+" : "") + fmtNum(delta, 1) + ")";

        const d10Badge = document.createElement("span");
        d10Badge.className = "badge badge-emerald";
        d10Badge.textContent = "D1–D10 OK";

        metaGroup.appendChild(stratBadge);
        metaGroup.appendChild(scBadge);
        metaGroup.appendChild(d10Badge);

        const applyBtn = document.createElement("button");
        applyBtn.type = "button";
        applyBtn.className = "btn-primary btn-xs";
        applyBtn.textContent = "Replace";
        applyBtn.addEventListener("click", function () {
          applySentenceReplacement(alt.updated_text || fullText, alt.text || sentText);
        });

        head.appendChild(metaGroup);
        head.appendChild(applyBtn);

        const bodyTxt = document.createElement("div");
        bodyTxt.className = "sent-alt-text";
        bodyTxt.textContent = alt.text || "";

        card.appendChild(head);
        card.appendChild(bodyTxt);
        altsEl.appendChild(card);
      });
    } catch (err) {
      statusEl.textContent = "Sentence rewrite error: " + err.message;
    }
  }

  function applySentenceReplacement(newFullText, replacementSentence) {
    if (!state.lastHumanize) return;
    state.lastHumanize.humanized_text = newFullText;
    if (state.drafts[state.activeDraftIndex]) {
      state.drafts[state.activeDraftIndex].humanized_text = newFullText;
      state.drafts[state.activeDraftIndex].text = newFullText;
    }
    closeSentencePopover();
    renderHumanizerOutput();
    toast("Replaced sentence cleanly (" + replacementSentence.slice(0, 42) + "...).", "success");
  }

  function openSentencePopover(sentIdx, sentText, spanEl) {
    document.querySelectorAll("#hum-output .out-sent.active-sent").forEach(function (el) {
      el.classList.remove("active-sent");
    });
    if (spanEl) spanEl.classList.add("active-sent");
    state.activeSentenceCtx = { index: sentIdx, text: sentText };

    $("sent-pop-title").textContent = "Rewrite Sentence #" + (sentIdx + 1);
    $("sent-pop-orig").textContent = sentText;
    $("sent-rewrite-popover").classList.remove("hidden");
    fetchSentenceAlternatives(sentIdx, sentText);
  }

  function renderHumanizerOutput() {
    const container = $("hum-output");
    const res = state.lastHumanize;
    clearEl(container);

    if (!res) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      const p1 = document.createElement("p");
      p1.className = "empty-lead";
      p1.textContent = "Humanized output appears here with cobalt-blue inline phrase diffing & multi-draft switching.";
      const p2 = document.createElement("p");
      p2.className = "empty-sub";
      p2.textContent = "Switch to Clean / Click mode to hover-sync or click any sentence for 1–3 verified alternatives.";
      empty.appendChild(p1);
      empty.appendChild(p2);
      container.appendChild(empty);
      return;
    }

    const activeText = res.humanized_text || "";

    // Clean / Clickable Sentence Mode (GAP-25)
    if (state.outputMode === "clean" || !Array.isArray(res.diff_tokens) || res.diff_tokens.length === 0) {
      const hint = document.createElement("div");
      hint.className = "sent-click-hint";
      hint.textContent = "Click any sentence below to open verified 1-click rewrites or lock it with SHA-256.";
      container.appendChild(hint);

      const allSents = splitSentencesClient(activeText);
      const paras = activeText.split(/(\n\s*\n+)/);
      const frag = document.createDocumentFragment();
      let globalIdx = 0;

      paras.forEach(function (chunk) {
        if (!chunk) return;
        if (!chunk.trim()) {
          frag.appendChild(document.createTextNode(chunk));
          return;
        }
        const sents = splitSentencesClient(chunk);
        if (sents.length === 0) {
          frag.appendChild(document.createTextNode(chunk));
          return;
        }
        sents.forEach(function (sTxt, localI) {
          const capturedIdx = globalIdx;
          const span = document.createElement("span");
          span.className = "out-sent";
          span.dataset.sentIdx = String(capturedIdx);
          span.title = "Click to rewrite sentence #" + (capturedIdx + 1);
          span.textContent = sTxt;

          span.addEventListener("mouseenter", function () {
            syncHoverToSourceInput(capturedIdx, allSents.length);
          });
          span.addEventListener("click", function () {
            openSentencePopover(capturedIdx, sTxt, span);
          });

          frag.appendChild(span);
          if (localI < sents.length - 1) {
            frag.appendChild(document.createTextNode(" "));
          }
          globalIdx += 1;
        });
      });
      container.appendChild(frag);
      return;
    }

    // Cobalt-Blue Inline Phrase Diff View
    const showDeletions = $("hum-show-deletions").checked;
    const frag = document.createDocumentFragment();
    res.diff_tokens.forEach(function (tok) {
      const op = tok.op || "equal";
      const txt = tok.text || "";
      if (!txt) return;
      if (op === "insert") {
        const mark = document.createElement("mark");
        mark.className = "diff-insert";
        mark.textContent = txt;
        frag.appendChild(mark);
      } else if (op === "delete") {
        if (showDeletions) {
          const del = document.createElement("del");
          del.className = "diff-delete";
          del.textContent = txt;
          frag.appendChild(del);
        }
      } else {
        frag.appendChild(document.createTextNode(txt));
      }
    });
    container.appendChild(frag);
  }

  function renderHumanizerTelemetry(res) {
    const beforeDet = res.before_detect || {};
    const afterDet = res.after_detect || {};
    const beforeScore = Number(beforeDet.score_0_100);
    const afterScore = Number(afterDet.score_0_100);
    const delta =
      res.risk_delta !== undefined && res.risk_delta !== null
        ? Number(res.risk_delta)
        : !Number.isNaN(beforeScore) && !Number.isNaN(afterScore)
        ? afterScore - beforeScore
        : NaN;

    $("tel-before-score").textContent = fmtNum(beforeScore, 1);
    $("tel-after-score").textContent = fmtNum(afterScore, 1);

    const deltaPill = $("tel-risk-delta");
    if (Number.isNaN(delta)) {
      deltaPill.className = "badge badge-neutral";
      deltaPill.textContent = "Delta --";
    } else if (delta <= -1.0) {
      deltaPill.className = "badge badge-emerald";
      deltaPill.textContent = delta.toFixed(1) + " pts";
    } else if (delta > 1.0) {
      deltaPill.className = "badge badge-crimson";
      deltaPill.textContent = "+" + delta.toFixed(1) + " pts";
    } else {
      deltaPill.className = "badge badge-neutral";
      deltaPill.textContent = (delta >= 0 ? "+" : "") + delta.toFixed(1) + " pts";
    }

    $("tel-bar-before").style.width = Math.max(0, Math.min(100, beforeScore || 0)) + "%";
    const afterBar = $("tel-bar-after");
    afterBar.style.width = Math.max(0, Math.min(100, afterScore || 0)) + "%";
    if (afterScore < 35) {
      afterBar.style.background = "var(--emerald)";
    } else if (afterScore < 42) {
      afterBar.style.background = "var(--amber)";
    } else {
      afterBar.style.background = "var(--cyan)";
    }

    // Purple-Spin Status
    const spinAlerts = afterDet.spin_alerts || [];
    const docSpin =
      afterDet.stylometric_profile && afterDet.stylometric_profile.paraphrase_spin
        ? afterDet.stylometric_profile.paraphrase_spin
        : {};
    const hasSpin = Boolean(docSpin.alert) || spinAlerts.length > 0;
    const spinPill = $("tel-spin-pill");
    if (hasSpin) {
      spinPill.className = "badge badge-purple";
      spinPill.textContent = "Purple Spin Alert";
    } else {
      spinPill.className = "badge badge-emerald";
      spinPill.textContent = "Spin Clear";
    }

    // D1-D10 Preservation Report
    const pres = res.preservation_report || {};
    const d10Pill = $("tel-d10-pill");
    const needsReview = Number(pres.needs_review_spans || 0);
    const unresolved = Number(pres.unresolved_sentinel_count || 0);
    const critCount = Number(
      pres.critical_violations !== undefined
        ? pres.critical_violations
        : pres.critical_defect_count !== undefined
        ? pres.critical_defect_count
        : Array.isArray(pres.violations)
        ? pres.violations.filter(function (v) { return v.severity === "critical"; }).length
        : 0
    );
    const d10Ok =
      pres.all_invariants_passed !== undefined
        ? Boolean(pres.all_invariants_passed)
        : pres.d1_d10_passed !== undefined
        ? Boolean(pres.d1_d10_passed)
        : critCount === 0 && needsReview === 0 && unresolved === 0;

    if (d10Ok && critCount === 0 && unresolved === 0) {
      d10Pill.className = "badge badge-emerald";
      d10Pill.textContent = "D1–D10 Pass";
    } else {
      d10Pill.className = "badge badge-amber";
      d10Pill.textContent =
        needsReview > 0
          ? needsReview + " Needs Review"
          : critCount > 0
          ? critCount + " Critical Flagged"
          : "Review Suggested";
    }

    // Locked-sentence SHA-256 parity
    const lockPill = $("tel-lock-pill");
    const lockTotal = Number(
      pres.locked_sentences_total !== undefined
        ? pres.locked_sentences_total
        : pres.locked_total !== undefined
        ? pres.locked_total
        : 0
    );
    const lockVerified = Number(
      pres.locked_sentences_verified !== undefined
        ? pres.locked_sentences_verified
        : pres.locked_verified !== undefined
        ? pres.locked_verified
        : lockTotal
    );
    const locksOk =
      pres.locked_sentences_ok !== undefined
        ? Boolean(pres.locked_sentences_ok)
        : pres.locks_ok !== undefined
        ? Boolean(pres.locks_ok)
        : lockVerified === lockTotal;

    if (lockTotal === 0) {
      lockPill.className = "badge badge-neutral";
      lockPill.textContent = "Locks: 0";
    } else if (locksOk) {
      lockPill.className = "badge badge-emerald";
      lockPill.textContent = lockVerified + "/" + lockTotal + " SHA-256";
    } else {
      lockPill.className = "badge badge-crimson";
      lockPill.textContent = lockVerified + "/" + lockTotal + " Mismatch";
    }

    // Protected-token count (fixed fallback key `sp.protected_token_count` for GAP-22)
    let frozenCount = Number(
      pres.protected_token_count !== undefined
        ? pres.protected_token_count
        : pres.protected_tokens_preserved !== undefined
        ? pres.protected_tokens_preserved
        : 0
    );
    if (!frozenCount && Array.isArray(res.spans)) {
      frozenCount = res.spans.reduce(function (acc, sp) {
        return (
          acc +
          Number(
            sp.protected_token_count ||
              sp.protected_tokens_count ||
              sp.frozen_tokens ||
              sp.sentinel_count ||
              0
          )
        );
      }, 0);
    }
    const tokPill = $("tel-token-pill");
    tokPill.className = frozenCount > 0 ? "badge badge-cobalt" : "badge badge-neutral";
    tokPill.textContent = frozenCount + " frozen";

    // Eradicated spans
    const erad = Number(res.eradicated_spans || 0);
    const totalSp = Number(res.total_flagged_spans || 0);
    const spansPill = $("tel-spans-pill");
    if (totalSp === 0) {
      spansPill.className = "badge badge-emerald";
      spansPill.textContent = "0 flagged";
    } else if (erad >= totalSp) {
      spansPill.className = "badge badge-emerald";
      spansPill.textContent = erad + "/" + totalSp + " eradicated";
    } else {
      spansPill.className = "badge badge-amber";
      spansPill.textContent = erad + "/" + totalSp + " eradicated";
    }

    // Per-span diagnostics chips (FIXES GAP-22: reads `before_score_0_100` & `after_score_0_100`!)
    const strip = $("hum-span-details");
    clearEl(strip);
    if (Array.isArray(res.spans) && res.spans.length > 0) {
      strip.classList.remove("hidden");
      res.spans.forEach(function (sp, idx) {
        const chip = document.createElement("span");
        chip.className = "span-chip";
        const sid = sp.span_id || "SPAN_" + (idx + 1);
        const st = sp.status || (sp.eradicated ? "eradicated" : "processed");
        const rawBefore =
          sp.before_score_0_100 !== undefined ? sp.before_score_0_100 : sp.before_score;
        const rawAfter =
          sp.after_score_0_100 !== undefined ? sp.after_score_0_100 : sp.after_score;
        const bSc = fmtNum(rawBefore, 1);
        const aSc = fmtNum(rawAfter, 1);
        const passes = sp.passes_used || sp.passes || 1;
        const viols =
          Array.isArray(sp.violations_summary) && sp.violations_summary.length > 0
            ? " [" + sp.violations_summary.slice(0, 2).join(", ") + "]"
            : "";
        chip.textContent = sid + ": " + bSc + " -> " + aSc + " (" + st + ", " + passes + "p)" + viols;
        strip.appendChild(chip);
      });
    } else {
      strip.classList.add("hidden");
    }

    if (res.offline_proxy_disclaimer) {
      $("hum-proxy-notice").textContent = "Offline Proxy Notice: " + res.offline_proxy_disclaimer;
    }
    updateDraftCheckpointBadge();
  }

  function ingestHumanizeResult(res, providerLabel) {
    state.lastHumanize = res;
    state.drafts = Array.isArray(res.drafts) && res.drafts.length > 0 ? res.drafts : [];
    state.activeDraftIndex = 0;
    closeSentencePopover();
    renderDraftSwitcher();
    renderHumanizerOutput();
    renderHumanizerTelemetry(res);
    setHumanizerExportButtons(true);
    toast("Humanization complete via " + (res.provider || providerLabel) + ".", "success");
  }

  async function runHumanize(extraPasses) {
    const text = $("hum-input").value;
    if (!text.trim()) {
      toast("Paste or drop a manuscript draft before humanizing.", "error");
      return;
    }

    const providerId = $("hum-provider").value || "deterministic_offline";
    const overrides = getSessionOverrideFor(providerId);
    const lockedLines = $("hum-locked-sentences")
      .value.split("\n")
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);

    const maxPasses = Math.min(5, Number($("hum-max-passes").value || 2) + (extraPasses || 0));
    const candidates = Number($("hum-candidates").value || 2);

    const payload = Object.assign(
      {
        text: text,
        provider: providerId,
        readability: $("hum-readability").value,
        purpose: $("hum-purpose").value,
        strength: $("hum-strength").value,
        voice_policy: $("hum-voice").value,
        max_passes: maxPasses,
        candidates_per_pass: candidates,
        return_drafts: 3,
        locked_sentences: lockedLines.length > 0 ? lockedLines : null,
        protected_terms: state.protectedTerms.length > 0 ? state.protectedTerms : null,
        turnitin_map: state.activeTurnitinMap,
        save_history: $("hum-save-history").checked,
      },
      overrides
    );

    const runBtn = $("btn-hum-run");
    setButtonBusy(runBtn, true, "Humanizing...");
    try {
      const res = await apiRequest("/api/humanize", { method: "POST", body: payload });
      ingestHumanizeResult(res, providerId);
    } catch (err) {
      toast("Humanize failed: " + err.message, "error");
    } finally {
      setButtonBusy(runBtn, false);
    }
  }

  // Zero-API Chat LLM Handoff (GAP-28b)
  async function runHandoffPrepare() {
    const text = $("hum-input").value;
    if (!text.trim()) {
      toast("Enter or import a draft before generating a frozen handoff prompt.", "error");
      return;
    }
    const lockedLines = $("hum-locked-sentences")
      .value.split("\n")
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);

    const btn = $("btn-handoff-prepare");
    setButtonBusy(btn, true, "Freezing...");
    try {
      const pkt = await apiRequest("/api/handoff/prepare", {
        method: "POST",
        body: {
          text: text,
          readability: $("hum-readability").value,
          purpose: $("hum-purpose").value,
          strength: $("hum-strength").value,
          voice_policy: $("hum-voice").value,
          locked_sentences: lockedLines.length > 0 ? lockedLines : null,
          protected_terms: state.protectedTerms.length > 0 ? state.protectedTerms : null,
          turnitin_map: state.activeTurnitinMap,
        },
      });
      state.handoffPacket = pkt;
      $("handoff-prompt-preview").value = pkt.ready_to_paste_prompt || pkt.prompt_text || "";
      $("btn-handoff-copy").disabled = false;
      $("btn-handoff-verify").disabled = false;
      $("handoff-status-badge").textContent = (pkt.protected_token_count || 0) + " frozen";
      $("handoff-meta-pill").textContent =
        "Frozen " +
        (pkt.frozen_span_count || 0) +
        " span(s), " +
        (pkt.protected_token_count || 0) +
        " sentinel(s), " +
        (pkt.locked_sentence_count || 0) +
        " SHA-256 lock(s). Copy & paste into any Chat LLM.";
      toast("Generated sentinel-frozen handoff prompt.", "success");
    } catch (err) {
      toast("Handoff prepare failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  async function runHandoffVerify() {
    if (!state.handoffPacket) {
      toast("Generate a frozen prompt first.", "error");
      return;
    }
    const reply = $("handoff-reply-input").value;
    if (!reply.trim()) {
      toast("Paste the external LLM response before verifying.", "error");
      return;
    }
    const btn = $("btn-handoff-verify");
    setButtonBusy(btn, true, "Verifying...");
    try {
      const res = await apiRequest("/api/handoff/verify", {
        method: "POST",
        body: {
          packet: state.handoffPacket,
          llm_response_text: reply,
          save_history: $("hum-save-history").checked,
        },
      });
      state.lastHumanize = res;
      state.drafts = [];
      state.activeDraftIndex = 0;
      renderDraftSwitcher();
      renderHumanizerOutput();
      renderHumanizerTelemetry(res);
      setHumanizerExportButtons(true);

      const pres = res.preservation_report || {};
      if (pres.all_invariants_passed) {
        $("handoff-status-badge").textContent = "Verified OK";
        toast("Handoff restored & passed all D1–D10 + SHA-256 checks!", "success");
      } else {
        $("handoff-status-badge").textContent = "Needs Review";
        $("hum-telemetry-details").classList.remove("hidden");
        $("btn-toggle-telemetry-details").setAttribute("aria-expanded", "true");
        toast("Handoff checked with fail-closed D1–D10 alerts; inspect Telemetry Details.", "error");
      }
    } catch (err) {
      toast("Handoff verification failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  async function runDocxExport() {
    if (!state.lastHumanize || !state.lastHumanize.humanized_text) return;
    const btn = $("btn-hum-export-docx");
    setButtonBusy(btn, true, "...");
    try {
      const baseName = state.uploadedDocx
        ? state.uploadedDocx.filename.replace(/\.docx$/i, "") + "_humanized.docx"
        : "humanized_output.docx";
      const res = await apiRequest("/api/docx/export", {
        method: "POST",
        body: {
          text: state.lastHumanize.humanized_text,
          filename: baseName,
          original_docx_base64: state.uploadedDocx ? state.uploadedDocx.content_base64 : null,
        },
      });
      downloadBase64Binary(res.filename || baseName, res.content_base64, res.content_type);
      const modeNote =
        res.mode === "patched_original"
          ? " (formatting, tables & equations preserved)"
          : " (clean Word OOXML)";
      toast("Exported " + (res.filename || baseName) + modeNote + ".", "success");
    } catch (err) {
      toast("DOCX export failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------------------
  // VIEW 2: AI DETECTOR (Walter-Surpassing % Human Hero + Ranked Jumps, GAP-26)
  // ---------------------------------------------------------------------------
  function updateDetectorCounters() {
    const c = countWordsAndSentences($("det-input").value);
    $("det-input-counters").textContent = c.words + " words · " + c.sents + " sentences";
  }

  function renderFeatureBars(res) {
    const container = $("det-feature-bars");
    clearEl(container);
    const prof = res.stylometric_profile || {};
    const sty = prof.stylometry || {};
    const ais = prof.aisigns_and_kobak || {};
    const spin = prof.paraphrase_spin || {};
    const t1 = res.tier1_13f || {};

    const uniqCont = t1.uniq_cont !== undefined ? Number(t1.uniq_cont) : Number(sty.uniq_cont_raw || 0);
    const mtld = Number(sty.mtld || 0);
    const funcShare = Number(sty.func_word_pct || 0);
    const cv = Number(sty.cv_sl || 0);
    const kobak = Number(ais.kobak_100w || 0);
    const quillbotScore = Number(spin.spin_score_0_100 || 0);
    const cleftCount = Array.isArray(spin.quillbot_cleft_hits) ? spin.quillbot_cleft_hits.length : 0;

    const specs = [
      {
        label: "uniq_cont (250w unique content words)",
        value: uniqCont,
        display: uniqCont.toFixed(1),
        max: 210,
        bandLo: 0,
        bandHi: 145,
        targetLabel: "target <= 145",
        fill: uniqCont <= 145 ? "fill-emerald" : uniqCont <= 165 ? "fill-amber" : "fill-cyan",
      },
      {
        label: "MTLD (Lexical Diversity)",
        value: mtld,
        display: mtld.toFixed(1),
        max: 350,
        bandLo: 190,
        bandHi: 235,
        targetLabel: "target 190–235",
        fill: mtld >= 180 && mtld <= 245 ? "fill-emerald" : "fill-amber",
      },
      {
        label: "func_share (Analytic Function Words %)",
        value: funcShare,
        display: funcShare.toFixed(1) + "%",
        max: 45,
        bandLo: 25,
        bandHi: 32,
        targetLabel: "target 25–32%",
        fill: funcShare >= 25 && funcShare <= 34 ? "fill-emerald" : funcShare >= 22 ? "fill-amber" : "fill-cyan",
      },
      {
        label: "CV (Sentence-Length Burstiness)",
        value: cv,
        display: cv.toFixed(3),
        max: 0.8,
        bandLo: 0.38,
        bandHi: 0.46,
        targetLabel: "target 0.38–0.46",
        fill: cv >= 0.35 && cv <= 0.55 ? "fill-emerald" : "fill-amber",
      },
      {
        label: "Kobak (LLM Excess Vocab / 100w)",
        value: kobak,
        display:
          kobak.toFixed(2) +
          (ais.kobak_hits && ais.kobak_hits.length ? " (" + ais.kobak_hits.slice(0, 3).join(", ") + ")" : ""),
        max: 3.0,
        bandLo: 0,
        bandHi: 0.15,
        targetLabel: "target 0.00",
        fill: kobak === 0 ? "fill-emerald" : kobak < 0.4 ? "fill-amber" : "fill-crimson",
      },
      {
        label: "QuillBot / Paraphrase-Spin Alert",
        value: quillbotScore,
        display: quillbotScore.toFixed(1) + "/100 (" + cleftCount + " clefts)",
        max: 100,
        bandLo: 0,
        bandHi: 15,
        targetLabel: "target 0",
        fill: !spin.alert && quillbotScore < 20 ? "fill-emerald" : spin.alert ? "fill-purple" : "fill-amber",
      },
    ];

    specs.forEach(function (sp) {
      const row = document.createElement("div");
      row.className = "feat-row";

      const meta = document.createElement("div");
      meta.className = "feat-meta";

      const left = document.createElement("span");
      const nameEl = document.createElement("span");
      nameEl.className = "feat-name";
      nameEl.textContent = sp.label + " ";
      const targetEl = document.createElement("span");
      targetEl.className = "feat-target";
      targetEl.textContent = "(" + sp.targetLabel + ")";
      left.appendChild(nameEl);
      left.appendChild(targetEl);

      const valEl = document.createElement("span");
      valEl.className = "feat-val";
      valEl.textContent = sp.display;

      meta.appendChild(left);
      meta.appendChild(valEl);

      const track = document.createElement("div");
      track.className = "feat-track";

      const band = document.createElement("div");
      band.className = "feat-target-band";
      band.style.left = Math.max(0, Math.min(100, (sp.bandLo / sp.max) * 100)) + "%";
      band.style.width = Math.max(2, Math.min(100, ((sp.bandHi - sp.bandLo) / sp.max) * 100)) + "%";
      track.appendChild(band);

      const fill = document.createElement("div");
      fill.className = "feat-fill " + sp.fill;
      fill.style.width = Math.max(2, Math.min(100, (sp.value / sp.max) * 100)) + "%";
      track.appendChild(fill);

      row.appendChild(meta);
      row.appendChild(track);
      container.appendChild(row);
    });
  }

  function jumpToDetectorSentence(sentId) {
    if (!sentId) return;
    const target = document.querySelector('#det-paragraph-list [data-sent-id="' + sentId.replace(/"/g, "") + '"]');
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.remove("jump-pulse");
    // Trigger reflow to replay pulse animation cleanly
    void target.offsetWidth;
    target.classList.add("jump-pulse");
  }

  function renderRankedSentenceList(container, items, mode) {
    clearEl(container);
    if (!Array.isArray(items) || items.length === 0) {
      container.appendChild(makeEmptySm("No ranked sentences available."));
      return;
    }
    items.forEach(function (item) {
      const card = document.createElement("div");
      const isPurple = item.label === "likely_ai_paraphrased";
      card.className =
        "sent-rank-card " + (mode === "human" ? "rank-human" : isPurple ? "rank-purple" : "rank-ai");

      const head = document.createElement("div");
      head.className = "sent-rank-head";

      const scoreBadge = document.createElement("span");
      if (mode === "human") {
        scoreBadge.className = "badge badge-emerald";
        scoreBadge.textContent = fmtNum(item.human_prob_0_100, 1) + "% Human";
      } else {
        scoreBadge.className = "badge " + (isPurple ? "badge-purple" : "badge-cyan");
        scoreBadge.textContent = fmtNum(item.ai_risk_0_100, 1) + "% AI Risk";
      }

      const jumpBtn = document.createElement("button");
      jumpBtn.type = "button";
      jumpBtn.className = "btn-ghost btn-xs";
      jumpBtn.textContent = "Show in Text";
      jumpBtn.addEventListener("click", function () {
        jumpToDetectorSentence(item.sentence_id);
      });

      head.appendChild(scoreBadge);
      head.appendChild(jumpBtn);

      const txt = document.createElement("div");
      txt.className = "sent-rank-text";
      txt.textContent = item.text || "";

      card.appendChild(head);
      card.appendChild(txt);

      const reasons = item.reasons || item.signals || [];
      if (Array.isArray(reasons) && reasons.length > 0) {
        const rEl = document.createElement("div");
        rEl.className = "sent-rank-reasons";
        rEl.textContent = reasons.slice(0, 2).join(" · ");
        card.appendChild(rEl);
      }

      container.appendChild(card);
    });
  }

  function renderDetectorResults(res) {
    const aiScore = Number(res.score_0_100 || 0);
    const humanProb =
      res.human_probability_0_100 !== undefined
        ? Number(res.human_probability_0_100)
        : res.human_score_0_100 !== undefined
        ? Number(res.human_score_0_100)
        : Math.max(0, 100 - aiScore);

    // Lead hero ring plots % Human-Like (GAP-26)
    const circ = 2 * Math.PI * 56;
    const offset = circ * (1 - Math.max(0, Math.min(100, humanProb)) / 100);
    const circle = $("det-ring-circle");
    circle.style.strokeDashoffset = offset.toFixed(2);

    if (res.verdict === "likely_ai_paraphrased") {
      circle.style.stroke = "var(--purple)";
    } else if (humanProb >= 65) {
      circle.style.stroke = "var(--emerald)";
    } else if (humanProb >= 58) {
      circle.style.stroke = "var(--amber)";
    } else {
      circle.style.stroke = "var(--cyan)";
    }

    $("det-human-ring-val").textContent = humanProb.toFixed(1) + "%";
    $("det-score-val").textContent = aiScore.toFixed(1);
    const vBadge = $("det-verdict-badge");
    vBadge.className = "badge badge-lg " + badgeClassForVerdict(res.verdict);
    vBadge.textContent = formatVerdictLabel(res.verdict);

    $("det-confidence-summary").textContent =
      res.confidence_summary ||
      humanProb.toFixed(1) + "% human-like across " + (res.total_paragraph_count || 0) + " paragraph(s).";

    $("det-human-val").textContent = fmtNum(humanProb, 1) + "%";
    $("det-flagged-val").textContent =
      (res.flagged_paragraph_count || 0) + " / " + (res.total_paragraph_count || 0);
    $("det-engine-val").textContent = res.mode_effective || "zero_ml";
    $("btn-det-send-humanizer").disabled = false;
    $("btn-det-humanize-now").disabled = false;

    renderFeatureBars(res);

    // Ranked Most-AI & Most-Human Sentence Cards (GAP-26)
    const rankGrid = $("det-sent-rank-grid");
    const mostAi = res.most_ai_sentences || [];
    const mostHuman = res.most_human_sentences || [];
    if (mostAi.length > 0 || mostHuman.length > 0) {
      rankGrid.classList.remove("hidden");
      renderRankedSentenceList($("det-most-ai-list"), mostAi, "ai");
      renderRankedSentenceList($("det-most-human-list"), mostHuman, "human");
    } else {
      rankGrid.classList.add("hidden");
    }

    // Annotated Paragraph & Sentence Breakdown
    const list = $("det-paragraph-list");
    clearEl(list);
    const rxByUnit = {};
    (res.rewrite_prescriptions || []).forEach(function (rx) {
      rxByUnit[rx.unit_id] = rx.actions || [];
    });

    const paras = res.paragraph_scores || [];
    if (paras.length === 0) {
      list.appendChild(makeEmptySm("No paragraphs scored."));
      return;
    }

    const thr100 = Number(res.threshold || 0.42) * 100.0;
    paras.forEach(function (p) {
      const card = document.createElement("div");
      let tone = "tone-clean";
      if (p.spin_alert || p.verdict === "likely_ai_paraphrased") tone = "tone-purple";
      else if (p.verdict === "likely_ai" || Number(p.p_risk) >= Number(res.threshold || 0.42)) tone = "tone-cyan";
      else if (p.verdict === "borderline") tone = "tone-amber";
      card.className = "para-card " + tone;

      const head = document.createElement("div");
      head.className = "para-card-head";

      const title = document.createElement("span");
      title.className = "meta-micro";
      title.textContent = p.unit_id + " · " + p.word_count + " words · risk " + fmtNum(p.score_0_100, 1) + "/100";

      const badge = document.createElement("span");
      badge.className = "badge " + badgeClassForVerdict(p.verdict);
      badge.textContent = formatVerdictLabel(p.verdict);

      head.appendChild(title);
      head.appendChild(badge);
      card.appendChild(head);

      const prose = document.createElement("p");
      prose.className = "para-prose";
      const sentItems = Array.isArray(p.sentence_items) ? p.sentence_items : [];
      if (sentItems.length > 0) {
        sentItems.forEach(function (sObj, sIdx) {
          const sp = document.createElement("span");
          let sTone = "det-sent-clean";
          if (sObj.label === "likely_ai_paraphrased") sTone = "det-sent-purple";
          else if (sObj.label === "likely_ai" || Number(sObj.ai_risk_0_100) >= thr100) sTone = "det-sent-cyan";
          else if (sObj.label === "borderline") sTone = "det-sent-amber";
          sp.className = "det-sent " + sTone;
          if (sObj.sentence_id) sp.dataset.sentId = sObj.sentence_id;
          sp.title =
            fmtNum(sObj.human_prob_0_100, 1) +
            "% Human · AI Risk " +
            fmtNum(sObj.ai_risk_0_100, 1) +
            "/100" +
            (Array.isArray(sObj.reasons) && sObj.reasons.length ? " — " + sObj.reasons[0] : "");
          sp.textContent = sObj.text || "";
          prose.appendChild(sp);
          if (sIdx < sentItems.length - 1) {
            prose.appendChild(document.createTextNode(" "));
          }
        });
      } else {
        prose.textContent = p.text || p.preview || "";
      }
      card.appendChild(prose);

      if (Array.isArray(p.top_ai_risk_drivers) && p.top_ai_risk_drivers.length > 0) {
        const drivers = document.createElement("div");
        drivers.className = "para-drivers";
        p.top_ai_risk_drivers.forEach(function (d) {
          const chip = document.createElement("span");
          chip.className = "span-chip";
          chip.textContent = d.feature + " (" + (d.logit_contrib >= 0 ? "+" : "") + Number(d.logit_contrib).toFixed(2) + ")";
          drivers.appendChild(chip);
        });
        card.appendChild(drivers);
      }

      const actions = rxByUnit[p.unit_id] || [];
      if (actions.length > 0) {
        const rxBox = document.createElement("div");
        rxBox.className = "rx-list";
        actions.slice(0, 3).forEach(function (act) {
          const line = document.createElement("div");
          const strong = document.createElement("strong");
          strong.textContent = act.operator + ": ";
          line.appendChild(strong);
          line.appendChild(document.createTextNode(act.action || ""));
          rxBox.appendChild(line);
        });
        card.appendChild(rxBox);
      }

      list.appendChild(card);
    });
  }

  async function runDetect() {
    const text = $("det-input").value;
    if (!text.trim()) {
      toast("Paste or import text to scan with the AI Detector.", "error");
      return;
    }
    const btn = $("btn-det-run");
    setButtonBusy(btn, true, "Scanning...");
    try {
      const res = await apiRequest("/api/detect", {
        method: "POST",
        body: {
          text: text,
          mode: state.detectMode,
          threshold: Number($("det-threshold").value || 0.42),
          save_history: $("det-save-history").checked,
        },
      });
      state.lastDetect = res;
      renderDetectorResults(res);
      toast("Scan complete (" + fmtNum(res.human_probability_0_100, 1) + "% Human-like).", "success");
    } catch (err) {
      toast("Detection failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  function sendFlaggedDetectorSpansToHumanizer(autoRun) {
    const raw = $("det-input").value;
    if (!raw.trim()) return;
    $("hum-input").value = raw;
    updateHumanizerCounters();

    const locked = [];
    if (state.lastDetect && Array.isArray(state.lastDetect.paragraph_scores)) {
      const thr = Number(state.lastDetect.threshold || 0.42);
      state.lastDetect.paragraph_scores.forEach(function (p) {
        const isFlagged = Boolean(p.spin_alert) || Number(p.p_risk) >= thr;
        if (!isFlagged && Array.isArray(p.sentences)) {
          p.sentences.forEach(function (s) {
            if (s && s.trim()) locked.push(s.trim());
          });
        }
      });
    }
    if (locked.length > 0) {
      $("hum-locked-sentences").value = locked.join("\n");
      updateLockedBadge();
    }
    switchView("humanizer");
    if (autoRun) {
      runHumanize(0);
    } else {
      toast(
        "Loaded into Humanizer" +
          (locked.length > 0 ? " with " + locked.length + " clean sentence(s) locked." : "."),
        "success"
      );
    }
  }

  // ---------------------------------------------------------------------------
  // VIEW 3: TURNITIN REPORT STUDIO
  // ---------------------------------------------------------------------------
  async function handleTurnitinFileSelection(file) {
    if (!file) return;
    if (file.size > 25 * 1024 * 1024) {
      toast("File exceeds the 25 MB upload limit.", "error");
      return;
    }
    try {
      const b64 = await readFileAsBase64(file);
      state.pendingTurnitinFile = { filename: file.name, content_base64: b64 };
      const lbl = $("tii-file-label");
      lbl.textContent = file.name + " (" + Math.max(1, Math.round(file.size / 1024)) + " KB)";
      lbl.classList.remove("hidden");
      $("btn-tii-ingest").disabled = false;
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderTurnitinSentenceList() {
    const manifest = state.activeTurnitinMap;
    const list = $("tii-sentence-list");
    clearEl(list);
    if (!manifest) return;

    const allSents =
      manifest.source_alignment && Array.isArray(manifest.source_alignment.sentences)
        ? manifest.source_alignment.sentences
        : manifest.sentences || [];

    const filtered = allSents.filter(function (s) {
      if (state.turnitinFilter === "ALL") return true;
      return String(s.label || "").toUpperCase() === state.turnitinFilter;
    });

    $("tii-filter-count").textContent = filtered.length + " of " + allSents.length + " sentences shown";

    if (filtered.length === 0) {
      list.appendChild(makeEmptySm("No sentences match this filter."));
      return;
    }

    filtered.forEach(function (s, idx) {
      const lbl = String(s.label || "WHITE").toUpperCase();
      const row = document.createElement("div");
      row.className = "tii-sent-row lbl-" + lbl;

      const meta = document.createElement("div");
      meta.className = "tii-sent-meta";

      const idSpan = document.createElement("span");
      idSpan.className = "meta-micro";
      idSpan.textContent = s.sentence_id || "S" + (idx + 1);
      meta.appendChild(idSpan);

      const badge = document.createElement("span");
      if (lbl === "CYAN") {
        badge.className = "badge badge-cyan";
        badge.textContent = "CYAN " + fmtNum(s.cyan_pct, 0) + "%";
      } else if (lbl === "PURPLE") {
        badge.className = "badge badge-purple";
        badge.textContent = "PURPLE " + fmtNum(s.purple_pct, 0) + "%";
      } else if (lbl === "SIMILARITY") {
        badge.className = "badge badge-crimson";
        badge.textContent = "SIMILARITY " + fmtNum(s.similarity_pct, 0) + "%";
      } else {
        badge.className = "badge badge-emerald";
        badge.textContent = "LOCKED_WHITE";
      }
      meta.appendChild(badge);

      if (Array.isArray(s.pages) && s.pages.length > 0) {
        const pg = document.createElement("span");
        pg.className = "meta-micro";
        pg.textContent = "p. " + s.pages.join(", ");
        meta.appendChild(pg);
      }

      if (lbl === "WHITE" || String(s.lock_status || "").startsWith("LOCKED_")) {
        const sha = s.raw_sha256 || s.canonical_sha256 || "";
        if (sha) {
          const shaEl = document.createElement("span");
          shaEl.className = "sha-pill";
          shaEl.title = "Full SHA-256: " + sha;
          shaEl.textContent = "LOCKED_WHITE · sha256:" + sha.slice(0, 12);
          meta.appendChild(shaEl);
        }
      }

      row.appendChild(meta);

      const txt = document.createElement("div");
      txt.className = "tii-sent-text";
      txt.textContent = s.raw_text || s.plain_text || "";
      row.appendChild(txt);

      list.appendChild(row);
    });
  }

  function renderTurnitinResults(manifest) {
    setActiveTurnitinMap(manifest, manifest.report_path || manifest.report_format);
    $("tii-results-card").classList.remove("hidden");

    $("tii-format-badge").textContent = manifest.report_format || "UNKNOWN";
    const meta = manifest.metadata || {};
    const metaBits = [];
    if (manifest.report_path) metaBits.push(manifest.report_path);
    if (meta.page_count) metaBits.push(meta.page_count + " pages");
    if (meta.reported_ai_pct !== undefined && meta.reported_ai_pct !== null) {
      metaBits.push("Reported AI: " + meta.reported_ai_pct + "%");
    }
    if (meta.reported_similarity_pct !== undefined && meta.reported_similarity_pct !== null) {
      metaBits.push("Reported Sim: " + meta.reported_similarity_pct + "%");
    }
    if (manifest.source_alignment) {
      metaBits.push("Aligned to source (" + manifest.source_alignment.source_format + ")");
    }
    $("tii-meta-line").textContent = metaBits.join(" · ");

    const warn = $("tii-warning-banner");
    if (manifest.status && manifest.status !== "OK") {
      warn.textContent = (manifest.error_code ? manifest.error_code + ": " : "") + (manifest.message || manifest.status);
      warn.classList.remove("hidden");
    } else {
      warn.classList.add("hidden");
    }

    const sum = manifest.studio_summary || {};
    $("tii-cnt-cyan").textContent = String(sum.cyan_count || 0);
    $("tii-cnt-purple").textContent = String(sum.purple_count || 0);
    $("tii-cnt-sim").textContent = String(sum.similarity_count || 0);
    $("tii-cnt-white").textContent = String(sum.white_locked_count || 0);

    state.turnitinFilter = "ALL";
    document.querySelectorAll("#tii-filter-group .seg-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tiifilter === "ALL");
    });
    renderTurnitinSentenceList();
  }

  async function runTurnitinIngest(payloadOverride) {
    let body = payloadOverride;
    if (!body) {
      if (!state.pendingTurnitinFile) {
        toast("Select or drop a Turnitin PDF, JSON, or Markdown report first.", "error");
        return;
      }
      body = {
        filename: state.pendingTurnitinFile.filename,
        content_base64: state.pendingTurnitinFile.content_base64,
        source_text: $("tii-source-text").value.trim() || null,
        save_history: $("tii-save-history").checked,
      };
    }

    const btn = $("btn-tii-ingest");
    setButtonBusy(btn, true, "Ingesting...");
    try {
      const res = await apiRequest("/api/turnitin/ingest", { method: "POST", body: body });
      renderTurnitinResults(res);
      toast("Turnitin report ingested (" + (res.report_format || "OK") + ").", "success");
    } catch (err) {
      toast("Turnitin ingestion failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
      btn.disabled = !state.pendingTurnitinFile;
    }
  }

  function loadTurnitinIntoHumanizer() {
    const manifest = state.activeTurnitinMap;
    if (!manifest) return;
    const sum = manifest.studio_summary || {};
    const locked = sum.locked_texts || [];
    const srcText = $("tii-source-text").value.trim();

    if (srcText) {
      $("hum-input").value = srcText;
    } else {
      const sents =
        manifest.source_alignment && Array.isArray(manifest.source_alignment.sentences)
          ? manifest.source_alignment.sentences
          : manifest.sentences || [];
      $("hum-input").value = sents
        .map(function (s) {
          return s.raw_text || s.plain_text || "";
        })
        .filter(Boolean)
        .join(" ");
    }

    $("hum-locked-sentences").value = locked.join("\n");
    updateHumanizerCounters();
    updateLockedBadge();

    $("locked-drawer").classList.remove("hidden");
    $("btn-toggle-locked").setAttribute("aria-expanded", "true");

    switchView("humanizer");
    toast(
      "Loaded Turnitin map into Humanizer (" +
        locked.length +
        " LOCKED_WHITE + " +
        (sum.flagged_texts ? sum.flagged_texts.length : 0) +
        " flagged spans).",
      "success"
    );
  }

  // ---------------------------------------------------------------------------
  // VIEW 4: GRAMMAR & STYLE CHECKER (1-Click Apply Fix + Apply All + Undo, GAP-27)
  // ---------------------------------------------------------------------------
  function updateGrammarUndoButton() {
    $("btn-gram-undo").disabled = state.grammarUndoStack.length === 0;
  }

  async function applyGrammarFix(issueIds) {
    const text = $("gram-input").value;
    if (!text.trim()) return;

    const btn = $("btn-gram-fix-all");
    if (!issueIds) setButtonBusy(btn, true, "Fixing...");
    try {
      const res = await apiRequest("/api/grammar/fix", {
        method: "POST",
        body: {
          text: text,
          issue_ids: issueIds || null,
          safe_only: true,
          voice_policy: $("gram-voice").value,
          spelling_preference: $("gram-spelling").value,
          protected_terms: state.protectedTerms.length > 0 ? state.protectedTerms : null,
        },
      });
      if ((res.applied_count || 0) > 0 && res.fixed_text !== text) {
        state.grammarUndoStack.push(text);
        $("gram-input").value = res.fixed_text;
        updateGrammarUndoButton();
        const nextReport = res.remaining_report || res.after_report;
        if (nextReport) {
          state.lastGrammar = nextReport;
          renderGrammarResults(res.fixed_text, nextReport);
        } else {
          await runGrammarCheck();
        }
        toast(
          "Applied " +
            res.applied_count +
            " safe fix(es) (Score " +
            fmtNum(res.before_score_0_100, 1) +
            " -> " +
            fmtNum(res.after_score_0_100, 1) +
            ").",
          "success"
        );
      } else {
        toast("No safe non-protected auto-fixes applied for this selection.", "info");
      }
    } catch (err) {
      toast("Auto-fix failed: " + err.message, "error");
    } finally {
      if (!issueIds) setButtonBusy(btn, false);
    }
  }

  function renderGrammarResults(text, res) {
    state.lastGrammar = res;
    const preview = $("gram-preview");
    clearEl(preview);
    const issues = Array.isArray(res.issues) ? res.issues : [];
    const fixableCount = issues.filter(function (i) {
      return Boolean(i.auto_fixable && i.replacement !== null && i.replacement !== undefined);
    }).length;
    $("btn-gram-fix-all").disabled = fixableCount === 0;
    updateGrammarUndoButton();

    const positioned = issues
      .filter(function (i) {
        return typeof i.start === "number" && typeof i.end === "number" && i.end > i.start && i.end <= text.length;
      })
      .sort(function (a, b) {
        return a.start - b.start || b.end - a.end;
      });

    const frag = document.createDocumentFragment();
    let cursor = 0;
    positioned.forEach(function (iss) {
      if (iss.start < cursor) return;
      if (iss.start > cursor) {
        frag.appendChild(document.createTextNode(text.slice(cursor, iss.start)));
      }
      const mark = document.createElement("mark");
      const sev = String(iss.severity || "info").toLowerCase();
      mark.className = "mark-" + (sev === "critical" || sev === "warning" ? sev : "info");
      mark.title = (iss.category || "Issue") + ": " + (iss.message || "");
      mark.textContent = text.slice(iss.start, iss.end);
      frag.appendChild(mark);
      cursor = iss.end;
    });
    if (cursor < text.length) {
      frag.appendChild(document.createTextNode(text.slice(cursor)));
    }
    preview.appendChild(frag);

    // Metrics strip
    const stats = $("gram-stats-strip");
    clearEl(stats);
    stats.classList.remove("hidden");
    const counts = res.counts_by_severity || {};
    const metrics = res.metrics || {};

    const statItems = [
      ["Grammar Score", fmtNum(res.score_0_100, 1) + "/100"],
      ["Total Issues", String(res.issue_count !== undefined ? res.issue_count : issues.length)],
      ["Safe Auto-Fixes", String(fixableCount)],
      ["Critical", String(counts.critical || 0)],
      ["Warning", String(counts.warning || 0)],
      ["Info", String(counts.info || 0)],
    ];
    if (metrics.word_count !== undefined || metrics.n_words !== undefined) {
      statItems.push(["Words", String(metrics.word_count || metrics.n_words)]);
    }
    if (metrics.sentence_count !== undefined || metrics.n_sents !== undefined) {
      statItems.push(["Sentences", String(metrics.sentence_count || metrics.n_sents)]);
    }
    if (metrics.passive_pct !== undefined) {
      statItems.push(["Passive", fmtNum(metrics.passive_pct, 1) + "%"]);
    }
    if (metrics.fk_grade !== undefined) {
      statItems.push(["FK Grade", fmtNum(metrics.fk_grade, 1)]);
    }
    if (metrics.spelling_detected) {
      statItems.push(["Spelling", String(metrics.spelling_detected).toUpperCase()]);
    }

    statItems.forEach(function (pair) {
      const box = document.createElement("div");
      box.className = "stat-item";
      const k = document.createElement("span");
      k.className = "metric-kicker";
      k.textContent = pair[0];
      const v = document.createElement("strong");
      v.textContent = pair[1];
      box.appendChild(k);
      box.appendChild(v);
      stats.appendChild(box);
    });

    // Grouped issue cards with 1-click "Apply Fix" (GAP-27)
    const groupsEl = $("gram-issues-groups");
    clearEl(groupsEl);
    if (issues.length === 0) {
      const okCard = document.createElement("div");
      okCard.className = "card";
      const okBadge = document.createElement("span");
      okBadge.className = "badge badge-emerald";
      okBadge.textContent = "No issues detected";
      okCard.appendChild(okBadge);
      okCard.appendChild(document.createTextNode(" Clean academic prose and LaTeX syntax."));
      groupsEl.appendChild(okCard);
      return;
    }

    ["critical", "warning", "info"].forEach(function (sev) {
      const bucket = issues.filter(function (i) {
        return String(i.severity || "info").toLowerCase() === sev;
      });
      if (bucket.length === 0) return;

      const wrap = document.createElement("div");
      wrap.className = "card issue-group-card";

      const heading = document.createElement("div");
      heading.className = "card-section-header";
      const h3 = document.createElement("h3");
      h3.textContent = sev.charAt(0).toUpperCase() + sev.slice(1) + " Issues (" + bucket.length + ")";
      heading.appendChild(h3);
      wrap.appendChild(heading);

      bucket.forEach(function (iss) {
        const card = document.createElement("div");
        card.className = "issue-card sev-" + sev;

        const head = document.createElement("div");
        head.className = "issue-head";

        const headLeft = document.createElement("div");
        headLeft.className = "issue-head-left";

        const cat = document.createElement("span");
        cat.className =
          "badge " + (sev === "critical" ? "badge-crimson" : sev === "warning" ? "badge-amber" : "badge-cobalt");
        cat.textContent = iss.category || "style";

        const msg = document.createElement("span");
        msg.textContent = iss.message || "";
        headLeft.appendChild(cat);
        headLeft.appendChild(msg);
        head.appendChild(headLeft);

        if (iss.auto_fixable && iss.replacement !== null && iss.replacement !== undefined && iss.id) {
          const fixBtn = document.createElement("button");
          fixBtn.type = "button";
          fixBtn.className = "btn-secondary btn-xs";
          fixBtn.textContent = "Apply Fix";
          fixBtn.addEventListener("click", function () {
            applyGrammarFix([iss.id]);
          });
          head.appendChild(fixBtn);
        }

        card.appendChild(head);

        if (iss.span_text) {
          const snip = document.createElement("div");
          snip.className = "issue-snippet";
          snip.textContent = iss.span_text;
          card.appendChild(snip);
        }

        if (iss.suggestion || (iss.auto_fixable && iss.replacement !== null)) {
          const fixRow = document.createElement("div");
          fixRow.className = "issue-fix-row";

          const fix = document.createElement("div");
          fix.className = "issue-fix";
          fix.textContent = "Suggestion: " + (iss.suggestion || "");
          fixRow.appendChild(fix);

          if (iss.auto_fixable && iss.replacement !== null && iss.replacement !== undefined) {
            const diffPill = document.createElement("span");
            diffPill.className = "fix-diff-pill";
            const origSeg =
              typeof iss.start === "number" && typeof iss.end === "number"
                ? text.slice(iss.start, iss.end)
                : iss.span_text || "";
            diffPill.textContent = '"' + origSeg + '" -> "' + iss.replacement + '"';
            fixRow.appendChild(diffPill);
          }
          card.appendChild(fixRow);
        }

        wrap.appendChild(card);
      });

      groupsEl.appendChild(wrap);
    });
  }

  async function runGrammarCheck() {
    const text = $("gram-input").value;
    if (!text.trim()) {
      toast("Paste or import text to run Grammar & Style checks.", "error");
      return;
    }
    const btn = $("btn-gram-run");
    setButtonBusy(btn, true, "Checking...");
    try {
      const res = await apiRequest("/api/grammar", {
        method: "POST",
        body: {
          text: text,
          voice_policy: $("gram-voice").value,
          spelling_preference: $("gram-spelling").value,
        },
      });
      renderGrammarResults(text, res);
      toast("Grammar check finished (" + (res.issue_count || 0) + " issue(s)).", "success");
    } catch (err) {
      toast("Grammar check failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------------------
  // VIEW 5: ORIGINALITY / SIMILARITY GUARD (with file import, GAP-27)
  // ---------------------------------------------------------------------------
  function addReferenceBox(titleVal, textVal) {
    const stack = $("sim-refs-container");
    const idx = stack.children.length + 1;
    const box = document.createElement("div");
    box.className = "ref-box";

    const head = document.createElement("div");
    head.className = "ref-box-head";

    const titleInput = document.createElement("input");
    titleInput.type = "text";
    titleInput.className = "ref-title-input";
    titleInput.value = titleVal || "Reference #" + idx;
    titleInput.placeholder = "Reference title / source ID";

    const ta = document.createElement("textarea");
    ta.className = "ref-text-input";
    ta.placeholder = "Paste reference passage or import a .tex / .md / .txt / .docx file...";
    ta.value = textVal || "";

    const fileLbl = document.createElement("label");
    fileLbl.className = "btn-ghost btn-xs file-trigger";
    fileLbl.title = "Import reference file";
    const fileSpan = document.createElement("span");
    fileSpan.textContent = "Import";
    const fileInp = document.createElement("input");
    fileInp.type = "file";
    fileInp.accept = ".tex,.md,.txt,.docx";
    fileInp.hidden = true;
    fileInp.addEventListener("change", async function (ev) {
      const f = ev.target.files && ev.target.files[0];
      if (!f) return;
      try {
        await loadManuscriptFile(f, ta, {
          onLoaded: function () {
            if (!titleInput.value || titleInput.value.startsWith("Reference #")) {
              titleInput.value = f.name;
            }
          },
        });
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });
    fileLbl.appendChild(fileSpan);
    fileLbl.appendChild(fileInp);

    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.className = "btn-ghost btn-xs";
    rmBtn.textContent = "Remove";
    rmBtn.addEventListener("click", function () {
      box.remove();
    });

    head.appendChild(titleInput);
    head.appendChild(fileLbl);
    head.appendChild(rmBtn);

    box.appendChild(head);
    box.appendChild(ta);
    stack.appendChild(box);
  }

  function renderSimilarityResults(draft, res) {
    $("sim-results-card").classList.remove("hidden");
    const origScore = Number(res.originality_score_0_100 || 0);
    const simPct = Number(res.similarity_pct || 0);

    const origEl = $("sim-orig-score");
    origEl.textContent = origScore.toFixed(1) + "%";
    origEl.style.color = origScore >= 85 ? "var(--emerald)" : origScore >= 65 ? "var(--amber)" : "var(--crimson)";

    const simEl = $("sim-pct-score");
    simEl.textContent = simPct.toFixed(1) + "%";
    simEl.style.color = simPct <= 15 ? "var(--emerald)" : simPct <= 35 ? "var(--amber)" : "var(--crimson)";

    const warnBox = $("sim-warning-box");
    if (res.warning) {
      warnBox.textContent = res.warning;
      warnBox.classList.remove("hidden");
    } else {
      warnBox.classList.add("hidden");
    }

    const hlBox = $("sim-highlighted-draft");
    clearEl(hlBox);
    const matchedSpans = Array.isArray(res.matched_spans) ? res.matched_spans : [];
    const ranges = [];
    const lowDraft = draft.toLowerCase();

    matchedSpans.forEach(function (sp) {
      if (typeof sp.start === "number" && typeof sp.end === "number" && sp.end > sp.start) {
        ranges.push({ start: sp.start, end: sp.end, source: sp.source || sp.reference || "match" });
      } else {
        const phrase = sp.text || sp.matched_text || sp.phrase || "";
        if (phrase) {
          const pos = lowDraft.indexOf(phrase.toLowerCase());
          if (pos >= 0) {
            ranges.push({ start: pos, end: pos + phrase.length, source: sp.source || sp.reference || "match" });
          }
        }
      }
    });

    ranges.sort(function (a, b) {
      return a.start - b.start || b.end - a.end;
    });

    const frag = document.createDocumentFragment();
    let cur = 0;
    ranges.forEach(function (r) {
      if (r.start < cur) return;
      if (r.start > cur) frag.appendChild(document.createTextNode(draft.slice(cur, r.start)));
      const mark = document.createElement("mark");
      mark.className = "mark-sim";
      mark.title = "Matched overlap: " + r.source;
      mark.textContent = draft.slice(r.start, r.end);
      frag.appendChild(mark);
      cur = r.end;
    });
    if (cur < draft.length) frag.appendChild(document.createTextNode(draft.slice(cur)));
    hlBox.appendChild(frag);

    const refScoresEl = $("sim-ref-scores");
    clearEl(refScoresEl);
    (res.reference_scores || []).forEach(function (rs) {
      const row = document.createElement("div");
      row.className = "ref-score-row";
      const lbl = rs.title || rs.reference_id || rs.id || rs.source || "Reference";
      const contain =
        rs.containment_pct !== undefined
          ? fmtNum(rs.containment_pct, 1) + "% containment"
          : fmtNum((rs.containment || 0) * 100, 1) + "%";
      const jacc = rs.jaccard_pct !== undefined ? " · " + fmtNum(rs.jaccard_pct, 1) + "% Jaccard" : "";
      row.textContent = lbl + " — " + contain + jacc;
      refScoresEl.appendChild(row);
    });

    const spansEl = $("sim-matched-spans");
    clearEl(spansEl);
    if (matchedSpans.length === 0) {
      spansEl.appendChild(makeEmptySm("No contiguous n-gram overlaps detected."));
    } else {
      matchedSpans.forEach(function (sp) {
        const row = document.createElement("div");
        row.className = "matched-span-row";
        const src = sp.reference_title || sp.source || sp.reference || sp.reference_id || "Reference";
        const txt = sp.text || sp.matched_text || sp.phrase || "";
        const wc = sp.word_count ? " (" + sp.word_count + " words)" : "";
        row.textContent = "[" + src + wc + "] " + txt;
        spansEl.appendChild(row);
      });
    }
  }

  async function runSimilarityCheck() {
    const draft = $("sim-draft").value;
    if (!draft.trim()) {
      toast("Paste or import a draft passage to check originality.", "error");
      return;
    }

    const refs = [];
    document.querySelectorAll("#sim-refs-container .ref-box").forEach(function (box, idx) {
      const title = box.querySelector(".ref-title-input").value.trim() || "Reference " + (idx + 1);
      const text = box.querySelector(".ref-text-input").value.trim();
      if (text) {
        refs.push({ id: "ref_" + (idx + 1), title: title, text: text });
      }
    });

    if (refs.length === 0 && !state.activeTurnitinMap) {
      toast("Add at least one reference passage (or load a Turnitin Similarity map).", "error");
      return;
    }

    const btn = $("btn-sim-run");
    setButtonBusy(btn, true, "Analyzing...");
    try {
      const res = await apiRequest("/api/similarity", {
        method: "POST",
        body: {
          text: draft,
          references: refs,
          turnitin_map: state.activeTurnitinMap,
          shingle_size: Number($("sim-shingle").value || 5),
        },
      });
      renderSimilarityResults(draft, res);
      toast("Originality score: " + fmtNum(res.originality_score_0_100, 1) + "%.", "success");
    } catch (err) {
      toast("Originality check failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------------------
  // VIEW 6: BATCH QUEUE
  // ---------------------------------------------------------------------------
  function parseBatchItems() {
    const fmt = $("batch-format").value;
    const raw = $("batch-input").value.trim();
    if (!raw) return [];
    if (fmt === "json") {
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) throw new Error("JSON batch input must be an array.");
      return parsed;
    }
    return raw
      .split(/^\s*---+\s*$/m)
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean)
      .map(function (text, idx) {
        return { id: "item_" + String(idx + 1).padStart(3, "0"), text: text };
      });
  }

  function updateBatchCount() {
    try {
      const items = parseBatchItems();
      $("batch-parsed-count").textContent = items.length + " item(s) queued";
    } catch (_err) {
      $("batch-parsed-count").textContent = "Invalid JSON array syntax";
    }
  }

  function renderBatchResults(res) {
    state.lastBatch = res;
    $("btn-batch-download").disabled = false;
    $("batch-results-card").classList.remove("hidden");

    const results = Array.isArray(res.results) ? res.results : Array.isArray(res.items) ? res.items : [];
    const succeeded = res.succeeded !== undefined ? res.succeeded : results.filter(function (r) { return r.ok; }).length;
    const failed = res.failed !== undefined ? res.failed : results.length - succeeded;

    const sumBar = $("batch-summary-bar");
    clearEl(sumBar);
    [
      ["Operation", String(res.operation || $("batch-op").value)],
      ["Total", String(results.length)],
      ["Succeeded", String(succeeded)],
      ["Failed", String(failed)],
    ].forEach(function (pair) {
      const st = document.createElement("div");
      st.className = "stat-item";
      const k = document.createElement("span");
      k.className = "metric-kicker";
      k.textContent = pair[0];
      const v = document.createElement("strong");
      v.textContent = pair[1];
      st.appendChild(k);
      st.appendChild(v);
      sumBar.appendChild(st);
    });

    const list = $("batch-results-list");
    clearEl(list);
    results.forEach(function (item, idx) {
      const card = document.createElement("div");
      card.className = "batch-item-card";

      const head = document.createElement("div");
      head.className = "batch-item-head";

      const left = document.createElement("div");
      left.className = "pane-title-group";

      const idEl = document.createElement("strong");
      idEl.textContent = item.id || "item_" + (idx + 1);
      left.appendChild(idEl);

      const okBadge = document.createElement("span");
      okBadge.className = "badge " + (item.ok ? "badge-emerald" : "badge-crimson");
      okBadge.textContent = item.ok ? "OK" : "ERROR";
      left.appendChild(okBadge);

      const data = item.result || item.data || item;
      if (item.ok && data) {
        if (data.before_detect && data.after_detect) {
          const deltaBadge = document.createElement("span");
          deltaBadge.className = "badge badge-cobalt";
          deltaBadge.textContent =
            fmtNum(data.before_detect.score_0_100, 1) + " -> " + fmtNum(data.after_detect.score_0_100, 1);
          left.appendChild(deltaBadge);
        } else if (data.score_0_100 !== undefined && data.verdict) {
          const vBadge = document.createElement("span");
          vBadge.className = "badge " + badgeClassForVerdict(data.verdict);
          vBadge.textContent = fmtNum(data.score_0_100, 1) + "/100 · " + formatVerdictLabel(data.verdict);
          left.appendChild(vBadge);
        } else if (data.issue_count !== undefined) {
          const gBadge = document.createElement("span");
          gBadge.className = "badge badge-amber";
          gBadge.textContent = data.issue_count + " issue(s) · " + fmtNum(data.score_0_100, 1) + "/100";
          left.appendChild(gBadge);
        }
      }

      head.appendChild(left);

      if (item.ok && data && (data.humanized_text || data.original_text)) {
        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "btn-ghost btn-xs";
        openBtn.textContent = "Open in Humanizer";
        openBtn.addEventListener("click", function () {
          $("hum-input").value = data.original_text || "";
          updateHumanizerCounters();
          ingestHumanizeResult(data, data.provider || "batch");
          switchView("humanizer");
        });
        head.appendChild(openBtn);
      }

      card.appendChild(head);

      const preview = document.createElement("div");
      preview.className = "batch-item-preview";
      if (!item.ok) {
        preview.textContent = item.error || "Item failed.";
      } else if (data.humanized_text) {
        preview.textContent = data.humanized_text;
      } else if (item.input_text) {
        preview.textContent = item.input_text;
      } else {
        preview.textContent = JSON.stringify(data).slice(0, 260);
      }
      card.appendChild(preview);

      list.appendChild(card);
    });
  }

  async function runBatchQueue() {
    let items;
    try {
      items = parseBatchItems();
    } catch (err) {
      toast(err.message, "error");
      return;
    }
    if (items.length === 0) {
      toast("Enter at least one paragraph or JSON item for the batch queue.", "error");
      return;
    }

    const op = $("batch-op").value;
    const providerId = $("batch-provider").value || "deterministic_offline";
    const defaults =
      op === "humanize"
        ? Object.assign(
            {
              provider: providerId,
              strength: $("batch-strength").value,
              readability: $("hum-readability").value,
              purpose: $("hum-purpose").value,
              voice_policy: $("hum-voice").value,
            },
            getSessionOverrideFor(providerId)
          )
        : {};

    const btn = $("btn-batch-run");
    setButtonBusy(btn, true, "Running Batch...");
    try {
      const res = await apiRequest("/api/batch", {
        method: "POST",
        body: {
          items: items,
          operation: op,
          defaults: defaults,
          max_workers: Number($("batch-workers").value || 4),
          save_history: true,
        },
      });
      renderBatchResults(res);
      toast("Batch complete (" + items.length + " items processed).", "success");
    } catch (err) {
      toast("Batch run failed: " + err.message, "error");
    } finally {
      setButtonBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------------------
  // VIEW 7: HISTORY & PROVIDER SETTINGS
  // ---------------------------------------------------------------------------
  async function loadHistory() {
    const q = encodeURIComponent($("hist-search").value.trim());
    const tool = encodeURIComponent($("hist-tool-filter").value);
    const pinned = $("hist-pinned-only").checked ? "true" : "false";
    try {
      const data = await apiRequest("/api/history?q=" + q + "&tool=" + tool + "&pinned=" + pinned + "&limit=50");
      state.historyEntries = data.entries || [];
      renderHistoryList();
    } catch (err) {
      toast("Failed to load history: " + err.message, "error");
    }
  }

  function renderHistoryList() {
    const list = $("hist-list");
    clearEl(list);
    const entries = state.historyEntries;
    $("hist-count-label").textContent = entries.length === 1 ? "1 entry" : entries.length + " entries";

    if (entries.length === 0) {
      list.appendChild(makeEmptySm("No saved history entries match your filter."));
      return;
    }

    entries.forEach(function (entry) {
      const eid = entry.id || entry.entry_id;
      const isPinned = Boolean(entry.pinned);
      const card = document.createElement("div");
      card.className = "hist-card" + (isPinned ? " pinned" : "");

      const head = document.createElement("div");
      head.className = "hist-head";

      const title = document.createElement("span");
      title.className = "hist-title";
      title.textContent = entry.title || "Untitled Entry";

      const badge = document.createElement("span");
      badge.className = "badge badge-cobalt";
      badge.textContent = entry.tool || "entry";

      head.appendChild(title);
      head.appendChild(badge);
      card.appendChild(head);

      const snippet = document.createElement("div");
      snippet.className = "hist-snippet";
      const previewTxt = entry.output_text || entry.input_text || "";
      snippet.textContent = previewTxt.length > 180 ? previewTxt.slice(0, 180) + "..." : previewTxt;
      card.appendChild(snippet);

      const actions = document.createElement("div");
      actions.className = "hist-actions";

      const time = document.createElement("span");
      time.className = "meta-micro";
      time.textContent = entry.created_at || entry.updated_at || "";
      actions.appendChild(time);

      const btnGroup = document.createElement("div");
      btnGroup.className = "action-buttons";

      const pinBtn = document.createElement("button");
      pinBtn.type = "button";
      pinBtn.className = "btn-ghost btn-xs";
      pinBtn.textContent = isPinned ? "Unpin" : "Pin";
      pinBtn.addEventListener("click", async function () {
        try {
          await apiRequest("/api/history/" + encodeURIComponent(eid), {
            method: "PATCH",
            body: { pinned: !isPinned },
          });
          loadHistory();
        } catch (err) {
          toast("Pin update failed: " + err.message, "error");
        }
      });

      // Fixed history restore enabling ALL export buttons & telemetry (GAP-22)
      const restoreHum = document.createElement("button");
      restoreHum.type = "button";
      restoreHum.className = "btn-ghost btn-xs";
      restoreHum.textContent = "Humanizer";
      restoreHum.addEventListener("click", async function () {
        try {
          const full = await apiRequest("/api/history/" + encodeURIComponent(eid));
          const item = full.entry || entry;
          const meta = item.metadata || {};
          $("hum-input").value = item.input_text || "";
          updateHumanizerCounters();
          if (item.output_text) {
            state.lastHumanize = {
              original_text: item.input_text || "",
              humanized_text: item.output_text,
              provider: meta.provider || "history",
              diff_tokens: [],
              before_detect:
                meta.before_score_0_100 !== undefined ? { score_0_100: meta.before_score_0_100 } : {},
              after_detect:
                meta.after_score_0_100 !== undefined ? { score_0_100: meta.after_score_0_100 } : {},
              risk_delta: meta.risk_delta,
              eradicated_spans: meta.eradicated_spans || 0,
              total_flagged_spans: meta.total_flagged_spans || 0,
              preservation_report: meta.preservation_report || {},
              spans: [],
            };
            state.drafts = [];
            state.activeDraftIndex = 0;
            state.outputMode = "clean";
            $("btn-mode-clean").classList.add("active");
            $("btn-mode-diff").classList.remove("active");
            $("wrap-show-deletions").classList.add("hidden");
            renderDraftSwitcher();
            renderHumanizerOutput();
            renderHumanizerTelemetry(state.lastHumanize);
            setHumanizerExportButtons(true);
          }
          switchView("humanizer");
          toast("Restored entry into Humanizer.", "success");
        } catch (err) {
          toast("Restore failed: " + err.message, "error");
        }
      });

      const restoreDet = document.createElement("button");
      restoreDet.type = "button";
      restoreDet.className = "btn-ghost btn-xs";
      restoreDet.textContent = "Detector";
      restoreDet.addEventListener("click", async function () {
        try {
          const full = await apiRequest("/api/history/" + encodeURIComponent(eid));
          const item = full.entry || entry;
          $("det-input").value = item.output_text || item.input_text || "";
          updateDetectorCounters();
          switchView("detector");
          toast("Loaded entry into AI Detector.", "success");
        } catch (err) {
          toast("Restore failed: " + err.message, "error");
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-ghost btn-xs";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async function () {
        try {
          await apiRequest("/api/history/" + encodeURIComponent(eid), { method: "DELETE" });
          loadHistory();
          toast("Deleted history entry.", "success");
        } catch (err) {
          toast("Delete failed: " + err.message, "error");
        }
      });

      btnGroup.appendChild(pinBtn);
      btnGroup.appendChild(restoreHum);
      btnGroup.appendChild(restoreDet);
      btnGroup.appendChild(delBtn);
      actions.appendChild(btnGroup);
      card.appendChild(actions);

      list.appendChild(card);
    });
  }

  function applySessionConfig() {
    const pid = $("cfg-provider").value;
    if (!pid) return;
    const model = $("cfg-model").value.trim();
    const baseUrl = $("cfg-base-url").value.trim();
    const apiKey = $("cfg-api-key").value.trim();
    state.sessionProviders[pid] = { model: model, base_url: baseUrl, api_key: apiKey };

    const activeCount = Object.keys(state.sessionProviders).filter(function (k) {
      const o = state.sessionProviders[k];
      return o && (o.model || o.base_url || o.api_key);
    }).length;
    $("cfg-active-summary").textContent =
      activeCount > 0
        ? "Session overrides active for " + activeCount + " provider(s) (RAM only)"
        : "Using server environment defaults";
    updateProvidersUI(state.providers);
    toast("Session settings applied for " + pid + " (in-memory only).", "success");
  }

  function clearSessionConfig() {
    state.sessionProviders = {};
    $("cfg-model").value = "";
    $("cfg-base-url").value = "";
    $("cfg-api-key").value = "";
    $("cfg-active-summary").textContent = "Using server environment defaults";
    updateProvidersUI(state.providers);
    toast("Cleared all session credential overrides from RAM.", "success");
  }

  // ---------------------------------------------------------------------------
  // Contextual Sample Loader
  // ---------------------------------------------------------------------------
  function loadContextualSample() {
    if (state.activeView === "humanizer") {
      $("hum-input").value = SAMPLE_ACADEMIC_DRAFT;
      $("hum-locked-sentences").value = SAMPLE_LOCKED_SENTENCE;
      if (state.protectedTerms.indexOf("TRIPOD+AI") === -1) {
        state.protectedTerms.push("TRIPOD+AI");
        renderProtectedTermChips();
      }
      updateHumanizerCounters();
      updateLockedBadge();
      toast("Loaded sample draft with 1 SHA-256 lock and TRIPOD+AI pinned.", "success");
    } else if (state.activeView === "detector") {
      $("det-input").value = SAMPLE_ACADEMIC_DRAFT;
      updateDetectorCounters();
      toast("Loaded sample academic draft into AI Detector.", "success");
    } else if (state.activeView === "turnitin") {
      $("tii-source-text").value = SAMPLE_ACADEMIC_DRAFT;
      runTurnitinIngest({
        filename: "demo_turnitin_map.json",
        report_json: DEMO_TURNITIN_JSON,
        source_text: SAMPLE_ACADEMIC_DRAFT,
      });
    } else if (state.activeView === "grammar") {
      $("gram-input").value = SAMPLE_GRAMMAR_TEXT;
      toast("Loaded sample passage with academic & LaTeX defects.", "success");
    } else if (state.activeView === "similarity") {
      $("sim-draft").value = SAMPLE_SIM_DRAFT;
      clearEl($("sim-refs-container"));
      SAMPLE_SIM_REFS.forEach(function (r) {
        addReferenceBox(r.title, r.text);
      });
      toast("Loaded sample draft and 2 reference passages.", "success");
    } else if (state.activeView === "batch") {
      $("batch-format").value = "delimiter";
      $("batch-input").value = SAMPLE_BATCH_TEXT;
      updateBatchCount();
      toast("Loaded 3-item sample batch queue.", "success");
    } else {
      loadHistory();
      loadProviders();
      loadNeuralStatus();
    }
  }

  // ---------------------------------------------------------------------------
  // Drawer toggle helper (keeps 1280x720 clean by closing sibling drawers)
  // ---------------------------------------------------------------------------
  function toggleHumanizerDrawer(drawerId, btnId) {
    const allPairs = [
      ["locked-drawer", "btn-toggle-locked"],
      ["handoff-drawer", "btn-toggle-handoff"],
      ["checkpoints-drawer", "btn-toggle-checkpoints"],
    ];
    const target = $(drawerId);
    const willOpen = target.classList.contains("hidden");
    allPairs.forEach(function (pair) {
      const d = $(pair[0]);
      const b = $(pair[1]);
      if (d) d.classList.add("hidden");
      if (b) b.setAttribute("aria-expanded", "false");
    });
    if (willOpen) {
      target.classList.remove("hidden");
      $(btnId).setAttribute("aria-expanded", "true");
    }
  }

  // ---------------------------------------------------------------------------
  // Wire All Event Listeners (Zero inline onclick handlers!)
  // ---------------------------------------------------------------------------
  function bindEvents() {
    // Navigation
    document.querySelectorAll(".nav-item").forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchView(btn.dataset.view);
      });
    });

    $("btn-mobile-menu").addEventListener("click", function () {
      $("sidebar").classList.toggle("open");
    });

    $("btn-theme-toggle").addEventListener("click", function () {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
    });

    $("btn-load-sample").addEventListener("click", loadContextualSample);

    $("btn-clear-turnitin-map").addEventListener("click", function () {
      setActiveTurnitinMap(null);
      toast("Detached active Turnitin map from Humanizer.", "success");
    });

    // Humanizer controls & drawers
    $("hum-input").addEventListener("input", updateHumanizerCounters);
    $("hum-locked-sentences").addEventListener("input", updateLockedBadge);
    $("hum-provider").addEventListener("change", updateSidebarProviderLabel);

    $("btn-toggle-locked").addEventListener("click", function () {
      toggleHumanizerDrawer("locked-drawer", "btn-toggle-locked");
    });
    $("btn-close-locked").addEventListener("click", function () {
      $("locked-drawer").classList.add("hidden");
      $("btn-toggle-locked").setAttribute("aria-expanded", "false");
    });
    $("btn-clear-locked").addEventListener("click", function () {
      $("hum-locked-sentences").value = "";
      updateLockedBadge();
    });

    // Zero-API Handoff drawer (GAP-28b)
    $("btn-toggle-handoff").addEventListener("click", function () {
      toggleHumanizerDrawer("handoff-drawer", "btn-toggle-handoff");
    });
    $("btn-close-handoff").addEventListener("click", function () {
      $("handoff-drawer").classList.add("hidden");
      $("btn-toggle-handoff").setAttribute("aria-expanded", "false");
    });
    $("btn-handoff-prepare").addEventListener("click", runHandoffPrepare);
    $("btn-handoff-copy").addEventListener("click", async function () {
      const promptTxt = $("handoff-prompt-preview").value;
      if (!promptTxt) return;
      try {
        await copyToClipboard(promptTxt);
        toast("Copied frozen prompt to clipboard — paste into Claude, ChatGPT, Gemini, or Antigravity.", "success");
      } catch (err) {
        toast("Copy failed: " + err.message, "error");
      }
    });
    $("btn-handoff-verify").addEventListener("click", runHandoffVerify);

    // Session Checkpoints drawer (GAP-23)
    $("btn-toggle-checkpoints").addEventListener("click", function () {
      renderCheckpointsList();
      toggleHumanizerDrawer("checkpoints-drawer", "btn-toggle-checkpoints");
    });
    $("btn-close-checkpoints").addEventListener("click", function () {
      $("checkpoints-drawer").classList.add("hidden");
      $("btn-toggle-checkpoints").setAttribute("aria-expanded", "false");
    });
    $("btn-hum-save-checkpoint").addEventListener("click", saveCurrentCheckpoint);

    // Telemetry details toggle (keeps 1280x720 clean!)
    $("btn-toggle-telemetry-details").addEventListener("click", function () {
      const body = $("hum-telemetry-details");
      const open = body.classList.toggle("hidden") === false;
      $("btn-toggle-telemetry-details").setAttribute("aria-expanded", open ? "true" : "false");
      $("btn-toggle-telemetry-details").textContent = open ? "Details \u25B4" : "Details \u25BE";
    });

    // Pin Protected Terms (GAP-24)
    $("btn-hum-add-term").addEventListener("click", function () {
      const inp = $("hum-pin-term-input");
      addProtectedTerm(inp.value);
      inp.value = "";
    });
    $("hum-pin-term-input").addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        addProtectedTerm(ev.target.value);
        ev.target.value = "";
      }
    });
    $("btn-hum-pin-selection").addEventListener("click", function () {
      const ta = $("hum-input");
      const sel = ta.value.slice(ta.selectionStart || 0, ta.selectionEnd || 0).trim();
      if (!sel) {
        toast("Highlight a technical term or identifier in Source Draft first.", "info");
        return;
      }
      addProtectedTerm(sel);
    });

    $("btn-clear-docx").addEventListener("click", function () {
      state.uploadedDocx = null;
      updateDocxBadge();
      toast("Detached base .docx (future .docx exports will generate a clean document).", "info");
    });

    $("btn-hum-clear").addEventListener("click", function () {
      $("hum-input").value = "";
      state.uploadedDocx = null;
      updateDocxBadge();
      updateHumanizerCounters();
    });

    $("hum-file-input").addEventListener("change", async function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("hum-input"), {
          trackDocx: true,
          onLoaded: updateHumanizerCounters,
        });
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });

    // Drag-and-drop onto Humanizer input (supports .tex/.md/.txt/.docx)
    const humDrop = $("hum-dropzone");
    const humOverlay = $("hum-drop-overlay");
    humDrop.addEventListener("dragover", function (ev) {
      ev.preventDefault();
      humOverlay.classList.remove("hidden");
    });
    humDrop.addEventListener("dragleave", function (ev) {
      if (!humDrop.contains(ev.relatedTarget)) humOverlay.classList.add("hidden");
    });
    humDrop.addEventListener("drop", async function (ev) {
      ev.preventDefault();
      humOverlay.classList.add("hidden");
      const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("hum-input"), {
          trackDocx: true,
          onLoaded: updateHumanizerCounters,
        });
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Bidirectional Sync Scroll
    const inEl = $("hum-input");
    const outEl = $("hum-output");
    function syncScroll(source, target) {
      if (!$("hum-scroll-sync").checked || state.syncScrollLock) return;
      state.syncScrollLock = true;
      const srcRange = source.scrollHeight - source.clientHeight;
      const tgtRange = target.scrollHeight - target.clientHeight;
      if (srcRange > 0 && tgtRange > 0) {
        target.scrollTop = (source.scrollTop / srcRange) * tgtRange;
      }
      window.requestAnimationFrame(function () {
        state.syncScrollLock = false;
      });
    }
    inEl.addEventListener("scroll", function () {
      syncScroll(inEl, outEl);
    });
    outEl.addEventListener("scroll", function () {
      syncScroll(outEl, inEl);
    });

    // Output Diff vs Clean/Click mode
    document.querySelectorAll("#hum-output-pane .seg-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.outputMode = btn.dataset.outmode;
        document.querySelectorAll("#hum-output-pane .seg-btn").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
        $("wrap-show-deletions").classList.toggle("hidden", state.outputMode !== "diff");
        closeSentencePopover();
        renderHumanizerOutput();
      });
    });

    $("hum-show-deletions").addEventListener("change", renderHumanizerOutput);

    // Sentence Rewrite Popover controls (GAP-25)
    $("btn-sent-pop-close").addEventListener("click", closeSentencePopover);
    $("btn-sent-pop-regen").addEventListener("click", function () {
      if (!state.activeSentenceCtx) return;
      fetchSentenceAlternatives(state.activeSentenceCtx.index, state.activeSentenceCtx.text);
    });
    $("btn-sent-pop-lock").addEventListener("click", function () {
      if (!state.activeSentenceCtx) return;
      const cur = $("hum-locked-sentences").value.trim();
      const s = state.activeSentenceCtx.text.trim();
      if (s && cur.indexOf(s) === -1) {
        $("hum-locked-sentences").value = cur ? cur + "\n" + s : s;
        updateLockedBadge();
        toast("Sentence added to SHA-256 Clean Locks.", "success");
      } else {
        toast("Sentence is already locked.", "info");
      }
      closeSentencePopover();
    });
    $("btn-sent-pop-restore").addEventListener("click", function () {
      if (!state.activeSentenceCtx || !state.lastHumanize) return;
      const origSents = splitSentencesClient(state.lastHumanize.original_text || $("hum-input").value);
      const targetIdx = state.activeSentenceCtx.index;
      if (targetIdx < origSents.length) {
        const currentTxt = state.lastHumanize.humanized_text || "";
        const replaced = currentTxt.replace(state.activeSentenceCtx.text, origSents[targetIdx]);
        applySentenceReplacement(replaced, origSents[targetIdx]);
      } else {
        toast("Original sentence index could not be matched 1-to-1.", "info");
      }
    });

    $("btn-hum-run").addEventListener("click", function () {
      runHumanize(0);
    });
    $("btn-hum-rerun").addEventListener("click", function () {
      runHumanize(1);
    });
    $("btn-hum-scan").addEventListener("click", function () {
      const txt = $("hum-input").value.trim();
      if (!txt) {
        toast("Enter text first to scan for AI.", "error");
        return;
      }
      $("det-input").value = txt;
      updateDetectorCounters();
      switchView("detector");
      runDetect();
    });

    $("btn-hum-copy").addEventListener("click", async function () {
      if (!state.lastHumanize) return;
      try {
        await copyToClipboard(state.lastHumanize.humanized_text || "");
        toast("Copied humanized text to clipboard.", "success");
      } catch (err) {
        toast("Copy failed: " + err.message, "error");
      }
    });

    $("btn-hum-export-txt").addEventListener("click", function () {
      if (!state.lastHumanize) return;
      downloadFile("humanized_output.txt", state.lastHumanize.humanized_text || "", "text/plain;charset=utf-8");
    });
    $("btn-hum-export-tex").addEventListener("click", function () {
      if (!state.lastHumanize) return;
      downloadFile("humanized_output.tex", state.lastHumanize.humanized_text || "", "application/x-tex;charset=utf-8");
    });
    $("btn-hum-export-docx").addEventListener("click", runDocxExport);
    $("btn-hum-export-json").addEventListener("click", function () {
      if (!state.lastHumanize) return;
      downloadFile(
        "humanize_receipt.json",
        JSON.stringify(state.lastHumanize, null, 2),
        "application/json;charset=utf-8"
      );
    });

    // AI Detector events
    $("det-input").addEventListener("input", updateDetectorCounters);
    $("det-file-input").addEventListener("change", async function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("det-input"), { onLoaded: updateDetectorCounters });
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });
    document.querySelectorAll("[data-detmode]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.detectMode = btn.dataset.detmode;
        document.querySelectorAll("[data-detmode]").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
      });
    });
    $("btn-det-run").addEventListener("click", runDetect);
    $("btn-det-send-humanizer").addEventListener("click", function () {
      sendFlaggedDetectorSpansToHumanizer(false);
    });
    $("btn-det-humanize-now").addEventListener("click", function () {
      sendFlaggedDetectorSpansToHumanizer(true);
    });

    // Turnitin Studio events
    const tiiDrop = $("tii-dropzone");
    tiiDrop.addEventListener("dragover", function (ev) {
      ev.preventDefault();
      tiiDrop.classList.add("drag-over");
    });
    tiiDrop.addEventListener("dragleave", function () {
      tiiDrop.classList.remove("drag-over");
    });
    tiiDrop.addEventListener("drop", function (ev) {
      ev.preventDefault();
      tiiDrop.classList.remove("drag-over");
      const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      handleTurnitinFileSelection(file);
    });
    $("tii-file-input").addEventListener("change", function (ev) {
      const file = ev.target.files && ev.target.files[0];
      handleTurnitinFileSelection(file);
      ev.target.value = "";
    });
    $("tii-source-file").addEventListener("change", async function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("tii-source-text"));
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });
    $("btn-tii-ingest").addEventListener("click", function () {
      runTurnitinIngest(null);
    });
    $("btn-tii-demo").addEventListener("click", function () {
      runTurnitinIngest({
        filename: "demo_turnitin_map.json",
        report_json: DEMO_TURNITIN_JSON,
        source_text: $("tii-source-text").value.trim() || null,
      });
    });
    $("btn-tii-load-humanizer").addEventListener("click", loadTurnitinIntoHumanizer);

    document.querySelectorAll("#tii-filter-group .seg-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.turnitinFilter = btn.dataset.tiifilter;
        document.querySelectorAll("#tii-filter-group .seg-btn").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
        renderTurnitinSentenceList();
      });
    });

    // Grammar events (1-Click Apply Fix + Apply All + Undo + File Import, GAP-27)
    $("gram-file-input").addEventListener("change", async function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("gram-input"));
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });
    $("btn-gram-run").addEventListener("click", runGrammarCheck);
    $("btn-gram-fix-all").addEventListener("click", function () {
      applyGrammarFix(null);
    });
    $("btn-gram-undo").addEventListener("click", function () {
      if (state.grammarUndoStack.length === 0) return;
      const prev = state.grammarUndoStack.pop();
      $("gram-input").value = prev;
      updateGrammarUndoButton();
      runGrammarCheck();
      toast("Undid last grammar fix.", "info");
    });
    $("btn-gram-send-hum").addEventListener("click", function () {
      const txt = $("gram-input").value.trim();
      if (!txt) {
        toast("Enter text in Grammar Checker first.", "error");
        return;
      }
      $("hum-input").value = txt;
      updateHumanizerCounters();
      switchView("humanizer");
      toast("Copied text to Humanizer Studio.", "success");
    });

    // Similarity events (with file upload, GAP-27)
    $("sim-draft-file").addEventListener("change", async function (ev) {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        await loadManuscriptFile(file, $("sim-draft"));
      } catch (err) {
        toast(err.message, "error");
      }
      ev.target.value = "";
    });
    $("btn-sim-add-ref").addEventListener("click", function () {
      addReferenceBox("", "");
    });
    $("btn-sim-run").addEventListener("click", runSimilarityCheck);

    // Batch events
    $("batch-input").addEventListener("input", updateBatchCount);
    $("batch-format").addEventListener("change", updateBatchCount);
    $("btn-batch-run").addEventListener("click", runBatchQueue);
    $("btn-batch-download").addEventListener("click", function () {
      if (!state.lastBatch) return;
      downloadFile(
        "batch_report.json",
        JSON.stringify(state.lastBatch, null, 2),
        "application/json;charset=utf-8"
      );
    });

    // History & Provider settings events
    let searchTimer = null;
    $("hist-search").addEventListener("input", function () {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(loadHistory, 220);
    });
    $("hist-tool-filter").addEventListener("change", loadHistory);
    $("hist-pinned-only").addEventListener("change", loadHistory);
    $("btn-hist-refresh").addEventListener("click", loadHistory);
    $("btn-providers-refresh").addEventListener("click", function () {
      loadProviders();
      loadNeuralStatus();
    });
    $("cfg-provider").addEventListener("change", function () {
      const ov = state.sessionProviders[$("cfg-provider").value] || {};
      $("cfg-model").value = ov.model || "";
      $("cfg-base-url").value = ov.base_url || "";
      $("cfg-api-key").value = ov.api_key || "";
    });
    $("btn-cfg-apply").addEventListener("click", applySessionConfig);
    $("btn-cfg-clear").addEventListener("click", clearSessionConfig);
  }

  // ---------------------------------------------------------------------------
  // Init
  // ---------------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initResizableLayout();
    addReferenceBox("Reference #1", "");
    bindEvents();
    updateHumanizerCounters();
    updateDetectorCounters();
    updateLockedBadge();
    updateBatchCount();
    updateDraftCheckpointBadge();
    checkHealthAndBootstrap();
  });
})();
