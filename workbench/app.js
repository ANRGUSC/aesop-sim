// SPDX-License-Identifier: BSD-3-Clause
const $ = (id) => document.getElementById(id);
const maxNodes = 256;
const maxSeed = 4294944442;
let resultScenario;
let nodeFilter = "",
  catalog,
  config,
  selected = "A",
  rows = [],
  page = 0;
const label = (s) =>
  s.replaceAll("-", " ").replace(/^./, (c) => c.toUpperCase());
function el(tag, text, parent) {
  const item = document.createElement(tag);
  item.textContent = text;
  parent.append(item);
  return item;
}
const engineNames = {
  ns3: "Rust + ns-3 Wi-Fi",
  placed: "Rust · simplified links",
  host: "Rust · fixed demo",
  c3: "C3 firmware + ns-3",
  radio: "ns-3 · broadcast",
};
function options(select, values, value) {
  select.replaceChildren();
  for (const v of values) select.add(new Option(engineNames[v] || label(v), v));
  select.value = value;
}
async function api(path, data) {
  const response = await fetch(
    "/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        },
  );
  const result = await response.json();
  if (!response.ok) throw Error(result.error);
  return result;
}
window.onunhandledrejection = (e) =>
  ($("notice").textContent = e.reason.message);
function validateFields() {
  const invalid = $("editor").querySelector("input:invalid");
  const [reliable, cutoff] = $("inspector").querySelectorAll(
    "input[data-distance]",
  );
  if (
    config?.engine === "placed" &&
    cutoff &&
    cutoff.valueAsNumber <= reliable.valueAsNumber
  ) {
    $("run").disabled = true;
    $("notice").textContent = "Cutoff must exceed the reliable distance.";
    return;
  }
  $("run").disabled = !!invalid || !!unavailable;
  $("notice").textContent =
    unavailable ||
    (invalid ? "Check " + invalid.parentElement.textContent : "");
}
let unavailable = "";
function field(parent, title, target, key, type = "number", after = () => {}) {
  const input = el("input", "", el("label", title, $(parent)));
  input.type = type;
  input.step = "any";
  input.value = target[key];
  if (type === "number") {
    input.required = true;
    const limits = {
      seconds: [1, 120],
      period_ms: [5, 60000],
      delay_ms: [1, 60000],
      size: [4, 250],
      count: [2, maxNodes],
      seed: [1, maxSeed],
      startup_seed: [1, maxSeed],
      startup_ms: [0, 999],
      reliable_m: [0, 30000],
      cutoff_m: [0, 30000],
    };
    if (key === "reliable_m" || key === "cutoff_m")
      input.dataset.distance = key;
    if (parent === "coords") {
      input.min = -10000;
      input.max = 10000;
    }
    if (limits[key]) {
      [input.min, input.max] = limits[key];
      if (!key.endsWith("_m")) input.step = "1";
    }
    input.oninput = validateFields;
  }
  input.onchange = () => {
    if (!input.checkValidity()) return;
    target[key] = type === "number" ? input.valueAsNumber : input.value;
    after();
  };
  return input;
}
function button(parent, title, fn) {
  const b = el("button", title, $(parent));
  b.onclick = fn;
  return b;
}
function note(parent, text) {
  el("p", text, $(parent)).className = "hint";
}
function draft() {
  resetRunControls();
  pauseReplay();
  $("editor").hidden = false;
  $("results").hidden = $("design").hidden = true;
  $("run").hidden = false;
  $("heading").textContent = config
    ? protocolNames[config.protocol] || label(config.protocol)
    : "New experiment";
  validateFields();
}
const drafts = new Map();
const editable = (engine) => engine === "ns3" || engine === "placed";
let preferredModel;
async function preset(engine, protocol) {
  if (config) drafts.set(config.engine + "/" + config.protocol, config);
  const next =
    drafts.get(engine + "/" + protocol) ||
    (await api("sample", { engine, protocol }));
  if (editable(engine)) {
    preferredModel = engine;
    if (editable(config?.engine) && protocol === config.protocol) {
      // Compare models on the same experiment. Keep RF and simplified
      // distance settings in their respective drafts.
      for (const key of ["positions", "inputs", "seconds", "seed"])
        if (key in config) next[key] = structuredClone(config[key]);
    }
  }
  config = next;
  render();
}
$("find").oninput = listProtocols;
function listProtocols() {
  $("protocols").replaceChildren();
  const query = $("find").value.trim().toLowerCase();
  $("total").textContent = catalog.host.length + " Rust + radio";
  for (const p of ["broadcast", ...catalog.host]) {
    const title = protocolNames[p] || label(p);
    if (!(title + " " + p).toLowerCase().includes(query)) continue;
    const choice = button("protocols", title, () => {
      if (p === config.protocol) return;
      const engine =
        p === "broadcast"
          ? "radio"
          : preferredModel ||
            (catalog.ns3_ready
              ? "ns3"
              : catalog.placed_ready
                ? "placed"
                : catalog.firmware?.includes(p)
                  ? "c3"
                  : catalog.host_ready
                    ? "host"
                    : "placed");
      preset(engine, p);
    });
    choice.setAttribute("aria-pressed", p === config.protocol);
  }
  if (!$("protocols").children.length)
    note("protocols", "No matching protocols");
}
$("engine").onchange = () => preset($("engine").value, config.protocol);
const rfLabels = {
  tx_power_dBm: "Transmit power · dBm",
  path_loss_exponent: "Path loss exponent",
  reference_loss_db: "Reference loss · dB",
  shadow_fading_sigma: "Static shadow σ · dB",
  temporal_sigma_db: "Temporal σ · dB",
  correlation_time_ms: "Correlation time · ms",
  update_ms: "Update interval · ms",
  preamble_min_dbm: "Preamble gate · dBm",
};
function render() {
  draft();
  const { engine, protocol } = config;
  const radio = engine === "radio",
    host = engine === "host";
  const placed = engine === "placed";
  selected = Object.keys(config.positions || {})[0];
  listProtocols();
  $("guide").textContent = explanations[protocol];
  $("mapTools").hidden = $("legend").hidden = host;
  view = defaultView(config.positions);
  options(
    $("engine"),
    radio
      ? ["radio"]
      : catalog.c3.includes(protocol)
        ? ["ns3", "placed", "c3", "host"]
        : ["ns3", "placed", "host"],
    engine,
  );
  unavailable = "";
  if (engine === "ns3" && !catalog.ns3_ready)
    unavailable =
      "Build radio-poc/radio and rebuild the Rust adapter with build_host.py, or select Rust · simplified links.";
  if (placed && !catalog.placed_ready)
    unavailable =
      "Run python3 build_host.py with your Rust checkout to enable editable links.";
  if (host && !catalog.host_ready)
    unavailable = "Build espnow-sim and set AESOP_HOST to run the fixed demo.";
  if (radio && catalog.radio_ready === false)
    unavailable = "Build radio-poc/radio to run ns-3.";
  if (engine === "c3" && !catalog.firmware?.includes(protocol))
    unavailable =
      "C3 firmware unavailable. Choose Rust execution or install the image and loader.";
  for (const id of ["fields", "generator", "inspector", "coords", "map"])
    $(id).replaceChildren();
  validateFields();
  $("layout").hidden = host;
  $("mapHint").hidden = host;
  $("add").hidden = !radio;
  $("scene").textContent = host ? "Rust host demo" : "Node placement";
  $("map").className = host ? "empty" : "";
  if (host) {
    el("h2", protocolNames[protocol] || label(protocol), $("map"));
    note(
      "map",
      "This historical preset uses a fixed topology. Choose Rust · simplified links to move nodes.",
    );
    note(
      "inspector",
      "Step through individual events or drag the time slider. Use editable links for a distance-based channel.",
    );
    return;
  }
  field("fields", "Duration · s", config, "seconds");
  field("fields", placed ? "Link seed" : "Radio seed", config, "seed");
  if (engine === "ns3") {
    field("fields", "Startup window · ms (0 = synchronized)", config, "startup_ms");
    field("fields", "Startup seed", config, "startup_seed");
    note(
      "fields",
      "All nodes share one Wi-Fi channel. The radio handles contention, interference and unicast retries. Switch to simplified links to compare the same layout.",
    );
  } else if (placed) {
    field("fields", "Link delay · ms", config, "delay_ms");
    note(
      "fields",
      "The demo fixes node roles and application timers. Move the nodes to change connectivity.",
    );
  } else if (radio) {
    field("fields", "Period · ms", config, "period_ms");
    field("fields", "Payload · bytes", config, "size");
    field(
      "fields",
      "Senders · comma separated",
      config,
      "senders",
      "text",
      () =>
        (config.senders = config.senders
          .toUpperCase()
          .split(",")
          .map((s) => s.trim())),
    ).id = "senders";
  } else {
    note(
      "fields",
      {
        hello: "A sends a greeting every two seconds. B listens.",
        flooding: "A publishes v1. B and C forward a newer version once.",
        "coap-confirmable": "A sends a confirmable request to B.",
      }[protocol],
    );
    if (config.fault) {
      const f = el("select", "", el("label", "ACK fault", $("fields")));
      for (const [v, t] of [
        ["good", "None"],
        ["first", "First MAC ACK loss"],
        ["application", "Withhold first app ACK"],
      ])
        f.add(new Option(t, v));
      f.value = config.fault;
      f.onchange = () => (config.fault = f.value);
    }
  }
  const layout = { count: Object.keys(config.positions).length, seed: 41 };
  field(
    "generator",
    radio ? `Nodes · 2–${maxNodes}` : "Required nodes",
    layout,
    "count",
  ).disabled = !radio;
  field("generator", "Placement seed", layout, "seed");
  button("generator", "Grid", () => arrange(layout, false));
  button("generator", "Random", () => arrange(layout, true));
  if (config.inputs) {
    const [title, min, max] = {
      "two-phase-commit": ["Vote to commit · 0 or 1", 0, 1],
      consensus: ["Initial vote · 0 or 1", 0, 1],
      "leader-election": ["Priority · 1–100", 1, 100],
      "push-sum": ["Initial value", 0, 1000000],
    }[protocol];
    el("h2", title, $("inspector"));
    for (const node of Object.keys(config.inputs)) {
      const f = field("inspector", "Node " + node, config.inputs, node);
      f.min = min;
      f.max = max;
      f.step = 1;
    }
  }
  if (placed) {
    el("h2", "Distance-based links", $("inspector"));
    note(
      "inspector",
      "Delivery decreases linearly from 100% at the reliable distance to zero at the cutoff. Each packet is sampled independently. This model omits contention and interference.",
    );
    field(
      "inspector",
      "Reliable through · m",
      config,
      "reliable_m",
      "number",
      refreshLinks,
    );
    field(
      "inspector",
      "Cutoff · m",
      config,
      "cutoff_m",
      "number",
      refreshLinks,
    );
    el("div", "", $("inspector")).id = "neighbors";
    draw();
    return;
  }
  el("h2", "Indoor office", $("inspector"));
  note(
    "inspector",
    "Channel 1 · 1 Mbps DSSS. Office fit covers 4–30 m. Temporal settings are provisional.",
  );
  button("inspector", "Weak-link example", () => {
    config.rf = {
      ...radioDefaults,
      tx_power_dBm: 0,
      reference_loss_db: 65,
      shadow_fading_sigma: 0,
    };
    render();
  });
  button("inspector", "Reset RF", () => {
    config.rf = { ...radioDefaults };
    render();
  });
  if (config.rf.reference_loss_db === 65)
    note(
      "inspector",
      "The example adds artificial attenuation so you can see the transition over a few metres.",
    );
  for (const [key, title] of Object.entries(rfLabels))
    field("inspector", title, config.rf, key, "number", refreshLinks);
  draw();
}
function nodeLabel(i) {
  const prefix = i >= 26 ? String.fromCharCode(64 + Math.floor(i / 26)) : "";
  return prefix + String.fromCharCode(65 + (i % 26));
}
function arrange({ count, seed }, random) {
  if (
    !Number.isInteger(count) ||
    count < 2 ||
    count > maxNodes ||
    !Number.isInteger(seed)
  )
    return void ($("notice").textContent =
      `Use 2–${maxNodes} nodes and an integer placement seed`);
  function sample() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const cols = Math.min(count, Math.ceil(Math.sqrt(count * 1.5))),
    height = Math.ceil(count / cols);
  const spacing = Math.min(4, Math.sqrt(42 * 22 / count) * 0.7);
  const positions = {};
  for (let i = 0; i < count; i++) {
    let x, y;
    for (let trial = 0; trial < 500; trial++) {
      x = random ? 4 + 42 * sample() : (50 * ((i % cols) + 0.5)) / cols;
      y = random
        ? 4 + 22 * sample()
        : (30 * (Math.floor(i / cols) + 0.5)) / height;
      if (
        !random || Object.values(positions).every(([a, b]) => Math.hypot(a - x, b - y) > spacing)
      )
        break;
    }
    const node =
      config.engine === "radio"
        ? nodeLabel(i)
        : Object.keys(config.positions)[i];
    positions[node] = [+x.toFixed(2), +y.toFixed(2)];
  }
  config.positions = positions;
  if (config.engine === "radio") {
    config.senders = config.senders.filter((id) => Object.hasOwn(positions, id));
    if (!config.senders.length) config.senders = ["A"];
    $("senders").value = config.senders.join(",");
  }
  view = defaultView(positions);
  selected = Object.keys(positions)[0];
  draw();
}
function point(event) {
  const r = $("map").getBoundingClientRect();
  const metres = (v) =>
    Math.round(Math.max(-10000, Math.min(10000, v)) * 10) / 10;
  return [
    metres(view.x + ((event.clientX - r.left) / r.width) * view.width),
    metres(view.y + ((event.clientY - r.top) / r.height) * view.width * 0.6),
  ];
}
function locate(b, [x, y]) {
  b.style.left = (100 * (x - view.x)) / view.width + "%";
  b.style.top = (100 * (y - view.y)) / (view.width * 0.6) + "%";
}
function draw(keepFields = false) {
  const map = $("map");
  map.replaceChildren();
  el("canvas", "", map).id = "overlay";
  refreshLinks();
  if (!keepFields) $("coords").replaceChildren();
  const nodes = Object.keys(config.positions);
  $("add").disabled = nodes.length >= maxNodes;
  $("generator").querySelector("input").value = nodes.length;
  for (const id of nodes) {
    const b = button("map", "", () => {
      selected = id;
      draw();
    });
    b.className = "board" + (id === selected ? " selected" : "");
    b.classList.toggle("compact", view.width > 100 || nodes.length > 64);
    b.ariaLabel = "Node " + id;
    b.hidden = outside(config.positions[id]);
    el("span", id, b);
    locate(b, config.positions[id]);
    b.onpointerdown = (e) => {
      b.setPointerCapture(e.pointerId);
      b.onpointermove = (ev) => {
        config.positions[id] = point(ev);
        locate(b, config.positions[id]);
        refreshLinks();
      };
      b.onlostpointercapture = () => {
        b.onpointermove = null;
        selected = id;
        draw();
      };
    };
  }
  if (keepFields) return;
  const sel = el("select", "", el("label", "Node", $("coords")));
  options(sel, nodes, selected);
  sel.onchange = () => {
    selected = sel.value;
    const [x, y] = config.positions[selected];
    if (outside([x, y]) || view.width > 100)
      view = { x: x - 25, y: y - 15, width: 50 };
    draw();
  };
  for (let i = 0; i < 2; i++)
    field(
      "coords",
      i ? "Y · m" : "X · m",
      config.positions[selected],
      i,
      "number",
      () => {
        if (outside(config.positions[selected]))
          view = defaultView(config.positions);
        draw(true);
      },
    );
  if (nodes.some((k) => outside(config.positions[k])))
    button("coords", "Show all nodes", () => {
      view = defaultView(config.positions);
      draw();
    });
}
function add(xy) {
  if (config.engine !== "radio") return;
  const count = Object.keys(config.positions).length;
  if (count >= maxNodes) return;
  selected = nodeLabel(count);
  config.positions[selected] = xy;
  draw();
}
$("add").onclick = () => {
  // Search a finer grid once the original 35 candidate sites get crowded.
  const dense = Object.keys(config.positions).length >= 26;
  const cols = dense ? 32 : 7, rows = dense ? 20 : 5;
  for (let i = 0; i < cols * rows; i++) {
    const j = (17 + i * 11) % (cols * rows);
    const x = +(view.x + (view.width * ((j % cols) + 0.5)) / cols).toFixed(2);
    const y = +(
      view.y +
      (view.width * 0.6 * (Math.floor(j / cols) + 0.5)) / rows
    ).toFixed(2);
    if (
      Math.max(Math.abs(x), Math.abs(y)) <= 10000 &&
      Object.values(config.positions).every(
        ([a, b]) => Math.hypot(x - a, y - b) > view.width * (dense ? 0.014 : 0.065),
      )
    )
      return add([x, y]);
  }
  $("notice").textContent =
    "Drag the add button to a free position within ±10,000 m.";
};
$("add").ondragstart = (e) => e.dataTransfer.setData("text/plain", "C3");
$("map").ondragover = (e) => e.preventDefault();
$("map").ondrop = (e) => {
  e.preventDefault();
  if (e.dataTransfer.getData("text/plain") === "C3") add(point(e));
};
$("save").onclick = async () => {
  const scenario = resultScenario ?? config;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([await api("yaml", scenario)]));
  a.download = scenario.protocol + ".yaml";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$("load").onclick = () => $("file").click();
$("file").onchange = async () => {
  config = await api("load", await $("file").files[0].text());
  $("file").value = "";
  render();
};
$("design").onclick = draft;
function resetRunControls() {
  resultScenario = undefined;
  for (const id of ["runSeed", "previousRun", "rerun", "seedHint"])
    $(id).hidden = true;
}

function hasRandomLinks(c) {
  // Match the per-mille quantization in aesop.py's placed link model.
  const points = Object.values(c.positions);
  return points.some(([x, y], i) =>
    points.slice(i + 1).some(([u, v]) => {
      const ratio =
        (Math.hypot(x - u, y - v) - c.reliable_m) / (c.cutoff_m - c.reliable_m);
      return ratio > 0.0005 && ratio < 0.9995;
    }),
  );
}

function showRunControls(c, id, previous) {
  resultScenario = c;
  const seeded = c.seed !== undefined;
  const ready =
    c.engine === "c3"
      ? catalog.firmware.includes(c.protocol)
      : catalog[c.engine + "_ready"];
  $("runSeed").hidden = false;
  $("runSeed").textContent = seeded ? "Seed " + c.seed : "Fixed demo";
  $("previousRun").hidden = !previous;
  $("previousRun").onclick = () => show(previous);
  $("rerun").hidden = !ready;
  $("rerun").textContent = seeded
    ? "Re-run experiment · new seed"
    : "Re-run experiment";
  $("rerun").onclick = () => {
    // Use the saved scenario even if a different draft is open underneath.
    const next = { ...c };
    if (seeded) {
      const candidate = 1 + Math.floor(Math.random() * (maxSeed - 1));
      next.seed = candidate < c.seed ? candidate : candidate + 1;
    }
    runExperiment(next, id);
  };
  let hint = "";
  if (!ready) hint = "Install this engine locally to re-run this result.";
  else if (!seeded)
    hint =
      "The fixed demo repeats the same setup. Choose Rust · simplified links for seeded packet loss.";
  else if (c.engine === "placed" && !hasRandomLinks(c))
    hint =
      "All links have 0% or 100% delivery. For different outcomes, edit a copy and place a communicating pair between " +
      c.reliable_m +
      " and " +
      c.cutoff_m +
      " m apart.";
  $("seedHint").textContent = hint;
  $("seedHint").hidden = !hint;
}

function resultMode(title) {
  resetRunControls();
  playback = null;
  pauseReplay();
  $("replay").hidden = true;
  $("heading").textContent = title;
  $("results").classList.remove("history");
  window.scrollTo(0, 0);
  $("editor").hidden = $("run").hidden = true;
  $("results").hidden = $("design").hidden = false;
  for (const id of ["exports", "summary", "chart", "log"])
    $(id).replaceChildren();
  $("chartTitle").textContent = "";
  rows = [];
  nodeFilter = "";
  $("search").value = "";
  page = 0;
}
let lastFilter;
function events() {
  $("clear").hidden = !nodeFilter;
  $("clear").textContent = "Show all nodes · " + nodeFilter;
  const query = $("search").value.toLowerCase();
  if (lastFilter?.rows !== rows || lastFilter.node !== nodeFilter || lastFilter.query !== query) {
    const candidates = nodeFilter ? rows.filter(r => r.node === nodeFilter) : rows;
    const matches = query ? candidates.filter(r =>
      [r.node, r.event, r.detail].join(" ").toLowerCase().includes(query)
    ) : candidates;
    lastFilter = { rows, node: nodeFilter, query, matches };
  }
  const filtered = lastFilter.matches;
  $("log").replaceChildren();
  $("prev").disabled = page === 0;
  $("next").disabled = (page + 1) * 60 >= filtered.length;
  note(
    "log",
    filtered.length +
      " records · page " +
      (page + 1) +
      " · time in ms, UART uses its own clock",
  );
  for (const r of filtered.slice(page * 60, page * 60 + 60)) {
    const event = playback?.byRow.get(r);
    const line = el(event ? "button" : "div", "", $("log"));
    if (event) {
      line.title = "Inspect in replay";
      line.onclick = () => {
        jump(event);
        $("replay").scrollIntoView();
      };
    }
    for (const value of [
      r.ms === null ? "—" : r.ms.toFixed(3),
      r.node,
      r.event,
      r.detail,
    ])
      el("span", value, line);
  }
}
$("clear").onclick = () => {
  nodeFilter = "";
  page = 0;
  events();
};
$("search").oninput = () => {
  page = 0;
  events();
};
$("prev").onclick = () => {
  page--;
  events();
};
$("next").onclick = () => {
  page++;
  events();
};
async function show(id, previous) {
  const status = await api(id + "/status");
  if (status.status !== "done") throw Error(status.error || "Still running");
  const [metrics, scenario, raw] = await Promise.all([
    api(id + "/metrics.json"),
    fetch("/" + id + "/scenario.yaml").then((r) => r.text()),
    fetch("/" + id + "/events.jsonl").then((r) => r.text()),
  ]);
  const c = await api("load", scenario);
  resultMode(
    (protocolNames[c.protocol] || label(c.protocol)) +
      " · " +
      engineNames[c.engine],
  );
  showRunControls(c, id, previous);
  for (const file of [
    "bundle.zip",
    "scenario.yaml",
    "events.csv",
    "events.jsonl",
    "metrics.json",
  ]) {
    const a = el("a", "↓ " + file, $("exports"));
    a.href = "/" + id + "/" + file;
    a.download = id.slice(0, 8) + "-" + file;
  }
  button("exports", "Edit a copy", () => {
    config = c;
    render();
  });
  rows = raw.trim()
    ? raw
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line))
    : [];
  for (const [k, v] of Object.entries({
    ...metrics.counts,
    "Wall seconds": metrics.wall_s,
  })) {
    const item = el("div", k, $("summary"));
    el("strong", v, item);
  }
  if (!rows.length) {
    $("chartTitle").textContent = "Run completed with no recorded events";
    events();
    return;
  }
  startReplay(c, rows);
  // Older archives have no versioned chart. Count all events explicitly.
  const counts = metrics.chart?.values ?? {};
  if (!metrics.chart) {
    for (const r of rows) counts[r.node] = (counts[r.node] || 0) + 1;
  }
  $("chartTitle").textContent =
    (metrics.chart?.title ?? "Legacy trace events") + " by node";
  for (const [node, value] of Object.entries(counts)) {
    const bar = button("chart", node, () => {
      nodeFilter = node;
      page = 0;
      events();
    });
    const track = el("div", "", bar);
    track.className = "track";
    el("i", "", track).style.width =
      (100 * value) / Math.max(1, ...Object.values(counts)) + "%";
    el("span", value, bar);
  }
  events();
}
$("run").onclick = () => runExperiment(config);
async function runExperiment(running, previous) {
  let previewing = false;
  pauseReplay();
  $("rerun").disabled = $("previousRun").disabled = $("design").disabled = true;
  $("exports").inert = true;
  $("run").disabled = true;
  $("editor").inert = true;
  $("load").disabled = $("history").disabled = true;
  try {
    const id = await api("run", running);
    const start = performance.now();
    while (true) {
      const status = await api(id + "/status");
      if (status.status !== "running") break;
      if (running.engine === "c3" && !previous) {
        const preview = await api(id + "/preview");
        if (preview.length && !previewing) {
          previewing = true;
          resultMode("Running " + label(running.protocol));
          $("design").hidden = true;
          $("results").classList.add("live");
          startReplay(running, preview);
          setRange(0, playback.end);
          playReplay();
        }
        if (previewing && preview.length > playback.timed.length) {
          const old = playback;
          const playing = !!animation,
            time = old.time;
          const full = old.stop === old.end;
          indexReplay(replayEvents(running, preview));
          setRange(old.start, full ? old.end : old.stop);
          showTime(time);
          if (playing) playReplay();
        }
      }
      $("notice").textContent =
        "Running " +
        id.slice(0, 8) +
        " · " +
        Math.floor((performance.now() - start) / 1000) +
        " s elapsed";
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    $("notice").textContent = "";
    await show(id, previous);
  } catch (error) {
    if (previewing) draft();
    $("notice").textContent = error.message;
  } finally {
    $("rerun").disabled =
      $("previousRun").disabled =
      $("design").disabled =
        false;
    $("exports").inert = false;
    $("editor").inert = false;
    $("results").classList.remove("live");
    $("load").disabled = $("history").disabled = false;
    if ($("notice").textContent.startsWith("Running "))
      $("notice").textContent = "";
    $("run").disabled =
      !!unavailable || !!$("editor").querySelector("input:invalid");
  }
}
$("history").onclick = async () => {
  resultMode("Run history");
  $("results").classList.add("history");
  const ids = await api("history");
  if (!ids.length) note("exports", "No saved runs yet.");
  for (const id of ids) {
    const text = await fetch("/" + id + "/scenario.yaml").then((r) => r.text());
    const c = await api("load", text).catch(() => null);
    if (!$("results").classList.contains("history")) return;
    const name = c
      ? (protocolNames[c.protocol] || label(c.protocol)) +
        " · " +
        engineNames[c.engine] +
        (c.positions
          ? " · " +
            Object.keys(c.positions).length +
            " nodes · " +
            c.seconds +
            " s · seed " +
            c.seed
          : "")
      : "Unavailable";
    button("exports", name + " · " + id.slice(0, 8), () => show(id));
  }
};
let radioDefaults;
async function init() {
  setupMap();
  setupReplay();
  catalog = await api("catalog");
  await preset("radio", "broadcast");
  radioDefaults = { ...config.rf };
}
init();
