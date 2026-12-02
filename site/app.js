/* CausaOps site: story, results, core samples and engineer panels.
   Data: site/data/*.json, exported from runs/ by scripts/export_site_data.py. The 3D cross-section
   lives in scene.js and listens for the "causaops:*" events dispatched here. */
(() => {
  "use strict";

  const REPO = "https://github.com/jasirjru/causaops/blob/main/";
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
  const emit = (name, detail) => window.dispatchEvent(new CustomEvent(`causaops:${name}`, { detail }));

  /* ---------- plain language ---------- */
  const ACTION = {
    GetResources: "Listed every part of the shop", DescribeResource: "Inspected it up close",
    GetAppYAML: "Read its settings", GetRecentLogs: "Read its recent logs", GetErrorLogs: "Read its error log",
    CheckServiceConnectivity: "Tested whether it answers", GetServiceDependencies: "Checked what it depends on",
    GetClusterConfiguration: "Checked the servers", GetAlerts: "Checked the alarms",
    CheckNodeServiceStatus: "Checked the server software", ListCodeFiles: "Listed its code files",
    GetSourceCode: "Read its code",
  };
  /* Featured case, narrated from its recorded output (raw output stays one tap away on every layer). */
  const FEATURED_STORY = {
    alarm: "Alarm: something in the shop keeps restarting",
    steps: {
      1: ["Listed every part of the shop", "**Payments has restarted 3 times.** Everything else looks healthy."],
      2: ["Read the payment service's error log", "**Empty.** The app isn't throwing errors, so something else is killing it."],
      3: ["Read its settings", "It has **two automatic health checks**. Worth a closer look."],
      4: ["Tried to inspect the pod", "Used an old name and got **“not found”**. A real slip; it corrects itself next."],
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

  /* ---------- the dig ---------- */
  const state = { data: null, caseData: null, layerEls: [], active: -1 };

  function layerNode(step, idx, total, story, elapsed) {
    const [title, found] = story || [ACTION[step.tool] || step.tool, keyLine(step.error || step.obs)];
    const slip = Boolean(step.error) || /not found/i.test(step.obs || "");
    const raw = el("details", { class: "raw" },
      el("summary", { text: "Show what it actually saw" }),
      el("pre", {}, el("span", { class: "call", text: `${step.tool} ${JSON.stringify(step.args || {})}` }), step.error || step.obs || ""));
    const tgt = target(step.args);
    return el("li", { class: `layer${slip ? " is-slip" : ""}`, "data-i": idx },
      el("div", { class: "layer-card" },
        el("p", { class: "layer-depth" }, el("span", { text: `layer ${idx + 1} of ${total}` }), el("span", { text: `${elapsed.toFixed(1)} s in` })),
        el("h3", { text: title }),
        el("p", { class: "found" }, story ? rich(found) : [tgt ? el("b", { text: `${tgt}: ` }) : null, found]),
        raw));
  }

  function rootNode(c, story) {
    const ok = c.correct;
    const said = story ? story.root : c.pred ? `${human(c.pred.fault_object)}: ${human(c.pred.root_cause)}` : "It ran out of steps without an answer.";
    const icon = ok
      ? el("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svgEl("path", { d: "M5 12.5l4.5 4.5L19 7" }))
      : el("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svgEl("path", { d: "M6 6l12 12M18 6L6 18" }));
    const sure = c.confidence === "confident" ? "It marked this answer “confident”." : "It marked this answer “not sure”.";
    return el("div", { class: "root-card" },
      el("span", { class: "tag", text: "the root it found" }),
      el("h3", { text: said }),
      el("span", { class: `verdict ${ok ? "ok" : "bad"}` }, icon, ok ? "Matches the real cause" : "Not the real cause"),
      el("p", { class: "truth", text: `real answer: ${c.truth.fault_object} · ${c.truth.root_cause}` }),
      el("p", { class: "sure", text: sure }),
      el("button", { type: "button", class: "again", text: "Dig another case ↓" }));
  }
  function svgEl(tag, attrs) {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  }

  async function loadCase(id) {
    let c;
    try {
      const res = await fetch(`data/cases/${id}.json`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      c = await res.json();
    } catch (err) {
      $("#layers").replaceChildren(el("li", { class: "layer" }, el("div", { class: "layer-card" }, `Could not load case ${id} (${err.message}).`)));
      return;
    }
    state.caseData = c;
    const story = id === state.data.featured ? FEATURED_STORY : null;
    const tools = c.steps.filter((s) => s.tool && s.tool !== "Submit");
    let t = 0;
    const nodes = tools.map((s, i) => { t += s.secs || 0; return layerNode(s, i, tools.length, story?.steps[s.i], t); });
    $("#layers").replaceChildren(...nodes);
    $("#root").replaceChildren(rootNode(c, story));
    $("#root .again").addEventListener("click", () => $("#cases").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" }));
    $("#alarm-text").textContent = story ? story.alarm : `Alarm: ${String(c.question || "").match(/'([^']+)'/)?.[1] || "something is wrong"}`;
    state.layerEls = nodes;
    state.active = -1;
    observeLayers();
    emit("case", { layers: tools.map((s) => ({ secs: s.secs || 1, slip: /not found/i.test(s.obs || "") || Boolean(s.error) })), correct: c.correct });
    document.querySelectorAll(".sample").forEach((b) => b.setAttribute("aria-current", b.dataset.id === id ? "true" : "false"));
    setActive(-1);
  }

  let layerObserver;
  function observeLayers() {
    layerObserver?.disconnect();
    layerObserver = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setActive(Number(e.target.dataset.i));
    }, { rootMargin: "-48% 0px -48% 0px" });
    state.layerEls.forEach((n) => layerObserver.observe(n));
  }
  function setActive(i) {
    state.active = i;
    const total = state.layerEls.length;
    state.layerEls.forEach((n, k) => n.classList.toggle("is-active", k === i));
    const shown = Math.max(0, i + 1);
    const secs = (state.caseData?.steps || []).filter((s) => s.tool && s.tool !== "Submit").slice(0, shown).reduce((a, s) => a + (s.secs || 0), 0);
    $("#gauge-val").textContent = `${shown} / ${total}`;
    $("#gauge-time").textContent = `${secs.toFixed(1)} s`;
    const frac = total ? shown / total : 0;
    const fill = $("#gauge-fill");
    fill.style.setProperty("--frac", String(frac));
    emit("layer", { index: i });
  }

  /* ---------- scroll: header, gauge, stage ---------- */
  function initScroll() {
    const top = $(".top"), gauge = $("#gauge"), dig = $("#dig"), surface = $(".surface"), stage = $(".stage");
    let ticking = false;
    const update = () => {
      ticking = false;
      const vh = window.innerHeight;
      const y = window.scrollY;
      top.classList.toggle("is-under", y > surface.offsetHeight * 0.75);
      const r = dig.getBoundingClientRect();
      const progress = Math.min(1.2, Math.max(0, (vh * 0.5 - r.top) / Math.max(1, r.height)));
      gauge.classList.toggle("is-on", r.top < vh * 0.5 && r.bottom > vh * 0.5);
      stage.classList.toggle("is-off", r.bottom < vh * 0.6);
      emit("progress", { surface: Math.min(1, y / Math.max(1, surface.offsetHeight)), dig: progress });
    };
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  /* ---------- results ---------- */
  const run = (d, id) => d.progression.find((p) => p.run === id);
  function renderFacts(d) {
    const after = run(d, "T150-F2"), before = run(d, "T150-R3");
    const g = d.final_paired.gate2;
    const ab = d.abstention;
    const risky = Object.entries(ab.by_risk_score || {}).filter(([k]) => Number(k) >= 1);
    const wrongWhenUnsure = risky.reduce((a, [, v]) => a + v.wrong, 0);
    const allUnsure = risky.reduce((a, [, v]) => a + v.wrong + v.right, 0);
    const sure = (ab.by_risk_score || {})["0"] || { right: 0, wrong: 0 };
    const sureTotal = sure.right + sure.wrong;
    const src = (path, label) => el("a", { href: REPO + path, text: label });
    const facts = [
      [pct0(after.jra), "",
        `of breakdowns it had never seen were diagnosed exactly right: the right part and the right cause. Up from ${pct0(before.jra)} before the engineering work.`,
        [`95% CI ${f3(after.jra_ci[0])}–${f3(after.jra_ci[1])} · +${g.only_cand - g.only_base} cases, p = ${g.mcnemar_p.toFixed(3)} · `, src("runs/compare_T150-R3_vs_T150-F2.json", "source")]],
      [pct0(sure.right / Math.max(1, sureTotal)), "ok",
        `right when it says it's sure (${sure.right} of ${sureTotal}). When it isn't sure, it says so: those answers were wrong ${wrongWhenUnsure} times out of ${allUnsure}.`,
        ["confidence score frozen before the test · ", src("runs/abstention_offline.json", "source")]],
      [`${(after.vram_mb / 1024).toFixed(1)} GB`, "",
        "of graphics memory. It runs free and offline on one laptop, so private logs never leave the machine.",
        [`about ${after.p50_s} s per investigation · `, src("runs/T150-F2/eval_summary.json", "source")]],
    ];
    $("#facts").replaceChildren(...facts.map(([num, cls, text, small]) => el("li", { class: "fact" },
      el("span", { class: `fact-num ${cls}`, text: num }),
      el("p", { class: "fact-text" }, text, el("small", {}, small)))));
  }

  /* ---------- core samples ---------- */
  function initSamples(d) {
    const list = $("#samples");
    let filter = "all";
    const pass = (c) => filter === "all" || (filter === "correct" && c.correct) || (filter === "wrong" && !c.correct)
      || (filter === "notsure" && c.confidence !== "confident");
    const render = () => {
      const shown = d.cases.filter(pass);
      list.replaceChildren(...shown.map((c) => {
        const steps = Math.max(1, c.steps || 6);
        const btn = el("button", {
          type: "button", class: "sample", "data-id": c.id,
          "aria-label": `${c.correct ? "Found the root" : "Missed"}, ${c.confidence === "confident" ? "confident" : "not sure"}: ${c.category} fault, case ${c.id}`,
          "aria-current": state.caseData?.id === c.id ? "true" : "false",
          style: `--h:${2.6 + steps * 0.32}rem;--band:${0.5}rem;--cap:${c.correct ? "var(--ok)" : "var(--bad)"};--tip:${c.confidence === "confident" ? "transparent" : "var(--warn)"}`,
        });
        btn.addEventListener("click", async () => {
          history.replaceState(null, "", `#case=${c.id}`);
          await loadCase(c.id);
          $("#dig").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
        });
        return el("li", {}, btn);
      }));
      $("#count").textContent = `${shown.length} cases · ${shown.filter((c) => c.correct).length} found the root`;
    };
    document.querySelectorAll(".chip").forEach((chip) => chip.addEventListener("click", () => {
      filter = chip.dataset.filter;
      document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-on", c === chip));
      render();
    }));
    render();
    list.after(el("p", { class: "legend" },
      el("span", {}, el("i", { style: "background:var(--ok)" }), "found the root"),
      el("span", {}, el("i", { style: "background:var(--bad)" }), "missed"),
      el("span", {}, el("i", { style: "background:var(--warn)" }), "said “not sure”"),
      el("span", { text: "taller sample = more steps" })));
  }

  /* ---------- engineer panels ---------- */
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
      panel("When it's sure", el("p", {}, "Accuracy when answering only its most confident cases (held-out test):"), curve(d.abstention)),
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
  async function boot() {
    let d;
    try {
      const res = await fetch("data/site.json");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      d = await res.json();
    } catch (err) {
      $("#facts").replaceChildren(el("li", { class: "fact" }, `Results could not load (${err.message}). They are in docs/RESULTS.md on GitHub.`));
      return;
    }
    state.data = d;
    renderFacts(d);
    initSamples(d);
    renderPanels(d);
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("case");
    await loadCase(d.cases.some((c) => c.id === fromHash) ? fromHash : d.featured);
    initScroll();
  }
  boot();
})();
