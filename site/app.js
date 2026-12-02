/* CausaOps site: six slides (hook, dig, pattern, misses, cases, engineers).
   Data: site/data/*.json, exported from runs/ by scripts/export_site_data.py. The 3D root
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
  const state = { data: null, caseData: null, stepEls: [], active: -1 };
  const toolSteps = (c) => (c?.steps || []).filter((s) => s.tool && s.tool !== "Submit");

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
      el("span", { class: "said", text: "Its answer:" }),
      el("h3", { text: said }),
      el("div", { class: "slip-m" },
        el("span", { class: `mark ${c.correct ? "ok" : "bad"}`, text: c.correct ? "✓ right" : "✗ wrong" }),
        el("span", { class: `mark ${sure ? "ok" : "unsure"}`, text: sure ? "said: sure" : "said: not sure" })),
      el("p", { class: "truth", text: `real cause: ${c.truth.fault_object} · ${c.truth.root_cause}` }),
      el("button", { type: "button", class: "again", text: "Pick another breakdown ↓" }));
  }

  async function loadCase(id) {
    let c;
    try {
      const res = await fetch(`data/cases/${id}.json`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      c = await res.json();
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
    $("#dig-alarm").textContent = `${alarm}. ${tools.length} steps, ${Math.round(t)} seconds.`;
    state.stepEls = nodes;
    observeSteps();
    emit("case", { steps: tools.length, correct: c.correct });
    document.querySelectorAll(".sample").forEach((b) => b.setAttribute("aria-current", b.dataset.id === id ? "true" : "false"));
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
    emit("step", { index: i, total });
  }

  /* ---------- scroll: header, counter, stage ---------- */
  function initScroll() {
    const top = $(".top"), counter = $("#counter"), dig = $("#dig"), hook = $(".hook"), stage = $(".stage"), found = $("#found");
    let ticking = false;
    const update = () => {
      ticking = false;
      const vh = window.innerHeight;
      top.classList.toggle("is-under", window.scrollY > 40);
      const r = dig.getBoundingClientRect();
      const f = found.getBoundingClientRect();
      counter.classList.toggle("is-on", r.top < vh * 0.4 && f.top > vh * 0.55);
      stage.classList.toggle("is-off", r.bottom < vh * 0.55);
      const hookProgress = Math.min(1, Math.max(0, window.scrollY / Math.max(1, hook.offsetHeight)));
      emit("progress", { hook: hookProgress, inDig: r.top < vh * 0.6, atRoot: f.top < vh * 0.7 });
    };
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  /* ---------- 3/6 pattern ---------- */
  const run = (d, id) => d.progression.find((p) => p.run === id);
  function renderPattern(d) {
    const after = run(d, "T150-F2"), before = run(d, "T150-R3");
    const g = d.final_paired.gate2;
    const byRisk = d.abstention.by_risk_score || {};
    const sure = byRisk["0"] || { right: 0, wrong: 0 };
    const sureN = sure.right + sure.wrong;
    const unsure = Object.entries(byRisk).filter(([k]) => Number(k) >= 1)
      .reduce((a, [, v]) => ({ right: a.right + v.right, wrong: a.wrong + v.wrong }), { right: 0, wrong: 0 });
    const unsureN = unsure.right + unsure.wrong;
    const src = (path, label) => el("a", { href: REPO + path, text: label });
    const rows = [
      ["finds the exact broken part and the cause", `up from ${pct0(before.jra)} before the fixes`, pct0(after.jra), ""],
      ["when it says “I'm sure”", `right ${sure.right} times out of ${sureN}`, pct0(sure.right / Math.max(1, sureN)), ""],
      ["when it says “not sure”", `wrong ${unsure.wrong} times out of ${unsureN}, so the warning is honest`, `${unsure.wrong}/${unsureN}`, "pen"],
      ["runs on one laptop, free and offline", `about ${Math.round(after.p50_s)} s per breakdown, nothing leaves the machine`, `${(after.vram_mb / 1024).toFixed(1)} GB`, "pen"],
    ];
    $("#pattern-rows").replaceChildren(...rows.map(([k, a, num, cls]) => el("li", { class: "slip row" },
      el("div", {}, el("p", { class: "slip-k", text: k }), el("p", { class: "slip-a", text: a })),
      el("span", { class: `grade ${cls}`, text: num }))));
    $("#pattern-foot").replaceChildren(
      `Cloud-OpsBench, 150 held-out cases, used once. 47% has a 95% interval of ${pct0(after.jra_ci[0])} to ${pct0(after.jra_ci[1])}; the gain is +${g.only_cand - g.only_base} cases (p = ${g.mcnemar_p.toFixed(2)}, not yet conclusive). `,
      src("docs/RESULTS.md", "All results"), " · ", src("runs/abstention_offline.json", "confidence data"));
  }

  /* ---------- 4/6 misses ---------- */
  function renderMisses(d) {
    const missed = d.cases.filter((c) => !c.correct);
    const sureWrong = missed.filter((c) => c.confidence === "confident").length;
    const admission = d.final_paired.by_category?.admission;
    const flaggedWrong = missed.length - sureWrong;
    $("#miss-sub").textContent = `It got ${missed.length} of 150 wrong. Three real misses, picked by a fixed rule: the first of each kind.`;
    const withPred = missed.filter((c) => c.pred);
    const adm = withPred.find((c) => c.category === "admission");
    const confidentMiss = withPred.find((c) => c.category !== "admission" && c.confidence === "confident");
    const flagged = withPred.find((c) => c.category !== "admission" && c.confidence !== "confident");
    const card = (c, k, note) => {
      const b = el("button", { type: "button", class: "again", text: "Watch this dig ↑" });
      b.addEventListener("click", () => openCase(c.id));
      return el("article", { class: "slip" },
        el("p", { class: "slip-k", text: k }),
        el("div", { class: "vs" },
          el("p", {}, el("span", { text: "it said" }), el("s", { text: `${human(c.pred.fault_object)}: ${human(c.pred.root_cause)}` })),
          el("p", {}, el("span", { text: "really" }), el("b", { text: `${human(c.truth.fault_object)}: ${human(c.truth.root_cause)}` }))),
        el("p", { class: "slip-m", text: note }), b);
    };
    $("#miss-grid").replaceChildren(
      adm ? card(adm, "its blind spot: permissions", `Quota and permission faults: ${admission?.cand ?? 0} of ${admission?.n ?? 13} solved. It never checks quotas.`) : "",
      confidentMiss ? card(confidentMiss, "sure, and wrong", `It said it was sure. This happened ${sureWrong} times in 150.`) : "",
      flagged ? card(flagged, "wrong, but it warned you", `It said “not sure”. ${flaggedWrong} of its misses came with that warning.`) : "");
  }

  /* ---------- 5/6 cases ---------- */
  const CATEGORY_SHORT = { admission: "permissions", infrastructure: "infra" };
  async function openCase(id) {
    history.replaceState(null, "", `#case=${id}`);
    await loadCase(id);
    $("#dig").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }
  function initSamples(d) {
    const list = $("#samples");
    let filter = "all";
    const pass = (c) => filter === "all" || (filter === "correct" && c.correct) || (filter === "wrong" && !c.correct)
      || (filter === "notsure" && c.confidence !== "confident");
    const render = () => {
      const shown = d.cases.filter(pass);
      list.replaceChildren(...shown.map((c) => {
        const sure = c.confidence === "confident";
        const btn = el("button", {
          type: "button", class: `sample ${c.correct ? "ok" : "bad"}${sure ? "" : " unsure"}`, "data-id": c.id,
          "aria-label": `${c.correct ? "Found it" : "Missed"}, ${sure ? "said sure" : "said not sure"}: ${c.category} fault, ${c.steps} steps`,
          "aria-current": state.caseData?.id === c.id ? "true" : "false",
        }, el("span", { class: "s-mark", text: c.correct ? "✓" : "✗" }), el("span", { class: "s-cat", text: `${CATEGORY_SHORT[c.category] || c.category} · ${c.steps} steps` }));
        btn.addEventListener("click", () => openCase(c.id));
        return el("li", {}, btn);
      }));
      $("#count").textContent = `${shown.length} cases · ${shown.filter((c) => c.correct).length} found`;
    };
    document.querySelectorAll(".chip").forEach((chip) => chip.addEventListener("click", () => {
      filter = chip.dataset.filter;
      document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-on", c === chip));
      render();
    }));
    render();
    list.after(el("p", { class: "legend" },
      el("span", {}, el("b", { class: "g", text: "✓" }), " found the cause"),
      el("span", {}, el("b", { class: "r", text: "✗" }), " missed"),
      el("span", { text: "striped card = it said “not sure”" })));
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
      $("#pattern-rows").replaceChildren(el("li", { class: "slip" }, `Results could not load (${err.message}). They are in docs/RESULTS.md on GitHub.`));
      return;
    }
    state.data = d;
    renderPattern(d);
    renderMisses(d);
    initSamples(d);
    renderPanels(d);
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("case");
    await loadCase(d.cases.some((c) => c.id === fromHash) ? fromHash : d.featured);
    initScroll();
  }
  boot();
})();
