/* BugTrace site: hero ring map, how it works, one real case step by step, results, honest misses,
   all 150 cases, engineer panels. Data: site/data/*.json, exported from runs/ by
   scripts/export_site_data.py. The ring map is drawn by orbit.js (window.CausaOrbit). */
(() => {
  "use strict";

  const REPO = "https://github.com/jasirjru/bugtrace/blob/main/";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (s) => document.querySelector(s);
  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k === "style") n.setAttribute("style", v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) if (kid != null) n.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return n;
  };
  /** Text with **bold** spans, built without innerHTML. */
  const rich = (text) => String(text).split(/(\*\*[^*]+\*\*)/).map((part) =>
    part.startsWith("**") ? el("b", { text: part.slice(2, -2) }) : part);
  const pct0 = (x) => `${Math.round(x * 100)}%`;
  const f3 = (x) => Number(x).toFixed(3);
  const orbit = () => window.CausaOrbit;

  /* ---------- plain language ---------- */
  const ACTION = {
    GetResources: "Listed every part of the shop", DescribeResource: "Inspected it up close",
    GetAppYAML: "Read its settings", GetRecentLogs: "Read its recent logs", GetErrorLogs: "Read its error log",
    CheckServiceConnectivity: "Tested whether it answers", GetServiceDependencies: "Checked what it depends on",
    GetClusterConfiguration: "Checked the servers", GetAlerts: "Checked the alarms",
    CheckNodeServiceStatus: "Checked the server software", ListCodeFiles: "Listed its code files",
    GetSourceCode: "Read its code",
  };
  /* Featured case, narrated from its recorded output (raw output stays one tap away on every step). */
  const FEATURED_STORY = {
    alarm: "Alarm: something in the shop keeps restarting",
    steps: {
      1: ["Listed every part of the shop", "**Payments has restarted 3 times.** Everything else looks healthy."],
      2: ["Read the payment service's error log", "**Empty.** The app isn't throwing errors, so something else is killing it."],
      3: ["Read its settings", "It has **two automatic health checks**. Worth a closer look."],
      4: ["Tried to inspect the pod", "Used an old name and got **“not found”**."],
      5: ["Found the current payment pod", "Looked up the right name this time."],
      6: ["Inspected the pod up close", "The health check **gives up after 1 second, every second**. Each failure restarts the pod."],
    },
    root: "The payments health check is timed too tightly.",
  };
  const SIGNAL = /(error|fail|refused|not found|denied|pending|crash|backoff|unhealthy|exceed|forbidden|restart|liveness|readiness|killed|oom|quota|timeout|no matching)/i;
  const HEADER = /^[A-Z][A-Z0-9\s()/-]{6,}$/;
  const ROW_HINT = /(CrashLoopBackOff|ImagePullBackOff|ErrImagePull|CreateContainerConfigError|Pending|OOMKilled|Evicted|Error\b|0\/1|\s[1-9]\d*\s+\(\d)/;
  const keyLine = (text) => {
    const lines = (text || "").split("\n").map((s) => s.trim()).filter((s) => s && !HEADER.test(s));
    const hit = lines.find((l) => ROW_HINT.test(l)) || lines.find((l) => SIGNAL.test(l)) || lines[0] || "No output.";
    return hit.length > 140 ? `${hit.slice(0, 140)}…` : hit;
  };
  const human = (s) => String(s || "").replace(/^app\//, "").replace(/_/g, " ");
  const target = (args) => (args && (args.service_name || args.app_name || args.name || args.resource_type)) || "";
  const toolSteps = (c) => (c?.steps || []).filter((s) => s.tool && s.tool !== "Submit");
  const mapCase = (c, featured) => ({
    system: c.system, targets: toolSteps(c).map((s) => s.args || {}), truth: c.truth.fault_object,
    pred: c.pred?.fault_object || null, correct: c.correct, alarm: featured ? "paymentservice" : null,
  });

  /* ---------- one real case, step by step ---------- */
  const state = { data: null, caseData: null, map: null, stepEls: [], active: -1, atRoot: false };

  function stepNode(step, idx, total, story, elapsed) {
    const [title, found] = story || [ACTION[step.tool] || step.tool, keyLine(step.error || step.obs)];
    const slip = Boolean(step.error) || /not found/i.test(step.obs || "");
    const tgt = target(step.args);
    return el("li", { class: `step${slip ? " is-slip" : ""}`, "data-i": idx },
      el("article", { class: "slip" },
        el("p", { class: "slip-k", text: `step ${idx + 1} of ${total} · ${elapsed.toFixed(1)} s in` }),
        el("h3", { text: title }),
        el("p", { class: "what" }, story ? rich(found) : [tgt ? el("b", { text: `${tgt}: ` }) : null, found]),
        el("details", { class: "raw" },
          el("summary", { text: "See what it actually saw" }),
          el("pre", {}, el("span", { class: "call", text: `${step.tool} ${JSON.stringify(step.args || {})}` }), step.error || step.obs || ""))));
  }

  function foundNode(c, story) {
    const said = story ? story.root : c.pred ? `${human(c.pred.fault_object)}: ${human(c.pred.root_cause)}` : "It ran out of steps without an answer.";
    const sure = c.confidence === "confident";
    return el("article", { class: "slip" },
      el("p", { class: "said", text: "Its answer" }),
      el("h3", { text: said }),
      el("div", { class: "tags" },
        el("span", { class: `tag ${c.correct ? "ok" : "bad"}`, text: c.correct ? "✓ matches the real cause" : "✗ not the real cause" }),
        el("span", { class: `tag ${sure ? "ok" : "unsure"}`, text: sure ? "it said: sure" : "it said: not sure" })),
      el("p", { class: "truth", text: `real cause: ${c.truth.fault_object} · ${c.truth.root_cause}` }),
      el("button", { type: "button", class: "again", text: "Pick another breakdown ↓" }));
  }

  function drawWatch() {
    if (state.map && orbit()) orbit().render($("#watch-orbit"), state.map, { upto: state.active, final: state.atRoot });
  }

  async function fetchCase(id) {
    const res = await fetch(`data/cases/${id}.json`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function loadCase(id) {
    let c;
    try {
      c = await fetchCase(id);
    } catch (err) {
      $("#steps").replaceChildren(el("li", { class: "step" }, el("article", { class: "slip" }, `Could not load case ${id} (${err.message}).`)));
      return;
    }
    state.caseData = c;
    const story = id === state.data.featured ? FEATURED_STORY : null;
    const tools = toolSteps(c);
    let t = 0;
    const nodes = tools.map((s, i) => { t += s.secs || 0; return stepNode(s, i, tools.length, story?.steps[s.i], t); });
    $("#steps").replaceChildren(...nodes);
    $("#found").replaceChildren(foundNode(c, story));
    $("#found .again").addEventListener("click", () => $("#cases").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" }));
    const alarm = story ? story.alarm : `Alarm: ${String(c.question || "").match(/'([^']+)'/)?.[1] || "something is wrong"}`;
    $("#watch-sub").textContent = `${alarm}. It took ${tools.length} steps and ${Math.round(t)} seconds. Scroll through them.`;
    state.stepEls = nodes;
    state.map = mapCase(c, Boolean(story));
    state.atRoot = false;
    observeSteps();
    document.querySelectorAll(".dot").forEach((b) => b.setAttribute("aria-current", b.dataset.id === id ? "true" : "false"));
    setActive(-1);
  }

  let stepObserver;
  function observeSteps() {
    stepObserver?.disconnect();
    stepObserver = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setActive(Number(e.target.dataset.i));
    }, { rootMargin: "-45% 0px -45% 0px" });
    state.stepEls.forEach((n) => stepObserver.observe(n));
  }
  function setActive(i) {
    state.active = i;
    const total = state.stepEls.length;
    state.stepEls.forEach((n, k) => { n.classList.toggle("is-active", k === i); n.classList.toggle("is-past", k < i); });
    const shown = Math.max(0, i + 1);
    const secs = toolSteps(state.caseData).slice(0, shown).reduce((a, s) => a + (s.secs || 0), 0);
    $("#counter-step").textContent = `step ${shown} / ${total}`;
    $("#counter-time").textContent = `${secs.toFixed(1)} s`;
    drawWatch();
  }
  function observeAnswer() {
    new IntersectionObserver((entries) => {
      const hit = entries.some((e) => e.isIntersecting);
      if (hit !== state.atRoot) { state.atRoot = hit; drawWatch(); }
    }, { rootMargin: "-25% 0px -25% 0px" }).observe($("#found"));
  }

  /* ---------- scroll: header and step counter ---------- */
  function initScroll() {
    const top = $(".top"), counter = $("#counter"), steps = $("#steps"), found = $("#found");
    let ticking = false;
    const update = () => {
      ticking = false;
      const vh = window.innerHeight;
      top.classList.toggle("is-under", window.scrollY > 20);
      const s = steps.getBoundingClientRect(), f = found.getBoundingClientRect();
      counter.classList.toggle("is-on", s.top < vh * 0.5 && f.top > vh * 0.6);
    };
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  /* ---------- numbers ---------- */
  const run = (d, id) => d.progression.find((p) => p.run === id);
  function confidenceSplit(d) {
    const byRisk = d.abstention.by_risk_score || {};
    const sure = byRisk["0"] || { right: 0, wrong: 0 };
    const unsure = Object.entries(byRisk).filter(([k]) => Number(k) >= 1)
      .reduce((a, [, v]) => ({ right: a.right + v.right, wrong: a.wrong + v.wrong }), { right: 0, wrong: 0 });
    return { sure, sureN: sure.right + sure.wrong, unsure, unsureN: unsure.right + unsure.wrong };
  }

  function renderStats(d) {
    const after = run(d, "T150-F2"), before = run(d, "T150-R3");
    const { sure, sureN } = confidenceSplit(d);
    const stat = (num, unit, text) => el("div", { class: "stat" }, el("b", {}, num, el("small", { text: unit })), el("span", { text }));
    $("#stats").replaceChildren(
      stat(String(Math.round(after.jra * 100)), "%", `exact cause found (up from ${pct0(before.jra)})`),
      stat(String(Math.round((sure.right / Math.max(1, sureN)) * 100)), "%", `right when it says it is sure (${sure.right} of ${sureN})`),
      stat((after.vram_mb / 1024).toFixed(1), " GB", "memory, on one laptop, free"));
  }

  function bar(label, value, frac, cls) {
    return el("div", { class: "bar-row" }, el("span", { text: label }),
      el("span", { class: "track" }, el("span", { class: `fill ${cls || ""}`, style: `--w:${Math.max(0, Math.min(1, frac)) * 100}%` })),
      el("b", { text: value }));
  }

  function renderResults(d) {
    const after = run(d, "T150-F2"), before = run(d, "T150-R3"), g = d.final_paired.gate2;
    const { sure, sureN, unsure, unsureN } = confidenceSplit(d);
    const cats = [...new Set(d.cases.map((c) => c.category))].map((cat) => {
      const rows = d.cases.filter((c) => c.category === cat);
      return [cat, rows.filter((c) => c.correct).length, rows.length];
    }).sort((a, b) => b[1] / b[2] - a[1] / a[2]);
    const card = (title, sub, ...body) => el("article", { class: "card res" }, el("h3", { text: title }), el("p", { text: sub }), el("div", { class: "bars" }, body));
    $("#result-grid").replaceChildren(
      card("Finds the exact cause more often", "Right part and right cause, on 150 unseen breakdowns.",
        bar("Before the fixes", pct0(before.jra), before.jra, "muted"), bar("After the fixes", pct0(after.jra), after.jra, "")),
      card("Knows when it is unsure", "Its own confidence label, set before the test.",
        bar("Said “sure”: right", pct0(sure.right / sureN), sure.right / sureN, "sand"),
        bar("Said “not sure”: wrong", pct0(unsure.wrong / unsureN), unsure.wrong / unsureN, "bad")),
      card("Strong and weak spots", "Share of cases solved, by type of fault.",
        cats.map(([cat, found, n]) => bar(CATEGORY_NAME[cat] || cat, `${found}/${n}`, found / n, found / n < 0.25 ? "bad" : ""))),
      card("Small and private", "Everything ran on one laptop graphics card.",
        bar("Graphics memory", `${(after.vram_mb / 1024).toFixed(1)} GB`, after.vram_mb / 8192, "sand"),
        bar("Typical case", `${Math.round(after.p50_s)} s`, after.p50_s / 60, "sand"),
        bar("Slow cases (95th %)", `${Math.round(after.p95_s)} s`, after.p95_s / 60, "muted")));
    const src = (path, label) => el("a", { href: REPO + path, text: label });
    $("#results-foot").replaceChildren(
      `47% has a 95% range of ${pct0(after.jra_ci[0])} to ${pct0(after.jra_ci[1])}. The gain is +${g.only_cand - g.only_base} cases (p = ${g.mcnemar_p.toFixed(2)}), promising but not yet conclusive. Bars for memory and time are scaled to an 8 GB card and one minute. `,
      src("docs/RESULTS.md", "All results"), " · ", src("runs/abstention_offline.json", "confidence data"));
  }

  /* ---------- honest misses ---------- */
  function renderMisses(d) {
    const missed = d.cases.filter((c) => !c.correct);
    const sureWrong = missed.filter((c) => c.confidence === "confident").length;
    const admission = d.final_paired.by_category?.admission;
    $("#miss-sub").textContent = `It got ${missed.length} of 150 wrong. Three real misses, picked by a fixed rule: the first of each kind.`;
    const withPred = missed.filter((c) => c.pred);
    const adm = withPred.find((c) => c.category === "admission");
    const confidentMiss = withPred.find((c) => c.category !== "admission" && c.confidence === "confident");
    const flagged = withPred.find((c) => c.category !== "admission" && c.confidence !== "confident");
    const card = (c, k, note) => {
      const b = el("button", { type: "button", class: "again", text: "Watch this case ↑" });
      b.addEventListener("click", () => openCase(c.id));
      return el("article", { class: "card miss" },
        el("p", { class: "slip-k", text: k }),
        el("div", { class: "vs" },
          el("p", {}, el("span", { text: "it said" }), el("s", { text: `${human(c.pred.fault_object)}: ${human(c.pred.root_cause)}` })),
          el("p", {}, el("span", { text: "really" }), el("b", { text: `${human(c.truth.fault_object)}: ${human(c.truth.root_cause)}` }))),
        el("p", { class: "note-l", text: note }), b);
    };
    $("#miss-grid").replaceChildren(
      adm ? card(adm, "Its blind spot: permissions", `Quota and permission faults: ${admission?.cand ?? 0} of ${admission?.n ?? 13} solved. It never checks quotas.`) : "",
      confidentMiss ? card(confidentMiss, "Sure, and wrong", `It said it was sure. This happened ${sureWrong} times in 150.`) : "",
      flagged ? card(flagged, "Wrong, but it warned you", `It said “not sure”. ${missed.length - sureWrong} of its misses came with that warning.`) : "");
  }

  /* ---------- all 150 cases ---------- */
  const CATEGORY_NAME = { admission: "Admission", infrastructure: "Infrastructure", performance: "Performance",
    runtime: "Runtime", scheduling: "Scheduling", service: "Service", startup: "Startup" };
  const CATEGORY_HINT = { admission: "permissions & quotas", infrastructure: "servers & nodes" };
  async function openCase(id) {
    history.replaceState(null, "", `#case=${id}`);
    await loadCase(id);
    $("#watch").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }
  function initBoard(d) {
    const board = $("#board"), tip = $("#board-tip");
    let filter = "all";
    const pass = (c) => filter === "all" || (filter === "correct" && c.correct) || (filter === "wrong" && !c.correct)
      || (filter === "notsure" && c.confidence !== "confident");
    const describe = (c) => `${CATEGORY_NAME[c.category] || c.category} · ${c.steps} steps · ${c.correct ? "found the cause" : "missed"} · said ${c.confidence === "confident" ? "sure" : "not sure"}`;
    const groups = [...new Set(d.cases.map((c) => c.category))];
    board.replaceChildren(...groups.map((cat) => {
      const rows = d.cases.filter((c) => c.category === cat);
      const found = rows.filter((c) => c.correct).length;
      return el("div", { class: "b-row" },
        el("p", { class: "b-name" }, CATEGORY_NAME[cat] || cat, CATEGORY_HINT[cat] ? el("small", { text: CATEGORY_HINT[cat] }) : null),
        el("p", { class: "b-score" }, el("b", { text: String(found) }), ` / ${rows.length}`),
        el("ul", { class: "b-dots" }, rows.map((c) => {
          const sure = c.confidence === "confident";
          const btn = el("button", {
            type: "button", class: `dot ${c.correct ? "ok" : "bad"}${sure ? "" : " unsure"}`, "data-id": c.id,
            "aria-label": describe(c), "aria-current": state.caseData?.id === c.id ? "true" : "false",
          });
          const show = () => { tip.textContent = `${describe(c)}. Tap to watch it.`; };
          btn.addEventListener("mouseenter", show);
          btn.addEventListener("focus", show);
          btn.addEventListener("click", () => openCase(c.id));
          return el("li", {}, btn);
        })));
    }));
    const apply = () => {
      const shown = new Set(d.cases.filter(pass).map((c) => c.id));
      board.querySelectorAll(".dot").forEach((b) => b.classList.toggle("is-dim", !shown.has(b.dataset.id)));
      const n = d.cases.filter(pass);
      $("#count").textContent = `${n.length} cases · ${n.filter((c) => c.correct).length} found`;
    };
    document.querySelectorAll(".chip").forEach((chip) => chip.addEventListener("click", () => {
      filter = chip.dataset.filter;
      document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-on", c === chip));
      apply();
    }));
    apply();
  }

  /* ---------- engineer panels ---------- */
  function svgEl(tag, attrs) {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  }
  function panel(title, ...body) {
    return el("details", { class: "panel" }, el("summary", { text: title }), el("div", { class: "panel-body" }, body));
  }
  const row = (label, value, note) => el("li", {}, el("span", {}, label, note ? el("small", { text: note }) : null), el("span", { text: value }));
  const link = (path, text) => el("a", { href: REPO + path, text });

  function curve(ab) {
    const keys = ["100%", "90%", "80%", "70%", "60%", "50%"];
    const L = 40, R = 480, T = 18, B = 170, y0 = 0.4, y1 = 0.85;
    const x = (k) => L + ((100 - parseInt(k, 10)) / 50) * (R - L);
    const y = (v) => B - ((v - y0) / (y1 - y0)) * (B - T);
    const svg = svgEl("svg", { viewBox: "0 0 500 200", class: "curve", role: "img", "aria-label": "Accuracy rises as it answers only its most confident cases" });
    for (const v of [0.5, 0.6, 0.7, 0.8]) {
      svg.append(svgEl("line", { x1: L, x2: R, y1: y(v), y2: y(v), class: "grid" }));
      const t = svgEl("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "lbl" }); t.textContent = v.toFixed(1); svg.append(t);
    }
    const pts = keys.map((k) => [x(k), y(ab.selective_accuracy[k].accuracy), ab.selective_accuracy[k].accuracy, k]);
    svg.append(svgEl("polyline", { points: pts.map((p) => `${p[0]},${p[1]}`).join(" "), class: "line" }));
    for (const [px, py, v, k] of pts) {
      svg.append(svgEl("circle", { cx: px, cy: py, r: 4, class: "dot" }));
      const t = svgEl("text", { x: px, y: py - 10, "text-anchor": "middle", class: "val" }); t.textContent = v.toFixed(2); svg.append(t);
      const l = svgEl("text", { x: px, y: B + 20, "text-anchor": "middle", class: "lbl" }); l.textContent = k; svg.append(l);
    }
    return svg;
  }

  function renderPanels(d) {
    const after = run(d, "T150-F2"), before = run(d, "T150-R3"), g = d.final_paired.gate2;
    const abl = [["A7-nomask", "Hiding old tool outputs", "dropped"], ["A7-noforce", "Forcing an answer at step 15", "kept"],
      ["A7-nodedup", "Loop guard", "dropped"], ["A7-noschema", "Per-tool argument grammar", "kept for reliability"]];
    const admission = d.final_paired.by_category?.admission;
    $("#panels").replaceChildren(
      panel("How it was tested",
        el("p", {}, "Benchmark: Cloud-OpsBench, recorded faults from two microservice shops. Model: Gemma 4 E4B, 4-bit, llama.cpp, temperature 0. The test rules were written and hashed before the test ran, with every later change logged as a dated amendment. The 150 test cases were used once."),
        el("p", {}, link("docs/02_eval_protocol.md", "Protocol and amendments"), " · ", link("tests/test_isolation.py", "label-isolation tests"), " · ", link("docs/14_security.md", "security tests"))),
      panel("Numbers, with confidence intervals",
        el("ul", { class: "rows" },
          row("Joint accuracy (JRA), before → after", `${f3(before.jra)} → ${f3(after.jra)}`, `after: 95% CI ${f3(after.jra_ci[0])}–${f3(after.jra_ci[1])}`),
          row("Paired change", `+${g.only_cand - g.only_base} (${g.only_cand}/${g.only_base})`, `exact McNemar p = ${g.mcnemar_p.toFixed(3)}`),
          row("Evidence closure (ECR)", `${f3(before.ecr)} → ${f3(after.ecr)}`, `change 95% CI ${f3(g.ecr_ci95[0])}–${f3(g.ecr_ci95[1])}`),
          row("Valid actions", `${pct0(before.valid)} → ${pct0(after.valid)}`),
          row("Published reference: GPT-5, Online Boutique", "0.68", "all categories incl. code defects; not like for like")),
        el("p", {}, link("docs/RESULTS.md", "Full results (generated from run files)"))),
      panel("What each fix changed",
        el("p", {}, "Each fix was removed one at a time on 150 development cases and compared case by case."),
        el("ul", { class: "rows" }, abl.map(([id, name, verdict]) => {
          const a = d.ablations[id]?.gate2;
          return a ? row(`Without: ${name}`, `${a.only_cand - a.only_base >= 0 ? "+" : ""}${a.only_cand - a.only_base}`, `p = ${a.mcnemar_p.toFixed(2)} · ${verdict}`) : null;
        }))),
      panel("Accuracy when it answers only its surest cases", el("p", {}, "Held-out test; the confidence score was frozen before the test ran."), curve(d.abstention)),
      panel("What failed",
        el("ul", { class: "rows" },
          row("Admission faults (quotas, permissions)", `${admission?.cand ?? 0} / ${admission?.n ?? 13}`, "never checks quotas or controller events"),
          row("Hiding old outputs to save memory", "hurt", "removing it gained 8 cases"),
          row("First score of 0.50", "really 0.37", "easy first sample + non-repeatable runs"),
          row("Nemotron 4B", "0 / 50", "looped without concluding")),
        el("p", {}, link("LESSONS.md", "All lessons"))),
      panel("Read the code", el("p", {}, link("README.md", "README"), " · ", link("src/causaops_spike", "agent harness"), " · ", link("src/causaops_spike/verifier.py", "verifier"), " · ", link("scripts/export_site_data.py", "how this page's data is made"))),
    );
  }

  /* ---------- boot ---------- */
  async function renderHero(d) {
    try {
      const c = await fetchCase(d.featured);
      orbit().render($("#hero-orbit"), mapCase(c, true), { upto: toolSteps(c).length - 1, final: true });
    } catch (err) {
      $("#hero-orbit").replaceChildren(el("p", { class: "sec-sub", text: `The map could not load (${err.message}).` }));
    }
  }

  async function boot() {
    let d;
    try {
      const res = await fetch("data/site.json");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      d = await res.json();
    } catch (err) {
      $("#stats").replaceChildren(el("p", { text: `Results could not load (${err.message}). They are in docs/RESULTS.md on GitHub.` }));
      return;
    }
    state.data = d;
    renderStats(d);
    renderResults(d);
    renderMisses(d);
    initBoard(d);
    renderPanels(d);
    renderHero(d);
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("case");
    await loadCase(d.cases.some((c) => c.id === fromHash) ? fromHash : d.featured);
    observeAnswer();
    initScroll();
  }
  boot();
})();
