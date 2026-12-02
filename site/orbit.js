/* BugTrace ring map: the shop's real services on rings around the front door. As the investigation is read,
   a sand path grows to each service the AI actually inspected; at the end the true cause is marked
   (and a wrong guess is marked in red). Plain SVG, no libraries. Exposes window.CausaOrbit. */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const C = 260;
  const svg = (tag, attrs = {}, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };

  /* ---------- which service a step looked at ---------- */
  const INFRA = /^(node\/|worker|kubelet|containerd|kube-proxy|node$)/;
  const podBase = (name) => String(name).replace(/-[a-z0-9]{8,10}-[a-z0-9]{5}$/, "").replace(/-[a-z0-9]{5}$/, "").replace(/-\d+$/, "");
  function idOf(raw) {
    const s = String(raw || "").toLowerCase().replace(/^app\//, "").replace(/^(service|pod|deployment)\//, "");
    if (!s) return null;
    return INFRA.test(s) ? "servers" : podBase(s);
  }
  function targetOf(args) {
    const a = args || {};
    const sel = /app=([\w-]+)/.exec(a.label_selector || "");
    const raw = a.service_name || a.app_name || (sel && sel[1]) || a.name;
    if (raw) return idOf(raw);
    return a.resource_type ? "all" : null;
  }
  const plain = (id) => (id === "servers" ? "servers" : id.replace(/^tsdb.*/, "database").replace(/^ts-/, "").replace(/-service$/, "").replace(/-/g, " "));

  /* ---------- the two systems in the benchmark ---------- */
  const BOUTIQUE = {
    center: ["frontend", "website"],
    rings: [
      [["adservice", "ads"], ["recommendationservice", "recommendations"], ["productcatalogservice", "catalog"], ["cartservice", "cart"],
        ["shippingservice", "shipping"], ["currencyservice", "currency"], ["checkoutservice", "checkout"]],
      [["paymentservice", "payments"], ["emailservice", "email"], ["redis-cart", "cart database"]],
      [["servers", "servers"]],
    ],
  };
  function trainTicket(ids) {
    const set = [...new Set(ids.filter((x) => x && x !== "all" && x !== "servers" && x !== "ts-gateway-service"))].slice(0, 11);
    return {
      center: ["ts-gateway-service", "gateway"],
      rings: [set.slice(0, 7).map((id) => [id, plain(id)]), set.slice(7).map((id) => [id, plain(id)]), [["servers", "servers"]]],
    };
  }
  const RADII = [128, 190, 238];
  const OFFSET = [-90, 30, 90];

  function layout(sys) {
    const pos = new Map([[sys.center[0], { x: C, y: C, name: sys.center[1], ring: -1 }]]);
    sys.rings.forEach((ring, r) => ring.forEach(([id, name], i) => {
      const a = ((OFFSET[r] + (360 / Math.max(1, ring.length)) * i) * Math.PI) / 180;
      pos.set(id, { x: C + Math.cos(a) * RADII[r], y: C + Math.sin(a) * RADII[r], name, ring: r, a });
    }));
    return pos;
  }

  /* a gentle curve between two points, bowed away from the centre */
  function curve(p, q) {
    const mx = (p.x + q.x) / 2, my = (p.y + q.y) / 2;
    const dx = mx - C, dy = my - C, len = Math.hypot(dx, dy) || 1;
    const bow = Math.min(46, Math.hypot(q.x - p.x, q.y - p.y) * 0.25);
    return ` Q ${mx + (dx / len) * bow} ${my + (dy / len) * bow} ${q.x} ${q.y}`;
  }

  /**
   * Draw (or redraw) the map into `host`.
   * @param {HTMLElement} host
   * @param {{system: string, targets: object[], truth: string, pred: string|null, correct: boolean, alarm?: string}} c
   * @param {{upto: number, final: boolean}} view  upto = index of the last step shown (-1 = none yet)
   */
  function render(host, c, view) {
    const targets = c.targets.map(targetOf);
    const truth = idOf(c.truth), pred = idOf(c.pred);
    const sys = c.system === "trainticket" ? trainTicket([...targets, truth, pred]) : BOUTIQUE;
    const pos = layout(sys);
    const known = (id) => (id && pos.has(id) ? id : null);
    const shown = targets.slice(0, view.upto + 1);
    const visited = shown.map(known).filter(Boolean);
    const current = view.final ? null : known(shown[shown.length - 1]);
    const scanAll = !view.final && shown[shown.length - 1] === "all";

    const root = svg("svg", { viewBox: "-56 -8 632 536", role: "img", "aria-label": mapLabel(c, view, pos, truth, pred) });
    const defs = svg("defs");
    defs.innerHTML = '<radialGradient id="orb-core" cx="50%" cy="45%" r="60%"><stop offset="0" stop-color="#3f7a52"/><stop offset="1" stop-color="#173828"/></radialGradient>'
      + '<radialGradient id="orb-halo" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#d9c3a0" stop-opacity="0.5"/><stop offset="1" stop-color="#d9c3a0" stop-opacity="0"/></radialGradient>'
      + '<radialGradient id="orb-bad" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#e07a5f" stop-opacity="0.5"/><stop offset="1" stop-color="#e07a5f" stop-opacity="0"/></radialGradient>';
    root.append(defs);
    [RADII[0], RADII[1], RADII[2], 70].forEach((r, i) => root.append(svg("circle", { class: `o-ring${i % 2 ? " dash" : ""}${scanAll ? " scan" : ""}`, cx: C, cy: C, r })));
    const deco = svg("g", { class: "o-spin" });
    [[C, C - 254], [C + 254, C], [C - 180, C + 180], [C + 180, C + 180]].forEach(([x, y]) => deco.append(svg("circle", { class: "o-dot", cx: x, cy: y, r: 4 })));
    root.append(deco);

    /* the path the AI took */
    let d = `M ${C} ${C}`, last = pos.get(sys.center[0]);
    const order = [...new Set(visited)];
    if (view.final && pred && known(pred) && !order.includes(pred)) order.push(pred);
    if (view.final && c.correct && truth && known(truth) && !order.includes(truth)) order.push(truth);
    order.forEach((id) => { const p = pos.get(id); if (p !== last) { d += curve(last, p); last = p; } });
    if (order.length) root.append(svg("path", { class: "o-trail", d }));

    /* nodes and labels */
    pos.forEach((p, id) => {
      if (id === sys.center[0]) return;
      const isCause = view.final && id === truth;
      const isWrong = view.final && !c.correct && id === pred;
      if (isCause) root.append(svg("circle", { cx: p.x, cy: p.y, r: 44, fill: "url(#orb-halo)" }));
      if (isWrong) root.append(svg("circle", { cx: p.x, cy: p.y, r: 40, fill: "url(#orb-bad)" }));
      if (id === current) root.append(svg("circle", { class: "o-now", cx: p.x, cy: p.y, r: 18 }));
      const cls = ["o-node", visited.includes(id) && "seen", id === current && "now", isCause && "cause", isWrong && "wrong", c.alarm === id && !view.final && view.upto < 0 && "alarm"].filter(Boolean).join(" ");
      root.append(svg("circle", { class: cls, cx: p.x, cy: p.y, r: isCause || isWrong ? 12 : 8.5 }));
      const out = p.ring === 2 ? 0 : 24;
      const ang = p.a ?? 0;
      const lx = p.x + Math.cos(ang) * out, ly = p.y + Math.sin(ang) * out + (p.ring === 2 ? 30 : 4);
      const anchor = p.ring === 2 || Math.abs(Math.cos(ang)) < 0.35 ? "middle" : Math.cos(ang) > 0 ? "start" : "end";
      const label = isCause ? `CAUSE · ${p.name}` : isWrong ? `ITS GUESS · ${p.name}` : c.alarm === id && view.upto < 0 && !view.final ? `ALARM · ${p.name}` : p.name;
      root.append(svg("text", { class: `o-lbl${isCause ? " cause" : ""}${isWrong ? " wrong" : ""}${visited.includes(id) || id === current ? " seen" : ""}`, x: lx, y: ly, "text-anchor": anchor }, label));
    });

    /* the front door in the middle */
    root.append(svg("circle", { class: "o-core", cx: C, cy: C, r: 46 }));
    const mark = view.final
      ? svg("path", { class: "o-mark", d: c.correct ? "M244 262 l11 11 l22 -24" : "M248 248 l24 24 M272 248 l-24 24" })
      : svg("circle", { class: "o-mark dot", cx: C, cy: C, r: 6 });
    root.append(mark);
    root.append(svg("text", { class: "o-lbl center", x: C, y: C + 72, "text-anchor": "middle" }, sys.center[1]));
    host.replaceChildren(root);
  }

  function mapLabel(c, view, pos, truth, pred) {
    const name = (id) => pos.get(id)?.name || id;
    if (view.final) return c.correct ? `The real cause is ${name(truth)}, and the AI found it.` : `The AI blamed ${name(pred)}; the real cause was ${name(truth)}.`;
    return `Map of the shop's services. ${view.upto + 1} steps shown so far.`;
  }

  window.CausaOrbit = { render, targetOf, idOf };
})();
