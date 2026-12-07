(function () {
  "use strict";

  const UI_CONFIG = {
    QRE_BETA_MIN: 0.5,
    QRE_BETA_MAX: 20.0,
    QRE_BETA_DEFAULT: 4.0,
    QRE_BETA_STEP: 0.5,
    SP_MAX_PER_STAT: 32,
    SP_TOTAL_BUDGET: 66,
    DEFAULT_LEAD_PAIRS: 225,
    DEFAULT_MODES_PER_CELL: 36,
  };

  const UI_ICONS = {
    check: '<svg class="ui-ico" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>',
    alert: '<svg class="ui-ico" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" x2="12" y1="9" y2="13"/><line x1="12" x2="12.01" y1="17" y2="17"/></svg>',
    refresh: '<svg class="ui-ico" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/></svg>',
    download: '<svg class="ui-ico" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>',
    close: '<svg class="ui-ico" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" x2="6" y1="6" y2="18"/><line x1="6" x2="18" y1="6" y2="18"/></svg>',
    dot: '<svg class="ui-ico" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="6"/></svg>',
  };

  function normalizeTeamFolderSlug(raw) {
    const clean = String(raw || "")
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return clean;
  }

  const state = {
    app: null,
    activeStep: "home",
    activeCoachTab: "advice",
    lang: localStorage.getItem("porygon_lang") || "es",
    style: localStorage.getItem("porygon_style") || "vgc",
    activeRegulation: "reg_md",
    showdownNicknames: "",
    qreBeta: Math.max(
      UI_CONFIG.QRE_BETA_MIN,
      Math.min(UI_CONFIG.QRE_BETA_MAX, Number(localStorage.getItem("porygon_qre_beta")) || UI_CONFIG.QRE_BETA_DEFAULT)
    ),
    qreFormulaOpen: false,
    rawReplayText: "",
    bo1Replay: null, // { filename, raw_input } — strictly 1-game native Bo1 CTS state
    pendingPovPayload: null, // { mode, raw_input, filename, replays, detected_players }
    bo3Replays: [],
    bo3GamesMeta: [],
    activeGameIndex: 0,
    bo3TurnCache: {},
    previewData: null,
    selectedRosterId: { t1: null, t2: null },
    searchQuery: { t1: "", t2: "" },
    t1Validation: null,
    t2Validation: null,
    t2Inference: null,
    t2UserSpreads: {},
    coachMatchMode: "bo1_cts", // "bo1_cts" | "bo3_ots"
    t2CtsVisualEdit: true,
    t2CtsDirty: false,
    catalogOptions: null,
    analyticsModeFilter: "all",
    currentTurn: 1,
    turnResults: {},
    llmCommentsByTurn: {},
    llmMeta: null,
    llmStatus: null,
    llmEndpoint: "",
    llmModel: "",
    llmAutoComment: true,
    llmGeneratingAll: false,
    llmGeneratingTurn: null,
    selectedAnalyticsMatch: null,
    analyticsMatchTurns: null,
    analyticsTurnFilter: "all",
    pipelineLogs: [],
    matchSummary: null,
    activeStream: null,
    autoPausedTurns: {},
    playerPaused: true,
    jsErrors: [],
    lastBugReport: null,
    tdbExpandedIds: new Set(),
    teamAnalyzer: {
      usePaste: false,
      useMega: true,
      topN: 20,
      data: null,
      loading: false,
      token: null,
    },
    prep: {
      kind: "speed_tiers",
      topN: 50,
      usePaste: false,
      token: null,
      filename: "",
      generating: false,
      meta: null,
    },
    leadLab: {
      t1UsePaste: false,
      t2Mode: "full", // "full" | "scout"
      t2UsePaste: false,
      expandedSets: { t1: false, t2: false },
      scoutReplays: [],
      t2Inference: null,
      t2UserSpreads: {},
      running: false,
      activeStream: null,
      jobId: null,
      jobMeta: null,
      result: null,
      selectedLead1: null,
      selectedLead2: null,
      selectedBench1: 0,
      selectedBench2: 0,
      deepAudit: null,
      deepAuditReqSeq: 0,
      playbookMode: "by_mine", // "by_mine" (1 Own Lead vs Top Opp Leads) | "by_opp" (1 Opp Lead vs Top Own Leads)
      playbookSelectedIdx: null,
      batchAuditsByKey: {},
      vaultOpen: false,
      vaultRuns: [],
      vaultTotal: 0,
      vaultT1Teams: [],
      vaultFilterAdv: "",
      vaultFilterT1: "",
      vaultSearch: "",
      cacheHit: null,
      cachedDeepAuditKeys: new Set(),
      currentMatchupHash: "",
      lookupTimer: null,
    },
  };

  const STAT_KEYS = ["hp", "atk", "def", "spa", "spd", "spe"];
  const STAT_LABELS = { hp: "HP", atk: "Atk", def: "Def", spa: "SpA", spd: "SpD", spe: "Spe" };
  const NATURE_MODS = {
    Lonely: ["atk", "def"], Brave: ["atk", "spe"], Adamant: ["atk", "spa"], Naughty: ["atk", "spd"],
    Bold: ["def", "atk"], Relaxed: ["def", "spe"], Impish: ["def", "spa"], Lax: ["def", "spd"],
    Timid: ["spe", "atk"], Hasty: ["spe", "def"], Jolly: ["spe", "spa"], Naive: ["spe", "spd"],
    Modest: ["spa", "atk"], Mild: ["spa", "def"], Quiet: ["spa", "spe"], Rash: ["spa", "spd"],
    Calm: ["spd", "atk"], Gentle: ["spd", "def"], Sassy: ["spd", "spe"], Careful: ["spd", "spa"],
  };

  function getNatureDelta(natureName, statKey) {
    const pair = NATURE_MODS[natureName || ""];
    if (!pair) return 0;
    if (pair[0] === statKey) return 1;
    if (pair[1] === statKey) return -1;
    return 0;
  }

  function calcChampionsL50Stat(statKey, baseVal, spVal, natureName) {
    const b = Number(baseVal || 80);
    const sp = Number(spVal || 0);
    if (statKey === "hp") return b + sp + 75;
    const d = getNatureDelta(natureName, statKey);
    const mult = d > 0 ? 1.1 : d < 0 ? 0.9 : 1.0;
    return Math.floor((b + sp + 20) * mult);
  }

  window.addEventListener("error", (ev) => {
    if (ev && ev.message) state.jsErrors.push(`${ev.message} (${ev.lineno || 0})`);
  });
  window.addEventListener("unhandledrejection", (ev) => {
    if (ev && ev.reason) state.jsErrors.push(`PromiseRejection: ${String(ev.reason)}`);
  });

  const $ = (id) => document.getElementById(id);

  function profileKey() {
    return `${state.lang}_${state.style}`;
  }

  function normStr(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/[^a-z0-9]/g, "");
  }

  // Exact Logit Quantal Response Equilibrium (LQRE) fixed-point solver matching
  // `src/engine/solver/game_theory.py:solve_quantal_response` (< 0.5 ms in browser).
  function _stableSoftmax(logits) {
    let maxVal = -Infinity;
    for (let i = 0; i < logits.length; i += 1) {
      if (logits[i] > maxVal) maxVal = logits[i];
    }
    const exps = new Float64Array(logits.length);
    let sum = 0.0;
    for (let i = 0; i < logits.length; i += 1) {
      const e = Math.exp(Math.max(-500.0, Math.min(500.0, logits[i] - maxVal)));
      exps[i] = e;
      sum += e;
    }
    const denom = sum > 0.0 ? sum : 1.0;
    for (let i = 0; i < logits.length; i += 1) exps[i] /= denom;
    return exps;
  }

  function solveLogitQreClient(U, betaRaw, maxIter, damping, tol) {
    const M = (U && U.length) || 0;
    const N = M > 0 && U[0] ? U[0].length : 0;
    if (M === 0 || N === 0) return { p: [], q: [], expected_value: 0.0 };
    const beta = Math.max(0.01, Number(betaRaw || 4.0));
    const iters = maxIter || 250;
    const alpha = damping || 0.35;
    const eps = tol || 1e-7;
    let p = new Float64Array(M);
    let q = new Float64Array(N);
    for (let i = 0; i < M; i += 1) p[i] = 1.0 / M;
    for (let j = 0; j < N; j += 1) q[j] = 1.0 / N;

    const pU = new Float64Array(N);
    const Uq = new Float64Array(M);
    for (let it = 0; it < iters; it += 1) {
      for (let j = 0; j < N; j += 1) {
        let acc = 0.0;
        for (let i = 0; i < M; i += 1) acc += p[i] * U[i][j];
        pU[j] = -beta * acc;
      }
      const qTarget = _stableSoftmax(pU);
      const qNext = new Float64Array(N);
      for (let j = 0; j < N; j += 1) qNext[j] = (1.0 - alpha) * q[j] + alpha * qTarget[j];

      for (let i = 0; i < M; i += 1) {
        let acc = 0.0;
        const row = U[i];
        for (let j = 0; j < N; j += 1) acc += row[j] * qNext[j];
        Uq[i] = beta * acc;
      }
      const pTarget = _stableSoftmax(Uq);
      const pNext = new Float64Array(M);
      let diff = 0.0;
      for (let i = 0; i < M; i += 1) {
        pNext[i] = (1.0 - alpha) * p[i] + alpha * pTarget[i];
        diff = Math.max(diff, Math.abs(pNext[i] - p[i]));
      }
      for (let j = 0; j < N; j += 1) {
        diff = Math.max(diff, Math.abs(qNext[j] - q[j]));
      }
      p = pNext;
      q = qNext;
      if (diff < eps) break;
    }

    let ev = 0.0;
    for (let i = 0; i < M; i += 1) {
      const row = U[i];
      for (let j = 0; j < N; j += 1) ev += p[i] * row[j] * q[j];
    }
    return { p: Array.from(p), q: Array.from(q), expected_value: ev };
  }
  window.__porygonSolveLogitQre = solveLogitQreClient;

  function getTurnLiveQre(data) {
    if (!data || !data.qre_matrix || !data.qre_matrix.U || !data.qre_matrix.U.length) return null;
    if (data._cachedQreBeta === state.qreBeta && data._cachedQreRes) return data._cachedQreRes;
    const res = solveLogitQreClient(data.qre_matrix.U, state.qreBeta);
    data._cachedQreBeta = state.qreBeta;
    data._cachedQreRes = res;
    return res;
  }

  function getLeadLabLiveQre(res) {
    if (!res || !res.payoff_matrix || !res.payoff_matrix.length) return null;
    if (res._cachedQreBeta === state.qreBeta && res._cachedQreRes) return res._cachedQreRes;
    const qRes = solveLogitQreClient(res.payoff_matrix, state.qreBeta, 180, 0.35, 1e-6);
    res._cachedQreBeta = state.qreBeta;
    res._cachedQreRes = qRes;
    return qRes;
  }

  function renderQreBetaControlHtml(scope) {
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const beta = state.qreBeta;
    const presets = isSci
      ? [
          { v: 1.0, lbl: "β=1.0" },
          { v: 4.0, lbl: "β=4.0" },
          { v: 8.0, lbl: "β=8.0" },
          { v: 16.0, lbl: "β=16.0" },
        ]
      : isEs
        ? [
            { v: 1.0, lbl: "Casual (1)" },
            { v: 4.0, lbl: "Ladder (4)" },
            { v: 8.0, lbl: "Top Cut (8)" },
            { v: 16.0, lbl: "Óptimo (16)" },
          ]
        : [
            { v: 1.0, lbl: "Casual (1)" },
            { v: 4.0, lbl: "Ladder (4)" },
            { v: 8.0, lbl: "Top Cut (8)" },
            { v: 16.0, lbl: "Optimal (16)" },
          ];
    const presetBtns = presets
      .map(
        (pr) =>
          `<button type="button" class="qre-preset-btn ${Math.abs(beta - pr.v) < 0.25 ? "active" : ""}" data-qre-preset="${pr.v}">${escapeHtml(pr.lbl)}</button>`
      )
      .join("");

    const titleLbl = isSci
      ? (isEs ? "LQRE Racionalidad (β):" : "LQRE Rationality (β):")
      : (isEs ? "Nivel del rival humano:" : "Human rival precision:");
    const valLbl = formatQreBetaValueLabel(beta);
    const helpBtnLbl = isSci
      ? (isEs ? "? Fórmula LQRE" : "? LQRE Formula")
      : (isEs ? "? ¿Cómo funciona?" : "? How it works");

    const formulaBody = isSci
      ? isEs
        ? `<div class="qre-formula-math">pᵢ ∝ exp(+β · Σⱼ Uᵢⱼ qⱼ) &nbsp;|&nbsp; qⱼ ∝ exp(−β · Σᵢ pᵢ Uᵢⱼ)</div>
           <div><strong>Interpretación LQRE:</strong> β &gt; 0 es la inversa de temperatura de racionalidad acotada. Cuando <strong>β → 0</strong> ambos jugadores eligen casi al azar (uniforme); con <strong>β ≈ 4</strong> modela errores humanos típicos de ladder; cuando <strong>β → ∞</strong> converge al Equilibrio de Nash exacto sin ruido.</div>`
        : `<div class="qre-formula-math">pᵢ ∝ exp(+β · Σⱼ Uᵢⱼ qⱼ) &nbsp;|&nbsp; qⱼ ∝ exp(−β · Σᵢ pᵢ Uᵢⱼ)</div>
           <div><strong>LQRE Interpretation:</strong> β &gt; 0 is the bounded-rationality inverse temperature. As <strong>β → 0</strong> play approaches uniform random; <strong>β ≈ 4</strong> models strong ladder human error; as <strong>β → ∞</strong> probabilities converge toward exact zero-noise Nash Equilibrium.</div>`
      : isEs
        ? `<div><strong>¿Cómo leer la Probabilidad Humana?</strong> Este control ajusta qué tan disciplinado es tu rival. Un valor <strong>bajo (1–2)</strong> asume un rival de ladder que hace clics arriesgados o impredecibles; <strong>4</strong> refleja juego competitivo estándar; <strong>8–16</strong> refleja un jugador de Regional Top Cut que casi siempre encuentra las mejores respuestas del turno.</div>`
        : `<div><strong>How to read Human Likeliness:</strong> This slider adjusts how disciplined your opponent is. A <strong>low setting (1–2)</strong> models an unpredictable ladder opponent taking wild reads; <strong>4</strong> models solid competitive play; <strong>8–16</strong> models a Regional Top Cut specialist who almost always clicks the strongest turn responses.</div>`;

    return `<div class="qre-beta-bar" data-qre-scope="${escapeHtml(scope)}">
      <div class="qre-beta-top">
        <div class="qre-beta-slider-wrap">
          <strong style="font-size:11px;white-space:nowrap">${escapeHtml(titleLbl)}</strong>
          <input class="qre-beta-slider" type="range" min="${UI_CONFIG.QRE_BETA_MIN}" max="${UI_CONFIG.QRE_BETA_MAX}" step="${UI_CONFIG.QRE_BETA_STEP}" value="${beta.toFixed(1)}" aria-label="${escapeHtml(titleLbl)}" />
          <span class="qre-beta-val">${escapeHtml(valLbl)}</span>
        </div>
        <div class="qre-presets">
          ${presetBtns}
          <button type="button" class="btn btn-ghost btn-xs qre-help-toggle">${escapeHtml(helpBtnLbl)}</button>
        </div>
      </div>
      <div class="qre-formula-card" style="display:${state.qreFormulaOpen ? "block" : "none"}">${formulaBody}</div>
    </div>`;
  }

  function formatQreBetaValueLabel(beta) {
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    if (isSci) return `β = ${beta.toFixed(1)}`;
    if (beta <= 2.0) return `Casual (${beta.toFixed(1)})`;
    if (beta <= 5.5) return `Ladder (${beta.toFixed(1)})`;
    if (beta <= 11.0) return `Top Cut (${beta.toFixed(1)})`;
    return isEs ? `Élite (${beta.toFixed(1)})` : `Elite (${beta.toFixed(1)})`;
  }

  function syncQreBetaBarInPlace(rootEl, beta) {
    if (!rootEl) return;
    const slider = rootEl.querySelector(".qre-beta-slider");
    if (slider && document.activeElement !== slider) {
      slider.value = beta.toFixed(1);
    }
    const valEl = rootEl.querySelector(".qre-beta-val");
    if (valEl) {
      valEl.textContent = formatQreBetaValueLabel(beta);
    }
    rootEl.querySelectorAll(".qre-preset-btn").forEach((btn) => {
      const pv = Number(btn.dataset.qrePreset) || UI_CONFIG.QRE_BETA_DEFAULT;
      btn.classList.toggle("active", Math.abs(beta - pv) < 0.25);
    });
  }

  let _qreRafId = 0;

  function bindQreBetaControl(rootEl, onChange) {
    if (!rootEl) return;
    const slider = rootEl.querySelector(".qre-beta-slider");
    if (slider) {
      slider.addEventListener("input", () => {
        const nextVal = Math.max(
          UI_CONFIG.QRE_BETA_MIN,
          Math.min(UI_CONFIG.QRE_BETA_MAX, Number(slider.value) || UI_CONFIG.QRE_BETA_DEFAULT)
        );
        state.qreBeta = nextVal;
        syncQreBetaBarInPlace(rootEl, nextVal);
        if (_qreRafId) cancelAnimationFrame(_qreRafId);
        _qreRafId = requestAnimationFrame(() => {
          _qreRafId = 0;
          onChange({ fromDrag: true });
        });
      });
      slider.addEventListener("change", () => {
        const nextVal = Math.max(
          UI_CONFIG.QRE_BETA_MIN,
          Math.min(UI_CONFIG.QRE_BETA_MAX, Number(slider.value) || UI_CONFIG.QRE_BETA_DEFAULT)
        );
        state.qreBeta = nextVal;
        localStorage.setItem("porygon_qre_beta", String(nextVal));
        syncQreBetaBarInPlace(rootEl, nextVal);
        onChange({ fromDrag: true });
      });
    }
    rootEl.querySelectorAll(".qre-preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextVal = Math.max(
          UI_CONFIG.QRE_BETA_MIN,
          Math.min(UI_CONFIG.QRE_BETA_MAX, Number(btn.dataset.qrePreset) || UI_CONFIG.QRE_BETA_DEFAULT)
        );
        state.qreBeta = nextVal;
        localStorage.setItem("porygon_qre_beta", String(nextVal));
        syncQreBetaBarInPlace(rootEl, nextVal);
        onChange({ fromDrag: false });
      });
    });
    const toggle = rootEl.querySelector(".qre-help-toggle");
    if (toggle) {
      toggle.addEventListener("click", () => {
        state.qreFormulaOpen = !state.qreFormulaOpen;
        const card = rootEl.querySelector(".qre-formula-card");
        if (card) {
          card.style.display = state.qreFormulaOpen ? "block" : "none";
        } else {
          onChange({ fromDrag: false });
        }
      });
    }
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function spritePairHtml(spriteUrl, itemSpriteUrl, speciesName, itemName) {
    const monImg = spriteUrl
      ? `<img class="mon-sprite" src="${escapeHtml(spriteUrl)}" alt="${escapeHtml(speciesName)}" loading="lazy" />`
      : "";
    const itemImg = itemSpriteUrl
      ? `<img class="item-sprite" src="${escapeHtml(itemSpriteUrl)}" title="${escapeHtml(itemName || "")}" alt="${escapeHtml(itemName || "")}" loading="lazy" />`
      : "";
    return `<span class="sprite-pair">${monImg}${itemImg}</span>`;
  }

  const MOVE_TYPE_COLORS = {
    Normal: ["#64748b", "rgba(148,163,184,0.22)", "rgba(148,163,184,0.45)"],
    Fire: ["#f97316", "rgba(249,115,22,0.20)", "rgba(251,146,60,0.50)"],
    Water: ["#38bdf8", "rgba(56,189,248,0.20)", "rgba(56,189,248,0.50)"],
    Grass: ["#4ade80", "rgba(74,222,128,0.20)", "rgba(74,222,128,0.50)"],
    Electric: ["#facc15", "rgba(250,204,21,0.20)", "rgba(250,204,21,0.50)"],
    Ice: ["#67e8f9", "rgba(103,232,249,0.20)", "rgba(103,232,249,0.50)"],
    Fighting: ["#ef4444", "rgba(239,68,68,0.20)", "rgba(248,113,113,0.50)"],
    Poison: ["#c084fc", "rgba(192,132,252,0.20)", "rgba(192,132,252,0.50)"],
    Ground: ["#d97706", "rgba(217,119,6,0.22)", "rgba(245,158,11,0.50)"],
    Flying: ["#7dd3fc", "rgba(125,211,252,0.20)", "rgba(125,211,252,0.48)"],
    Psychic: ["#f472b6", "rgba(244,114,182,0.20)", "rgba(244,114,182,0.50)"],
    Bug: ["#a3e635", "rgba(163,230,53,0.20)", "rgba(163,230,53,0.48)"],
    Rock: ["#b45309", "rgba(180,83,9,0.24)", "rgba(217,119,6,0.52)"],
    Ghost: ["#818cf8", "rgba(129,140,248,0.22)", "rgba(129,140,248,0.50)"],
    Dragon: ["#6366f1", "rgba(99,102,241,0.24)", "rgba(129,140,248,0.55)"],
    Dark: ["#94a3b8", "rgba(51,65,85,0.45)", "rgba(148,163,184,0.45)"],
    Steel: ["#cbd5e1", "rgba(148,163,184,0.24)", "rgba(203,213,225,0.50)"],
    Fairy: ["#f9a8d4", "rgba(249,168,212,0.20)", "rgba(244,114,182,0.50)"],
  };

  function _normalizeMonMoves(mon) {
    const raw = (mon && mon.moves) || [];
    return raw.slice(0, 4).map((mv) =>
      typeof mv === "string"
        ? { name: mv, type: "Normal" }
        : { name: String(mv.name || ""), type: String(mv.type || "Normal") }
    );
  }

  function renderGraphicalMonStripHtml(mons, opts = {}) {
    const isEs = state.lang === "es";
    const toggleAttr = opts.toggleAttr || "";
    return `<div class="gfx-mon-strip">${(mons || [])
      .map((m) => {
        const moves = _normalizeMonMoves(m);
        const moveNames = moves.map((x) => x.name).filter(Boolean);
        const tipParts = [
          m.species + (m.item ? ` @ ${m.item}` : ""),
          [m.ability, m.nature].filter(Boolean).join(" · "),
          moveNames.length ? moveNames.join(" / ") : "",
          m.sp_summary || "",
        ].filter(Boolean);
        const pipsHtml = moves.length
          ? `<div class="gfx-move-pips">${moves
              .map((mv) => {
                const pal = MOVE_TYPE_COLORS[mv.type] || MOVE_TYPE_COLORS.Normal;
                return `<span class="gfx-move-pip" style="background:${pal[0]}" title="${escapeHtml(mv.name)} (${escapeHtml(mv.type)})"></span>`;
              })
              .join("")}</div>`
          : "";
        const subTxt = m.item || m.ability || (isEs ? "Sin objeto" : "No item");
        return `<button type="button" class="gfx-mon-tile" ${toggleAttr} title="${escapeHtml(tipParts.join("\n"))}">
          ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.species, m.item)}
          <div class="gfx-mon-meta">
            <span class="gfx-mon-name">${escapeHtml(m.species)}</span>
            <span class="gfx-mon-item">${escapeHtml(subTxt)}</span>
            ${pipsHtml}
          </div>
        </button>`;
      })
      .join("")}</div>`;
  }

  function renderGraphicalOtsSheetHtml(mons, isEs) {
    return `<div class="gfx-ots-grid">${(mons || [])
      .map((m) => {
        const moves = _normalizeMonMoves(m);
        const subMeta = [m.ability, m.nature, m.sp_summary].filter(Boolean).join(" · ");
        const movesHtml = moves.length
          ? `<div class="gfx-ots-moves">${moves
              .map((mv) => {
                const pal = MOVE_TYPE_COLORS[mv.type] || MOVE_TYPE_COLORS.Normal;
                return `<span class="gfx-move-pill" style="background:${pal[1]};border-color:${pal[2]}" title="${escapeHtml(mv.name)} (${escapeHtml(mv.type)})">${escapeHtml(mv.name)}</span>`;
              })
              .join("")}</div>`
          : `<div class="muted-xs">${isEs ? "Sin movimientos registrados" : "No moves recorded"}</div>`;
        return `<div class="gfx-ots-card">
          <div class="gfx-ots-head">
            ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.species, m.item)}
            <div class="gfx-ots-id">
              <div class="gfx-ots-species">
                <span>${escapeHtml(m.species)}</span>
                ${m.item ? `<span class="gfx-ots-item-tag">${escapeHtml(m.item)}</span>` : ""}
              </div>
              <div class="gfx-ots-sub" title="${escapeHtml(subMeta)}">${escapeHtml(subMeta || (isEs ? "OTS básico" : "Basic OTS"))}</div>
            </div>
          </div>
          ${movesHtml}
        </div>`;
      })
      .join("")}</div>`;
  }

  function getTermInfo(termKey, fallbackLabel, useShort) {
    const termRoot = (state.app && state.app.terminology) || {};
    const terms = termRoot.terms || {};
    const aliases = termRoot.aliases || {};
    const canon = terms[termKey] ? termKey : aliases[termKey] || termKey;
    const byLang = terms[canon] && terms[canon][state.lang];
    const entry = byLang && byLang[state.style];
    if (!entry) {
      return { label: fallbackLabel || termKey, tooltip: "" };
    }
    return {
      label: (useShort ? entry.short : entry.label) || entry.label || fallbackLabel || termKey,
      tooltip: entry.desc || "",
    };
  }

  function postToShowdown(payload) {
    const frame = $("showdown-iframe");
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage(payload, "*");
    }
  }

  // -------------------------------------------------------------------------
  // Navigation & Full 4-Mode Translation (ES/EN x VGC/Scientific)
  // -------------------------------------------------------------------------
  function setStep(stepName) {
    state.activeStep = stepName;
    ["home", "setup", "pipeline", "review", "prep", "lead-lab", "analytics", "team-analyzer", "team-db"].forEach((s) => {
      const view = $(`view-${s}`);
      if (view) view.classList.toggle("active", s === stepName);
    });
    ["setup", "pipeline", "review"].forEach((s) => {
      const btn = $(`nav-step-${s}`);
      if (btn) btn.classList.toggle("active", s === stepName);
    });
    const bo3Sub = $("bo3-stepper-bar");
    const isBo3 = stepName === "setup" || stepName === "pipeline" || stepName === "review";
    if (bo3Sub) bo3Sub.style.display = isBo3 ? "block" : "none";

    // Sync topbar Quick Tool Switcher active pill & brand Home highlight
    const activeHubKey =
      stepName === "home"
        ? "home"
        : isBo3
          ? "bo3"
          : stepName === "lead-lab"
            ? "lead-lab"
            : stepName === "analytics"
              ? "analytics"
              : stepName === "team-analyzer"
                ? "team-analyzer"
                : stepName === "team-db"
                  ? "team-db"
                  : stepName === "prep"
                    ? (state.prep.kind === "damage_matrix" ? "damage" : "speed")
                    : "home";
    if ($("btn-go-home")) $("btn-go-home").classList.toggle("active", activeHubKey === "home");
    ["speed", "damage", "bo3", "lead-lab", "analytics", "team-analyzer", "team-db"].forEach((k) => {
      const pill = $(`nav-hub-${k}`);
      if (pill) pill.classList.toggle("active", k === activeHubKey);
    });
    if (stepName === "home") {
      refreshTrainingProgress();
    }
    if (stepName === "review") {
      requestAnimationFrame(syncCoachPanelHeight);
    }
  }

  const COACH_TABS = ["advice", "details", "matrix", "board", "graph", "telemetry"];

  function syncCoachPanelHeight() {
    const playerPanel = $("review-player-panel");
    const coachPanel = $("review-coach-panel");
    if (!playerPanel || !coachPanel) return;
    if (window.innerWidth <= 1100) {
      coachPanel.style.height = "";
      return;
    }
    const h = playerPanel.offsetHeight;
    if (h > 200) {
      coachPanel.style.height = `${h}px`;
    }
  }

  function setCoachTab(tabName) {
    state.activeCoachTab = COACH_TABS.includes(tabName) ? tabName : "advice";
    COACH_TABS.forEach((t) => {
      const btn = $(`tab-btn-${t}`);
      if (btn) btn.classList.toggle("active", t === state.activeCoachTab);
    });
    if (state.turnResults[state.currentTurn]) {
      renderTurnPanel(state.turnResults[state.currentTurn]);
    }
    syncCoachPanelHeight();
  }

  function updateKOptions() {
    const sel = $("setup-k-select");
    if (!sel) return;
    const isEs = state.lang === "es";
    const isCpu = state.app && state.app.device_type === "cpu";
    const curVal = sel.value || String((state.app && state.app.recommended_k) || 128);
    const opts = isCpu
      ? [
          { v: "32", es: "Rápido CPU (K=32 · ~3–6s/turno)", en: "CPU Fast (K=32 · ~3–6s/turn)" },
          { v: "64", es: "Balanceado CPU (K=64 · recomendado)", en: "CPU Balanced (K=64 · recommended)" },
          { v: "128", es: "Alto CPU (K=128 · más lento)", en: "CPU High (K=128 · slower)" },
          { v: "256", es: "Torneo (K=256 · muy lento en CPU)", en: "Tournament (K=256 · very slow on CPU)" },
        ]
      : [
          { v: "64", es: "Rápido (K=64 · ~1–2s/turno)", en: "Fast (K=64 · ~1–2s/turn)" },
          { v: "128", es: "Balanceado (K=128 · recomendado)", en: "Balanced (K=128 · recommended)" },
          { v: "256", es: "Torneo (K=256 · ~8–12s/turno)", en: "Tournament (K=256 · ~8–12s/turn)" },
          { v: "512", es: "Profundo (K=512 · ~25–35s/turno)", en: "Deep (K=512 · ~25–35s/turn)" },
        ];
    sel.innerHTML = opts
      .map((o) => `<option value="${o.v}">${escapeHtml(isEs ? o.es : o.en)}</option>`)
      .join("");
    if (opts.some((o) => o.v === curVal)) {
      sel.value = curVal;
    } else {
      sel.value = String((state.app && state.app.recommended_k) || 128);
    }
  }

  function updatePlayPauseButton() {
    const btn = $("btn-play-pause");
    if (!btn) return;
    const isEs = state.lang === "es";
    if (state.playerPaused) {
      btn.innerHTML = `<svg width="11" height="11" viewBox="0 0 12 12" fill="currentColor" style="vertical-align:-1px;margin-right:4px" aria-hidden="true"><polygon points="2,1 11,6 2,11"/></svg>${isEs ? "Reproducir" : "Play"}`;
    } else {
      btn.innerHTML = `<svg width="11" height="11" viewBox="0 0 12 12" fill="currentColor" style="vertical-align:-1px;margin-right:4px" aria-hidden="true"><rect x="2" y="1" width="3" height="10"/><rect x="7" y="1" width="3" height="10"/></svg>${isEs ? "Pausar" : "Pause"}`;
    }
  }

  function applyAllTranslations() {
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const homeRegLabel = (state.activeRegulation || "reg_md") === "reg_mc" ? "Regulation M-C" : "Regulation M-D";
    const regShortLabel = (state.activeRegulation || "reg_md") === "reg_mc" ? "REG M-C" : "REG M-D";
    document.documentElement.lang = isEs ? "es" : "en";

    $("btn-lang-es").classList.toggle("active", isEs);
    $("btn-lang-en").classList.toggle("active", !isEs);
    $("btn-style-vgc").classList.toggle("active", !isSci);
    $("btn-style-sci").classList.toggle("active", isSci);
    $("btn-style-sci").textContent = isEs ? "Científico" : "Scientific";
    if ($("lbl-brand-sub")) $("lbl-brand-sub").textContent = `${regShortLabel} · TENSOR CORE`;
    if ($("btn-go-home")) {
      $("btn-go-home").title = isEs
        ? "Volver al Command Hub de Coach Porygon VGC"
        : "Back to Coach Porygon VGC Command Hub";
    }

    $("lbl-step-1").textContent = isEs ? "Partida y Equipos" : "Match & Teams";
    $("lbl-step-2").textContent = isEs ? "Ejecución" : "Pipeline";
    $("lbl-step-3").textContent = isEs ? "Revisión" : "Review";

    const isBo1Mode = state.coachMatchMode === "bo1_cts";
    if ($("lbl-mode-bo1-kicker")) $("lbl-mode-bo1-kicker").textContent = isEs ? "LADDER / PRÁCTICA" : "LADDER / PRACTICE";
    if ($("lbl-mode-bo1-title")) $("lbl-mode-bo1-title").textContent = isEs ? "Bo1 Closed Sheet (Sin OTS)" : "Bo1 Closed Sheet (CTS)";
    if ($("lbl-mode-bo1-desc")) {
      $("lbl-mode-bo1-desc").textContent = isEs
        ? "1 replay · Infiere y edita objetos, habilidades, movimientos y 66-SP del rival."
        : "1 replay · Infers and lets you edit opponent items, abilities, moves, and 66-SP.";
    }
    if ($("lbl-mode-bo3-kicker")) $("lbl-mode-bo3-kicker").textContent = isEs ? "TORNEO / SERIE" : "TOURNAMENT / SERIES";
    if ($("lbl-mode-bo3-title")) $("lbl-mode-bo3-title").textContent = isEs ? "Bo3 Open Sheet (Con OTS)" : "Bo3 Open Sheet (OTS)";
    if ($("lbl-mode-bo3-desc")) {
      $("lbl-mode-bo3-desc").textContent = isEs
        ? "1 a 3 replays (G1–G3) · Acota el 66-SP rival sobre su hoja abierta."
        : "1–3 replays (G1–G3) · Pools cross-game damage & speed proofs on open sheets.";
    }

    $("lbl-setup-replay-title").textContent = isEs
      ? `Replay Coach — ${isBo1Mode ? "Bo1 Closed Sheet" : "Bo3 Open Sheet"} (${homeRegLabel})`
      : `Replay Coach — ${isBo1Mode ? "Bo1 Closed Sheet" : "Bo3 Open Sheet"} (${homeRegLabel})`;
    if ($("lbl-my-nicknames")) {
      $("lbl-my-nicknames").textContent = isEs ? "Tus Nicknames de Showdown:" : "Your Showdown Nicknames:";
    }
    if ($("setup-my-nicknames")) {
      $("setup-my-nicknames").placeholder = isEs
        ? "Ej: treces_gc, MiAltLadder (separados por coma)"
        : "e.g. treces_gc, MyLadderAlt (comma-separated)";
    }
    if ($("lbl-nickname-privacy-note")) {
      $("lbl-nickname-privacy-note").textContent = isEs
        ? "Guardados localmente en DuckDB."
        : "Stored locally in DuckDB.";
    }
    if ($("setup-status-msg") && !state.previewData) {
      $("setup-status-msg").textContent = isEs
        ? "Carga un replay o usa la partida de ejemplo para comenzar."
        : "Upload a replay or load the sample match to begin.";
    }
    if ($("raw-replay-textarea")) {
      $("raw-replay-textarea").placeholder = isEs
        ? "Pega aquí el contenido del replay (.html o protocolo |turn|)..."
        : "Paste replay contents here (.html or raw |turn| log)...";
    }
    if ($("btn-parse-raw-replay")) {
      $("btn-parse-raw-replay").textContent = isEs ? "Cargar texto" : "Load text";
    }
    if ($("lbl-compute-mode")) $("lbl-compute-mode").textContent = isEs ? "Motor:" : "Compute:";
    if ($("t1-card-title") && !state.previewData) {
      $("t1-card-title").textContent = isEs ? "Tu Equipo (trainer_1)" : "Your Team (trainer_1)";
    }
    if ($("t2-card-title") && !state.previewData) {
      $("t2-card-title").textContent = isEs ? "Equipo Rival (trainer_2)" : "Opponent Team (trainer_2)";
    }
    if ($("lbl-t1-save-db")) $("lbl-t1-save-db").textContent = isEs ? "Guardar en DB:" : "Save to DB:";
    if ($("lbl-t2-save-db")) $("lbl-t2-save-db").textContent = isEs ? "Guardar en DB:" : "Save to DB:";
    if ($("t1-save-name")) $("t1-save-name").placeholder = isEs ? "Nombre del equipo" : "Team name";
    if ($("t2-save-name")) $("t2-save-name").placeholder = isEs ? "Nombre del equipo rival" : "Opponent team name";
    if ($("t1-paste-input")) {
      $("t1-paste-input").placeholder = isEs
        ? "Pega el Showdown Paste completo (66-SP) de trainer_1..."
        : "Paste full 66-SP Showdown team for trainer_1...";
    }
    if ($("t2-paste-input")) {
      $("t2-paste-input").placeholder = isEs
        ? "Pega la hoja del rival (Especie, Objeto, Habilidad, Naturaleza, Movimientos)..."
        : "Paste opponent sheet (Species, Item, Ability, Nature, Moves)...";
    }
    if ($("lbl-btn-paste-replay")) {
      $("lbl-btn-paste-replay").textContent = isEs ? "Pegar Log / HTML" : "Paste Log / HTML";
    }
    if ($("lbl-btn-load-sample")) {
      $("lbl-btn-load-sample").textContent = isEs ? "Partida de Ejemplo" : "Sample Match";
    }
    if ($("home-db-pill") && state.app) {
      const nR = (state.app.rosters || []).length;
      $("home-db-pill").textContent = isEs ? `DuckDB · ${nR} Equipos` : `DuckDB · ${nR} Teams`;
    }
    setCoachMatchMode(state.coachMatchMode || "bo1_cts", true);
    $("btn-change-replay").textContent = isEs ? "Cambiar replay" : "Change replay";
    $("lbl-pov-select").textContent = isEs ? "Perspectiva:" : "Coach POV:";
    $("lbl-k-select").textContent = getTermInfo("rng_samples", "RNG", true).label + ":";
    if ($("lbl-two-ply")) {
      $("lbl-two-ply").textContent = isEs ? "2-Ply (Turn+2)" : "2-Ply Lookahead";
    }
    $("lbl-launch-btn").textContent = isEs ? "Ejecutar Auditoría →" : "Run Match Audit →";

    ["t1", "t2"].forEach((side) => {
      $(`${side}-search-input`).placeholder = isEs
        ? "Filtrar por Pokémon o nombre..."
        : "Filter by Pokémon or team name...";
      if ($(`btn-${side}-infer`)) {
        $(`btn-${side}-infer`).textContent = isEs ? "Resolver 66-SP" : "Solve 66-SP";
      }
      $(`btn-${side}-toggle-paste`).textContent = isEs ? "Pegar Paste" : "Paste Sheet";
      $(`btn-${side}-clear`).textContent = isEs ? "Limpiar" : "Clear";
      $(`btn-${side}-validate`).textContent = isEs ? "Aplicar" : "Apply";
    });
    if ($("btn-t2-toggle-sliders")) {
      $("btn-t2-toggle-sliders").textContent = state.t2AllSlidersExpanded
        ? (isEs ? "Ocultar SP" : "Hide SP")
        : (isEs ? "Sliders SP" : "SP Sliders");
    }
    if ($("btn-t2-edit-inferred")) {
      $("btn-t2-edit-inferred").textContent = isEs ? "Texto Paste" : "Raw Paste";
    }
    if ($("btn-t2-autofill-all")) {
      $("btn-t2-autofill-all").textContent = isEs ? "Auto-SP" : "Auto-SP";
    }
    if ($("btn-t2-save-ephemeral")) {
      $("btn-t2-save-ephemeral").textContent = isEs ? "Guardar Rival" : "Save Rival";
    }

    $("lbl-pipeline-title").textContent = isEs
      ? "Ejecución del Pipeline Tensor Core"
      : "Tensor Core Pipeline Execution";
    $("btn-cancel-stream").textContent = isEs ? "Detener" : "Stop";
    $("btn-restart-stream").textContent = isEs ? "Reiniciar" : "Restart";
    updatePipelineActionButtons();
    $("lbl-done-acc").textContent = isEs ? "PRECISIÓN" : "ACCURACY";
    $("lbl-start-replay-btn").textContent = isEs ? "Abrir Revisión Sincronizada →" : "Open Synchronized Review →";

    $("lbl-bar-acc").textContent = isEs ? "PRECISIÓN" : "ACCURACY";
    $("lbl-autopause").textContent = isEs ? "Auto-Pausa en errores" : "Auto-Pause on mistakes";
    if ($("lbl-review-drill-ll")) $("lbl-review-drill-ll").textContent = "Lead Lab 90×90";
    if ($("lbl-review-open-an")) $("lbl-review-open-an").textContent = isEs ? "Analítica" : "Analytics";
    if ($("lbl-review-ask-qa")) $("lbl-review-ask-qa").textContent = "Coach Chat";
    $("lbl-export-csv").textContent = isEs ? "Sincronizar CSV" : "Sync CSV";
    $("btn-back-to-log").textContent = "Log";
    updatePlayPauseButton();
    $("btn-flip-pov").textContent = isEs ? "Invertir" : "Flip";
    $("btn-recompute-turn").textContent = isEs ? "Recalcular" : "Recompute";

    if ($("tab-btn-advice")) $("tab-btn-advice").textContent = isEs ? "Resumen" : "Summary";
    if ($("tab-btn-details")) {
      $("tab-btn-details").textContent = isSci
        ? (isEs ? "Auditoría" : "Audit")
        : (isEs ? "Claves" : "Takeaways");
    }
    if ($("tab-btn-matrix")) {
      $("tab-btn-matrix").textContent = isSci
        ? "Nash / IEDS"
        : (isEs ? "Jugadas" : "Plays");
    }
    if ($("tab-btn-board")) $("tab-btn-board").textContent = isEs ? "Tablero" : "Board";
    if ($("tab-btn-graph")) $("tab-btn-graph").textContent = isEs ? "Curva" : (isSci ? "Curve" : "Graph");
    if ($("tab-btn-telemetry")) {
      $("tab-btn-telemetry").textContent = isSci
        ? (isEs ? "Fidelidad & Telemetría" : "Fidelity & Telemetry")
        : (isEs ? "Telemetría" : "Telemetry");
    }

    if ($("lbl-topbar-ask-coach")) $("lbl-topbar-ask-coach").textContent = "Coach Chat";
    if ($("btn-open-coach-qa")) {
      $("btn-open-coach-qa").title = isEs
        ? "Chat VGC de propósito general conectado a DuckDB"
        : "General-purpose VGC chat connected to DuckDB";
    }
    if ($("topbar-active-team-select")) {
      $("topbar-active-team-select").title = isEs
        ? "Equipo Activo de Entrenamiento"
        : "Active Training Team";
    }

    if ($("lbl-nav-speed")) $("lbl-nav-speed").textContent = isEs ? "Velocidades" : "Speed Tiers";
    if ($("lbl-nav-damage")) $("lbl-nav-damage").textContent = isEs ? "Daño & KO" : "Damage Calcs";
    if ($("lbl-nav-bo3")) $("lbl-nav-bo3").textContent = "Replay Coach";
    if ($("lbl-nav-lead-lab")) $("lbl-nav-lead-lab").textContent = "Lead Lab 90×90";
    if ($("lbl-nav-analytics")) $("lbl-nav-analytics").textContent = isEs ? "Analítica" : "Analytics";
    if ($("lbl-nav-team-db")) $("lbl-nav-team-db").textContent = isEs ? "Equipos DB" : "Team DB";

    // Home Hub Hero + 7 Training-Stage CTA Cards (concise, zero decorative emojis)
    if ($("lbl-home-title")) {
      $("lbl-home-title").textContent = "Coach Porygon VGC";
    }
    if ($("lbl-home-sub")) {
      $("lbl-home-sub").textContent = isSci
        ? (isEs
            ? `Suite analítica para ${homeRegLabel}: hojas offline, cobertura de 18 tipos, Lead Lab 90×90 Nash/QRE y Replay Coach para Bo1 CTS y Bo3 OTS.`
            : `Analytical suite for ${homeRegLabel}: offline prep sheets, 18-type coverage, 90×90 Nash/QRE Lead Lab, and Replay Coach for Bo1 CTS & Bo3 OTS.`)
        : (isEs
            ? `Entrenamiento estructurado para ${homeRegLabel}: cobertura de equipo, hojas móviles, Lead Lab 90×90 y Replay Coach para Bo1 CTS y Bo3 OTS.`
            : `Structured training for ${homeRegLabel}: team coverage, mobile prep sheets, 90×90 Lead Lab, and Replay Coach for Bo1 CTS & Bo3 OTS.`);
    }
    if ($("lbl-cta1-badge")) $("lbl-cta1-badge").textContent = isEs ? "ETAPA 2 · VELOCIDADES" : "STAGE 2 · SPEED TIERS";
    if ($("lbl-cta1-title")) $("lbl-cta1-title").textContent = isEs ? "Speed Tiers Dinámicos" : "Dynamic Speed Tiers";
    if ($("lbl-cta1-desc")) {
      $("lbl-cta1-desc").textContent = isEs
        ? "Tabla interactiva Nivel 50 frente al Top 50 de DuckDB con Tailwind, Scarf, climas y Megas."
        : "Interactive Lv.50 speed table vs Top 50 DuckDB with Tailwind, Scarf, weather, and Mega shifts.";
    }
    if ($("lbl-cta1-meta")) $("lbl-cta1-meta").textContent = isEs ? "HTML Móvil Autónomo" : "Standalone Mobile HTML";

    if ($("lbl-cta2-badge")) $("lbl-cta2-badge").textContent = isEs ? "ETAPA 2 · DAÑO SMOGON" : "STAGE 2 · SMOGON DAMAGE";
    if ($("lbl-cta2-title")) $("lbl-cta2-title").textContent = isEs ? "Matriz de Daño y KOs" : "Damage & KO Matrix";
    if ($("lbl-cta2-desc")) {
      $("lbl-cta2-desc").textContent = isEs
        ? "Rangos exactos OHKO/2HKO de 16 rolls en 5 climas × 5 campos exportables en un clic."
        : "Exact 16-roll OHKO/2HKO benchmarks across 5 weathers × 5 terrains in one portable HTML.";
    }
    if ($("lbl-cta2-meta")) $("lbl-cta2-meta").textContent = isEs ? "Smogon Champions · HTML Móvil" : "Smogon Champions · Mobile HTML";

    if ($("lbl-cta3-badge")) $("lbl-cta3-badge").textContent = isEs ? "ETAPA 4 · BO1 CTS & BO3 OTS" : "STAGE 4 · BO1 CTS & BO3 OTS";
    if ($("lbl-cta3-title")) $("lbl-cta3-title").textContent = "Replay Coach";
    if ($("lbl-cta3-desc")) {
      $("lbl-cta3-desc").textContent = isSci
        ? (isEs
            ? "Flujos separados para Bo1 CTS y series Bo3 OTS con auditoría Nash, IEDS, QRE y CVaR₁₀."
            : "Dedicated Bo1 CTS and Bo3 OTS workflows audited under Nash, strict IEDS, QRE, and CVaR₁₀.")
        : (isEs
            ? "Flujos separados para Bo1 Closed Sheet (editor visual rival) y series Bo3 Open Sheet con auto-pausa."
            : "Dedicated Bo1 Closed-Sheet (visual rival builder) and Bo3 Open-Sheet flows with synced review.");
    }
    if ($("lbl-cta3-meta")) $("lbl-cta3-meta").textContent = isEs ? "Bo1 CTS · Bo3 OTS · HUD Táctico" : "Bo1 CTS · Bo3 OTS · Tactical HUD";

    if ($("lbl-cta4-badge")) $("lbl-cta4-badge").textContent = isEs ? "ETAPA 3 · TEAM PREVIEW" : "STAGE 3 · TEAM PREVIEW";
    if ($("lbl-cta4-title")) $("lbl-cta4-title").textContent = "Lead Lab 90×90";
    if ($("lbl-cta4-desc")) {
      $("lbl-cta4-desc").textContent = isSci
        ? (isEs
            ? "Resuelve en GPU/CPU la matriz factorizada de 15×15 leads × 6×6 bancas para el equilibrio de Turno 1."
            : "Solves the factored 15×15 leads × 6×6 benches Turn-1 matrix on GPU/CPU for equilibrium brings.")
        : (isEs
            ? "Simula los 15×15 pares de apertura y sus bancas para definir tu plan de Team Preview."
            : "Simulates all 15×15 lead pairs and bench combinations to lock in your Team Preview plan.");
    }
    if ($("lbl-cta4-meta")) $("lbl-cta4-meta").textContent = "Heatmap 15×15 · Playbook · Vault";

    if ($("lbl-cta5-badge")) $("lbl-cta5-badge").textContent = isEs ? "ETAPA 5 · TELEMETRÍA" : "STAGE 5 · TELEMETRY";
    if ($("lbl-cta5-title")) $("lbl-cta5-title").textContent = isEs ? "Analítica de Partidas" : "Match & Session Analytics";
    if ($("lbl-cta5-desc")) {
      $("lbl-cta5-desc").textContent = isSci
        ? (isEs
            ? "Unifica partidas Bo1 CTS y Bo3 OTS: precisión Nash, pérdida media de utilidad, CVaR₁₀ y fases."
            : "Unifies Bo1 CTS & Bo3 OTS games: Nash accuracy, mean regret, CVaR₁₀ exposure, and phase leaks.")
        : (isEs
            ? "Unifica partidas Bo1 CTS y Bo3 OTS por equipo: Win Rate, precisión, leads y errores por fase."
            : "Unifies Bo1 CTS & Bo3 OTS matches per team: Win Rate, accuracy trend, leads, and phase leaks.");
    }
    if ($("lbl-cta5-meta")) $("lbl-cta5-meta").textContent = isEs ? "DuckDB + CSV · Filtro Bo1 / Bo3" : "DuckDB + CSV · Bo1 / Bo3 Filter";

    // Lead Lab 4-mode labels
    if ($("lbl-ll-title")) {
      $("lbl-ll-title").textContent = isSci
        ? (isEs ? "Lead Lab Turno 1 (90×90 Nash)" : "Turn-1 Lead Lab (90×90 Nash)")
        : (isEs ? "Lead Lab Turno 1 (90×90)" : "Turn-1 Lead Lab (90×90)");
    }
    if ($("lbl-ll-launch")) {
      $("lbl-ll-launch").textContent = state.leadLab.running
        ? (isEs ? "Simulando..." : "Simulating...")
        : isSci
          ? (isEs ? "Resolver Nash 90×90 →" : "Solve 90×90 Nash →")
          : (isEs ? "Simular 90×90 Leads →" : "Simulate 90×90 Leads →");
    }
    if ($("btn-ll-cancel")) $("btn-ll-cancel").textContent = isEs ? "Detener" : "Stop";
    if ($("btn-ll-cancel-bar")) $("btn-ll-cancel-bar").textContent = isEs ? "Detener" : "Stop";
    syncComputeModeSelectors();
    if ($("lbl-ll-t1-title")) $("lbl-ll-t1-title").textContent = isEs ? "Tu Equipo (trainer_1 · 66-SP)" : "Your Team (trainer_1 · 66-SP)";
    if ($("lbl-ll-t2-title")) $("lbl-ll-t2-title").textContent = isEs ? "Equipo Rival (trainer_2)" : "Opponent Team (trainer_2)";
    if ($("btn-ll-t2-mode-full")) $("btn-ll-t2-mode-full").textContent = "Full 66-SP";
    if ($("btn-ll-t2-mode-scout")) $("btn-ll-t2-mode-scout").textContent = isEs ? "Scouting Logs" : "Scouting Logs";
    if ($("lbl-ll-scout-hint")) {
      $("lbl-ll-scout-hint").textContent = isEs
        ? "Sube 1 a 3 replays del rival para acotar su 66-SP con Smogon Champions"
        : "Upload 1–3 opponent replays to clamp 66-SP via Smogon Champions";
    }
    if ($("lbl-ll-scout-pick")) $("lbl-ll-scout-pick").textContent = isEs ? "Seleccionar replays" : "Select Replays";
    if ($("lbl-ll-solve-sp")) $("lbl-ll-solve-sp").textContent = isEs ? "Resolver 66-SP Rival" : "Solve Opponent 66-SP";
    if ($("lbl-ll-podium-t1")) {
      $("lbl-ll-podium-t1").textContent = isSci
        ? (isEs ? "Mejores Brings (Nash 90×90)" : "Optimal Brings (90×90 Nash)")
        : (isEs ? "Tus Aperturas Más Sólidas (90×90)" : "Your Strongest Leads & Brings (90×90)");
    }
    if ($("lbl-ll-podium-t2")) $("lbl-ll-podium-t2").textContent = isEs ? "Brings Peligrosos del Rival y Respuesta" : "Opponent Top Brings & Best Counter";
    if ($("lbl-ll-heatmap-title")) {
      $("lbl-ll-heatmap-title").textContent = isEs
        ? "Mapa de Calor de Leads (15×15 · Selecciona una celda para ver sus 6×6 bancas)"
        : "Lead-Pair Heatmap (15×15 · Select any cell to inspect its 6×6 bench matrix)";
    }
    if ($("lbl-ll-leg-win")) $("lbl-ll-leg-win").textContent = isEs ? "+ Ventaja T1" : "+ T1 Adv";
    if ($("lbl-ll-leg-even")) $("lbl-ll-leg-even").textContent = isEs ? "Parejo" : "Even";
    if ($("lbl-ll-leg-lose")) $("lbl-ll-leg-lose").textContent = isEs ? "- Ventaja Rival" : "- Opp Adv";
    if ($("lbl-ll-deep-btn")) {
      $("lbl-ll-deep-btn").textContent = isEs
        ? "Auditoría Profunda Turno 1 (K=128)"
        : "Deep Turn-1 Audit (K=128)";
    }
    if ($("lbl-ll-vault-btn")) $("lbl-ll-vault-btn").textContent = "Matchup Vault";
    if ($("lbl-ll-vault-title")) {
      $("lbl-ll-vault-title").textContent = isEs
        ? "Matchup Vault — Simulaciones 90×90 (DuckDB)"
        : "Matchup Vault — Saved 90×90 Sweeps (DuckDB)";
    }
    if ($("ll-vault-search")) {
      $("ll-vault-search").placeholder = isEs
        ? "Buscar Pokémon o nombre de equipo..."
        : "Search Pokémon or team name...";
    }
    if ($("btn-ll-adv-all")) $("btn-ll-adv-all").textContent = isEs ? "Todos" : "All";
    if ($("btn-ll-adv-win")) $("btn-ll-adv-win").textContent = isEs ? "+ Ventaja" : "+ Advantage";
    if ($("btn-ll-adv-even")) $("btn-ll-adv-even").textContent = isEs ? "Parejo" : "Even";
    if ($("btn-ll-adv-lose")) $("btn-ll-adv-lose").textContent = isEs ? "- Desventaja" : "- Disadvantage";
    renderLeadLabCacheHitBar();
    renderLeadLabVaultT1Select();
    if (state.leadLab.vaultOpen) renderLeadLabVaultList();
    updateLegalFooterAndModalCopy();
    if ($("btn-prep-back")) {
      $("btn-prep-back").textContent = "← Hub";
    }
    if ($("lbl-prep-heading")) {
      $("lbl-prep-heading").textContent = isEs
        ? "Hojas de Torneo Offline"
        : "Offline Tournament Sheets";
    }
    if ($("btn-prep-kind-speed")) {
      $("btn-prep-kind-speed").textContent = isEs ? "Velocidades" : "Speed Tiers";
    }
    if ($("btn-prep-kind-damage")) {
      $("btn-prep-kind-damage").textContent = isEs ? "Matriz de Daño" : "Damage Matrix";
    }
    if ($("btn-prep-toggle-paste")) {
      $("btn-prep-toggle-paste").textContent = state.prep.usePaste
        ? (isEs ? "Usar DuckDB" : "Saved Team")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }
    if ($("lbl-prep-generate")) {
      $("lbl-prep-generate").textContent = state.prep.generating
        ? (isEs ? "Calculando..." : "Computing...")
        : (isEs ? "Generar" : "Generate");
    }
    if ($("lbl-nav-team-analyzer")) $("lbl-nav-team-analyzer").textContent = isEs ? "Analizador" : "Analyzer";
    if ($("lbl-ta-open-speed")) $("lbl-ta-open-speed").textContent = isEs ? "Velocidades" : "Speed Tiers";
    if ($("lbl-ta-open-damage")) $("lbl-ta-open-damage").textContent = isEs ? "Daño" : "Damage";
    if ($("lbl-analytics-ask-qa")) $("lbl-analytics-ask-qa").textContent = "Coach Chat";
    if ($("lbl-qa-modal-title")) {
      $("lbl-qa-modal-title").textContent = isEs
        ? "Coach Porygon — Chat VGC & DuckDB"
        : "Coach Porygon — VGC & DuckDB Chat";
    }
    if ($("lbl-qa-modal-desc")) {
      $("lbl-qa-modal-desc").textContent = isEs
        ? "Consulta stats de la Pokédex, uso de torneos, cualquiera de tus equipos guardados, telemetría global o estrategia general VGC."
        : "Query Pokédex stats, tournament usage, any saved team, global Bo1/Bo3 telemetry, or general VGC strategy.";
    }
    if ($("opt-qa-scope-all")) $("opt-qa-scope-all").textContent = isEs ? "Todo DuckDB" : "All DuckDB";
    if ($("opt-qa-scope-team")) $("opt-qa-scope-team").textContent = isEs ? "Equipo Activo" : "Active Team";
    if ($("btn-qa-clear")) $("btn-qa-clear").textContent = isEs ? "Limpiar" : "Clear";
    if ($("qa-question-input")) {
      $("qa-question-input").placeholder = isEs
        ? "Pregunta por cualquier Pokémon, meta, equipo guardado o turno..."
        : "Ask about any Pokémon, meta usage, saved team, or turn...";
    }
    if ($("btn-qa-send")) $("btn-qa-send").textContent = isEs ? "Enviar" : "Send";
    if ($("lbl-cta6-badge")) {
      $("lbl-cta6-badge").textContent = isEs ? "ETAPA 1 · COBERTURA" : "STAGE 1 · COVERAGE";
    }
    if ($("lbl-cta6-title")) {
      $("lbl-cta6-title").textContent = isEs ? "Analizador de Equipo" : "Team Analyzer";
    }
    if ($("lbl-cta6-desc")) {
      $("lbl-cta6-desc").textContent = isEs
        ? "Inspecciona stats Nivel 50 (Base y Mega), resistencias de 18 tipos con habilidades, roles y amenazas meta."
        : "Inspect Lv.50 stats (Base & Mega), ability-aware 18-type resistances, role checklist, and meta threats.";
    }
    if ($("lbl-cta6-meta")) {
      $("lbl-cta6-meta").textContent = isEs
        ? "18 Tipos · Top Meta · HTML Offline"
        : "18 Types · Top Meta · Offline HTML";
    }
    if ($("lbl-cta7-badge")) {
      $("lbl-cta7-badge").textContent = isEs ? "ETAPA 1 · BASE DE EQUIPOS" : "STAGE 1 · TEAM DATABASE";
    }
    if ($("lbl-cta7-title")) {
      $("lbl-cta7-title").textContent = isEs ? "Equipos Propios y Rivales" : "Own & Rival Teams";
    }
    if ($("lbl-cta7-desc")) {
      $("lbl-cta7-desc").textContent = isEs
        ? "Guarda tus equipos 66-SP y hojas rivales de Showdown en DuckDB para cargarlos en cualquier herramienta."
        : "Store your 66-SP teams and Showdown rival sheets locally in DuckDB for 1-click access across tools.";
    }
    if ($("lbl-cta7-meta")) {
      $("lbl-cta7-meta").textContent = isEs
        ? "Arquetipos · Regulación · Elo"
        : "Archetypes · Regulation · Elo";
    }
    if ($("lbl-cta1-arrow")) $("lbl-cta1-arrow").textContent = isEs ? "Generar →" : "Generate →";
    if ($("lbl-cta2-arrow")) $("lbl-cta2-arrow").textContent = isEs ? "Generar →" : "Generate →";
    if ($("lbl-cta3-arrow")) $("lbl-cta3-arrow").textContent = isEs ? "Auditar →" : "Audit →";
    if ($("lbl-cta4-arrow")) $("lbl-cta4-arrow").textContent = isEs ? "Simular →" : "Simulate →";
    if ($("lbl-cta5-arrow")) $("lbl-cta5-arrow").textContent = isEs ? "Explorar →" : "Explore →";
    if ($("lbl-cta6-arrow")) $("lbl-cta6-arrow").textContent = isEs ? "Analizar →" : "Analyze →";
    if ($("lbl-cta7-arrow")) $("lbl-cta7-arrow").textContent = isEs ? "Abrir →" : "Open →";

    // Team DB bilingual controls
    if ($("lbl-tdb-title")) {
      $("lbl-tdb-title").textContent = isEs ? "Base de Equipos y Rivales (DuckDB)" : "Team & Rival Database (DuckDB)";
    }
    if ($("lbl-tdb-sub")) {
      $("lbl-tdb-sub").textContent = isEs
        ? "Gestiona tus equipos propios y hojas rivales de Showdown localmente por regulación, arquetipo o Elo."
        : "Manage your own rosters and Showdown rival sheets locally by regulation, archetype, or Elo.";
    }
    if ($("btn-tdb-back")) $("btn-tdb-back").textContent = "← Hub";
    if ($("btn-tdb-toggle-import")) $("btn-tdb-toggle-import").textContent = isEs ? "+ Importar Equipo" : "+ Import Team";
    if ($("lbl-tdb-import-title")) {
      $("lbl-tdb-import-title").textContent = isEs ? "Guardar Equipo en DuckDB" : "Save Team to DuckDB";
    }
    if ($("tdb-imp-scope") && $("tdb-imp-scope").options.length >= 2) {
      $("tdb-imp-scope").options[0].textContent = isEs ? "Mis Equipos (Propio)" : "My Teams (Own)";
      $("tdb-imp-scope").options[1].textContent = isEs ? "Equipo Rival (Showdown / Scout)" : "Rival Team (Showdown / Scout)";
    }
    if ($("tdb-imp-name")) {
      $("tdb-imp-name").placeholder = isEs ? "Nombre del equipo..." : "Team name...";
    }
    if ($("tdb-imp-arch") && $("tdb-imp-arch").options.length > 0) {
      $("tdb-imp-arch").options[0].textContent = isEs ? "Auto-detectar Arquetipo" : "Auto-detect Archetype";
    }
    if ($("tdb-imp-elo")) $("tdb-imp-elo").placeholder = isEs ? "Elo (opc.)" : "Elo (opt.)";
    if ($("tdb-imp-paste")) {
      $("tdb-imp-paste").placeholder = isEs
        ? "Pega aquí el Showdown Paste (66-SP u OTS)..."
        : "Paste Showdown team here (66-SP or OTS)...";
    }
    if ($("btn-tdb-save-import")) $("btn-tdb-save-import").textContent = isEs ? "Guardar en DuckDB" : "Save to DuckDB";
    if ($("lbl-tdb-scope-own")) $("lbl-tdb-scope-own").textContent = isEs ? "Mis Equipos" : "Own Teams";
    if ($("lbl-tdb-scope-rival")) $("lbl-tdb-scope-rival").textContent = isEs ? "Rivales" : "Rivals";
    if ($("lbl-tdb-scope-all")) $("lbl-tdb-scope-all").textContent = isEs ? "Todos" : "All";
    if ($("tdb-search-input")) {
      $("tdb-search-input").placeholder = isEs ? "Buscar Pokémon o nombre..." : "Search Pokémon or name...";
    }
    if ($("tdb-filter-arch") && $("tdb-filter-arch").options.length > 0) {
      $("tdb-filter-arch").options[0].textContent = isEs ? "Todos los Arquetipos" : "All Archetypes";
    }
    if ($("tdb-filter-reg") && $("tdb-filter-reg").options.length > 0) {
      $("tdb-filter-reg").options[0].textContent = isEs ? "Todas las Regulaciones" : "All Regulations";
    }
    if ($("tdb-filter-elo")) $("tdb-filter-elo").placeholder = isEs ? "Elo mín." : "Min Elo";

    // Local LLM Modal copy
    if ($("lbl-llm-modal-title")) {
      $("lbl-llm-modal-title").textContent = isEs
        ? "Configuración LLM Local (Ollama)"
        : "Local LLM Settings (Ollama)";
    }
    if ($("lbl-llm-modal-desc")) {
      $("lbl-llm-modal-desc").textContent = isEs
        ? "Conecta un modelo Ollama local para notas de turno y chat general con acceso SQL de solo lectura a DuckDB."
        : "Connect a local Ollama model for concise turn notes and general VGC chat with read-only DuckDB SQL access.";
    }
    if ($("lbl-llm-endpoint")) {
      $("lbl-llm-endpoint").textContent = isEs
        ? "Endpoint Ollama / OpenAI-Compatible URL"
        : "Ollama / OpenAI-Compatible Endpoint URL";
    }
    if ($("lbl-llm-model")) {
      $("lbl-llm-model").textContent = isEs ? "Modelo detectado (/api/tags)" : "Detected Model (/api/tags)";
    }
    if ($("lbl-llm-model-custom")) {
      $("lbl-llm-model-custom").textContent = isEs ? "O nombre exacto de modelo" : "Or exact model name";
    }
    if ($("lbl-llm-auto-comment")) {
      $("lbl-llm-auto-comment").textContent = isEs
        ? "Generar notas breves automáticamente al terminar análisis"
        : "Auto-generate concise turn notes after match analysis";
    }
    if ($("btn-llm-test")) $("btn-llm-test").textContent = isEs ? "Probar Conexión" : "Test Connection";
    if ($("btn-llm-save")) $("btn-llm-save").textContent = isEs ? "Guardar en DuckDB" : "Save to DuckDB";
    if ($("btn-llm-refresh")) $("btn-llm-refresh").textContent = isEs ? "Refrescar Modelos" : "Refresh Models";
    renderLlmStatusPill();
    updateReviewLlmBanner();

    if ($("ll-status-msg") && !state.leadLab.running && !state.leadLab.result) {
      $("ll-status-msg").textContent = isEs
        ? `Simula los 8,100 modos de Team Preview (${homeRegLabel}) en GPU/CPU.`
        : `Simulate all 8,100 Team-Preview modes (${homeRegLabel}) on GPU/CPU.`;
    }
    if ($("ll-preset-select") && $("ll-preset-select").options.length >= 3) {
      $("ll-preset-select").options[0].textContent = isEs ? "Rápido (K=16)" : "Fast (K=16)";
      $("ll-preset-select").options[1].textContent = isEs ? "Balanceado (K=32)" : "Balanced (K=32)";
      $("ll-preset-select").options[2].textContent = isEs ? "Torneo (K=48)" : "Tournament (K=48)";
    }
    if ($("btn-ll-cache-load")) $("btn-ll-cache-load").textContent = isEs ? "Cargar del Vault" : "Load Cached";
    if ($("btn-ll-cache-rerun")) $("btn-ll-cache-rerun").textContent = isEs ? "Recalcular" : "Re-Run";
    if ($("lbl-ll-playbook-title")) {
      $("lbl-ll-playbook-title").textContent = isEs
        ? "Playbook Turno 1: Tus Leads vs. Leads del Rival"
        : "Turn-1 Playbook: Your Leads vs. Opponent Leads";
    }
    if ($("btn-ll-pb-by-mine")) {
      $("btn-ll-pb-by-mine").textContent = isEs ? "Mi Lead → Rivales" : "My Lead → Rivals";
    }
    if ($("btn-ll-pb-by-opp")) {
      $("btn-ll-pb-by-opp").textContent = isEs ? "Lead Rival → Mis Leads" : "Rival Lead → My Leads";
    }
    if ($("lbl-ll-deep-batch")) {
      $("lbl-ll-deep-batch").textContent = isEs ? "Auditar K=128 Todos" : "Audit K=128 All";
    }
    if ($("lbl-ll-submatrix-hint")) {
      $("lbl-ll-submatrix-hint").textContent = isEs
        ? "Matriz 6×6 de Back-2 (selecciona una celda para ver su apertura Turno 1):"
        : "6×6 Back-2 Matrix (select any cell to inspect its Turn-1 opening):";
    }
    if ($("btn-ll-t2-reset-all")) $("btn-ll-t2-reset-all").textContent = "Auto-SP";
    if ($("ll-t1-paste-input")) {
      $("ll-t1-paste-input").placeholder = isEs
        ? "Pega tu Showdown Paste completo (66-SP) de trainer_1..."
        : "Paste your full 66-SP Showdown team for trainer_1...";
    }
    if ($("ll-t2-paste-input")) {
      $("ll-t2-paste-input").placeholder = isEs
        ? "Pega el Showdown Paste completo (66-SP) de trainer_2..."
        : "Paste full 66-SP Showdown team for trainer_2...";
    }
    if ($("ll-t2-ots-input")) {
      $("ll-t2-ots-input").placeholder = isEs
        ? "(Opcional si los replays incluyen |showteam|) Pega aquí el OTS del rival..."
        : "(Optional if replays include |showteam|) Paste opponent OTS here...";
    }
    if ($("btn-resume-stream")) $("btn-resume-stream").textContent = isEs ? "Continuar" : "Resume";
    if ($("btn-resume-replay")) $("btn-resume-replay").textContent = isEs ? "Continuar" : "Continue";
    if ($("autopause-toast-text") && !state.matchSummary) {
      $("autopause-toast-text").textContent = isEs ? "Replay pausado en un turno clave." : "Replay paused on a key turn.";
    }
    if ($("btn-prev-turn")) $("btn-prev-turn").title = isEs ? "Turno anterior (←)" : "Previous turn (←)";
    if ($("btn-next-turn")) $("btn-next-turn").title = isEs ? "Turno siguiente (→)" : "Next turn (→)";
    if ($("ta-paste-name")) {
      $("ta-paste-name").placeholder = isEs ? "Nombre del equipo" : "Team name";
    }
    if ($("ta-paste-input")) {
      $("ta-paste-input").placeholder = isEs
        ? "Pega cualquier Showdown Paste 66-SP u OTS (1 a 6 Pokémon)..."
        : "Paste any 66-SP or OTS Showdown team (1 to 6 Pokémon)...";
    }
    if ($("ta-status-msg") && !state.teamAnalyzer.data) {
      $("ta-status-msg").textContent = isEs
        ? "Selecciona un equipo para evaluar stats, resistencias y cobertura."
        : "Select a team to inspect stats, resistances, and coverage.";
    }
    if ($("prep-status-msg") && !state.prep.token) {
      $("prep-status-msg").textContent = isEs
        ? "Selecciona un equipo y pulsa Generar."
        : "Select a team and click Generate.";
    }
    if ($("btn-ta-back")) $("btn-ta-back").textContent = "← Hub";
    if ($("lbl-ta-heading")) {
      $("lbl-ta-heading").textContent = isEs ? "Analizador de Equipo" : "Team Analyzer";
    }
    if ($("lbl-ta-analyze")) $("lbl-ta-analyze").textContent = isEs ? "Analizar" : "Analyze";
    if ($("lbl-ta-download")) $("lbl-ta-download").textContent = isEs ? "HTML Offline" : "Offline HTML";
    if ($("btn-ta-toggle-paste")) {
      $("btn-ta-toggle-paste").textContent = state.teamAnalyzer.usePaste
        ? (isEs ? "Usar DuckDB" : "Saved Team")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }
    if ($("btn-analytics-export-csv")) {
      $("btn-analytics-export-csv").textContent = "CSV";
    }
    if ($("btn-an-mode-all")) $("btn-an-mode-all").textContent = isEs ? "Todos" : "All";
    if ($("lbl-prep-download")) {
      $("lbl-prep-download").textContent = isEs ? "Descargar HTML" : "Download HTML";
    }
    if ($("lbl-prep-paste-hint")) {
      $("lbl-prep-paste-hint").textContent = isEs
        ? "Showdown Paste Reg M-C / M-D (66-SP u OTS)"
        : "Reg M-C / M-D Showdown Paste (66-SP or OTS)";
    }
    if ($("prep-paste-name")) {
      $("prep-paste-name").placeholder = isEs ? "Nombre del equipo" : "Team name";
    }
    if ($("lbl-prep-empty-title")) {
      $("lbl-prep-empty-title").textContent = isEs
        ? "Tablas Móviles Autónomas"
        : "Standalone Mobile Prep Sheets";
    }
    if ($("lbl-prep-empty-sub")) {
      $("lbl-prep-empty-sub").textContent = isEs
        ? "Calcula velocidades Nivel 50 y rangos de 16 rolls con Smogon Champions (5 climas × 5 campos) en un archivo HTML portátil."
        : "Computes Lv.50 speeds and 16-roll Smogon Champions damage ranges (5 weathers × 5 terrains) into one portable HTML.";
    }
    if ($("lbl-analytics-modal-title")) {
      $("lbl-analytics-modal-title").textContent = isEs
        ? "Analítica de Partidas y Telemetría"
        : "Match & Session Analytics";
    }
    if ($("lbl-analytics-sub")) {
      $("lbl-analytics-sub").textContent = isEs
        ? "Telemetría unificada de partidas Bo1 CTS y series Bo3 OTS por equipo en DuckDB y CSV."
        : "Unified Bo1 CTS & Bo3 OTS match telemetry per team across DuckDB and CSV.";
    }
    if ($("analytics-new-team-input")) {
      $("analytics-new-team-input").placeholder = isEs ? "Nueva carpeta..." : "New folder...";
    }
    if ($("btn-analytics-create-team")) $("btn-analytics-create-team").textContent = isEs ? "+ Crear" : "+ Create";
    if ($("btn-analytics-toggle-guide")) $("btn-analytics-toggle-guide").textContent = isEs ? "Guía" : "Guide";
    if ($("btn-analytics-hide-guide")) $("btn-analytics-hide-guide").textContent = isEs ? "Ocultar" : "Hide";
    if ($("lbl-analytics-guide-title")) {
      $("lbl-analytics-guide-title").textContent = isEs
        ? "Cómo funciona la Telemetría Unificada"
        : "How Unified Match Telemetry Works";
    }
    if ($("btn-analytics-go-bo3")) {
      $("btn-analytics-go-bo3").textContent = isEs ? "Abrir Replay Coach →" : "Open Replay Coach →";
    }
    if ($("lbl-analytics-storage-note")) {
      $("lbl-analytics-storage-note").textContent = isEs
        ? "Guardado localmente en DuckDB y data/telemetry/<equipo>/battles_telemetry.csv."
        : "Stored locally in DuckDB and data/telemetry/<team>/battles_telemetry.csv.";
    }
    if ($("btn-refresh-analytics")) {
      $("btn-refresh-analytics").textContent = isEs ? "Actualizar" : "Refresh";
    }
    renderAnalyticsGuideSteps();
    if (state.activeStep === "analytics") {
      loadAndRenderAnalytics();
    }
    if ($("btn-open-bug-modal")) {
      const bugTip = isEs ? "Reportar Bug / Log Diagnóstico" : "Report Bug / Diagnostic Log";
      $("btn-open-bug-modal").title = bugTip;
      $("btn-open-bug-modal").setAttribute("aria-label", bugTip);
    }
    $("lbl-bug-modal-title").textContent = isEs
      ? "Reportar Bug / Generar Log Diagnóstico"
      : "Report Bug / Generate Diagnostic Log";
    $("lbl-bug-modal-desc").textContent = isEs
      ? "Describe qué ocurrió o qué turno se ve extraño. Se incluirá automáticamente el estado del turno, hardware, replay y últimos logs del Tensor Core."
      : "Describe what went wrong or which turn looks off. Hardware, replay context, active turn verdict, and recent Tensor Core logs are attached automatically.";
    $("bug-user-message").placeholder = isEs
      ? "Ej. En el Turno 5 bajo Sol el motor recomendó una jugada inesperada..."
      : "e.g. On Turn 5 in Sun the engine recommended an unexpected line...";
    $("btn-generate-bug-log").textContent = isEs ? "Generar Bug Log" : "Generate Bug Log";
    $("link-email-bug-log").textContent = isEs
      ? "Enviar correo a esquedevil94@gmail.com"
      : "Email esquedevil94@gmail.com";
    $("btn-download-bug-log").textContent = isEs ? "Descargar .md" : "Download .md";
    $("btn-copy-bug-log").textContent = isEs ? "Copiar" : "Copy";

    updateKOptions();
    renderBo3GameTabs();
    renderSavedTeamsList("t1");
    renderSavedTeamsList("t2");
    populatePrepRosterSelect();
    renderOtsMonGrid("t1-ots-mon-grid", "t1-sp-status", state.t1Validation);
    if (state.t2Inference) {
      renderClampedSpPanel();
    } else {
      renderOtsMonGrid("t2-ots-mon-grid", "t2-sp-status", state.t2Validation);
    }
    renderPipelineLogs();
    if (state.matchSummary) {
      renderMatchSummaryUI(state.matchSummary);
    }
    if (state.turnResults[state.currentTurn]) {
      renderTurnPanel(state.turnResults[state.currentTurn]);
    }
    renderTimeline();
    populateLeadLabRosterSelects();
    updateLeadLabControlsUI();
    renderTeamDbCards();
    if (state.teamAnalyzer.data) {
      renderTeamAnalyzerDashboard();
    }
    if (state.leadLab.t2Inference) {
      renderLeadLabClampedSpPanel();
    }
    renderActiveTeamAndTrainingRoadmap();
    if ($("coach-qa-modal") && $("coach-qa-modal").style.display !== "none") {
      renderCoachQaContextAndStarters();
    }
    if (state.leadLab.result) {
      renderLeadLabPodium(state.leadLab.result);
      renderLeadLabPlaybook();
      renderLeadLabDrilldown();
    }
  }

  // -------------------------------------------------------------------------
  // Step 1: Searchable Saved Teams Picker + Safe Clear vs Confirmed DB Delete
  // -------------------------------------------------------------------------
  function computeReplayOverlap(roster, side) {
    if (!state.previewData) return 0;
    const prevList =
      side === "t1" ? state.previewData.trainer_1_preview : state.previewData.trainer_2_preview;
    if (!prevList || !prevList.length) return 0;
    const prevSet = new Set(prevList.map((m) => normStr(m.species)));
    let hits = 0;
    (roster.species || []).forEach((sp) => {
      const n = normStr(sp);
      if (prevSet.has(n)) hits += 1;
    });
    return hits;
  }

  function renderSavedTeamsList(side) {
    const box = $(`${side}-saved-teams`);
    if (!box) return;
    const isEs = state.lang === "es";
    const rosters = (state.app && state.app.rosters) || [];
    const rawQ = (state.searchQuery[side] || "").trim().toLowerCase();
    const tokens = rawQ ? rawQ.split(/\s+/).filter(Boolean) : [];

    // Filter by multi-token match across display_name, trainer_hint, and all 6 Pokémon species
    const filtered = rosters
      .map((r) => ({ roster: r, overlap: computeReplayOverlap(r, side) }))
      .filter(({ roster }) => {
        if (!tokens.length) return true;
        const haystack = [
          roster.display_name || "",
          roster.trainer_hint || "",
          ...(roster.species || []),
        ]
          .join(" ")
          .toLowerCase();
        return tokens.every((tok) => haystack.includes(tok));
      })
      .sort((a, b) => b.overlap - a.overlap);

    if (!filtered.length) {
      box.innerHTML = `<div class="muted-xs" style="padding:6px 8px">${
        rosters.length
          ? (isEs ? "Ningún equipo guardado coincide con ese filtro." : "No saved team matches that filter.")
          : (isEs ? "No hay equipos guardados aún. Usa 'Pegar Paste' para añadir uno." : "No saved teams yet. Click 'Paste Sheet' to add one.")
      }</div>`;
      return;
    }

    const delLabel = isEs ? "Eliminar" : "Delete";
    const delTitle = isEs ? "Eliminar permanentemente de DuckDB" : "Permanently delete from DuckDB";

    box.innerHTML = filtered
      .map(({ roster, overlap }) => {
        const isSel = state.selectedRosterId[side] === roster.roster_id;
        const spIcons = (roster.species_sprites || [])
          .map((m) =>
            m.sprite_url
              ? `<img class="mini-sprite" src="${escapeHtml(m.sprite_url)}" title="${escapeHtml(m.species)}" alt="${escapeHtml(m.species)}" loading="lazy" />`
              : `<span class="muted-xs">${escapeHtml(m.species)}</span>`
          )
          .join("");
        const overlapHtml =
          overlap > 0
            ? `<span class="match-badge">${overlap}/6 ${isEs ? "match" : "match"}</span>`
            : "";
        return `<div class="saved-team-item ${isSel ? "selected" : ""}" data-select-side="${side}" data-roster-id="${escapeHtml(roster.roster_id)}">
          <div class="saved-team-main">
            <div class="saved-team-name">${escapeHtml(roster.display_name)}${overlapHtml}</div>
            <div class="saved-team-sprites">${spIcons}</div>
          </div>
          <button class="btn-db-del" type="button" data-delete-side="${side}" data-roster-id="${escapeHtml(roster.roster_id)}" data-roster-name="${escapeHtml(roster.display_name)}" title="${delTitle}">${delLabel}</button>
        </div>`;
      })
      .join("");

    // Wire click-to-select team
    box.querySelectorAll("[data-select-side]").forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target && ev.target.closest("[data-delete-side]")) return;
        const rid = row.dataset.rosterId;
        selectSavedRoster(side, rid);
      });
    });

    // Wire explicit confirmed DB delete (which ALSO clears active selection & sprites if selected!)
    box.querySelectorAll("[data-delete-side]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const rid = btn.dataset.rosterId;
        const rname = btn.dataset.rosterName || rid;
        const confirmMsg = isEs
          ? `¿Eliminar permanentemente "${rname}" de tu base de datos DuckDB?`
          : `Permanently delete "${rname}" from your DuckDB database?`;
        if (!window.confirm(confirmMsg)) return;

        const res = await fetch("/api/rosters/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ roster_id: rid }),
        });
        const d = await res.json();
        if (d.rosters && state.app) {
          state.app.rosters = d.rosters;
          // Clear whichever card(s) had this deleted roster loaded!
          ["t1", "t2"].forEach((s) => {
            if (state.selectedRosterId[s] === rid) {
              clearSideSelection(s);
            } else {
              renderSavedTeamsList(s);
            }
          });
        }
      });
    });
  }

  function selectSavedRoster(side, rosterId) {
    const rosters = (state.app && state.app.rosters) || [];
    const found = rosters.find((r) => r.roster_id === rosterId);
    if (!found) return;
    state.selectedRosterId[side] = found.roster_id;
    $(`${side}-paste-input`).value = found.paste_text;
    $(`${side}-paste-drawer`).style.display = "none";
    if (side === "t2") {
      state.t2Inference = null;
      state.t2UserSpreads = {};
      if ($("t2-clamped-sp-panel")) $("t2-clamped-sp-panel").style.display = "none";
      if ($("t2-ots-mon-grid")) $("t2-ots-mon-grid").style.display = "flex";
    }
    renderSavedTeamsList(side);
    validateAndRenderSide(side, found.paste_text);
    updateLaunchReadiness();
  }

  function clearSideSelection(side) {
    state.selectedRosterId[side] = null;
    $(`${side}-paste-input`).value = "";
    if (side === "t1") {
      state.t1Validation = null;
    } else {
      state.t2Validation = null;
      state.t2Inference = null;
      state.t2UserSpreads = {};
      if ($("t2-clamped-sp-panel")) $("t2-clamped-sp-panel").style.display = "none";
      if ($("t2-ots-mon-grid")) $("t2-ots-mon-grid").style.display = "flex";
    }
    renderSavedTeamsList(side);
    renderOtsMonGrid(`${side}-ots-mon-grid`, `${side}-sp-status`, null);
    updateLaunchReadiness();
  }

  function hasActiveTrainer1Team() {
    if (state.selectedRosterId.t1) return true;
    if ($("t1-paste-input") && $("t1-paste-input").value.trim()) return true;
    if (state.t1Validation && state.t1Validation.pokemon && state.t1Validation.pokemon.length) return true;
    if (state.previewData && state.previewData.trainer_1_evless_ots_paste) return true;
    return false;
  }

  function updateLaunchReadiness() {
    const btn = $("btn-launch-analysis");
    if (!btn) return;
    const isEs = state.lang === "es";
    const hasReplay = Boolean((state.bo3Replays && state.bo3Replays.length) || state.rawReplayText);
    const hasT1 = hasActiveTrainer1Team();
    if (!hasReplay) {
      btn.disabled = true;
      btn.title = isEs ? "Carga al menos un replay primero." : "Load at least one replay first.";
      return;
    }
    if (!hasT1) {
      btn.disabled = true;
      btn.title = isEs
        ? "Selecciona tu equipo guardado (Team DB) o pega tu 66-SP de trainer_1 antes de analizar."
        : "Select your saved Team DB roster or paste your 66-SP trainer_1 team before launching analysis.";
      return;
    }
    btn.disabled = false;
    btn.title = "";
  }

  function buildCurrentT2InferredPaste() {
    if (!state.t2Inference || !state.t2Inference.pokemon || !state.t2Inference.pokemon.length) return "";
    return state.t2Inference.pokemon
      .map((m) => {
        const sp = state.t2UserSpreads[m.base_species] || m.default_spread || {};
        const header = m.item ? `${m.base_species} @ ${m.item}` : m.base_species;
        const spParts = STAT_KEYS.filter((k) => Number(sp[k] || 0) > 0).map(
          (k) => `${sp[k]} ${STAT_LABELS[k]}`
        );
        const lines = [header, `Ability: ${m.ability || "None"}`, "Level: 50"];
        if (spParts.length) lines.push(`EVs: ${spParts.join(" / ")}`);
        lines.push(`${m.nature || "Serious"} Nature`);
        (m.moves || []).filter(Boolean).slice(0, 4).forEach((mv) => lines.push(`- ${mv}`));
        return lines.join("\n");
      })
      .join("\n\n");
  }

  function buildCtsSheetPayload() {
    if (!state.t2Inference || !state.t2Inference.pokemon || !state.t2Inference.pokemon.length) return null;
    return state.t2Inference.pokemon.map((m) => {
      const sp = state.t2UserSpreads[m.base_species] || m.active_spread || m.default_spread || {};
      const cleanMoves = (m.moves || []).map((x) => String(x || "").trim()).filter(Boolean).slice(0, 4);
      const userMoves = (m.move_details || [])
        .filter((md) => md && md.source === "user" && md.name)
        .map((md) => md.name);
      return {
        species: m.base_species,
        base_species: m.base_species,
        item: String(m.item || "").trim(),
        ability: String(m.ability || "").trim(),
        nature: String(m.nature || "Serious").trim(),
        moves: cleanMoves,
        spread: Object.assign({}, sp),
        item_user_edited: m.item_source === "user" || Boolean(m._itemUserEdited),
        ability_user_edited: m.ability_source === "user" || Boolean(m._abilityUserEdited),
        user_moves: userMoves,
      };
    });
  }

  function hideBo1PovPicker() {
    state.pendingPovPayload = null;
    const bar = $("bo1-pov-picker-bar");
    if (bar) {
      bar.style.display = "none";
      bar.innerHTML = "";
    }
  }

  function renderBo1PovPicker(players, payloadCtx) {
    const bar = $("bo1-pov-picker-bar");
    if (!bar) return;
    const isEs = state.lang === "es";
    state.pendingPovPayload = payloadCtx;
    const btnsHtml = (players || [])
      .map(
        (pl) =>
          `<button type="button" class="btn btn-greatball btn-xs" data-pick-pov="${escapeHtml(pl)}">${escapeHtml(pl)}</button>`
      )
      .join("");
    bar.style.display = "flex";
    bar.innerHTML = `<div class="muted-sm"><strong style="color:var(--text)">${
      isEs ? "¿Cuál jugador eres en este replay?" : "Which player are you in this replay?"
    }</strong> ${
      isEs ? "Haz clic en tu nickname para guardarlo y continuar:" : "Click your nickname to save it and continue:"
    }</div><div class="bo1-pov-picker-actions">${btnsHtml}</div>`;
    bar.querySelectorAll("[data-pick-pov]").forEach((btn) => {
      btn.onclick = async () => {
        const chosen = btn.dataset.pickPov;
        if (!chosen) return;
        const existingNicks = (($("setup-my-nicknames") && $("setup-my-nicknames").value) || "")
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean);
        if (!existingNicks.some((x) => x.toLowerCase() === chosen.toLowerCase())) {
          existingNicks.push(chosen);
        }
        const merged = existingNicks.join(", ");
        state.showdownNicknames = merged;
        if ($("setup-my-nicknames")) $("setup-my-nicknames").value = merged;
        await fetch("/api/profile", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ showdown_nicknames: merged }),
        });
        const ctx = state.pendingPovPayload;
        hideBo1PovPicker();
        if (ctx && ctx.mode === "bo1_cts") {
          await handleBo1ReplayInput(ctx.raw_input, ctx.filename, false, chosen);
        } else if (ctx && ctx.replays) {
          await handleBo3ReplayFiles(ctx.replays, false, chosen);
        }
      };
    });
  }

  function renderBo1MatchStrip() {
    const bo1El = $("setup-bo1-strip");
    const bo3El = $("setup-bo3-tabs");
    const isEs = state.lang === "es";
    if (!bo1El) return;
    if (state.coachMatchMode !== "bo1_cts" || !state.previewData) {
      bo1El.style.display = "none";
      bo1El.innerHTML = "";
      return;
    }
    if (bo3El) {
      bo3El.style.display = "none";
      bo3El.innerHTML = "";
    }
    const p = state.previewData;
    const isWin = Boolean(p.is_t1_win || (p.winner && p.trainer_1_name && p.winner.toLowerCase() === p.trainer_1_name.toLowerCase()));
    const resCls = isWin ? "win" : p.winner ? "loss" : "unk";
    const resTxt = isWin ? "W" : p.winner ? "L" : "—";
    const fname = (state.bo1Replay && state.bo1Replay.filename) || p.filename || "Bo1 Replay";
    bo1El.style.display = "flex";
    bo1El.innerHTML = `<div class="bo1-match-strip-left">
        <span class="match-mode-badge cts">Bo1 CTS</span>
        <span class="bo3-res-dot ${resCls}">${resTxt}</span>
        <strong>${escapeHtml(fname)}</strong>
        <span class="muted-xs">${Number(p.num_turns || 0)} ${isEs ? "turnos" : "turns"}</span>
      </div>
      <div class="bo1-match-strip-right">
        <button type="button" class="btn btn-ghost btn-xs" id="btn-bo1-replace">${isEs ? "Cambiar replay" : "Replace replay"}</button>
        <button type="button" class="btn btn-ghost btn-xs" id="btn-bo1-clear">${isEs ? "Limpiar partida" : "Clear match"}</button>
      </div>`;
    if ($("btn-bo1-replace")) {
      $("btn-bo1-replace").onclick = () => {
        if ($("replay-dropzone")) $("replay-dropzone").style.display = "block";
      };
    }
    if ($("btn-bo1-clear")) {
      $("btn-bo1-clear").onclick = () => clearBo1Match();
    }
  }

  function clearBo1Match() {
    state.bo1Replay = null;
    state.bo3Replays = [];
    state.bo3GamesMeta = [];
    state.rawReplayText = "";
    state.previewData = null;
    state.activeGameIndex = 0;
    state.t2Inference = null;
    state.t2UserSpreads = {};
    state.t2CtsDirty = false;
    hideBo1PovPicker();
    if (state.app) state.app.bo3_games = [];
    if ($("replay-dropzone")) $("replay-dropzone").style.display = "block";
    if ($("detected-match-bar")) $("detected-match-bar").style.display = "none";
    if ($("btn-launch-analysis")) $("btn-launch-analysis").disabled = true;
    renderBo1MatchStrip();
    renderBo3GameTabs();
    renderClampedSpPanel();
    if ($("setup-status-msg")) {
      $("setup-status-msg").textContent =
        state.lang === "es"
          ? "Partida Bo1 limpiada. Arrastra o selecciona un replay (.html, .log, .txt)."
          : "Bo1 match cleared. Drop or select a replay (.html, .log, .txt).";
    }
  }

  // -------------------------------------------------------------------------
  // Bo3 Game Switcher & Ephemeral Clamped 66-SP Slider Workbench
  // -------------------------------------------------------------------------
  function renderBo3GameTabs() {
    const isEs = state.lang === "es";
    const setupGames = state.bo3GamesMeta || [];
    const activeGames =
      (state.app && state.app.bo3_games && state.app.bo3_games.length
        ? state.app.bo3_games
        : setupGames) || [];

    // Strict separation: Bo1 CTS NEVER renders Bo3 queue strip or "Serie completa (3/3)"!
    const setupEl = $("setup-bo3-tabs");
    if (state.coachMatchMode === "bo1_cts") {
      if (setupEl) {
        setupEl.style.display = "none";
        setupEl.innerHTML = "";
      }
      renderBo1MatchStrip();
      const runContainersBo1 = [$("pipeline-bo3-tabs"), $("review-bo3-tabs")];
      runContainersBo1.forEach((el) => {
        if (el) {
          el.style.display = "none";
          el.innerHTML = "";
        }
      });
      return;
    }

    if ($("setup-bo1-strip")) {
      $("setup-bo1-strip").style.display = "none";
      $("setup-bo1-strip").innerHTML = "";
    }

    // 1. Setup Queue Strip (strictly Bo3 OTS mode): +Agregar Juego (up to 3), × remove, & Limpiar serie
    if (setupEl) {
      if (!setupGames.length) {
        setupEl.style.display = "none";
        setupEl.innerHTML = "";
      } else {
        const canAddMore = state.bo3Replays.length < 3 && state.rawReplayText !== "__SAMPLE__";
        const isFullSeries = setupGames.length >= 3;
        const chipsHtml = setupGames
          .map((g, idx) => {
            const isAct = idx === state.activeGameIndex;
            const resCls = g.is_t1_win ? "win" : g.winner ? "loss" : "unk";
            const resTxt = g.is_t1_win ? "W" : g.winner ? "L" : "—";
            const lbl = isEs ? `Juego ${g.game_index}` : `Game ${g.game_index}`;
            const rmBtn =
              state.bo3Replays.length > 0
                ? `<button type="button" class="bo3-remove-x" data-bo3-remove="${idx}" title="${isEs ? "Quitar este juego" : "Remove this game"}">&times;</button>`
                : "";
            return `<span class="bo3-chip-wrap">
              <button type="button" class="bo3-tab-btn ${isAct ? "active" : ""}" data-bo3-idx="${idx}" title="${escapeHtml(g.filename || lbl)}">
                <span>${lbl}</span>
                <span class="bo3-res-dot ${resCls}">${resTxt}</span>
                <span class="muted-xs">${g.num_turns}t</span>
              </button>
              ${rmBtn}
            </span>`;
          })
          .join("");
        const addBtnHtml = canAddMore
          ? `<button type="button" class="btn btn-greatball btn-xs" id="btn-bo3-add-game">+ ${
              isEs ? `Agregar Juego (${setupGames.length}/3)` : `Add Game (${setupGames.length}/3)`
            }</button>`
          : isFullSeries
            ? `<span class="cyber-pill cyan-pill">${isEs ? "Serie completa (3/3)" : "Full Bo3 (3/3)"}</span>`
            : "";
        const clearBtnHtml = `<button type="button" class="btn btn-ghost btn-xs" id="btn-bo3-clear-series">${
          isEs ? "Limpiar serie" : "Clear series"
        }</button>`;
        setupEl.style.display = "flex";
        setupEl.innerHTML = `${chipsHtml}<span class="bo3-queue-actions">${addBtnHtml}${clearBtnHtml}</span>`;
        setupEl.querySelectorAll("[data-bo3-idx]").forEach((btn) => {
          btn.addEventListener("click", () => switchBo3Game(parseInt(btn.dataset.bo3Idx, 10)));
        });
        setupEl.querySelectorAll("[data-bo3-remove]").forEach((btn) => {
          btn.addEventListener("click", () => removeBo3ReplayAt(parseInt(btn.dataset.bo3Remove, 10)));
        });
        const addBtn = $("btn-bo3-add-game");
        if (addBtn) {
          addBtn.addEventListener("click", () => {
            const inp = $("replay-add-file-input");
            if (inp) inp.click();
          });
        }
        const clrBtn = $("btn-bo3-clear-series");
        if (clrBtn) {
          clrBtn.addEventListener("click", () => clearBo3Series());
        }
      }
    }

    // 2. Pipeline & Review Game Switcher Tabs
    const runContainers = [$("pipeline-bo3-tabs"), $("review-bo3-tabs")];
    if (activeGames.length <= 1) {
      runContainers.forEach((el) => {
        if (el) {
          el.style.display = "none";
          el.innerHTML = "";
        }
      });
      return;
    }

    const html = activeGames
      .map((g, idx) => {
        const isAct = idx === state.activeGameIndex;
        const resCls = g.is_t1_win ? "win" : g.winner ? "loss" : "unk";
        const resTxt = g.is_t1_win ? "W" : g.winner ? "L" : "—";
        const lbl = isEs ? `Juego ${g.game_index}` : `Game ${g.game_index}`;
        return `<button type="button" class="bo3-tab-btn ${isAct ? "active" : ""}" data-bo3-idx="${idx}" title="${escapeHtml(g.filename || lbl)}">
          <span>${lbl}</span>
          <span class="bo3-res-dot ${resCls}">${resTxt}</span>
          <span class="muted-xs">${g.num_turns}t</span>
        </button>`;
      })
      .join("");

    runContainers.forEach((el) => {
      if (!el) return;
      el.style.display = el.classList.contains("bo3-tabs-inline") ? "inline-flex" : "flex";
      el.innerHTML = html;
      el.querySelectorAll("[data-bo3-idx]").forEach((btn) => {
        btn.addEventListener("click", () => switchBo3Game(parseInt(btn.dataset.bo3Idx, 10)));
      });
    });
  }

  function clearBo3Series() {
    state.bo1Replay = null;
    state.bo3Replays = [];
    state.bo3GamesMeta = [];
    state.rawReplayText = "";
    state.previewData = null;
    state.activeGameIndex = 0;
    state.bo3TurnCache = {};
    state.t2Inference = null;
    state.t2UserSpreads = {};
    state.t2CtsDirty = false;
    hideBo1PovPicker();
    if (state.app) state.app.bo3_games = [];
    if ($("replay-dropzone")) $("replay-dropzone").style.display = "block";
    if ($("detected-match-bar")) $("detected-match-bar").style.display = "none";
    if ($("btn-launch-analysis")) $("btn-launch-analysis").disabled = true;
    renderBo3GameTabs();
    renderClampedSpPanel();
    if ($("setup-status-msg")) {
      $("setup-status-msg").textContent =
        state.lang === "es"
          ? "Serie limpiada. Arrastra o selecciona 1 a 3 replays (.html, .log, .txt)."
          : "Series cleared. Drop or select 1 to 3 replay files (.html, .log, .txt).";
    }
  }

  async function removeBo3ReplayAt(idx) {
    if (!state.bo3Replays.length || idx < 0 || idx >= state.bo3Replays.length) return;
    const remaining = state.bo3Replays.filter((_, i) => i !== idx);
    if (!remaining.length) {
      clearBo3Series();
      return;
    }
    const pov = ($("setup-pov-select") && $("setup-pov-select").value) || null;
    await handleBo3ReplayFiles(remaining, false, pov);
  }

  async function switchBo3Game(targetIdx) {
    if (targetIdx === state.activeGameIndex) return;
    if (state.activeStep === "setup" || !state.app || !state.app.bo3_games || !state.app.bo3_games.length) {
      state.activeGameIndex = targetIdx;
      const g = state.bo3GamesMeta[targetIdx];
      if (g && $("detected-turns-label")) {
        $("detected-turns-label").textContent = `${g.num_turns} ${state.lang === "es" ? "turnos" : "turns"}`;
      }
      renderBo3GameTabs();
      return;
    }

    // Save current game's computed turn results & LLM comments into client Bo3 cache
    state.bo3TurnCache[state.activeGameIndex] = {
      turnResults: state.turnResults,
      llmCommentsByTurn: state.llmCommentsByTurn,
      llmMeta: state.llmMeta,
      pipelineLogs: state.pipelineLogs,
      matchSummary: state.matchSummary,
      currentTurn: state.currentTurn,
      autoPausedTurns: state.autoPausedTurns,
    };

    if (state.activeStream) {
      await cancelActiveStream();
    }

    const res = await fetch("/api/bo3/select-game", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ game_index: targetIdx }),
    });
    const summary = await res.json();
    if (summary.error) {
      $("setup-status-msg").textContent = `Error: ${summary.error}`;
      return;
    }

    state.app = summary;
    state.activeGameIndex = summary.active_game_index || 0;
    const cached = state.bo3TurnCache[state.activeGameIndex];
    if (cached) {
      state.turnResults = cached.turnResults || {};
      state.llmCommentsByTurn = cached.llmCommentsByTurn || {};
      state.llmMeta = cached.llmMeta || null;
      state.pipelineLogs = cached.pipelineLogs || [];
      state.matchSummary = cached.matchSummary || null;
      state.currentTurn = cached.currentTurn || 1;
      state.autoPausedTurns = cached.autoPausedTurns || {};
    } else {
      state.turnResults = {};
      state.llmCommentsByTurn = {};
      state.llmMeta = null;
      state.pipelineLogs = [];
      state.matchSummary = null;
      state.currentTurn = 1;
      state.autoPausedTurns = {};
    }

    renderBo3GameTabs();
    updateReviewHeaderMeta();
    $("showdown-iframe").src = `/api/replay-player?ts=${Date.now()}`;
    renderPipelineLogs();
    renderTimeline();

    if (cached && Object.keys(cached.turnResults || {}).length >= (summary.replay ? summary.replay.num_turns : 1)) {
      if (cached.matchSummary) renderMatchSummaryUI(cached.matchSummary);
      if (state.activeStep === "review") {
        selectTurn(state.currentTurn || 1, true, false);
      }
    } else if (state.activeStep === "pipeline" || state.activeStep === "review") {
      setStep("pipeline");
      openPipelineStream(1);
    }
  }

  function updateClampedStatusBadge() {
    const statusEl = $("t2-sp-status");
    const inf = state.t2Inference;
    if (!statusEl || !inf || !inf.pokemon) return;
    const isEs = state.lang === "es";
    let allComplete = true;
    let remainingTotal = 0;
    inf.pokemon.forEach((m) => {
      const sp = state.t2UserSpreads[m.base_species] || m.default_spread || {};
      const sum = STAT_KEYS.reduce((acc, k) => acc + Number(sp[k] || 0), 0);
      if (sum !== 66) {
        allComplete = false;
        remainingTotal += Math.max(0, 66 - sum);
      }
    });
    if (allComplete) {
      statusEl.className = "sp-status ok";
      statusEl.textContent = isEs
        ? `${inf.pokemon.length} Pokémon · 66-SP Resuelto`
        : `${inf.pokemon.length} Pokémon · 66-SP Solved`;
    } else {
      statusEl.className = "sp-status warn";
      statusEl.textContent = isEs
        ? `Faltan ${remainingTotal} SP por asignar`
        : `${remainingTotal} SP left to assign`;
    }
  }

  function formatStructuredMarkdownHtml(rawText) {
    const raw = String(rawText || "").trim();
    if (!raw) return "";
    const inlineFmt = (line) =>
      escapeHtml(line)
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, "$1<em>$2</em>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");
    const lines = raw.split(/\r?\n/);
    const blocks = [];
    let listItems = [];
    let codeLines = null;
    let tableRows = null;

    const flushList = () => {
      if (listItems.length) {
        blocks.push(`<ul>${listItems.map((li) => `<li>${li}</li>`).join("")}</ul>`);
        listItems = [];
      }
    };
    const flushTable = () => {
      if (tableRows && tableRows.length) {
        const hdr = tableRows[0];
        const body = tableRows.slice(1).filter((row) => !row.every((c) => /^[-:\s]+$/.test(c)));
        const ths = hdr.map((c) => `<th>${inlineFmt(c)}</th>`).join("");
        const trs = body
          .map((r) => `<tr>${r.map((c) => `<td>${inlineFmt(c)}</td>`).join("")}</tr>`)
          .join("");
        blocks.push(`<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`);
      }
      tableRows = null;
    };

    lines.forEach((rawLn) => {
      const trimmed = rawLn.trim();
      if (trimmed.startsWith("```")) {
        flushList();
        flushTable();
        if (codeLines === null) {
          codeLines = [];
        } else {
          blocks.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
          codeLines = null;
        }
        return;
      }
      if (codeLines !== null) {
        codeLines.push(rawLn);
        return;
      }
      if (!trimmed) {
        flushList();
        flushTable();
        return;
      }
      if (trimmed.startsWith("|") && trimmed.endsWith("|") && trimmed.split("|").length >= 3) {
        flushList();
        const cells = trimmed
          .slice(1, -1)
          .split("|")
          .map((c) => c.trim());
        if (!tableRows) tableRows = [];
        tableRows.push(cells);
        return;
      }
      flushTable();
      const mHead = trimmed.match(/^(#{2,4})\s+(.*)$/);
      if (mHead) {
        flushList();
        const tag = mHead[1].length <= 3 ? "h3" : "h4";
        blocks.push(`<${tag}>${inlineFmt(mHead[2])}</${tag}>`);
        return;
      }
      const mBullet = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
      if (mBullet) {
        listItems.push(inlineFmt(mBullet[1]));
      } else {
        flushList();
        blocks.push(`<p>${inlineFmt(trimmed)}</p>`);
      }
    });
    if (codeLines !== null && codeLines.length) {
      blocks.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
    }
    flushList();
    flushTable();
    return `<div class="md-formatted">${blocks.join("")}</div>`;
  }

  function getSpeciesLearnsetDatalistId(speciesName) {
    const cat = state.catalogOptions;
    if (!cat || !cat.learnsets || !speciesName) return "dl-cts-moves";
    const spKey = String(speciesName || "").split("-Mega")[0].toLowerCase().replace(/[^a-z0-9]/g, "");
    const legal = cat.learnsets[spKey];
    if (!legal || !legal.length) return "dl-cts-moves";
    const dlId = `dl-cts-mv-${spKey}`;
    if (!document.getElementById(dlId)) {
      const host = $("cts-species-datalists-host");
      if (host) {
        const dl = document.createElement("datalist");
        dl.id = dlId;
        dl.innerHTML = legal.map((mv) => `<option value="${escapeHtml(mv)}"></option>`).join("");
        host.appendChild(dl);
      }
    }
    return dlId;
  }

  async function ensureCatalogOptionsLoaded(forceReload) {
    if (state.catalogOptions && state.catalogOptions.regulation === state.activeRegulation && !forceReload) {
      return state.catalogOptions;
    }
    try {
      const res = await fetch("/api/catalog/options");
      const d = await res.json();
      if (d && d.ok) {
        state.catalogOptions = d;
        if ($("cts-species-datalists-host")) $("cts-species-datalists-host").innerHTML = "";
        if ($("dl-cts-species")) {
          // Base Champions species only (exclude Mega battle forms from manual CTS bench add)
          $("dl-cts-species").innerHTML = (d.species || [])
            .filter((s) => !s.is_mega_forme)
            .map((s) => `<option value="${escapeHtml(s.name)}"></option>`)
            .join("");
        }
        if ($("dl-cts-items")) {
          $("dl-cts-items").innerHTML = (d.items || [])
            .map((it) => `<option value="${escapeHtml(it.name)}"></option>`)
            .join("");
        }
        if ($("dl-cts-abilities")) {
          $("dl-cts-abilities").innerHTML = (d.abilities || [])
            .map((ab) => `<option value="${escapeHtml(ab)}"></option>`)
            .join("");
        }
        if ($("dl-cts-moves")) {
          $("dl-cts-moves").innerHTML = (d.moves || [])
            .map((mv) => `<option value="${escapeHtml(mv.name)}"></option>`)
            .join("");
        }
        return d;
      }
    } catch (_err) {
      // Ignore offline fetch failure
    }
    return null;
  }

  function setCoachMatchMode(mode, preserveLoaded) {
    const norm = mode === "bo3_ots" ? "bo3_ots" : "bo1_cts";
    state.coachMatchMode = norm;
    const isBo1 = norm === "bo1_cts";
    const isEs = state.lang === "es";
    if (!preserveLoaded) {
      state.t2CtsVisualEdit = isBo1;
    }
    if ($("btn-setup-mode-bo1")) {
      $("btn-setup-mode-bo1").classList.toggle("active", isBo1);
      $("btn-setup-mode-bo1").setAttribute("aria-selected", isBo1 ? "true" : "false");
    }
    if ($("btn-setup-mode-bo3")) {
      $("btn-setup-mode-bo3").classList.toggle("active", !isBo1);
      $("btn-setup-mode-bo3").setAttribute("aria-selected", !isBo1 ? "true" : "false");
    }
    if ($("replay-file-input")) {
      $("replay-file-input").multiple = !isBo1;
    }
    if ($("t2-flow-mode-chip")) {
      $("t2-flow-mode-chip").textContent = isBo1 ? "Bo1 CTS" : "Bo3 OTS";
    }
    if ($("lbl-bo3-subtag")) {
      $("lbl-bo3-subtag").textContent = isBo1 ? "REPLAY COACH · BO1 CTS" : "REPLAY COACH · BO3 OTS";
    }
    if ($("lbl-dropzone-title")) {
      $("lbl-dropzone-title").textContent = isBo1
        ? (isEs ? "Arrastra tu Replay Bo1 Closed Sheet (.html, .log, .txt)" : "Drop your Bo1 Closed-Sheet Replay (.html, .log, .txt)")
        : (isEs ? "Arrastra 1 a 3 Replays de Serie Bo3 OTS (.html, .log, .txt)" : "Drop 1 to 3 Bo3 OTS Replay files (.html, .log, .txt)");
    }
    if ($("lbl-dropzone-sub")) {
      $("lbl-dropzone-sub").textContent = isBo1
        ? (isEs
            ? "Infiere los Pokémon del rival con pistas + DuckDB y abre el editor nativo CTS de objetos, movimientos y 66 SP."
            : "Infers opponent sets from replay clues + DuckDB meta and opens the native CTS item, move, and 66-SP builder.")
        : (isEs
            ? "Combina las partidas G1–G3 sobre la hoja abierta (|showteam| u OTS) para acotar el 66-SP rival."
            : "Pools G1–G3 damage and speed observations against the opponent's open team sheet to clamp 66-SP bounds.");
    }
    if ($("lbl-pick-file")) {
      $("lbl-pick-file").textContent = isBo1
        ? (isEs ? "Seleccionar replay Bo1" : "Select Bo1 replay")
        : (isEs ? "Seleccionar replay(s) Bo3" : "Select Bo3 replay(s)");
    }
    const searchRow = $("t2-ots-search-row");
    const savedBox = $("t2-saved-teams");
    if (searchRow && savedBox) {
      const hideSavedRivals = isBo1 && Boolean(state.t2Inference);
      searchRow.style.display = hideSavedRivals ? "none" : "flex";
      savedBox.style.display = hideSavedRivals ? "none" : "block";
    }
    if (isBo1) {
      ensureCatalogOptionsLoaded(false);
    }
    renderBo3GameTabs();
    if (state.t2Inference) {
      renderClampedSpPanel();
    } else if ($("t2-sp-status") && !state.t2Validation) {
      $("t2-sp-status").className = "sp-status";
      $("t2-sp-status").textContent = isBo1
        ? (isEs ? "Esperando replay Bo1" : "Awaiting Bo1 replay")
        : (isEs ? "Sin OTS" : "No OTS");
    }
  }

  function renderClampedSpPanel() {
    const panel = $("t2-clamped-sp-panel");
    const grid = $("t2-ots-mon-grid");
    const list = $("t2-clamped-sp-list");
    const inf = state.t2Inference;
    if (!panel || !list) return;

    if (!inf || !inf.pokemon || !inf.pokemon.length) {
      panel.style.display = "none";
      if (grid) grid.style.display = "flex";
      if ($("t2-ots-search-row")) $("t2-ots-search-row").style.display = "flex";
      if ($("t2-saved-teams")) $("t2-saved-teams").style.display = "block";
      return;
    }

    const isEs = state.lang === "es";
    const isCs = Boolean(inf.closed_sheet_inferred || state.coachMatchMode === "bo1_cts");
    const showVisualEditor = Boolean(state.t2CtsVisualEdit);
    state.t2ExpandedSliders = state.t2ExpandedSliders || {};
    panel.style.display = "block";
    if (grid) grid.style.display = "none";
    if ($("t2-ots-search-row")) $("t2-ots-search-row").style.display = isCs ? "none" : "flex";
    if ($("t2-saved-teams")) $("t2-saved-teams").style.display = isCs ? "none" : "block";

    const gLbl = inf.games_pooled > 1 ? `Bo3 (${inf.games_pooled}G)` : "Bo1";
    if ($("t2-solver-meta-badge")) {
      $("t2-solver-meta-badge").textContent = isCs
        ? (isEs ? `${gLbl} · CTS Rival` : `${gLbl} · Opponent CTS`)
        : `${gLbl} · OTS 66-SP`;
      $("t2-solver-meta-badge").classList.toggle("closed-sheet", isCs);
    }
    if ($("t2-solver-meta-sub")) {
      $("t2-solver-meta-sub").textContent = `${inf.total_smogon_calcs} calcs · ${inf.elapsed_ms}ms`;
    }
    if ($("t2-clamped-sp-hint")) {
      $("t2-clamped-sp-hint").textContent = isCs
        ? (isEs
            ? "OBS = visto en replay · META = estimado por DuckDB. Edita objeto, habilidad, naturaleza o movimientos directamente en cada tarjeta."
            : "OBS = observed in replay · META = DuckDB prior. Edit item, ability, nature, or moves directly on any card below.")
        : (isEs
            ? "Los rangos fijos (LOCK) y acotados provienen de daño/velocidad observados en la serie. Ajusta los SP libres."
            : "Locked (LOCK) and bounded intervals come from observed damage & speed proofs across the series. Adjust open SP freely.");
    }
    if ($("btn-t2-reclamp-cts")) {
      $("btn-t2-reclamp-cts").style.display = state.t2CtsDirty ? "inline-flex" : "none";
      $("btn-t2-reclamp-cts").textContent = isEs ? "Recalcular Límites SP" : "Re-clamp SP";
    }
    if ($("btn-t2-cts-visual-toggle")) {
      $("btn-t2-cts-visual-toggle").classList.toggle("active", showVisualEditor);
      $("btn-t2-cts-visual-toggle").textContent = showVisualEditor
        ? (isEs ? "Cerrar Editor" : "Close Editor")
        : (isEs ? "Personalizar Sets" : "Customize Sets");
    }
    if ($("btn-t2-toggle-sliders")) {
      $("btn-t2-toggle-sliders").textContent = state.t2AllSlidersExpanded
        ? (isEs ? "Ocultar SP" : "Hide SP")
        : (isEs ? "Sliders SP" : "SP Sliders");
    }
    if ($("btn-t2-edit-inferred")) {
      $("btn-t2-edit-inferred").textContent = isEs ? "Texto Paste" : "Raw Paste";
    }
    if ($("t2-cts-add-row")) {
      $("t2-cts-add-row").style.display = (isCs || showVisualEditor) && inf.pokemon.length < 6 ? "flex" : "none";
      if ($("t2-cts-add-species")) {
        $("t2-cts-add-species").placeholder = isEs
          ? "Añadir Pokémon de banca no revelado (ej. Incineroar)..."
          : "Add unrevealed bench Pokémon (e.g. Incineroar)...";
      }
      if ($("btn-t2-cts-add-mon")) {
        $("btn-t2-cts-add-mon").textContent = isEs ? "+ Añadir" : "+ Add";
      }
    }

    const catNatures = (state.catalogOptions && state.catalogOptions.natures) || [
      { name: "Adamant", label: "Adamant (+Atk -SpA)" },
      { name: "Jolly", label: "Jolly (+Spe -SpA)" },
      { name: "Modest", label: "Modest (+SpA -Atk)" },
      { name: "Timid", label: "Timid (+Spe -Atk)" },
      { name: "Bold", label: "Bold (+Def -Atk)" },
      { name: "Impish", label: "Impish (+Def -SpA)" },
      { name: "Calm", label: "Calm (+SpD -Atk)" },
      { name: "Careful", label: "Careful (+SpD -SpA)" },
      { name: "Brave", label: "Brave (+Atk -Spe)" },
      { name: "Quiet", label: "Quiet (+SpA -Spe)" },
      { name: "Relaxed", label: "Relaxed (+Def -Spe)" },
      { name: "Sassy", label: "Sassy (+SpD -Spe)" },
      { name: "Hardy", label: "Hardy (Neutral)" },
      { name: "Serious", label: "Serious (Neutral)" },
    ];
    const moveTypeMap = {};
    if (state.catalogOptions && state.catalogOptions.moves) {
      state.catalogOptions.moves.forEach((mv) => { moveTypeMap[mv.name.toLowerCase()] = mv.type; });
    }

    list.classList.toggle("cs-compact-grid", !state.t2AllSlidersExpanded && !showVisualEditor);
    list.classList.toggle("cts-editor-active", showVisualEditor);

    const speciesAbilityMap = {};
    if (state.catalogOptions && state.catalogOptions.species) {
      state.catalogOptions.species.forEach((s) => {
        if (s && s.name && Array.isArray(s.abilities) && s.abilities.length) {
          speciesAbilityMap[s.name.toLowerCase()] = s.abilities;
        }
      });
    }

    list.innerHTML = inf.pokemon
      .map((m, mIdx) => {
        const spObj = state.t2UserSpreads[m.base_species] || Object.assign({}, m.default_spread);
        state.t2UserSpreads[m.base_species] = spObj;
        const totSp = STAT_KEYS.reduce((a, k) => a + Number(spObj[k] || 0), 0);
        const remSp = 66 - totSp;
        const budCls = remSp === 0 ? "ok" : "warn";
        const budTxt = remSp === 0 ? "66 SP" : `${totSp}/66`;
        const clues = m.revealed_clues || {};
        const isExpanded = Boolean(state.t2AllSlidersExpanded || state.t2ExpandedSliders[m.base_species]);
        const lockedCount = STAT_KEYS.filter((sk) => m.bounds && m.bounds[sk] && m.bounds[sk].locked).length;

        const moveDetails = (m.move_details && m.move_details.length)
          ? m.move_details
          : (m.moves || []).map((mv) => ({
              name: mv,
              type: moveTypeMap[String(mv || "").toLowerCase()] || "Normal",
              source: isCs ? "meta" : "ots",
              revealed: !isCs,
            }));

        const srcPill = (src) => {
          if (!isCs) return "";
          const normS = src === "obs" ? "obs" : src === "user" ? "user" : "meta";
          const lbl = normS === "obs" ? "OBS" : normS === "user" ? "USER" : "META";
          return `<span class="cts-src-tag ${normS}">${lbl}</span>`;
        };

        const movesGridHtml = `<div class="cs-move-grid">${moveDetails
          .slice(0, 4)
          .map((mv) => {
            const pal = MOVE_TYPE_COLORS[mv.type] || MOVE_TYPE_COLORS.Normal;
            const mvSrc = mv.source || (mv.revealed ? "obs" : "meta");
            const revCls = isCs ? (mvSrc === "obs" || mvSrc === "user" ? "cs-move-rev" : "cs-move-prior") : "";
            return `<span class="gfx-move-pill ${revCls}" style="background:${pal[1]};border-color:${pal[2]}">${srcPill(mvSrc)}${escapeHtml(mv.name)}</span>`;
          })
          .join("")}</div>`;

        const itemSrc = m.item_source || (clues.item_revealed ? "obs" : m._itemUserEdited ? "user" : "meta");
        const abSrc = m.ability_source || (clues.ability_revealed ? "obs" : m._abilityUserEdited ? "user" : "meta");
        const itemSrcTag = srcPill(itemSrc);
        const abSrcTag = srcPill(abSrc);

        const curMoves4 = [0, 1, 2, 3].map((i) => {
          if (Array.isArray(m._editMoves4)) return m._editMoves4[i] || "";
          return (m.moves && m.moves[i]) || (moveDetails[i] && moveDetails[i].name) || "";
        });
        const natOptsHtml = catNatures
          .map((nt) => `<option value="${escapeHtml(nt.name)}" ${(m.nature || "Serious") === nt.name ? "selected" : ""}>${escapeHtml(nt.label)}</option>`)
          .join("");
        const legalAbs = speciesAbilityMap[String(m.base_species || "").toLowerCase()] || [];
        const abFieldHtml = legalAbs.length
          ? `<select class="cts-inline-select" data-cts-field="ability" data-mon-idx="${mIdx}">${[
              ...new Set([m.ability, ...legalAbs].filter(Boolean)),
            ]
              .map((ab) => `<option value="${escapeHtml(ab)}" ${ab === m.ability ? "selected" : ""}>${escapeHtml(ab)}</option>`)
              .join("")}</select>`
          : `<input type="text" list="dl-cts-abilities" class="cts-inline-input" data-cts-field="ability" data-mon-idx="${mIdx}" value="${escapeHtml(m.ability || "")}" placeholder="${isEs ? "Habilidad..." : "Ability..."}" />`;
        const moveDlId = getSpeciesLearnsetDatalistId(m.base_species);

        const inlineEditorHtml = showVisualEditor
          ? `<div class="cts-inline-editor" data-cts-editor="${mIdx}">
              <div class="cts-edit-row-3">
                <label class="cts-field">
                  <span class="cts-field-lbl">${isEs ? "Objeto" : "Item"}</span>
                  <input type="text" list="dl-cts-items" class="cts-inline-input" data-cts-field="item" data-mon-idx="${mIdx}" value="${escapeHtml(m.item || "")}" placeholder="${isEs ? "Objeto..." : "Item..."}" />
                </label>
                <label class="cts-field">
                  <span class="cts-field-lbl">${isEs ? "Habilidad" : "Ability"}</span>
                  ${abFieldHtml}
                </label>
                <label class="cts-field">
                  <span class="cts-field-lbl">${isEs ? "Naturaleza" : "Nature"}</span>
                  <select class="cts-inline-select" data-cts-field="nature" data-mon-idx="${mIdx}">${natOptsHtml}</select>
                </label>
              </div>
              <div class="cts-field">
                <span class="cts-field-lbl">${isEs ? "4 Movimientos (Learnset DuckDB)" : "4 Moves (DuckDB Learnset)"}</span>
                <div class="cts-moves-edit-grid">
                  ${curMoves4
                    .map(
                      (mvVal, mvSlot) =>
                        `<input type="text" list="${escapeHtml(moveDlId)}" class="cts-inline-input" data-cts-move-slot="${mvSlot}" data-mon-idx="${mIdx}" value="${escapeHtml(mvVal)}" placeholder="${isEs ? `Mov. ${mvSlot + 1}` : `Move ${mvSlot + 1}`}" />`
                    )
                    .join("")}
                </div>
              </div>
            </div>`
          : "";

        const spSummaryTxt = STAT_KEYS.filter((sk) => Number(spObj[sk] || 0) > 0)
          .map((sk) => `${spObj[sk]} ${STAT_LABELS[sk]}`)
          .join(" / ");

        const rowsHtml = STAT_KEYS.map((sk) => {
          const b = (m.bounds && m.bounds[sk]) || { min_sp: 0, max_sp: 32, locked: false, status: "unobserved", evidence: [] };
          const curVal = Number(spObj[sk] || 0);
          const l50 = calcChampionsL50Stat(sk, (m.base_stats || {})[sk], curVal, m.nature);
          const natDelta = getNatureDelta(m.nature, sk);
          const natCls = natDelta > 0 ? "nat-up" : natDelta < 0 ? "nat-down" : "";
          const natMark = natDelta > 0 ? "+" : natDelta < 0 ? "-" : "";

          let pillTxt = "";
          if (b.locked) pillTxt = `LOCK ${b.min_sp}`;
          else if (b.status === "bounded") pillTxt = `${b.min_sp}..${b.max_sp}`;
          else pillTxt = isEs ? "Libre" : "Open";

          const evTooltip = (b.evidence && b.evidence.length)
            ? b.evidence.join("\n")
            : (isEs ? "Sin restricción directa en el replay." : "No direct replay constraint.");

          const leftPct = (b.min_sp / 32.0) * 100.0;
          const widthPct = b.locked ? 4.0 : Math.max(3.0, ((b.max_sp - b.min_sp) / 32.0) * 100.0);

          return `<div class="sp-stat-row">
            <span class="sp-stat-lbl ${natCls}">${STAT_LABELS[sk]}${natMark}</span>
            <span class="sp-bound-pill ${b.status}" title="${escapeHtml(evTooltip)}">${escapeHtml(pillTxt)}</span>
            <div class="sp-slider-wrap">
              <div class="sp-track-bg">
                <div class="sp-track-feasible ${b.locked ? "pinned" : ""}" style="left:${leftPct.toFixed(1)}%;width:${Math.min(100 - leftPct, widthPct).toFixed(1)}%"></div>
              </div>
              <input type="range" class="sp-range"
                min="0" max="32" step="1" value="${curVal}"
                data-mon-idx="${mIdx}" data-species="${escapeHtml(m.base_species)}" data-stat="${sk}"
                data-min-sp="${b.min_sp}" data-max-sp="${b.max_sp}"
                ${b.locked ? "disabled" : ""} />
            </div>
            <span class="sp-val-cell" id="sp-val-${mIdx}-${sk}">${curVal} SP</span>
            <span class="sp-l50-cell" id="sp-l50-${mIdx}-${sk}">(${l50})</span>
          </div>`;
        }).join("");

        return `<div class="sp-mon-card ${isExpanded ? "sp-expanded" : "sp-collapsed"}" data-sp-card="${mIdx}">
          <div class="sp-mon-head">
            <div class="sp-mon-head-left">
              ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.base_species, m.item)}
              <div class="ots-row-info">
                <div class="ots-row-name">
                  ${escapeHtml(m.base_species)}
                  <span class="cs-nature-chip">${escapeHtml(m.nature || "")}</span>
                  ${isCs && clues.brought ? `<span class="cs-brought-chip">${isEs ? "En juego" : "Brought"}</span>` : ""}
                </div>
                <div class="cs-meta-pills">
                  <span class="cs-meta-chip ${isCs && !clues.item_revealed ? "prior" : "rev"}">${itemSrcTag}${escapeHtml(m.item || (isEs ? "Sin objeto" : "No Item"))}</span>
                  <span class="cs-meta-chip ${isCs && !clues.ability_revealed ? "prior" : "rev"}">${abSrcTag}${escapeHtml(m.ability || "")}</span>
                </div>
              </div>
            </div>
            <div class="sp-mon-head-right">
              <span class="sp-budget-pill ${budCls}" id="sp-budget-${mIdx}" title="${escapeHtml(spSummaryTxt)}">${budTxt}</span>
              <button type="button" class="btn btn-ghost btn-xs cs-slider-toggle ${isExpanded ? "active" : ""}" data-toggle-sp="${escapeHtml(m.base_species)}" title="${isEs ? "Sliders 66-SP" : "66-SP Sliders"}">SP${lockedCount ? ` · ${lockedCount}` : ""}</button>
              <button type="button" class="btn btn-ghost btn-xs" data-reset-mon="${escapeHtml(m.base_species)}" title="${isEs ? "Restaurar SP sugerido" : "Reset SP"}">Reset</button>
              ${m._manualAdded ? `<button type="button" class="btn btn-danger btn-xs" data-remove-cts-mon="${mIdx}" title="Remove">&times;</button>` : ""}
            </div>
          </div>
          ${movesGridHtml}
          ${inlineEditorHtml}
          <div class="sp-rows" style="${isExpanded ? "" : "display:none"}">${rowsHtml}</div>
        </div>`;
      })
      .join("");

    // Wire inline CTS field edits (Item, Ability, Nature, 4 Moves) preserving true OBS / USER / META provenance
    list.querySelectorAll("[data-cts-field]").forEach((el) => {
      el.addEventListener("change", () => {
        const mIdx = parseInt(el.dataset.monIdx, 10);
        const field = el.dataset.ctsField;
        const mon = state.t2Inference && state.t2Inference.pokemon[mIdx];
        if (!mon) return;
        const val = el.value.trim();
        mon[field] = val;
        if (field === "item") {
          if (state.catalogOptions && state.catalogOptions.items) {
            const foundIt = state.catalogOptions.items.find((x) => x.name.toLowerCase() === val.toLowerCase());
            mon.item_sprite_url = foundIt ? foundIt.item_sprite_url : null;
          }
          if (!(mon.revealed_clues && mon.revealed_clues.item_revealed)) {
            mon.item_source = "user";
            mon._itemUserEdited = true;
          }
        }
        if (field === "ability") {
          if (!(mon.revealed_clues && mon.revealed_clues.ability_revealed)) {
            mon.ability_source = "user";
            mon._abilityUserEdited = true;
          }
        }
        state.t2CtsDirty = true;
        renderClampedSpPanel();
      });
    });

    list.querySelectorAll("[data-cts-move-slot]").forEach((el) => {
      el.addEventListener("change", () => {
        const mIdx = parseInt(el.dataset.monIdx, 10);
        const slot = parseInt(el.dataset.ctsMoveSlot, 10);
        const mon = state.t2Inference && state.t2Inference.pokemon[mIdx];
        if (!mon) return;
        const prev4 = [0, 1, 2, 3].map((i) =>
          Array.isArray(mon._editMoves4) ? mon._editMoves4[i] || "" : (mon.moves && mon.moves[i]) || ""
        );
        const prevMetaByName = {};
        (mon.move_details || []).forEach((md) => {
          if (md && md.name) prevMetaByName[md.name.toLowerCase()] = md.source || (md.revealed ? "obs" : "meta");
        });
        const newVal = el.value.trim();
        prev4[slot] = newVal;
        mon._editMoves4 = prev4;
        const cleanMoves = prev4.filter((x) => x && x.trim());
        mon.moves = cleanMoves;
        const obsMovesSet = new Set(
          ((mon.revealed_clues && mon.revealed_clues.revealed_moves) || []).map((x) => String(x).toLowerCase())
        );
        mon.move_details = cleanMoves.map((mvName) => {
          const low = mvName.toLowerCase();
          let src = prevMetaByName[low] || "meta";
          if (obsMovesSet.has(low)) src = "obs";
          else if (mvName === newVal && newVal) src = "user";
          return {
            name: mvName,
            type: moveTypeMap[low] || "Normal",
            source: src,
            revealed: src === "obs",
          };
        });
        state.t2CtsDirty = true;
        renderClampedSpPanel();
      });
    });

    list.querySelectorAll("[data-remove-cts-mon]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = parseInt(btn.dataset.removeCtsMon, 10);
        if (!state.t2Inference || !state.t2Inference.pokemon[idx]) return;
        const removed = state.t2Inference.pokemon.splice(idx, 1)[0];
        if (removed) delete state.t2UserSpreads[removed.base_species];
        state.t2CtsDirty = true;
        renderClampedSpPanel();
      });
    });

    // Wire per-card slider accordion toggle
    list.querySelectorAll("[data-toggle-sp]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const spName = btn.dataset.toggleSp;
        state.t2ExpandedSliders[spName] = !state.t2ExpandedSliders[spName];
        if (!state.t2ExpandedSliders[spName]) state.t2AllSlidersExpanded = false;
        renderClampedSpPanel();
      });
    });

    // Wire strict clamped slider input listeners
    list.querySelectorAll(".sp-range").forEach((inp) => {
      inp.addEventListener("input", () => {
        const mIdx = parseInt(inp.dataset.monIdx, 10);
        const spName = inp.dataset.species;
        const sk = inp.dataset.stat;
        const minSp = parseInt(inp.dataset.minSp, 10);
        const maxSp = parseInt(inp.dataset.maxSp, 10);
        const mon = state.t2Inference.pokemon[mIdx];
        const curObj = state.t2UserSpreads[spName];
        if (!mon || !curObj) return;

        const rawV = parseInt(inp.value, 10);
        applyClamped66SpSliderMove(list, ".sp-range", "sp", mIdx, mon, curObj, sk, rawV, minSp, maxSp);
        updateClampedStatusBadge();
      });
    });

    // Wire per-mon reset button
    list.querySelectorAll("[data-reset-mon]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const spName = btn.dataset.resetMon;
        const mon = state.t2Inference.pokemon.find((x) => x.base_species === spName);
        if (!mon) return;
        state.t2UserSpreads[spName] = Object.assign({}, mon.default_spread);
        renderClampedSpPanel();
      });
    });

    updateClampedStatusBadge();
  }

  function applyClamped66SpSliderMove(listEl, sliderSelector, idPrefix, mIdx, mon, curObj, sk, rawV, minSp, maxSp) {
    let desired = Math.max(minSp, Math.min(maxSp, Number.isFinite(rawV) ? rawV : 0));
    const boundsMap = mon.bounds || {};
    let otherSum = STAT_KEYS.reduce((a, k) => a + (k === sk ? 0 : Number(curObj[k] || 0)), 0);
    let excess = otherSum + desired - UI_CONFIG.SP_TOTAL_BUDGET;

    // When increasing a stat past the 66-SP ceiling, smoothly borrow excess SP from other unlocked stats above their min_sp
    if (excess > 0) {
      const donorKeys = STAT_KEYS.filter((k) => {
        if (k === sk) return false;
        const b = boundsMap[k] || { min_sp: 0, locked: false };
        return !b.locked && Number(curObj[k] || 0) > Number(b.min_sp || 0);
      }).sort((ka, kb) => {
        const ba = boundsMap[ka] || { min_sp: 0 };
        const bb = boundsMap[kb] || { min_sp: 0 };
        const slackA = Number(curObj[ka] || 0) - Number(ba.min_sp || 0);
        const slackB = Number(curObj[kb] || 0) - Number(bb.min_sp || 0);
        return slackB - slackA;
      });
      for (let i = 0; i < donorKeys.length && excess > 0; i += 1) {
        const dk = donorKeys[i];
        const db = boundsMap[dk] || { min_sp: 0 };
        const curD = Number(curObj[dk] || 0);
        const minD = Number(db.min_sp || 0);
        const take = Math.min(excess, Math.max(0, curD - minD));
        if (take > 0) {
          curObj[dk] = curD - take;
          excess -= take;
        }
      }
      otherSum = STAT_KEYS.reduce((a, k) => a + (k === sk ? 0 : Number(curObj[k] || 0)), 0);
    }

    const budgetCap = Math.max(minSp, Math.min(maxSp, UI_CONFIG.SP_TOTAL_BUDGET - otherSum));
    const clamped = Math.min(desired, budgetCap);
    curObj[sk] = clamped;

    // Sync all 6 stat sliders & Lv.50 readouts for this Pokémon card in place (zero DOM rebuild)
    STAT_KEYS.forEach((k) => {
      const v = Number(curObj[k] || 0);
      const sliderEl = listEl.querySelector(`${sliderSelector}[data-mon-idx="${mIdx}"][data-stat="${k}"]`);
      if (sliderEl && parseInt(sliderEl.value, 10) !== v) {
        sliderEl.value = String(v);
      }
      const l50 = calcChampionsL50Stat(k, (mon.base_stats || {})[k], v, mon.nature);
      const valCell = $(`${idPrefix}-val-${mIdx}-${k}`);
      const l50Cell = $(`${idPrefix}-l50-${mIdx}-${k}`);
      if (valCell) valCell.textContent = `${v} SP`;
      if (l50Cell) l50Cell.textContent = `(${l50})`;
    });

    const totSp = STAT_KEYS.reduce((a, k) => a + Number(curObj[k] || 0), 0);
    const remSp = UI_CONFIG.SP_TOTAL_BUDGET - totSp;
    const bPill = $(`${idPrefix}-budget-${mIdx}`);
    if (bPill) {
      bPill.className = `sp-budget-pill ${remSp === 0 ? "ok" : "warn"}`;
      if (idPrefix === "ll-sp") {
        bPill.textContent =
          remSp === 0 ? `${UI_CONFIG.SP_TOTAL_BUDGET} / ${UI_CONFIG.SP_TOTAL_BUDGET} SP` : `${totSp}/${UI_CONFIG.SP_TOTAL_BUDGET}`;
      } else {
        bPill.textContent =
          remSp === 0
            ? `${UI_CONFIG.SP_TOTAL_BUDGET} / ${UI_CONFIG.SP_TOTAL_BUDGET} SP`
            : state.lang === "es"
              ? `${totSp}/${UI_CONFIG.SP_TOTAL_BUDGET} (Faltan ${remSp})`
              : `${totSp}/${UI_CONFIG.SP_TOTAL_BUDGET} (${remSp} left)`;
      }
    }
  }

  async function runBo1OpponentCtsInfer(ctsSheetOverride, t2PasteOverride) {
    const isEs = state.lang === "es";
    const hasReplay = Boolean((state.bo1Replay && state.bo1Replay.raw_input) || state.rawReplayText);
    if (!hasReplay) {
      $("setup-status-msg").textContent = isEs
        ? "Primero carga tu replay Bo1 para construir la hoja CTS del rival."
        : "Load your Bo1 replay first before building the opponent CTS sheet.";
      return false;
    }

    const btn = $("btn-t2-reclamp-cts");
    const prevTxt = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = isEs ? "Calculando..." : "Solving...";
    }
    try {
      const pov = $("setup-pov-select") ? $("setup-pov-select").value || null : null;
      const t1Paste = $("t1-paste-input") ? $("t1-paste-input").value || "" : "";
      const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
      const isSample = state.rawReplayText === "__SAMPLE__" && !(state.bo1Replay && state.bo1Replay.raw_input);
      const res = await fetch("/api/bo1/cts-infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_input: isSample ? "" : (state.bo1Replay && state.bo1Replay.raw_input) || state.rawReplayText,
          filename: (state.bo1Replay && state.bo1Replay.filename) || "Bo1 Replay",
          use_sample: isSample,
          pov_trainer: pov,
          my_nicknames: isSample ? "treces_gc" : rawNicks,
          t1_roster_id: state.selectedRosterId.t1 || null,
          t1_paste_text: t1Paste || null,
          cts_sheet: ctsSheetOverride !== undefined ? ctsSheetOverride : null,
          t2_cts_paste_text: t2PasteOverride !== undefined ? t2PasteOverride : null,
        }),
      });
      const d = await res.json();
      if (!d.ok) {
        $("setup-status-msg").textContent = `Error: ${d.error || "Bo1 CTS solver failed"}`;
        return false;
      }

      state.selectedRosterId.t2 = null;
      state.t2Inference = d;
      state.t2CtsDirty = false;
      state.t2UserSpreads = {};
      (d.pokemon || []).forEach((m) => {
        state.t2UserSpreads[m.base_species] = Object.assign({}, m.active_spread || m.default_spread);
      });
      state.t2Validation = d.validation || null;
      await ensureCatalogOptionsLoaded(false);
      state.t2CtsVisualEdit = true;
      $("t2-paste-drawer").style.display = "none";
      renderSavedTeamsList("t2");
      renderClampedSpPanel();
      updateLaunchReadiness();

      $("setup-status-msg").textContent = d.t1_missing
        ? (isEs
            ? `Bo1 CTS inferido para ${d.trainer_2_name}. Selecciona tu equipo 66-SP (trainer_1) para habilitar la auditoría.`
            : `Bo1 CTS inferred for ${d.trainer_2_name}. Select your 66-SP team (trainer_1) to enable match audit.`)
        : (isEs
            ? `Bo1 CTS listo para ${d.trainer_2_name} (${d.total_smogon_calcs} calcs en ${d.elapsed_ms}ms). Ajusta su hoja abajo y pulsa "Ejecutar Auditoría".`
            : `Bo1 CTS ready for ${d.trainer_2_name} (${d.total_smogon_calcs} calcs in ${d.elapsed_ms}ms). Fine-tune the opponent sheet below and click "Run Match Audit".`);
      return true;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevTxt || (isEs ? "Recalcular Límites SP" : "Re-clamp SP");
      }
    }
  }

  async function runBo3OpponentInference(t2OtsPasteOverride) {
    if (state.coachMatchMode === "bo1_cts" && state.bo3Replays.length <= 1) {
      return runBo1OpponentCtsInfer(
        t2OtsPasteOverride ? null : buildCtsSheetPayload(),
        t2OtsPasteOverride || null
      );
    }
    const isEs = state.lang === "es";
    if (!state.bo3Replays.length && !state.rawReplayText) {
      $("setup-status-msg").textContent = isEs
        ? "Primero carga 1 a 3 replays para resolver el 66-SP rival."
        : "Load 1 to 3 replays first before solving opponent 66-SP.";
      return;
    }

    const btn = $("btn-t2-infer");
    const prevTxt = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = isEs ? "Resolviendo..." : "Solving...";
    }
    try {
      const pov = $("setup-pov-select") ? $("setup-pov-select").value || null : null;
      const t1Paste = $("t1-paste-input") ? $("t1-paste-input").value || "" : "";
      const t2OtsPaste =
        t2OtsPasteOverride !== undefined
          ? t2OtsPasteOverride
          : ($("t2-paste-input") ? $("t2-paste-input").value || "" : "");

      const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
      const res = await fetch("/api/bo3/infer-sp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          replays: state.bo3Replays.length ? state.bo3Replays : null,
          use_sample: state.rawReplayText === "__SAMPLE__" && !state.bo3Replays.length,
          pov_trainer: pov,
          my_nicknames: state.rawReplayText === "__SAMPLE__" && !state.bo3Replays.length ? "treces_gc" : rawNicks,
          t1_roster_id: state.selectedRosterId.t1 || null,
          t1_paste_text: t1Paste || null,
          t2_ots_paste_text: t2OtsPaste || null,
        }),
      });
      const d = await res.json();
      if (!d.ok) {
        if (d.missing_ots) {
          $("t2-paste-drawer").style.display = "block";
          $("setup-status-msg").textContent = isEs
            ? "Este replay no incluye |showteam|. Pega el OTS sin EVs del rival (Especie, Objeto, Habilidad, Naturaleza, Movimientos) y pulsa Aplicar."
            : "This replay does not contain |showteam|. Paste the opponent's EV-less OTS (Species, Item, Ability, Nature, Moves) and click Apply.";
        } else {
          $("setup-status-msg").textContent = `Error: ${d.error || "66-SP solver failed"}`;
        }
        return;
      }

      state.selectedRosterId.t2 = null;
      state.t2Inference = d;
      state.t2CtsDirty = false;
      state.t2UserSpreads = {};
      (d.pokemon || []).forEach((m) => {
        state.t2UserSpreads[m.base_species] = Object.assign({}, m.active_spread || m.default_spread);
      });
      state.t2Validation = d.validation || null;
      if (d.closed_sheet_inferred) {
        await ensureCatalogOptionsLoaded(false);
        state.t2CtsVisualEdit = true;
      }
      $("t2-paste-drawer").style.display = "none";
      renderSavedTeamsList("t2");
      renderClampedSpPanel();
      updateLaunchReadiness();

      if (d.closed_sheet_inferred) {
        $("setup-status-msg").textContent = d.t1_missing
          ? (isEs
              ? `Bo1 CTS detectado: equipo de ${d.trainer_2_name} inferido. Selecciona tu equipo 66-SP (trainer_1) para habilitar la auditoría.`
              : `Bo1 CTS detected: ${d.trainer_2_name}'s sheet inferred. Select your 66-SP team (trainer_1) to enable analysis.`)
          : (isEs
              ? `Bo1 CTS listo para ${d.trainer_2_name} (${d.total_smogon_calcs} calcs en ${d.elapsed_ms}ms). Ajusta su hoja abajo si lo deseas y pulsa "Ejecutar Auditoría".`
              : `Bo1 CTS ready for ${d.trainer_2_name} (${d.total_smogon_calcs} calcs in ${d.elapsed_ms}ms). Fine-tune the opponent sheet below and click "Run Match Audit".`);
      } else {
        $("setup-status-msg").textContent = isEs
          ? `66-SP resuelto para ${d.trainer_2_name} (${d.games_pooled} partida(s) · ${d.total_smogon_calcs} calcs en ${d.elapsed_ms}ms).`
          : `Solved 66-SP bounds for ${d.trainer_2_name} (${d.games_pooled} game(s) · ${d.total_smogon_calcs} calcs in ${d.elapsed_ms}ms).`;
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevTxt || (isEs ? "Resolver 66-SP" : "Solve 66-SP");
      }
    }
  }

  function renderT1MissingCallout(listEl, statusEl, prev) {
    const isEs = state.lang === "es";
    const previewMons = (prev && prev.trainer_1_preview) || [];
    const spritesStrip = previewMons.length
      ? `<div class="t1-req-sprites">${previewMons
          .map((m) => `<span class="t1-req-mon" title="${escapeHtml(m.species)}">${spritePairHtml(m.sprite_url, null, m.species, null)}</span>`)
          .join("")}</div>`
      : "";
    listEl.innerHTML = `<div class="t1-required-callout">
      <div class="t1-req-title">${isEs ? "Se requiere tu equipo 66-SP (trainer_1)" : "Your 66-SP Team (trainer_1) Is Required"}</div>
      <div class="t1-req-desc">${
        isEs
          ? "Este replay no incluye tu Hoja Abierta (|showteam|). Selecciona tu equipo guardado en la lista de arriba o pega tu Showdown Paste exacto (66-SP) para analizar desde tu POV."
          : "This closed-sheet replay does not contain your |showteam|. Pick your saved Team DB roster above or paste your exact 66-SP Showdown team to analyze from your POV."
      }</div>
      ${spritesStrip}
      <div class="t1-req-actions">
        <button type="button" class="btn btn-greatball btn-xs" id="btn-t1-callout-paste">${isEs ? "Pegar mi 66-SP" : "Paste My 66-SP"}</button>
      </div>
    </div>`;
    statusEl.className = "sp-status warn";
    statusEl.textContent = isEs ? "Falta Tu Equipo" : "Team Required";
    const pasteBtn = $("btn-t1-callout-paste");
    if (pasteBtn) {
      pasteBtn.onclick = () => {
        if ($("t1-paste-drawer")) $("t1-paste-drawer").style.display = "block";
        if ($("t1-paste-input")) $("t1-paste-input").focus();
      };
    }
  }

  function renderOtsMonGrid(containerId, statusId, validation) {
    const list = $(containerId);
    const statusEl = $(statusId);
    if (!list || !statusEl) return;
    if (!validation || !validation.pokemon || !validation.pokemon.length) {
      if (containerId === "t1-ots-mon-grid" && state.previewData && !state.previewData.trainer_1_evless_ots_paste) {
        renderT1MissingCallout(list, statusEl, state.previewData);
        return;
      }
      const isBo1 = state.coachMatchMode === "bo1_cts";
      list.innerHTML = `<div class="ots-row"><span class="muted-sm">${
        containerId === "t2-ots-mon-grid" && isBo1
          ? (state.lang === "es"
              ? "Carga tu replay Bo1 para inferir la hoja CTS del rival y editar sus objetos, habilidades, movimientos y 66 SP."
              : "Upload your Bo1 replay to infer the opponent's CTS sheet and fine-tune items, abilities, moves, and 66 SP.")
          : (state.lang === "es"
              ? "Ningún equipo seleccionado. Elige uno de la lista o usa 'Pegar Paste'."
              : "No team selected. Pick one above or click 'Paste Paste'.")
      }</span></div>`;
      statusEl.className = "sp-status warn";
      statusEl.textContent =
        containerId === "t2-ots-mon-grid" && isBo1
          ? (state.lang === "es" ? "Esperando replay Bo1" : "Awaiting Bo1 replay")
          : (state.lang === "es" ? "Sin OTS" : "No OTS");
      return;
    }

    if (validation.valid) {
      statusEl.className = "sp-status ok";
      statusEl.textContent =
        validation.mode === "evless_ots"
          ? `${validation.count} Pokémon · OTS (0 SP)`
          : `${validation.count} Pokémon · 66-SP OK`;
    } else {
      statusEl.className = "sp-status warn";
      statusEl.textContent = `${validation.count} Pokémon · ${(validation.warnings || [])[0] || "SP"}`;
    }

    list.innerHTML = validation.pokemon
      .map((m) => {
        const spStr = Object.entries(m.spread || {})
          .filter(([, v]) => v > 0)
          .map(([k, v]) => `${v} ${k.toUpperCase()}`)
          .join(" / ");
        return `<div class="ots-row" title="${escapeHtml((m.moves || []).join(" · "))}\n${escapeHtml(m.nature || "")} (${escapeHtml(spStr)})">
          <div class="ots-row-left">
            ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.species, m.item)}
            <div class="ots-row-info">
              <div class="ots-row-name">${escapeHtml(m.species)}</div>
              <div class="ots-row-sub">${escapeHtml(m.item || "No Item")} · ${escapeHtml(m.ability || "")} · ${escapeHtml((m.moves || []).join(", "))}</div>
            </div>
          </div>
          <div class="ots-row-right">
            <div class="ots-sp-tag">${m.total_sp} SP</div>
            <div class="muted-xs">${escapeHtml(m.nature || "")}</div>
          </div>
        </div>`;
      })
      .join("");
  }

  async function validateAndRenderSide(side, pasteText) {
    if (!pasteText || !pasteText.trim()) {
      if (side === "t1") state.t1Validation = null;
      else state.t2Validation = null;
      renderOtsMonGrid(`${side}-ots-mon-grid`, `${side}-sp-status`, null);
      return;
    }
    const res = await fetch("/api/rosters/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paste_text: pasteText }),
    });
    const val = await res.json();
    if (side === "t1") state.t1Validation = val;
    else state.t2Validation = val;

    // If user pasted/edited a sheet for trainer_2 while a replay is loaded, re-solve cleanly!
    if (
      side === "t2" &&
      val &&
      val.has_full_ots_metadata &&
      (val.mode === "evless_ots" || Boolean(state.t2Inference)) &&
      (Boolean(state.bo1Replay) || state.bo3Replays.length > 0 || state.rawReplayText)
    ) {
      if (state.coachMatchMode === "bo1_cts") {
        // Native Bo1 CTS preserves valid 66-SP allocations from the pasted sheet!
        await runBo1OpponentCtsInfer(null, pasteText);
      } else {
        await runBo3OpponentInference(pasteText);
      }
      return;
    }

    if (side === "t2") {
      state.t2Inference = null;
      state.t2UserSpreads = {};
      if ($("t2-clamped-sp-panel")) $("t2-clamped-sp-panel").style.display = "none";
      if ($("t2-ots-mon-grid")) $("t2-ots-mon-grid").style.display = "flex";
    }
    renderOtsMonGrid(`${side}-ots-mon-grid`, `${side}-sp-status`, val);
    updateLaunchReadiness();

    // If trainer_1 was just supplied after a closed-sheet preview, re-tighten trainer_2 clamps WITHOUT wiping CTS edits!
    if (
      side === "t1" &&
      val &&
      val.pokemon &&
      val.pokemon.length &&
      state.t2Inference &&
      state.t2Inference.t1_missing &&
      (Boolean(state.bo1Replay) || state.bo3Replays.length > 0 || state.rawReplayText)
    ) {
      if (state.coachMatchMode === "bo1_cts") {
        await runBo1OpponentCtsInfer(buildCtsSheetPayload(), null);
      } else {
        await runBo3OpponentInference("");
      }
    }
  }

  async function renderPreviewBanner(prev) {
    hideBo1PovPicker();
    state.previewData = prev;
    state.bo3GamesMeta = prev.games || [];
    state.activeGameIndex = prev.active_game_index || 0;
    state.bo3TurnCache = {};
    if (state.app) {
      state.app.bo3_games = [];
    }
    state.t2Inference = null;
    state.t2UserSpreads = {};

    // Auto-sync 2-flow switcher BEFORE rendering tabs so Bo1 CTS never flashes Bo3 tabs!
    const isBo3Preview = Boolean(prev.match_mode === "bo3_ots" || prev.has_showteam_ots || (prev.games_count || 1) > 1);
    setCoachMatchMode(isBo3Preview ? "bo3_ots" : "bo1_cts", false);

    $("replay-dropzone").style.display = "none";
    $("raw-replay-box").style.display = "none";
    $("detected-match-bar").style.display = "flex";

    $("detected-format-badge").textContent = prev.format_name || "Regulation M-D";
    $("detected-players-label").textContent = `${prev.trainer_1_name} vs. ${prev.trainer_2_name}`;
    const gamesBadge = (prev.games_count || 1) > 1 ? `Bo3 (${prev.games_count}G) · ` : "";
    $("detected-turns-label").textContent = `${gamesBadge}${prev.num_turns} ${state.lang === "es" ? "turnos" : "turns"}`;

    $("t1-card-title").textContent = `${prev.trainer_1_name} (trainer_1)`;
    $("t2-card-title").textContent = `${prev.trainer_2_name} (trainer_2)`;

    const povSel = $("setup-pov-select");
    povSel.innerHTML = "";
    [prev.trainer_1_name, prev.trainer_2_name].forEach((name, idx) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (idx === 0) opt.selected = true;
      povSel.appendChild(opt);
    });

    renderBo3GameTabs();

    if (prev.suggested_t1_roster_id) {
      selectSavedRoster("t1", prev.suggested_t1_roster_id);
    } else if (prev.trainer_1_evless_ots_paste) {
      $("t1-paste-input").value = prev.trainer_1_evless_ots_paste;
      renderSavedTeamsList("t1");
      await validateAndRenderSide("t1", prev.trainer_1_evless_ots_paste);
    } else {
      state.selectedRosterId.t1 = null;
      state.t1Validation = null;
      if ($("t1-paste-input")) $("t1-paste-input").value = "";
      renderSavedTeamsList("t1");
      renderOtsMonGrid("t1-ots-mon-grid", "t1-sp-status", null);
    }

    updateLaunchReadiness();

    // Bo3 OTS with inline |showteam| -> auto-run Bo3 clamped 66-SP solver
    if (prev.has_showteam_ots && state.coachMatchMode === "bo3_ots") {
      $("t2-paste-input").value = prev.trainer_2_evless_ots_paste || "";
      renderSavedTeamsList("t2");
      await runBo3OpponentInference(prev.trainer_2_evless_ots_paste || "");
      return;
    }

    // Bo3 OTS without inline |showteam| -> check saved rival roster match first
    if (state.coachMatchMode === "bo3_ots" && prev.suggested_t2_roster_id) {
      selectSavedRoster("t2", prev.suggested_t2_roster_id);
      return;
    }

    // Native Bo1 Closed Sheet (CTS): ALWAYS invoke native `/api/bo1/cts-infer` and open Opponent CTS Builder!
    renderSavedTeamsList("t2");
    await ensureCatalogOptionsLoaded(false);
    await runBo1OpponentCtsInfer(null, null);
  }

  async function handleBo1ReplayInput(rawText, filename, useSample, povOverride) {
    if (!useSample && (!rawText || !rawText.trim())) return;
    const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
    const fname = filename || "Bo1 Replay";
    const res = await fetch("/api/bo1/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        raw_input: useSample ? "" : rawText,
        filename: fname,
        use_sample: !!useSample,
        pov_trainer: povOverride || (useSample ? "treces_gc" : null),
        my_nicknames: useSample ? null : rawNicks,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      $("setup-status-msg").textContent = `Error: ${data.error || "Bo1 replay preview failed"}`;
      return;
    }
    if (data.needs_pov_choice) {
      // Do NOT corrupt state.bo1Replay/state.bo3Replays — let user click their nickname cleanly!
      renderBo1PovPicker(data.detected_players || [], {
        mode: "bo1_cts",
        raw_input: rawText,
        filename: fname,
      });
      $("setup-status-msg").textContent =
        state.lang === "es"
          ? "Selecciona tu nickname abajo para orientar tu perspectiva (trainer_1) y continuar."
          : "Click your nickname below to set your perspective (trainer_1) and continue.";
      return;
    }
    state.bo1Replay = useSample ? null : { filename: fname, raw_input: rawText };
    state.bo3Replays = [];
    state.rawReplayText = useSample ? "__SAMPLE__" : rawText;
    await renderPreviewBanner(data);
  }

  async function handleBo3ReplayFiles(replayItems, useSample, povOverride) {
    if (!useSample && (!replayItems || !replayItems.length)) return;
    // In Bo1 CTS mode with a single replay, always route through native Bo1 CTS endpoint!
    if (state.coachMatchMode === "bo1_cts" && !useSample && replayItems.length === 1) {
      return handleBo1ReplayInput(replayItems[0].raw_input, replayItems[0].filename, false, povOverride);
    }

    const candidateReplays = useSample ? [] : replayItems.slice(0, 3);
    const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
    const res = await fetch("/api/bo3/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        replays: candidateReplays,
        use_sample: !!useSample,
        pov_trainer: povOverride || (useSample ? "treces_gc" : null),
        my_nicknames: useSample ? null : rawNicks,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      if (data && data.error_code === "POV_NICKNAME_MISMATCH") {
        // Show 1-click POV selector AND do not mutate state.bo3Replays before success!
        renderBo1PovPicker(data.detected_players || [], {
          mode: "bo3_ots",
          replays: candidateReplays,
        });
        const players = (data.detected_players || []).join(", ");
        const gIdx = data.game_index || 1;
        $("setup-status-msg").textContent =
          state.lang === "es"
            ? `Perspectiva no resuelta en Juego ${gIdx} (${players || "—"}). Haz clic en tu nickname arriba para continuar.`
            : `POV unresolved in Game ${gIdx} (${players || "—"}). Click your nickname above to continue.`;
      } else {
        $("setup-status-msg").textContent = `Error: ${data.error || "Replay preview failed"}`;
      }
      return;
    }

    state.bo1Replay = null;
    if (useSample) {
      state.bo3Replays = [];
      state.rawReplayText = "__SAMPLE__";
    } else {
      state.bo3Replays = candidateReplays;
      state.rawReplayText = state.bo3Replays[0].raw_input;
    }
    // Sync client replay array with exact backend chronological order (Game 1 -> Game 2 -> Game 3)
    if (
      !useSample &&
      Array.isArray(data.sorted_order) &&
      data.sorted_order.length === state.bo3Replays.length
    ) {
      const reordered = data.sorted_order
        .map((origIdx) => state.bo3Replays[origIdx])
        .filter(Boolean);
      if (reordered.length === state.bo3Replays.length) {
        state.bo3Replays = reordered;
        state.rawReplayText = state.bo3Replays[0].raw_input;
      }
    }
    await renderPreviewBanner(data);
  }

  async function handleReplayInput(rawText, useSample, povOverride) {
    if (useSample) {
      return state.coachMatchMode === "bo1_cts"
        ? handleBo1ReplayInput("", "Sample", true, povOverride)
        : handleBo3ReplayFiles([], true, povOverride);
    }
    if (!rawText || !rawText.trim()) return;
    if (state.coachMatchMode === "bo1_cts") {
      return handleBo1ReplayInput(rawText, "Bo1 Replay", false, povOverride);
    }
    return handleBo3ReplayFiles([{ filename: "Game 1", raw_input: rawText }], false, povOverride);
  }

  // -------------------------------------------------------------------------
  // Step 2: Live Pipeline Console & Real Server-Side Cancellation
  // -------------------------------------------------------------------------
  function workerHardwareClass(workerLabel) {
    const w = String(workerLabel || "").toUpperCase();
    if (w.startsWith("GPU")) return "hw-gpu";
    if (w.startsWith("CPU")) return "hw-cpu";
    return "hw-balancer";
  }

  function renderLiveWorkersStrip(activeWorkers) {
    const strip = $("live-workers-strip");
    if (!strip) return;
    if (!activeWorkers || !activeWorkers.length) {
      strip.style.display = "none";
      strip.innerHTML = "";
      return;
    }
    strip.style.display = "flex";
    const isEs = state.lang === "es";
    strip.innerHTML = activeWorkers
      .map((w) => {
        const cls = workerHardwareClass(w.worker);
        const doneCls = w.state === "idle" || w.state === "done_turn" ? "hw-done" : "";
        const hwShort = w.hardware_device ? ` · ${w.hardware_device}` : "";
        const statusTxt =
          w.state === "idle"
            ? (isEs ? `T${w.turn} OK` : `T${w.turn} OK`)
            : `T${w.turn} · ${w.phase || "SIM"} ${Number(w.pct || 0)}%`;
        return `<span class="worker-chip ${cls} ${doneCls}"><strong>${escapeHtml(w.worker)}</strong><span>${escapeHtml(hwShort)}</span><span>→ ${escapeHtml(statusTxt)}</span></span>`;
      })
      .join("");
  }

  function syncBrandSubLabel() {
    const el = $("lbl-brand-sub");
    const regTxt = (state.activeRegulation || "reg_md") === "reg_mc" ? "REG M-C" : "REG M-D";
    if (el) el.textContent = `${regTxt} · TENSOR CORE`;
    if ($("home-reg-pill")) $("home-reg-pill").textContent = `POKÉMON CHAMPIONS · ${regTxt}`;
  }

  function updateReviewLlmBanner() {
    const banner = $("review-llm-banner");
    if (!banner) return;
    const isEs = state.lang === "es";
    if (state.llmGeneratingAll || state.llmGeneratingTurn !== null) {
      const st = state.llmStatus || {};
      const modelName = state.llmModel || (st.models && st.models[0]) || st.configured_model || "qwen2.5:3b-instruct";
      const targetTxt =
        state.llmGeneratingTurn !== null
          ? (isEs ? `Turno ${state.llmGeneratingTurn}` : `Turn ${state.llmGeneratingTurn}`)
          : (isEs ? "todos los turnos" : "all turns");
      banner.style.display = "flex";
      banner.innerHTML = `<span>${
        isEs
          ? `LLM Local (${escapeHtml(modelName)}) generando insights AI grounded para ${escapeHtml(targetTxt)}...`
          : `Local LLM (${escapeHtml(modelName)}) generating grounded AI insights for ${escapeHtml(targetTxt)}...`
      }</span><span class="muted-xs">${isEs ? "Testigo + Skills activos" : "Witness + Skills active"}</span>`;
    } else {
      banner.style.display = "none";
      banner.innerHTML = "";
    }
  }

  function renderLlmStatusPill() {
    const pill = $("llm-status-pill");
    const dot = $("llm-status-dot");
    const lbl = $("llm-status-label");
    if (!pill) return;
    const isEs = state.lang === "es";
    const st = state.llmStatus;
    const setPillText = (txt, dotCls, borderCol, titleTxt) => {
      if (lbl) lbl.textContent = txt;
      else pill.textContent = `${txt}`;
      if (dot) dot.className = `llm-dot ${dotCls}`;
      pill.style.borderColor = borderCol || "";
      if (titleTxt) pill.title = titleTxt;
    };

    if (state.llmGeneratingAll || state.llmGeneratingTurn !== null) {
      setPillText(
        isEs ? "LLM Generando..." : "LLM Generating...",
        "busy",
        "rgba(56, 189, 248, 0.7)",
        isEs ? "Haz click para abrir configuración LLM" : "Click to open Local LLM settings"
      );
      return;
    }
    if (!st) {
      setPillText("LLM ...", "fallback", "", isEs ? "Configurar LLM Local" : "Configure Local LLM");
      return;
    }
    if (st.available) {
      const models = st.models || [];
      const chosen = state.llmModel || models[0] || st.configured_model || st.default_model || "ollama";
      const activeShort = String(chosen).split(":")[0];
      setPillText(
        models.length ? `Ollama · ${activeShort}` : (isEs ? "Ollama (sin modelo)" : "Ollama (no model)"),
        models.length ? "online" : "fallback",
        models.length ? "rgba(16, 185, 129, 0.58)" : "rgba(245, 158, 11, 0.55)",
        models.length
          ? `${isEs ? "Click para configurar" : "Click to configure"} · Models: ${models.join(", ")} (${st.endpoint})`
          : `Ollama running at ${st.endpoint}, pull: ${st.default_model || "qwen2.5:3b-instruct"}`
      );
    } else {
      setPillText(
        isEs ? "Witness (LLM Off)" : "Witness (LLM Off)",
        "fallback",
        "rgba(245, 158, 11, 0.45)",
        isEs
          ? "Ollama offline — usando comentarios deterministas Witness. Click para conectar o probar Ollama."
          : "Ollama offline — using grounded Witness commentary. Click to configure or test Ollama."
      );
    }
  }

  async function refreshLlmStatusPill(forceRefresh = false, endpointOverride = null) {
    try {
      const params = new URLSearchParams();
      if (forceRefresh) params.set("force", "1");
      if (endpointOverride) params.set("endpoint", endpointOverride);
      const qStr = params.toString();
      const res = await fetch(`/api/telemetry/llm-status${qStr ? `?${qStr}` : ""}`);
      const data = await res.json();
      if (data && data.ok !== false) {
        state.llmStatus = data;
        if (!state.llmEndpoint && data.configured_endpoint) state.llmEndpoint = data.configured_endpoint;
        if (!state.llmModel && data.configured_model) state.llmModel = data.configured_model;
        if (typeof data.auto_comment === "boolean") state.llmAutoComment = data.auto_comment;
        renderLlmStatusPill();
      }
    } catch (_) {
      renderLlmStatusPill();
    }
  }

  function populateLlmModalControls() {
    const isEs = state.lang === "es";
    const st = state.llmStatus || {};
    const epInput = $("llm-endpoint-input");
    const modSel = $("llm-model-select");
    const modCustom = $("llm-model-custom");
    const autoChk = $("chk-llm-auto-comment");
    const badge = $("llm-modal-badge");
    const helpBox = $("llm-offline-help");

    if (epInput) epInput.value = state.llmEndpoint || st.endpoint || "http://127.0.0.1:11434";
    const detectedModels = Array.isArray(st.models) ? st.models : [];
    const activeModel = state.llmModel || detectedModels[0] || st.configured_model || st.default_model || "qwen2.5:3b-instruct";
    if (modSel) {
      const opts = detectedModels.length ? detectedModels : [activeModel];
      modSel.innerHTML = opts
        .map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`)
        .join("");
      if (opts.includes(activeModel)) modSel.value = activeModel;
    }
    if (modCustom) modCustom.value = activeModel;
    if (autoChk) autoChk.checked = state.llmAutoComment !== false;
    if (badge) {
      badge.textContent = st.available
        ? (isEs ? "Ollama En Línea" : "Ollama Online")
        : (isEs ? "Modo Witness (Ollama Offline)" : "Witness Fallback (Ollama Offline)");
      badge.style.borderColor = st.available ? "rgba(34, 197, 94, 0.55)" : "rgba(245, 158, 11, 0.55)";
      badge.style.color = st.available ? "#86efac" : "#fde68a";
    }
    if (helpBox) {
      if (st.available && detectedModels.length) {
        helpBox.style.display = "none";
      } else {
        helpBox.style.display = "block";
        helpBox.innerHTML = isEs
          ? `<strong>Ollama no detectado o sin modelo descargado:</strong> Ejecuta <code>ollama serve</code> y <code>ollama pull ${escapeHtml(st.default_model || "qwen2.5:3b-instruct")}</code> (los scripts <code>start_replay_coach.sh / .bat</code> lo hacen automáticamente al iniciar Studio).`
          : `<strong>Ollama not detected or missing model:</strong> Run <code>ollama serve</code> and <code>ollama pull ${escapeHtml(st.default_model || "qwen2.5:3b-instruct")}</code> (<code>start_replay_coach.sh / .bat</code> auto-start this on launch).`;
      }
    }
  }

  async function openLlmModal() {
    if ($("llm-modal")) $("llm-modal").style.display = "flex";
    populateLlmModalControls();
    await refreshLlmStatusPill(true);
    populateLlmModalControls();
  }

  function closeLlmModal() {
    if ($("llm-modal")) $("llm-modal").style.display = "none";
  }

  async function saveLlmSettings() {
    const isEs = state.lang === "es";
    const ep = ($("llm-endpoint-input") && $("llm-endpoint-input").value.trim()) || "http://127.0.0.1:11434";
    const customM = ($("llm-model-custom") && $("llm-model-custom").value.trim()) || "";
    const selM = ($("llm-model-select") && $("llm-model-select").value.trim()) || "";
    const chosenModel = customM || selM || "qwen2.5:3b-instruct";
    const autoCmt = Boolean($("chk-llm-auto-comment") && $("chk-llm-auto-comment").checked);
    const stEl = $("llm-modal-status");
    try {
      const res = await fetch("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          llm_endpoint: ep,
          llm_model: chosenModel,
          llm_auto_comment: autoCmt,
        }),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (stEl) stEl.textContent = `Error: ${d.error || "Failed to save"}`;
        return;
      }
      state.llmEndpoint = d.llm_endpoint || ep;
      state.llmModel = d.llm_model || chosenModel;
      state.llmAutoComment = d.llm_auto_comment !== false;
      await refreshLlmStatusPill(true);
      populateLlmModalControls();
      if (stEl) {
        stEl.textContent = isEs
          ? `Ajustes LLM guardados en DuckDB (${state.llmModel} @ ${state.llmEndpoint}).`
          : `LLM settings saved in DuckDB (${state.llmModel} @ ${state.llmEndpoint}).`;
      }
    } catch (err) {
      if (stEl) stEl.textContent = `Error: ${String(err)}`;
    }
  }

  async function testLlmConnection() {
    const isEs = state.lang === "es";
    const ep = ($("llm-endpoint-input") && $("llm-endpoint-input").value.trim()) || state.llmEndpoint || "http://127.0.0.1:11434";
    const customM = ($("llm-model-custom") && $("llm-model-custom").value.trim()) || "";
    const selM = ($("llm-model-select") && $("llm-model-select").value.trim()) || "";
    const chosenModel = customM || selM || state.llmModel || "qwen2.5:3b-instruct";
    const stEl = $("llm-modal-status");
    const resBox = $("llm-test-result-box");
    if (stEl) stEl.textContent = isEs ? "Probando prompt VGC en tiempo real..." : "Testing live VGC coaching prompt...";
    if (resBox) resBox.style.display = "none";
    try {
      const res = await fetch("/api/telemetry/llm-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint: ep, model: chosenModel, lang: state.lang }),
      });
      const d = await res.json();
      await refreshLlmStatusPill(true, ep);
      populateLlmModalControls();
      if (resBox) {
        resBox.style.display = "block";
        resBox.innerHTML = `
          <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:5px">
            <strong>${d.source === "local_llm" ? "Ollama Online" : "Deterministic Fallback"} · ${escapeHtml(d.active_model || chosenModel)}</strong>
            <span class="tag-neutral">${Number(d.latency_ms || 0).toFixed(0)} ms</span>
          </div>
          <div>${escapeHtml(d.sample_comment || "")}</div>
        `;
      }
      if (stEl) {
        stEl.textContent = d.available
          ? (isEs ? `Conexión verificada (${d.latency_ms} ms).` : `Connection verified (${d.latency_ms} ms).`)
          : (isEs ? "Ollama offline — se verificó el fallback determinista Witness." : "Ollama offline — deterministic Witness fallback verified.");
      }
    } catch (err) {
      if (stEl) stEl.textContent = `Error: ${String(err)}`;
    }
  }

  async function runAutoOrManualMatchLlmComments(opts = {}) {
    if (state.llmGeneratingAll) return;
    const turnsMap = state.turnResults || {};
    if (!Object.keys(turnsMap).length) return;
    const autoMode = Boolean(opts.auto);
    if (autoMode && state.llmAutoComment === false) return;
    state.llmGeneratingAll = true;
    renderLlmStatusPill();
    updateReviewLlmBanner();
    const activeTurnData = turnsMap[state.currentTurn];
    if (activeTurnData) renderTurnPanel(activeTurnData);
    try {
      const teamFolder =
        ($("telemetry-team-select") && $("telemetry-team-select").value) ||
        state.selectedRosterId.t1 ||
        null;
      const activeGNum =
        (state.bo3GamesMeta &&
          state.bo3GamesMeta[state.activeGameIndex || 0] &&
          state.bo3GamesMeta[state.activeGameIndex || 0].game_index) ||
        (state.activeGameIndex || 0) + 1;
      const res = await fetch("/api/telemetry/comment-match", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          turn_results: turnsMap,
          lang: state.lang,
          style: state.style,
          game_number: activeGNum,
          model: state.llmModel || null,
          endpoint: state.llmEndpoint || null,
          team_folder: teamFolder,
          allow_fallback: true,
        }),
      });
      const payload = await res.json();
      if (payload && payload.ok && payload.comments_by_turn) {
        Object.keys(payload.comments_by_turn).forEach((k) => {
          state.llmCommentsByTurn[parseInt(k, 10)] = payload.comments_by_turn[k];
        });
        const llmCnt = (payload.source_counts && payload.source_counts.local_llm) || 0;
        state.llmMeta = {
          source_label: llmCnt > 0 ? "Ollama" : "Witness Engine",
          model: payload.model || (llmCnt > 0 ? (state.llmModel || "qwen2.5:3b-instruct") : "grounded-fallback"),
        };
      }
    } catch (_) {
      // Non-blocking: UI keeps Tensor Core turn analysis intact
    } finally {
      state.llmGeneratingAll = false;
      renderLlmStatusPill();
      updateReviewLlmBanner();
      const curData = state.turnResults[state.currentTurn];
      if (curData) renderTurnPanel(curData);
    }
  }

  async function regenerateSingleTurnLlmComment(turnNum) {
    const tData = state.turnResults && state.turnResults[turnNum];
    if (!tData || state.llmGeneratingTurn === turnNum) return;
    state.llmGeneratingTurn = turnNum;
    renderLlmStatusPill();
    updateReviewLlmBanner();
    if (state.currentTurn === turnNum) renderTurnPanel(tData);
    try {
      const teamFolder =
        ($("telemetry-team-select") && $("telemetry-team-select").value) ||
        state.selectedRosterId.t1 ||
        null;
      const activeGNum =
        (state.bo3GamesMeta &&
          state.bo3GamesMeta[state.activeGameIndex || 0] &&
          state.bo3GamesMeta[state.activeGameIndex || 0].game_index) ||
        (state.activeGameIndex || 0) + 1;
      const res = await fetch("/api/telemetry/comment-turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          turn_data: tData,
          lang: state.lang,
          style: state.style,
          game_number: activeGNum,
          model: state.llmModel || null,
          endpoint: state.llmEndpoint || null,
          team_folder: teamFolder,
          allow_fallback: true,
        }),
      });
      const payload = await res.json();
      if (payload && payload.ok && payload.comment) {
        state.llmCommentsByTurn[turnNum] = payload.comment;
        state.llmMeta = {
          source_label: payload.source === "local_llm" ? "Ollama" : "Witness Engine",
          model: payload.model || "grounded-fallback",
        };
      }
    } catch (_) {
    } finally {
      state.llmGeneratingTurn = null;
      renderLlmStatusPill();
      updateReviewLlmBanner();
      const curData = state.turnResults[state.currentTurn];
      if (curData) renderTurnPanel(curData);
    }
  }

  function syncComputeModeSelectors() {
    const isEs = state.lang === "es";
    const hasCuda = Boolean(state.app && state.app.device_type === "cuda");
    const hw = (state.app && state.app.hardware_topology) || {};
    const recMode = hw.recommended_mode || (hasCuda ? "auto" : "cpu_parallel");
    const sbMax = hw.superbatch_max_cells || 9;
    const sbCpuW = hw.superbatch_cpu_lp_workers || 6;
    const bo3CpuW = hw.bo3_cpu_parallel_workers || 4;
    const leadCpuW = hw.lead_cpu_parallel_workers || 8;
    const leadHybW = hw.lead_hybrid_cpu_workers || sbCpuW;
    const recTag = isEs ? " · Recomendado" : " · Recommended";

    const setupSel = $("setup-compute-mode");
    if (setupSel && setupSel.options && setupSel.options.length >= 3) {
      setupSel.options[0].textContent = hasCuda
        ? (isEs
            ? `SuperBatch Híbrido (GPU ≤${sbMax} + ${sbCpuW} CPU HiGHS/LQRE)${recMode === "auto" ? recTag : ""}`
            : `Hybrid SuperBatch (GPU ≤${sbMax} + ${sbCpuW} CPU HiGHS/LQRE)${recMode === "auto" ? recTag : ""}`)
        : (isEs ? "Híbrido (Sin CUDA → CPU)" : "Hybrid (No CUDA → CPU)");
      setupSel.options[1].textContent = hasCuda
        ? (isEs
            ? `Solo GPU SuperBatch (≤${sbMax} Batch)${recMode === "gpu_only" ? recTag : ""}`
            : `GPU SuperBatch Only (≤${sbMax} Batch)${recMode === "gpu_only" ? recTag : ""}`)
        : (isEs ? "Solo GPU (CUDA no activo)" : "GPU Only (CUDA not active)");
      setupSel.options[2].textContent = isEs
        ? `CPU Paralelo (${bo3CpuW} Procesos)${recMode === "cpu_parallel" ? recTag : ""}`
        : `CPU Parallel (${bo3CpuW} Processes)${recMode === "cpu_parallel" ? recTag : ""}`;
      if (!setupSel.dataset.autoSetBest) {
        setupSel.value = recMode;
        setupSel.dataset.autoSetBest = "1";
      }
    }

    const llSel = $("ll-compute-mode");
    if (llSel && llSel.options && llSel.options.length >= 3) {
      llSel.options[0].textContent = hasCuda
        ? (isEs
            ? `SuperBatch Híbrido (GPU ≤${sbMax} + ${leadHybW} CPU)${recMode === "auto" ? recTag : ""}`
            : `Hybrid SuperBatch (GPU ≤${sbMax} + ${leadHybW} CPU)${recMode === "auto" ? recTag : ""}`)
        : (isEs ? "Híbrido (Sin CUDA → CPU)" : "Hybrid (No CUDA → CPU)");
      llSel.options[1].textContent = hasCuda
        ? (isEs
            ? `Solo GPU SuperBatch (≤${sbMax} Batch)${recMode === "gpu_only" ? recTag : ""}`
            : `GPU SuperBatch Only (≤${sbMax} Batch)${recMode === "gpu_only" ? recTag : ""}`)
        : (isEs ? "Solo GPU (CUDA no activo)" : "GPU Only (CUDA not active)");
      llSel.options[2].textContent = isEs
        ? `CPU Paralelo (${leadCpuW} Procesos)${recMode === "cpu_parallel" ? recTag : ""}`
        : `CPU Parallel (${leadCpuW} Processes)${recMode === "cpu_parallel" ? recTag : ""}`;
      if (!llSel.dataset.autoSetBest) {
        llSel.value = recMode;
        llSel.dataset.autoSetBest = "1";
      }
    }
  }

  function renderPipelineLogs() {
    const feed = $("pipeline-log-feed");
    if (!feed) return;
    const pk = profileKey();
    const isEs = state.lang === "es";
    const hasCuda = Boolean(state.app && state.app.device_type === "cuda");
    const selMode = ($("setup-compute-mode") && $("setup-compute-mode").value) || "auto";
    const isCpuOnlyRun = !hasCuda || selMode === "cpu_parallel";

    if (state.activeStream && (!state.pipelineLogs || !state.pipelineLogs.length)) {
      feed.innerHTML = `<div class="log-waiting-banner">${
        isCpuOnlyRun
          ? (isEs
              ? "Procesos CPU Multi-Core ejecutando cada turno una sola vez en paralelo. Esperando a que terminen todos los workers para reconstruir el log ordenado (Turno 1 → N)..."
              : "Multi-Core CPU worker processes are computing each turn strictly once in parallel. Waiting for all workers to finish before reconstructing the ordered log (Turn 1 → N)...")
          : (isEs
              ? "Trabajadores GPU + CPU ejecutando cada turno una sola vez en paralelo. Esperando a que terminen todos los hilos para reconstruir y mostrar el log completo en orden (Turno 1 → N) con etiqueta de hardware..."
              : "GPU + CPU workers are computing each turn strictly once in parallel. Waiting for all workers to finish before reconstructing and displaying the complete ordered log (Turn 1 → N) with hardware tags...")
      }</div>`;
      return;
    }

    // Group strictly by turn (0 = scheduler summary first, then Turn 1 -> N ascending) so turn headers NEVER repeat
    const orderedEntries = [...(state.pipelineLogs || [])].sort((a, b) => {
      const ta = Number(a.turn || 0);
      const tb = Number(b.turn || 0);
      if (ta !== tb) return ta - tb;
      return 0;
    });

    let html = "";
    let lastTurn = -1;

    orderedEntries.forEach((entry) => {
      const tNum = Number(entry.turn || 0);
      const wLbl = String(entry.compute_worker || "BALANCER");
      const hwDev = String(entry.hardware_device || "");
      const hwCls = workerHardwareClass(wLbl);

      if (tNum > 0 && tNum !== lastTurn) {
        lastTurn = tNum;
        const hwBadgeTxt = hwDev ? `${wLbl} · ${hwDev}` : wLbl;
        html += `<div class="log-turn-header">
          <span>${isEs ? `Turno ${tNum}` : `Turn ${tNum}`}</span>
          <span class="log-hw-badge ${hwCls}">${escapeHtml(hwBadgeTxt)}</span>
        </div>`;
      }
      const msg = (entry.messages && (entry.messages[pk] || entry.messages.es_vgc)) || entry.error || "";
      html += `<div class="log-line">
        <span class="log-hw-badge ${hwCls}">${escapeHtml(wLbl)}</span>
        <span class="log-phase ${escapeHtml(entry.phase)}">${escapeHtml(entry.phase)}</span>
        <span>${escapeHtml(msg)}</span>
      </div>`;
    });

    feed.innerHTML = html;
    feed.scrollTop = feed.scrollHeight;
  }

  function renderMatchSummaryUI(summary) {
    if (!summary) return;
    state.matchSummary = summary;
    const isEs = state.lang === "es";
    const bc = summary.badge_counts || {};

    $("done-acc-val").textContent = `${summary.accuracy_pct.toFixed(1)}%`;
    $("bar-acc-val").textContent = `${summary.accuracy_pct.toFixed(1)}%`;

    const chips = [
      { cls: "optimal", sym: "!!", cnt: bc.optimal || 0 },
      { cls: "good", sym: "!", cnt: bc.good || 0 },
      { cls: "inaccuracy", sym: "?!", cnt: bc.inaccuracy || 0 },
      { cls: "mistake", sym: "?", cnt: bc.weak_dominated || 0 },
      { cls: "blunder", sym: "??", cnt: bc.strict_dominated || 0 },
    ]
      .filter((b) => b.cnt > 0)
      .map((b) => `<span class="grade-chip ${b.cls}">${b.sym} ${b.cnt}</span>`)
      .join("");

    $("done-badges-strip").innerHTML = chips;
    $("bar-badge-counters").innerHTML = chips;

    const totM = (summary.total_timelines / 1e6).toFixed(2);
    $("done-meta-text").textContent = isEs
      ? `${summary.total_turns} turnos · ${totM}M sims · ${summary.total_elapsed_s}s`
      : `${summary.total_turns} turns · ${totM}M sims · ${summary.total_elapsed_s}s`;

    $("lbl-turning-point").textContent = isEs
      ? `Momento Clave: T${summary.turning_point_turn}`
      : `Turning Point: T${summary.turning_point_turn}`;
  }

  function getNextUncomputedTurn() {
    const rep = state.app && state.app.replay;
    if (!rep || !rep.turn_numbers || !rep.turn_numbers.length) return 1;
    const nextT = rep.turn_numbers.find((t) => !state.turnResults[t]);
    return nextT || null;
  }

  function computeClientMatchSummary() {
    const results = Object.values(state.turnResults).sort((a, b) => a.turn - b.turn);
    if (!results.length) return null;
    const counts = { optimal: 0, good: 0, inaccuracy: 0, weak_dominated: 0, strict_dominated: 0 };
    let worstTurn = results[0].turn;
    let worstReg = -1;
    let totTimelines = 0;
    let totElapsed = 0;
    let accSum = 0;
    results.forEach((tr) => {
      const act = tr.actual_action || {};
      const reg = Math.max(0, Number(act.nash_regret || 0));
      const vk = tr.verdict_key || "good";
      if (counts[vk] !== undefined) counts[vk] += 1;
      let tAcc = 100.0 * Math.exp(-1.85 * reg);
      if (vk === "strict_dominated") tAcc *= 0.55;
      else if (vk === "weak_dominated") tAcc *= 0.78;
      accSum += Math.max(0, Math.min(100, tAcc));
      if (reg > worstReg) {
        worstReg = reg;
        worstTurn = tr.turn;
      }
      totTimelines += Number(tr.total_timelines || 0);
      totElapsed += Number(tr.elapsed_s || 0);
    });
    return {
      accuracy_pct: Math.round((accSum / results.length) * 10) / 10,
      badge_counts: counts,
      turning_point_turn: worstTurn,
      turning_point_regret: Math.round(worstReg * 1000) / 1000,
      total_turns: results.length,
      total_timelines: totTimelines,
      total_elapsed_s: Math.round(totElapsed * 100) / 100,
    };
  }

  function updatePipelineActionButtons() {
    const isEs = state.lang === "es";
    const isRunning = !!state.activeStream;
    const nextT = getNextUncomputedTurn();
    const hasCompleted = Object.keys(state.turnResults).length > 0;

    const btnCancel = $("btn-cancel-stream");
    const btnResume = $("btn-resume-stream");
    const btnRestart = $("btn-restart-stream");
    if (!btnCancel || !btnResume || !btnRestart) return;

    btnCancel.style.display = isRunning ? "inline-flex" : "none";
    btnRestart.style.display = !isRunning && state.app && state.app.replay ? "inline-flex" : "none";

    if (!isRunning && hasCompleted && nextT !== null) {
      btnResume.style.display = "inline-flex";
      btnResume.textContent = isEs ? `Continuar (T${nextT}) ▶` : `Resume (T${nextT}) ▶`;
    } else {
      btnResume.style.display = "none";
    }
  }

  async function cancelActiveStream() {
    if (state.activeStream) {
      state.activeStream.close();
      state.activeStream = null;
    }
    try {
      await fetch("/api/analyze/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    } catch (_) {}
    $("live-status-dot").className = "status-dot error";
    $("live-tile-badge").textContent = state.lang === "es" ? "DETENIDO" : "STOPPED";
    $("live-tile-text").textContent =
      state.lang === "es"
        ? "Análisis detenido. Pulsa Continuar para retomar donde quedó o Reiniciar desde el Turno 1."
        : "Analysis stopped. Click Resume to continue where it left off or Restart from Turn 1.";
    if (Object.keys(state.turnResults).length > 0) {
      $("nav-step-review").disabled = false;
      const partial = computeClientMatchSummary();
      if (partial) renderMatchSummaryUI(partial);
    }
    updatePipelineActionButtons();
  }

  function openPipelineStream(startTurn) {
    if (!state.app || !state.app.replay) return;
    if (state.activeStream) {
      try { state.activeStream.close(); } catch (_) {}
      state.activeStream = null;
    }
    const numMc = parseInt($("setup-k-select").value || "128", 10);
    const twoPly = $("chk-two-ply") && $("chk-two-ply").checked ? 1 : 0;
    const computeMode = ($("setup-compute-mode") && $("setup-compute-mode").value) || "auto";
    const isResume = startTurn > 1;
    const alreadyDoneTurns = isResume
      ? Object.keys(state.turnResults).map((k) => parseInt(k, 10)).filter((n) => Number.isFinite(n)).sort((a, b) => a - b)
      : [];

    if (!isResume) {
      state.turnResults = {};
      state.llmCommentsByTurn = {};
      state.llmMeta = null;
      state.pipelineLogs = [];
      state.matchSummary = null;
      state.autoPausedTurns = {};
      $("pipeline-progress-fill").style.width = "0%";
      $("pipeline-progress-pill").textContent = `0 / ${state.app.replay.num_turns}`;
    }

    const hasCuda = Boolean(state.app && state.app.device_type === "cuda");
    const isCpuOnlyRun = !hasCuda || computeMode === "cpu_parallel";
    $("pipeline-done-banner").style.display = "none";
    $("pipeline-sub-meta").textContent = `${state.app.replay.trainer_1_name} vs. ${state.app.replay.trainer_2_name} · K=${numMc}${twoPly ? " · 2-Ply" : ""} · ${computeMode.toUpperCase()} · ${state.app.device}`;
    $("live-status-dot").className = "status-dot running";
    $("live-tile-badge").textContent = isResume ? `T${startTurn}` : "RUNNING";
    $("live-tile-text").textContent =
      state.lang === "es"
        ? (isResume
            ? `Reanudando turnos pendientes desde T${startTurn}...`
            : isCpuOnlyRun
              ? "Planificando turnos únicos en pool CPU Multi-Proceso..."
              : "Planificando turnos únicos en balanceador híbrido GPU+CPU...")
        : (isResume
            ? `Resuming remaining turns from T${startTurn}...`
            : isCpuOnlyRun
              ? "Scheduling unique turns across Multi-Process CPU pool..."
              : "Scheduling unique turns across Hybrid GPU+CPU balancer...");
    renderLiveWorkersStrip([]);

    const skipParam = alreadyDoneTurns.length ? `&skip_turns=${encodeURIComponent(alreadyDoneTurns.join(","))}` : "";
    const es = new EventSource(`/api/analyze/stream?num_mc=${numMc}&start_turn=${startTurn}&two_ply=${twoPly}&compute_mode=${encodeURIComponent(computeMode)}${skipParam}`);
    state.activeStream = es;
    updatePipelineActionButtons();
    renderPipelineLogs();

    function mergeReconstructedLogs(newLogs) {
      const byTurn = new Map();
      const schedulerEntries = [];
      const combined = isResume ? [...(state.pipelineLogs || []), ...(newLogs || [])] : [...(newLogs || [])];
      combined.forEach((entry) => {
        const tn = Number(entry.turn || 0);
        if (tn === 0) {
          schedulerEntries.push(entry);
        } else {
          if (!byTurn.has(tn)) byTurn.set(tn, []);
          byTurn.get(tn).push(entry);
        }
      });
      // On Resume, if a turn was re-received replace cleanly; keep only latest scheduler header
      const merged = [];
      if (schedulerEntries.length) {
        merged.push(schedulerEntries[schedulerEntries.length - 1]);
      }
      Array.from(byTurn.keys())
        .sort((a, b) => a - b)
        .forEach((tn) => {
          // Deduplicate identical (turn, phase) within each turn
          const seenPhase = new Set();
          byTurn.get(tn).forEach((ent) => {
            const pkKey = `${tn}:${ent.phase}`;
            if (!seenPhase.has(pkKey)) {
              seenPhase.add(pkKey);
              merged.push(ent);
            }
          });
        });
      state.pipelineLogs = merged;
    }

    es.addEventListener("scheduler", (ev) => {
      try {
        const plan = JSON.parse(ev.data || "{}");
        const isEs = state.lang === "es";
        const hwTxt = plan.superbatch_enabled
          ? `${plan.pipeline_arch || `GPU-SB + ${plan.cpu_workers || 6} CPU-LP`} (${plan.gpu_device_name || state.app.device})`
          : plan.use_gpu
            ? (plan.cpu_workers > 0
                ? `GPU (${plan.gpu_device_name || state.app.device}) + ${plan.cpu_workers} CPU`
                : `GPU (${plan.gpu_device_name || state.app.device})`)
            : `${plan.cpu_workers || 1} CPU Workers (${plan.threads_per_cpu_worker || 1}T/worker)`;
        $("live-tile-badge").textContent = String(plan.mode || "auto").toUpperCase();
        $("live-tile-text").textContent = isEs
          ? `Balanceador listo: ${hwTxt} · ${plan.total_scheduled_turns || (plan.turns || []).length} turnos únicos`
          : `Balancer ready: ${hwTxt} · ${plan.total_scheduled_turns || (plan.turns || []).length} unique turns`;
      } catch (_) {}
    });

    es.addEventListener("worker_progress", (ev) => {
      try {
        const snap = JSON.parse(ev.data || "{}");
        const doneCnt = alreadyDoneTurns.length + Number(snap.completed_count || 0);
        const totCnt = Number(snap.total_turns || state.app.replay.num_turns || 1);
        const pct = Math.min(100, Math.round((doneCnt / Math.max(1, totCnt)) * 100));
        $("pipeline-progress-fill").style.width = `${pct}%`;
        $("pipeline-progress-pill").textContent = `${Math.min(doneCnt, totCnt)} / ${totCnt}`;
        $("live-status-dot").className = "status-dot running";
        $("live-tile-badge").textContent = `${Math.min(doneCnt, totCnt)}/${totCnt}`;
        const activeList = snap.active_workers || [];
        renderLiveWorkersStrip(activeList);
        const summaryActive = activeList
          .map((w) => `[${w.worker}: T${w.turn}${w.state === "idle" ? " OK" : ` ${w.pct || 0}%`}]`)
          .join("  ");
        if (summaryActive) {
          $("live-tile-text").textContent = summaryActive;
        }
      } catch (_) {}
    });

    es.addEventListener("error", (ev) => {
      if (ev.data) {
        try {
          const payload = JSON.parse(ev.data);
          state.pipelineLogs.push({
            turn: payload.turn || 0,
            phase: "ERROR",
            compute_worker: payload.compute_worker || "ENGINE",
            messages: {
              es_vgc: `Error en turno ${payload.turn}: ${payload.error}`,
              en_vgc: `Error on turn ${payload.turn}: ${payload.error}`,
              es_scientific: `Error en turno ${payload.turn}: ${payload.error}`,
              en_scientific: `Error on turn ${payload.turn}: ${payload.error}`,
            },
          });
          renderPipelineLogs();
          $("live-status-dot").className = "status-dot error";
          $("live-tile-badge").textContent = "ERROR";
          $("live-tile-text").textContent = payload.error || "Engine error";
        } catch (_) {}
      }
    });

    es.addEventListener("cancelled", (ev) => {
      es.close();
      state.activeStream = null;
      renderLiveWorkersStrip([]);
      try {
        const payload = JSON.parse((ev && ev.data) || "{}");
        (payload.ordered_turns || []).forEach((tr) => {
          state.turnResults[tr.turn] = tr;
        });
        if (payload.reconstructed_logs && payload.reconstructed_logs.length) {
          mergeReconstructedLogs(payload.reconstructed_logs);
        }
      } catch (_) {}
      $("live-status-dot").className = "status-dot error";
      $("live-tile-badge").textContent = state.lang === "es" ? "DETENIDO" : "STOPPED";
      renderPipelineLogs();
      renderTimeline();
      updatePipelineActionButtons();
    });

    es.addEventListener("done", (ev) => {
      const payload = JSON.parse(ev.data || "{}");
      es.close();
      state.activeStream = null;
      renderLiveWorkersStrip([]);

      // Hydrate strictly ordered turns (T1 -> TN) reconstructed AFTER all workers joined
      (payload.ordered_turns || []).forEach((tr) => {
        state.turnResults[tr.turn] = tr;
      });
      if (payload.reconstructed_logs) {
        mergeReconstructedLogs(payload.reconstructed_logs);
      }

      const totCnt = state.app.replay.num_turns;
      const doneCnt = Object.keys(state.turnResults).length;
      $("pipeline-progress-fill").style.width = `${Math.min(100, Math.round((doneCnt / Math.max(1, totCnt)) * 100))}%`;
      $("pipeline-progress-pill").textContent = `${doneCnt} / ${totCnt}`;
      $("live-status-dot").className = "status-dot done";
      $("live-tile-badge").textContent = "DONE";
      const sStats = payload.scheduler_stats;
      const schedTxt = sStats
        ? (sStats.has_gpu && sStats.gpu_turns > 0
            ? ` (${sStats.gpu_turns} GPU-SB · ${sStats.cpu_turns} CPU-LP [${sStats.cpu_workers || 1}W] · ${sStats.elapsed_s}s)`
            : ` (${sStats.cpu_turns} CPU [${sStats.cpu_workers || 1}W] · ${sStats.elapsed_s}s)`)
        : "";
      $("live-tile-text").textContent =
        (state.lang === "es"
          ? "Todos los hilos finalizaron · Log reconstruido en orden (T1 → TN)."
          : "All workers finished · Log reconstructed in order (T1 → TN).") + schedTxt;

      renderPipelineLogs();
      renderTimeline();
      $("nav-step-pipeline").classList.add("done");
      $("nav-step-review").disabled = false;
      $("pipeline-done-banner").style.display = "flex";
      const fullSummary = isResume ? computeClientMatchSummary() : (payload.match_summary || computeClientMatchSummary());
      if (fullSummary) {
        renderMatchSummaryUI(fullSummary);
      }
      updatePipelineActionButtons();
      selectTurn(1, false, false);
      if (doneCnt > 0) {
        runAutoOrManualMatchLlmComments({ auto: true });
      }
    });

    es.onerror = () => {
      if (state.activeStream === es) {
        es.close();
        state.activeStream = null;
        updatePipelineActionButtons();
      }
    };
  }

  async function launchPipelineAnalysis() {
    if (state.activeStream) {
      await cancelActiveStream();
    }

    const isNativeBo1 = state.coachMatchMode === "bo1_cts" && state.bo3Replays.length <= 1;

    // Verify all opponent Pokémon sum to 66 SP when in Clamped Slider mode
    if (state.t2Inference && state.t2Inference.pokemon) {
      const incomplete = state.t2Inference.pokemon.filter((m) => {
        const sp = state.t2UserSpreads[m.base_species] || {};
        return STAT_KEYS.reduce((a, k) => a + Number(sp[k] || 0), 0) !== 66;
      });
      if (incomplete.length > 0) {
        const names = incomplete.map((m) => m.base_species).join(", ");
        $("setup-status-msg").textContent =
          state.lang === "es"
            ? `Completa exactamente 66 SP para: ${names} (o pulsa "Auto-SP").`
            : `Assign exactly 66 SP for: ${names} (or click "Auto-SP").`;
        return;
      }
    }

    const pov = $("setup-pov-select").value || null;
    const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
    const t1Id = state.selectedRosterId.t1 || null;
    const t2Id = state.t2Inference ? null : (state.selectedRosterId.t2 || null);
    const t1Paste = $("t1-paste-input").value || "";
    const t2Paste = state.t2Inference ? "" : ($("t2-paste-input").value || "");

    let loadRes;
    if (isNativeBo1) {
      // Native Bo1 CTS load: passes structured cts_sheet + spreads directly so zero edits are ever lost!
      const isSampleBo1 = state.rawReplayText === "__SAMPLE__" && !(state.bo1Replay && state.bo1Replay.raw_input);
      loadRes = await fetch("/api/bo1/load", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_input: isSampleBo1 ? "" : (state.bo1Replay && state.bo1Replay.raw_input) || state.rawReplayText,
          filename: (state.bo1Replay && state.bo1Replay.filename) || "Bo1 Replay",
          pov_trainer: pov,
          my_nicknames: isSampleBo1 ? "treces_gc" : rawNicks,
          t1_roster_id: t1Id,
          t1_paste_text: t1Paste,
          cts_sheet: state.t2Inference ? buildCtsSheetPayload() : null,
          t2_paste_text: t2Paste,
          t2_user_spreads: state.t2Inference ? state.t2UserSpreads : null,
          t1_save_meta: {
            save_to_db: $("t1-save-db-check").checked,
            display_name: $("t1-save-name").value,
          },
          t2_save_meta: {
            save_to_db: $("t2-save-db-check").checked,
            display_name: $("t2-save-name").value,
          },
        }),
      });
    } else {
      // Bo3 OTS series load
      if (state.t2CtsDirty && state.t2Inference && state.t2Inference.pokemon) {
        const okSync = await runBo3OpponentInference(buildCurrentT2InferredPaste());
        if (okSync === false) return;
        state.t2CtsDirty = false;
      }
      loadRes = await fetch("/api/bo3/load", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          replays: state.bo3Replays.length ? state.bo3Replays : null,
          pov_trainer: pov,
          my_nicknames: state.rawReplayText === "__SAMPLE__" && !state.bo3Replays.length ? "treces_gc" : rawNicks,
          t1_roster_id: t1Id,
          t2_roster_id: t2Id,
          t1_paste_text: t1Paste,
          t2_paste_text: t2Paste,
          t2_user_spreads: state.t2Inference ? state.t2UserSpreads : null,
          active_game_index: state.activeGameIndex || 0,
          t1_save_meta: {
            save_to_db: $("t1-save-db-check").checked,
            display_name: $("t1-save-name").value,
          },
          t2_save_meta: {
            save_to_db: $("t2-save-db-check").checked,
            display_name: $("t2-save-name").value,
          },
        }),
      });
    }
    const appSummary = await loadRes.json();
    if (appSummary.missing_t1_team) {
      $("setup-status-msg").textContent =
        state.lang === "es"
          ? "Selecciona tu equipo guardado (Team DB) o pega tu Showdown Paste (66-SP) de trainer_1 antes de analizar."
          : "Select your saved Team DB roster or paste your 66-SP trainer_1 Showdown team before analyzing.";
      if ($("t1-paste-drawer")) $("t1-paste-drawer").style.display = "block";
      updateLaunchReadiness();
      return;
    }
    if (appSummary.error) {
      $("setup-status-msg").textContent = `Error: ${appSummary.error}`;
      return;
    }
    state.app = appSummary;
    state.bo3TurnCache = {};
    state.activeGameIndex = appSummary.active_game_index || 0;
    renderSavedTeamsList("t1");
    renderSavedTeamsList("t2");
    populatePrepRosterSelect();
    renderBo3GameTabs();

    $("nav-step-pipeline").disabled = false;
    $("nav-step-setup").classList.add("done");
    setStep("pipeline");

    $("showdown-iframe").src = `/api/replay-player?ts=${Date.now()}`;
    updateReviewHeaderMeta();
    openPipelineStream(1);
  }

  // -------------------------------------------------------------------------
  // Step 3: Clean Tabbed Review Workspace
  // -------------------------------------------------------------------------
  function updateReviewHeaderMeta() {
    if (!state.app || !state.app.replay) return;
    const rep = state.app.replay;
    $("match-title").textContent = `${rep.trainer_1_name} vs. ${rep.trainer_2_name}`;
    $("ots-match-indicator").textContent = state.app.closed_sheet_inferred
      ? `${rep.format_name || "Reg M-D"} · ${state.lang === "es" ? "Sin OTS" : "Closed-Sheet"}`
      : (rep.format_name || "Reg M-D");

    const tSel = $("telemetry-team-select");
    if (tSel) {
      const prevVal = tSel.value;
      tSel.innerHTML = "";
      const existingTeams = (state.app.telemetry_teams || []).slice();
      const ownRosters = ((state.app && state.app.rosters) || []).filter((r) => (r.team_scope || "own") !== "rival");
      const seen = new Set();
      const addOpt = (val, label) => {
        const clean = String(val || "").trim();
        if (!clean || seen.has(clean)) return;
        seen.add(clean);
        const opt = document.createElement("option");
        opt.value = clean;
        opt.textContent = label;
        tSel.appendChild(opt);
      };
      ownRosters.forEach((r) => {
        const slug = String(r.roster_id || "").trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_").replace(/^_+|_+$/g, "");
        const hasCsv = existingTeams.includes(slug);
        addOpt(slug, `${r.display_name || r.roster_id} ${hasCsv ? "[CSV]" : "(+CSV)"}`);
      });
      existingTeams.forEach((tf) => addOpt(tf, `${tf}`));
      if (!seen.size) addOpt("my_team", "my_team");

      const prefT1 = state.selectedRosterId && state.selectedRosterId.t1
        ? String(state.selectedRosterId.t1).trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_").replace(/^_+|_+$/g, "")
        : "";
      if (prefT1 && seen.has(prefT1)) tSel.value = prefT1;
      else if (prevVal && seen.has(prevVal)) tSel.value = prevVal;
    }
  }

  function getActiveCommentary(tr) {
    if (!tr) return null;
    const vars = tr.commentary_variants || {};
    return vars[profileKey()] || tr.commentary;
  }

  function renderTimeline() {
    const container = $("turn-pills");
    if (!container) return;
    container.innerHTML = "";
    const rep = state.app && state.app.replay;
    if (!rep) return;

    rep.turn_numbers.forEach((t) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "turn-pill" + (t === state.currentTurn ? " active" : "");
      const tr = state.turnResults[t];
      const com = getActiveCommentary(tr);
      const badgeHtml = com
        ? `<span class="sym ${com.badge_class}">${escapeHtml(com.symbol)}</span>`
        : `<span class="muted-xs">·</span>`;
      btn.innerHTML = `<span>T${t}</span>${badgeHtml}`;
      btn.onclick = () => selectTurn(t, true, false);
      container.appendChild(btn);
    });
  }

  function buildEvalChartSvg() {
    const rep = state.app && state.app.replay;
    if (!rep || !rep.turn_numbers.length) return "";
    const turns = rep.turn_numbers;
    const w = 600, h = 92, padX = 20, padY = 14;
    const midY = h / 2;

    let inner = `<line x1="${padX}" y1="${midY}" x2="${w - padX}" y2="${midY}" stroke="#253249" stroke-dasharray="4 4" stroke-width="1"/>`;
    const pts = [];
    turns.forEach((t, idx) => {
      const tr = state.turnResults[t];
      if (!tr) return;
      const x = turns.length === 1 ? w / 2 : padX + (idx / (turns.length - 1)) * (w - 2 * padX);
      const clamped = Math.max(-3.0, Math.min(3.0, tr.nash_value));
      const y = midY - (clamped / 3.0) * (midY - padY);
      pts.push({ t, x, y, tr });
    });

    if (pts.length >= 2) {
      const d = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
      inner += `<path d="${d}" fill="none" stroke="#3b82f6" stroke-width="2"/>`;
    }

    const colorMap = {
      optimal: "#4ade80",
      good: "#60a5fa",
      inaccuracy: "#facc15",
      mistake: "#fb923c",
      blunder: "#f87171",
    };

    pts.forEach((p) => {
      const com = getActiveCommentary(p.tr) || {};
      const c = colorMap[com.badge_class] || "#60a5fa";
      const r = p.t === state.currentTurn ? 5.5 : 3.5;
      inner += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r}" fill="${c}" stroke="#0b101b" stroke-width="1.5" style="cursor:pointer" data-chart-turn="${p.t}"><title>T${p.t}: ${p.tr.nash_value.toFixed(2)} (${escapeHtml(com.badge || "")})</title></circle>`;
    });

    return `<svg class="eval-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${inner}</svg>`;
  }

  function renderTurnPanel(data) {
    if (!data || !state.app || !state.app.replay) return;
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const com = getActiveCommentary(data) || data.commentary;
    const act = data.actual_action;
    const best = (data.top_actions && data.top_actions[0]) || act;
    const f = data.field;
    const rep = state.app.replay;

    $("coach-panel-title").textContent = isEs ? `Turno ${data.turn}` : `Turn ${data.turn}`;
    const headBadge = $("coach-head-badge");
    if (headBadge && com) {
      headBadge.style.display = "inline-flex";
      headBadge.className = `verdict-pill ${com.badge_class || ""}`;
      headBadge.textContent = `${com.symbol || ""} ${com.badge || ""}`.trim();
    }
    const workerSuffix = data.compute_worker ? ` · ${data.compute_worker}` : "";
    $("turn-compute-meta").textContent = isSci
      ? `[${data.matrix_shape[0]}×${data.matrix_shape[1]}] · ${(data.total_timelines / 1000).toFixed(0)}k · ${data.elapsed_s}s${workerSuffix}`
      : `${data.elapsed_s}s${workerSuffix}`;

    const fieldTags = [];
    if (f.weather) fieldTags.push(`${f.weather} ${f.weather_turns}t`);
    if (f.terrain) fieldTags.push(`${f.terrain} ${f.terrain_turns}t`);
    if (f.trick_room_turns > 0) fieldTags.push(`Trick Room ${f.trick_room_turns}t`);
    if (f.t1_tailwind > 0) fieldTags.push(`Tailwind T1 ${f.t1_tailwind}t`);
    if (f.t2_tailwind > 0) fieldTags.push(`Tailwind T2 ${f.t2_tailwind}t`);
    const fieldStr = fieldTags.length ? fieldTags.join(" · ") : (isEs ? "Campo limpio" : "Clean field");

    const sameAsBest = best && JSON.stringify(best.choice_pair) === JSON.stringify(act.choice_pair);
    const lossVal = act.nash_regret;
    const fmtScore = (v) => `${v >= 0 ? "+" : ""}${v.toFixed(isSci ? 3 : 2)}`;
    const liveQre = getTurnLiveQre(data);
    const getLiveT1QrePct = (row) => {
      if (liveQre && typeof row.row_idx === "number" && row.row_idx >= 0 && row.row_idx < liveQre.p.length) {
        return liveQre.p[row.row_idx] * 100.0;
      }
      return Number(row.qre_pct || 0);
    };
    const getLiveT2QrePct = (row) => {
      if (liveQre && typeof row.col_idx === "number" && row.col_idx >= 0 && row.col_idx < liveQre.q.length) {
        return liveQre.q[row.col_idx] * 100.0;
      }
      return Number(row.qre_pct || 0);
    };

    const activeT1SpritesHtml = ((data.board && data.board.trainer_1) || [])
      .filter((m) => m.role === "Active" && m.sprite_url)
      .slice(0, 2)
      .map((m) => `<img src="${escapeHtml(m.sprite_url)}" alt="${escapeHtml(m.species)}" title="${escapeHtml(m.species)}" />`)
      .join("");

    const tPunish = getTermInfo("security_floor", isEs ? "Counter más fuerte" : "Counter That Punishes", true);
    const showPunish = act.worst_counter_desc && act.worst_counter_desc !== "N/A";
    const punishHtml = showPunish
      ? `<div class="punish-callout" title="${escapeHtml(tPunish.tooltip)}">
          <span><strong>${escapeHtml(tPunish.label)}:</strong> ${escapeHtml(act.worst_counter_desc)}</span>
          <span class="compare-delta">${fmtScore(act.security_floor)}</span>
        </div>`
      : "";

    const heroHtml = `
      <div class="verdict-hero ${com.badge_class}">
        <div class="verdict-row">
          <span class="verdict-pill ${com.badge_class}">${escapeHtml(com.symbol)} ${escapeHtml(com.badge)}</span>
          <span class="muted-xs">${escapeHtml(fieldStr)} · #${act.rank}/${act.total_actions}</span>
        </div>
        <div class="verdict-headline">${escapeHtml(com.headline)}</div>

        <div class="tactical-compare-grid ${sameAsBest ? "single" : ""}">
          <div class="tactical-play-card played">
            <div class="tactical-card-head">
              <span>${isEs ? "Tu jugada" : "Your play"}</span>
              <span class="compare-delta">${fmtScore(act.risk_ev)}</span>
            </div>
            <div class="tactical-card-sprites">
              ${activeT1SpritesHtml}
              <span class="tactical-play-desc">${escapeHtml(act.desc)}</span>
            </div>
          </div>
          ${
            !sameAsBest
              ? `<div class="tactical-play-card best">
                  <div class="tactical-card-head">
                    <span>${isEs ? "Recomendada #1" : "#1 Recommended"}</span>
                    <span class="compare-delta">${fmtScore(best.risk_ev)} (${lossVal > 0 ? "-" : ""}${lossVal.toFixed(isSci ? 3 : 2)})</span>
                  </div>
                  <div class="tactical-card-sprites">
                    ${activeT1SpritesHtml}
                    <span class="tactical-play-desc">${escapeHtml(best.desc)}</span>
                  </div>
                </div>`
              : ""
          }
        </div>
        ${punishHtml}
      </div>
    `;

    const fallbackPillarMap = isSci
      ? {
          material: { label: isEs ? "Ventaja Material (ΔHP + ΔKO)" : "Material (ΔHP + ΔKO)", desc: "" },
          threat: { label: isEs ? "Amenaza Letal Ponderada por Velocidad" : "Speed-Weighted Lethal Threat", desc: "" },
          malposition: { label: isEs ? "Atrapamiento Posicional y Escape a Banca" : "Positional Trap & Escape Equity", desc: "" },
          restriction: { label: isEs ? "Restricción del Espacio de Acciones" : "Action-Space Restriction", desc: "" },
          status_boost: { label: isEs ? "Valor de Estados y Modificadores de Stat" : "Role-Weighted Status & Boosts", desc: "" },
          two_turn_prime: { label: isEs ? "Valor Diferido de 2 Turnos (Cond. a HP)" : "HP-Gated 2-Turn Primed Value", desc: "" },
          resources: { label: isEs ? "Economía de Escudos y Recursos" : "Shield & Resource Economy", desc: "" },
          field_tempo: { label: isEs ? "Tempo de Campo y Turnos Restantes" : "Turn-Scaled Field & Tempo", desc: "" },
        }
      : {
          material: { label: isEs ? "Vida y KOs" : "HP & KOs (Material)", desc: "" },
          threat: { label: isEs ? "Amenaza de KO" : "Lethal KO Pressure", desc: "" },
          malposition: { label: isEs ? "Posicionamiento y Cambios" : "Pinned Matchups & Safe Switches", desc: "" },
          restriction: { label: isEs ? "Bloqueo de Jugadas" : "Move Locks (Choice / Taunt / Protect)", desc: "" },
          status_boost: { label: isEs ? "Estados y Boosts" : "Status & Stat Boosts", desc: "" },
          two_turn_prime: { label: isEs ? "Golpe Cargado (Próx. Turno)" : "Primed Next-Turn Threats", desc: "" },
          resources: { label: isEs ? "Sash, Mega y Objetos" : "Shields, Items & Mega Reserve", desc: "" },
          field_tempo: { label: isEs ? "Speed Control, Clima y Campo" : "Speed Control, Weather & Field", desc: "" },
        };
    const glossaryPillars =
      (state.app && state.app.terminology && state.app.terminology.pillars) ||
      (state.app && state.app.glossary && state.app.glossary.pillars) ||
      {};
    const getPillarInfo = (pkey) => {
      const regEntry = glossaryPillars[pkey] && glossaryPillars[pkey][state.lang] && glossaryPillars[pkey][state.lang][state.style];
      if (regEntry && regEntry.label) return { label: regEntry.label, desc: regEntry.desc || "" };
      return fallbackPillarMap[pkey] || { label: pkey, desc: "" };
    };

    const tVal = getTermInfo("nash_value", "Turn Advantage", false);
    const tLoss = getTermInfo("nash_regret", "Play Cost", false);
    const tCvar = getTermInfo("cvar_10", "Bad-Luck Floor", false);
    const tSurv = getTermInfo("ieds_survivors", "Viable Plays", false);
    const kpiStripHtml = `
      <div class="kpi-strip">
        <div class="kpi-card" title="${escapeHtml(tVal.tooltip)}">
          <div class="kpi-name">${escapeHtml(tVal.label)}</div>
          <div class="kpi-value">${fmtScore(data.nash_value)}</div>
        </div>
        <div class="kpi-card" title="${escapeHtml(tLoss.tooltip)}">
          <div class="kpi-name">${escapeHtml(tLoss.label)}</div>
          <div class="kpi-value">${act.nash_regret.toFixed(isSci ? 3 : 2)}</div>
        </div>
        <div class="kpi-card" title="${escapeHtml(tCvar.tooltip)}">
          <div class="kpi-name">${escapeHtml(tCvar.label)}</div>
          <div class="kpi-value">${fmtScore(act.cvar10)}</div>
        </div>
        <div class="kpi-card" title="${escapeHtml(tSurv.tooltip)}">
          <div class="kpi-name">${escapeHtml(tSurv.label)}</div>
          <div class="kpi-value">${data.ieds.t1_strict}/${data.ieds.t1_total}</div>
        </div>
      </div>
    `;

    let tabHtml = "";

    if (state.activeCoachTab === "advice") {
      const tMix = getTermInfo("nash_mix", "Mix %", true);
      const tQre = getTermInfo("human_qre", "Human %", true);
      const top3 = (data.top_actions || []).slice(0, 3);
      const top3Html = top3
        .map(
          (r, i) => `<div class="top3-row ${r.is_played ? "is-played" : ""}">
            <span class="top3-rank">#${i + 1}</span>
            <span class="top3-desc">${escapeHtml(r.desc)}</span>
            <span class="top3-meta">${fmtScore(r.risk_ev)} · ${r.nash_pct.toFixed(0)}% / ${getLiveT1QrePct(r).toFixed(0)}%</span>
          </div>`
        )
        .join("");

      const eqDrv = (data.equity_breakdown && data.equity_breakdown.top_drivers) || [];
      const eqChips = eqDrv
        .slice(0, 3)
        .map((d) => {
          const v = Number(d.value || 0);
          const cls = v > 0.02 ? "pos" : v < -0.02 ? "neg" : "";
          const pInfo = getPillarInfo(d.pillar);
          return `<span class="eq-chip ${cls}" title="${escapeHtml(pInfo.desc || pInfo.label)}">${v >= 0 ? "+" : ""}${v.toFixed(2)} ${escapeHtml(pInfo.label)}</span>`;
        })
        .join("");
      const bulletCount = (com.bullets || []).length;
      const aiComment = state.llmCommentsByTurn[data.turn];
      const aiBusy = Boolean(state.llmGeneratingAll || state.llmGeneratingTurn === data.turn);
      const aiMetaBadge = state.llmMeta
        ? `${state.llmMeta.source_label} · ${state.llmMeta.model}`
        : (isEs ? "Skill + Teoría de Juegos" : "Skill + Game Theory");
      const aiInsightHtml = `
        <div class="advice-item info" style="margin-top:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px">
            <span class="advice-tag" style="margin:0">${isEs ? "Nota del Coach" : "Coach Note"} · ${escapeHtml(aiMetaBadge)}</span>
            <button class="btn btn-ghost btn-xs" id="btn-regen-turn-llm" type="button" ${aiBusy ? "disabled" : ""}>
              ${aiBusy ? (isEs ? "Generando..." : "Generating...") : (isEs ? "Regenerar" : "Regenerate")}
            </button>
          </div>
          <div class="advice-text">${
            aiComment
              ? formatStructuredMarkdownHtml(aiComment)
              : escapeHtml(
                  aiBusy
                    ? (isEs ? "Liberando VRAM y generando nota táctica..." : "Releasing GPU cache and generating tactical note...")
                    : (isEs ? "Pulsa Regenerar para crear una nota táctica concisa de este turno." : "Click Regenerate to create a concise tactical note for this turn.")
                )
          }</div>
        </div>
      `;

      tabHtml = `
        ${heroHtml}
        ${kpiStripHtml}
        ${aiInsightHtml}
        <div class="subhead">${isEs ? `Top 3 líneas (${tMix.label} / ${tQre.label})` : `Top 3 lines (${tMix.label} / ${tQre.label})`}</div>
        <div class="top3-list">${top3Html}</div>
        <div class="coach-summary-footer">
          <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">${eqChips}</div>
          <div class="hud-bridge-row">
            <button class="btn btn-ghost btn-xs" type="button" data-hud-bridge="prep">Prep</button>
            <button class="btn btn-ghost btn-xs" type="button" data-hud-bridge="lead-lab">Lead Lab</button>
            ${
              bulletCount > 0
                ? `<button class="btn btn-ghost btn-xs" type="button" data-jump-coach-tab="details">${
                    isEs ? `Ver ${bulletCount} claves →` : `View ${bulletCount} takeaways →`
                  }</button>`
                : ""
            }
          </div>
        </div>
      `;
    } else if (state.activeCoachTab === "details") {
      const bullets = com.bullets || [];
      const bulletsHtml = bullets
        .map(
          (b) => `<li class="advice-item ${b.tone}">
            <div class="advice-tag">${escapeHtml(b.tag)}</div>
            <div class="advice-text">${escapeHtml(b.text)}</div>
          </li>`
        )
        .join("");

      const eqP = (data.equity_breakdown && data.equity_breakdown.nash_pillars) || null;
      const eqEntries = eqP
        ? Object.entries(eqP).filter(([, val]) => Math.abs(Number(val || 0)) >= 0.01)
        : [];
      const maxAbs = Math.max(0.25, ...eqEntries.map(([, val]) => Math.abs(Number(val || 0))));
      const eqBarHtml = eqEntries.length
        ? `<div class="pillar-tug-box">
            <div class="subhead" style="margin:0 0 2px">${
              isSci
                ? (isEs ? "Desglose 8 Pilares de Equidad (U_risk)" : "8-Pillar Victory Equity Breakdown")
                : (isEs ? "Por qué gana la jugada recomendada (8 Pilares)" : "Why the recommended play wins (8 Pillars)")
            }</div>
            ${eqEntries
              .map(([k, val]) => {
                const n = Number(val || 0);
                const pctW = Math.min(50, Math.round((Math.abs(n) / maxAbs) * 50));
                const cls = n >= 0 ? "pos" : "neg";
                const pInfo = getPillarInfo(k);
                return `<div class="pillar-tug-row" title="${escapeHtml(pInfo.desc || pInfo.label)}">
                  <span class="pillar-tug-lbl">${escapeHtml(pInfo.label)}</span>
                  <div class="pillar-tug-track">
                    <div class="pillar-tug-mid"></div>
                    <div class="pillar-tug-fill ${cls}" style="width:${pctW}%"></div>
                  </div>
                  <span class="pillar-tug-val ${cls}">${n >= 0 ? "+" : ""}${n.toFixed(2)}</span>
                </div>`;
              })
              .join("")}
          </div>`
        : "";

      tabHtml = `
        <div class="subhead">${isEs ? `Claves tácticas — Turno ${data.turn}` : `Tactical takeaways — Turn ${data.turn}`}</div>
        <ul class="advice-list ${bullets.length <= 2 ? "single-col" : ""}">${bulletsHtml}</ul>
        ${eqBarHtml}
      `;
    } else if (state.activeCoachTab === "matrix") {
      const tRisk = getTermInfo("risk_utility", "Score", true);
      const tCvarShort = getTermInfo("cvar_10", "10% RNG", true);
      const tMix = getTermInfo("nash_mix", "Mix %", true);
      const tQre = getTermInfo("human_qre", "Human %", true);

      const tableRows = [...(data.top_actions || [])];
      if (!tableRows.some((r) => r.is_played)) {
        tableRows.push(act);
      }

      const actionsHtml = tableRows
        .map((r, idx) => {
          const okLbl = isSci ? "SURV" : (isEs ? "VIABLE" : "OK");
          const badLbl = isSci ? `DOM R${r.strict_dominated_by ? r.strict_dominated_by.round : "?"}` : (isEs ? "SUPERADA" : "OUTCLASSED");
          const stPill = r.survived_strict_ieds
            ? `<span class="status-pill-sm ok">${okLbl}</span>`
            : `<span class="status-pill-sm bad">${badLbl}</span>`;
          const rk = r.is_played && idx >= data.top_actions.length ? `#${act.rank}` : `#${idx + 1}`;
          const mixPct = Number(r.nash_pct || 0);
          const humPct = getLiveT1QrePct(r);
          return `<tr class="${r.is_played ? "played-row" : ""}" data-qre-row-idx="${r.row_idx}">
            <td>${rk}</td>
            <td>${escapeHtml(r.desc)}</td>
            <td>${stPill}</td>
            <td class="num">${fmtScore(r.risk_ev)}</td>
            <td class="num">${fmtScore(r.cvar10)}</td>
            <td class="num"><span class="prob-mini-wrap"><span class="prob-mini-track"><span class="prob-mini-fill" style="width:${Math.min(100, mixPct).toFixed(0)}%"></span></span>${mixPct.toFixed(1)}%</span></td>
            <td class="num"><span class="prob-mini-wrap"><span class="prob-mini-track"><span class="prob-mini-fill human" style="width:${Math.min(100, humPct).toFixed(0)}%"></span></span><span class="qre-live-pct-txt">${humPct.toFixed(1)}%</span></span></td>
          </tr>`;
        })
        .join("");

      const elimRows = (data.ieds.sample_eliminations || [])
        .map(
          (e) => `<tr>
            <td>R${e.round}</td>
            <td>${escapeHtml(e.eliminated)}</td>
            <td>${escapeHtml(e.dominated_by)}</td>
            <td class="num">+${e.worst_margin.toFixed(2)} / +${e.mean_margin.toFixed(2)}</td>
          </tr>`
        )
        .join("");

      tabHtml = `
        ${renderQreBetaControlHtml("review-matrix")}
        <table class="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>${isEs ? "Jugada" : "Play"}</th>
              <th title="${escapeHtml(tSurv.tooltip)}">${escapeHtml(getTermInfo("ieds_survivors", "Estado", true).label)}</th>
              <th class="num" title="${escapeHtml(tRisk.tooltip)}">${escapeHtml(tRisk.label)}</th>
              <th class="num" title="${escapeHtml(tCvarShort.tooltip)}">${escapeHtml(tCvarShort.label)}</th>
              <th class="num" title="${escapeHtml(tMix.tooltip)}">${escapeHtml(tMix.label)}</th>
              <th class="num" title="${escapeHtml(tQre.tooltip)}">${escapeHtml(tQre.label)}</th>
            </tr>
          </thead>
          <tbody>${actionsHtml}</tbody>
        </table>

        <details class="inspector">
          <summary>${
            isSci
              ? (isEs ? `Inspector IEDS (${data.ieds.t1_strict_elim} dominadas en ${data.ieds.strict_rounds} rondas)` : `IEDS Inspector (${data.ieds.t1_strict_elim} dominated in ${data.ieds.strict_rounds} rounds)`)
              : (isEs ? `Jugadas descartadas (${data.ieds.t1_strict_elim} siempre inferiores)` : `Pruned plays (${data.ieds.t1_strict_elim} always outclassed)`)
          }</summary>
          <div style="margin-top:6px">
            ${
              elimRows
                ? `<table class="data-table">
                    <thead><tr><th>R</th><th>${isEs ? "Descartada" : "Eliminated"}</th><th>${isEs ? "Superada por" : "Beaten by"}</th><th class="num">Min / Avg</th></tr></thead>
                    <tbody>${elimRows}</tbody>
                  </table>`
                : `<span class="muted-sm">${isEs ? "Ninguna jugada fue estrictamente superada." : "No play was strictly outclassed."}</span>`
            }
          </div>
        </details>
      `;
    } else if (state.activeCoachTab === "board") {
      const renderSide = (title, mons) => {
        const rows = (mons || [])
          .map((m) => {
            const boosts = [];
            if (m.atk_boost) boosts.push(`Atk${m.atk_boost > 0 ? "+" : ""}${m.atk_boost}`);
            if (m.spa_boost) boosts.push(`SpA${m.spa_boost > 0 ? "+" : ""}${m.spa_boost}`);
            if (m.spd_boost) boosts.push(`SpD${m.spd_boost > 0 ? "+" : ""}${m.spd_boost}`);
            const bStr = boosts.length ? ` [${boosts.join(",")}]` : "";
            const protTag = m.protect_prev ? " [P]" : "";
            const otsBadge = m.cts_inferred
              ? `<span class="match-mode-badge cts" title="${isEs ? "Set CTS inferido / editado por ti (sin |showteam|)" : "Inferred / user-edited CTS set (no |showteam|)"}">CTS</span>`
              : m.ots_verified
                ? `<span class="ots-verified-chip" title="${isEs ? "Movimientos verificados desde OTS oficial del replay / paste" : "Moves verified from official replay |showteam| OTS / paste"}">OTS ${UI_ICONS.check}</span>`
                : "";
            const movesLine =
              m.moves && m.moves.length
                ? `<div class="board-mon-moves">${m.moves.map((mv) => `<span class="board-move-pill">${escapeHtml(mv)}</span>`).join("")}</div>`
                : "";
            return `<div class="board-mon ${m.hp_cur <= 0 ? "fainted" : ""}">
              <div class="board-mon-top">
                <span class="board-mon-left">
                  ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.species, m.item)}
                  <span><strong>${m.role === "Active" ? "ACT" : "BNC"}</strong> ${escapeHtml(m.species)}${escapeHtml(bStr)}${protTag} ${otsBadge}</span>
                </span>
                <span class="muted-xs">${m.hp_pct}% · ${m.spe} Spe${m.ability ? ` · ${escapeHtml(m.ability)}` : ""}</span>
              </div>
              ${movesLine}
            </div>`;
          })
          .join("");
        return `<div class="side-card"><div class="side-head">${escapeHtml(title)}</div>${rows}</div>`;
      };

      const koEntries = Object.entries(act.ko_probs_vs_actual_opp || {});
      const koStrip = koEntries.length
        ? `<div class="equity-drivers-strip">
            <span class="muted-xs" style="font-weight:700">${isEs ? "Prob. KO:" : "KO Odds:"}</span>
            ${koEntries
              .map(([sp, pct]) => `<span class="eq-chip">${escapeHtml(sp)} ${Number(pct).toFixed(0)}%</span>`)
              .join("")}
          </div>`
        : "";

      tabHtml = `
        <div class="subhead" style="display:flex;justify-content:space-between;align-items:center">
          <span>${isEs ? `Tablero al inicio del Turno ${data.turn}` : `Board at start of Turn ${data.turn}`}</span>
          <span class="muted-xs" style="text-transform:none">${escapeHtml(fieldStr)}</span>
        </div>
        <div class="board-columns">
          ${renderSide(rep.trainer_1_name, data.board.trainer_1)}
          ${renderSide(rep.trainer_2_name, data.board.trainer_2)}
        </div>
        ${koStrip}
      `;
    } else if (state.activeCoachTab === "telemetry") {
      const fid = data.turn_fidelity || {};
      const ls = data.luck_vs_skill || {};
      const tTags = data.telemetry_tags || [];
      const teleSummary = (state.matchSummary && state.matchSummary.telemetry_analytics) || null;
      const fidSummary = (state.matchSummary && state.matchSummary.turn_fidelity_summary) || (teleSummary && teleSummary.turn_fidelity_summary) || null;
      const fidPct = fid.fidelity_score_pct != null ? Number(fid.fidelity_score_pct).toFixed(1) : "100.0";
      const covPct = fid.rng_support_coverage_pct != null ? Number(fid.rng_support_coverage_pct).toFixed(1) : "100.0";
      const koCalPct = fid.ko_fidelity_pct != null ? Number(fid.ko_fidelity_pct).toFixed(1) : "100.0";
      const matchFidPct =
        fidSummary && fidSummary.mean_fidelity_pct != null
          ? `${Number(fidSummary.mean_fidelity_pct).toFixed(1)}%`
          : `${fidPct}%`;

      const slotRowsHtml = ((fid.slot_audits || []))
        .map((s) => {
          const badgeHtml = s.in_rng_support
            ? `<span class="status-pill-sm ok">${isEs ? "EN SOPORTE RNG" : "IN RNG SUPPORT"}</span>`
            : `<span class="status-pill-sm warn">${escapeHtml(s.discrepancy_tag || "[GAP]")}</span>`;
          const sideTag = s.trainer_id === "trainer_1" ? "T1" : "T2";
          return `<tr>
            <td><strong>${sideTag}</strong> ${escapeHtml(s.species)}</td>
            <td class="num">${Number(s.sim_hp_mean_pct).toFixed(1)}%</td>
            <td class="num">[${Number(s.sim_hp_min_pct).toFixed(1)}%, ${Number(s.sim_hp_max_pct).toFixed(1)}%]</td>
            <td class="num"><strong>${Number(s.obs_hp_pct).toFixed(1)}%</strong></td>
            <td class="num">${Number(s.pit_quantile).toFixed(2)}</td>
            <td>${badgeHtml}</td>
          </tr>`;
        })
        .join("");

      const tagsHtml = tTags
        .map(
          (tg) => `<li class="advice-item ${tg.severity === "critical" ? "bad" : tg.severity === "warning" ? "warn" : "info"}">
            <div class="advice-tag">${escapeHtml(tg.tag)}</div>
            <div class="advice-text">${escapeHtml(isEs ? tg.summary_es : tg.summary_en)}</div>
          </li>`
        )
        .join("");

      const hab = (teleSummary && teleSummary.habit_profile) || null;
      const habHtml = hab
        ? `<div class="kpi-strip" style="margin-top:6px">
            <div class="kpi-card">
              <div class="kpi-name">${isEs ? "Disciplina IEDS" : "IEDS Discipline"}</div>
              <div class="kpi-value">${Number(hab.ieds_discipline_pct).toFixed(0)}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-name">${isEs ? "Soporte Nash" : "Nash Alignment"}</div>
              <div class="kpi-value">${Number(hab.nash_support_hit_rate_pct).toFixed(0)}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-name">${isEs ? "Tasa Protect" : "Protect Rate"}</div>
              <div class="kpi-value">${Number(hab.protect_rate_pct).toFixed(0)}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-name">${isEs ? "Tasa Rotación" : "Switch Rate"}</div>
              <div class="kpi-value">${Number(hab.switch_rate_pct).toFixed(0)}%</div>
            </div>
          </div>`
        : "";

      const decDelta = Number(ls.decision_skill_delta || 0);
      const oppGift = Number(ls.opponent_suboptimality_gain || 0);
      const rngExp = Number(ls.rng_downside_exposure || 0);

      tabHtml = `
        <div class="subhead">${
          isEs
            ? `Fidelidad Tensor Core vs. Realidad — Turno ${data.turn}`
            : `Tensor Core Reality Fidelity Score — Turn ${data.turn}`
        }</div>
        <div class="kpi-strip">
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Fidelidad Turno" : "Turn Fidelity"}</div>
            <div class="kpi-value">${fidPct}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Cobertura 16-Rolls" : "16-Roll Support"}</div>
            <div class="kpi-value">${covPct}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Calibración KO" : "KO Calibration"}</div>
            <div class="kpi-value">${koCalPct}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Media Partida" : "Match Mean"}</div>
            <div class="kpi-value">${matchFidPct}</div>
          </div>
        </div>
        ${
          slotRowsHtml
            ? `<table class="data-table" style="margin-top:6px">
                <thead>
                  <tr>
                    <th>Pokémon</th>
                    <th class="num">${isEs ? "HP Sim Media" : "Sim Mean HP"}</th>
                    <th class="num">${isEs ? "Rango RNG [Min, Max]" : "RNG Support [Min, Max]"}</th>
                    <th class="num">${isEs ? "HP Real" : "Real HP"}</th>
                    <th class="num">PIT q</th>
                    <th>${isEs ? "Estado" : "Audit"}</th>
                  </tr>
                </thead>
                <tbody>${slotRowsHtml}</tbody>
              </table>`
            : ""
        }
        <div class="subhead" style="margin-top:8px">${
          isEs ? "Descomposición: Decisión vs. Regalo Rival vs. Varianza RNG" : "Skill vs. Opponent Gift vs. RNG Variance Split"
        }</div>
        <div class="kpi-strip">
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Costo Decisión" : "Decision Delta"}</div>
            <div class="kpi-value">${decDelta >= 0 ? "+" : ""}${decDelta.toFixed(2)}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Error Rival" : "Opponent Gift"}</div>
            <div class="kpi-value">${oppGift >= 0 ? "+" : ""}${oppGift.toFixed(2)}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Brecha CVaR_0.10" : "CVaR_0.10 Exposure"}</div>
            <div class="kpi-value">${rngExp.toFixed(2)}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-name">${isEs ? "Piso CVaR_0.10" : "CVaR_0.10 Floor"}</div>
            <div class="kpi-value">${fmtScore(act.cvar10)}</div>
          </div>
        </div>
        ${habHtml}
        ${
          tagsHtml
            ? `<div class="subhead" style="margin-top:8px">${
                isEs ? "Etiquetas de Telemetría del Turno" : "Turn Telemetry Tags"
              }</div><ul class="advice-list single-col">${tagsHtml}</ul>`
            : ""
        }
        <div class="subhead" style="margin-top:10px;display:flex;justify-content:space-between;align-items:center;gap:8px">
          <span>${isEs ? "Comentario Game-Theory LLM Local" : "Local LLM Game-Theoretic Commentary"}</span>
          <button class="btn btn-ghost btn-xs" id="btn-generate-llm-comments" type="button">
            ${isEs ? "Generar Comentarios LLM Local" : "Generate Local LLM Comments"}
          </button>
        </div>
        <div class="muted-xs" id="llm-comment-status" style="margin-top:4px">${
          state.llmMeta
            ? escapeHtml(
                isEs
                  ? `Fuente: ${state.llmMeta.source_label} · Modelo: ${state.llmMeta.model}`
                  : `Source: ${state.llmMeta.source_label} · Model: ${state.llmMeta.model}`
              )
            : escapeHtml(
                isEs
                  ? "Ejecución bajo demanda al liberar VRAM (Ollama 127.0.0.1:11434 o respaldo determinista)."
                  : "On-demand after GPU solve frees VRAM (Ollama 127.0.0.1:11434 or deterministic fallback)."
              )
        }</div>
        ${
          state.llmCommentsByTurn[data.turn]
            ? `<div class="advice-item info" style="margin-top:6px"><div class="advice-tag">[LOCAL_LLM]</div><div class="advice-text">${escapeHtml(
                state.llmCommentsByTurn[data.turn]
              )}</div></div>`
            : ""
        }
      `;
    } else {
      const valLabel = getTermInfo("nash_value", "Turn Advantage", false).label;
      const oppHumLbl = isSci ? "QRE" : (isEs ? "Hum." : "Hum.");
      const oppTopRows = (data.opp_top_actions || [])
        .slice(0, 4)
        .map(
          (o, idx) => `<div class="opp-top-row ${o.is_played ? "is-played" : ""}">
            <span><strong>#${idx + 1}</strong> ${escapeHtml(o.desc)}${o.is_played ? ` <span class="muted-xs">(${isEs ? "jugada" : "played"})</span>` : ""}</span>
            <span class="top3-meta">${o.nash_pct.toFixed(0)}% · ${oppHumLbl} ${getLiveT2QrePct(o).toFixed(0)}%</span>
          </div>`
        )
        .join("");

      tabHtml = `
        <div class="subhead">${escapeHtml(valLabel)} — ${isEs ? "Evolución de la partida (click en un punto para saltar)" : "Match progression (click any dot to jump)"}</div>
        <div class="graph-svg-box">${buildEvalChartSvg()}</div>
        <div class="subhead">${isEs ? `Respuestas principales del rival (Turno ${data.turn})` : `Top opponent responses (Turn ${data.turn})`}</div>
        <div class="opp-top-strip">${oppTopRows || `<span class="muted-xs">—</span>`}</div>
      `;
    }

    const body = $("coach-panel-body");
    body.innerHTML = tabHtml;
    body.scrollTop = 0;
    const regenTurnBtn = $("btn-regen-turn-llm");
    if (regenTurnBtn) {
      regenTurnBtn.onclick = () => regenerateSingleTurnLlmComment(data.turn);
    }
    const llmBtn = $("btn-generate-llm-comments");
    if (llmBtn) {
      llmBtn.onclick = () => runAutoOrManualMatchLlmComments({ auto: false });
    }
    body.querySelectorAll("circle[data-chart-turn]").forEach((el) => {
      el.addEventListener("click", () => selectTurn(parseInt(el.dataset.chartTurn, 10), true, false));
    });
    body.querySelectorAll("[data-jump-coach-tab]").forEach((el) => {
      el.addEventListener("click", () => setCoachTab(el.dataset.jumpCoachTab));
    });
    body.querySelectorAll("[data-hud-bridge]").forEach((el) => {
      el.addEventListener("click", () => {
        if (el.dataset.hudBridge === "prep") openPrepToolsView("speed_tiers");
        else if (el.dataset.hudBridge === "lead-lab") openLeadLabView();
      });
    });
    bindQreBetaControl(body, (evOpts) => {
      if (evOpts && evOpts.fromDrag && state.activeCoachTab === "matrix") {
        // Update human QRE bars in-place during drag so the range slider DOM node is never destroyed mid-drag
        const liveQ = getTurnLiveQre(data);
        body.querySelectorAll("tr[data-qre-row-idx]").forEach((trEl) => {
          const rIdx = parseInt(trEl.dataset.qreRowIdx, 10);
          const pct =
            liveQ && Number.isFinite(rIdx) && rIdx >= 0 && rIdx < liveQ.p.length
              ? liveQ.p[rIdx] * 100.0
              : 0.0;
          const barEl = trEl.querySelector(".prob-mini-fill.human");
          const txtEl = trEl.querySelector(".qre-live-pct-txt");
          if (barEl) barEl.style.width = `${Math.min(100, pct).toFixed(0)}%`;
          if (txtEl) txtEl.textContent = `${pct.toFixed(1)}%`;
        });
      } else {
        renderTurnPanel(data);
      }
      if (state.leadLab.result) renderLeadLabPodium(state.leadLab.result, { preserveBetaBar: true });
    });
    syncCoachPanelHeight();
  }

  async function selectTurn(turnNum, syncShowdown, forceRecompute) {
    const rep = state.app && state.app.replay;
    if (!rep) return;
    const clamped = Math.max(1, Math.min(rep.num_turns, turnNum));
    state.currentTurn = clamped;
    $("current-turn-label").textContent = `${state.lang === "es" ? "Turno" : "Turn"} ${clamped} / ${rep.num_turns}`;
    if (syncShowdown) {
      $("autopause-toast").style.display = "none";
      postToShowdown({ type: "SEEK_TURN", turn: clamped });
    }
    renderTimeline();

    if (!forceRecompute && state.turnResults[clamped]) {
      renderTurnPanel(state.turnResults[clamped]);
      return;
    }

    const numMc = parseInt($("setup-k-select").value || "128", 10);
    const twoPly = $("chk-two-ply") && $("chk-two-ply").checked ? 1 : 0;
    const forceFlag = forceRecompute ? "&force=1" : "";
    $("coach-panel-title").textContent = `${state.lang === "es" ? "Calculando Turno" : "Computing Turn"} ${clamped}...`;
    const res = await fetch(`/api/analyze/turn?turn=${clamped}&num_mc=${numMc}&two_ply=${twoPly}${forceFlag}`);
    const data = await res.json();
    if (!data.error) {
      state.turnResults[clamped] = data;
      if (state.currentTurn === clamped) {
        renderTurnPanel(data);
      }
      renderTimeline();
    }
  }

  // -------------------------------------------------------------------------
  // Event Listeners & Keyboard Shortcuts
  // -------------------------------------------------------------------------
  window.addEventListener("message", (ev) => {
    const msg = ev.data || {};
    if (msg.type === "IFRAME_HEIGHT" && typeof msg.height === "number") {
      const frame = $("showdown-iframe");
      const wrap = frame && frame.parentElement;
      const clampedH = Math.max(372, Math.min(680, Math.ceil(msg.height)));
      if (frame) frame.style.height = `${clampedH}px`;
      if (wrap) wrap.style.minHeight = `${clampedH}px`;
      requestAnimationFrame(syncCoachPanelHeight);
      return;
    }
    if (msg.type === "PLAYER_READY") {
      if (typeof msg.paused === "boolean") {
        state.playerPaused = msg.paused;
        updatePlayPauseButton();
      }
      const spSel = $("player-speed-select");
      if (spSel && spSel.value) {
        postToShowdown({ type: "SET_SPEED", speed: spSel.value });
      }
      return;
    }
    if (msg.type === "PLAYER_STATE" && typeof msg.paused === "boolean") {
      state.playerPaused = msg.paused;
      updatePlayPauseButton();
      return;
    }
    if (msg.type === "TURN_CHANGED" && typeof msg.turn === "number" && msg.turn >= 1) {
      if (typeof msg.paused === "boolean") {
        state.playerPaused = msg.paused;
        updatePlayPauseButton();
      }
      if (msg.turn !== state.currentTurn) {
        selectTurn(msg.turn, false, false);
        const tr = state.turnResults[msg.turn];
        if (
          $("chk-autopause-mistakes").checked &&
          tr &&
          !state.autoPausedTurns[msg.turn] &&
          ["inaccuracy", "weak_dominated", "strict_dominated"].includes(tr.verdict_key)
        ) {
          state.autoPausedTurns[msg.turn] = true;
          postToShowdown({ type: "PAUSE" });
          const com = getActiveCommentary(tr) || {};
          $("autopause-toast-text").textContent =
            state.lang === "es"
              ? `Auto-pausa en Turno ${msg.turn} [${com.symbol} ${com.badge}]: revisa la jugada recomendada antes de continuar.`
              : `Auto-paused on Turn ${msg.turn} [${com.symbol} ${com.badge}]: review the recommended line before continuing.`;
          $("autopause-toast").style.display = "flex";
        }
      }
    }
  });

  window.addEventListener("keydown", (ev) => {
    if (state.activeStep !== "review") return;
    const tag = (ev.target && ev.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      selectTurn(state.currentTurn - 1, true, false);
    } else if (ev.key === "ArrowRight") {
      ev.preventDefault();
      selectTurn(state.currentTurn + 1, true, false);
    } else if (ev.key === " ") {
      ev.preventDefault();
      $("autopause-toast").style.display = "none";
      postToShowdown({ type: "TOGGLE_PLAY" });
    }
  });

  ["setup", "pipeline", "review"].forEach((s) => {
    $(`nav-step-${s}`).onclick = () => {
      if (!$(`nav-step-${s}`).disabled) setStep(s);
    };
  });

  COACH_TABS.forEach((t) => {
    const btn = $(`tab-btn-${t}`);
    if (btn) btn.onclick = () => setCoachTab(t);
  });

  if (typeof ResizeObserver !== "undefined" && $("review-player-panel")) {
    const ro = new ResizeObserver(() => syncCoachPanelHeight());
    ro.observe($("review-player-panel"));
  }
  window.addEventListener("resize", syncCoachPanelHeight);

  $("btn-lang-es").onclick = () => {
    state.lang = "es";
    localStorage.setItem("porygon_lang", "es");
    applyAllTranslations();
  };
  $("btn-lang-en").onclick = () => {
    state.lang = "en";
    localStorage.setItem("porygon_lang", "en");
    applyAllTranslations();
  };
  $("btn-style-vgc").onclick = () => {
    state.style = "vgc";
    localStorage.setItem("porygon_style", "vgc");
    applyAllTranslations();
  };
  $("btn-style-sci").onclick = () => {
    state.style = "scientific";
    localStorage.setItem("porygon_style", "scientific");
    applyAllTranslations();
  };

  // Chrome-duplicate-safe filename comparator: `match.html` (0) < `match (1).html` (1) < `match (2).html` (2)
  function compareReplayFilenames(nameA, nameB) {
    const splitDup = (fn) => {
      const s = String(fn || "").replace(/\.(html?|log|txt)$/i, "");
      const m = s.match(/^(.*?)\s*\((\d+)\)$/);
      return m ? { base: m[1].trim().toLowerCase(), num: parseInt(m[2], 10) } : { base: s.trim().toLowerCase(), num: 0 };
    };
    const a = splitDup(nameA);
    const b = splitDup(nameB);
    const cmp = a.base.localeCompare(b.base, undefined, { numeric: true });
    return cmp !== 0 ? cmp : a.num - b.num;
  }

  // Drag & Drop + File Input (Native 1-game Bo1 CTS vs. 1–3 game Bo3 OTS)
  async function readUploadedFiles(fileList, appendMode) {
    const arr = Array.from(fileList || []);
    arr.sort((a, b) => compareReplayFilenames(a.name, b.name));
    const newItems = [];
    for (const f of arr) {
      newItems.push({ filename: f.name, raw_input: await f.text() });
    }
    if (!newItems.length) return;

    // Native Bo1 CTS strictly loads 1 replay via `/api/bo1/preview` (never appends into a Bo3 queue!)
    if (state.coachMatchMode === "bo1_cts" && !appendMode && newItems.length === 1) {
      await handleBo1ReplayInput(newItems[0].raw_input, newItems[0].filename, false, null);
      return;
    }

    let combined = appendMode && state.rawReplayText !== "__SAMPLE__" ? [...state.bo3Replays] : [];
    const seenTexts = new Set(combined.map((it) => (it.raw_input || "").trim()));
    for (const it of newItems) {
      const clean = (it.raw_input || "").trim();
      if (!clean || seenTexts.has(clean)) continue;
      if (combined.length >= 3) break;
      seenTexts.add(clean);
      combined.push(it);
    }
    if (combined.length) {
      if (combined.length > 1) setCoachMatchMode("bo3_ots", true);
      const pov = appendMode && $("setup-pov-select") ? $("setup-pov-select").value || null : null;
      await handleBo3ReplayFiles(combined, false, pov);
    }
  }

  const dz = $("replay-dropzone");
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", async (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
      await readUploadedFiles(e.dataTransfer.files, false);
    }
  });

  $("replay-file-input").onchange = async (e) => {
    if (e.target.files && e.target.files.length) {
      await readUploadedFiles(e.target.files, false);
      e.target.value = "";
    }
  };

  if ($("replay-add-file-input")) {
    $("replay-add-file-input").onchange = async (e) => {
      if (e.target.files && e.target.files.length) {
        await readUploadedFiles(e.target.files, true);
        e.target.value = "";
      }
    };
  }

  $("btn-change-replay").onclick = () => {
    $("replay-dropzone").style.display = "block";
  };

  $("btn-toggle-raw-replay").onclick = () => {
    const box = $("raw-replay-box");
    box.style.display = box.style.display === "none" ? "block" : "none";
  };

  $("btn-parse-raw-replay").onclick = async () => {
    const rawText = ($("raw-replay-textarea") && $("raw-replay-textarea").value) || "";
    if (!rawText.trim()) return;
    if (state.coachMatchMode === "bo1_cts") {
      $("raw-replay-textarea").value = "";
      await handleBo1ReplayInput(rawText, "Bo1 Paste", false, null);
      return;
    }
    const trimmed = rawText.trim();
    if (state.bo3Replays.length > 0 && state.bo3Replays.length < 3 && state.rawReplayText !== "__SAMPLE__") {
      const exists = state.bo3Replays.some((it) => (it.raw_input || "").trim() === trimmed);
      if (!exists) {
        const nextIdx = state.bo3Replays.length + 1;
        const combined = [...state.bo3Replays, { filename: `Game ${nextIdx}`, raw_input: rawText }];
        const pov = ($("setup-pov-select") && $("setup-pov-select").value) || null;
        $("raw-replay-textarea").value = "";
        await handleBo3ReplayFiles(combined, false, pov);
        return;
      }
    }
    $("raw-replay-textarea").value = "";
    await handleReplayInput(rawText, false, null);
  };

  $("btn-load-sample").onclick = () => {
    if (state.coachMatchMode === "bo1_cts") {
      handleBo1ReplayInput("", "Sample", true, "treces_gc");
    } else {
      handleBo3ReplayFiles([], true, "treces_gc");
    }
  };

  $("setup-pov-select").onchange = (e) => {
    if (state.coachMatchMode === "bo1_cts") {
      const rawTxt = (state.bo1Replay && state.bo1Replay.raw_input) || state.rawReplayText;
      const isSmp = state.rawReplayText === "__SAMPLE__" && !(state.bo1Replay && state.bo1Replay.raw_input);
      handleBo1ReplayInput(isSmp ? "" : rawTxt, (state.bo1Replay && state.bo1Replay.filename) || "Bo1 Replay", isSmp, e.target.value);
    } else if (state.bo3Replays.length) {
      handleBo3ReplayFiles(state.bo3Replays, false, e.target.value);
    } else {
      handleReplayInput(
        state.rawReplayText === "__SAMPLE__" ? "" : state.rawReplayText,
        state.rawReplayText === "__SAMPLE__",
        e.target.value
      );
    }
  };

  // 2-Flow Mode Switcher (Bo1 Closed Sheet vs Bo3 Open Sheet) & Opponent CTS Builder
  if ($("btn-setup-mode-bo1")) {
    $("btn-setup-mode-bo1").onclick = () => setCoachMatchMode("bo1_cts", false);
  }
  if ($("btn-setup-mode-bo3")) {
    $("btn-setup-mode-bo3").onclick = () => setCoachMatchMode("bo3_ots", false);
  }
  if ($("btn-t2-cts-visual-toggle")) {
    $("btn-t2-cts-visual-toggle").onclick = async () => {
      await ensureCatalogOptionsLoaded(false);
      state.t2CtsVisualEdit = !state.t2CtsVisualEdit;
      renderClampedSpPanel();
    };
  }
  if ($("btn-t2-reclamp-cts")) {
    $("btn-t2-reclamp-cts").onclick = async () => {
      if (!state.t2Inference || !state.t2Inference.pokemon) return;
      if (state.coachMatchMode === "bo1_cts") {
        await runBo1OpponentCtsInfer(buildCtsSheetPayload(), null);
      } else {
        await runBo3OpponentInference(buildCurrentT2InferredPaste());
      }
    };
  }
  if ($("btn-t2-cts-clear")) {
    $("btn-t2-cts-clear").onclick = () => {
      state.t2Inference = null;
      state.t2UserSpreads = {};
      state.t2CtsDirty = false;
      state.selectedRosterId.t2 = null;
      state.t2Validation = null;
      if ($("t2-paste-input")) $("t2-paste-input").value = "";
      renderClampedSpPanel();
      renderSavedTeamsList("t2");
      renderOtsMonGrid("t2-ots-mon-grid", "t2-sp-status", null);
      updateLaunchReadiness();
    };
  }
  if ($("btn-t2-cts-add-mon")) {
    $("btn-t2-cts-add-mon").onclick = async () => {
      if (!state.t2Inference || !state.t2Inference.pokemon) return;
      if (state.t2Inference.pokemon.length >= 6) return;
      const inp = $("t2-cts-add-species");
      const rawName = (inp && inp.value.trim()) || "";
      if (!rawName) return;
      const isEs = state.lang === "es";
      const cat = await ensureCatalogOptionsLoaded(false);
      const spEntry =
        (cat &&
          cat.species &&
          cat.species.find((s) => !s.is_mega_forme && s.name.toLowerCase() === rawName.toLowerCase())) ||
        null;
      if (!spEntry) {
        $("setup-status-msg").textContent = isEs
          ? `Especie "${rawName}" no es legal como forma base en la regulación activa (elige una sugerencia del catálogo DuckDB).`
          : `Species "${rawName}" is not a legal base species in the active regulation (select from DuckDB suggestions).`;
        return;
      }
      const canonName = spEntry.name;
      if (state.t2Inference.pokemon.some((m) => m.base_species.toLowerCase() === canonName.toLowerCase())) {
        if (inp) inp.value = "";
        return;
      }
      const bs = spEntry.base_stats || { hp: 80, atk: 85, def: 80, spa: 85, spd: 80, spe: 85 };
      const isSpecial = Number(bs.spa || 80) > Number(bs.atk || 80);
      const defSpread = isSpecial
        ? { hp: 1, atk: 0, def: 0, spa: 32, spd: 1, spe: 32 }
        : { hp: 1, atk: 32, def: 0, spa: 0, spd: 1, spe: 32 };
      const openBounds = {};
      STAT_KEYS.forEach((k) => {
        openBounds[k] = { min_sp: 0, max_sp: 32, locked: false, status: "unobserved", evidence: [] };
      });
      // Hydrate legal moves from DuckDB learnset instead of bare ["Protect"]
      const spKey = canonName.toLowerCase().replace(/[^a-z0-9]/g, "");
      const learnset = (cat && cat.learnsets && cat.learnsets[spKey]) || [];
      const preferredOrder = ["Protect", "Fake Out", "Tailwind", "Trick Room", "Helping Hand", "Icy Wind", "Spore", "Follow Me", "Rage Powder"];
      const pickedMoves = [];
      preferredOrder.forEach((pm) => {
        if (pickedMoves.length < 4 && learnset.includes(pm)) pickedMoves.push(pm);
      });
      learnset.forEach((lm) => {
        if (pickedMoves.length < 4 && !pickedMoves.includes(lm)) pickedMoves.push(lm);
      });
      if (!pickedMoves.length) pickedMoves.push("Protect");
      const mvTypeLookup = {};
      ((cat && cat.moves) || []).forEach((mv) => { mvTypeLookup[mv.name.toLowerCase()] = mv.type; });

      state.t2Inference.pokemon.push({
        base_species: canonName,
        item: spEntry.required_item || "",
        item_source: "user",
        ability: (spEntry.abilities && spEntry.abilities[0]) || "",
        ability_source: "user",
        nature: isSpecial ? "Timid" : "Jolly",
        moves: pickedMoves,
        move_details: pickedMoves.map((mv) => ({
          name: mv,
          type: mvTypeLookup[mv.toLowerCase()] || "Normal",
          source: "user",
          revealed: false,
        })),
        base_stats: bs,
        bounds: openBounds,
        default_spread: defSpread,
        active_spread: Object.assign({}, defSpread),
        sprite_url: spEntry.sprite_url || null,
        item_sprite_url: null,
        revealed_clues: { brought: false, item_revealed: false, ability_revealed: false, revealed_moves: [] },
        _manualAdded: true,
        _itemUserEdited: true,
        _abilityUserEdited: true,
      });
      state.t2UserSpreads[canonName] = Object.assign({}, defSpread);
      state.t2CtsDirty = true;
      state.t2CtsVisualEdit = true;
      if (inp) inp.value = "";
      renderClampedSpPanel();
      updateLaunchReadiness();
    };
  }

  // Ephemeral Clamped 66-SP Workbench Actions (Sliders Toggle, Visual Edit, Auto-Fill & Save to DuckDB)
  if ($("btn-t2-toggle-sliders")) {
    $("btn-t2-toggle-sliders").onclick = () => {
      state.t2AllSlidersExpanded = !state.t2AllSlidersExpanded;
      state.t2ExpandedSliders = {};
      if (state.t2AllSlidersExpanded && state.t2Inference && state.t2Inference.pokemon) {
        state.t2Inference.pokemon.forEach((m) => {
          state.t2ExpandedSliders[m.base_species] = true;
        });
      }
      renderClampedSpPanel();
    };
  }

  if ($("btn-t2-edit-inferred")) {
    $("btn-t2-edit-inferred").onclick = () => {
      const dr = $("t2-paste-drawer");
      if (!dr) return;
      const opening = dr.style.display === "none";
      if (opening && state.t2Inference && state.t2Inference.pokemon) {
        $("t2-paste-input").value = buildCurrentT2InferredPaste();
      }
      dr.style.display = opening ? "block" : "none";
      if (opening && $("t2-paste-input")) $("t2-paste-input").focus();
    };
  }

  if ($("btn-t2-autofill-all")) {
    $("btn-t2-autofill-all").onclick = () => {
      if (!state.t2Inference || !state.t2Inference.pokemon) return;
      state.t2Inference.pokemon.forEach((m) => {
        state.t2UserSpreads[m.base_species] = Object.assign({}, m.default_spread);
      });
      renderClampedSpPanel();
    };
  }

  if ($("btn-t2-save-ephemeral")) {
    $("btn-t2-save-ephemeral").onclick = async () => {
      if (!state.t2Inference || !state.t2Inference.pokemon) return;
      const isEs = state.lang === "es";
      const oppName = state.t2Inference.trainer_2_name || "Opponent";
      const defaultTitle = `${oppName} — Solved 66-SP`;
      const displayName = window.prompt(
        isEs
          ? "Nombre para guardar esta hoja 66-SP en tu biblioteca DuckDB:"
          : "Display name to save this 66-SP opponent sheet to your DuckDB library:",
        defaultTitle
      );
      if (!displayName || !displayName.trim()) return;

      const pasteText = buildCurrentT2InferredPaste();
      const rosterId = `rival_${normalizeTeamFolderSlug(oppName) || "opp"}_${Date.now().toString(36)}`;
      const res = await fetch("/api/rosters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          roster_id: rosterId,
          display_name: displayName.trim(),
          trainer_hint: oppName,
          paste_text: pasteText,
          team_scope: "rival",
          source_type: "showdown_ladder",
          regulation: state.activeRegulation === "reg_mc" ? "Reg M-C" : "Reg M-D",
        }),
      });
      const d = await res.json();
      if (d.rosters && state.app) {
        state.app.rosters = d.rosters;
        renderSavedTeamsList("t1");
        renderSavedTeamsList("t2");
        $("setup-status-msg").textContent = isEs
          ? `Guardado "${displayName.trim()}" en tu biblioteca DuckDB.`
          : `Saved "${displayName.trim()}" to your DuckDB library.`;
      }
    };
  }

  // Side-by-side OTS Search, 66-SP Solver, Clear, and Inline Paste controls
  async function autoInferSideFromReplay(side) {
    if (side === "t2") {
      return runBo3OpponentInference();
    }
    const isEs = state.lang === "es";
    if (!state.rawReplayText) {
      $("setup-status-msg").textContent = isEs
        ? "Primero carga un replay para resolver el 66-SP."
        : "Load a replay first before running the 66-SP solver.";
      return;
    }
    const btn = $(`btn-${side}-infer`);
    const prevTxt = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = isEs ? "Resolviendo..." : "Solving...";
    }
    try {
      const pov = $("setup-pov-select") ? $("setup-pov-select").value || null : null;
      const rawNicks = ($("setup-my-nicknames") && $("setup-my-nicknames").value.trim()) || "";
      const res = await fetch("/api/rosters/infer-from-replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_input: state.rawReplayText === "__SAMPLE__" ? "" : state.rawReplayText,
          use_sample: state.rawReplayText === "__SAMPLE__",
          pov_trainer: pov,
          my_nicknames: state.rawReplayText === "__SAMPLE__" ? "treces_gc" : rawNicks,
          side: side,
        }),
      });
      const d = await res.json();
      if (!d.ok) {
        $("setup-status-msg").textContent = `Error: ${d.error || "Solver failed"}`;
        return;
      }
      state.selectedRosterId[side] = null;
      $(`${side}-paste-input`).value = d.paste_text || "";
      if (side === "t1") state.t1Validation = d.validation;
      else state.t2Validation = d.validation;
      renderSavedTeamsList(side);
      renderOtsMonGrid(`${side}-ots-mon-grid`, `${side}-sp-status`, d.validation);
      $("setup-status-msg").textContent = isEs
        ? `66-SP resuelto para ${d.trainer_name} (${d.inferred_count} Pokémon desde OTS + telemetría del replay).`
        : `Solved 66-SP for ${d.trainer_name} (${d.inferred_count} Pokémon from OTS + replay telemetry).`;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevTxt || (isEs ? "Resolver 66-SP" : "Solve 66-SP");
      }
    }
  }

  ["t1", "t2"].forEach((side) => {
    $(`${side}-search-input`).addEventListener("input", (e) => {
      state.searchQuery[side] = e.target.value || "";
      renderSavedTeamsList(side);
    });

    if ($(`btn-${side}-infer`)) {
      $(`btn-${side}-infer`).onclick = () => autoInferSideFromReplay(side);
    }

    $(`btn-${side}-clear`).onclick = () => {
      clearSideSelection(side);
    };

    $(`btn-${side}-toggle-paste`).onclick = () => {
      const dr = $(`${side}-paste-drawer`);
      dr.style.display = dr.style.display === "none" ? "block" : "none";
    };

    $(`btn-${side}-validate`).onclick = async () => {
      const pasteVal = $(`${side}-paste-input`).value;
      const saveChk = $(`${side}-save-db-check`);
      const saveNameEl = $(`${side}-save-name`);
      if (saveChk && saveChk.checked && pasteVal && pasteVal.trim()) {
        const dName = (saveNameEl && saveNameEl.value.trim()) || (side === "t1" ? "My 66-SP Team" : "Rival Sheet");
        const rid = `${side === "t1" ? "own" : "rival"}_${normalizeTeamFolderSlug(dName) || "team"}_${Date.now().toString(36)}`;
        const saveRes = await fetch("/api/rosters", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            roster_id: rid,
            display_name: dName,
            paste_text: pasteVal,
            team_scope: side === "t1" ? "own" : "rival",
            regulation: state.activeRegulation === "reg_mc" ? "Reg M-C" : "Reg M-D",
          }),
        });
        const sd = await saveRes.json();
        if (sd && sd.rosters && state.app) {
          state.app.rosters = sd.rosters;
          state.selectedRosterId[side] = rid;
          saveChk.checked = false;
          populatePrepRosterSelect();
          populateLeadLabRosterSelects();
        }
      } else {
        state.selectedRosterId[side] = null;
      }
      renderSavedTeamsList(side);
      await validateAndRenderSide(side, pasteVal);
    };

    $(`${side}-paste-input`).addEventListener("input", () => {
      state.selectedRosterId[side] = null;
      renderSavedTeamsList(side);
      if (side === "t1") updateLaunchReadiness();
    });
  });

  $("btn-launch-analysis").onclick = () => launchPipelineAnalysis();
  $("btn-cancel-stream").onclick = () => cancelActiveStream();
  $("btn-resume-stream").onclick = () => {
    const nextT = getNextUncomputedTurn();
    openPipelineStream(nextT || 1);
  };
  $("btn-restart-stream").onclick = () => openPipelineStream(1);

  $("btn-start-synced-replay").onclick = () => {
    setStep("review");
    selectTurn(1, true, false);
    setTimeout(() => postToShowdown({ type: "PLAY", turn: 1 }), 350);
  };

  $("btn-resume-replay").onclick = () => {
    $("autopause-toast").style.display = "none";
    postToShowdown({ type: "PLAY" });
  };

  $("btn-jump-turning-point").onclick = () => {
    if (state.matchSummary && state.matchSummary.turning_point_turn) {
      setStep("review");
      selectTurn(state.matchSummary.turning_point_turn, true, false);
    }
  };

  $("btn-back-to-log").onclick = () => setStep("pipeline");
  $("btn-prev-turn").onclick = () => selectTurn(state.currentTurn - 1, true, false);
  $("btn-next-turn").onclick = () => selectTurn(state.currentTurn + 1, true, false);
  $("btn-play-pause").onclick = () => {
    $("autopause-toast").style.display = "none";
    postToShowdown({ type: "TOGGLE_PLAY" });
  };
  $("btn-flip-pov").onclick = () => postToShowdown({ type: "SWITCH_VIEWPOINT" });
  if ($("player-speed-select")) {
    $("player-speed-select").onchange = (e) => {
      postToShowdown({ type: "SET_SPEED", speed: e.target.value });
    };
  }
  $("btn-recompute-turn").onclick = () => selectTurn(state.currentTurn, false, true);

  $("btn-export-telemetry").onclick = async () => {
    const tf =
      ($("telemetry-team-select") && $("telemetry-team-select").value) ||
      normalizeTeamFolderSlug(state.selectedRosterId.t1 || state.activeTeamRosterId || "default_team");
    const res = await fetch("/api/telemetry/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        team_folder: tf,
        turn_results: state.turnResults,
        lang: state.lang,
        style: state.style,
      }),
    });
    const d = await res.json();
    if (d.ok) {
      if (state.app && Array.isArray(state.app.telemetry_teams) && !state.app.telemetry_teams.includes(tf)) {
        state.app.telemetry_teams.push(tf);
      }
      $("stream-status").textContent =
        state.lang === "es"
          ? `CSV guardado (${d.turns_written}t)`
          : `CSV saved (${d.turns_written}t)`;
    } else if (d.error) {
      $("stream-status").textContent = `CSV Error: ${d.error}`;
    }
  };

  // Session / Bo3 Tournament Analytics Dashboard Modal
  function buildSessionAccuracySvg(matches) {
    const pts = (matches || [])
      .slice()
      .reverse()
      .filter((m) => m.accuracy_pct != null);
    if (!pts.length) {
      return `<div class="muted-xs" style="padding:12px 0">${
        state.lang === "es"
          ? "Exporta partidas analizadas a CSV para ver la curva de precisión."
          : "Export analyzed matches to CSV to populate the accuracy trend."
      }</div>`;
    }
    const w = 520, h = 92, padX = 18, padY = 14;
    let inner = `<line x1="${padX}" y1="${h / 2}" x2="${w - padX}" y2="${h / 2}" stroke="#253249" stroke-dasharray="4 4" stroke-width="1"/>`;
    const coords = pts.map((m, i) => {
      const x = pts.length === 1 ? w / 2 : padX + (i / (pts.length - 1)) * (w - 2 * padX);
      const y = h - padY - (Math.max(0, Math.min(100, m.accuracy_pct)) / 100.0) * (h - 2 * padY);
      return { x, y, m };
    });
    if (coords.length >= 2) {
      const d = coords.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
      inner += `<path d="${d}" fill="none" stroke="#3b82f6" stroke-width="2"/>`;
    }
    coords.forEach((p) => {
      const c = p.m.is_win ? "#4ade80" : "#f87171";
      inner += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="${c}" stroke="#0b101b" stroke-width="1.5"><title>${escapeHtml(p.m.trainer_2)}: ${p.m.accuracy_pct}% (${p.m.is_win ? "W" : "L"})</title></circle>`;
    });
    return `<svg class="eval-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${inner}</svg>`;
  }

  function renderAnalyticsGuideSteps() {
    const box = $("analytics-guide-steps");
    if (!box) return;
    const isEs = state.lang === "es";
    const steps = isEs
      ? [
          {
            n: 1,
            t: "Crea o elige una carpeta de equipo",
            d: "Escribe un nombre arriba (ej. rain_archaludon_v1) y pulsa '+ Crear'. Coach Porygon crea automáticamente data/telemetry/<equipo>/battles_telemetry.csv por ti.",
          },
          {
            n: 2,
            t: "Audita tus partidas en Replay Coach",
            d: "Abre Replay Coach, carga 1 a 3 replays (o la partida de ejemplo) y ejecuta el Tensor Core para calcular Nash Regret, insignias (!! / ! / ?! / ? / ??) y eventos RNG.",
          },
          {
            n: 3,
            t: "Pulsa 'Sincronizar CSV' en el Paso 3",
            d: "En la barra superior del Paso 3 elige tu carpeta de equipo y haz click en 'Sincronizar CSV'. Cada partida se deduplica por match_id y actualiza tus gráficas al instante.",
          },
        ]
      : [
          {
            n: 1,
            t: "Create or pick a team folder",
            d: "Type a team folder name above (e.g. rain_archaludon_v1) and click '+ Create'. Coach Porygon initializes data/telemetry/<team>/battles_telemetry.csv automatically.",
          },
          {
            n: 2,
            t: "Audit replays in Replay Coach",
            d: "Open Replay Coach, load 1–3 Showdown replays (or the built-in Sample Match), and run the Tensor Core to grade turns with Nash Regret, badges (!! / ! / ?! / ? / ??), and RNG flags.",
          },
          {
            n: 3,
            t: "Click 'Export CSV' in Step 3 Review",
            d: "Select your team folder in Step 3's top toolbar and click 'Export CSV'. Matches deduplicate cleanly by match_id and immediately populate your Win Rate, Accuracy curve & Lead stats here.",
          },
        ];
    box.innerHTML = steps
      .map(
        (s) => `<div class="analytics-step-card">
          <div class="analytics-step-head">
            <span class="analytics-step-num">${s.n}</span>
            <span>${escapeHtml(s.t)}</span>
          </div>
          <div class="analytics-step-desc">${escapeHtml(s.d)}</div>
        </div>`
      )
      .join("");
  }

  async function createTelemetryTeamFolder(rawName) {
    const isEs = state.lang === "es";
    const msgEl = $("analytics-action-msg");
    const name = String(rawName || "").trim();
    if (!name) {
      if (msgEl) {
        msgEl.style.display = "block";
        msgEl.textContent = isEs
          ? "Escribe un nombre para la carpeta (ej. mi_equipo_v1)."
          : "Enter a folder name first (e.g. my_team_v1).";
      }
      return;
    }
    try {
      const res = await fetch("/api/telemetry/create-team", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ team_folder: name }),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (msgEl) {
          msgEl.style.display = "block";
          msgEl.textContent = `Error: ${d.error || "Could not create folder"}`;
        }
        return;
      }
      if (state.app) state.app.telemetry_teams = d.teams || [];
      updateReviewHeaderMeta();
      if ($("analytics-new-team-input")) $("analytics-new-team-input").value = "";
      if (msgEl) {
        msgEl.style.display = "block";
        msgEl.textContent = d.created
          ? (isEs
              ? `Carpeta '${d.team_folder}' creada en ${d.csv_path}. ¡Ahora audita una partida en Replay Coach y pulsa 'Sincronizar CSV'!`
              : `Folder '${d.team_folder}' created at ${d.csv_path}. Now audit a replay in Replay Coach and click 'Export CSV'!`)
          : (isEs
              ? `La carpeta '${d.team_folder}' ya existía (${d.csv_path}).`
              : `Folder '${d.team_folder}' already exists (${d.csv_path}).`);
      }
      await loadAndRenderAnalytics(d.team_folder);
    } catch (err) {
      if (msgEl) {
        msgEl.style.display = "block";
        msgEl.textContent = `Error: ${String(err)}`;
      }
    }
  }

  function renderAnalyticsTeamDbStripHtml(entries, activeTeam, isEs) {
    if (!entries || !entries.length) return "";
    const cardsHtml = entries
      .map((e) => {
        const isActive = activeTeam === e.team_folder;
        const turnsCnt = Math.max(Number(e.csv_rows || 0), Number(e.db_turns || 0));
        const spritesHtml = (e.species_sprites || [])
          .slice(0, 6)
          .map((sp) => (sp.sprite_url ? `<img src="${escapeHtml(sp.sprite_url)}" alt="${escapeHtml(sp.species)}" title="${escapeHtml(sp.species)}" loading="lazy" />` : ""))
          .join("");
        const statusPill = e.csv_exists
          ? `<span class="csv-pill-ok" title="${escapeHtml(e.csv_path)}">CSV · ${turnsCnt} ${isEs ? "turnos" : "turns"}</span>`
          : `<span class="csv-pill-none" title="${escapeHtml(e.csv_path)}">${isEs ? "Sin CSV" : "No CSV yet"}</span>`;
        const actionBtn = e.csv_exists
          ? `<button class="btn ${isActive ? "btn-greatball" : "btn-ghost"} btn-xs" type="button" data-an-select-team="${escapeHtml(e.team_folder)}">${isActive ? `${UI_ICONS.check} ${isEs ? "Activo" : "Active"}` : (isEs ? "Ver Analítica" : "View Stats")}</button>`
          : `<button class="btn btn-emerald btn-xs" type="button" data-an-create-csv="${escapeHtml(e.team_folder)}">${isEs ? "+ Crear CSV" : "+ Create CSV"}</button>`;
        return `<div class="analytics-teamdb-card ${isActive ? "active" : ""}">
          <div class="analytics-teamdb-top">
            <span class="analytics-teamdb-name" title="${escapeHtml(e.display_name)}">${escapeHtml(e.display_name)}</span>
            <span class="tag-neutral" style="font-size:10px">${escapeHtml(e.regulation || "Reg M-D")}</span>
          </div>
          <div class="analytics-teamdb-sprites">${spritesHtml}</div>
          <div class="analytics-teamdb-foot">
            ${statusPill}
            ${actionBtn}
          </div>
        </div>`;
      })
      .join("");
    return `<div class="analytics-teamdb-panel">
      <div class="analytics-teamdb-head">
        <strong style="font-size:12px">${isEs ? "Conexión Equipos DB ↔ CSV de Telemetría por Equipo" : "Team DB ↔ Per-Team Telemetry CSV Sync"}</strong>
        <span class="muted-xs">${isEs ? "Solo se crea CSV al analizar una partida (Bo1/Bo3) o cuando pulsas + Crear CSV" : "CSVs are created when you analyze a Bo1/Bo3 match or click + Create CSV"}</span>
      </div>
      <div class="analytics-teamdb-grid">${cardsHtml}</div>
    </div>`;
  }

  function wireAnalyticsTeamDbHandlers(container) {
    if (!container) return;
    container.querySelectorAll("[data-an-create-csv]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tf = btn.dataset.anCreateCsv;
        if (tf) createTelemetryTeamFolder(tf);
      });
    });
    container.querySelectorAll("[data-an-select-team]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tf = btn.dataset.anSelectTeam;
        if (tf) loadAndRenderAnalytics(tf);
      });
    });
  }

  async function loadAndRenderAnalytics(teamOverride) {
    const isEs = state.lang === "es";
    const sel = $("analytics-team-select");
    const body = $("analytics-dashboard-body");
    const guidePanel = $("analytics-guide-panel");
    if (!body) return;
    body.innerHTML = `<div class="muted-sm">${isEs ? "Cargando sesiones..." : "Loading session analytics..."}</div>`;

    const reqTeam = teamOverride || (sel && sel.value) || "all";
    const modeFilter = state.analyticsModeFilter || "all";
    ["all", "bo1_cts", "bo3_ots"].forEach((mk) => {
      const btnId = mk === "all" ? "btn-an-mode-all" : mk === "bo1_cts" ? "btn-an-mode-bo1" : "btn-an-mode-bo3";
      if ($(btnId)) $(btnId).classList.toggle("active", modeFilter === mk);
    });
    const res = await fetch(
      `/api/telemetry/summary?team=${encodeURIComponent(reqTeam)}&mode=${encodeURIComponent(modeFilter)}`
    );
    const d = await res.json();
    if (!d.ok) {
      body.innerHTML = `<div class="muted-sm">Error: ${escapeHtml(d.error || "Unknown")}</div>`;
      return;
    }

    const teams = d.teams || [];
    const teamDbEntries = d.team_db_entries || [];
    const displayBySlug = {};
    teamDbEntries.forEach((e) => { displayBySlug[e.team_folder] = e.display_name; });
    if (state.app) state.app.telemetry_teams = teams;
    if (sel) {
      const activeSet = new Set(teams);
      const activeOpts = teams
        .map((tf) => {
          const disp = displayBySlug[tf] ? `${displayBySlug[tf]} (${tf})` : tf;
          return `<option value="${escapeHtml(tf)}">${escapeHtml(disp)}</option>`;
        })
        .join("");
      const uninitOpts = teamDbEntries
        .filter((e) => !activeSet.has(e.team_folder))
        .map((e) => `<option value="${escapeHtml(e.team_folder)}">${escapeHtml(e.display_name)} (${isEs ? "sin CSV" : "no CSV"})</option>`)
        .join("");
      sel.innerHTML =
        `<option value="all">${isEs ? "Todos los equipos" : "All teams"}</option>` +
        (activeOpts ? `<optgroup label="${isEs ? "CSVs Activos" : "Active CSVs"}">${activeOpts}</optgroup>` : "") +
        (uninitOpts ? `<optgroup label="${isEs ? "Equipos DB (Sin CSV)" : "Team DB (No CSV yet)"}">${uninitOpts}</optgroup>` : "");
      const allAllowed = new Set(["all", ...teams, ...teamDbEntries.map((e) => e.team_folder)]);
      sel.value = allAllowed.has(d.team_folder) ? d.team_folder : "all";
    }

    const teamDbStripHtml = renderAnalyticsTeamDbStripHtml(teamDbEntries, d.team_folder, isEs);
    const selEntry = teamDbEntries.find((e) => e.team_folder === d.team_folder);

    if (!d.total_matches) {
      if (guidePanel) guidePanel.style.display = "block";
      const hasFolders = teams.length > 0;
      const folderHint = selEntry && !selEntry.csv_exists
        ? (isEs
            ? `El equipo "${selEntry.display_name}" aún no tiene CSV en ${selEntry.csv_path}. Se creará automáticamente al analizar una partida (Bo1 CTS o Bo3 OTS) con este equipo, o puedes crearlo ahora.`
            : `Team "${selEntry.display_name}" has no CSV at ${selEntry.csv_path} yet. It will be auto-created when you analyze a Bo1 CTS or Bo3 OTS match with this team, or you can create it now.`)
        : hasFolders
          ? (isEs
              ? `Tienes ${teams.length} CSV(s) de equipo listo(s) (${teams.join(", ")}), todavía sin partidas registradas en este filtro.`
              : `You have ${teams.length} per-team CSV(s) ready (${teams.join(", ")}), with 0 matches logged under this filter yet.`)
          : (isEs
              ? "Todavía no existe ningún CSV en data/telemetry/. Crea el CSV de cualquiera de tus Equipos DB arriba o analiza tu primera partida en Replay Coach."
              : "No per-team CSVs exist in data/telemetry/ yet. Click + Create CSV on any Team DB roster above or analyze a Bo1 / Bo3 match.");

      body.innerHTML = `${teamDbStripHtml}<div class="analytics-empty-hero">
        <div class="analytics-empty-title">${
          selEntry && !selEntry.csv_exists
            ? (isEs ? `Sin CSV para ${escapeHtml(selEntry.display_name)}` : `No CSV Yet for ${escapeHtml(selEntry.display_name)}`)
            : hasFolders
              ? (isEs ? "Aún no hay partidas registradas aquí" : "No analyzed matches here yet")
              : (isEs ? "Empieza tu Telemetría VGC por Equipo" : "Start Per-Team VGC Telemetry")
        }</div>
        <div class="muted-sm" style="max-width:640px">${escapeHtml(folderHint)}</div>
        <div class="btn-row" style="margin-top:8px">
          ${
            selEntry && !selEntry.csv_exists
              ? `<button class="btn btn-emerald" id="btn-analytics-empty-create-selected" type="button">${isEs ? `+ Crear CSV para ${escapeHtml(selEntry.display_name)}` : `+ Create CSV for ${escapeHtml(selEntry.display_name)}`}</button>`
              : ""
          }
          <button class="btn btn-greatball" id="btn-analytics-empty-bo3" type="button">${isEs ? "Ir a Replay Coach →" : "Open Replay Coach →"}</button>
        </div>
      </div>`;

      wireAnalyticsTeamDbHandlers(body);
      if ($("btn-analytics-empty-create-selected") && selEntry) {
        $("btn-analytics-empty-create-selected").onclick = () => createTelemetryTeamFolder(selEntry.team_folder);
      }
      if ($("btn-analytics-empty-bo3")) {
        $("btn-analytics-empty-bo3").onclick = () => openBo3CoachView();
      }
      return;
    }

    const mp = d.mistakes_by_phase || {};
    const maxPhase = Math.max(1, mp.lead || 0, mp.midgame || 0, mp.endgame || 0);
    const phaseRows = [
      { lbl: isEs ? "Apertura (T1)" : "Turn 1 (Lead)", val: mp.lead || 0 },
      { lbl: isEs ? "Medio Juego (T2–T4)" : "Mid-Game (T2–T4)", val: mp.midgame || 0 },
      { lbl: isEs ? "Cierre (T5+)" : "Endgame (T5+)", val: mp.endgame || 0 },
    ]
      .map(
        (r) => `<div class="phase-bar-row">
          <span class="phase-bar-label">${escapeHtml(r.lbl)}</span>
          <div class="phase-bar-track"><div class="phase-bar-fill" style="width:${Math.round((100 * r.val) / maxPhase)}%"></div></div>
          <span class="phase-bar-val">${r.val}</span>
        </div>`
      )
      .join("");

    const leadRows = (d.lead_stats || [])
      .map(
        (l) => `<tr>
          <td>${escapeHtml(l.lead)}</td>
          <td class="num">${l.wins}-${l.games - l.wins}</td>
          <td class="num">${l.win_rate_pct.toFixed(0)}%</td>
        </tr>`
      )
      .join("");

    const matchRows = (d.matches || [])
      .slice(0, 30)
      .map((m, idx) => {
        const resCls = m.is_win ? "win" : (m.winner && m.winner !== "Unknown" ? "loss" : "unk");
        const resTxt = m.is_win ? "WIN" : (m.winner && m.winner !== "Unknown" ? "LOSS" : "—");
        const regBadge = (m.regulation || "reg_md") === "reg_mc" ? "M-C" : "M-D";
        const aiCnt = Number(m.ai_commented_turns || 0);
        const totT = Number(m.turns || 0);
        const selObj = state.selectedAnalyticsMatch;
        const isSel =
          selObj &&
          selObj.match_id === m.match_id &&
          Number(selObj.game_number || 1) === Number(m.game_number || 1) &&
          selObj.team_folder === m.team_folder;
        const modeBadge =
          m.match_mode === "bo1_cts"
            ? `<span class="match-mode-badge cts">BO1 CTS</span>`
            : `<span class="match-mode-badge ots">BO3 OTS</span>`;
        return `<tr class="analytics-match-row ${isSel ? "selected" : ""}" data-match-idx="${idx}">
          <td class="muted-xs">${escapeHtml((m.timestamp || "").slice(0, 16))}</td>
          <td>
            <div>${modeBadge}<strong>${escapeHtml(m.trainer_1)}</strong> vs. <strong>${escapeHtml(m.trainer_2)}</strong></div>
            <div class="muted-xs">G${Number(m.game_number || 1)} · ${escapeHtml(regBadge)} · ${escapeHtml(m.team_folder || "default")}${m.lead_pair ? ` · ${escapeHtml(m.lead_pair)}` : ""}</div>
          </td>
          <td><span class="result-pill ${resCls}">${resTxt}</span></td>
          <td class="num">${totT}</td>
          <td class="num">${m.accuracy_pct != null ? `${m.accuracy_pct.toFixed(1)}%` : "—"}</td>
          <td class="num">${m.avg_regret != null ? Number(m.avg_regret).toFixed(2) : "—"}</td>
          <td class="num">${m.variance_events}</td>
          <td class="num"><span class="tag-neutral">${aiCnt}/${totT} AI</span></td>
        </tr>`;
      })
      .join("");

    const exportCsvBtn = $("btn-analytics-export-csv");
    if (exportCsvBtn) {
      exportCsvBtn.href = `/api/telemetry/export-csv?team=${encodeURIComponent(reqTeam)}`;
    }

    const worstPhaseKey =
      (mp.lead || 0) >= (mp.midgame || 0) && (mp.lead || 0) >= (mp.endgame || 0)
        ? "lead"
        : (mp.midgame || 0) >= (mp.endgame || 0)
          ? "midgame"
          : "endgame";
    const worstPhaseCount = Number(mp[worstPhaseKey] || 0);
    const coachCtaHtml =
      worstPhaseCount > 0
        ? `<div class="analytics-coach-cta">
            <div class="analytics-coach-cta-copy">
              <strong>${isEs ? "Siguiente Paso de Entrenamiento:" : "Recommended Next Training Focus:"}</strong>
              <span>${
                worstPhaseKey === "lead"
                  ? (isEs
                      ? `Tu mayor fuga ocurre en Apertura (${worstPhaseCount} errores en T1). Simula tus matchups difíciles en Lead Lab 90×90.`
                      : `Most mistakes cluster in Turn-1 Leads (${worstPhaseCount} flagged turns). Drill tough pairings in Lead Lab 90×90.`)
                  : (isEs
                      ? `Tu mayor fuga ocurre en ${worstPhaseKey === "midgame" ? "Medio Juego" : "Cierre"} (${worstPhaseCount} turnos). Audita coberturas o consulta a Coach Porygon.`
                      : `Most mistakes cluster in ${worstPhaseKey === "midgame" ? "Midgame" : "Endgame"} (${worstPhaseCount} turns). Audit coverage or ask Coach Porygon.`)
              }</span>
            </div>
            <div class="btn-row">
              <button class="btn btn-gold btn-xs" id="btn-an-cta-lead" type="button">Lead Lab 90×90</button>
              <button class="btn btn-ghost btn-xs" id="btn-an-cta-ta" type="button">${isEs ? "Analizar Equipo" : "Audit Team"}</button>
              <button class="btn btn-greatball btn-xs" id="btn-an-cta-qa" type="button">${isEs ? "Preguntar al Coach" : "Ask Coach"}</button>
            </div>
          </div>`
        : "";

    body.innerHTML = `
      ${teamDbStripHtml}
      ${coachCtaHtml}
      <div class="kpi-strip">
        <div class="kpi-card">
          <div class="kpi-name">${isEs ? "Win Rate" : "Win Rate"}</div>
          <div class="kpi-value">${d.win_rate_pct.toFixed(1)}% <span class="muted-xs">(${d.wins}-${d.losses})</span></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-name">${isEs ? "Precisión Promedio" : "Avg Accuracy"}</div>
          <div class="kpi-value">${d.avg_accuracy_pct != null ? `${d.avg_accuracy_pct.toFixed(1)}%` : "—"}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-name">${isEs ? "Partidas / Turnos" : "Matches / Turns"}</div>
          <div class="kpi-value">${d.total_matches} <span class="muted-xs">(${d.total_turns}t)</span></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-name">${isEs ? "Eventos de RNG" : "Variance Events"}</div>
          <div class="kpi-value">${d.total_variance_events}</div>
        </div>
      </div>

      <div class="subhead">${isEs ? "Tendencia de Precisión por Partida" : "Per-Match Accuracy Trend"}</div>
      ${buildSessionAccuracySvg(d.matches)}

      <div class="analytics-grid-2">
        <div class="analytics-card">
          <div class="subhead" style="margin-top:0">${isEs ? "Errores por Fase del Juego" : "Mistakes by Game Phase"}</div>
          ${phaseRows}
        </div>
        <div class="analytics-card">
          <div class="subhead" style="margin-top:0">${isEs ? "Rendimiento por Lead (Turno 1)" : "Lead Pair Performance (Turn 1)"}</div>
          ${
            leadRows
              ? `<table class="data-table"><thead><tr><th>Lead</th><th class="num">W-L</th><th class="num">WR</th></tr></thead><tbody>${leadRows}</tbody></table>`
              : `<div class="muted-xs">${isEs ? "Sin datos de leads aún." : "No lead data yet."}</div>`
          }
        </div>
      </div>

      <div class="subhead">${isEs ? "Historial de Partidas (Haz click para abrir Telemetría Turno a Turno + Insights AI)" : "Match History (Click any row to open Turn-by-Turn Telemetry & AI Insights)"}</div>
      <div style="overflow-x:auto">
        <table class="data-table">
          <thead>
            <tr>
              <th>${isEs ? "Fecha" : "Date"}</th>
              <th>${isEs ? "Cruce" : "Matchup"}</th>
              <th>${isEs ? "Res." : "Res."}</th>
              <th class="num">${isEs ? "Turnos" : "Turns"}</th>
              <th class="num">${isEs ? "Prec." : "Acc."}</th>
              <th class="num">${state.style === "scientific" ? "Regret" : (isEs ? "Costo" : "Cost")}</th>
              <th class="num">${state.style === "scientific" ? "RNG" : (isEs ? "Suerte" : "Luck")}</th>
              <th class="num">AI</th>
            </tr>
          </thead>
          <tbody>${matchRows}</tbody>
        </table>
      </div>
      <div class="analytics-detail-panel" id="analytics-match-detail-box"></div>
    `;

    wireAnalyticsTeamDbHandlers(body);
    if ($("btn-an-cta-lead")) $("btn-an-cta-lead").onclick = () => openLeadLabView();
    if ($("btn-an-cta-ta")) $("btn-an-cta-ta").onclick = () => openTeamAnalyzerView();
    if ($("btn-an-cta-qa")) $("btn-an-cta-qa").onclick = () => openCoachQaModal();
    const visibleMatches = (d.matches || []).slice(0, 30);
    body.querySelectorAll(".analytics-match-row[data-match-idx]").forEach((rowEl) => {
      rowEl.addEventListener("click", () => {
        const m = visibleMatches[parseInt(rowEl.dataset.matchIdx || "0", 10)];
        if (m) {
          body.querySelectorAll(".analytics-match-row").forEach((x) => x.classList.remove("selected"));
          rowEl.classList.add("selected");
          openAnalyticsMatchTurns(m);
        }
      });
    });

    if (visibleMatches.length) {
      const keepMatch =
        (state.selectedAnalyticsMatch &&
          visibleMatches.find(
            (m) =>
              m.match_id === state.selectedAnalyticsMatch.match_id &&
              Number(m.game_number || 1) === Number(state.selectedAnalyticsMatch.game_number || 1)
          )) ||
        visibleMatches[0];
      const keepIdx = visibleMatches.indexOf(keepMatch);
      const keepEl = body.querySelector(`.analytics-match-row[data-match-idx="${keepIdx}"]`);
      if (keepEl) keepEl.classList.add("selected");
      await openAnalyticsMatchTurns(keepMatch);
    }
  }

  async function openAnalyticsMatchTurns(matchObj) {
    state.selectedAnalyticsMatch = matchObj;
    const box = $("analytics-match-detail-box");
    if (!box) return;
    const isEs = state.lang === "es";
    box.innerHTML = `<div class="muted-sm">${isEs ? "Cargando turnos e insights desde DuckDB..." : "Loading turn-by-turn telemetry from DuckDB..."}</div>`;
    try {
      const qs = new URLSearchParams({
        match_id: matchObj.match_id,
        team: matchObj.team_folder || "all",
        game_number: String(matchObj.game_number || 1),
      });
      const res = await fetch(`/api/telemetry/turns?${qs.toString()}`);
      const d = await res.json();
      if (!res.ok || !d.ok) {
        box.innerHTML = `<div class="muted-sm">Error: ${escapeHtml(d.error || "Failed to load turns")}</div>`;
        return;
      }
      state.analyticsMatchTurns = d;
      renderAnalyticsMatchTurnsPanel();
    } catch (err) {
      box.innerHTML = `<div class="muted-sm">Error: ${escapeHtml(String(err))}</div>`;
    }
  }

  function renderAnalyticsMatchTurnsPanel() {
    const box = $("analytics-match-detail-box");
    const d = state.analyticsMatchTurns;
    if (!box || !d) return;
    const isEs = state.lang === "es";
    const allTurns = d.turns || [];
    const filt = state.analyticsTurnFilter || "all";

    const filteredTurns = allTurns.filter((t) => {
      const vk = String(t.verdict_key || "").toLowerCase();
      const regVal = Number(t.nash_regret || 0);
      const ve = String(t.variance_events || "").trim();
      const hasAi = Boolean(String(t.llm_model || "").trim());
      if (filt === "mistakes") return ["inaccuracy", "weak_dominated", "strict_dominated", "mistake", "blunder"].includes(vk);
      if (filt === "regret") return regVal >= 0.15;
      if (filt === "variance") return Boolean(ve && ve.toLowerCase() !== "none");
      if (filt === "missing_ai") return !hasAi;
      return true;
    });

    const symForVerdict = (vk) => {
      const v = String(vk || "").toLowerCase();
      if (v === "optimal") return ["!!", "optimal"];
      if (v === "good") return ["!", "good"];
      if (v === "inaccuracy") return ["?!", "inaccuracy"];
      if (v === "weak_dominated" || v === "mistake") return ["?", "mistake"];
      if (v === "strict_dominated" || v === "blunder") return ["??", "blunder"];
      return ["·", "good"];
    };

    const filterBtns = [
      { id: "all", lbl: isEs ? `Todos (${allTurns.length})` : `All (${allTurns.length})` },
      { id: "mistakes", lbl: isEs ? "Errores (?!/?/??)" : "Mistakes (?!/?/??)" },
      { id: "regret", lbl: isEs ? "Alto Regret (≥0.15)" : "High Regret (≥0.15)" },
      { id: "variance", lbl: isEs ? "Varianza RNG" : "RNG Variance" },
      { id: "missing_ai", lbl: isEs ? "Sin IA" : "Missing AI" },
    ]
      .map(
        (f) =>
          `<button class="tf-chip ${filt === f.id ? "active" : ""}" type="button" data-tf="${f.id}">${escapeHtml(f.lbl)}</button>`
      )
      .join("");

    const rowsHtml = filteredTurns.length
      ? filteredTurns
          .map((t) => {
            const [sym, cls] = symForVerdict(t.verdict_key);
            const t1Leads = [t.trainer_1_active_1, t.trainer_1_active_2].filter((x) => x && x !== "None").join(" + ");
            const t2Leads = [t.trainer_2_active_1, t.trainer_2_active_2].filter((x) => x && x !== "None").join(" + ");
            const fieldNotes = [
              t.weather && t.weather !== "Clear" ? t.weather : "",
              t.terrain && t.terrain !== "None" ? t.terrain : "",
              t.field_conditions && t.field_conditions !== "None" ? t.field_conditions : "",
            ].filter(Boolean);
            const tagsHtml = String(t.telemetry_tags || "")
              .split(/\s+/)
              .filter(Boolean)
              .map((tg) => `<span class="t-tag-pill">${escapeHtml(tg)}</span>`)
              .join("");
            const varTxt =
              t.variance_events && String(t.variance_events).toLowerCase() !== "none"
                ? `<div class="muted-xs" style="color:#fde68a">${escapeHtml(t.variance_events)}</div>`
                : "";
            const topActionHtml =
              t.top_nash_action && t.top_nash_action !== t.trainer_1_moves
                ? `<div class="muted-xs" style="color:#67e8f9">Nash #1: ${escapeHtml(t.top_nash_action)}</div>`
                : "";
            const modelPill = t.llm_model
              ? `<span class="tag-neutral" style="font-size:10px">${escapeHtml(t.llm_model)}</span>`
              : `<span class="tag-neutral" style="font-size:10px">Witness / Template</span>`;
            return `<tr>
              <td>
                <strong>T${Number(t.turn || 0)}</strong>
                ${fieldNotes.length ? `<div class="muted-xs">${escapeHtml(fieldNotes.join(" · "))}</div>` : ""}
              </td>
              <td>
                <div>${escapeHtml(t1Leads || "—")}</div>
                <div class="muted-xs">vs ${escapeHtml(t2Leads || "—")}</div>
              </td>
              <td>
                <div><strong>${escapeHtml(t.trainer_1_moves || "—")}</strong></div>
                ${topActionHtml}
                <div class="muted-xs">Opp: ${escapeHtml(t.trainer_2_moves || "—")}</div>
              </td>
              <td class="num">
                <div>Nash ${Number(t.nash_value || 0) >= 0 ? "+" : ""}${Number(t.nash_value || 0).toFixed(2)}</div>
                <div class="muted-xs">Regret ${Number(t.nash_regret || 0).toFixed(2)} · CVaR ${Number(t.cvar_10 || 0).toFixed(2)}</div>
                <div class="muted-xs">ΔHP -${Number(t.damage_dealt_to_trainer_2 || 0).toFixed(0)}% / +${Number(t.damage_dealt_to_trainer_1 || 0).toFixed(0)}%</div>
              </td>
              <td>
                <span class="verdict-pill ${cls}">${escapeHtml(sym)}</span>
                <div style="margin-top:4px">${tagsHtml}</div>
                ${varTxt}
              </td>
              <td class="ai-insight-cell">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px">
                  ${modelPill}
                  <button class="btn btn-ghost btn-xs" type="button" data-regen-saved-turn="${Number(t.turn || 0)}" title="${isEs ? "Regenerar insight de este turno" : "Regenerate AI insight for this turn"}">${UI_ICONS.refresh}</button>
                </div>
                <div>${escapeHtml(t.comment || (isEs ? "Sin comentario registrado." : "No commentary recorded."))}</div>
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="6" class="muted-xs" style="text-align:center;padding:14px">${isEs ? "Ningún turno coincide con este filtro." : "No turns match this filter."}</td></tr>`;

    box.innerHTML = `
      <div class="analytics-detail-head">
        <div>
          <strong style="font-size:14px">${escapeHtml(d.trainer_1)} vs. ${escapeHtml(d.trainer_2)}</strong>
          <span class="tag-neutral" style="margin-left:6px">G${d.game_number}</span>
          <span class="tag-neutral">${(d.regulation || "reg_md") === "reg_mc" ? "Reg M-C" : "Reg M-D"}</span>
          <span class="muted-xs" style="margin-left:8px">${d.ai_commented_count}/${d.total_turns} AI</span>
        </div>
        <div class="btn-row">
          <button class="btn btn-greatball btn-xs" id="btn-analytics-gen-ai" type="button">
            ${isEs ? "Generar Insights AI (Partida)" : "Generate AI Insights (Match)"}
          </button>
          <a class="btn btn-ghost btn-xs" href="/api/telemetry/export-csv?team=${encodeURIComponent(d.team_folder || "all")}&match_id=${encodeURIComponent(d.match_id)}" download>
            ${UI_ICONS.download} ${isEs ? "CSV Partida" : "Match CSV"}
          </a>
        </div>
      </div>
      <div class="telemetry-filter-bar">${filterBtns}</div>
      <div class="muted-xs" id="analytics-ai-status" style="margin-bottom:6px"></div>
      <div style="overflow-x:auto">
        <table class="data-table telemetry-turns-table">
          <thead>
            <tr>
              <th>${isEs ? "Turno" : "Turn"}</th>
              <th>${isEs ? "Activos" : "Active Board"}</th>
              <th>${isEs ? "Acciones" : "Actions"}</th>
              <th class="num">${isEs ? "Nash / CVaR / ΔHP" : "Nash / CVaR / ΔHP"}</th>
              <th>${isEs ? "Veredicto & Tags" : "Verdict & Tags"}</th>
              <th>${isEs ? "Insight Coach AI (Testigo + Ollama)" : "AI Coach Insight (Witness + Ollama)"}</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    box.querySelectorAll(".tf-chip[data-tf]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.analyticsTurnFilter = btn.dataset.tf || "all";
        renderAnalyticsMatchTurnsPanel();
      });
    });

    if ($("btn-analytics-gen-ai")) {
      $("btn-analytics-gen-ai").onclick = () => generateSavedMatchAiInsights(d.match_id, d.team_folder, d.game_number, null);
    }

    box.querySelectorAll("[data-regen-saved-turn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tn = parseInt(btn.dataset.regenSavedTurn || "0", 10);
        if (tn > 0) generateSavedMatchAiInsights(d.match_id, d.team_folder, d.game_number, tn);
      });
    });
  }

  async function generateSavedMatchAiInsights(matchId, teamFolder, gameNumber, turnNumber) {
    const isEs = state.lang === "es";
    const stEl = $("analytics-ai-status");
    if (stEl) {
      stEl.textContent = turnNumber
        ? (isEs ? `Regenerando Turno ${turnNumber}...` : `Regenerating Turn ${turnNumber}...`)
        : (isEs ? "Generando insights AI para toda la partida..." : "Generating AI insights for all turns...");
    }
    try {
      const res = await fetch("/api/telemetry/comment-saved-match", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          match_id: matchId,
          team_folder: teamFolder,
          game_number: gameNumber || 1,
          turn_number: turnNumber,
          lang: state.lang,
          style: state.style,
          model: state.llmModel || null,
          endpoint: state.llmEndpoint || null,
          allow_fallback: true,
        }),
      });
      const out = await res.json();
      if (!res.ok || !out.ok) {
        if (stEl) stEl.textContent = `Error: ${out.error || "Failed to generate insights"}`;
        return;
      }
      if (state.selectedAnalyticsMatch) {
        await loadAndRenderAnalytics(teamFolder);
      }
      if (stEl) {
        stEl.textContent = isEs
          ? `${out.turns_commented} turno(s) actualizados (${out.model || "witness"}).`
          : `Updated ${out.turns_commented} turn(s) (${out.model || "witness"}).`;
      }
    } catch (err) {
      if (stEl) stEl.textContent = `Error: ${String(err)}`;
    }
  }

  function openAnalyticsView(teamSlugOpt) {
    setStep("analytics");
    renderAnalyticsGuideSteps();
    const targetSlug =
      teamSlugOpt ||
      (state.activeTeamRosterId ? normalizeTeamFolderSlug(state.activeTeamRosterId) : "") ||
      undefined;
    loadAndRenderAnalytics(targetSlug);
  }

  if ($("btn-refresh-analytics")) $("btn-refresh-analytics").onclick = () => loadAndRenderAnalytics();
  if ($("analytics-team-select")) {
    $("analytics-team-select").onchange = (e) => loadAndRenderAnalytics(e.target.value);
  }
  if ($("btn-analytics-create-team")) {
    $("btn-analytics-create-team").onclick = () => {
      createTelemetryTeamFolder($("analytics-new-team-input") ? $("analytics-new-team-input").value : "");
    };
  }
  if ($("analytics-new-team-input")) {
    $("analytics-new-team-input").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        createTelemetryTeamFolder($("analytics-new-team-input").value);
      }
    });
  }
  if ($("btn-analytics-toggle-guide")) {
    $("btn-analytics-toggle-guide").onclick = () => {
      const p = $("analytics-guide-panel");
      if (!p) return;
      p.style.display = p.style.display === "none" ? "block" : "none";
    };
  }
  if ($("btn-analytics-hide-guide")) {
    $("btn-analytics-hide-guide").onclick = () => {
      if ($("analytics-guide-panel")) $("analytics-guide-panel").style.display = "none";
    };
  }
  if ($("btn-analytics-go-bo3")) {
    $("btn-analytics-go-bo3").onclick = () => openBo3CoachView();
  }

  // Bug Report Modal & Direct Email Workflow
  function openBugModal() {
    $("bug-modal").style.display = "flex";
    $("bug-user-message").focus();
  }

  function closeBugModal() {
    $("bug-modal").style.display = "none";
  }

  $("btn-open-bug-modal").onclick = openBugModal;
  $("btn-close-bug-modal").onclick = closeBugModal;
  $("bug-modal").addEventListener("click", (ev) => {
    if (ev.target === $("bug-modal")) closeBugModal();
  });

  $("btn-generate-bug-log").onclick = async () => {
    const isEs = state.lang === "es";
    const userMsg = $("bug-user-message").value || "";
    const curTr = state.turnResults[state.currentTurn] || null;
    const com = curTr ? getActiveCommentary(curTr) : null;
    const pk = profileKey();
    const recentLogs = state.pipelineLogs.slice(-25).map((e) => {
      const m = (e.messages && (e.messages[pk] || e.messages.en_scientific || e.messages.es_vgc)) || "";
      return `[T${e.turn || 0} ${e.phase}] ${m}`;
    });

    const curTurnSummary = curTr
      ? {
          symbol: com ? com.symbol : "",
          badge: com ? com.badge : "",
          field: curTr.field || {},
          played: (curTr.actual_action && curTr.actual_action.desc) || "",
          opp_played: (curTr.actual_action && curTr.actual_action.opp_actual_desc) || "",
          recommended: (curTr.top_actions && curTr.top_actions[0] && curTr.top_actions[0].desc) || "",
          matrix_shape: curTr.matrix_shape,
          total_timelines: curTr.total_timelines,
        }
      : null;

    $("bug-status-msg").textContent = isEs ? "Generando bug log..." : "Generating bug log...";
    const res = await fetch("/api/bug-report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: userMsg,
        context: {
          active_step: state.activeStep,
          lang: state.lang,
          style: state.style,
          num_mc: parseInt($("setup-k-select").value || "128", 10),
          current_turn: state.currentTurn,
          current_turn_summary: curTurnSummary,
          recent_pipeline_logs: recentLogs,
          js_errors: state.jsErrors.slice(-10),
          user_agent: navigator.userAgent,
        },
      }),
    });
    const d = await res.json();
    if (!d.ok) {
      $("bug-status-msg").textContent = `Error: ${d.error || "Unknown"}`;
      return;
    }

    state.lastBugReport = d;
    $("bug-status-msg").textContent = isEs
      ? `Bug log guardado en ${d.file_path} — listo para enviar a ${d.recipient}.`
      : `Bug log saved to ${d.file_path} — ready to email to ${d.recipient}.`;
    $("bug-log-preview").textContent = d.report_text;
    $("bug-log-preview").style.display = "block";
    $("link-email-bug-log").href = d.mailto_url;
    $("link-email-bug-log").style.display = "inline-flex";
    $("btn-download-bug-log").style.display = "inline-flex";
    $("btn-copy-bug-log").style.display = "inline-flex";
  };

  $("btn-download-bug-log").onclick = () => {
    if (!state.lastBugReport) return;
    const blob = new Blob([state.lastBugReport.report_text], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = state.lastBugReport.filename || "coach_porygon_bug_log.md";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  $("btn-copy-bug-log").onclick = async () => {
    if (!state.lastBugReport) return;
    try {
      await navigator.clipboard.writeText(state.lastBugReport.report_text);
      $("bug-status-msg").textContent =
        state.lang === "es" ? "Log copiado al portapapeles." : "Bug log copied to clipboard.";
    } catch (_) {}
  };

  // -------------------------------------------------------------------------
  // Dedicated Topbar View: Zero-AI Offline Base64 Prep Tools
  // -------------------------------------------------------------------------
  function populatePrepRosterSelect() {
    const isEs = state.lang === "es";
    const rosters = (state.app && state.app.rosters) || [];
    [$("prep-roster-select"), $("ta-roster-select")].forEach((sel) => {
      if (!sel) return;
      const prevVal = sel.value;
      if (!rosters.length) {
        sel.innerHTML = `<option value="">${isEs ? "(Sin equipos DuckDB)" : "(No saved rosters)"}</option>`;
        return;
      }
      sel.innerHTML = rosters
        .map((r) => `<option value="${escapeHtml(r.roster_id)}">${escapeHtml(r.display_name || r.roster_id)}</option>`)
        .join("");
      if (prevVal && rosters.some((r) => r.roster_id === prevVal)) {
        sel.value = prevVal;
      } else if (state.activeTeamRosterId && rosters.some((r) => r.roster_id === state.activeTeamRosterId)) {
        sel.value = state.activeTeamRosterId;
      } else if (state.selectedRosterId.t1 && rosters.some((r) => r.roster_id === state.selectedRosterId.t1)) {
        sel.value = state.selectedRosterId.t1;
      }
    });
  }

  function updatePrepControlsUI() {
    const isSpeed = state.prep.kind === "speed_tiers";
    if ($("btn-prep-kind-speed")) $("btn-prep-kind-speed").classList.toggle("active", isSpeed);
    if ($("btn-prep-kind-damage")) $("btn-prep-kind-damage").classList.toggle("active", !isSpeed);
    if ($("prep-paste-drawer")) $("prep-paste-drawer").style.display = state.prep.usePaste ? "flex" : "none";
    if ($("prep-roster-select")) $("prep-roster-select").style.display = state.prep.usePaste ? "none" : "inline-block";
    if ($("btn-prep-toggle-paste")) {
      const isEs = state.lang === "es";
      $("btn-prep-toggle-paste").textContent = state.prep.usePaste
        ? (isEs ? "Usar DuckDB" : "Use Saved Roster")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }
    if ($("btn-prep-generate")) {
      $("btn-prep-generate").disabled = state.prep.generating;
    }
    if ($("lbl-prep-generate")) {
      const isEs = state.lang === "es";
      $("lbl-prep-generate").textContent = state.prep.generating
        ? (isEs ? "Calculando..." : "Computing...")
        : (isEs ? "Generar" : "Generate");
    }
    const dl = $("btn-prep-download");
    if (dl) {
      if (state.prep.token) {
        dl.href = `/api/prep-tools/download?token=${encodeURIComponent(state.prep.token)}`;
        dl.setAttribute("download", state.prep.filename || "prep_tool_mobile.html");
        dl.classList.remove("disabled");
        dl.setAttribute("aria-disabled", "false");
      } else {
        dl.href = "#";
        dl.classList.add("disabled");
        dl.setAttribute("aria-disabled", "true");
      }
    }
  }

  async function generatePrepToolPreview() {
    const isEs = state.lang === "es";
    const statusEl = $("prep-status-msg");
    const pillEl = $("prep-meta-pill");
    const rosterId = $("prep-roster-select") ? $("prep-roster-select").value : "";
    const pasteText = $("prep-paste-input") ? $("prep-paste-input").value.trim() : "";
    const teamName = $("prep-paste-name") ? $("prep-paste-name").value.trim() : "";
    const topN = parseInt(($("prep-topn-select") && $("prep-topn-select").value) || "50", 10);
    state.prep.topN = topN;

    if (state.prep.usePaste && !pasteText) {
      if (statusEl) {
        statusEl.textContent = isEs
          ? "Pega un equipo 66-SP de Champions antes de generar."
          : "Paste a Champions 66-SP team before generating.";
      }
      return;
    }
    if (!state.prep.usePaste && !rosterId) {
      if (statusEl) {
        statusEl.textContent = isEs
          ? "No hay equipos guardados en DuckDB. Usa 'Pegar 66-SP'."
          : "No saved DuckDB rosters found. Click 'Paste 66-SP'.";
      }
      return;
    }

    state.prep.generating = true;
    updatePrepControlsUI();
    if (statusEl) {
      statusEl.textContent =
        state.prep.kind === "damage_matrix"
          ? (isEs
              ? `Precomputando 16 rolls exactos con Smogon Champions (Top ${topN}, 5 Climas × 5 Campos)...`
              : `Pre-computing exact Smogon Champions 16-roll tables (Top ${topN}, 5 Weathers × 5 Terrains)...`)
          : (isEs
              ? `Generando tabla de velocidades Lv.50 (Top ${topN} DuckDB)...`
              : `Building Lv.50 31-IV Speed Tiers (Top ${topN} DuckDB)...`);
    }

    try {
      const payload = {
        kind: state.prep.kind,
        top_n: topN,
        lang: state.lang,
      };
      if (state.prep.usePaste) {
        payload.paste_text = pasteText;
        if (teamName) payload.team_name = teamName;
      } else {
        payload.roster_id = rosterId;
      }

      const res = await fetch("/api/prep-tools/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (statusEl) statusEl.textContent = `Error: ${d.error || "Generation failed"}`;
        return;
      }

      state.prep.token = d.token;
      state.prep.filename = d.filename;
      state.prep.meta = d;
      if ($("prep-empty-state")) $("prep-empty-state").style.display = "none";
      const frame = $("prep-preview-iframe");
      if (frame) {
        frame.style.display = "block";
        frame.src = d.preview_url;
      }
      if (statusEl) {
        const cacheNote = d.cached ? (isEs ? " · caché" : " · cached") : ` · ${(d.elapsed_ms / 1000).toFixed(2)}s`;
        statusEl.textContent = isEs
          ? `Listo: ${d.team_name} — 100% offline Base64 (${d.size_kb} KB${cacheNote})`
          : `Ready: ${d.team_name} — 100% offline Base64 (${d.size_kb} KB${cacheNote})`;
      }
      if (pillEl) {
        pillEl.style.display = "inline-flex";
        pillEl.textContent =
          d.kind === "damage_matrix"
            ? `Top ${d.top_n} · ${Number(d.calc_count || 0).toLocaleString()} Smogon calcs · ${d.size_kb} KB`
            : `Top ${d.top_n} / ${Number(d.meta_count || 0).toLocaleString()} teams · ${d.size_kb} KB`;
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Error: ${String(err)}`;
    } finally {
      state.prep.generating = false;
      updatePrepControlsUI();
      refreshTrainingProgress();
    }
  }

  function openPrepToolsView(targetKind, rosterIdOpt) {
    if (targetKind === "speed_tiers" || targetKind === "damage_matrix") {
      state.prep.kind = targetKind;
    }
    populatePrepRosterSelect();
    const pickId = rosterIdOpt || state.activeTeamRosterId;
    if (pickId && $("prep-roster-select")) {
      const rosters = (state.app && state.app.rosters) || [];
      if (rosters.some((r) => r.roster_id === pickId)) {
        state.prep.usePaste = false;
        $("prep-roster-select").value = pickId;
      }
    }
    setStep("prep");
    updatePrepControlsUI();
    if (!state.prep.usePaste && $("prep-roster-select") && $("prep-roster-select").value) {
      generatePrepToolPreview();
    }
  }

  if ($("btn-prep-back")) {
    $("btn-prep-back").onclick = () => setStep("home");
  }
  if ($("btn-prep-kind-speed")) {
    $("btn-prep-kind-speed").onclick = () => {
      state.prep.kind = "speed_tiers";
      setStep("prep");
      updatePrepControlsUI();
      if (!state.prep.usePaste || ($("prep-paste-input") && $("prep-paste-input").value.trim())) {
        generatePrepToolPreview();
      }
    };
  }
  if ($("btn-prep-kind-damage")) {
    $("btn-prep-kind-damage").onclick = () => {
      state.prep.kind = "damage_matrix";
      setStep("prep");
      updatePrepControlsUI();
      if (!state.prep.usePaste || ($("prep-paste-input") && $("prep-paste-input").value.trim())) {
        generatePrepToolPreview();
      }
    };
  }
  if ($("btn-prep-toggle-paste")) {
    $("btn-prep-toggle-paste").onclick = () => {
      state.prep.usePaste = !state.prep.usePaste;
      updatePrepControlsUI();
    };
  }
  if ($("btn-prep-generate")) $("btn-prep-generate").onclick = generatePrepToolPreview;
  if ($("prep-roster-select")) {
    $("prep-roster-select").onchange = () => {
      if (!state.prep.usePaste) generatePrepToolPreview();
    };
  }
  if ($("prep-topn-select")) {
    $("prep-topn-select").onchange = () => {
      if (state.prep.token) generatePrepToolPreview();
    };
  }

  // -------------------------------------------------------------------------
  // Coach Porygon VGC Cyber-Tactical Hub Navigation & 4 CTA Cards
  // -------------------------------------------------------------------------
  function openBo3CoachView() {
    if (state.turnResults && Object.keys(state.turnResults).length > 0 && state.matchSummary) {
      setStep("review");
    } else {
      if (!state.selectedRosterId.t1 && state.activeTeamRosterId) {
        selectSavedRoster("t1", state.activeTeamRosterId);
      }
      setStep("setup");
    }
  }

  function openLeadLabView(t1IdOpt, t2PasteOpt) {
    populateLeadLabRosterSelects();
    const pickT1 = t1IdOpt || state.activeTeamRosterId;
    if (pickT1 && $("ll-t1-roster-select")) {
      const rosters = (state.app && state.app.rosters) || [];
      if (rosters.some((r) => r.roster_id === pickT1)) {
        state.leadLab.t1UsePaste = false;
        $("ll-t1-roster-select").value = pickT1;
        renderLeadLabRosterPreview("t1");
      }
    }
    if (t2PasteOpt && t2PasteOpt.trim()) {
      state.leadLab.t2Mode = "full";
      state.leadLab.t2UsePaste = true;
      if ($("ll-t2-paste-input")) $("ll-t2-paste-input").value = t2PasteOpt.trim();
    }
    setStep("lead-lab");
    updateLeadLabControlsUI();
    refreshLeadLabVault();
    scheduleLeadLabCacheLookup(0);
  }

  function updateTeamAnalyzerControlsUI() {
    const isEs = state.lang === "es";
    if ($("ta-paste-drawer")) $("ta-paste-drawer").style.display = state.teamAnalyzer.usePaste ? "flex" : "none";
    if ($("ta-roster-select")) $("ta-roster-select").style.display = state.teamAnalyzer.usePaste ? "none" : "inline-block";
    if ($("btn-ta-toggle-paste")) {
      $("btn-ta-toggle-paste").textContent = state.teamAnalyzer.usePaste
        ? (isEs ? "Usar DuckDB" : "Use Saved Roster")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }
    if ($("btn-ta-analyze")) $("btn-ta-analyze").disabled = Boolean(state.teamAnalyzer.loading);
    if ($("lbl-ta-analyze")) {
      $("lbl-ta-analyze").textContent = state.teamAnalyzer.loading
        ? (isEs ? "Analizando..." : "Analyzing...")
        : (isEs ? "Analizar" : "Analyze");
    }
  }

  function renderTeamAnalyzerDashboard() {
    const container = $("ta-dashboard-body");
    const d = state.teamAnalyzer.data;
    if (!container || !d) return;
    const isEs = state.lang === "es";
    const useMega = state.teamAnalyzer.useMega !== false;
    const mons = d.pokemon || [];
    const rc = d.role_checklist || {};
    const summary = d.summary || {};
    const urls = d.sprite_urls || {};
    const b64 = d.sprites || {};

    const getSpriteUrl = (spKey) => {
      if (urls[spKey] && urls[spKey].sprite_url) return urls[spKey].sprite_url;
      if (b64[spKey]) return b64[spKey];
      return "";
    };

    const multClass = (m) => {
      if (m === 0) return "m0";
      if (m <= 0.25) return "m025";
      if (m < 1) return "m05";
      if (m >= 4) return "m4";
      if (m > 1) return "m2";
      return "m1";
    };

    const roleBadges = [
      ["Fake Out", rc.fake_out],
      ["Tailwind", rc.tailwind],
      ["Trick Room", rc.trick_room],
      [isEs ? "Redirección" : "Redirection", rc.redirection],
      ["Wide Guard", rc.wide_guard],
      ["Intimidate / Pivot", rc.intimidate_or_control],
      [isEs ? "Clima" : "Weather", rc.weather_control],
      [isEs ? "Campo" : "Terrain", rc.terrain_control],
      ["Mega", rc.mega_evolution],
    ]
      .map(([lbl, arr]) => {
        const list = arr || [];
        return `<span class="ta-role-pill ${list.length ? "on" : ""}"><strong>${escapeHtml(lbl)}:</strong> ${list.length ? escapeHtml(list.join(", ")) : "—"}</span>`;
      })
      .join("");

    const alertChips = (summary.defensive_alerts || [])
      .map((a) => `<span class="ta-role-pill warn">${UI_ICONS.alert} ${escapeHtml(a.type)} (${a.weak_count} ${isEs ? "déb." : "weak"})</span>`)
      .join("");
    const gapChips = (summary.offensive_gaps || [])
      .map((g) => `<span class="ta-role-pill warn">${isEs ? "Sin SE:" : "No SE:"} ${escapeHtml(g)}</span>`)
      .join("");

    const cardsHtml = mons
      .map((mon) => {
        const form = useMega && mon.mega ? mon.mega : mon.base;
        const spUrl = getSpriteUrl(form.sprite_key) || getSpriteUrl(mon.species);
        const statRows = STAT_KEYS.map((k) => {
          const val = Number((form.stats_50 || {})[k] || 0);
          const pct = Math.min(100, Math.round((val / 215) * 100));
          const col = k === "spe" ? "#22d3ee" : k === "hp" ? "#4ade80" : "#60a5fa";
          return `<div class="ta-stat-row">
            <span>${STAT_LABELS[k]}</span>
            <strong>${val}</strong>
            <div class="ta-stat-track"><div class="ta-stat-fill" style="width:${pct}%;background:${col}"></div></div>
          </div>`;
        }).join("");
        const movesTxt = (mon.moves || [])
          .map((mv) => `${mv.name} (${mv.type}${mv.is_stab ? " · STAB" : ""})`)
          .join(" · ");
        return `<article class="panel ta-mon-card">
          <div class="ta-mon-head">
            <div class="ta-mon-id">
              ${spUrl ? `<img src="${escapeHtml(spUrl)}" alt="${escapeHtml(form.species)}" />` : ""}
              <div>
                <div class="ta-mon-title">${escapeHtml(form.species)} <span class="muted-xs">· ${escapeHtml(mon.item)}</span></div>
                <div class="ta-mon-sub">${escapeHtml((form.types || []).join(" / "))} · ${escapeHtml(form.ability)} · ${escapeHtml(mon.nature)}</div>
                <div class="muted-xs">${escapeHtml(mon.sp_line)} (${mon.sp_total} SP) · BST ${form.bst}</div>
              </div>
            </div>
            ${mon.has_mega ? `<span class="cyber-pill cyan-pill" style="font-size:10px">${useMega ? "MEGA" : "BASE"}</span>` : ""}
          </div>
          ${statRows}
          <div class="muted-xs" style="border-top:1px solid rgba(148,163,184,0.12);padding-top:5px">${escapeHtml(movesTxt)}</div>
        </article>`;
      })
      .join("");

    const defRows = useMega && summary.defensive_matrix_mega ? summary.defensive_matrix_mega : (d.defensive_matrix || []);
    const monHeaders = mons.map((m) => `<th class="num">${escapeHtml(m.short_label.slice(0, 7))}</th>`).join("");
    const defTableRows = defRows
      .map(
        (r) => `<tr>
          <td><strong>${escapeHtml(r.type)}</strong></td>
          ${(r.multipliers || []).map((m) => `<td class="num"><span class="ta-mult-pill ${multClass(m)}">${m === 0 ? "0×" : `${m}×`}</span></td>`).join("")}
          <td class="num" style="color:${r.weak_count >= 3 ? "#fda4af" : "inherit"}">${r.weak_count}</td>
          <td class="num" style="color:#86efac">${r.resist_count + r.immune_count}</td>
          <td class="num" style="color:${r.net_balance < 0 ? "#fda4af" : r.net_balance >= 2 ? "#86efac" : "#cbd5e1"}">${r.net_balance >= 0 ? "+" : ""}${r.net_balance}</td>
        </tr>`
      )
      .join("");

    const offCells = (d.offensive_matrix || [])
      .map(
        (r) => `<div class="ta-off-cell ${r.coverage_gap ? "gap" : ""}">
          <div style="display:flex;justify-content:space-between;font-weight:700">
            <span>${escapeHtml(r.type)}</span>
            <span style="color:${r.coverage_gap ? "#fda4af" : "#86efac"}">${r.se_mon_count} SE (${r.stab_se_count} STAB)</span>
          </div>
          <div class="muted-xs" style="margin-top:2px">${(r.examples || []).length ? escapeHtml(r.examples.join(", ")) : (isEs ? "Sin cobertura SE" : "Coverage gap")}</div>
        </div>`
      )
      .join("");

    const threatRows = (d.meta_threats || [])
      .map((t) => {
        const spUrl = getSpriteUrl(t.sprite_key) || getSpriteUrl(t.species);
        return `<tr>
          <td>#${t.rank}</td>
          <td>
            <div style="display:flex;align-items:center;gap:6px">
              ${spUrl ? `<img src="${escapeHtml(spUrl)}" width="24" height="24" alt="${escapeHtml(t.species)}" />` : ""}
              <strong>${escapeHtml(t.species)}</strong>
              <span class="muted-xs">${escapeHtml((t.types || []).join("/"))} · ${escapeHtml(t.top_ability || "")}</span>
            </div>
          </td>
          <td class="num">${t.usage_pct}%</td>
          <td class="num">${t.ref_spe}</td>
          <td class="num">${t.outspeeds_count}/6</td>
          <td style="color:${t.threatened_count >= 3 ? "#fda4af" : "#e2e8f0"}">${escapeHtml((t.threatened || []).join(", ") || "—")}</td>
          <td style="color:#86efac">${escapeHtml((t.counters || []).join(", ") || "—")}</td>
        </tr>`;
      })
      .join("");

    container.innerHTML = `
      <div class="panel ta-summary-panel">
        <div class="ta-kpi-row">
          <div>
            <strong style="font-size:15px">${escapeHtml(d.team_name)}</strong>
            <span class="tag-neutral" style="margin-left:6px">${(d.regulation || "reg_md") === "reg_mc" ? "Reg M-C" : "Reg M-D"}</span>
            <span class="muted-xs" style="margin-left:8px">Avg BST ${summary.avg_bst || "—"} · ${isEs ? "Rápido" : "Fastest"}: ${escapeHtml((rc.fastest && rc.fastest.species) || "—")} (${(rc.fastest && rc.fastest.spe) || 0}) · ${isEs ? "Lento" : "Slowest"}: ${escapeHtml((rc.slowest && rc.slowest.species) || "—")} (${(rc.slowest && rc.slowest.spe) || 0})</span>
          </div>
          <button class="btn btn-ghost btn-xs" id="btn-ta-toggle-mega" type="button">
            ${useMega ? (isEs ? "Formas Mega Activas" : "Mega Forms Active") : (isEs ? "Formas Base" : "Base Forms")}
          </button>
        </div>
        <div class="ta-roles-strip">
          ${roleBadges}
          <span class="ta-role-pill on">Protect: ${rc.protect_count || 0}/6</span>
          <span class="ta-role-pill">Phys ${rc.physical_attackers || 0} / Spec ${rc.special_attackers || 0}</span>
          ${alertChips}
          ${gapChips}
        </div>
      </div>

      <div class="ta-roster-grid">${cardsHtml}</div>

      <div class="ta-matrices-grid">
        <div class="panel" style="padding:12px 14px">
          <div class="subhead" style="margin-top:0">${isEs ? "Matriz Defensiva de 18 Tipos (Con Habilidades)" : "Ability-Aware 18-Type Defensive Matrix"}</div>
          <div style="overflow-x:auto">
            <table class="data-table">
              <thead><tr><th>${isEs ? "Tipo" : "Type"}</th>${monHeaders}<th class="num">${isEs ? "Déb" : "Wk"}</th><th class="num">Res/Inm</th><th class="num">${isEs ? "Bal" : "Net"}</th></tr></thead>
              <tbody>${defTableRows}</tbody>
            </table>
          </div>
        </div>
        <div class="panel" style="padding:12px 14px">
          <div class="subhead" style="margin-top:0">${isEs ? `Cobertura Ofensiva STAB & Moves (${summary.offensive_covered_types || 0}/18)` : `Offensive STAB & Move Coverage (${summary.offensive_covered_types || 0}/18)`}</div>
          <div class="ta-off-grid">${offCells}</div>
        </div>
      </div>

      <div class="panel" style="padding:12px 14px">
        <div class="subhead" style="margin-top:0">${isEs ? `Radar de Amenazas Meta (Top ${d.top_n} · ${d.total_meta_teams} equipos DuckDB)` : `Top ${d.top_n} Meta Threat Radar (${d.total_meta_teams} DuckDB teams)`}</div>
        <div style="overflow-x:auto">
          <table class="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>${isEs ? "Amenaza Meta" : "Meta Threat"}</th>
                <th class="num">${isEs ? "Uso" : "Usage"}</th>
                <th class="num">Spe (32 SP)</th>
                <th class="num">${isEs ? "Supera" : "Outspeeds"}</th>
                <th>${isEs ? "Pega SE a tu equipo" : "Hits Your Team SE"}</th>
                <th>${isEs ? "Tus Counters SE" : "Your SE Counters"}</th>
              </tr>
            </thead>
            <tbody>${threatRows}</tbody>
          </table>
        </div>
      </div>
    `;

    if ($("btn-ta-toggle-mega")) {
      $("btn-ta-toggle-mega").onclick = () => {
        state.teamAnalyzer.useMega = !state.teamAnalyzer.useMega;
        renderTeamAnalyzerDashboard();
      };
    }
  }

  async function runTeamAnalyzer() {
    const isEs = state.lang === "es";
    const statusEl = $("ta-status-msg");
    const pillEl = $("ta-meta-pill");
    const rosterId = $("ta-roster-select") ? $("ta-roster-select").value : "";
    const pasteText = $("ta-paste-input") ? $("ta-paste-input").value.trim() : "";
    const teamName = $("ta-paste-name") ? $("ta-paste-name").value.trim() : "";
    const topN = parseInt(($("ta-topn-select") && $("ta-topn-select").value) || "20", 10);
    state.teamAnalyzer.topN = topN;

    if (state.teamAnalyzer.usePaste && !pasteText) {
      if (statusEl) {
        statusEl.textContent = isEs
          ? "Pega un equipo Showdown (66-SP o OTS) antes de analizar."
          : "Paste a Showdown team (66-SP or OTS) before analyzing.";
      }
      return;
    }
    state.teamAnalyzer.loading = true;
    updateTeamAnalyzerControlsUI();
    if (statusEl) statusEl.textContent = isEs ? "Calculando stats Lv.50, 18 tipos y amenazas meta..." : "Computing Lv.50 stats, 18-type matrix & meta threats...";

    try {
      const payload = { top_n: topN };
      if (state.teamAnalyzer.usePaste) {
        payload.paste_text = pasteText;
        if (teamName) payload.team_name = teamName;
      } else if (rosterId) {
        payload.roster_id = rosterId;
      }
      const res = await fetch("/api/team-analyzer/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (statusEl) statusEl.textContent = `Error: ${d.error || "Team analysis failed"}`;
        return;
      }
      state.teamAnalyzer.data = d;
      renderTeamAnalyzerDashboard();
      if (statusEl) {
        statusEl.textContent = isEs
          ? `Análisis listo: ${d.team_name} · ${d.summary.offensive_covered_types}/18 cobertura SE · ${(d.summary.defensive_alerts || []).length} alertas defensivas.`
          : `Analysis ready: ${d.team_name} · ${d.summary.offensive_covered_types}/18 SE coverage · ${(d.summary.defensive_alerts || []).length} defensive alerts.`;
      }
      if (pillEl) {
        pillEl.style.display = "inline-flex";
        pillEl.textContent = `Top ${d.top_n} · Avg BST ${d.summary.avg_bst}`;
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Error: ${String(err)}`;
    } finally {
      state.teamAnalyzer.loading = false;
      updateTeamAnalyzerControlsUI();
    }
  }

  async function downloadTeamAnalyzerHtml() {
    const isEs = state.lang === "es";
    const statusEl = $("ta-status-msg");
    const rosterId = $("ta-roster-select") ? $("ta-roster-select").value : "";
    const pasteText = $("ta-paste-input") ? $("ta-paste-input").value.trim() : "";
    const teamName = $("ta-paste-name") ? $("ta-paste-name").value.trim() : "";
    const topN = parseInt(($("ta-topn-select") && $("ta-topn-select").value) || "20", 10);
    const payload = { kind: "team_analyzer", top_n: topN, lang: state.lang };
    if (state.teamAnalyzer.usePaste) {
      payload.paste_text = pasteText;
      if (teamName) payload.team_name = teamName;
    } else {
      payload.roster_id = rosterId;
    }
    try {
      if (statusEl) statusEl.textContent = isEs ? "Generando HTML móvil offline Base64..." : "Building offline Base64 HTML...";
      const res = await fetch("/api/prep-tools/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (statusEl) statusEl.textContent = `Error: ${d.error || "HTML export failed"}`;
        return;
      }
      const a = document.createElement("a");
      a.href = d.download_url;
      a.download = d.filename || "team_analyzer_mobile.html";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      if (statusEl) {
        statusEl.textContent = isEs
          ? `HTML Offline descargado (${d.filename} · ${d.size_kb} KB).`
          : `Offline HTML downloaded (${d.filename} · ${d.size_kb} KB).`;
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Error: ${String(err)}`;
    }
  }

  function openTeamAnalyzerView(rosterIdOpt) {
    populatePrepRosterSelect();
    const pickId = rosterIdOpt || state.activeTeamRosterId;
    if (pickId && $("ta-roster-select")) {
      const rosters = (state.app && state.app.rosters) || [];
      if (rosters.some((r) => r.roster_id === pickId)) {
        state.teamAnalyzer.usePaste = false;
        $("ta-roster-select").value = pickId;
      }
    }
    setStep("team-analyzer");
    updateTeamAnalyzerControlsUI();
    runTeamAnalyzer();
  }

  if ($("btn-ta-back")) $("btn-ta-back").onclick = () => setStep("home");
  if ($("btn-ta-open-speed")) {
    $("btn-ta-open-speed").onclick = () => {
      const rid = (!state.teamAnalyzer.usePaste && $("ta-roster-select") && $("ta-roster-select").value) || state.activeTeamRosterId;
      if (state.teamAnalyzer.usePaste && $("ta-paste-input") && $("ta-paste-input").value.trim()) {
        state.prep.usePaste = true;
        if ($("prep-paste-input")) $("prep-paste-input").value = $("ta-paste-input").value;
        if ($("prep-paste-name") && $("ta-paste-name")) $("prep-paste-name").value = $("ta-paste-name").value;
        openPrepToolsView("speed_tiers");
        generatePrepToolPreview();
      } else {
        openPrepToolsView("speed_tiers", rid);
      }
    };
  }
  if ($("btn-ta-open-damage")) {
    $("btn-ta-open-damage").onclick = () => {
      const rid = (!state.teamAnalyzer.usePaste && $("ta-roster-select") && $("ta-roster-select").value) || state.activeTeamRosterId;
      if (state.teamAnalyzer.usePaste && $("ta-paste-input") && $("ta-paste-input").value.trim()) {
        state.prep.usePaste = true;
        if ($("prep-paste-input")) $("prep-paste-input").value = $("ta-paste-input").value;
        if ($("prep-paste-name") && $("ta-paste-name")) $("prep-paste-name").value = $("ta-paste-name").value;
        openPrepToolsView("damage_matrix");
        generatePrepToolPreview();
      } else {
        openPrepToolsView("damage_matrix", rid);
      }
    };
  }
  if ($("btn-ta-toggle-paste")) {
    $("btn-ta-toggle-paste").onclick = () => {
      state.teamAnalyzer.usePaste = !state.teamAnalyzer.usePaste;
      updateTeamAnalyzerControlsUI();
    };
  }
  if ($("btn-ta-analyze")) $("btn-ta-analyze").onclick = runTeamAnalyzer;
  if ($("btn-ta-download-html")) $("btn-ta-download-html").onclick = downloadTeamAnalyzerHtml;
  if ($("ta-roster-select")) {
    $("ta-roster-select").onchange = () => {
      if (!state.teamAnalyzer.usePaste) runTeamAnalyzer();
    };
  }
  if ($("ta-topn-select")) {
    $("ta-topn-select").onchange = () => runTeamAnalyzer();
  }

  // -------------------------------------------------------------------------
  // Split DuckDB Own vs. Rival Team Database Explorer (7th Hub CTA Card)
  // -------------------------------------------------------------------------
  state.teamDb = {
    scope: "own",
    archetype: "",
    regulation: "",
    q: "",
    minElo: "",
    rosters: [],
  };

  function openTeamDbView() {
    setStep("team-db");
    refreshTeamDb();
  }

  async function refreshTeamDb() {
    const tdb = state.teamDb;
    const qs = new URLSearchParams();
    if (tdb.scope && tdb.scope !== "all") qs.set("scope", tdb.scope);
    if (tdb.archetype) qs.set("archetype", tdb.archetype);
    if (tdb.regulation) qs.set("regulation", tdb.regulation);
    if (tdb.q) qs.set("q", tdb.q);
    if (tdb.minElo) qs.set("min_elo", tdb.minElo);
    try {
      const res = await fetch(`/api/rosters/search?${qs.toString()}`);
      const data = await res.json();
      if (!res.ok || !data.ok) return;
      tdb.rosters = data.rosters || [];
      if ($("tdb-count-own")) $("tdb-count-own").textContent = String(data.own_count || 0);
      if ($("tdb-count-rival")) $("tdb-count-rival").textContent = String(data.rival_count || 0);
      if ($("tdb-count-all")) $("tdb-count-all").textContent = String(data.total_count || 0);

      // Populate dynamic Archetype & Regulation filter options once/incrementally
      const archSel = $("tdb-filter-arch");
      if (archSel) {
        const curA = archSel.value;
        const isEs = state.lang === "es";
        archSel.innerHTML =
          `<option value="">${isEs ? "Todos los Arquetipos" : "All Archetypes"}</option>` +
          (data.archetypes || []).map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("");
        archSel.value = curA;
      }
      const regSel = $("tdb-filter-reg");
      if (regSel) {
        const curR = regSel.value;
        const isEs = state.lang === "es";
        regSel.innerHTML =
          `<option value="">${isEs ? "Todas las Regulaciones" : "All Regulations"}</option>` +
          (data.regulations || []).map((rg) => `<option value="${escapeHtml(rg)}">${escapeHtml(rg)}</option>`).join("");
        regSel.value = curR;
      }
      renderTeamDbCards();
    } catch (_) {}
  }

  function renderTeamDbCards() {
    const grid = $("tdb-cards-grid");
    if (!grid) return;
    const isEs = state.lang === "es";
    const rows = (state.teamDb && state.teamDb.rosters) || [];
    if (!rows.length) {
      grid.innerHTML = `<div class="panel" style="padding:20px;text-align:center;color:#94a3b8;grid-column:1/-1">
        ${isEs ? "No hay equipos que coincidan con estos filtros en DuckDB." : "No teams match the current DuckDB filters."}
      </div>`;
      return;
    }
    grid.innerHTML = rows
      .map((r) => {
        const isRival = r.team_scope === "rival";
        const scopeBadge = isRival
          ? `<span class="cyber-pill gold-pill">${isEs ? "Rival" : "Rival"}</span>`
          : `<span class="cyber-pill cyan-pill">${isEs ? "Propio" : "Own"}</span>`;
        const eloBadge =
          r.source_type === "showdown_ladder"
            ? `<span class="tdb-elo-chip">${escapeHtml(r.source_legend || "Showdown Ladder")}</span>`
            : "";
        const isExpanded = state.tdbExpandedIds && state.tdbExpandedIds.has(r.roster_id);
        const monsData = r.species_sprites || [];
        const spritesHtml = renderGraphicalMonStripHtml(monsData, {
          toggleAttr: `data-tdb-toggle-sets="${escapeHtml(r.roster_id)}"`,
        });
        const expandedSheetHtml = isExpanded ? renderGraphicalOtsSheetHtml(monsData, isEs) : "";
        return `<article class="panel tdb-card ${isRival ? "is-rival" : "is-own"}" data-tdb-rid="${escapeHtml(r.roster_id)}">
          <div class="tdb-card-head">
            <div>
              <div class="tdb-card-title">${escapeHtml(r.display_name || r.roster_id)}</div>
              <div class="tdb-meta-chips">
                ${scopeBadge}
                <span class="tag-neutral">${escapeHtml(r.archetype || "Balance")}</span>
                <span class="tag-neutral">${escapeHtml(r.regulation || "Reg M-D")}</span>
                ${eloBadge}
              </div>
            </div>
            <button class="btn btn-ghost btn-xs tdb-del-btn" type="button" data-tdb-del="${escapeHtml(r.roster_id)}" title="${isEs ? "Eliminar de DuckDB" : "Delete from DuckDB"}">${UI_ICONS.close}</button>
          </div>
          ${spritesHtml}
          ${expandedSheetHtml}
          <div class="tdb-card-actions">
            <button class="btn ${isExpanded ? "btn-greatball" : "btn-ghost"} btn-xs" type="button" data-tdb-toggle-sets="${escapeHtml(r.roster_id)}">
              ${isExpanded ? (isEs ? "▲ Ocultar Sets" : "▲ Hide Sets") : (isEs ? "Sets & Moves" : "Sets & Moves")}
            </button>
            <button class="btn btn-ghost btn-xs" type="button" data-tdb-flip="${escapeHtml(r.roster_id)}" data-tdb-next-scope="${isRival ? "own" : "rival"}">
              ${isRival ? (isEs ? "Mover a Propios" : "Move to Own") : (isEs ? "Mover a Rivales" : "Move to Rivals")}
            </button>
            <button class="btn btn-ghost btn-xs" type="button" data-tdb-copy="${escapeHtml(r.roster_id)}">${isEs ? "Copiar" : "Copy"}</button>
            <button class="btn btn-ghost btn-xs" type="button" data-tdb-prep="${escapeHtml(r.roster_id)}">Prep</button>
            <button class="btn btn-ghost btn-xs" type="button" data-tdb-ta="${escapeHtml(r.roster_id)}">${isEs ? "Equipo" : "Analyze"}</button>
            <button class="btn btn-gold btn-xs" type="button" data-tdb-ll="${escapeHtml(r.roster_id)}" data-tdb-side="${isRival ? "t2" : "t1"}">
              ${isRival ? "Lead Lab (Rival)" : "Lead Lab (T1)"}
            </button>
          </div>
        </article>`;
      })
      .join("");

    grid.querySelectorAll("[data-tdb-toggle-sets]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rid = btn.dataset.tdbToggleSets;
        if (!rid) return;
        if (state.tdbExpandedIds.has(rid)) state.tdbExpandedIds.delete(rid);
        else state.tdbExpandedIds.add(rid);
        renderTeamDbCards();
      });
    });

    grid.querySelectorAll("[data-tdb-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const rid = btn.dataset.tdbDel;
        const res = await fetch("/api/rosters/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ roster_id: rid }),
        });
        const d = await res.json();
        if (res.ok && d.rosters) {
          if (state.app) state.app.rosters = d.rosters;
          populateLeadLabRosterSelects();
          populatePrepRosterSelect();
          refreshTeamDb();
        }
      });
    });

    grid.querySelectorAll("[data-tdb-flip]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const rid = btn.dataset.tdbFlip;
        const nextScope = btn.dataset.tdbNextScope;
        const res = await fetch("/api/rosters/update-meta", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ roster_id: rid, team_scope: nextScope }),
        });
        const d = await res.json();
        if (res.ok && d.rosters) {
          if (state.app) state.app.rosters = d.rosters;
          populateLeadLabRosterSelects();
          refreshTeamDb();
        }
      });
    });

    grid.querySelectorAll("[data-tdb-copy]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const row = rows.find((x) => x.roster_id === btn.dataset.tdbCopy);
        if (!row) return;
        try {
          await navigator.clipboard.writeText(row.paste_text || "");
          btn.innerHTML = `${UI_ICONS.check} ${isEs ? "Copiado" : "Copied"}`;
          setTimeout(() => { btn.textContent = isEs ? "Copiar" : "Copy"; }, 1200);
        } catch (_) {}
      });
    });

    grid.querySelectorAll("[data-tdb-prep]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rid = btn.dataset.tdbPrep;
        openPrepToolsView("speed_tiers");
        if ($("prep-roster-select")) {
          $("prep-roster-select").value = rid;
          state.prep.usePaste = false;
          updatePrepControlsUI();
          generatePrepToolPreview();
        }
      });
    });

    grid.querySelectorAll("[data-tdb-ta]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rid = btn.dataset.tdbTa;
        if (rid) openTeamAnalyzerView(rid);
      });
    });

    grid.querySelectorAll("[data-tdb-ll]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rid = btn.dataset.tdbLl;
        const side = btn.dataset.tdbSide || "t1";
        openLeadLabView();
        if (side === "t2") {
          state.leadLab.t2Mode = "full";
          state.leadLab.t2UsePaste = false;
          if ($("ll-t2-roster-select")) $("ll-t2-roster-select").value = rid;
        } else {
          state.leadLab.t1UsePaste = false;
          if ($("ll-t1-roster-select")) $("ll-t1-roster-select").value = rid;
        }
        updateLeadLabControlsUI();
        renderLeadLabRosterPreview(side);
        scheduleLeadLabCacheLookup(0);
      });
    });
  }

  if ($("btn-go-home")) $("btn-go-home").onclick = () => setStep("home");
  if ($("nav-hub-speed")) $("nav-hub-speed").onclick = () => openPrepToolsView("speed_tiers");
  if ($("nav-hub-damage")) $("nav-hub-damage").onclick = () => openPrepToolsView("damage_matrix");
  if ($("nav-hub-bo3")) $("nav-hub-bo3").onclick = () => openBo3CoachView();
  if ($("nav-hub-lead-lab")) $("nav-hub-lead-lab").onclick = () => openLeadLabView();
  if ($("nav-hub-analytics")) $("nav-hub-analytics").onclick = () => openAnalyticsView();
  if ($("nav-hub-team-analyzer")) $("nav-hub-team-analyzer").onclick = () => openTeamAnalyzerView();
  if ($("nav-hub-team-db")) $("nav-hub-team-db").onclick = () => openTeamDbView();

  if ($("cta-card-speed")) $("cta-card-speed").onclick = () => openPrepToolsView("speed_tiers");
  if ($("cta-card-damage")) $("cta-card-damage").onclick = () => openPrepToolsView("damage_matrix");
  if ($("cta-card-bo3")) $("cta-card-bo3").onclick = () => openBo3CoachView();
  if ($("cta-card-lead-lab")) $("cta-card-lead-lab").onclick = () => openLeadLabView();
  if ($("cta-card-analytics")) $("cta-card-analytics").onclick = () => openAnalyticsView();
  if ($("cta-card-team-analyzer")) $("cta-card-team-analyzer").onclick = () => openTeamAnalyzerView();
  if ($("cta-card-team-db")) $("cta-card-team-db").onclick = () => openTeamDbView();
  if ($("btn-tdb-back")) $("btn-tdb-back").onclick = () => setStep("home");

  if ($("btn-tdb-toggle-import")) {
    $("btn-tdb-toggle-import").onclick = () => {
      const dr = $("tdb-import-drawer");
      if (dr) dr.style.display = dr.style.display === "none" ? "block" : "none";
    };
  }
  if ($("btn-tdb-close-import")) {
    $("btn-tdb-close-import").onclick = () => {
      const dr = $("tdb-import-drawer");
      if (dr) dr.style.display = "none";
    };
  }
  if ($("btn-tdb-save-import")) {
    $("btn-tdb-save-import").onclick = async () => {
      const paste = ($("tdb-imp-paste") && $("tdb-imp-paste").value.trim()) || "";
      const scope = ($("tdb-imp-scope") && $("tdb-imp-scope").value) || "own";
      const dname = ($("tdb-imp-name") && $("tdb-imp-name").value.trim()) || "";
      const reg = ($("tdb-imp-reg") && $("tdb-imp-reg").value) || "Reg M-D";
      const arch = ($("tdb-imp-arch") && $("tdb-imp-arch").value) || "";
      const eloRaw = ($("tdb-imp-elo") && $("tdb-imp-elo").value.trim()) || "";
      const stEl = $("tdb-imp-status");
      if (!paste) {
        if (stEl) stEl.textContent = state.lang === "es" ? "Pega un Showdown Paste válido." : "Paste a valid Showdown team first.";
        return;
      }
      const rid = `${scope}_${Date.now().toString(36)}`;
      const res = await fetch("/api/rosters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          roster_id: rid,
          display_name: dname || (scope === "rival" ? "Opponent Team" : "My Team"),
          trainer_hint: scope === "rival" ? "opponent" : "trainer_1",
          paste_text: paste,
          team_scope: scope,
          archetype: arch,
          regulation: reg,
          source_type: scope === "rival" ? "showdown_ladder" : "personal",
          opponent_elo: eloRaw ? parseInt(eloRaw, 10) : null,
        }),
      });
      const d = await res.json();
      if (!res.ok || d.error) {
        if (stEl) stEl.textContent = `Error: ${d.error || "Save failed"}`;
        return;
      }
      if (state.app && d.rosters) state.app.rosters = d.rosters;
      if ($("tdb-imp-paste")) $("tdb-imp-paste").value = "";
      if ($("tdb-imp-name")) $("tdb-imp-name").value = "";
      if ($("tdb-import-drawer")) $("tdb-import-drawer").style.display = "none";
      populateLeadLabRosterSelects();
      populatePrepRosterSelect();
      refreshTeamDb();
    };
  }
  document.querySelectorAll("#tdb-scope-tabs [data-tdb-scope]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#tdb-scope-tabs [data-tdb-scope]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.teamDb.scope = btn.dataset.tdbScope || "own";
      refreshTeamDb();
    });
  });
  if ($("tdb-search-input")) {
    $("tdb-search-input").addEventListener("input", () => {
      state.teamDb.q = $("tdb-search-input").value.trim();
      refreshTeamDb();
    });
  }
  if ($("tdb-filter-arch")) {
    $("tdb-filter-arch").addEventListener("change", () => {
      state.teamDb.archetype = $("tdb-filter-arch").value;
      refreshTeamDb();
    });
  }
  if ($("tdb-filter-reg")) {
    $("tdb-filter-reg").addEventListener("change", () => {
      state.teamDb.regulation = $("tdb-filter-reg").value;
      refreshTeamDb();
    });
  }
  if ($("tdb-filter-elo")) {
    $("tdb-filter-elo").addEventListener("input", () => {
      state.teamDb.minElo = $("tdb-filter-elo").value.trim();
      refreshTeamDb();
    });
  }

  // -------------------------------------------------------------------------
  // Factored 90×90 Turn-1 Lead & Bring Lab Controller
  // -------------------------------------------------------------------------
  function scoreCellBg(score) {
    const v = Math.max(-1.2, Math.min(1.2, Number(score || 0)));
    if (v >= 0.08) {
      const a = Math.min(0.62, 0.14 + (v / 1.2) * 0.48);
      return `rgba(34, 197, 94, ${a.toFixed(2)})`;
    }
    if (v <= -0.08) {
      const a = Math.min(0.62, 0.14 + (-v / 1.2) * 0.48);
      return `rgba(244, 63, 94, ${a.toFixed(2)})`;
    }
    return "rgba(100, 116, 139, 0.18)";
  }

  function scoreTextColor(score) {
    const v = Number(score || 0);
    if (v >= 0.08) return "#bbf7d0";
    if (v <= -0.08) return "#fecdd3";
    return "#cbd5e1";
  }

  function miniSpriteImg(spName, spritesMap) {
    const rec = spritesMap && spritesMap[spName];
    const url = rec && rec.sprite_url;
    if (!url) return "";
    return `<img class="ll-mini-spr" src="${escapeHtml(url)}" alt="${escapeHtml(spName)}" title="${escapeHtml(spName)}" loading="lazy" />`;
  }

  function renderLeadLabRosterPreview(side) {
    const sel = $(`ll-${side}-roster-select`);
    const box = $(`ll-${side}-preview`);
    if (!sel || !box) return;
    const isEs = state.lang === "es";
    const rosters = (state.app && state.app.rosters) || [];
    const found = rosters.find((r) => r.roster_id === sel.value);
    const mons = (found && (found.species_sprites || found.pokemon)) || [];
    if (!mons.length) {
      box.innerHTML = "";
      return;
    }
    const isOpen = Boolean(state.leadLab.expandedSets && state.leadLab.expandedSets[side]);
    const stripHtml = renderGraphicalMonStripHtml(mons, {
      toggleAttr: `data-ll-toggle-sets="${side}"`,
    });
    const toolbarHtml = `<div class="gfx-ots-toolbar">
      <span>${isEs ? "Click en cualquier Pokémon para ver objeto, habilidad y 4 movimientos" : "Click any Pokémon tile to inspect item, ability & 4 moves"}</span>
      <button type="button" class="btn ${isOpen ? "btn-greatball" : "btn-ghost"} btn-xs" data-ll-toggle-sets="${side}">
        ${isOpen ? (isEs ? "▲ Ocultar Sets" : "▲ Hide Sets") : (isEs ? "Ver Sets" : "View Sets")}
      </button>
    </div>`;
    const sheetHtml = isOpen ? renderGraphicalOtsSheetHtml(mons, isEs) : "";
    box.innerHTML = stripHtml + toolbarHtml + sheetHtml;
    box.querySelectorAll(`[data-ll-toggle-sets="${side}"]`).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.leadLab.expandedSets[side] = !state.leadLab.expandedSets[side];
        renderLeadLabRosterPreview(side);
      });
    });
  }

  function populateLeadLabRosterSelects() {
    const rosters = (state.app && state.app.rosters) || [];
    const ownRows = rosters.filter((r) => (r.team_scope || "own") !== "rival");
    const rivalRows = rosters.filter((r) => (r.team_scope || "own") === "rival");
    const isEs = state.lang === "es";

    const buildGroupedOptions = (primaryList, secondaryList, primaryLbl, secondaryLbl) => {
      const mkOpts = (arr) =>
        arr
          .map(
            (r) =>
              `<option value="${escapeHtml(r.roster_id)}">${escapeHtml(r.display_name || r.roster_id)}${
                r.archetype ? ` [${escapeHtml(r.archetype)}]` : ""
              }</option>`
          )
          .join("");
      let htmlOut = "";
      if (primaryList.length) htmlOut += `<optgroup label="${escapeHtml(primaryLbl)}">${mkOpts(primaryList)}</optgroup>`;
      if (secondaryList.length) htmlOut += `<optgroup label="${escapeHtml(secondaryLbl)}">${mkOpts(secondaryList)}</optgroup>`;
      return htmlOut;
    };

    ["t1", "t2"].forEach((side) => {
      const sel = $(`ll-${side}-roster-select`);
      if (!sel) return;
      const prev = sel.value;
      if (!rosters.length) {
        sel.innerHTML = `<option value="">${isEs ? "(Sin equipos DuckDB)" : "(No DuckDB rosters)"}</option>`;
        return;
      }
      const isT1 = side === "t1";
      sel.innerHTML = isT1
        ? buildGroupedOptions(
            ownRows,
            rivalRows,
            isEs ? "Mis Equipos" : "Own Teams",
            isEs ? "Equipos Rivales" : "Rival Teams"
          )
        : buildGroupedOptions(
            rivalRows,
            ownRows,
            isEs ? "Equipos Rivales (Showdown / Scout)" : "Rival Teams (Showdown / Scout)",
            isEs ? "Mis Equipos" : "Own Teams"
          );
      if (prev && rosters.some((r) => r.roster_id === prev)) {
        sel.value = prev;
      } else if (isT1 && state.activeTeamRosterId && rosters.some((r) => r.roster_id === state.activeTeamRosterId)) {
        sel.value = state.activeTeamRosterId;
      } else if (isT1 && ownRows.length) {
        sel.value = ownRows[0].roster_id;
      } else if (!isT1 && rivalRows.length) {
        sel.value = rivalRows[0].roster_id;
      } else {
        sel.value = rosters[0].roster_id;
      }
      renderLeadLabRosterPreview(side);
    });
  }

  function updateLeadLabControlsUI() {
    const isEs = state.lang === "es";
    const ll = state.leadLab;
    if ($("ll-t1-paste-drawer")) $("ll-t1-paste-drawer").style.display = ll.t1UsePaste ? "block" : "none";
    if ($("ll-t1-roster-select")) $("ll-t1-roster-select").style.display = ll.t1UsePaste ? "none" : "block";
    if ($("ll-t1-preview")) $("ll-t1-preview").style.display = ll.t1UsePaste ? "none" : "flex";
    if ($("btn-ll-t1-paste")) {
      $("btn-ll-t1-paste").textContent = ll.t1UsePaste
        ? (isEs ? "Usar DuckDB" : "Use Saved Roster")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }

    const isScout = ll.t2Mode === "scout";
    if ($("btn-ll-t2-mode-full")) $("btn-ll-t2-mode-full").classList.toggle("active", !isScout);
    if ($("btn-ll-t2-mode-scout")) $("btn-ll-t2-mode-scout").classList.toggle("active", isScout);
    if ($("ll-t2-full-box")) $("ll-t2-full-box").style.display = isScout ? "none" : "block";
    if ($("ll-t2-scout-box")) $("ll-t2-scout-box").style.display = isScout ? "block" : "none";

    if ($("ll-t2-paste-drawer")) $("ll-t2-paste-drawer").style.display = ll.t2UsePaste ? "block" : "none";
    if ($("ll-t2-roster-select")) $("ll-t2-roster-select").style.display = ll.t2UsePaste ? "none" : "block";
    if ($("ll-t2-preview")) $("ll-t2-preview").style.display = ll.t2UsePaste ? "none" : "flex";
    if ($("btn-ll-t2-paste")) {
      $("btn-ll-t2-paste").textContent = ll.t2UsePaste
        ? (isEs ? "Usar DuckDB" : "Use Saved Roster")
        : (isEs ? "Pegar 66-SP" : "Paste 66-SP");
    }

    if ($("btn-ll-t2-solve-sp")) $("btn-ll-t2-solve-sp").disabled = ll.scoutReplays.length === 0;
    if ($("btn-ll-launch")) $("btn-ll-launch").disabled = ll.running;
    if ($("btn-ll-cancel")) {
      $("btn-ll-cancel").disabled = !ll.running;
      $("btn-ll-cancel").style.display = "inline-flex";
    }
    if ($("btn-ll-cancel-bar")) {
      $("btn-ll-cancel-bar").style.display = ll.running ? "inline-flex" : "none";
      $("btn-ll-cancel-bar").disabled = !ll.running;
    }
    if ($("lbl-ll-launch")) {
      $("lbl-ll-launch").textContent = ll.running
        ? (isEs ? "Simulando..." : "Simulating...")
        : (isEs ? "Simular 90×90 Leads →" : "Simulate 90×90 Leads →");
    }
  }

  function renderLeadLabClampedSpPanel() {
    const panel = $("ll-t2-clamped-panel");
    const list = $("ll-t2-clamped-list");
    const inf = state.leadLab.t2Inference;
    if (!panel || !list) return;
    if (!inf || !inf.pokemon || !inf.pokemon.length) {
      panel.style.display = "none";
      return;
    }
    const isEs = state.lang === "es";
    panel.style.display = "block";
    if ($("ll-t2-solver-badge")) {
      const gLbl = inf.games_pooled > 1 ? `Bo3 (${inf.games_pooled}G)` : "Bo1";
      $("ll-t2-solver-badge").textContent = inf.closed_sheet_inferred
        ? (isEs ? `${gLbl} · Sin OTS` : `${gLbl} · Closed-Sheet`)
        : `${gLbl} · OTS 66-SP`;
    }
    if ($("ll-t2-solver-sub")) {
      $("ll-t2-solver-sub").textContent = `${inf.total_smogon_calcs} calcs · ${inf.elapsed_ms}ms`;
    }
    list.innerHTML = inf.pokemon
      .map((m, mIdx) => {
        const spObj = state.leadLab.t2UserSpreads[m.base_species] || Object.assign({}, m.default_spread);
        state.leadLab.t2UserSpreads[m.base_species] = spObj;
        const totSp = STAT_KEYS.reduce((a, k) => a + Number(spObj[k] || 0), 0);
        const remSp = 66 - totSp;
        const budCls = remSp === 0 ? "ok" : "warn";
        const budTxt = remSp === 0 ? "66 / 66 SP" : `${totSp}/66`;

        const rowsHtml = STAT_KEYS.map((sk) => {
          const b = (m.bounds && m.bounds[sk]) || { min_sp: 0, max_sp: 32, locked: false, status: "unobserved", evidence: [] };
          const curVal = Number(spObj[sk] || 0);
          const l50 = calcChampionsL50Stat(sk, (m.base_stats || {})[sk], curVal, m.nature);
          const pillTxt = b.locked ? `LOCK ${b.min_sp}` : b.status === "bounded" ? `${b.min_sp}..${b.max_sp}` : (isEs ? "Libre" : "Open");
          const leftPct = (b.min_sp / 32.0) * 100.0;
          const widthPct = b.locked ? 4.0 : Math.max(3.0, ((b.max_sp - b.min_sp) / 32.0) * 100.0);
          return `<div class="sp-stat-row">
            <span class="sp-stat-lbl">${STAT_LABELS[sk]}</span>
            <span class="sp-bound-pill ${b.status}">${escapeHtml(pillTxt)}</span>
            <div class="sp-slider-wrap">
              <div class="sp-track-bg">
                <div class="sp-track-feasible ${b.locked ? "pinned" : ""}" style="left:${leftPct.toFixed(1)}%;width:${Math.min(100 - leftPct, widthPct).toFixed(1)}%"></div>
              </div>
              <input type="range" class="sp-range ll-sp-range"
                min="0" max="32" step="1" value="${curVal}"
                data-mon-idx="${mIdx}" data-species="${escapeHtml(m.base_species)}" data-stat="${sk}"
                data-min-sp="${b.min_sp}" data-max-sp="${b.max_sp}"
                ${b.locked ? "disabled" : ""} />
            </div>
            <span class="sp-val-cell" id="ll-sp-val-${mIdx}-${sk}">${curVal} SP</span>
            <span class="sp-l50-cell" id="ll-sp-l50-${mIdx}-${sk}">(${l50})</span>
          </div>`;
        }).join("");

        return `<div class="sp-mon-card">
          <div class="sp-mon-head">
            <div class="sp-mon-head-left">
              ${spritePairHtml(m.sprite_url, m.item_sprite_url, m.base_species, m.item)}
              <div class="ots-row-info">
                <div class="ots-row-name">${escapeHtml(m.base_species)} <span class="muted-xs">· ${escapeHtml(m.nature || "")}</span></div>
                <div class="ots-row-sub">${escapeHtml(m.item || "No Item")} · ${escapeHtml(m.ability || "")}</div>
              </div>
            </div>
            <span class="sp-budget-pill ${budCls}" id="ll-sp-budget-${mIdx}">${budTxt}</span>
          </div>
          <div class="sp-rows">${rowsHtml}</div>
        </div>`;
      })
      .join("");

    list.querySelectorAll(".ll-sp-range").forEach((inp) => {
      inp.addEventListener("input", () => {
        const mIdx = parseInt(inp.dataset.monIdx, 10);
        const spName = inp.dataset.species;
        const sk = inp.dataset.stat;
        const minSp = parseInt(inp.dataset.minSp, 10);
        const maxSp = parseInt(inp.dataset.maxSp, 10);
        const mon = state.leadLab.t2Inference.pokemon[mIdx];
        const curObj = state.leadLab.t2UserSpreads[spName];
        if (!mon || !curObj) return;
        const rawV = parseInt(inp.value, 10);
        applyClamped66SpSliderMove(list, ".ll-sp-range", "ll-sp", mIdx, mon, curObj, sk, rawV, minSp, maxSp);
      });
    });
  }

  function renderLeadLabHeatmapSkeleton(meta) {
    const container = $("ll-heatmap-container");
    if (!container || !meta) return;
    const spr = meta.sprites || {};
    const t1Leads = meta.t1_leads || [];
    const t2Leads = meta.t2_leads || [];

    const hdrCols = t2Leads
      .map(
        (pair, j) =>
          `<th title="T2 Lead #${j + 1}: ${escapeHtml(pair[0])} + ${escapeHtml(pair[1])}">
            <div class="ll-hm-spr-pair">${miniSpriteImg(pair[0], spr)}${miniSpriteImg(pair[1], spr)}</div>
            <div>${escapeHtml(pair[0].slice(0, 6))}/${escapeHtml(pair[1].slice(0, 6))}</div>
          </th>`
      )
      .join("");

    const bodyRows = t1Leads
      .map((pair1, i) => {
        const cells = t2Leads
          .map(
            (_, j) =>
              `<td class="ll-hm-cell" id="ll-cell-${i}-${j}" data-l1="${i}" data-l2="${j}">·</td>`
          )
          .join("");
        return `<tr>
          <th class="ll-hm-row-hdr" title="T1 Lead #${i + 1}: ${escapeHtml(pair1[0])} + ${escapeHtml(pair1[1])}">
            <span class="ll-hm-spr-pair">${miniSpriteImg(pair1[0], spr)}${miniSpriteImg(pair1[1], spr)}</span>
            <span>${escapeHtml(pair1[0])} + ${escapeHtml(pair1[1])}</span>
          </th>
          ${cells}
        </tr>`;
      })
      .join("");

    container.innerHTML = `<table class="ll-hm-table">
      <thead><tr><th class="ll-hm-row-hdr">T1 Leads \\ T2 Leads</th>${hdrCols}</tr></thead>
      <tbody>${bodyRows}</tbody>
    </table>`;

    container.querySelectorAll(".ll-hm-cell").forEach((td) => {
      td.addEventListener("click", () => {
        if (!state.leadLab.result) return;
        const l1 = parseInt(td.dataset.l1, 10);
        const l2 = parseInt(td.dataset.l2, 10);
        selectLeadLabCell(l1, l2);
      });
    });
  }

  function updateLeadLabHeatmapCell(cellEv) {
    const td = $(`ll-cell-${cellEv.lead_1_idx}-${cellEv.lead_2_idx}`);
    if (!td) return;
    const sc = Number(cellEv.score || 0);
    td.textContent = (sc >= 0 ? "+" : "") + sc.toFixed(2);
    td.style.background = scoreCellBg(sc);
    td.style.color = scoreTextColor(sc);
    td.classList.add("ready");
    td.title = `v*=${sc >= 0 ? "+" : ""}${sc.toFixed(3)} | T1 Back: ${(cellEv.best_t1_bench || []).join(" + ")} | ${cellEv.t1_opening || ""}`;
  }

  function renderLeadLabPodium(res, opts) {
    const grid = $("ll-podium-grid");
    const t1List = $("ll-t1-podium-list");
    const t2List = $("ll-t2-counter-list");
    if (!grid || !t1List || !t2List || !res) return;
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const spr = res.sprites || {};
    grid.style.display = "grid";

    const llBetaHost = $("ll-beta-bar");
    if (llBetaHost) {
      if (opts && opts.preserveBetaBar && llBetaHost.querySelector(".qre-beta-slider")) {
        syncQreBetaBarInPlace(llBetaHost, state.qreBeta);
      } else {
        llBetaHost.innerHTML = renderQreBetaControlHtml("lead-lab");
        bindQreBetaControl(llBetaHost, (evOpts) => {
          renderLeadLabPodium(res, { preserveBetaBar: !!(evOpts && evOpts.fromDrag) });
          if (state.turnResults[state.currentTurn]) {
            renderTurnPanel(state.turnResults[state.currentTurn]);
          }
        });
      }
    }

    const llLiveQre = getLeadLabLiveQre(res);
    const gv = Number(res.global_game_value || 0);
    if ($("ll-global-value-pill")) {
      const valPrefix = isSci ? "Nash v*" : (isEs ? "Ventaja" : "Edge");
      $("ll-global-value-pill").textContent = `${valPrefix} = ${gv >= 0 ? "+" : ""}${gv.toFixed(isSci ? 3 : 2)}`;
    }
    if ($("ll-modes-meta-pill")) {
      $("ll-modes-meta-pill").textContent = `${Number(res.total_modes_evaluated || 0).toLocaleString()} ${isEs ? "modos" : "modes"} · ${res.elapsed_s}s`;
    }

    const mixLbl = isSci ? "Nash" : "Mix";
    const humLbl = isSci ? "QRE" : (isEs ? "Hum." : "Hum.");
    const scoreLbl = isSci ? "EV" : (isEs ? "Vent." : "Score");

    t1List.innerHTML = (res.trainer_1_top_brings || [])
      .slice(0, 8)
      .map((b) => {
        const nashPct = (Number(b.nash_weight || 0) * 100).toFixed(1);
        const liveQ =
          llLiveQre && typeof b.mode_idx === "number" && b.mode_idx < llLiveQre.p.length
            ? llLiveQre.p[b.mode_idx] * 100.0
            : Number(b.qre_weight || 0) * 100.0;
        const ev = Number(b.ev_vs_opp_nash || 0);
        const fl = Number(b.worst_case_floor || 0);
        return `<div class="ll-bring-row ${b.nash_weight > 0.01 ? "top-nash" : ""}" data-jump-l1="${b.lead_idx}" data-jump-b1="${b.bench_idx}">
          <div class="ll-bring-left">
            <span class="ll-rank-num">#${b.rank}</span>
            <div class="ll-squad-pair">
              <div class="ll-lead-line">
                ${miniSpriteImg(b.lead_species[0], spr)}${miniSpriteImg(b.lead_species[1], spr)}
                <span>${escapeHtml(b.lead_species[0])} + ${escapeHtml(b.lead_species[1])}</span>
              </div>
              <div class="ll-bench-line">
                <span>${isEs ? "Banca:" : "Back:"}</span>
                ${miniSpriteImg(b.bench_species[0], spr)}${miniSpriteImg(b.bench_species[1], spr)}
                <span>${escapeHtml(b.bench_species[0])} + ${escapeHtml(b.bench_species[1])}</span>
              </div>
            </div>
          </div>
          <div class="ll-bring-metrics">
            <div class="ll-metric-pill nash"><small>${mixLbl}</small><strong>${nashPct}%</strong></div>
            <div class="ll-metric-pill"><small>${humLbl}</small><strong>${liveQ.toFixed(1)}%</strong></div>
            <div class="ll-metric-pill ${ev >= 0 ? "pos" : "neg"}"><small>${scoreLbl}</small><strong>${ev >= 0 ? "+" : ""}${ev.toFixed(2)}</strong></div>
            <div class="ll-metric-pill ${fl >= 0 ? "pos" : "neg"}"><small>${isEs ? "Piso" : "Floor"}</small><strong>${fl >= 0 ? "+" : ""}${fl.toFixed(2)}</strong></div>
          </div>
        </div>`;
      })
      .join("");

    t1List.querySelectorAll(".ll-bring-row").forEach((row) => {
      row.addEventListener("click", () => {
        const l1 = parseInt(row.dataset.jumpL1, 10);
        const b1 = parseInt(row.dataset.jumpB1, 10);
        const oppTop = (res.trainer_2_top_brings && res.trainer_2_top_brings[0]) || { lead_idx: 0, bench_idx: 0 };
        selectLeadLabCell(l1, oppTop.lead_idx, b1, oppTop.bench_idx);
      });
    });

    t2List.innerHTML = (res.trainer_2_top_brings || [])
      .slice(0, 6)
      .map((o) => {
        const oppPct = (Number(o.opp_nash_weight || 0) * 100).toFixed(1);
        const oppLiveQ =
          llLiveQre && typeof o.mode_idx === "number" && o.mode_idx < llLiveQre.q.length
            ? llLiveQre.q[o.mode_idx] * 100.0
            : Number(o.opp_qre_weight || 0) * 100.0;
        const cScore = Number(o.best_counter_score || 0);
        const counterMode = (res.modes_t1 || [])[o.best_counter_mode_idx];
        const cL1 = counterMode ? counterMode.lead_idx : 0;
        const cB1 = counterMode ? counterMode.bench_idx : 0;
        return `<div class="ll-bring-row" data-jump-l1="${cL1}" data-jump-l2="${o.lead_idx}" data-jump-b1="${cB1}" data-jump-b2="${o.bench_idx}">
          <div class="ll-bring-left">
            <span class="ll-rank-num">#${o.rank}</span>
            <div class="ll-squad-pair">
              <div class="ll-lead-line">
                ${miniSpriteImg(o.lead_species[0], spr)}${miniSpriteImg(o.lead_species[1], spr)}
                <span>${escapeHtml(o.lead_species[0])} + ${escapeHtml(o.lead_species[1])}</span>
                <span class="muted-xs">(${mixLbl} ${oppPct}% · ${humLbl} ${oppLiveQ.toFixed(1)}%)</span>
              </div>
              <div class="ll-bench-line">
                <strong style="color:#67e8f9">${isEs ? "Tu Counter:" : "Counter:"}</strong>
                ${miniSpriteImg(o.best_counter_lead[0], spr)}${miniSpriteImg(o.best_counter_lead[1], spr)}
                <span>${escapeHtml(o.best_counter_lead[0])} + ${escapeHtml(o.best_counter_lead[1])}</span>
                <span class="muted-xs">[${escapeHtml(o.best_counter_bench.join(" / "))}]</span>
              </div>
            </div>
          </div>
          <div class="ll-bring-metrics">
            <div class="ll-metric-pill ${cScore >= 0 ? "pos" : "neg"}"><small>Counter</small><strong>${cScore >= 0 ? "+" : ""}${cScore.toFixed(2)}</strong></div>
          </div>
        </div>`;
      })
      .join("");

    t2List.querySelectorAll(".ll-bring-row").forEach((row) => {
      row.addEventListener("click", () => {
        selectLeadLabCell(
          parseInt(row.dataset.jumpL1, 10),
          parseInt(row.dataset.jumpL2, 10),
          parseInt(row.dataset.jumpB1, 10),
          parseInt(row.dataset.jumpB2, 10)
        );
      });
    });

    renderLeadLabPlaybook();
  }

  function _collectUniqueTopLeads(brings, maxCount) {
    const out = [];
    const seen = new Set();
    for (const b of brings || []) {
      const lIdx = Number(b.lead_idx);
      if (seen.has(lIdx)) continue;
      seen.add(lIdx);
      out.push(b);
      if (out.length >= (maxCount || 5)) break;
    }
    return out;
  }

  function _getActivePlaybookPairs() {
    const res = state.leadLab.result;
    if (!res || !res.heatmap_cells || !res.heatmap_cells.length) return { mode: "by_mine", anchors: [], selectedAnchor: null, pairs: [] };
    const mode = state.leadLab.playbookMode || "by_mine";
    const ownTop = _collectUniqueTopLeads(res.trainer_1_top_brings, 5);
    const oppTop = _collectUniqueTopLeads(res.trainer_2_top_brings, 6);
    if (!ownTop.length || !oppTop.length) return { mode, anchors: [], selectedAnchor: null, pairs: [] };

    const anchors = mode === "by_mine" ? ownTop : oppTop;
    let selIdx = state.leadLab.playbookSelectedIdx;
    if (selIdx === null || !anchors.some((a) => Number(a.lead_idx) === Number(selIdx))) {
      selIdx = Number(anchors[0].lead_idx);
      state.leadLab.playbookSelectedIdx = selIdx;
    }
    const selectedAnchor = anchors.find((a) => Number(a.lead_idx) === Number(selIdx)) || anchors[0];
    const targets = mode === "by_mine" ? oppTop : ownTop;

    const pairs = [];
    for (const tgt of targets) {
      const l1 = mode === "by_mine" ? Number(selectedAnchor.lead_idx) : Number(tgt.lead_idx);
      const l2 = mode === "by_mine" ? Number(tgt.lead_idx) : Number(selectedAnchor.lead_idx);
      const cell = res.heatmap_cells[l1] && res.heatmap_cells[l1][l2];
      if (!cell) continue;
      // Pick the Nash-best bench pairing for this exact (own_lead, opp_lead) pair
      const b1 = Number(cell.best_t1_bench_idx || 0);
      const b2 = Number(cell.best_t2_bench_idx || 0);
      const b1Labels = (cell.t1_bench_labels && cell.t1_bench_labels[b1]) || [];
      const b2Labels = (cell.t2_bench_labels && cell.t2_bench_labels[b2]) || [];
      const nb1 = (cell.t1_bench_labels || []).length || 1;
      const nb2 = (cell.t2_bench_labels || []).length || 1;
      const sc = Number((cell.sub_matrix_6x6 && cell.sub_matrix_6x6[b1] && cell.sub_matrix_6x6[b1][b2]) ?? cell.score ?? 0);
      const fl = Number((cell.sub_cvar_6x6 && cell.sub_cvar_6x6[b1] && cell.sub_cvar_6x6[b1][b2]) ?? sc);
      const t1Top3 = (cell.sub_t1_top_plays && cell.sub_t1_top_plays[b1] && cell.sub_t1_top_plays[b1][b2]) || [];
      const t2Top3 = (cell.sub_t2_top_plays && cell.sub_t2_top_plays[b1] && cell.sub_t2_top_plays[b1][b2]) || [];
      const canonKey = canonicalLeadLabCellKey(cell.lead_1, b1Labels, cell.lead_2, b2Labels);
      pairs.push({
        l1,
        l2,
        b1,
        b2,
        mode_1_idx: l1 * nb1 + b1,
        mode_2_idx: l2 * nb2 + b2,
        lead_1: cell.lead_1,
        bench_1: b1Labels,
        lead_2: cell.lead_2,
        bench_2: b2Labels,
        score: sc,
        floor: fl,
        t1Top3,
        t2Top3,
        anchor: selectedAnchor,
        target: tgt,
        canonKey,
      });
    }
    return { mode, anchors, selectedAnchor, pairs };
  }

  function renderLeadLabPlaybook() {
    const panel = $("ll-playbook-panel");
    const selBox = $("ll-playbook-selector");
    const grid = $("ll-playbook-grid");
    const res = state.leadLab.result;
    if (!panel || !selBox || !grid) return;
    const { mode, anchors, selectedAnchor, pairs } = _getActivePlaybookPairs();
    if (!res || !pairs.length) {
      panel.style.display = "none";
      return;
    }
    panel.style.display = "block";
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const spr = res.sprites || {};
    const mixLbl = isSci ? "Nash" : "Mix";
    const scoreLbl = isSci ? "v*" : (isEs ? "Vent." : "Edge");

    if ($("btn-ll-pb-by-mine")) {
      $("btn-ll-pb-by-mine").classList.toggle("active", mode === "by_mine");
      $("btn-ll-pb-by-mine").textContent = isEs ? "Mi Lead → vs. Top Rivales" : "My Lead → vs. Top Opp Leads";
    }
    if ($("btn-ll-pb-by-opp")) {
      $("btn-ll-pb-by-opp").classList.toggle("active", mode === "by_opp");
      $("btn-ll-pb-by-opp").textContent = isEs ? "Lead Rival → vs. Mis Top Leads" : "Opp Lead → vs. My Top Leads";
    }
    if ($("lbl-ll-playbook-title")) {
      $("lbl-ll-playbook-title").textContent = isEs
        ? "Playbook Turno 1: Tus Leads vs. Leads del Rival"
        : "Turn-1 Playbook Matrix: Your Leads vs. Opponent Leads";
    }
    if ($("lbl-ll-deep-batch")) {
      $("lbl-ll-deep-batch").textContent = isEs
        ? `Auditar K=128 Todos (${pairs.length} pares)`
        : `Audit K=128 All (${pairs.length} pairs)`;
    }

    const selHint = mode === "by_mine"
      ? (isEs ? "Elige tu Lead:" : "Pick your Lead:")
      : (isEs ? "Elige Lead Rival:" : "Pick Opp Lead:");
    selBox.innerHTML = `<span class="muted-xs" style="align-self:center;margin-right:4px">${selHint}</span>` + anchors
      .map((a) => {
        const activeCls = Number(a.lead_idx) === Number(selectedAnchor.lead_idx) ? "active" : "";
        const wPct = ((Number(mode === "by_mine" ? a.nash_weight : a.opp_nash_weight) || 0) * 100).toFixed(0);
        return `<button class="ll-pb-pill ${activeCls}" type="button" data-pb-anchor="${a.lead_idx}">
          ${miniSpriteImg(a.lead_species[0], spr)}${miniSpriteImg(a.lead_species[1], spr)}
          <span>${escapeHtml(a.lead_species[0])} + ${escapeHtml(a.lead_species[1])}</span>
          <small>${mixLbl} ${wPct}%</small>
        </button>`;
      })
      .join("");
    selBox.querySelectorAll("[data-pb-anchor]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.leadLab.playbookSelectedIdx = parseInt(btn.dataset.pbAnchor, 10);
        renderLeadLabPlaybook();
      });
    });

    grid.innerHTML = pairs
      .map((p, idx) => {
        const isSel = state.leadLab.selectedLead1 === p.l1 && state.leadLab.selectedLead2 === p.l2;
        const cachedAudit = state.leadLab.batchAuditsByKey && state.leadLab.batchAuditsByKey[p.canonKey];
        const hasVaultCache =
          Boolean(cachedAudit) ||
          (state.leadLab.cachedDeepAuditKeys && state.leadLab.cachedDeepAuditKeys.has(p.canonKey));
        const headMons = mode === "by_mine" ? p.lead_2 : p.lead_1;
        const headPrefix = mode === "by_mine" ? (isEs ? "vs. Rival:" : "vs. Opp:") : (isEs ? "Con Tu Lead:" : "With Your Lead:");
        const wPct = ((Number(mode === "by_mine" ? p.target.opp_nash_weight : p.target.nash_weight) || 0) * 100).toFixed(1);

        // Prefer unpruned K=128 Deep Audit top actions when available, otherwise persisted Top-3 Turn-1 plays
        let playsHtml = "";
        if (cachedAudit && cachedAudit.top_actions && cachedAudit.top_actions.length) {
          playsHtml = `<div class="ll-pb-deep-tag">${isEs ? "Auditoría K=128 Sin Poda" : "Unpruned K=128 Deep Audit"}</div>` +
            cachedAudit.top_actions
              .slice(0, 3)
              .map(
                (a, ai) => `<div class="ll-pb-play-row ${ai === 0 ? "rank-1" : ""}">
                  <span><strong>#${ai + 1}</strong> ${escapeHtml(a.desc)}</span>
                  <span class="ll-pb-play-meta">${mixLbl} ${a.nash_pct}% · ${a.risk_ev >= 0 ? "+" : ""}${Number(a.risk_ev).toFixed(2)}</span>
                </div>`
              )
              .join("");
        } else if (p.t1Top3 && p.t1Top3.length) {
          playsHtml = p.t1Top3
            .slice(0, 3)
            .map(
              (pl, pi) => `<div class="ll-pb-play-row ${pi === 0 ? "rank-1" : ""}">
                <span><strong>#${pi + 1}</strong> ${escapeHtml(pl[0])}</span>
                <span class="ll-pb-play-meta">${mixLbl} ${Number(pl[1]).toFixed(0)}% · ${Number(pl[2]) >= 0 ? "+" : ""}${Number(pl[2]).toFixed(2)}</span>
              </div>`
            )
            .join("");
        } else {
          playsHtml = `<div class="muted-xs">—</div>`;
        }

        const badgeCache = hasVaultCache
          ? `<span class="cyber-pill cyan-pill" style="font-size:10px;padding:1px 6px">K=128</span>`
          : "";
        return `<article class="ll-pb-card ${isSel ? "selected" : ""}" data-pb-idx="${idx}">
          <div class="ll-pb-card-head">
            <div class="ll-pb-lead-info">
              <span class="muted-xs">${headPrefix}</span>
              <div class="ll-lead-line">
                ${miniSpriteImg(headMons[0], spr)}${miniSpriteImg(headMons[1], spr)}
                <strong>${escapeHtml(headMons[0])} + ${escapeHtml(headMons[1])}</strong>
              </div>
              <span class="muted-xs">${mixLbl} ${wPct}% · ${isEs ? "Tu Back-2:" : "Your Back:"} ${escapeHtml(p.bench_1.join(" / "))}</span>
            </div>
            <div class="ll-pb-score-col">
              <span class="ll-metric-pill ${p.score >= 0 ? "pos" : "neg"}"><small>${scoreLbl}</small><strong>${p.score >= 0 ? "+" : ""}${p.score.toFixed(2)}</strong></span>
              ${badgeCache}
            </div>
          </div>
          <div class="ll-pb-plays">${playsHtml}</div>
          <div class="ll-pb-actions">
            <button class="btn btn-ghost btn-xs" type="button" data-pb-open="${idx}">${isEs ? "Ver 6×6 + Audit" : "Inspect 6×6"}</button>
          </div>
        </article>`;
      })
      .join("");

    grid.querySelectorAll("[data-pb-open]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = pairs[parseInt(btn.dataset.pbOpen, 10)];
        if (!p) return;
        selectLeadLabCell(p.l1, p.l2, p.b1, p.b2);
        const drill = $("ll-drill-panel");
        if (drill) drill.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });
  }

  function canonicalLeadLabModeKey(leadArr, benchArr) {
    const lToks = (leadArr || []).map((s) => normStr(s)).filter(Boolean).sort();
    const bToks = (benchArr || []).map((s) => normStr(s)).filter(Boolean).sort();
    return `${lToks.join("+")}|${bToks.join("+")}`;
  }

  function canonicalLeadLabCellKey(l1Arr, b1Arr, l2Arr, b2Arr) {
    return `${canonicalLeadLabModeKey(l1Arr, b1Arr)}__${canonicalLeadLabModeKey(l2Arr, b2Arr)}`;
  }

  function selectLeadLabCell(l1Idx, l2Idx, optB1, optB2) {
    const res = state.leadLab.result;
    if (!res || !res.heatmap_cells || !res.heatmap_cells[l1Idx] || !res.heatmap_cells[l1Idx][l2Idx]) return;
    const cell = res.heatmap_cells[l1Idx][l2Idx];
    state.leadLab.selectedLead1 = l1Idx;
    state.leadLab.selectedLead2 = l2Idx;
    state.leadLab.selectedBench1 = typeof optB1 === "number" ? optB1 : Number(cell.best_t1_bench_idx || 0);
    state.leadLab.selectedBench2 = typeof optB2 === "number" ? optB2 : Number(cell.best_t2_bench_idx || 0);
    state.leadLab.deepAudit = null;
    state.leadLab.deepAuditReqSeq = (state.leadLab.deepAuditReqSeq || 0) + 1;

    document.querySelectorAll(".ll-hm-cell.selected").forEach((el) => el.classList.remove("selected"));
    const activeTd = $(`ll-cell-${l1Idx}-${l2Idx}`);
    if (activeTd) activeTd.classList.add("selected");

    renderLeadLabDrilldown();
  }

  function renderLeadLabDrilldown() {
    const res = state.leadLab.result;
    const panel = $("ll-drill-panel");
    if (!res || !panel || state.leadLab.selectedLead1 === null) return;
    const l1 = state.leadLab.selectedLead1;
    const l2 = state.leadLab.selectedLead2;
    const b1 = state.leadLab.selectedBench1;
    const b2 = state.leadLab.selectedBench2;
    const cell = res.heatmap_cells[l1][l2];
    const spr = res.sprites || {};
    const isEs = state.lang === "es";

    panel.style.display = "block";
    if ($("ll-drill-title")) {
      $("ll-drill-title").innerHTML = `
        <span>${miniSpriteImg(cell.lead_1[0], spr)}${miniSpriteImg(cell.lead_1[1], spr)} ${escapeHtml(cell.lead_1.join(" + "))}</span>
        <span class="muted-xs">vs.</span>
        <span>${miniSpriteImg(cell.lead_2[0], spr)}${miniSpriteImg(cell.lead_2[1], spr)} ${escapeHtml(cell.lead_2.join(" + "))}</span>
      `;
    }

    // Own-Lead Quick Switcher right in the Drilldown header so coaches can compare different own leads against this exact Opponent Lead!
    const ownSw = $("ll-drill-own-switcher");
    if (ownSw) {
      const ownTop = _collectUniqueTopLeads(res.trainer_1_top_brings, 5);
      ownSw.innerHTML = `<span class="muted-xs" style="margin-right:2px">${isEs ? "Cambiar Mi Lead:" : "Switch My Lead:"}</span>` + ownTop
        .map((ob) => {
          const altL1 = Number(ob.lead_idx);
          const altCell = res.heatmap_cells[altL1] && res.heatmap_cells[altL1][l2];
          const altSc = altCell ? Number(altCell.score || 0) : 0;
          const act = altL1 === l1 ? "active" : "";
          return `<button class="ll-own-sw-pill ${act}" type="button" data-sw-l1="${altL1}" title="${escapeHtml(ob.lead_species.join(" + "))} (${altSc >= 0 ? "+" : ""}${altSc.toFixed(2)})">
            ${miniSpriteImg(ob.lead_species[0], spr)}${miniSpriteImg(ob.lead_species[1], spr)}
            <span>${altSc >= 0 ? "+" : ""}${altSc.toFixed(2)}</span>
          </button>`;
        })
        .join("");
      ownSw.querySelectorAll("[data-sw-l1]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const targetL1 = parseInt(btn.dataset.swL1, 10);
          selectLeadLabCell(targetL1, l2);
        });
      });
    }

    if ($("ll-drill-turn0-strip")) {
      const evs = cell.turn0_events || [];
      $("ll-drill-turn0-strip").innerHTML = evs.length
        ? evs.map((e) => `<span class="ll-t0-chip">${escapeHtml(e)}</span>`).join("")
        : `<span class="muted-xs">${isEs ? "Sin habilidades de entrada Turno 0 en este lead." : "No Turn-0 entry abilities triggered on this lead."}</span>`;
    }

    // Render 6×6 Back-2 sub-matrix
    const subBox = $("ll-submatrix-container");
    if (subBox) {
      const subM = cell.sub_matrix_6x6 || [];
      const b1Lbls = cell.t1_bench_labels || [];
      const b2Lbls = cell.t2_bench_labels || [];
      const hdrs = b2Lbls
        .map(
          (p) =>
            `<th><div class="ll-hm-spr-pair">${miniSpriteImg(p[0], spr)}${miniSpriteImg(p[1], spr)}</div><div>${escapeHtml(p[0].slice(0, 5))}/${escapeHtml(p[1].slice(0, 5))}</div></th>`
        )
        .join("");
      const rows = b1Lbls
        .map((pair1, rIdx) => {
          const nb1 = b1Lbls.length || 1;
          const nb2 = b2Lbls.length || 1;
          const tds = b2Lbls
            .map((_, cIdx) => {
              const val = Number((subM[rIdx] && subM[rIdx][cIdx]) || 0);
              const selCls = rIdx === b1 && cIdx === b2 ? "selected" : "";
              const m1Key = `m${l1 * nb1 + rIdx}`;
              const m2Key = `m${l2 * nb2 + cIdx}`;
              const canonCellKey = canonicalLeadLabCellKey(cell.lead_1, pair1, cell.lead_2, b2Lbls[cIdx] || []);
              const cachedCls =
                state.leadLab.cachedDeepAuditKeys &&
                (state.leadLab.cachedDeepAuditKeys.has(canonCellKey) ||
                  state.leadLab.cachedDeepAuditKeys.has(`${m1Key}__${m2Key}`))
                  ? "has-deep-cache"
                  : "";
              const cacheTip = cachedCls
                ? (isEs ? " · Auditoría K=128 en Vault" : " · Cached K=128 Deep Audit")
                : "";
              return `<td class="ll-hm-cell ready ${selCls} ${cachedCls}" title="v*=${val >= 0 ? "+" : ""}${val.toFixed(3)}${cacheTip}" style="background:${scoreCellBg(val)};color:${scoreTextColor(val)}" data-sb1="${rIdx}" data-sb2="${cIdx}">${val >= 0 ? "+" : ""}${val.toFixed(2)}</td>`;
            })
            .join("");
          return `<tr><th class="ll-hm-row-hdr">${miniSpriteImg(pair1[0], spr)}${miniSpriteImg(pair1[1], spr)} ${escapeHtml(pair1.join(" + "))}</th>${tds}</tr>`;
        })
        .join("");
      subBox.innerHTML = `<table class="ll-hm-table"><thead><tr><th class="ll-hm-row-hdr">${isEs ? "Tu Back-2 \\ Rival Back-2" : "T1 Back-2 \\ T2 Back-2"}</th>${hdrs}</tr></thead><tbody>${rows}</tbody></table>`;
      subBox.querySelectorAll("[data-sb1]").forEach((td) => {
        td.addEventListener("click", () => {
          state.leadLab.selectedBench1 = parseInt(td.dataset.sb1, 10);
          state.leadLab.selectedBench2 = parseInt(td.dataset.sb2, 10);
          state.leadLab.deepAudit = null;
          state.leadLab.deepAuditReqSeq = (state.leadLab.deepAuditReqSeq || 0) + 1;
          renderLeadLabDrilldown();
        });
      });
    }

    // Render selected (Back-1, Back-2) opening play card with persisted Top-3 Turn-1 plays
    const openCard = $("ll-opening-card");
    if (openCard) {
      const isSci = state.style === "scientific";
      const sc = Number((cell.sub_matrix_6x6[b1] && cell.sub_matrix_6x6[b1][b2]) || 0);
      const cv = Number((cell.sub_cvar_6x6[b1] && cell.sub_cvar_6x6[b1][b2]) || 0);
      const t1Op = (cell.sub_t1_openings[b1] && cell.sub_t1_openings[b1][b2]) || "";
      const t2Op = (cell.sub_t2_openings[b1] && cell.sub_t2_openings[b1][b2]) || "";
      const t1Top3 = (cell.sub_t1_top_plays && cell.sub_t1_top_plays[b1] && cell.sub_t1_top_plays[b1][b2]) || [];
      const t2Top3 = (cell.sub_t2_top_plays && cell.sub_t2_top_plays[b1] && cell.sub_t2_top_plays[b1][b2]) || [];
      const b1Name = (cell.t1_bench_labels[b1] || []).join(" + ");
      const b2Name = (cell.t2_bench_labels[b2] || []).join(" + ");
      const scoreBadge = isSci
        ? `v* = ${sc >= 0 ? "+" : ""}${sc.toFixed(3)} · CVaR₁₀ ${cv >= 0 ? "+" : ""}${cv.toFixed(2)}`
        : isEs
          ? `Ventaja ${sc >= 0 ? "+" : ""}${sc.toFixed(2)} · Piso 10% RNG ${cv >= 0 ? "+" : ""}${cv.toFixed(2)}`
          : `Edge ${sc >= 0 ? "+" : ""}${sc.toFixed(2)} · Bad-Luck Floor ${cv >= 0 ? "+" : ""}${cv.toFixed(2)}`;
      const mixLbl = isSci ? "Nash" : "Mix";

      const renderTopList = (plays, fallbackDesc) => {
        if (plays && plays.length) {
          return `<div class="ll-top-plays-list">${plays
            .map(
              (p, idx) => `<div class="ll-top-play-row ${idx === 0 ? "rank-1" : ""}">
                <span><strong>#${idx + 1}</strong> ${escapeHtml(p[0])}</span>
                <span class="ll-top-play-meta">${mixLbl} ${Number(p[1]).toFixed(1)}% · ${Number(p[2]) >= 0 ? "+" : ""}${Number(p[2]).toFixed(2)}</span>
              </div>`
            )
            .join("")}</div>`;
        }
        return `<div>${escapeHtml(fallbackDesc || "—")}</div>`;
      };

      const t1Head = isSci
        ? (isEs ? "Tus Mejores Jugadas Turno 1 (Nash):" : "Your Top Turn-1 Plays (Nash):")
        : (isEs ? "Tus Mejores Aperturas Turno 1:" : "Your Best Turn-1 Openings:");
      const t2Head = isSci
        ? (isEs ? "Mejores Respuestas del Rival (Nash):" : "Best Opponent Responses (Nash):")
        : (isEs ? "Respuestas Más Peligrosas del Rival:" : "Toughest Opponent Counters:");

      openCard.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <strong>${isEs ? "Aperturas Óptimas Turno 1" : "Optimal Turn-1 Openings"}</strong>
          <span class="cyber-pill ${sc >= 0 ? "cyan-pill" : "gold-pill"}">${escapeHtml(scoreBadge)}</span>
        </div>
        <div class="muted-xs">${isEs ? "Tu Banca:" : "Your Back-2:"} <strong>${escapeHtml(b1Name)}</strong> · ${isEs ? "Banca Rival:" : "Opp Back-2:"} <strong>${escapeHtml(b2Name)}</strong></div>
        <div class="ll-opening-line"><strong>${t1Head}</strong>${renderTopList(t1Top3, t1Op)}</div>
        <div class="ll-opening-line opp"><strong>${t2Head}</strong>${renderTopList(t2Top3, t2Op)}</div>
      `;
    }

    // Auto-hydrate cached K=128 Deep Audit immediately from DuckDB using canonical species identity + stale-request guard!
    const nb1 = (cell.t1_bench_labels || []).length || 1;
    const nb2 = (cell.t2_bench_labels || []).length || 1;
    const m1Idx = l1 * nb1 + b1;
    const m2Idx = l2 * nb2 + b2;
    const b1PairSel = (cell.t1_bench_labels && cell.t1_bench_labels[b1]) || [];
    const b2PairSel = (cell.t2_bench_labels && cell.t2_bench_labels[b2]) || [];
    const canonKey = canonicalLeadLabCellKey(cell.lead_1, b1PairSel, cell.lead_2, b2PairSel);
    const legacyKey = `m${m1Idx}__m${m2Idx}`;
    const deepBox = $("ll-deep-audit-box");
    if (deepBox) {
      const curAuditKey = state.leadLab.deepAudit && state.leadLab.deepAudit.audit_cell_key;
      if (state.leadLab.deepAudit && (curAuditKey === canonKey || curAuditKey === legacyKey)) {
        renderLeadLabDeepAuditBox(state.leadLab.deepAudit);
      } else if (
        state.leadLab.jobId &&
        state.leadLab.cachedDeepAuditKeys &&
        (state.leadLab.cachedDeepAuditKeys.has(canonKey) || state.leadLab.cachedDeepAuditKeys.has(legacyKey))
      ) {
        const reqSeq = ++state.leadLab.deepAuditReqSeq;
        deepBox.style.display = "flex";
        deepBox.innerHTML = `<span class="muted-xs">${isEs ? "Cargando auditoría profunda K=128 guardada en Vault..." : "Loading cached K=128 deep audit from Vault..."}</span>`;
        fetch("/api/lead-lab/deep-turn1", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_id: state.leadLab.jobId,
            mode_1_idx: m1Idx,
            mode_2_idx: m2Idx,
            lead_1: cell.lead_1,
            bench_1: b1PairSel,
            lead_2: cell.lead_2,
            bench_2: b2PairSel,
            num_mc: 128,
            force_recompute: false,
          }),
        })
          .then((r) => r.json())
          .then((d) => {
            if (reqSeq !== state.leadLab.deepAuditReqSeq) return;
            if (
              d &&
              !d.error &&
              state.leadLab.selectedLead1 === l1 &&
              state.leadLab.selectedLead2 === l2 &&
              state.leadLab.selectedBench1 === b1 &&
              state.leadLab.selectedBench2 === b2
            ) {
              // Verify returned species match the active box so mismatched moves can NEVER render!
              if (d.mode_1 && d.mode_2) {
                const gotKey = canonicalLeadLabCellKey(
                  d.mode_1.lead_species,
                  d.mode_1.bench_species,
                  d.mode_2.lead_species,
                  d.mode_2.bench_species
                );
                if (gotKey !== canonKey) return;
              }
              state.leadLab.deepAudit = d;
              renderLeadLabDeepAuditBox(d);
            }
          })
          .catch(() => {});
      } else {
        deepBox.style.display = "none";
      }
    }
  }

  function renderLeadLabDeepAuditBox(audit) {
    const deepBox = $("ll-deep-audit-box");
    if (!deepBox || !audit) return;
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const pk = profileKey();
    const com = (audit.commentary_variants && (audit.commentary_variants[pk] || audit.commentary_variants.es_vgc)) || {};
    deepBox.style.display = "flex";
    const eqBullet = (com.bullets || []).find(
      (b) =>
        b &&
        (b.tag === "Motores de Equity" ||
          b.tag === "Equity Drivers" ||
          b.tag === "Atribucion_Equity_8_Pilares" ||
          b.tag === "8_Pillar_Equity_Attribution")
    );
    const cacheBadge = audit.from_vault_cache
      ? `<span class="cyber-pill cyan-pill">${isEs ? "En Vault" : "Vault Cache"}</span>`
      : "";
    const mixLbl = isSci ? "Nash" : "Mix";
    const scoreLbl = isSci ? "EV" : (isEs ? "Vent." : "Score");
    const topRows = (audit.top_actions || [])
      .slice(0, 5)
      .map(
        (a, idx) => `<div class="ll-deep-row">
          <span><strong>#${idx + 1}</strong> ${escapeHtml(a.desc)}</span>
          <span style="white-space:nowrap;font-family:monospace;color:#fde047">${mixLbl} ${a.nash_pct}% · ${scoreLbl} ${a.risk_ev >= 0 ? "+" : ""}${a.risk_ev.toFixed(2)}</span>
        </div>`
      )
      .join("");
    deepBox.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <strong style="color:#fde047">${isEs ? "Auditoría Profunda Turno 1 (Sin Poda)" : "Deep Unpruned Turn-1 Audit"}</strong>
          ${cacheBadge}
        </div>
        <span class="muted-xs">[${(audit.matrix_shape || []).join("×")}] · K=${audit.num_mc} · ${audit.elapsed_s}s</span>
      </div>
      ${com.headline ? `<div class="muted-sm" style="color:#e2e8f0">${escapeHtml(com.headline)}</div>` : ""}
      ${eqBullet ? `<div class="muted-xs" style="color:#67e8f9"><strong>${escapeHtml(eqBullet.tag)}:</strong> ${escapeHtml(eqBullet.text)}</div>` : ""}
      ${topRows}
    `;
  }

  // -------------------------------------------------------------------------
  // DuckDB Lead Lab Matchup Vault Controller (Searchable Cache & Instant Load)
  // -------------------------------------------------------------------------
  function buildLeadLabCurrentPayload() {
    const ll = state.leadLab;
    const preset = ($("ll-preset-select") && $("ll-preset-select").value) || "balanced";
    const payload = { preset };
    if (ll.t1UsePaste) {
      payload.t1_paste_text = ($("ll-t1-paste-input") && $("ll-t1-paste-input").value.trim()) || "";
    } else {
      payload.t1_roster_id = ($("ll-t1-roster-select") && $("ll-t1-roster-select").value) || "";
    }
    if (ll.t2Mode === "scout") {
      if (ll.t2Inference) payload.t2_user_spreads = ll.t2UserSpreads;
    } else if (ll.t2UsePaste) {
      payload.t2_paste_text = ($("ll-t2-paste-input") && $("ll-t2-paste-input").value.trim()) || "";
    } else {
      payload.t2_roster_id = ($("ll-t2-roster-select") && $("ll-t2-roster-select").value) || "";
    }
    return payload;
  }

  function renderLeadLabCacheHitBar() {
    const bar = $("ll-cache-hit-bar");
    const info = $("ll-cache-hit-info");
    if (!bar || !info) return;
    const hit = state.leadLab.cacheHit;
    if (!hit || !hit.found || state.leadLab.running) {
      bar.style.display = "none";
      return;
    }
    const isEs = state.lang === "es";
    const v = Number(hit.global_nash_value || 0);
    const vStr = `${v >= 0 ? "+" : ""}${v.toFixed(3)}`;
    const outPill = hit.is_outdated
      ? `<span class="cyber-pill gold-pill">${UI_ICONS.alert} ${isEs ? "Equity anterior" : "Outdated Equity"} (${escapeHtml(hit.engine_version)})</span>`
      : `<span class="cyber-pill cyan-pill">${isEs ? "En Vault" : "In Vault"}</span>`;
    const deepTxt =
      hit.cached_deep_audit_count > 0
        ? ` · ${hit.cached_deep_audit_count} ${isEs ? "auditorías K=128" : "K=128 audits"}`
        : "";
    bar.classList.toggle("outdated", Boolean(hit.is_outdated));
    bar.style.display = "flex";
    info.innerHTML = `
      ${outPill}
      <strong>${escapeHtml(hit.t1_name)} vs ${escapeHtml(hit.t2_name)}</strong>
      <span class="cyber-pill ${v >= 0 ? "cyan-pill" : "gold-pill"}">v* = ${vStr}</span>
      <span class="muted-xs">${escapeHtml(hit.preset)} · ${hit.elapsed_s}s${deepTxt}</span>
    `;
    if ($("btn-ll-cache-load")) {
      $("btn-ll-cache-load").textContent = isEs ? "Cargar al Instante" : "Load Instantly";
    }
    if ($("btn-ll-cache-rerun")) {
      $("btn-ll-cache-rerun").innerHTML = `${UI_ICONS.refresh} ${isEs ? "Recalcular" : "Recompute"}`;
    }
  }

  function scheduleLeadLabCacheLookup(delayMs) {
    const ll = state.leadLab;
    if (ll.lookupTimer) clearTimeout(ll.lookupTimer);
    ll.lookupTimer = setTimeout(async () => {
      try {
        const resp = await fetch("/api/lead-lab/lookup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildLeadLabCurrentPayload()),
        });
        const d = await resp.json();
        ll.cacheHit = resp.ok && d && d.found ? d : null;
      } catch (_) {
        ll.cacheHit = null;
      }
      renderLeadLabCacheHitBar();
    }, Math.max(0, Number(delayMs || 0)));
  }

  function updateLeadLabExportButtons(vaultRunId) {
    const csvBtn = $("btn-ll-export-csv");
    const jsonBtn = $("btn-ll-export-json");
    if (vaultRunId) {
      if (csvBtn) {
        csvBtn.href = `/api/lead-lab/vault/export?run_id=${encodeURIComponent(vaultRunId)}&format=csv`;
        csvBtn.style.display = "inline-flex";
      }
      if (jsonBtn) {
        jsonBtn.href = `/api/lead-lab/vault/export?run_id=${encodeURIComponent(vaultRunId)}&format=json`;
        jsonBtn.style.display = "inline-flex";
      }
    } else {
      if (csvBtn) csvBtn.style.display = "none";
      if (jsonBtn) jsonBtn.style.display = "none";
    }
  }

  function hydrateLeadLabCompletedResult(fullRes, isFromVault) {
    const ll = state.leadLab;
    const isEs = state.lang === "es";
    ll.running = false;
    ll.jobId = fullRes.job_id || ll.jobId;
    ll.result = fullRes;
    ll.currentMatchupHash = fullRes.matchup_hash || "";
    ll.cachedDeepAuditKeys = new Set(fullRes.cached_deep_audit_keys || []);
    ll.selectedLead1 = null;
    ll.selectedLead2 = null;
    ll.deepAudit = null;

    const t1Leads =
      (fullRes.t1_leads && fullRes.t1_leads.length ? fullRes.t1_leads : fullRes.trainer_1_leads) || [];
    const t2Leads =
      (fullRes.t2_leads && fullRes.t2_leads.length ? fullRes.t2_leads : fullRes.trainer_2_leads) || [];
    const meta = {
      job_id: fullRes.job_id,
      t1_label: fullRes.t1_label,
      t2_label: fullRes.t2_label,
      t1_leads: t1Leads,
      t2_leads: t2Leads,
      num_t1_modes: fullRes.num_t1_modes || (fullRes.modes_t1 && fullRes.modes_t1.length) || 90,
      num_t2_modes: fullRes.num_t2_modes || (fullRes.modes_t2 && fullRes.modes_t2.length) || 90,
      total_lead_pairs: t1Leads.length * t2Leads.length,
      sprites: fullRes.sprites || {},
    };
    ll.jobMeta = meta;
    updateLeadLabControlsUI();
    updateLeadLabExportButtons(fullRes.vault_run_id || "");

    if ($("ll-results-shell")) $("ll-results-shell").style.display = "block";
    renderLeadLabHeatmapSkeleton(meta);
    const cellsGrid = fullRes.heatmap_cells || [];
    for (let i = 0; i < cellsGrid.length; i++) {
      const row = cellsGrid[i] || [];
      for (let j = 0; j < row.length; j++) {
        const c = row[j];
        if (!c) continue;
        const cellScore = typeof c.score === "number" ? c.score : Number(c.nash_value || 0);
        updateLeadLabHeatmapCell({
          lead_1_idx: i,
          lead_2_idx: j,
          score: cellScore,
          best_t1_bench: (c.t1_bench_labels && c.t1_bench_labels[c.best_t1_bench_idx || 0]) || [],
          t1_opening:
            c.t1_opening ||
            (c.sub_t1_openings &&
              c.sub_t1_openings[c.best_t1_bench_idx || 0] &&
              c.sub_t1_openings[c.best_t1_bench_idx || 0][c.best_t2_bench_idx || 0]) ||
            "",
        });
      }
    }
    renderLeadLabPodium(fullRes);
    if (fullRes.trainer_1_top_brings && fullRes.trainer_1_top_brings.length && fullRes.trainer_2_top_brings && fullRes.trainer_2_top_brings.length) {
      const top1 = fullRes.trainer_1_top_brings[0];
      const top2 = fullRes.trainer_2_top_brings[0];
      selectLeadLabCell(top1.lead_idx, top2.lead_idx, top1.bench_idx, top2.bench_idx);
    }
    if (isFromVault && $("ll-status-msg")) {
      const gv = Number(fullRes.global_game_value || 0);
      $("ll-status-msg").textContent = isEs
        ? `Cargado desde Matchup Vault (${fullRes.t1_label} vs ${fullRes.t2_label} · v*=${gv >= 0 ? "+" : ""}${gv.toFixed(3)} · ${fullRes.preset}).`
        : `Loaded instantly from Matchup Vault (${fullRes.t1_label} vs ${fullRes.t2_label} · v*=${gv >= 0 ? "+" : ""}${gv.toFixed(3)} · ${fullRes.preset}).`;
    }
  }

  async function loadLeadLabFromVault(runId) {
    const isEs = state.lang === "es";
    try {
      const resp = await fetch(`/api/lead-lab/vault/load?run_id=${encodeURIComponent(runId)}`);
      const d = await resp.json();
      if (!resp.ok || !d.ok || !d.result) {
        if ($("ll-status-msg")) $("ll-status-msg").textContent = `Error: ${(d && d.error) || "Failed to load Vault run"}`;
        return;
      }
      state.leadLab.vaultOpen = false;
      if ($("ll-vault-panel")) $("ll-vault-panel").style.display = "none";
      if ($("ll-progress-panel")) $("ll-progress-panel").style.display = "none";
      hydrateLeadLabCompletedResult(d.result, true);
    } catch (err) {
      if ($("ll-status-msg")) {
        $("ll-status-msg").textContent = isEs ? `Error cargando Vault: ${err}` : `Error loading Vault: ${err}`;
      }
    }
  }

  async function rerunLeadLabFromVault(runId) {
    try {
      const resp = await fetch(`/api/lead-lab/vault/load?run_id=${encodeURIComponent(runId)}`);
      const d = await resp.json();
      if (!resp.ok || !d.ok) return;
      state.leadLab.t1UsePaste = true;
      state.leadLab.t2Mode = "full";
      state.leadLab.t2UsePaste = true;
      if ($("ll-t1-paste-input")) $("ll-t1-paste-input").value = d.t1_paste || "";
      if ($("ll-t2-paste-input")) $("ll-t2-paste-input").value = d.t2_paste || "";
      if ($("ll-preset-select") && d.preset) $("ll-preset-select").value = d.preset;
      state.leadLab.vaultOpen = false;
      if ($("ll-vault-panel")) $("ll-vault-panel").style.display = "none";
      updateLeadLabControlsUI();
      launchLeadLabSweep();
    } catch (_) {}
  }

  async function refreshLeadLabVault() {
    const ll = state.leadLab;
    const params = new URLSearchParams();
    if (ll.vaultSearch) params.set("q", ll.vaultSearch);
    if (ll.vaultFilterT1) params.set("t1_name", ll.vaultFilterT1);
    if (ll.vaultFilterAdv) params.set("advantage", ll.vaultFilterAdv);
    params.set("limit", "60");
    try {
      const resp = await fetch(`/api/lead-lab/vault?${params.toString()}`);
      const d = await resp.json();
      if (!resp.ok || !d.ok) return;
      ll.vaultRuns = d.runs || [];
      ll.vaultTotal = Number(d.total_count || 0);
      ll.vaultT1Teams = d.t1_teams || [];
      if ($("ll-vault-count-pill")) $("ll-vault-count-pill").textContent = String(ll.vaultTotal);
      renderLeadLabVaultT1Select();
      renderLeadLabVaultList();
    } catch (_) {}
  }

  function renderLeadLabVaultT1Select() {
    const sel = $("ll-vault-t1-filter");
    if (!sel) return;
    const isEs = state.lang === "es";
    const cur = state.leadLab.vaultFilterT1 || "";
    const opts = [`<option value="">${isEs ? "Todos mis equipos" : "All My Teams"}</option>`].concat(
      (state.leadLab.vaultT1Teams || []).map(
        (name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`
      )
    );
    sel.innerHTML = opts.join("");
    sel.value = cur;
  }

  function renderLeadLabVaultList() {
    const box = $("ll-vault-list");
    if (!box) return;
    const isEs = state.lang === "es";
    const runs = state.leadLab.vaultRuns || [];
    if (!runs.length) {
      box.innerHTML = `<div class="muted-sm" style="padding:12px;text-align:center">${
        state.leadLab.vaultTotal === 0
          ? (isEs ? "Aún no hay simulaciones 90×90 guardadas. Ejecuta un sweep para guardarlo automáticamente en DuckDB." : "No saved 90×90 sweeps yet. Run a Lead Lab sweep to auto-save it in DuckDB.")
          : (isEs ? "Ningún matchup coincide con los filtros actuales." : "No saved matchups match the current filters.")
      }</div>`;
      return;
    }

    box.innerHTML = runs
      .map((r) => {
        const v = Number(r.global_nash_value || 0);
        const vCls = v >= 0.08 ? "leg-win" : v <= -0.08 ? "leg-lose" : "leg-even";
        const oppSpr = (r.t2_species_sprites || [])
          .map((s) => (s.sprite_url ? `<img class="ll-mini-spr" src="${escapeHtml(s.sprite_url)}" alt="${escapeHtml(s.species)}" title="${escapeHtml(s.species)}" loading="lazy" />` : ""))
          .join("");
        const top1 = r.top_t1_bring || {};
        const top1Pct = top1.nash_weight != null ? `${(Number(top1.nash_weight) * 100).toFixed(0)}%` : "";
        const top1Names = [].concat(top1.lead_species || [], top1.bench_species || []);
        const top1Label = top1Names.length ? `${top1Names.slice(0, 2).join("+")} [${top1Names.slice(2).join("/")}] ${top1Pct}` : "";
        const outBadge = r.is_outdated
          ? `<span class="cyber-pill gold-pill" title="Computed with an older equity model">${UI_ICONS.alert} ${isEs ? "Equity anterior" : "Outdated Equity"}</span>`
          : "";
        const deepBadge =
          r.cached_deep_audit_count > 0
            ? `<span class="cyber-pill cyan-pill">${r.cached_deep_audit_count}</span>`
            : "";
        const tagHtml = r.tags
          ? `<span class="ll-vault-tag-pill">${escapeHtml(r.tags)}</span>`
          : "";
        return `<div class="ll-vault-row" data-run-id="${escapeHtml(r.run_id)}">
          <div class="ll-vault-row-main">
            <div class="ll-vault-row-head">
              <span class="legend-chip ${vCls}">v* ${v >= 0 ? "+" : ""}${v.toFixed(3)}</span>
              <span>${escapeHtml(r.t1_name)} <span class="muted-xs">vs</span> ${escapeHtml(r.t2_name)}</span>
              <span class="cyber-pill slate-pill">${escapeHtml(r.preset)}</span>
              ${outBadge}
              ${deepBadge}
              ${tagHtml}
            </div>
            <div class="ll-vault-row-sprites">
              <span class="ll-vault-spr-strip" title="${escapeHtml((r.t2_species || []).join(", "))}">${oppSpr}</span>
              ${top1Label ? `<span><strong>#1 Bring:</strong> ${escapeHtml(top1Label)}</span>` : ""}
              <span class="muted-xs">${escapeHtml((r.created_at || "").replace("T", " ").slice(0, 16))}</span>
            </div>
          </div>
          <div class="ll-vault-row-actions">
            <button class="btn btn-greatball btn-xs ll-v-load" data-run-id="${escapeHtml(r.run_id)}" type="button">${isEs ? "Cargar" : "Load"}</button>
            <button class="btn btn-ghost btn-xs ll-v-tag" data-run-id="${escapeHtml(r.run_id)}" data-tags="${escapeHtml(r.tags || "")}" type="button">${isEs ? "Etiqueta" : "Tag"}</button>
            <button class="btn btn-ghost btn-xs ll-v-rerun" data-run-id="${escapeHtml(r.run_id)}" type="button">${UI_ICONS.refresh}</button>
            <button class="btn btn-danger btn-xs ll-v-del" data-run-id="${escapeHtml(r.run_id)}" type="button">&times;</button>
          </div>
        </div>`;
      })
      .join("");

    box.querySelectorAll(".ll-v-load").forEach((btn) => {
      btn.addEventListener("click", () => loadLeadLabFromVault(btn.dataset.runId));
    });
    box.querySelectorAll(".ll-v-rerun").forEach((btn) => {
      btn.addEventListener("click", () => rerunLeadLabFromVault(btn.dataset.runId));
    });
    box.querySelectorAll(".ll-v-tag").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const curTags = btn.dataset.tags || "";
        const nextTags = window.prompt(
          isEs ? "Etiquetas o notas para este matchup (ej. Regional, Trick Room):" : "Tags or notes for this matchup (e.g. Regional, Trick Room):",
          curTags
        );
        if (nextTags === null) return;
        await fetch("/api/lead-lab/vault/tag", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ run_id: btn.dataset.runId, tags: nextTags }),
        });
        refreshLeadLabVault();
      });
    });
    box.querySelectorAll(".ll-v-del").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = window.confirm(
          isEs ? "¿Eliminar esta simulación guardada del Vault?" : "Delete this saved matchup from the Vault?"
        );
        if (!ok) return;
        await fetch("/api/lead-lab/vault/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ run_id: btn.dataset.runId }),
        });
        refreshLeadLabVault();
        scheduleLeadLabCacheLookup(0);
      });
    });
  }

  function clearLeadLabCli() {
    const box = $("ll-cli-console");
    if (box) box.innerHTML = "";
  }

  function renderLeadLabWorkersStrip(workersMap) {
    const strip = $("ll-workers-strip");
    if (!strip) return;
    const entries = Object.values(workersMap || {});
    if (!entries.length) {
      strip.style.display = "none";
      strip.innerHTML = "";
      return;
    }
    strip.style.display = "flex";
    const isEs = state.lang === "es";
    entries.sort((a, b) => String(a.worker).localeCompare(String(b.worker)));
    strip.innerHTML = entries
      .map((w) => {
        const cls = workerHardwareClass(w.worker);
        const doneCls = w.done ? "hw-done" : "";
        const hwShort = w.hardware_device ? ` · ${w.hardware_device}` : "";
        const cntTxt = `${Number(w.count || 0)} ${isEs ? "celdas" : "cells"}`;
        const cellTxt = w.done
          ? `${cntTxt} OK`
          : `(${w.l1 + 1},${w.l2 + 1}) · ${cntTxt}`;
        return `<span class="worker-chip ${cls} ${doneCls}"><strong>${escapeHtml(w.worker)}</strong><span>${escapeHtml(hwShort)}</span><span>→ ${escapeHtml(cellTxt)}</span></span>`;
      })
      .join("");
  }

  function appendLeadLabCli(tag, msg, tagClass) {
    const box = $("ll-cli-console");
    if (!box) return;
    const prevLatest = box.querySelector(".ll-cli-line.latest");
    if (prevLatest) prevLatest.classList.remove("latest");

    const now = new Date();
    const ts = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}:${String(now.getSeconds()).padStart(2, "0")}`;
    const line = document.createElement("div");
    line.className = "ll-cli-line latest";
    line.innerHTML = `<span class="ll-cli-ts">${ts}</span><span class="ll-cli-tag ${escapeHtml(tagClass || "")}">[${escapeHtml(tag)}]</span><span class="ll-cli-msg">${escapeHtml(msg)}</span>`;
    box.appendChild(line);
    while (box.childElementCount > 260) {
      box.removeChild(box.firstElementChild);
    }
    box.scrollTop = box.scrollHeight;
  }

  async function launchLeadLabSweep() {
    const isEs = state.lang === "es";
    const ll = state.leadLab;
    if (ll.running) return;
    const statusEl = $("ll-status-msg");
    const preset = ($("ll-preset-select") && $("ll-preset-select").value) || "balanced";
    const computeMode = ($("ll-compute-mode") && $("ll-compute-mode").value) || "auto";

    const payload = { preset, compute_mode: computeMode };
    if (ll.t1UsePaste) {
      payload.t1_paste_text = ($("ll-t1-paste-input") && $("ll-t1-paste-input").value.trim()) || "";
    } else {
      payload.t1_roster_id = ($("ll-t1-roster-select") && $("ll-t1-roster-select").value) || "";
    }

    if (ll.t2Mode === "scout") {
      if (!ll.t2Inference) {
        if (statusEl) {
          statusEl.textContent = isEs
            ? "Primero sube 1–3 logs Bo3 y pulsa 'Resolver 66-SP Rival' antes de simular."
            : "Upload 1–3 Bo3 scouting logs and click 'Solve Opponent 66-SP' first.";
        }
        return;
      }
      payload.t2_user_spreads = ll.t2UserSpreads;
    } else if (ll.t2UsePaste) {
      payload.t2_paste_text = ($("ll-t2-paste-input") && $("ll-t2-paste-input").value.trim()) || "";
    } else {
      payload.t2_roster_id = ($("ll-t2-roster-select") && $("ll-t2-roster-select").value) || "";
    }

    if ($("ll-progress-panel")) $("ll-progress-panel").style.display = "block";
    if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot running";
    renderLeadLabWorkersStrip({});
    clearLeadLabCli();
    const regLblLead = (state.activeRegulation || "reg_md") === "reg_mc" ? "Reg M-C" : "Reg M-D";
    appendLeadLabCli(
      "INIT",
      isEs
        ? `Validando 66-SP y precompilando tensores ${regLblLead} (preset=${preset} · modo=${computeMode.toUpperCase()})...`
        : `Validating 66-SP spreads & pre-compiling ${regLblLead} tensors (preset=${preset} · mode=${computeMode.toUpperCase()})...`
    );
    if (statusEl) {
      statusEl.textContent = isEs ? "Validando equipos 66-SP y compilando tensores..." : "Validating 66-SP teams & pre-compiling tensors...";
    }

    try {
      const res = await fetch("/api/lead-lab/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const meta = await res.json();
      if (!res.ok || !meta.ok) {
        appendLeadLabCli("ERR", meta.error || "Could not start Lead Lab", "tag-err");
        if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot error";
        if (statusEl) statusEl.textContent = `Error: ${meta.error || "Could not start Lead Lab"}`;
        return;
      }

      ll.running = true;
      ll.jobId = meta.job_id;
      ll.jobMeta = meta;
      ll.result = null;
      ll.selectedLead1 = null;
      ll.selectedLead2 = null;
      ll.deepAudit = null;
      updateLeadLabControlsUI();
      updateLeadLabExportButtons("");

      appendLeadLabCli(
        "READY",
        `${meta.t1_label} vs ${meta.t2_label} · ${meta.t1_leads.length}×${meta.t2_leads.length} leads (${meta.num_t1_modes}×${meta.num_t2_modes} = ${(meta.num_t1_modes * meta.num_t2_modes).toLocaleString()} modes) · ${(meta.compute_mode || computeMode).toUpperCase()} · ${meta.device}`,
        "tag-nash"
      );

      if ($("ll-progress-fill")) $("ll-progress-fill").style.width = "0%";
      if ($("ll-progress-text")) $("ll-progress-text").textContent = `0 / ${meta.total_lead_pairs}`;
      if ($("ll-progress-eta")) $("ll-progress-eta").textContent = "";
      if ($("ll-results-shell")) $("ll-results-shell").style.display = "block";
      if ($("ll-podium-grid")) $("ll-podium-grid").style.display = "none";
      if ($("ll-drill-panel")) $("ll-drill-panel").style.display = "none";
      renderLeadLabHeatmapSkeleton(meta);

      appendLeadLabCli(
        "SCHED",
        isEs
          ? `Scheduler ${(meta.compute_mode || computeMode).toUpperCase()} activo sobre ${meta.total_lead_pairs} pares únicos (GPU desde (1,1)→ y CPU robando desde ←(15,15)) — el log ordenado (001→${meta.total_lead_pairs}) se reconstruirá al finalizar todos los hilos...`
          : `${(meta.compute_mode || computeMode).toUpperCase()} scheduler active across ${meta.total_lead_pairs} unique lead pairs (GPU from (1,1)→ and CPU stealing from ←(15,15)) — the ordered log (001→${meta.total_lead_pairs}) will be reconstructed once all workers join...`,
        "tag-nash"
      );

      if (ll.activeStream) {
        try { ll.activeStream.close(); } catch (_) {}
      }
      const llWorkersLive = {};
      const es = new EventSource(`/api/lead-lab/stream?job_id=${encodeURIComponent(meta.job_id)}`);
      ll.activeStream = es;

      es.addEventListener("phase", (ev) => {
        try {
          const p = JSON.parse(ev.data);
          if (p.phase === "saving" && $("ll-progress-text")) {
            $("ll-progress-text").textContent = isEs
              ? "Guardando matriz 90×90 en Lead Vault y calculando equilibrios globales..."
              : "Saving 90×90 matrix to Lead Vault and solving global equilibria...";
          }
        } catch (_) {}
      });

      es.addEventListener("cell", (ev) => {
        const d = JSON.parse(ev.data);
        updateLeadLabHeatmapCell(d);
        const wKey = d.compute_worker || "GPU";
        const countsObj = d.worker_cell_counts || {};
        llWorkersLive[wKey] = {
          worker: wKey,
          hardware_device: d.hardware_device || "",
          l1: Number(d.lead_1_idx || 0),
          l2: Number(d.lead_2_idx || 0),
          count: countsObj[wKey] != null ? Number(countsObj[wKey]) : ((llWorkersLive[wKey] && llWorkersLive[wKey].count) || 0) + 1,
          done: false,
        };
        Object.keys(countsObj).forEach((wk) => {
          if (llWorkersLive[wk]) llWorkersLive[wk].count = Number(countsObj[wk]);
        });
        renderLeadLabWorkersStrip(llWorkersLive);

        const pct = Math.min(100, (Number(d.completed || 0) / Math.max(1, Number(d.total || UI_CONFIG.DEFAULT_LEAD_PAIRS))) * 100);
        const modesPerCell =
          meta.total_lead_pairs > 0
            ? Math.round((meta.num_t1_modes * meta.num_t2_modes) / meta.total_lead_pairs)
            : UI_CONFIG.DEFAULT_MODES_PER_CELL;
        const modesDone = Number(d.completed || 0) * modesPerCell;
        const modesTotal = meta.num_t1_modes * meta.num_t2_modes;
        const wTag = d.compute_worker ? `[${d.compute_worker}] ` : "";
        if ($("ll-progress-fill")) $("ll-progress-fill").style.width = `${pct.toFixed(1)}%`;
        if ($("ll-progress-text")) {
          $("ll-progress-text").textContent = isEs
            ? `${wTag}${d.completed} / ${d.total} pares de lead (${modesDone.toLocaleString()} / ${modesTotal.toLocaleString()} modos)`
            : `${wTag}${d.completed} / ${d.total} lead pairs (${modesDone.toLocaleString()} / ${modesTotal.toLocaleString()} modes)`;
        }
        if ($("ll-progress-eta")) {
          const hwInfo = d.hardware_device ? `${d.hardware_device} · ` : "";
          $("ll-progress-eta").textContent = `${hwInfo}${d.elapsed_s}s · ETA ~${d.eta_s}s`;
        }
      });

      es.addEventListener("done", (ev) => {
        const fullRes = JSON.parse(ev.data);
        es.close();
        ll.activeStream = null;
        ll.running = false;
        ll.result = fullRes;
        Object.keys(llWorkersLive).forEach((wk) => {
          llWorkersLive[wk].done = true;
          if (fullRes.worker_cell_counts && fullRes.worker_cell_counts[wk] != null) {
            llWorkersLive[wk].count = Number(fullRes.worker_cell_counts[wk]);
          }
        });
        renderLeadLabWorkersStrip(llWorkersLive);
        ll.currentMatchupHash = fullRes.matchup_hash || "";
        ll.cachedDeepAuditKeys = new Set(fullRes.cached_deep_audit_keys || []);
        updateLeadLabControlsUI();
        updateLeadLabExportButtons(fullRes.vault_run_id || "");
        if ($("ll-progress-fill")) $("ll-progress-fill").style.width = "100%";
        if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot done";

        // Reconstruct complete, strictly ordered (1,1 -> 15,15) hardware-tagged Lead Lab CLI log AFTER all workers join
        clearLeadLabCli();
        const hwCounts = fullRes.worker_cell_counts || {};
        const hwSplitStr = Object.entries(hwCounts)
          .sort((a, b) => a[0].localeCompare(b[0]))
          .map(([wk, cnt]) => `${wk}=${cnt}`)
          .join(" · ");
        const hwDevName = fullRes.hardware_device_name || fullRes.device_used || meta.device;
        appendLeadLabCli(
          "HARDWARE",
          `${hwDevName} · ${hwSplitStr || `${meta.total_lead_pairs} cells`} · ${fullRes.elapsed_s}s`,
          "tag-nash"
        );
        const t1Leads = fullRes.trainer_1_leads || meta.t1_leads || [];
        const t2Leads = fullRes.trainer_2_leads || meta.t2_leads || [];
        const cells2d = fullRes.heatmap_cells || [];
        let seqNum = 0;
        const totPairs = t1Leads.length * t2Leads.length;
        for (let r = 0; r < cells2d.length; r++) {
          const row = cells2d[r] || [];
          for (let c = 0; c < row.length; c++) {
            const cell = row[c];
            if (!cell || typeof cell.score !== "number") continue;
            seqNum += 1;
            const l1Pair = t1Leads[r] || ["?", "?"];
            const l2Pair = t2Leads[c] || ["?", "?"];
            const sc = Number(cell.score || 0);
            const cv = Number(cell.cvar_10 || 0);
            const backStr = (cell.best_t1_bench || []).join("+");
            const wLbl = cell.compute_worker || (String(fullRes.device_used || "").startsWith("cuda") ? "GPU" : "CPU-W1");
            const cTag = `${wLbl} ${String(seqNum).padStart(3, "0")}/${totPairs}`;
            appendLeadLabCli(
              cTag,
              `${l1Pair[0]}+${l1Pair[1]} vs ${l2Pair[0]}+${l2Pair[1]} → v*=${sc >= 0 ? "+" : ""}${sc.toFixed(2)} (CVaR₁₀ ${cv >= 0 ? "+" : ""}${cv.toFixed(2)}) · Back: ${backStr}`,
              sc >= 0.12 ? "tag-win" : sc <= -0.12 ? "tag-err" : ""
            );
          }
        }

        const topBring = (fullRes.trainer_1_top_brings && fullRes.trainer_1_top_brings[0]) || null;
        const gv = Number(fullRes.global_game_value || 0);
        appendLeadLabCli(
          "NASH",
          topBring
            ? `Global ${fullRes.num_t1_modes}×${fullRes.num_t2_modes} LP solved in ${fullRes.elapsed_s}s · v*=${gv >= 0 ? "+" : ""}${gv.toFixed(3)} · #1 Bring: ${topBring.lead_species.join("+")} [${topBring.bench_species.join("/")}] (${(topBring.nash_weight * 100).toFixed(1)}%)`
            : `Global ${fullRes.num_t1_modes}×${fullRes.num_t2_modes} LP solved in ${fullRes.elapsed_s}s · v*=${gv >= 0 ? "+" : ""}${gv.toFixed(3)}`,
          "tag-nash"
        );
        if (fullRes.vault_run_id) {
          appendLeadLabCli(
            "VAULT",
            isEs
              ? `Matchup guardado automáticamente en DuckDB Vault (${fullRes.vault_run_id.slice(0, 10)}).`
              : `Matchup auto-saved to DuckDB Vault (${fullRes.vault_run_id.slice(0, 10)}).`,
            "tag-win"
          );
        }
        if (statusEl) {
          statusEl.textContent = isEs
            ? `Equilibrio de Nash ${fullRes.num_t1_modes}×${fullRes.num_t2_modes} completado en ${fullRes.elapsed_s}s (${fullRes.device_used}) y guardado en Vault.`
            : `${fullRes.num_t1_modes}×${fullRes.num_t2_modes} Nash Equilibrium complete in ${fullRes.elapsed_s}s (${fullRes.device_used}) and saved to Vault.`;
        }
        renderLeadLabPodium(fullRes);
        if (fullRes.trainer_1_top_brings && fullRes.trainer_1_top_brings.length && fullRes.trainer_2_top_brings && fullRes.trainer_2_top_brings.length) {
          const top1 = fullRes.trainer_1_top_brings[0];
          const top2 = fullRes.trainer_2_top_brings[0];
          selectLeadLabCell(top1.lead_idx, top2.lead_idx, top1.bench_idx, top2.bench_idx);
        }
        refreshLeadLabVault();
        scheduleLeadLabCacheLookup(0);
      });

      es.addEventListener("cancelled", () => {
        es.close();
        ll.activeStream = null;
        ll.running = false;
        updateLeadLabControlsUI();
        if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot";
        appendLeadLabCli("STOP", isEs ? "Simulación detenida limpiamente por el usuario." : "Sweep cleanly cancelled by user.", "tag-stop");
        if (statusEl) statusEl.textContent = isEs ? "Simulación detenida por el usuario." : "Simulation cancelled by user.";
      });

      es.addEventListener("error", (ev) => {
        let msg = "Stream error";
        try {
          if (ev && ev.data) msg = JSON.parse(ev.data).error || msg;
        } catch (_) {}
        es.close();
        ll.activeStream = null;
        ll.running = false;
        updateLeadLabControlsUI();
        if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot error";
        appendLeadLabCli("ERR", msg, "tag-err");
        if (statusEl) statusEl.textContent = `Error: ${msg}`;
      });
    } catch (err) {
      ll.running = false;
      updateLeadLabControlsUI();
      appendLeadLabCli("ERR", String(err), "tag-err");
      if (statusEl) statusEl.textContent = `Error: ${String(err)}`;
    }
  }

  // Wire Lead Lab Event Listeners
  if ($("ll-t1-roster-select")) {
    $("ll-t1-roster-select").onchange = () => {
      renderLeadLabRosterPreview("t1");
      scheduleLeadLabCacheLookup(50);
    };
  }
  if ($("ll-t2-roster-select")) {
    $("ll-t2-roster-select").onchange = () => {
      renderLeadLabRosterPreview("t2");
      scheduleLeadLabCacheLookup(50);
    };
  }
  if ($("ll-preset-select")) {
    $("ll-preset-select").onchange = () => scheduleLeadLabCacheLookup(50);
  }
  if ($("ll-t1-paste-input")) {
    $("ll-t1-paste-input").oninput = () => scheduleLeadLabCacheLookup(350);
  }
  if ($("ll-t2-paste-input")) {
    $("ll-t2-paste-input").oninput = () => scheduleLeadLabCacheLookup(350);
  }
  if ($("btn-ll-vault-toggle")) {
    $("btn-ll-vault-toggle").onclick = () => {
      state.leadLab.vaultOpen = !state.leadLab.vaultOpen;
      if ($("ll-vault-panel")) {
        $("ll-vault-panel").style.display = state.leadLab.vaultOpen ? "block" : "none";
      }
      if (state.leadLab.vaultOpen) refreshLeadLabVault();
    };
  }
  if ($("btn-ll-vault-close")) {
    $("btn-ll-vault-close").onclick = () => {
      state.leadLab.vaultOpen = false;
      if ($("ll-vault-panel")) $("ll-vault-panel").style.display = "none";
    };
  }
  if ($("ll-vault-search")) {
    let vaultSearchTimer = null;
    $("ll-vault-search").oninput = (ev) => {
      state.leadLab.vaultSearch = String(ev.target.value || "").trim();
      if (vaultSearchTimer) clearTimeout(vaultSearchTimer);
      vaultSearchTimer = setTimeout(refreshLeadLabVault, 180);
    };
  }
  if ($("ll-vault-t1-filter")) {
    $("ll-vault-t1-filter").onchange = (ev) => {
      state.leadLab.vaultFilterT1 = String(ev.target.value || "");
      refreshLeadLabVault();
    };
  }
  document.querySelectorAll("[data-ll-adv]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.leadLab.vaultFilterAdv = btn.dataset.llAdv || "";
      document.querySelectorAll("[data-ll-adv]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      refreshLeadLabVault();
    });
  });
  if ($("btn-ll-cache-load")) {
    $("btn-ll-cache-load").onclick = () => {
      if (state.leadLab.cacheHit && state.leadLab.cacheHit.run_id) {
        loadLeadLabFromVault(state.leadLab.cacheHit.run_id);
      }
    };
  }
  if ($("btn-ll-cache-rerun")) {
    $("btn-ll-cache-rerun").onclick = () => launchLeadLabSweep();
  }
  if ($("btn-ll-t1-paste")) {
    $("btn-ll-t1-paste").onclick = () => {
      state.leadLab.t1UsePaste = !state.leadLab.t1UsePaste;
      updateLeadLabControlsUI();
      scheduleLeadLabCacheLookup(100);
    };
  }
  if ($("btn-ll-t2-paste")) {
    $("btn-ll-t2-paste").onclick = () => {
      state.leadLab.t2UsePaste = !state.leadLab.t2UsePaste;
      updateLeadLabControlsUI();
      scheduleLeadLabCacheLookup(100);
    };
  }
  if ($("btn-ll-t2-mode-full")) {
    $("btn-ll-t2-mode-full").onclick = () => {
      state.leadLab.t2Mode = "full";
      updateLeadLabControlsUI();
      scheduleLeadLabCacheLookup(100);
    };
  }
  if ($("btn-ll-t2-mode-scout")) {
    $("btn-ll-t2-mode-scout").onclick = () => {
      state.leadLab.t2Mode = "scout";
      updateLeadLabControlsUI();
      scheduleLeadLabCacheLookup(100);
    };
  }
  async function loadLeadLabScoutFiles(fileList) {
    const files = Array.from(fileList || []).slice(0, 3);
    if (!files.length) return;
    const loaded = [];
    for (const f of files) {
      loaded.push({ filename: f.name, raw_input: await f.text() });
    }
    state.leadLab.scoutReplays = loaded;
    if ($("ll-scout-files-label")) {
      $("ll-scout-files-label").textContent = loaded.map((x) => x.filename).join(" · ");
    }
    updateLeadLabControlsUI();
  }
  if ($("ll-scout-file-input")) {
    $("ll-scout-file-input").onchange = async (ev) => {
      await loadLeadLabScoutFiles(ev.target.files);
      ev.target.value = "";
    };
  }
  if ($("ll-scout-dropzone")) {
    const llDz = $("ll-scout-dropzone");
    llDz.addEventListener("dragover", (e) => {
      e.preventDefault();
      llDz.classList.add("dragover");
    });
    llDz.addEventListener("dragleave", () => llDz.classList.remove("dragover"));
    llDz.addEventListener("drop", async (e) => {
      e.preventDefault();
      llDz.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        await loadLeadLabScoutFiles(e.dataTransfer.files);
      }
    });
  }
  if ($("btn-ll-t2-solve-sp")) {
    $("btn-ll-t2-solve-sp").onclick = async () => {
      const isEs = state.lang === "es";
      const msgEl = $("ll-scout-status-msg");
      const ll = state.leadLab;
      if (msgEl) msgEl.textContent = isEs ? "Resolviendo 66-SP con Smogon Champions..." : "Solving opponent 66-SP with Smogon Champions...";
      try {
        const body = {
          replays: ll.scoutReplays,
          t2_ots_paste_text: ($("ll-t2-ots-input") && $("ll-t2-ots-input").value.trim()) || "",
        };
        if (ll.t1UsePaste) body.t1_paste_text = ($("ll-t1-paste-input") && $("ll-t1-paste-input").value.trim()) || "";
        else body.t1_roster_id = ($("ll-t1-roster-select") && $("ll-t1-roster-select").value) || "";
        const res = await fetch("/api/lead-lab/infer-opponent", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const d = await res.json();
        if (!res.ok || !d.ok) {
          if (msgEl) msgEl.textContent = `Error: ${d.error || "Inference failed"}`;
          return;
        }
        ll.t2Inference = d;
        ll.t2UserSpreads = {};
        (d.pokemon || []).forEach((m) => {
          ll.t2UserSpreads[m.base_species] = Object.assign({}, m.active_spread || m.default_spread);
        });
        if (msgEl) {
          msgEl.textContent = isEs
            ? `66-SP rival acotado desde ${d.games_pooled} partida(s). Ajusta sliders si deseas y pulsa Simular.`
            : `Opponent 66-SP bounded from ${d.games_pooled} game(s). Adjust sliders if desired and click Run.`;
        }
        renderLeadLabClampedSpPanel();
      } catch (err) {
        if (msgEl) msgEl.textContent = `Error: ${String(err)}`;
      }
    };
  }
  if ($("btn-ll-t2-reset-all")) {
    $("btn-ll-t2-reset-all").onclick = () => {
      const inf = state.leadLab.t2Inference;
      if (!inf) return;
      (inf.pokemon || []).forEach((m) => {
        state.leadLab.t2UserSpreads[m.base_species] = Object.assign({}, m.default_spread);
      });
      renderLeadLabClampedSpPanel();
    };
  }
  async function cancelLeadLabSweep() {
    const isEs = state.lang === "es";
    try {
      await fetch("/api/lead-lab/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
    } catch (_) {}
    if (state.leadLab.activeStream) {
      try { state.leadLab.activeStream.close(); } catch (_) {}
      state.leadLab.activeStream = null;
    }
    state.leadLab.running = false;
    updateLeadLabControlsUI();
    if ($("ll-status-dot")) $("ll-status-dot").className = "status-dot";
    appendLeadLabCli("STOP", isEs ? "Simulación detenida por el usuario." : "Simulation cancelled by user.", "tag-stop");
    if ($("ll-status-msg")) {
      $("ll-status-msg").textContent = isEs
        ? "Simulación detenida por el usuario."
        : "Simulation cancelled by user.";
    }
  }

  if ($("btn-ll-launch")) $("btn-ll-launch").onclick = launchLeadLabSweep;
  if ($("btn-ll-cancel")) $("btn-ll-cancel").onclick = cancelLeadLabSweep;
  if ($("btn-ll-cancel-bar")) $("btn-ll-cancel-bar").onclick = cancelLeadLabSweep;
  if ($("btn-ll-toggle-cli")) {
    $("btn-ll-toggle-cli").onclick = () => {
      const box = $("ll-cli-console");
      if (!box) return;
      box.style.display = box.style.display === "none" ? "block" : "none";
    };
  }
  if ($("btn-ll-deep-audit")) {
    $("btn-ll-deep-audit").onclick = async () => {
      const ll = state.leadLab;
      const res = ll.result;
      if (!res || !ll.jobId || ll.selectedLead1 === null) return;
      const isEs = state.lang === "es";
      const reqL1 = ll.selectedLead1;
      const reqL2 = ll.selectedLead2;
      const reqB1 = ll.selectedBench1;
      const reqB2 = ll.selectedBench2;
      const reqSeq = ++ll.deepAuditReqSeq;
      const cell = res.heatmap_cells[reqL1][reqL2];
      const b1Pair = (cell.t1_bench_labels && cell.t1_bench_labels[reqB1]) || [];
      const b2Pair = (cell.t2_bench_labels && cell.t2_bench_labels[reqB2]) || [];
      const wantCanonKey = canonicalLeadLabCellKey(cell.lead_1, b1Pair, cell.lead_2, b2Pair);
      const nb1 = (cell.t1_bench_labels || []).length || 1;
      const nb2 = (cell.t2_bench_labels || []).length || 1;
      const m1Idx = reqL1 * nb1 + reqB1;
      const m2Idx = reqL2 * nb2 + reqB2;
      const deepBox = $("ll-deep-audit-box");
      appendLeadLabCli(
        "DEEP",
        `Running unpruned Turn-1 Tensor Core audit (${cell.lead_1.join("+")} [${b1Pair.join("/")}] vs ${cell.lead_2.join("+")} [${b2Pair.join("/")}], K=128)...`,
        "tag-deep"
      );
      if (deepBox) {
        deepBox.style.display = "flex";
        deepBox.innerHTML = `<div class="muted-sm">${isEs ? "Ejecutando Tensor Core sin poda (K=128) para este 4v4..." : "Running full unpruned Turn-1 Tensor Core audit (K=128)..."}</div>`;
      }
      try {
        const resp = await fetch("/api/lead-lab/deep-turn1", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_id: ll.jobId,
            mode_1_idx: m1Idx,
            mode_2_idx: m2Idx,
            lead_1: cell.lead_1,
            bench_1: b1Pair,
            lead_2: cell.lead_2,
            bench_2: b2Pair,
            num_mc: 128,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          if (reqSeq === ll.deepAuditReqSeq) {
            appendLeadLabCli("ERR", d.error || "Deep audit failed", "tag-err");
            if (deepBox) deepBox.innerHTML = `<div class="muted-sm" style="color:#fda4af">Error: ${escapeHtml(d.error || "Audit failed")}</div>`;
          }
          return;
        }
        if (d.audit_cell_key) {
          if (!ll.cachedDeepAuditKeys) ll.cachedDeepAuditKeys = new Set();
          ll.cachedDeepAuditKeys.add(d.audit_cell_key);
          if (!ll.batchAuditsByKey) ll.batchAuditsByKey = {};
          ll.batchAuditsByKey[d.audit_cell_key] = d;
        }
        appendLeadLabCli(
          "DEEP",
          `${d.from_vault_cache ? "[VAULT CACHE] " : ""}Audit done in ${d.elapsed_s}s [${(d.matrix_shape || []).join("×")}] · v*=${Number(d.nash_value || 0) >= 0 ? "+" : ""}${Number(d.nash_value || 0).toFixed(3)} · #1: ${(d.top_actions && d.top_actions[0] && d.top_actions[0].desc) || ""}`,
          "tag-deep"
        );
        // Guard against stale async race: ONLY paint the box if user is still viewing this exact cell & species match!
        const stillSameCell =
          reqSeq === ll.deepAuditReqSeq &&
          ll.selectedLead1 === reqL1 &&
          ll.selectedLead2 === reqL2 &&
          ll.selectedBench1 === reqB1 &&
          ll.selectedBench2 === reqB2;
        const speciesMatch =
          !d.mode_1 ||
          !d.mode_2 ||
          canonicalLeadLabCellKey(
            d.mode_1.lead_species,
            d.mode_1.bench_species,
            d.mode_2.lead_species,
            d.mode_2.bench_species
          ) === wantCanonKey;
        if (stillSameCell && speciesMatch) {
          ll.deepAudit = d;
          renderLeadLabDrilldown();
          renderLeadLabDeepAuditBox(d);
        }
        renderLeadLabPlaybook();
        refreshLeadLabVault();
      } catch (err) {
        if (reqSeq === ll.deepAuditReqSeq) {
          appendLeadLabCli("ERR", String(err), "tag-err");
          if (deepBox) deepBox.innerHTML = `<div class="muted-sm" style="color:#fda4af">Error: ${escapeHtml(String(err))}</div>`;
        }
      }
    };
  }

  if ($("btn-ll-pb-by-mine")) {
    $("btn-ll-pb-by-mine").onclick = () => {
      state.leadLab.playbookMode = "by_mine";
      state.leadLab.playbookSelectedIdx = null;
      renderLeadLabPlaybook();
    };
  }
  if ($("btn-ll-pb-by-opp")) {
    $("btn-ll-pb-by-opp").onclick = () => {
      state.leadLab.playbookMode = "by_opp";
      state.leadLab.playbookSelectedIdx = null;
      renderLeadLabPlaybook();
    };
  }
  if ($("btn-ll-deep-batch")) {
    $("btn-ll-deep-batch").onclick = async () => {
      const ll = state.leadLab;
      if (!ll.jobId || !ll.result) return;
      const { pairs } = _getActivePlaybookPairs();
      if (!pairs.length) return;
      const isEs = state.lang === "es";
      const btn = $("btn-ll-deep-batch");
      btn.disabled = true;
      const origHtml = btn.innerHTML;
      btn.textContent = isEs ? `Auditando ${pairs.length} pares (K=128)...` : `Auditing ${pairs.length} pairs (K=128)...`;
      appendLeadLabCli("DEEP", `Running batch K=128 unpruned Turn-1 audits for ${pairs.length} Playbook pairs...`, "tag-deep");
      try {
        const resp = await fetch("/api/lead-lab/deep-turn1-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_id: ll.jobId,
            num_mc: 128,
            pairs: pairs.map((p) => ({
              mode_1_idx: p.mode_1_idx,
              mode_2_idx: p.mode_2_idx,
              lead_1: p.lead_1,
              bench_1: p.bench_1,
              lead_2: p.lead_2,
              bench_2: p.bench_2,
            })),
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          appendLeadLabCli("ERR", data.error || "Batch deep audit failed", "tag-err");
          return;
        }
        if (!ll.cachedDeepAuditKeys) ll.cachedDeepAuditKeys = new Set();
        if (!ll.batchAuditsByKey) ll.batchAuditsByKey = {};
        for (const aud of data.audits || []) {
          if (aud && aud.audit_cell_key) {
            ll.cachedDeepAuditKeys.add(aud.audit_cell_key);
            ll.batchAuditsByKey[aud.audit_cell_key] = aud;
          }
        }
        appendLeadLabCli(
          "DEEP",
          `Batch K=128 complete: ${data.count} pairs (${data.cached_count} Vault hits, ${data.computed_count} freshly computed).`,
          "tag-deep"
        );
        renderLeadLabPlaybook();
        renderLeadLabDrilldown();
        refreshLeadLabVault();
      } catch (err) {
        appendLeadLabCli("ERR", String(err), "tag-err");
      } finally {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    };
  }

  // -------------------------------------------------------------------------
  // Legal Disclaimer & Third-Party Vendor Credits Modal (Bilingual ES/EN)
  // -------------------------------------------------------------------------
  function renderLegalModalBody() {
    const box = $("legal-modal-content");
    if (!box) return;
    const isEs = state.lang === "es";
    if ($("lbl-legal-modal-title")) {
      $("lbl-legal-modal-title").textContent = isEs
        ? "Aviso Legal, Propiedad Intelectual y Créditos de Terceros"
        : "Legal Notice, Intellectual Property & Third-Party Credits";
    }
    const rows = [
      {
        name: "Pokéos",
        url: "https://www.pokeos.com/",
        role: isEs
          ? "Sprites Pokémon (128×128), íconos de objetos y Megapiedras (24×24), y catálogos Regulation M-C / M-D"
          : "Pokémon sprites (128×128), held item & Mega Stone icons (24×24), and Regulation M-C / M-D catalogs",
        lic: isEs ? "Activos Pokémon © Nintendo / Creatures / GAME FREAK / TPCi" : "Pokémon assets © Nintendo / Creatures / GAME FREAK / TPCi",
      },
      {
        name: "@smogon/calc (v0.12.0)",
        url: "https://github.com/smogon/damage-calc",
        role: isEs ? "Motor oficial de cálculo de daño Champions (bundle offline)" : "Official Champions damage calculation engine (offline bundle)",
        lic: "MIT (© Honko & contributors)",
      },
      {
        name: "Pokémon Showdown",
        url: "https://github.com/smogon/pokemon-showdown",
        role: isEs ? "Reproductor de replays (replay-embed.js) y datos del mod Champions" : "Replay player (replay-embed.js) & Champions mod data",
        lic: "MIT (© Guangcong Luo / Zarel & contributors)",
      },
      {
        name: "MunchStats",
        url: "https://www.munchstats.com/",
        role: isEs ? "Resultados de torneos regionales VGC y estadísticas de uso meta" : "Regional VGC tournament standings & meta usage stats",
        lic: isEs ? "Dataset comunitario" : "Community dataset",
      },
      {
        name: "PyTorch",
        url: "https://pytorch.org/",
        role: isEs ? "Motor GPU/CPU del Tensor Core y evaluación 8-Pillar Victory Equity" : "GPU/CPU Tensor Core state machine & 8-pillar equity engine",
        lic: "BSD-3-Clause",
      },
      {
        name: "DuckDB",
        url: "https://duckdb.org/",
        role: isEs ? "Base de datos en memoria y almacenamiento persistente OTS / Lead Lab Vault" : "In-memory SQL engine & persistent OTS / Lead Lab Matchup Vault",
        lic: "MIT",
      },
      {
        name: "SciPy & HiGHS",
        url: "https://scipy.org/",
        role: isEs ? "Solver exacto de Equilibrio de Nash (LP HiGHS) y calibración L-BFGS-B" : "Exact Zero-Sum Nash LP solver (HiGHS) & L-BFGS-B weight tuner",
        lic: "BSD-3-Clause / MIT (HiGHS)",
      },
      {
        name: "NumPy",
        url: "https://numpy.org/",
        role: isEs ? "Álgebra matricial y puente numérico de tensores" : "Vectorized numerical arrays & tensor bridges",
        lic: "BSD-3-Clause",
      },
      {
        name: "PyMiniRacer & V8",
        url: "https://github.com/bpcreech/PyMiniRacer",
        role: isEs ? "Sandbox JS V8 en proceso sin Node.js para Smogon Champions Calc" : "In-process V8 sandbox (zero Node.js) for Smogon Champions Calc",
        lic: "ISC / BSD-3-Clause (V8)",
      },
    ];

    const tableRowsHtml = rows
      .map(
        (r) => `<tr>
          <td><a href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer"><strong>${escapeHtml(r.name)}</strong></a></td>
          <td>${escapeHtml(r.role)}</td>
          <td>${escapeHtml(r.lic)}</td>
        </tr>`
      )
      .join("");

    box.innerHTML = `
      <div class="legal-callout">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px">
          <span class="community-chip"><img src="/assets/community/pokemmunity.png" alt="Pokémmunity MÉXICO" /><strong>Pokémmunity</strong></span>
          <span class="community-chip"><img src="/assets/community/pokemex.png" alt="PokéMex" /><strong>PokéMex</strong></span>
          <strong>${isEs ? "Agradecimiento Especial a la Comunidad" : "Special Community Thanks"}</strong>
        </div>
        ${
          isEs
            ? "Muchas gracias a los chats grupales de Pokémmunity MÉXICO y PokéMex por todo su apoyo, pruebas y comentarios que ayudaron a mejorar Coach Porygon VGC."
            : "Special thanks to the Pokémmunity MÉXICO and PokéMex group chats for their continuous support, testing, and feedback to improve Coach Porygon VGC."
        }
      </div>
      <div class="legal-callout">
        <strong>${isEs ? "100% Proyecto Fan — Sin Fines de Lucro (Nunca Monetizado)" : "100% Fan-Made Project — Strictly Non-Commercial (Never Monetized)"}</strong><br/>
        ${
          isEs
            ? "Coach Porygon VGC es una herramienta gratuita hecha por fans para fans del VGC competitivo. Nunca tendrá anuncios, suscripciones, muros de pago ni monetización."
            : "Coach Porygon VGC is a free tool built by fans for competitive VGC fans. It will never have ads, paywalls, subscriptions, or monetization."
        }
      </div>
      <div class="legal-callout warn">
        <strong>${isEs ? "Propiedad Intelectual de Pokémon" : "Pokémon Intellectual Property Disclaimer"}</strong><br/>
        ${
          isEs
            ? "Pokémon, Pokémon Champions y todos los nombres de especies, formas, Megaevoluciones, movimientos, objetos, habilidades y sprites son marcas registradas y propiedad intelectual de © 1995–2026 Nintendo, Creatures Inc., GAME FREAK inc. y The Pokémon Company. Este proyecto no está afiliado, respaldado ni patrocinado por ellos. La licencia AGPLv3 del repositorio cubre exclusivamente el código fuente original y excluye todos los activos y marcas de Pokémon."
            : "Pokémon, Pokémon Champions, and all species names, forms, Mega Evolutions, moves, items, abilities, and sprites are registered trademarks and copyrights of © 1995–2026 Nintendo, Creatures Inc., GAME FREAK inc., and The Pokémon Company. This project is not affiliated with, endorsed by, or sponsored by them. The repository's AGPLv3 license applies strictly to original source code and excludes all Pokémon IP and sprites."
        }
      </div>
      <table class="legal-table">
        <thead>
          <tr>
            <th>${isEs ? "Proveedor / Fuente" : "Vendor / Source"}</th>
            <th>${isEs ? "Uso en Coach Porygon VGC" : "Role in Coach Porygon VGC"}</th>
            <th>${isEs ? "Licencia / Derechos" : "License / Rights"}</th>
          </tr>
        </thead>
        <tbody>${tableRowsHtml}</tbody>
      </table>
      <div class="muted-xs">
        ${
          isEs
            ? "Licencia del código fuente: GNU AGPLv3 (ver LICENSE y THIRD_PARTY_NOTICES.md en el repositorio). Contacto para titulares de derechos: esquedevil94@gmail.com."
            : "Source code license: GNU AGPLv3 (see LICENSE and THIRD_PARTY_NOTICES.md in the repository). Rights-holder removal contact: esquedevil94@gmail.com."
        }
      </div>
    `;
  }

  function updateLegalFooterAndModalCopy() {
    const isEs = state.lang === "es";
    if ($("lbl-footer-community")) {
      $("lbl-footer-community").textContent = isEs
        ? "Agradecimiento especial a los grupos Pokémmunity y PokéMex por su apoyo y comentarios para mejorar la app."
        : "Special thanks to the Pokémmunity and PokéMex group chats for their support and feedback to improve the app.";
    }
    if ($("lbl-footer-fan-pill")) {
      $("lbl-footer-fan-pill").textContent = isEs
        ? "FAN-MADE · 100% NO COMERCIAL"
        : "FAN-MADE · 100% NON-COMMERCIAL";
    }
    if ($("lbl-footer-disclaimer")) {
      $("lbl-footer-disclaimer").textContent = isEs
        ? "Proyecto hecho por fans para fans, nunca monetizado. Pokémon, nombres y sprites © Nintendo / Creatures Inc. / GAME FREAK inc. / The Pokémon Company. Sin afiliación ni patrocinio oficial."
        : "Fan-made for fans, never monetized. Pokémon, names & sprites © Nintendo / Creatures Inc. / GAME FREAK inc. / The Pokémon Company. Not affiliated or endorsed.";
    }
    if ($("lbl-footer-credits")) {
      $("lbl-footer-credits").innerHTML =
        `${isEs ? "Créditos:" : "Credits:"} ` +
        `<a href="https://www.pokeos.com/" target="_blank" rel="noopener noreferrer">Pokéos</a> · ` +
        `<a href="https://github.com/smogon/damage-calc" target="_blank" rel="noopener noreferrer">@smogon/calc</a> · ` +
        `<a href="https://github.com/smogon/pokemon-showdown" target="_blank" rel="noopener noreferrer">Pokémon Showdown</a> · ` +
        `<a href="https://www.munchstats.com/" target="_blank" rel="noopener noreferrer">MunchStats</a> · ` +
        `PyTorch · DuckDB · SciPy/HiGHS · NumPy · MiniRacer`;
    }
    if ($("btn-open-legal-modal")) {
      $("btn-open-legal-modal").textContent = isEs ? "Legal y Créditos" : "Legal & Credits";
    }
    renderLegalModalBody();
  }

  if ($("btn-open-legal-modal")) {
    $("btn-open-legal-modal").onclick = () => {
      renderLegalModalBody();
      if ($("legal-modal")) $("legal-modal").style.display = "flex";
    };
  }
  if ($("btn-close-legal-modal")) {
    $("btn-close-legal-modal").onclick = () => {
      if ($("legal-modal")) $("legal-modal").style.display = "none";
    };
  }
  if ($("legal-modal")) {
    $("legal-modal").onclick = (ev) => {
      if (ev.target === $("legal-modal")) $("legal-modal").style.display = "none";
    };
  }

  // -------------------------------------------------------------------------
  // Guided 5-Stage VGC Training Loop, Active Team Sync & Ask Coach Q&A Drawer
  // -------------------------------------------------------------------------
  state.activeTeamRosterId = "";
  state.trainingProgress = null;
  state.coachQaMessages = [];
  state.coachQaLoading = false;

  async function refreshTrainingProgress(rosterIdOpt) {
    try {
      const rid = rosterIdOpt !== undefined ? rosterIdOpt : (state.activeTeamRosterId || "");
      const q = rid ? `?roster_id=${encodeURIComponent(rid)}` : "";
      const res = await fetch(`/api/training/progress${q}`);
      const d = await res.json();
      if (d && d.ok) {
        state.trainingProgress = d;
        if (d.active_team_roster_id) {
          state.activeTeamRosterId = d.active_team_roster_id;
        }
        renderActiveTeamAndTrainingRoadmap();
      }
    } catch (_) {}
  }

  async function setActiveTrainingTeam(rosterId) {
    const cleanId = String(rosterId || "").trim();
    state.activeTeamRosterId = cleanId;
    populatePrepRosterSelect();
    populateLeadLabRosterSelects();
    if (cleanId && !state.previewData && !state.selectedRosterId.t1) {
      selectSavedRoster("t1", cleanId);
    }
    try {
      const res = await fetch("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active_team_roster_id: cleanId }),
      });
      const d = await res.json();
      if (d && d.training_progress) {
        state.trainingProgress = d.training_progress;
      } else {
        await refreshTrainingProgress(cleanId);
      }
    } catch (_) {
      await refreshTrainingProgress(cleanId);
    }
    renderActiveTeamAndTrainingRoadmap();
    if (state.activeStep === "team-analyzer") {
      if ($("ta-roster-select")) $("ta-roster-select").value = cleanId;
      runTeamAnalyzer();
    } else if (state.activeStep === "analytics") {
      loadAndRenderAnalytics(normalizeTeamFolderSlug(cleanId) || undefined);
    }
  }

  function executeRecommendedTrainingTarget(target) {
    if (target === "team-db") {
      setStep("team-db");
      if ($("tdb-import-drawer")) $("tdb-import-drawer").style.display = "block";
      renderTeamDbCards();
    } else if (target === "team-analyzer") {
      openTeamAnalyzerView(state.activeTeamRosterId);
    } else if (target === "prep-speed") {
      openPrepToolsView("speed_tiers", state.activeTeamRosterId);
    } else if (target === "prep-damage") {
      openPrepToolsView("damage_matrix", state.activeTeamRosterId);
    } else if (target === "lead-lab") {
      openLeadLabView(state.activeTeamRosterId);
    } else if (target === "bo3") {
      openBo3CoachView();
    } else if (target === "analytics") {
      openAnalyticsView();
    }
  }

  function renderActiveTeamAndTrainingRoadmap() {
    const isEs = state.lang === "es";
    const isSci = state.style === "scientific";
    const rosters = (state.app && state.app.rosters) || [];
    const ownRosters = rosters.filter((r) => (r.team_scope || "own") !== "rival");
    const prog = state.trainingProgress || (state.app && state.app.training_progress) || null;

    if (!state.activeTeamRosterId && prog && prog.active_team_roster_id) {
      state.activeTeamRosterId = prog.active_team_roster_id;
    } else if (!state.activeTeamRosterId && ownRosters.length) {
      state.activeTeamRosterId = ownRosters[0].roster_id;
    }

    // 1. Sync Topbar Active Team Dropdown
    const topSel = $("topbar-active-team-select");
    if (topSel) {
      if (!ownRosters.length) {
        topSel.innerHTML = `<option value="">${isEs ? "Importar Equipo..." : "Import Team..."}</option>`;
      } else {
        topSel.innerHTML = ownRosters
          .map(
            (r) =>
              `<option value="${escapeHtml(r.roster_id)}">${escapeHtml(r.display_name || r.roster_id)}</option>`
          )
          .join("");
        if (state.activeTeamRosterId && ownRosters.some((r) => r.roster_id === state.activeTeamRosterId)) {
          topSel.value = state.activeTeamRosterId;
        }
      }
    }

    // 2. First-Time Quickstart Strip
    const qsBanner = $("home-quickstart-banner");
    if (qsBanner) {
      if (prog && prog.needs_quickstart) {
        qsBanner.style.display = "block";
        qsBanner.innerHTML = `<div class="quickstart-inner">
          <div class="quickstart-copy">
            <strong>${isEs ? "Inicio Rápido (1 Minuto)" : "1-Minute Quickstart"}</strong>
            <span class="muted-xs">${
              isEs
                ? "Configura tu nickname de Showdown e importa tu equipo 66-SP para desbloquear auto-POV y seguimiento personalizado."
                : "Set your Showdown nickname and import your 66-SP team to unlock automatic POV detection and per-team tracking."
            }</span>
          </div>
          <div class="quickstart-actions">
            <input type="text" id="qs-nick-input" class="prep-select-sm" value="${escapeHtml(state.showdownNicknames || "")}" placeholder="${isEs ? "Tu nickname Showdown..." : "Your Showdown nick..."}" />
            <button type="button" class="btn btn-ghost btn-xs" id="btn-qs-save-nick">${isEs ? "Guardar Nick" : "Save Nick"}</button>
            <button type="button" class="btn btn-greatball btn-xs" id="btn-qs-import-team">+ ${isEs ? "Importar Equipo 66-SP" : "Import 66-SP Team"}</button>
          </div>
        </div>`;
        if ($("btn-qs-save-nick")) {
          $("btn-qs-save-nick").onclick = async () => {
            const nv = ($("qs-nick-input") && $("qs-nick-input").value.trim()) || "";
            state.showdownNicknames = nv;
            if ($("setup-my-nicknames")) $("setup-my-nicknames").value = nv;
            await fetch("/api/profile", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ showdown_nicknames: nv }),
            });
            await refreshTrainingProgress();
          };
        }
        if ($("btn-qs-import-team")) {
          $("btn-qs-import-team").onclick = () => executeRecommendedTrainingTarget("team-db");
        }
      } else {
        qsBanner.style.display = "none";
      }
    }

    // 3. Guided 5-Stage VGC Training Loop Roadmap
    const roadmap = $("home-training-roadmap");
    if (!roadmap) return;
    const st = (prog && prog.stages) || {};
    const s1 = st.stage_1 || {};
    const s2 = st.stage_2 || {};
    const s3 = st.stage_3 || {};
    const s4 = st.stage_4 || {};
    const s5 = st.stage_5 || {};
    const rec = (prog && prog.recommended_next) || { stage: 1, target: "team-analyzer", key: "audit_team" };

    const recLabels = {
      import_team: isEs ? "1. Importar tu Equipo 66-SP →" : "1. Import Your 66-SP Team →",
      audit_team: isEs ? "1. Auditar Cobertura del Equipo →" : "1. Audit Team Coverage →",
      prep_speed: isEs ? "2. Generar Speed Tiers →" : "2. Generate Speed Tiers →",
      prep_damage: isEs ? "2. Generar Matriz de Daño →" : "2. Generate Damage Matrix →",
      drill_leads: isEs ? "3. Simular Leads en 90×90 Lab →" : "3. Drill Leads in 90×90 Lab →",
      review_replay: isEs ? "4. Auditar Replay Bo1 / Bo3 →" : "4. Audit Bo1 / Bo3 Replay →",
      track_session: isEs ? "5. Revisar Progreso en Analítica →" : "5. Review Session Analytics →",
      fix_leads: isEs ? "Pulir Aperturas en Lead Lab →" : "Fix Weak Leads in Lead Lab →",
      iterate_analytics: isEs ? "Ver Evolución en Analítica →" : "Inspect Session Trend →",
    };

    const spritesHtml = ((prog && prog.active_team_sprites) || [])
      .slice(0, 6)
      .map(
        (m) =>
          `<span class="rm-sprite-chip" title="${escapeHtml(m.species)}">${spritePairHtml(m.sprite_url, m.item_sprite_url, m.species, m.item)}</span>`
      )
      .join("");

    const stagesDef = [
      {
        num: 1,
        done: Boolean(s1.done),
        target: s1.team_saved ? "team-analyzer" : "team-db",
        title: isEs ? "Construir & Auditar" : "Build & Audit",
        meta: s1.done
          ? (isEs ? "Cobertura verificada" : "Coverage audited")
          : (isEs ? "Team DB + Analizador" : "Team DB + Analyzer"),
      },
      {
        num: 2,
        done: Boolean(s2.done),
        target: !s2.speed_done ? "prep-speed" : "prep-damage",
        title: isEs ? "Hojas de Torneo" : "Prep Cheat Sheets",
        meta: `${s2.speed_done ? "OK" : "--"} ${isEs ? "Vel." : "Speed"} · ${s2.damage_done ? "OK" : "--"} ${isEs ? "Daño" : "Dmg"}`,
      },
      {
        num: 3,
        done: Boolean(s3.done),
        target: "lead-lab",
        title: isSci ? "Nash Leads 90×90" : (isEs ? "Entrenar Leads" : "Drill Leads"),
        meta: `${Number(s3.vault_count || 0)} ${isEs ? "en Vault" : "in Vault"}`,
      },
      {
        num: 4,
        done: Boolean(s4.done),
        target: "bo3",
        title: isEs ? "Jugar & Auditar" : "Play & Audit",
        meta: `${Number(s4.matches_count || 0)} ${isEs ? "partidas" : "matches"}`,
      },
      {
        num: 5,
        done: Boolean(s5.done),
        target: "analytics",
        title: isEs ? "Medir & Iterar" : "Track & Iterate",
        meta:
          s5.avg_accuracy_pct != null
            ? `${Number(s5.avg_accuracy_pct).toFixed(0)}% ${isSci ? "Nash" : (isEs ? "Prec." : "Acc.")}`
            : (isEs ? "Meta: 3+ partidas" : "Goal: 3+ games"),
      },
    ];

    roadmap.innerHTML = `
      <div class="rm-header">
        <div class="rm-header-left">
          <span class="cyber-pill cyan-pill">${isEs ? "CICLO DE ENTRENAMIENTO VGC" : "GUIDED VGC TRAINING LOOP"}</span>
          <strong class="rm-team-label">${escapeHtml((prog && prog.active_team_name) || (isEs ? "Selecciona tu equipo" : "Select your team"))}</strong>
          <div class="rm-sprites-row">${spritesHtml}</div>
        </div>
        <div class="rm-header-right">
          <button type="button" class="btn btn-ghost btn-xs" id="btn-rm-ask-coach">${isEs ? "Preguntar a Coach Porygon" : "Ask Coach Porygon"}</button>
          <button type="button" class="btn btn-greatball btn-sm" id="btn-rm-next-action">${escapeHtml(recLabels[rec.key] || recLabels.audit_team)}</button>
        </div>
      </div>
      <div class="rm-stages-grid">
        ${stagesDef
          .map(
            (stItem) => `<button type="button" class="rm-stage-card ${stItem.done ? "done" : ""} ${rec.stage === stItem.num ? "recommended" : ""}" data-rm-target="${stItem.target}">
              <div class="rm-stage-top">
                <span class="rm-stage-num">${stItem.done ? UI_ICONS.check : stItem.num}</span>
                <span class="rm-stage-title">${escapeHtml(stItem.title)}</span>
              </div>
              <div class="rm-stage-meta">${escapeHtml(stItem.meta)}</div>
            </button>`
          )
          .join("")}
      </div>
    `;

    const nextBtn = $("btn-rm-next-action");
    if (nextBtn) nextBtn.onclick = () => executeRecommendedTrainingTarget(rec.target);
    const askBtn = $("btn-rm-ask-coach");
    if (askBtn) askBtn.onclick = () => openCoachQaModal();
    roadmap.querySelectorAll("[data-rm-target]").forEach((btn) => {
      btn.addEventListener("click", () => executeRecommendedTrainingTarget(btn.dataset.rmTarget));
    });
  }

  function renderCoachQaContextAndStarters() {
    const isEs = state.lang === "es";
    const ctxEl = $("qa-context-strip");
    const stRow = $("qa-starters-row");
    const feedEl = $("qa-chat-feed");
    const scopeVal = ($("qa-scope-select") && $("qa-scope-select").value) || "all";
    const prog = state.trainingProgress || (state.app && state.app.training_progress) || {};
    const s3 = (prog.stages && prog.stages.stage_3) || {};
    const s5 = (prog.stages && prog.stages.stage_5) || {};
    const inReview = state.activeStep === "review" && state.turnResults && state.turnResults[state.currentTurn];
    const regName = (state.activeRegulation || "reg_md") === "reg_mc" ? "Reg M-C" : "Reg M-D";

    if (ctxEl) {
      ctxEl.innerHTML = [
        `<span class="tag-solver">DuckDB SQL · ${escapeHtml(regName)}</span>`,
        scopeVal === "all"
          ? `<span class="tag-neutral">${isEs ? "Pokédex + Meta + Todos los Equipos" : "Pokédex + Meta + All Teams"}</span>`
          : `<span class="tag-neutral">${escapeHtml(prog.active_team_name || (isEs ? "Equipo Activo" : "Active Team"))}</span>`,
        `<span class="tag-neutral">${Number(s5.matches_count || 0)} ${isEs ? "partidas" : "matches"} · ${Number(s3.vault_count || 0)} Vault</span>`,
        inReview ? `<span class="tag-solver">${isEs ? `Turno ${state.currentTurn} en vista` : `Turn ${state.currentTurn} in view`}</span>` : "",
      ]
        .filter(Boolean)
        .join("");
    }

    if (stRow) {
      const starters = inReview
        ? (isEs
            ? [
                `¿Por qué mi línea en Turno ${state.currentTurn} perdió o ganó ventaja?`,
                "Compara stats y uso en DuckDB de los Pokémon en mesa",
                "¿Cuál es mi mejor par de leads registrado en telemetría?",
                "¿Qué ajuste de spread o cobertura mejora este matchup?",
              ]
            : [
                `Why did my Turn ${state.currentTurn} play gain or lose value?`,
                "Query DuckDB stats and meta items for the active Pokémon",
                "What is my strongest logged lead pair across telemetry?",
                "What spread or move adjustment improves this matchup?",
              ])
        : (isEs
            ? [
                "Top 8 Pokémon con mayor uso en torneos según DuckDB",
                "Compara todos mis equipos guardados en Team DB",
                "Stats Nivel 50 y mejores objetos para Regieleki e Incineroar",
                "Resume mi rendimiento global en Bo1 CTS y Bo3 OTS",
              ]
            : [
                "Top 8 highest-usage tournament Pokémon in DuckDB",
                "Compare all my saved rosters in Team DB",
                "Lv.50 speed ranges and top DuckDB items for Regieleki and Incineroar",
                "Summarize my overall Bo1 CTS and Bo3 OTS telemetry",
              ]);
      stRow.innerHTML = starters
        .map(
          (qTxt) =>
            `<button type="button" class="btn btn-ghost btn-xs qa-starter-chip" data-qa-q="${escapeHtml(qTxt)}">${escapeHtml(qTxt)}</button>`
        )
        .join("");
      stRow.querySelectorAll("[data-qa-q]").forEach((btn) => {
        btn.onclick = () => askCoachPorygonQuestion(btn.dataset.qaQ);
      });
    }

    if (feedEl && !state.coachQaMessages.length) {
      feedEl.innerHTML = `<div class="muted-xs qa-empty-hint">${
        isEs
          ? "Chat VGC de propósito general conectado a DuckDB (Pokédex, movimientos, meta de torneos, todos tus equipos y telemetría)."
          : "General-purpose VGC chat connected live to DuckDB (Pokédex, moves, tournament meta, all saved teams, and match telemetry)."
      }</div>`;
    }
  }

  function renderCoachQaFeed() {
    const feedEl = $("qa-chat-feed");
    const stRow = $("qa-starters-row");
    if (!feedEl) return;
    const isEs = state.lang === "es";
    if (stRow) {
      stRow.style.display = state.coachQaMessages.length > 0 ? "none" : "flex";
    }
    if (!state.coachQaMessages.length && !state.coachQaLoading) {
      renderCoachQaContextAndStarters();
      return;
    }
    const msgsHtml = state.coachQaMessages
      .map((m) => {
        if (m.role === "user") {
          return `<div class="qa-msg qa-msg-user"><div class="qa-msg-bubble">${escapeHtml(m.text)}</div></div>`;
        }
        const srcBadge =
          m.source === "local_llm"
            ? `${escapeHtml(m.model || "Ollama")}`
            : isEs
              ? "DuckDB Directo (Sin LLM)"
              : "Direct DuckDB (Offline)";
        const sqlCnt = Array.isArray(m.sqlQueries) ? m.sqlQueries.length : 0;
        const sqlPill = sqlCnt > 0 ? `<span class="qa-sql-badge">SQL · ${sqlCnt}</span>` : "";
        return `<div class="qa-msg qa-msg-coach">
          <div class="qa-msg-meta"><span>${srcBadge}</span>${sqlPill}</div>
          <div class="qa-msg-bubble">${formatStructuredMarkdownHtml(m.text)}</div>
        </div>`;
      })
      .join("");
    const thinkingHtml = state.coachQaLoading
      ? `<div class="qa-msg qa-msg-coach">
          <div class="qa-msg-meta"><span>Coach Porygon</span></div>
          <div class="qa-msg-bubble">
            <span class="qa-thinking-bubble">
              <span class="qa-pulse-dots"><span></span><span></span><span></span></span>
              ${isEs ? "Consultando DuckDB y preparando respuesta..." : "Querying DuckDB and composing answer..."}
            </span>
          </div>
        </div>`
      : "";
    feedEl.innerHTML = msgsHtml + thinkingHtml;
    feedEl.scrollTop = feedEl.scrollHeight;
  }

  function openCoachQaModal() {
    renderCoachQaContextAndStarters();
    renderCoachQaFeed();
    if ($("coach-qa-modal")) $("coach-qa-modal").style.display = "flex";
    if ($("qa-question-input")) $("qa-question-input").focus();
  }

  function closeCoachQaModal() {
    if ($("coach-qa-modal")) $("coach-qa-modal").style.display = "none";
  }

  async function askCoachPorygonQuestion(qOverride) {
    if (state.coachQaLoading) return;
    const inp = $("qa-question-input");
    const qText = String(qOverride !== undefined ? qOverride : (inp ? inp.value : "")).trim();
    if (!qText) return;
    if (inp && qOverride === undefined) inp.value = "";

    const priorHistory = state.coachQaMessages
      .filter((m) => !m.isError)
      .slice(-8)
      .map((m) => ({
        role: m.role === "coach" ? "assistant" : "user",
        content: m.text,
      }));
    const scopeVal = ($("qa-scope-select") && $("qa-scope-select").value) || "all";

    state.coachQaLoading = true;
    state.coachQaMessages.push({ role: "user", text: qText });
    renderCoachQaFeed();
    const sendBtn = $("btn-qa-send");
    if (sendBtn) sendBtn.disabled = true;

    const activeTurn =
      state.activeStep === "review" && state.turnResults && state.turnResults[state.currentTurn]
        ? state.turnResults[state.currentTurn]
        : null;
    try {
      const res = await fetch("/api/coach/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: qText,
          roster_id: state.activeTeamRosterId || null,
          turn_data: activeTurn,
          history: priorHistory,
          scope: scopeVal,
          lang: state.lang,
          style: state.style,
          model: state.llmModel || null,
          endpoint: state.llmEndpoint || null,
          allow_fallback: true,
        }),
      });
      const d = await res.json();
      if (d && d.ok) {
        state.coachQaMessages.push({
          role: "coach",
          text: d.answer || "",
          source: d.source || "deterministic_fallback",
          model: d.model || "",
          sqlQueries: d.sql_queries || [],
        });
        if ($("qa-source-badge")) {
          $("qa-source-badge").textContent = d.source === "local_llm" ? `Ollama · ${d.model || ""}` : "DuckDB Direct";
        }
      } else {
        state.coachQaMessages.push({
          role: "coach",
          text: `Error: ${(d && d.error) || "Failed"}`,
          source: "deterministic_fallback",
          isError: true,
        });
      }
    } catch (err) {
      state.coachQaMessages.push({
        role: "coach",
        text: `Error: ${String(err)}`,
        source: "deterministic_fallback",
        isError: true,
      });
    } finally {
      state.coachQaLoading = false;
      if (sendBtn) sendBtn.disabled = false;
      renderCoachQaFeed();
    }
  }

  if ($("topbar-active-team-select")) {
    $("topbar-active-team-select").onchange = (e) => setActiveTrainingTeam(e.target.value);
  }
  if ($("analytics-mode-tabs")) {
    $("analytics-mode-tabs").querySelectorAll("[data-an-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.analyticsModeFilter = btn.dataset.anMode || "all";
        loadAndRenderAnalytics();
      });
    });
  }
  if ($("btn-open-coach-qa")) $("btn-open-coach-qa").onclick = () => openCoachQaModal();
  if ($("btn-review-ask-coach")) $("btn-review-ask-coach").onclick = () => openCoachQaModal();
  if ($("btn-analytics-ask-coach")) $("btn-analytics-ask-coach").onclick = () => openCoachQaModal();
  if ($("btn-close-qa-modal")) $("btn-close-qa-modal").onclick = closeCoachQaModal;
  if ($("qa-scope-select")) {
    $("qa-scope-select").onchange = () => renderCoachQaContextAndStarters();
  }
  if ($("btn-qa-clear")) {
    $("btn-qa-clear").onclick = () => {
      state.coachQaMessages = [];
      renderCoachQaContextAndStarters();
      renderCoachQaFeed();
    };
  }
  if ($("btn-qa-expand") && $("qa-drawer-card")) {
    $("btn-qa-expand").onclick = () => {
      const card = $("qa-drawer-card");
      card.style.removeProperty("--qa-drawer-w");
      card.classList.toggle("qa-wide");
    };
  }
  if ($("qa-resize-handle") && $("qa-drawer-card")) {
    const handle = $("qa-resize-handle");
    const drawer = $("qa-drawer-card");
    handle.addEventListener("mousedown", (ev) => {
      ev.preventDefault();
      handle.classList.add("dragging");
      drawer.classList.remove("qa-wide");
      const onMove = (mvEv) => {
        const nextW = Math.max(340, Math.min(860, window.innerWidth - mvEv.clientX));
        drawer.style.setProperty("--qa-drawer-w", `${nextW}px`);
      };
      const onUp = () => {
        handle.classList.remove("dragging");
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });
  }
  if ($("coach-qa-modal")) {
    $("coach-qa-modal").onclick = (ev) => {
      if (ev.target === $("coach-qa-modal")) closeCoachQaModal();
    };
  }
  if ($("btn-qa-send")) $("btn-qa-send").onclick = () => askCoachPorygonQuestion();
  if ($("qa-question-input")) {
    $("qa-question-input").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        askCoachPorygonQuestion();
      }
    });
  }

  // Review -> Lead Lab 90×90 & Analytics Cross-Tool Bridges
  if ($("btn-review-drill-lead-lab")) {
    $("btn-review-drill-lead-lab").onclick = () => {
      const t1Id = state.selectedRosterId.t1 || state.activeTeamRosterId || "";
      const oppPaste =
        buildCurrentT2InferredPaste() ||
        ($("t2-paste-input") && $("t2-paste-input").value.trim()) ||
        "";
      openLeadLabView(t1Id, oppPaste);
    };
  }
  if ($("btn-review-open-analytics")) {
    $("btn-review-open-analytics").onclick = () => {
      const tf =
        ($("telemetry-team-select") && $("telemetry-team-select").value) ||
        (state.selectedRosterId.t1 ? normalizeTeamFolderSlug(state.selectedRosterId.t1) : "") ||
        undefined;
      openAnalyticsView(tf);
    };
  }

  if ($("btn-close-llm-modal")) $("btn-close-llm-modal").onclick = closeLlmModal;
  if ($("llm-modal")) {
    $("llm-modal").onclick = (ev) => {
      if (ev.target === $("llm-modal")) closeLlmModal();
    };
  }
  if ($("llm-model-select")) {
    $("llm-model-select").onchange = () => {
      if ($("llm-model-custom")) $("llm-model-custom").value = $("llm-model-select").value || "";
    };
  }
  if ($("btn-llm-save")) $("btn-llm-save").onclick = saveLlmSettings;
  if ($("btn-llm-test")) $("btn-llm-test").onclick = testLlmConnection;
  if ($("btn-llm-refresh")) {
    $("btn-llm-refresh").onclick = async () => {
      const ep = ($("llm-endpoint-input") && $("llm-endpoint-input").value.trim()) || null;
      await refreshLlmStatusPill(true, ep);
      populateLlmModalControls();
    };
  }

  // Boot onto Coach Porygon VGC Cyber-Tactical Command Hub
  (async function init() {
    const res = await fetch("/api/state");
    state.app = await res.json();
    state.activeRegulation = state.app.active_regulation || "reg_md";
    state.showdownNicknames = state.app.showdown_nicknames || "";
    state.llmStatus = state.app.llm_status || null;
    state.llmEndpoint = state.app.llm_endpoint || (state.llmStatus && state.llmStatus.configured_endpoint) || "";
    state.llmModel = state.app.llm_model || (state.llmStatus && state.llmStatus.configured_model) || "";
    state.llmAutoComment = state.app.llm_auto_comment !== false;
    state.activeTeamRosterId = state.app.active_team_roster_id || "";
    state.trainingProgress = state.app.training_progress || null;
    syncBrandSubLabel();
    renderLlmStatusPill();
    if ($("llm-status-pill")) {
      $("llm-status-pill").onclick = () => openLlmModal();
    }
    refreshLlmStatusPill();
    if ($("global-regulation-select")) {
      $("global-regulation-select").value = state.activeRegulation;
      $("global-regulation-select").onchange = async (e) => {
        const regVal = e.target.value || "reg_md";
        state.activeRegulation = regVal;
        state.catalogOptions = null;
        syncBrandSubLabel();
        applyAllTranslations();
        await fetch("/api/profile", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ active_regulation: regVal }),
        });
        await ensureCatalogOptionsLoaded(true);
        if (state.t2Inference) {
          renderClampedSpPanel();
        }
        renderCoachQaContextAndStarters();
        if (state.activeStep === "team-analyzer") {
          runTeamAnalyzer();
        }
      };
    }
    if ($("setup-my-nicknames")) {
      $("setup-my-nicknames").value = state.showdownNicknames;
      $("setup-my-nicknames").onchange = async (e) => {
        const nickVal = e.target.value || "";
        state.showdownNicknames = nickVal;
        await fetch("/api/profile", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ showdown_nicknames: nickVal }),
        });
        if (state.pendingPovPayload) {
          const ctx = state.pendingPovPayload;
          hideBo1PovPicker();
          if (ctx.mode === "bo1_cts") {
            await handleBo1ReplayInput(ctx.raw_input, ctx.filename, false, null);
          } else if (ctx.replays) {
            await handleBo3ReplayFiles(ctx.replays, false, null);
          }
        }
      };
    }
    const prefix = state.app.device_type === "cuda" ? "CUDA" : "CPU";
    const hw = state.app.hardware_topology || {};
    const shortDev = String(state.app.device || "CPU")
      .replace(/^NVIDIA GeForce\s+/i, "")
      .replace(/\s+Laptop GPU$/i, "")
      .trim();
    const hwSuffix =
      hw.physical_cores && hw.logical_threads
        ? ` · ${hw.physical_cores}C/${hw.logical_threads}T`
        : "";
    $("hw-badge").textContent = `${prefix} · ${shortDev}`;
    $("hw-badge").title = hw.available_ram_mb
      ? `${prefix}: ${state.app.device}${hwSuffix} · RAM: ${(hw.available_ram_mb / 1024).toFixed(1)} / ${(hw.total_ram_mb / 1024).toFixed(1)} GB · Workers: ${hw.lead_cpu_parallel_workers}`
      : `${prefix}: ${state.app.device}${hwSuffix}`;
    if ($("home-hw-pill")) {
      $("home-hw-pill").textContent = `${prefix} · ${shortDev}${hwSuffix}`;
    }
    if ($("home-db-pill")) {
      const nRosters = (state.app.rosters || []).length;
      $("home-db-pill").textContent =
        state.lang === "es" ? `DuckDB · ${nRosters} Equipos` : `DuckDB · ${nRosters} Teams`;
    }
    renderSavedTeamsList("t1");
    renderSavedTeamsList("t2");
    populatePrepRosterSelect();
    populateLeadLabRosterSelects();
    setStep("home");
    applyAllTranslations();
  })();
})();
