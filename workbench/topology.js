// SPDX-License-Identifier: BSD-3-Clause
// Protocol names and reports follow ANRGUSC/espnow-protocols-rust at 32c61ca.
const protocolNames = {
  "push-sum": "Push-Sum",
  "two-phase-commit": "Two-phase commit",
  "tag-aggregation": "TAG aggregation",
  broadcast: "Radio broadcast",
  "coap-confirmable": "CoAP confirmable",
  aodv: "AODV",
  "bcp-collection": "BCP collection",
  "beacon-etx": "Beacon ETX",
  "ctp-collection": "CTP collection",
  "ftsp-sync": "FTSP sync",
  "orw-forwarding": "ORW forwarding",
  "sixp-schedule": "6P schedule",
  "g-counter": "G-counter",
};
const explanations = {
  broadcast:
    "Drag a node to explore coverage. A broadcasts by default. Each listener that decodes a packet counts as one reception.",
  hello: "A periodically says hello. Watch B report each greeting it receives.",
  flooding:
    "A shares a new version. Each node adopts and forwards it once, even if several copies arrive.",
  "coap-confirmable":
    "A sends a request to B and waits for confirmation. Compare the number of attempts with how often B applies the effect.",
  aodv: "Follow a route request through the network and watch replies establish a path to the destination.",
  "bcp-collection":
    "Nodes forward data toward the sink using queue pressure and link cost. Watch the sink report deliveries.",
  "beacon-etx":
    "Nodes exchange beacons to estimate link reliability. Lower ETX means fewer expected transmissions.",
  consensus:
    "Follow the proposals and compare the values that nodes decide on.",
  "ctp-collection":
    "Nodes choose parents to form a collection tree. Follow data as it moves toward the sink.",
  "distributed-snapshot":
    "Markers let nodes record local state during an exchange. Watch for snapshot completion.",
  echo: "A wave travels outward. Replies travel back until the initiating node can report completion.",
  "ftsp-sync":
    "Nodes use timing broadcasts to relate their local clocks to a shared reference. Compare successive samples.",
  "g-counter":
    "Each node can increment its own count. Watch replicas merge updates and converge on a total.",
  "leader-election":
    "Nodes exchange candidate IDs. Compare the leader each node eventually reports.",
  "orw-forwarding":
    "Potential forwarders compete to relay a packet. Watch which relay sends it onward.",
  "paged-dissemination":
    "Nodes acquire an update in pages. Watch when each node has staged a complete version.",
  "push-sum":
    "Nodes exchange parts of their sum and weight. Their ratio estimates the network average.",
  "sixp-schedule":
    "Neighbors negotiate transmission slots. Compare their reports to see which slots they agree on.",
  "spray-and-wait":
    "A limited number of copies spread between nodes. Relays then wait for contact with the destination.",
  "stabilizing-ring":
    "Watch neighboring nodes update state as the ring works toward a single circulating privilege.",
  "tag-aggregation":
    "Nodes combine readings along a tree. Compare aggregate reports for each collection round.",
  trickle:
    "Nodes slow down repeated broadcasts when neighbors agree. Watch for shorter intervals after an inconsistent update.",
  "two-phase-commit":
    "Participants vote before the coordinator announces a decision. Compare their final outcomes.",
};

let view;
function defaultView(positions = {}) {
  const points = Object.values(positions).filter((p) =>
    p.every(Number.isFinite),
  );
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1]);
  const left = Math.min(0, ...xs),
    right = Math.max(0, ...xs);
  const top = Math.min(0, ...ys),
    bottom = Math.max(0, ...ys);
  const width = Math.max(
    50,
    1.15 * (right - left),
    (1.15 * (bottom - top)) / 0.6,
  );
  return {
    x: (left + right - width) / 2,
    y: (top + bottom - width * 0.6) / 2,
    width,
  };
}
function outside([x, y]) {
  return (
    x < view.x ||
    y < view.y ||
    x > view.x + view.width ||
    y > view.y + view.width * 0.6
  );
}

// Invert ITU-R P.1238-12 Eq. (1) using the parameters in radio-poc/placement.py.
// With 120 bytes, seed 41, 100 isolated transmissions at 10 ms intervals and
// both sigmas zero, the ns-3.44 fixture delivered 100/100 at -89 and 0/100 at
// -90 dBm. Approximate decoding by that midpoint and the configured preamble gate.
function reach(rf) {
  const margin =
    rf.tx_power_dBm -
    rf.reference_loss_db -
    Math.max(-89.5, rf.preamble_min_dbm);
  const spread = Math.hypot(rf.shadow_fading_sigma, rf.temporal_sigma_db);
  // 1.28155 is the standard normal 90th percentile. The model clamps d at 1 m.
  function radius(z) {
    const budget = margin - z * spread;
    if (budget < 0 || !(rf.path_loss_exponent > 0)) return 0;
    return Math.min(1e6, 10 ** (budget / (10 * rf.path_loss_exponent)));
  }
  return { high: radius(1.28155), weak: radius(-1.28155) };
}

function surface(canvas, bounds) {
  const width = canvas.clientWidth,
    height = canvas.clientHeight;
  const scale = window.devicePixelRatio || 1;
  if (
    canvas.width !== Math.round(width * scale) ||
    canvas.height !== Math.round(height * scale)
  ) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const px = width / bounds.width;
  function project([x, y]) {
    return [(x - bounds.x) * px, (y - bounds.y) * px];
  }
  function segment(a, b, color, dashed = false, weight = 2) {
    ctx.beginPath();
    ctx.moveTo(...project(a));
    ctx.lineTo(...project(b));
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.setLineDash(dashed ? [6, 5] : []);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  return { ctx, project, segment, px };
}

function radii() {
  if (config.engine !== "placed") return reach(config.rf);
  const spread = config.cutoff_m - config.reliable_m;
  if (spread <= 0) return { high: 0, weak: 0 };
  return {
    high: config.reliable_m + spread * 0.1,
    weak: config.cutoff_m - spread * 0.1,
  };
}

function refreshLinks() {
  const canvas = $("overlay");
  if (!canvas || !canvas.clientWidth) return;
  const { ctx, project, segment, px } = surface(canvas, view);
  const [originX, originY] = project([0, 0]);
  segment([view.x, 0], [view.x + view.width, 0], "#77968f", true, 1);
  segment([0, view.y], [0, view.y + view.width * 0.6], "#77968f", true, 1);
  ctx.fillStyle = "#40635c";
  ctx.fillText("(0, 0)", originX + 4, originY - 5);
  const { high, weak } = radii();
  const placed = config.engine === "placed";
  if (placed) {
    $("neighbors").replaceChildren();
    el("h2", "Delivery from " + selected, $("neighbors"));
    for (const [id, xy] of Object.entries(config.positions)) {
      if (id === selected) continue;
      const [a, b] = config.positions[selected];
      const d = Math.hypot(a - xy[0], b - xy[1]);
      const chance = clamp(
        (config.cutoff_m - d) / (config.cutoff_m - config.reliable_m),
        0,
        1,
      );
      el(
        "p",
        id +
          " · " +
          d.toFixed(2) +
          " m · " +
          (weak ? (100 * chance).toFixed(1) + "%" : "invalid range"),
        $("neighbors"),
      );
    }
  }
  const entries = Object.entries(config.positions);
  let strong = 0,
    faint = 0;
  for (const [i, [id, a]] of entries.entries()) {
    if (
      $("ranges").checked &&
      high &&
      (entries.length <= 8 || id === selected)
    ) {
      ctx.beginPath();
      ctx.arc(...project(a), high * px, 0, Math.PI * 2);
      ctx.fillStyle = id === selected ? "#159d8912" : "#159d8904";
      ctx.fill();
      ctx.strokeStyle = id === selected ? "#08786b" : "#31988862";
      ctx.lineWidth = id === selected ? 2 : 1;
      ctx.stroke();
    }
    for (const [other, b] of entries.slice(i + 1)) {
      const d = Math.max(placed ? 0 : 1, Math.hypot(a[0] - b[0], a[1] - b[1]));
      if (d > weak) continue;
      const good = d <= high;
      if (good) strong++;
      else faint++;
      const focus = id === selected || other === selected;
      if ($("links").checked && (entries.length <= 64 || focus))
        segment(
          a,
          b,
          good ? (focus ? "#097e74" : "#39898155") : "#b86820",
          !good,
          focus ? 2.4 : 1.3,
        );
    }
  }
  const distance =
    high >= 1e6 ? "≥1,000 km" : high ? high.toFixed(1) + " m" : "below 1 m";
  $("estimate").textContent =
    "90% radius ≈ " +
    distance +
    " · " +
    strong +
    " high, " +
    faint +
    " weak links. " +
    (placed
      ? weak
        ? "The seed controls packet losses."
        : "Increase cutoff above reliable distance."
      : (high > 30 || high < 4
          ? "Radius extrapolated beyond the 4–30 m fit. "
          : "") +
        (high > view.width * 0.3 ? "Use Fit range to see the circle. " : "") +
        "Estimates assume isolated packets. Interference and the radio seed can change delivery.");
  $("map").dataset.scale =
    +view.width.toFixed(2) + " × " + +(view.width * 0.6).toFixed(2) + " m";
}

function setupMap() {
  const map = $("map");
  function scale(factor, u = 0.5, v = 0.5) {
    const width = clamp(view.width * factor, 1, 3800000);
    view.x += (view.width - width) * u;
    view.y += (view.width - width) * v * 0.6;
    view.width = width;
    draw();
  }
  $("mapIn").onclick = () => scale(0.67);
  $("mapOut").onclick = () => scale(1.5);
  $("fitNodes").onclick = () => {
    const points = Object.values(config.positions);
    const xs = points.map((a) => a[0]),
      ys = points.map((a) => a[1]);
    const dx = Math.max(...xs) - Math.min(...xs),
      dy = Math.max(...ys) - Math.min(...ys);
    const width = Math.max(5, dx * 1.32, dy * 2.2);
    view = {
      x: Math.min(...xs) + (dx - width) / 2,
      y: Math.min(...ys) + (dy - width * 0.6) / 2,
      width,
    };
    draw();
  };
  map.addEventListener(
    "wheel",
    (e) => {
      if (!config.positions || e.ctrlKey) return;
      e.preventDefault();
      const box = map.getBoundingClientRect();
      scale(
        Math.exp(clamp(e.deltaY * 0.002, -0.5, 0.5)),
        (e.clientX - box.left) / box.width,
        (e.clientY - box.top) / box.height,
      );
    },
    { passive: false },
  );
  map.onpointerdown = (e) => {
    if (e.target !== map || !config.positions || e.button !== 0) return;
    const { x, y, width } = view;
    map.setPointerCapture(e.pointerId);
    map.onpointermove = (ev) => {
      view.x = x - ((ev.clientX - e.clientX) * width) / map.clientWidth;
      view.y = y - ((ev.clientY - e.clientY) * width) / map.clientWidth;
      draw();
    };
    map.onlostpointercapture = () => {
      map.onpointermove = null;
    };
  };
  $("ranges").onchange = $("links").onchange = refreshLinks;
  $("fit").onclick = () => {
    const [x, y] = config.positions[selected];
    const width = Math.max(5, radii().high * 3.8);
    view = { width, x: x - width / 2, y: y - width * 0.3 };
    draw();
  };
  $("resetScale").onclick = () => {
    const [x, y] = config.positions[selected];
    view = { x: x - 25, y: y - 15, width: 50 };
    draw();
  };
  new ResizeObserver(refreshLinks).observe($("map"));
}

let animation, playback;
function pauseReplay() {
  cancelAnimationFrame(animation);
  animation = null;
  $("play").textContent = "Play";
}

const colors = {
  send: "#b35c00",
  receive: "#00806c",
  report: "#6547b5",
  loss: "#bd363d",
};
const stamp = (ms) => Number(ms.toFixed(6)) + " ms";
const clamp = (v, a, b) => Math.max(a, Math.min(v, b));

// Frame layouts from ANRGUSC/espnow-protocols-rust 32c61ca,
// protocols/{two-phase-commit,consensus,leader-election}/src/transition.rs
// and protocols/push-sum/src/lib.rs (Share::decode).
function describeFrame(protocol, hex) {
  const bytes = Uint8Array.from(hex.match(/../g), (b) => parseInt(b, 16));
  const [tag, origin, value] = bytes;
  if (protocol === "two-phase-commit" && bytes.length === 2)
    return [
      "",
      "Prepare",
      origin ? "Vote yes" : "Vote no",
      origin ? "Commit" : "Abort",
    ][tag];
  if (protocol === "consensus" && bytes.length === 3)
    return String.fromCharCode(origin) + " votes " + value;
  if (protocol === "leader-election" && bytes.length === 3)
    return "Candidate " + String.fromCharCode(origin) + " · priority " + value;
  if (protocol === "push-sum" && bytes.length === 9) {
    const frame = new DataView(bytes.buffer);
    return (
      "Transfer " +
      tag +
      " · sum " +
      frame.getUint32(1, true) +
      " · weight " +
      frame.getUint32(5, true)
    );
  }
}

function replayEvents(c, records) {
  const groups = new Map(),
    keys = new Map();
  const timed = [];
  for (const row of records) {
    if (!Number.isFinite(row.ms)) continue;
    const r = { ...row, row };
    let id;
    if (c.engine === "radio") {
      id = r.detail;
    } else if (c.engine === "c3") {
      const d = JSON.parse(r.detail);
      if (d.descriptor_id != null) {
        id =
          String.fromCharCode(65 + (d.src ?? d.node)) + "/" + d.descriptor_id;
        if (d.key != null) keys.set(d.key, id);
      } else id = keys.get(d.key);
      r.frame = d.mpdu;
    } else {
      if (c.engine === "ns3") id = r.detail.match(/Request \d+$/)?.[0];
      const dest = r.detail.match(/to: NodeId\((\d+)\)/);
      r.to = dest
        ? String.fromCharCode(+dest[1])
        : r.detail.match(/^-> (\S+)/)?.[1];
      r.from =
        r.event === "rx"
          ? r.detail.match(/^rx from (\S+)/)?.[1]
          : c.engine === "host"
            ? r.detail.match(/got 'hi' from (\S+)/)?.[1]
            : undefined;
      if (["broadcast", "unicast", "rx"].includes(r.event)) {
        const bytes = r.detail.match(/\[([\da-fA-F, ]+)\]/)?.[1];
        if (bytes)
          r.frame = bytes
            .split(",")
            .map((b) =>
              parseInt(b, dest || r.detail.includes("bytes:") ? 10 : 16)
                .toString(16)
                .padStart(2, "0"),
            )
            .join("");
      }
    }
    if (id != null) {
      if (!groups.has(id)) groups.set(id, { id, events: [] });
      r.group = groups.get(id);
      if (r.frame) r.group.frame = r.frame;
      if (["request", "attempt", "descriptor", "admit"].includes(r.event))
        r.group.sender = r.node;
    }
    timed.push(r);
  }
  timed.sort((a, b) => a.ms - b.ms);
  timed.forEach((r, i) => {
    r.i = i;
    r.group?.events.push(r);
    if (r.event === "rx") r.from ??= r.group?.sender;
    r.kind =
      r.from || ["rx", "acked"].includes(r.event)
        ? "receive"
        : ["failed", "coap_ack_withheld", "duplicate_filtered"].includes(
              r.event,
            )
          ? "loss"
          : [
                "attempt",
                "request",
                "broadcast",
                "broadcast_done",
                "unicast",
                "descriptor",
              ].includes(r.event)
            ? "send"
            : "report";
    r.title =
      (r.from ? r.from + " → " : "") +
      r.node +
      (r.to ? " → " + r.to : "") +
      " · " +
      r.event.replaceAll("_", " ");
    r.info =
      c.engine === "radio"
        ? r.detail +
          " · " +
          c.size +
          " bytes · broadcast from " +
          (r.group.sender || "?")
        : c.engine === "c3"
          ? (r.group ? "Frame " + r.group.id + " · " : "") + r.detail
          : r.detail;
    if (r.frame && ["ns3", "placed", "host"].includes(c.engine)) {
      const decoded = describeFrame(c.protocol, r.frame);
      if (decoded) r.info = decoded + " · " + r.info;
    }
    const sum = r.detail.match(/^sum (-?\d+), weight (\d+)/);
    if (c.protocol === "push-sum" && sum && +sum[2])
      r.info += " · estimate " + Number((sum[1] / sum[2]).toFixed(5));
  });
  return timed;
}

function indexReplay(timed) {
  const p = playback;
  p.timed = timed;
  p.byRow = new Map();
  p.lanes = new Map(Object.keys(p.positions).map((id) => [id, []]));
  for (const r of timed) {
    p.byRow.set(r.row, r);
    if (!p.lanes.has(r.node)) p.lanes.set(r.node, []);
    const lane = p.lanes.get(r.node);
    r.local = lane.length;
    lane.push(r);
  }
  p.end = Math.max(1, timed.at(-1).ms, (p.config.seconds || 0) * 1000);
  p.selected = null;
}

function startReplay(c, records) {
  const timed = replayEvents(c, records);
  if (!timed.length) return;
  const positions = { ...c.positions };
  if (c.engine === "host") {
    const ids = [
      ...new Set(timed.flatMap((r) => [r.node, r.to, r.from]).filter(Boolean)),
    ].sort();
    ids.forEach((id, i) => {
      const angle = (Math.PI * 2 * i) / ids.length;
      positions[id] = [-18 * Math.cos(angle), -11 * Math.sin(angle)];
    });
  }
  playback = { positions, config: c, time: 0, index: -1 };
  indexReplay(timed);
  $("replay").hidden = false;
  $("replayGuide").textContent =
    (c.engine === "host"
      ? explanations[c.protocol] +
        " Nodes are arranged by ID. Orange shows sends only. Purple diamonds show node reports."
      : "Green paths show recorded deliveries. Select a message to follow its events across nodes.") +
    " Motion is illustrative. Times are simulated.";
  if (c.engine === "placed")
    $("replayGuide").textContent =
      explanations[c.protocol] +
      " Green paths show actual receptions. Purple diamonds mark timers and reports. Motion is illustrative.";
  if (c.engine === "ns3") {
    const attempts = timed.filter((r) => r.event === "attempt");
    const retries =
      attempts.length - new Set(attempts.map((r) => r.group)).size;
    const received = timed.filter((r) => r.event === "rx").length;
    $("replayGuide").textContent =
      explanations[c.protocol] +
      " " +
      attempts.length +
      " PHY attempts including " +
      retries +
      " retries · " +
      received +
      " MAC receptions. Click a message to follow its radio events. " +
      (attempts.length && !received
        ? "Check for overlapping sends and weak signals. "
        : "") +
      "Motion is illustrative.";
  }
  activeRange(true);
}

function activeRange(initial = false) {
  const { timed, end } = playback;
  const span = timed.at(-1).ms - timed[0].ms;
  if (initial)
    $("speed").value =
      span < 100
        ? "0.001"
        : span < 1000
          ? "0.01"
          : playback.config.engine === "radio"
            ? "0.1"
            : "1";
  const padding = Math.max(1, span * 0.03);
  const start = Math.max(0, timed[0].ms - padding);
  const stop = Math.min(end, timed.at(-1).ms + padding);
  const opening =
    timed.find((r) => r.ms === timed[0].ms && r.kind === "send") || timed[0];
  setRange(start, stop, initial ? opening : undefined);
}

function firstAfter(list, time) {
  let lo = 0,
    hi = list.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (list[mid].ms <= time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function inspect(r) {
  const p = playback;
  if (p.selected === r) return;
  p.selected = r;
  $("messageData").replaceChildren();
  $("related").replaceChildren();
  $("focusPacket").disabled = !r;
  $("packetTitle").textContent = r ? r.title : "No event yet";
  $("now").textContent = r
    ? stamp(r.ms) + " · Event " + (r.i + 1) + " of " + p.timed.length
    : "No event in this interval before the cursor.";
  if (!r) return;
  const data = $("messageData");
  el("div", r.info, data);
  const frame = r.group?.frame || r.frame;
  if (frame) {
    const bytes = frame.match(/../g);
    el("code", bytes.length + " bytes · " + bytes.join(" "), data);
    const words = bytes
      .map((b) => String.fromCharCode(parseInt(b, 16)))
      .join("")
      .match(/[ -~]{2,}/g);
    if (words) el("div", "Printable text · " + words.join(" · "), data);
  }
  const lane = p.lanes.get(r.node);
  const list =
    r.group?.events || lane.slice(Math.max(0, r.local - 3), r.local + 4);
  el(
    "b",
    r.group
      ? "Message history · " + r.group.id
      : "Nearby activity on " + r.node,
    $("related"),
  );
  for (const item of list) {
    const btn = button(
      "related",
      stamp(item.ms) +
        " · #" +
        (item.i + 1) +
        " " +
        item.title +
        (item.frame ? " · " + item.frame.length / 2 + " B" : "") +
        (item.event === "report" ? " · " + item.info : ""),
      () => jump(item),
    );
    btn.style.borderLeftColor = colors[item.kind];
    btn.setAttribute("aria-current", item === r);
    btn.title = item.info;
  }
  $("packet").scrollTop = 0;
}

function drawMessages() {
  const { time, timed, index, positions, start } = playback;
  const canvas = $("traceMap"),
    w = canvas.clientWidth,
    h = canvas.clientHeight;
  if (!w || !h) return;
  const points = Object.values(positions);
  const xs = points.map((a) => a[0]),
    ys = points.map((a) => a[1]);
  const left = Math.min(...xs),
    top = Math.min(...ys);
  const dx = Math.max(...xs) - left,
    dy = Math.max(...ys) - top;
  const width = Math.max(
    1,
    (dx * w) / Math.max(1, w - 120),
    (dy * w) / Math.max(1, h - 90),
  );
  const { ctx, project, segment } = surface(canvas, {
    x: left + (dx - width) / 2,
    y: top + (dy - (width * h) / w) / 2,
    width,
  });
  const active = new Map(),
    current = timed[index];
  const duration = 340 * Number($("speed").value);
  function circle(x, y, r, color, ring = false) {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.lineWidth = 2;
    ctx.strokeStyle = ctx.fillStyle = color;
    if (ring) ctx.stroke();
    else ctx.fill();
  }
  const recent = new Set();
  for (let i = index; i >= 0 && i > index - 160 && timed[i].ms >= start; i--) {
    const r = timed[i];
    if (time - r.ms > duration && r.ms !== current.ms) break;
    recent.add(r);
  }
  for (const r of current?.group?.events || []) {
    if (r.i <= index && r.ms >= start && r.event === "rx") recent.add(r);
  }
  playback.hits = [];
  for (const r of recent) {
    const a = positions[r.from || r.node],
      b = positions[r.to || r.node];
    if (!a || !b) continue;
    const progress = Math.min(1, (time - r.ms) / duration);
    const color = colors[r.kind];
    if (!active.has(r.node)) active.set(r.node, r);
    const [x, y] = project(a),
      [u, v] = project(b);
    if (a !== b) {
      segment(a, b, color, !r.from, 2);
      const t = animation ? 0.16 + 0.68 * progress : 0.55;
      const mx = x + (u - x) * t,
        my = y + (v - y) * t;
      ctx.save();
      ctx.translate(mx, my);
      ctx.rotate(Math.atan2(v - y, u - x));
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(9, 0);
      ctx.lineTo(-6, -6);
      ctx.lineTo(-6, 6);
      ctx.fill();
      ctx.restore();
      playback.hits.push({ x: mx, y: my, r });
    } else if (r.kind === "send") {
      circle(x, y, 22 + progress * 55, color, true);
    }
  }
  ctx.textAlign = "center";
  const dense = Object.keys(positions).length > 64;
  for (const [id, position] of Object.entries(positions)) {
    const [x, y] = project(position),
      r = active.get(id);
    const color = r ? colors[r.kind] : "#425965";
    circle(x, y, dense ? 10 : 16, color);
    if (r === current && r) circle(x, y, 20, color, true);
    ctx.fillStyle = "white";
    ctx.font = dense ? "bold 10px system-ui" : "bold 14px system-ui";
    ctx.fillText(id, x, y + (dense ? 3 : 5));
    if (dense && r && r !== current) {
      playback.hits.push({ x, y, r });
      continue;
    }
    if (r) {
      const tag = r.group
        ? r.group.id.replace("Request ", "#")
        : r.event + " #" + (r.i + 1);
      ctx.font = "bold 12px system-ui";
      const size = ctx.measureText(tag).width + 10;
      ctx.fillStyle = "white";
      ctx.fillRect(x - size / 2, y + 22, size, 19);
      ctx.fillStyle = color;
      ctx.fillText(tag, x, y + 36);
      playback.hits.push({ x, y, r });
    }
  }
}

function drawTimeline() {
  const p = playback,
    canvas = $("timeline");
  const height = 42 + p.lanes.size * 26;
  $("raster").style.height = height + "px";
  const w = canvas.clientWidth;
  const { ctx } = surface(canvas, { width: w });
  const span = p.stop - p.start,
    width = Math.max(1, w - 56);
  p.x = (t) => 40 + (width * (t - p.start)) / span;
  p.ms = (x) => p.start + span * clamp((x - 40) / width, 0, 1);
  ctx.font = "bold 13px system-ui";
  let y = 49;
  for (const node of p.lanes.keys()) {
    ctx.fillStyle = "#f0f6f5";
    ctx.fillRect(34, y - 11, width + 12, 22);
    ctx.fillStyle = "#254a49";
    ctx.fillText(node, 10, y + 5);
    y += 26;
  }
  ctx.font = "12px system-ui";
  const raw = span / Math.max(1, Math.floor(width / 115));
  const unit = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].find((n) => n * unit >= raw) * unit;
  const ticks = [p.start];
  for (let t = Math.ceil(p.start / step) * step; t < p.stop; t += step) {
    if (p.x(t) - p.x(p.start) > 106 && p.x(p.stop) - p.x(t) > 106)
      ticks.push(t);
  }
  ticks.push(p.stop);
  for (const t of ticks) {
    const x = p.x(t);
    ctx.fillStyle = "#bacdc9";
    ctx.fillRect(x, 30, 1, y - 42);
    ctx.fillStyle = "#1c4541";
    ctx.textAlign = t === p.start ? "left" : t === p.stop ? "right" : "center";
    ctx.fillText(stamp(t), x, 20);
  }
  y = 49;
  p.marks = [];
  for (const lane of p.lanes.values()) {
    const marks = [];
    for (const r of lane) {
      if (r.ms < p.start || r.ms > p.stop) continue;
      const x = p.x(r.ms);
      const cy = y + (r.kind === "report" ? 5 : -4);
      ctx.fillStyle = colors[r.kind];
      if (r.kind === "report") {
        ctx.save();
        ctx.translate(x, cy);
        ctx.rotate(Math.PI / 4);
        ctx.fillRect(-4, -4, 8, 8);
        ctx.restore();
      } else {
        const size = clamp((width / lane.length) * 0.45, 1, 5);
        ctx.fillRect(x - size / 2, cy - 5, size, 11);
      }
      marks.push({ x, y: cy, r });
    }
    p.marks.push(marks);
    y += 26;
  }
}

function showTime(time, index) {
  const p = playback;
  p.time = clamp(time, p.start, p.stop);
  index ??= firstAfter(p.timed, p.time) - 1;
  p.index = index < p.first ? p.first - 1 : index;
  $("seek").value = p.time;
  $("clock").textContent = p.time.toFixed(3) + " ms";
  $("playhead").style.left = p.x(p.time) + "px";
  $("previousEvent").disabled = p.index <= p.first;
  $("nextEvent").disabled = p.index >= p.last;
  inspect(p.index >= p.first ? p.timed[p.index] : undefined);
  drawMessages();
}

function setRange(start, stop, target) {
  const p = playback;
  pauseReplay();
  $("tip").hidden = true;
  if (!(start >= 0 && stop <= p.end && stop - start >= 0.000001)) {
    $("rangeNotice").textContent =
      "Choose increasing times between 0 and " + stamp(p.end);
    return;
  }
  p.start = start;
  p.stop = stop;
  p.first = firstAfter(p.timed, start);
  while (p.first && p.timed[p.first - 1].ms === start) p.first--;
  p.last = firstAfter(p.timed, stop) - 1;
  $("rangeNotice").textContent = p.last - p.first + 1 + " events";
  $("rangeStart").value = $("seek").min = start;
  $("rangeEnd").value = $("seek").max = stop;
  drawTimeline();
  showTime(target?.ms ?? start, target?.i);
}

function jump(r) {
  pauseReplay();
  $("tip").hidden = true;
  if (r.ms < playback.start || r.ms > playback.stop)
    setRange(0, playback.end, r);
  else showTime(r.ms, r.i);
}

function zoom(center, span, r) {
  const end = playback.end;
  span = clamp(span, 0.00001, end);
  const left = clamp(center - span / 2, 0, end - span);
  setRange(+left.toFixed(6), +(left + span).toFixed(6), r);
}

function playReplay() {
  const p = playback;
  if (p.time >= p.stop) showTime(p.start);
  $("play").textContent = "Pause";
  let last = performance.now();
  function tick(now) {
    let time = p.time + Math.max(0, now - last) * Number($("speed").value);
    last = now;
    if (time >= p.stop && $("loop").checked)
      time = p.start + ((time - p.start) % (p.stop - p.start));
    showTime(time);
    if (time < p.stop) animation = requestAnimationFrame(tick);
    else {
      pauseReplay();
      $("play").textContent = "Replay";
    }
  }
  animation = requestAnimationFrame(tick);
}

function nearby(e) {
  const map = e.target === $("traceMap");
  const list = map
    ? playback.hits
    : playback.marks[Math.floor((e.offsetY - 36) / 26)];
  const distance = (a) => Math.hypot(a.x - e.offsetX, a.y - e.offsetY);
  return (list || [])
    .filter((a) => distance(a) < (map ? 19 : 9))
    .sort((a, b) => distance(a) - distance(b))
    .map((a) => a.r);
}

function hover(e) {
  const tip = $("tip"),
    hits = nearby(e);
  tip.hidden = !hits.length;
  if (!hits.length) return;
  tip.textContent =
    hits
      .slice(0, 4)
      .map(
        (r) =>
          stamp(r.ms) +
          " · #" +
          (r.i + 1) +
          " " +
          r.title +
          "\n" +
          r.info.slice(0, 220),
      )
      .join("\n\n") +
    (hits.length > 4 ? "\n+" + (hits.length - 4) + " nearby events" : "");
  tip.style.left =
    Math.max(4, Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 6)) +
    "px";
  tip.style.top =
    (e.clientY + tip.offsetHeight + 18 < innerHeight
      ? e.clientY + 12
      : Math.max(4, e.clientY - tip.offsetHeight - 10)) + "px";
}

function setupReplay() {
  $("play").onclick = () => {
    if (!animation) return playReplay();
    pauseReplay();
    drawMessages();
  };
  $("seek").oninput = () => {
    pauseReplay();
    showTime($("seek").valueAsNumber);
  };
  for (const [id, delta] of [
    ["previousEvent", -1],
    ["nextEvent", 1],
  ]) {
    $(id).onclick = () => jump(playback.timed[playback.index + delta]);
  }
  $("applyRange").onclick = () =>
    setRange($("rangeStart").valueAsNumber, $("rangeEnd").valueAsNumber);
  $("activeRange").onclick = () => activeRange();
  $("fullRange").onclick = () => setRange(0, playback.end);
  $("zoomIn").onclick = () =>
    zoom(
      playback.time,
      (playback.stop - playback.start) / 2,
      playback.selected,
    );
  $("zoomOut").onclick = () =>
    zoom(
      playback.time,
      (playback.stop - playback.start) * 2,
      playback.selected,
    );
  $("focusPacket").onclick = () => {
    const r = playback.selected,
      list = r.group?.events || [r];
    const span = list.at(-1).ms - list[0].ms;
    zoom(
      list[0].ms + span / 2,
      Math.max(2, span * 1.5, Math.min(100, playback.end / 50)),
      r,
    );
  };
  const axis = $("timeline"),
    shade = $("selection");
  let origin;
  axis.onpointerdown = (e) => {
    if (e.button !== 0) return;
    pauseReplay();
    $("tip").hidden = true;
    origin = e.offsetX;
    axis.setPointerCapture(e.pointerId);
  };
  axis.onpointermove = (e) => {
    if (origin === undefined) return hover(e);
    shade.hidden = false;
    shade.style.left = Math.min(origin, e.offsetX) + "px";
    shade.style.width = Math.abs(origin - e.offsetX) + "px";
  };
  axis.onpointercancel = () => {
    origin = undefined;
    shade.hidden = true;
  };
  axis.onpointerup = (e) => {
    if (origin === undefined) return;
    const x = origin,
      to = e.offsetX;
    axis.onpointercancel();
    if (Math.abs(x - to) > 5) {
      const ms = (v) => +playback.ms(v).toFixed(6);
      // Include marks under the edges even when the pointer rounds to a whole pixel.
      setRange(ms(Math.min(x, to) - 0.5), ms(Math.max(x, to) + 0.5));
    } else {
      const [r] = nearby(e);
      if (r) jump(r);
      else showTime(playback.ms(to));
    }
  };
  $("traceMap").onpointermove = hover;
  $("traceMap").onclick = (e) => {
    const [r] = nearby(e);
    if (r) jump(r);
  };
  axis.onpointerleave = $("traceMap").onpointerleave = () =>
    ($("tip").hidden = true);
  const observer = new ResizeObserver(() => {
    if (playback && !$("replay").hidden && !$("results").hidden) {
      drawTimeline();
      showTime(playback.time, playback.index);
    }
  });
  observer.observe($("stage"));
  observer.observe($("raster"));
}
