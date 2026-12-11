// SPDX-License-Identifier: BSD-3-Clause
const $ = (id) => document.getElementById(id);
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
function options(select, values, value) {
  select.replaceChildren();
  for (const v of values)
    select.add(
      new Option(
        {
          c3: "C3 firmware + ns-3",
          host: "Rust host demo",
          radio: "ns-3 · broadcast",
        }[v] || label(v),
        v,
      ),
    );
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
function field(parent, title, target, key, type = "number", after = () => {}) {
  const input = el("input", "", el("label", title, $(parent)));
  input.type = type;
  input.step = "any";
  input.value = target[key];
  input.onchange = () => {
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
  $("editor").hidden = false;
  $("results").hidden = $("design").hidden = true;
  $("run").hidden = false;
  $("heading").textContent = "New experiment";
  $("notice").textContent = "";
}
async function preset(engine, protocol) {
  config = await api("sample", { engine, protocol });
  render();
}
$("source").onchange = () =>
  $("source").selectedIndex
    ? preset("c3", "hello")
    : preset("radio", "broadcast");
$("protocol").onchange = () => {
  const p = $("protocol").value;
  preset(catalog.c3.includes(p) ? "c3" : "host", p);
};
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
  selected = "A";
  $("source").selectedIndex = radio ? 0 : 1;
  options($("protocol"), radio ? catalog.radio : catalog.host, protocol);
  options(
    $("engine"),
    radio
      ? ["radio"]
      : catalog.c3.includes(protocol)
        ? ["c3", "host"]
        : ["host"],
    engine,
  );
  for (const id of ["fields", "generator", "inspector", "coords", "map"])
    $(id).replaceChildren();
  $("layout").hidden = host;
  $("add").hidden = !radio;
  $("scene").textContent = host ? "Rust host demo" : "Node placement";
  $("map").className = host ? "empty" : "";
  if (host) {
    el("h2", label(protocol), $("map"));
    note(
      "map",
      "Run the repository’s built-in deterministic scenario. Topology, protocol settings and timing are fixed in this demo.",
    );
    note(
      "inspector",
      "The host trace records protocol actions and reports. Select Radio traffic for editable RF experiments.",
    );
    return;
  }
  field("fields", "Duration · s", config, "seconds");
  field("fields", "Radio seed", config, "seed");
  if (radio) {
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
    );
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
  field("generator", "Nodes · 2–26", layout, "count").disabled = !radio;
  field("generator", "Placement seed", layout, "seed");
  button("generator", "Grid", () => arrange(layout, false));
  button("generator", "Random", () => arrange(layout, true));
  el("h2", "Indoor office", $("inspector"));
  note(
    "inspector",
    "Channel 1 · 1 Mbps DSSS. Office fit covers 4–30 m. Temporal settings are provisional.",
  );
  for (const [key, title] of Object.entries(rfLabels))
    field("inspector", title, config.rf, key);
  draw();
}
function arrange({ count, seed }, random) {
  if (
    !Number.isInteger(count) ||
    count < 2 ||
    count > 26 ||
    !Number.isInteger(seed)
  )
    throw Error("Use 2–26 nodes and an integer placement seed");
  function sample() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const cols = Math.min(count, Math.ceil(Math.sqrt(count * 1.5))),
    height = Math.ceil(count / cols);
  const positions = {};
  for (let i = 0; i < count; i++) {
    let x, y;
    for (let trial = 0; trial < 500; trial++) {
      x = random ? 4 + 42 * sample() : (50 * ((i % cols) + 0.5)) / cols;
      y = random
        ? 4 + 22 * sample()
        : (30 * (Math.floor(i / cols) + 0.5)) / height;
      if (
        Object.values(positions).every(([a, b]) => Math.hypot(a - x, b - y) > 4)
      )
        break;
    }
    positions[String.fromCharCode(65 + i)] = [+x.toFixed(2), +y.toFixed(2)];
  }
  config.positions = positions;
  selected = "A";
  draw();
}
function point(event) {
  const r = $("map").getBoundingClientRect();
  return [
    Math.round(
      Math.max(0, Math.min(1, (event.clientX - r.left) / r.width)) * 500,
    ) / 10,
    Math.round(
      Math.max(0, Math.min(1, (event.clientY - r.top) / r.height)) * 300,
    ) / 10,
  ];
}
function locate(b, [x, y]) {
  b.style.left = (100 * x) / 50 + "%";
  b.style.top = (100 * y) / 30 + "%";
}
function draw() {
  const map = $("map");
  map.replaceChildren();
  $("coords").replaceChildren();
  const nodes = Object.keys(config.positions);
  $("generator").querySelector("input").value = nodes.length;
  for (const id of nodes) {
    const b = button("map", "", () => {
      selected = id;
      draw();
    });
    b.className = "board" + (id === selected ? " selected" : "");
    b.ariaLabel = "Node " + id;
    el("span", id, b);
    locate(b, config.positions[id]);
    b.onpointerdown = (e) => {
      b.setPointerCapture(e.pointerId);
      b.onpointermove = (ev) => {
        config.positions[id] = point(ev);
        locate(b, config.positions[id]);
      };
      b.onlostpointercapture = () => {
        b.onpointermove = null;
        selected = id;
        draw();
      };
    };
  }
  const sel = el("select", "", el("label", "Node", $("coords")));
  options(sel, nodes, selected);
  sel.onchange = () => {
    selected = sel.value;
    draw();
  };
  for (let i = 0; i < 2; i++)
    field(
      "coords",
      i ? "Y · m" : "X · m",
      config.positions[selected],
      i,
      "number",
      draw,
    );
  if (
    nodes.some(
      (k) => config.positions[k][0] > 50 || config.positions[k][1] > 30,
    )
  )
    note("coords", "Outside canvas. Edit coordinates in the node selector.");
}
function add(xy) {
  if (config.engine !== "radio") return;
  const count = Object.keys(config.positions).length;
  if (count === 26) return;
  selected = String.fromCharCode(65 + count);
  config.positions[selected] = xy;
  draw();
}
$("add").onclick = () => add([25, 15]);
$("add").ondragstart = (e) => e.dataTransfer.setData("text/plain", "C3");
$("map").ondragover = (e) => e.preventDefault();
$("map").ondrop = (e) => {
  e.preventDefault();
  if (e.dataTransfer.getData("text/plain") === "C3") add(point(e));
};
$("save").onclick = async () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([await api("yaml", config)]));
  a.download = config.protocol + ".yaml";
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
function resultMode(title) {
  $("heading").textContent = title;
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
function events() {
  $("clear").hidden = !nodeFilter;
  $("clear").textContent = "Show all nodes · " + nodeFilter;
  const query = $("search").value.toLowerCase();
  const filtered = rows.filter(
    (r) =>
      (!nodeFilter || r.node === nodeFilter) &&
      [r.node, r.event, r.detail].join(" ").toLowerCase().includes(query),
  );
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
    const line = el("div", "", $("log"));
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
async function show(id) {
  const status = await api(id + "/status");
  if (status.status !== "done") throw Error(status.error || "Still running");
  const [metrics, scenario, raw] = await Promise.all([
    api(id + "/metrics.json"),
    fetch("/" + id + "/scenario.yaml").then((r) => r.text()),
    fetch("/" + id + "/events.jsonl").then((r) => r.text()),
  ]);
  const c = await api("load", scenario);
  resultMode(label(c.protocol) + " · " + c.engine);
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
  rows = raw.trim() ? raw.trim().split("\n").map((line) => JSON.parse(line)) : [];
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
  const views = {
    hello: ["Greetings received", "got 'hi'"],
    flooding: ["Version adoptions", "accepted version"],
    "coap-confirmable": ["Exchange reports", "exchange 7"],
    broadcast: ["Radio receptions", "rx"],
    aodv: ["Route reports", "route to"],
    consensus: ["Decisions", "decided="],
    echo: ["Completions", "echo complete"],
    "bcp-collection": ["Sink deliveries", "deliver "],
    "ctp-collection": ["Sink deliveries", "deliver "],
    "leader-election": ["Leader reports", "leader="],
    "two-phase-commit": ["Decision reports", "outcome ="],
    "paged-dissemination": ["Staged versions", "staged version"],
    "orw-forwarding": ["Deliveries", "ORW delivered"],
    "distributed-snapshot": ["Snapshot completions", "complete"],
    trickle: ["Broadcasts", "broadcast ["],
    "beacon-etx": ["Beacons", "broadcast ["],
    "spray-and-wait": ["Unicast requests", "->"],
    "ftsp-sync": ["Clock samples", "sample local"],
    "g-counter": ["Counter reports", "counter value"],
    "push-sum": ["Sum reports", "weight "],
    "sixp-schedule": ["Slot reports", "slot "],
    "tag-aggregation": ["Aggregate reports", "epoch "],
    "stabilizing-ring": ["Broadcasts", "broadcast ["],
  };
  const [title, match] = views[c.protocol] || ["Protocol trace events", ""];
  $("chartTitle").textContent = title + " by node";
  const counts = {};
  for (const node of Object.keys(c.positions || {})) counts[node] = 0;
  for (const r of rows) {
    counts[r.node] ??= 0;
    if (match === "rx" ? r.event === "rx" : r.detail.includes(match))
      counts[r.node]++;
  }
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
  const timed = rows.filter((r) => r.ms !== null);
  if (timed.length) {
    el("h2", "Event timeline · simulated time", $("chart"));
    let end = 1;
    for (const r of timed) end = Math.max(end, r.ms);
    const lanes = el("div", "", $("chart"));
    for (const node of Object.keys(counts)) {
      const lane = el("div", "", lanes);
      lane.className = "lane";
      el("b", node, lane);
      const bins = Array(60).fill(0);
      for (const r of timed)
        if (r.node === node)
          bins[Math.min(59, Math.floor((60 * r.ms) / end))]++;
      const peak = Math.max(1, ...bins);
      bins.forEach((count, i) => {
        const cell = el("i", "", lane);
        cell.style.height = 2 + (30 * count) / peak + "px";
        cell.title =
          node +
          " · " +
          Math.round((end * i) / 60) +
          "–" +
          Math.round((end * (i + 1)) / 60) +
          " ms · " +
          count +
          " events";
      });
    }
    note(
      "chart",
      "0 to " +
        Math.round(end) +
        " ms · 60 bins, scaled per node. Hover for counts. UART records appear separately in the log.",
    );
  }
  events();
}
$("run").onclick = async () => {
  $("run").disabled = true;
  try {
    const id = await api("run", config);
    const start = performance.now();
    while (true) {
      const status = await api(id + "/status");
      if (status.status !== "running") break;
      $("notice").textContent =
        "Running " +
        id.slice(0, 8) +
        " · " +
        Math.floor((performance.now() - start) / 1000) +
        " s elapsed";
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    $("notice").textContent = "";
    await show(id);
  } finally {
    $("run").disabled = false;
  }
};
$("history").onclick = async () => {
  resultMode("Run history");
  const ids = await api("history");
  if (!ids.length) note("exports", "No saved runs yet.");
  for (const id of ids) {
    const text = await fetch("/" + id + "/scenario.yaml").then((r) => r.text());
    button(
      "exports",
      id.slice(0, 8) + " · " + text.split("\n").slice(1, 3).join(" "),
      () => show(id),
    );
  }
};
async function init() {
  catalog = await api("catalog");
  await preset("radio", "broadcast");
}
init();
