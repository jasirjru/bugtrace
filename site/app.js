/* CausaOps site: renders site/data/*.json (exported from runs/ by scripts/export_site_data.py). */
(() => {
  "use strict";

  const REPO = "https://github.com/jasirjru/causaops/blob/main/";
  const STEP_MS = 2600;
  const SIGNAL = /(error|fail|refused|not found|denied|pending|crash|backoff|unhealthy|exceed|forbidden|restart|liveness|readiness|killed|oom|quota|timeout|no matching)/i;
  const LABEL = { confident: "Confident", not_sure: "Not sure", notsure: "Not sure", no_answer: "No answer" };
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const $ = (sel) => document.querySelector(sel);
  const el = (tag, attrs = {}, ...kids) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) if (kid != null) node.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return node;
  };
  const f3 = (x) => (x == null ? "—" : Number(x).toFixed(3));
  const pct = (x) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
  const ci = (pair) => (pair ? `${f3(pair[0])}–${f3(pair[1])}` : "");
  const src = (path, label) => el("a", { href: REPO + path, text: label || path });

  /* ---------- theme ---------- */
  function initTheme() {
    const btn = $("#theme");
    btn.addEventListener("click", () => {
      const current = document.documentElement.dataset.theme ||
        (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("causaops-theme", next); } catch (e) { /* storage blocked: theme still applies */ }
    });
  }

  /* ---------- headline + claims ---------- */
  const byRun = (data, id) => data.progression.find((p) => p.run === id);

  function renderHeadline(data) {
    const after = byRun(data, "T150-F2");
    const paired = data.final_paired?.gate2;
    const ab = data.abstention?.selective_accuracy?.["60%"];
    const line = $("#headline-line");
    line.textContent = "";
    line.append(
      el("a", { href: REPO + "runs/T150-F2/eval_summary.json" }, "held-out exam ", el("strong", { text: `${pct(after.jra)} correct` }), ` (95% CI ${ci(after.jra_ci)})`),
      el("a", { href: REPO + "runs/compare_T150-R3_vs_T150-F2.json" }, "vs before ", el("strong", { text: `+${paired.only_cand - paired.only_base} cases` }), ` (p = ${paired.mcnemar_p.toFixed(3)})`),
      el("a", { href: REPO + "runs/abstention_offline.json" }, "when confident ", el("strong", { text: pct(ab.accuracy) })),
      el("span", {}, "peak VRAM ", el("strong", { text: `${(after.vram_mb / 1024).toFixed(1)} GB` })),
    );
  }

  function renderClaims(data) {
    const after = byRun(data, "T150-F2");
    const before = byRun(data, "T150-R3");
    const g = data.final_paired.gate2;
    const admission = data.final_paired.by_category?.admission;
    const ab = data.abstention.selective_accuracy;
    const rows = [
      ["Diagnosis accuracy on 150 held-out cases (object and root cause both right)", `${f3(after.jra)}`, `95% CI ${ci(after.jra_ci)}`, "runs/T150-F2/eval_summary.json"],
      ["Same cases, original spike configuration", `${f3(before.jra)}`, `95% CI ${ci(before.jra_ci)}; prompt cache on, single run`, "runs/T150-R3/eval_summary.json"],
      ["Paired change, case by case", `+${g.only_cand - g.only_base}`, `${g.only_cand} fixed, ${g.only_base} broken; exact McNemar p = ${g.mcnemar_p.toFixed(3)}`, "runs/compare_T150-R3_vs_T150-F2.json"],
      ["Gathered all required evidence (ECR)", `${f3(before.ecr)} → ${f3(after.ecr)}`, `change 95% CI ${ci(g.ecr_ci95)}`, "runs/compare_T150-R3_vs_T150-F2.json"],
      ["Investigations that reach an answer", `${pct(before.submit)} → ${pct(after.submit)}`, `valid actions ${pct(before.valid)} → ${pct(after.valid)}`, "runs/T150-F2/eval_summary.json"],
      ["Accuracy when it says Confident (60% of cases)", pct(ab["60%"].accuracy), `${ab["50%"] ? `${pct(ab["50%"].accuracy)} at 50% coverage; ` : ""}score frozen before the exam`, "runs/abstention_offline.json"],
      ["Admission faults solved", `${admission ? admission.cand : 0} / ${admission ? admission.n : 13}`, "a blind spot: quotas and controller events are never checked", "docs/RESULTS.md", true],
      ["Hardware", `${(after.vram_mb / 1024).toFixed(1)} GB`, `peak VRAM on an RTX 4060 Laptop; median ${after.p50_s} s per incident`, "runs/T150-F2/eval_summary.json"],
      ["Published reference: GPT-5 on Online Boutique", "0.68", "all categories incl. code defects, cloud API: not a like-for-like comparison", "README.md"],
    ];
    const tbody = $("#claims-table tbody");
    tbody.textContent = "";
    for (const [claim, value, note, path, weak] of rows) {
      tbody.append(el("tr", { class: weak ? "is-weak" : null },
        el("td", {}, claim, el("span", { class: "note", text: note })),
        el("td", { text: value }),
        el("td", {}, src(path))));
    }
  }

  /* ---------- ablations + coverage ---------- */
  const ABL = [
    ["A7-nomask", "Hide old tool outputs", "removed → dropped"],
    ["A7-noforce", "Force an answer at step 15", "kept"],
    ["A7-nodedup", "Loop guard", "removed → dropped"],
    ["A7-noschema", "Per-tool argument grammar", "kept for reliability"],
    ["A7-F2", "Deployed combination vs all fixes", "shipped"],
  ];

  function renderAblations(data) {
    const list = $("#ablations");
    const max = Math.max(...ABL.map(([id]) => { const g = data.ablations[id]?.gate2; return g ? Math.max(g.only_base, g.only_cand) : 1; }));
    for (const [id, name, verdict] of ABL) {
      const g = data.ablations[id]?.gate2;
      if (!g) continue;
      const net = g.only_cand - g.only_base;
      const w = (n) => `${(n / max) * 48}%`;
      list.append(el("li", { class: "abl" },
        el("span", { class: "name" }, id === "A7-F2" ? name : `Without: ${name}`, el("span", { class: "verdict-tag", text: verdict })),
        el("span", { class: "bar", role: "img", "aria-label": `${g.only_base} cases lost, ${g.only_cand} cases gained` },
          el("span", { class: "seg lose", style: `width:${w(g.only_base)}` }),
          el("span", { class: "seg gain", style: `width:${w(g.only_cand)}` })),
        el("span", { class: "num", text: `${net >= 0 ? "+" : ""}${net} · p ${g.mcnemar_p.toFixed(2)}` })));
    }
  }

  function renderCoverage(data) {
    const svg = $("#coverage-chart");
    const NS = "http://www.w3.org/2000/svg";
    const node = (tag, attrs) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
    const keys = ["100%", "90%", "80%", "70%", "60%", "50%"];
    const L = 46, R = 500, T = 16, B = 206, yMin = 0.35, yMax = 0.85;
    const x = (k) => L + ((100 - parseInt(k, 10)) / 50) * (R - L);
    const y = (v) => B - ((v - yMin) / (yMax - yMin)) * (B - T);
    for (const v of [0.4, 0.5, 0.6, 0.7, 0.8]) {
      svg.append(node("line", { x1: L, x2: R, y1: y(v), y2: y(v), class: "cov-grid" }));
      const t = node("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end", class: "cov-label" }); t.textContent = v.toFixed(1); svg.append(t);
    }
    for (const k of keys) { const t = node("text", { x: x(k), y: B + 20, "text-anchor": "middle", class: "cov-label" }); t.textContent = k; svg.append(t); }
    const series = (sel, cls, labelPoints) => {
      if (!sel) return;
      const pts = keys.map((k) => [x(k), y(sel.selective_accuracy[k].accuracy), sel.selective_accuracy[k].accuracy]);
      svg.append(node("polyline", { points: pts.map((p) => `${p[0]},${p[1]}`).join(" "), class: `cov-line ${cls}` }));
      if (!labelPoints) return;
      for (const [px, py, v] of pts) {
        svg.append(node("circle", { cx: px, cy: py, r: 4, class: "cov-dot" }));
        const t = node("text", { x: px, y: py - 10, "text-anchor": "middle", class: "cov-val" }); t.textContent = v.toFixed(2); svg.append(t);
      }
    };
    series(data.abstention_dev, "dev", false);
    series(data.abstention, "", true);
    $("#cov-cap").textContent = "Accuracy (y) when answering only the most confident share of cases (x). Solid: held-out exam. Dashed: development set.";
  }

  /* ---------- replay ---------- */
  const state = { caseData: null, shown: 0, timer: null, playing: false };

  const HEADER = /^[A-Z][A-Z0-9\s()/-]{6,}$/;
  const ROW_HINT = /(CrashLoopBackOff|ImagePullBackOff|ErrImagePull|CreateContainerConfigError|Pending|OOMKilled|Evicted|Error\b|0\/1|\s[1-9]\d*\s+\(\d)/;
  const keyLine = (text) => {
    const lines = (text || "").split("\n").map((s) => s.trim()).filter((s) => s && !HEADER.test(s));
    const hit = lines.find((ln) => ROW_HINT.test(ln)) || lines.find((ln) => SIGNAL.test(ln)) || lines[0] || "";
    return hit.length > 150 ? `${hit.slice(0, 150)}…` : hit;
  };
  const argText = (args) => Object.entries(args || {}).map(([k, v]) => [el("span", { class: "argk", text: `${k}=` }), `${JSON.stringify(v)} `]);

  function stepNode(s) {
    const call = el("div", { class: "tcall" }, el("span", { class: "tool", text: s.tool || s.kind }), " ", argText(s.args));
    const body = el("div", {}, call);
    if (s.thought) body.append(el("p", { class: "tthought", text: s.thought }));
    if (s.obs && s.tool !== "Submit") {
      body.append(el("details", { class: "tobs" },
        el("summary", { text: `output · ${s.obs_len.toLocaleString()} chars` }), el("pre", { text: s.obs })));
    }
    if (s.error) body.append(el("p", { class: "terr", text: s.error }));
    return el("li", { class: "tstep" }, el("span", { class: "tnum", text: String(s.i).padStart(2, "0") }), body);
  }

  function ledgerNode(s) {
    const finding = s.error ? `failed: ${keyLine(s.error)}` : keyLine(s.obs) || "no output";
    return el("li", { class: "lrow" }, el("div", {}, el("div", { class: "ltool", text: s.tool }), el("div", { class: "lfind", text: finding })));
  }

  function renderVerdict(c) {
    const box = $("#verdict");
    const label = LABEL[c.confidence] || c.confidence || "—";
    const stamp = el("div", { class: `stamp ${c.correct ? "ok" : "bad"}` },
      el("div", { class: "verdict-word", text: c.correct ? "CORRECT" : "WRONG" }),
      el("dl", {},
        el("dt", { text: "said" }), el("dd", { text: c.pred ? `${c.pred.fault_object} · ${c.pred.root_cause}` : "no answer" }),
        el("dt", { text: "truth" }), el("dd", { text: `${c.truth.fault_object} · ${c.truth.root_cause}` })),
      el("span", { class: `conf ${c.confidence || ""}`, text: label }));
    if (c.reasons?.length) stamp.append(el("ul", { class: "reasons" }, c.reasons.map((r) => el("li", { text: r.text || r.reason || String(r) }))));
    box.textContent = "";
    box.append(stamp);
    box.hidden = false;
  }

  function showNext() {
    const c = state.caseData;
    if (!c || state.shown >= c.steps.length) { pause(); return; }
    const s = c.steps[state.shown];
    const trace = $("#trace");
    trace.append(stepNode(s));
    trace.scrollTop = trace.scrollHeight;
    if (s.kind === "tool" && s.tool !== "Submit") $("#ledger").append(ledgerNode(s));
    state.shown += 1;
    $("#step-count").textContent = `step ${state.shown}/${c.steps.length}`;
    if (state.shown === c.steps.length) { renderVerdict(c); pause(); }
  }

  function play() {
    if (!state.caseData) return;
    if (state.shown >= state.caseData.steps.length) reset();
    state.playing = true;
    $("#ctl-play").classList.add("is-playing");
    $("#ctl-play").setAttribute("aria-label", "Pause");
    showNext();
    state.timer = window.setInterval(showNext, STEP_MS);
  }
  function pause() {
    state.playing = false;
    window.clearInterval(state.timer);
    $("#ctl-play").classList.remove("is-playing");
    $("#ctl-play").setAttribute("aria-label", "Play");
  }
  function reset() {
    pause();
    state.shown = 0;
    $("#trace").textContent = "";
    $("#ledger").textContent = "";
    $("#verdict").hidden = true;
    $("#step-count").textContent = state.caseData ? `step 0/${state.caseData.steps.length}` : "";
  }

  async function loadCase(id, { autoplay }) {
    let c;
    try {
      const res = await fetch(`data/cases/${id}.json`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      c = await res.json();
    } catch (err) {
      $("#case-meta").textContent = `Could not load case ${id} (${err.message}).`;
      return;
    }
    state.caseData = c;
    const meta = $("#case-meta");
    meta.textContent = "";
    meta.append(
      el("span", { class: "q", text: c.question || "" }),
      el("span", { text: `case ${c.id}` }), el("span", { text: `${c.system} · ${c.category}` }),
      el("span", { text: `${c.steps.length} steps` }));
    reset();
    document.querySelectorAll(".case-btn").forEach((b) => b.setAttribute("aria-current", b.dataset.id === id ? "true" : "false"));
    if (autoplay) play();
  }

  function initReplay(data) {
    $("#ctl-play").addEventListener("click", () => (state.playing ? pause() : play()));
    $("#ctl-step").addEventListener("click", () => { pause(); showNext(); });
    $("#ctl-restart").addEventListener("click", () => { reset(); play(); });
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("case");
    const first = data.cases.some((c) => c.id === fromHash) ? fromHash : data.featured;
    loadCase(first, { autoplay: false }).then(() => {
      if (reduceMotion) return;
      const io = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting) && state.shown === 0 && !state.playing) { play(); io.disconnect(); }
      }, { threshold: 0.35 });
      io.observe($("#replay"));
    });
  }

  /* ---------- case browser ---------- */
  function initBrowser(data) {
    const grid = $("#case-grid");
    const catSel = $("#cat-filter");
    const cats = [...new Set(data.cases.map((c) => c.category))].sort();
    for (const cat of cats) catSel.append(el("option", { value: cat, text: cat }));
    let filter = "all";
    const passes = (c) => (filter === "all" || (filter === "correct" && c.correct) || (filter === "wrong" && !c.correct)
      || (filter === "notsure" && c.confidence !== "confident")) && (!catSel.value || c.category === catSel.value);

    const render = () => {
      const shown = data.cases.filter(passes);
      grid.textContent = "";
      for (const c of shown) {
        const tags = [el("span", { class: `tag ${c.confidence === "confident" ? "" : "ns"}`, text: LABEL[c.confidence] || "—" })];
        if (c.before_correct === false && c.correct) tags.push(el("span", { class: "tag flip-up", text: "fixed vs before" }));
        if (c.before_correct === true && !c.correct) tags.push(el("span", { class: "tag flip-down", text: "broke vs before" }));
        const btn = el("button", { type: "button", class: "case-btn", "data-id": c.id, "aria-current": state.caseData?.id === c.id ? "true" : "false" },
          el("span", { class: "case-top" }, el("span", { class: `dot ${c.correct ? "ok" : "bad"}`, "aria-hidden": "true" }),
            `${c.correct ? "correct" : "wrong"} · ${c.id}`),
          el("span", { class: "case-cat", text: `${c.system} · ${c.category}` }),
          el("span", { class: "case-pred", text: c.pred ? `${c.pred.fault_object} · ${c.pred.root_cause}` : "no answer" }),
          el("span", { class: "case-tags" }, tags));
        btn.addEventListener("click", () => {
          history.replaceState(null, "", `#case=${c.id}`);
          loadCase(c.id, { autoplay: !reduceMotion });
          $("#replay").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
        });
        grid.append(el("li", {}, btn));
      }
      $("#case-count").textContent = `${shown.length} of ${data.cases.length} cases · ${shown.filter((c) => c.correct).length} correct`;
    };
    document.querySelectorAll(".chip").forEach((chip) => chip.addEventListener("click", () => {
      filter = chip.dataset.filter;
      document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-on", c === chip));
      render();
    }));
    catSel.addEventListener("change", render);
    render();
  }

  /* ---------- boot ---------- */
  async function boot() {
    initTheme();
    let data;
    try {
      const res = await fetch("data/site.json");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    } catch (err) {
      $("#headline-line").textContent = `Results could not be loaded (${err.message}). The same numbers are in docs/RESULTS.md on GitHub.`;
      return;
    }
    renderHeadline(data);
    renderClaims(data);
    renderAblations(data);
    renderCoverage(data);
    initBrowser(data);
    initReplay(data);
  }
  boot();
})();
