// Fills pass.html from data/passes/<pass>.json. Nothing on the page is written by hand,
// so every pass the station records gets the same page automatically.

const $ = (id) => document.getElementById(id);
const pad = (n) => String(n).padStart(2, "0");
const C_LIGHT = 299792.458;                     // km/s, for the Doppler shift
const NARROW = window.innerWidth < 700;
const time = (t) => t.slice(11, 19);
const ms = (t) => Date.parse(t);

function html(tag, className, ...content) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.append(...content);
  return el;
}

function svg(tag, attributes, ...content) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) el.setAttribute(name, value);
  el.append(...content);
  return el;
}

const compass = (az) => ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"][Math.round(az / 22.5) % 16];
const duration = (s) => (s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`);

// ---------- tooltip shared by all charts ----------
function addTip(el, text) {
  el.addEventListener("pointermove", (e) => {
    const tip = $("tip");
    tip.textContent = text;
    tip.hidden = false;
    const flip = e.clientX + tip.offsetWidth + 24 > window.innerWidth;
    tip.style.left = `${flip ? Math.max(4, e.clientX - tip.offsetWidth - 14) : e.clientX + 14}px`;
    tip.style.top = `${e.clientY + 14}px`;
  });
  el.addEventListener("pointerleave", () => { $("tip").hidden = true; });
}

const readingText = (r) => [
  `${time(r.t)} UTC`,
  r.lock ? `SNR        ${r.snr.toFixed(1)} dB` : "No lock",
  r.model === undefined ? null : `Expected   ${r.model.toFixed(1)} dB`,
  r.ber === null ? null : `Bit errors ${(r.ber * 100).toFixed(1)}%`,
  r.model === undefined ? null : `Residual   ${r.snr >= r.model ? "+" : "−"}${Math.abs(r.snr - r.model).toFixed(1)} dB`,
  `Elevation  ${r.el.toFixed(0)}° ${compass(r.az)}`,
  `Distance   ${r.km} km`,
].filter(Boolean).join("\n");

// ---------- x/y chart: returns the svg and the two scales ----------
function axes({ x, y, xTicks, yTicks, xText, yText, xLabel, yLabel, height = 250, yScale = (v) => v }) {
  const W = NARROW ? 340 : 600, L = 44, R = 10, T = 22, B = xLabel ? 44 : 28;   // narrower drawing on phones, so the text stays readable
  const sx = (v) => L + ((v - x[0]) / (x[1] - x[0])) * (W - L - R);
  const sy = (v) => height - B - ((yScale(v) - yScale(y[0])) / (yScale(y[1]) - yScale(y[0]))) * (height - T - B);
  const plot = svg("svg", { viewBox: `0 0 ${W} ${height}`, role: "img", "aria-label": yLabel });
  for (const v of yTicks) {
    plot.append(svg("line", { class: "grid", x1: L, x2: W - R, y1: sy(v), y2: sy(v) }),
                svg("text", { x: L - 8, y: sy(v) + 4, "text-anchor": "end" }, yText(v)));
  }
  const widest = Math.max(...xTicks.map((v) => xText(v).length)) * 7 + 10;                         // skip labels that would touch
  const every = Math.max(1, Math.ceil((widest * (xTicks.length - 1)) / Math.max(1, sx(xTicks.at(-1)) - sx(xTicks[0]))));
  xTicks.forEach((v, i) => { if (i % every === 0) plot.append(svg("text", { x: sx(v), y: height - B + 18, "text-anchor": "middle" }, xText(v))); });
  plot.append(svg("text", { x: L, y: 10 }, yLabel));
  if (xLabel) plot.append(svg("text", { x: W - R, y: height - 4, "text-anchor": "end" }, xLabel));
  return { plot, sx, sy, top: T, bottom: height - B, left: L, right: W - R, from: x[0], to: x[1] };
}

const path = (points) => "M" + points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L");

function addDot(plot, cx, cy, className, r, text, radius = 4.5) {
  const dot = svg("circle", { class: className, cx, cy, r: radius });
  const hit = svg("circle", { class: "hit", cx, cy, r: 10 });      // bigger than the dot, easier to hover
  addTip(hit, text);
  plot.append(dot, hit);
}

const key = (mark, text) => { const s = html("span", ""); s.append(svg("svg", { viewBox: "0 0 14 10" }, mark), text); return s; };
const dotKey = (className, text, fill) => key(svg("circle", { class: className, cx: 7, cy: 5, r: 4.5, ...(fill ? { style: `fill:${fill}` } : {}) }), text);

// tick every `step` seconds, on round times
function timeTicks(from, to, step) {
  const out = [];
  for (let t = Math.ceil(from / (step * 1000)) * step * 1000; t <= to; t += step * 1000) out.push(t);
  return out;
}
const hm = (t) => { const d = new Date(t); return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`; };

// red (worse than expected) -> grey -> blue (better), limit = both ends of the scale
function residualColour(value, limit) {
  const [r, g, b] = [[230, 92, 92], [120, 135, 152], [74, 144, 217]].slice(value < 0 ? 0 : 1, value < 0 ? 2 : 3)
    .reduce((a, c) => { const f = Math.min(1, Math.abs(value) / limit); const k = value < 0 ? f : 1 - f; return a.map((v, i) => v * k + c[i] * (1 - k)); });
  return `rgb(${r.toFixed(0)}, ${g.toFixed(0)}, ${b.toFixed(0)})`;
}

function fillPage(p) {
  const locked = p.readings.filter((r) => r.lock);
  const kept = locked.filter((r) => r.model !== undefined);
  const first = locked[0], last = locked.at(-1);
  const date = new Date(p.aos).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const lockS = (ms(last.t) - ms(first.t)) / 1000;
  const best = locked.reduce((a, b) => (b.snr > a.snr ? b : a));
  const bers = locked.map((r) => r.ber).sort((a, b) => a - b);

  document.title = `${p.satellite}, ${date}: BRUSSELS-VHF`;
  $("crumb").textContent = date.toUpperCase();
  $("title").textContent = `${p.satellite}, ${date}`;
  $("subtitle").textContent = `${time(p.aos).slice(0, 5)} to ${time(p.los).slice(0, 5)} UTC, ${p.station}`;

  // images
  $("image-count").textContent = p.images.length;
  for (const image of p.images) {
    const link = html("a", "shot");
    link.href = image.src;
    link.target = "_blank";
    link.rel = "noopener";
    const img = html("img", "");
    img.src = image.src;
    img.alt = `${image.label} image of the pass`;
    img.loading = "lazy";
    const open = svg("svg", { class: "shot-open", viewBox: "0 0 12 12", "aria-hidden": "true" }, svg("path", { d: "M4 1H11V8M11 1L1.5 10.5" }));
    link.append(html("span", "shot-frame", img, open), html("span", "shot-label", image.label), html("span", "shot-note", image.note));
    $("gallery").append(link);
  }

  // headline numbers
  for (const [name, value, sub] of [
    ["MAX ELEVATION", `${p.max_elevation}°`, `at ${time(p.t_max)} UTC`],
    ["LOCK", duration(lockS), `${Math.round((lockS / ((ms(p.los) - ms(p.aos)) / 1000)) * 100)}% of the pass`],
    ["PEAK SNR", `${best.snr.toFixed(1)} dB`, `expected ${p.expected_snr_db.toFixed(1)} dB`],
    ["BIT ERRORS", `${(bers[Math.floor(bers.length / 2)] * 100).toFixed(1)}%`, "median while locked"],
  ]) $("tiles").append(html("div", "", html("dt", "", name), html("dd", "", value, html("span", "sub", sub))));

  // lock bar: one block per 10 s reading
  const part = (t) => ((ms(t) - ms(p.aos)) / (ms(p.los) - ms(p.aos))) * 100;
  const step = 1000000 / (ms(p.los) - ms(p.aos));
  const bar = html("div", "lock");
  for (const r of locked) { const block = html("i", ""); block.style.cssText = `left:${part(r.t)}%;width:${step + 0.1}%`; bar.append(block); }
  const top = html("b", ""); top.style.left = `${part(p.t_max)}%`; bar.append(top);
  $("lock-bar").append(bar, html("div", "lock-times", html("span", "", `AOS ${time(p.aos)}`), html("span", "", `MAX ${time(p.t_max)}`), html("span", "", `LOS ${time(p.los)}`)));

  // SNR and bit error rate over the locked part of the pass
  const x = [ms(first.t) - 15000, ms(last.t) + 15000];
  const short = x[1] - x[0] < 3 * 60000;       // short lock: ticks every 20 s, with seconds
  const xAxis = { x, xTicks: timeTicks(x[0], x[1], short ? 20 : 60), xText: short ? (t) => time(new Date(t).toISOString()) : hm };
  const yMax = Math.ceil(Math.max(best.snr, p.expected_snr_db) / 4) * 4;
  const snr = axes({ ...xAxis, y: [0, yMax], yTicks: Array.from({ length: yMax / 4 + 1 }, (_, i) => i * 4), yText: String, yLabel: "dB" });
  const peak = (c) => ms(p.t_max) >= c.from && ms(p.t_max) <= c.to && c.plot.append(svg("line", { class: "peak", x1: c.sx(ms(p.t_max)), x2: c.sx(ms(p.t_max)), y1: c.top, y2: c.bottom }));
  peak(snr);
  snr.plot.append(svg("path", { class: "model", d: path(kept.map((r) => [snr.sx(ms(r.t)), snr.sy(r.model)])) }));
  for (const r of locked) addDot(snr.plot, snr.sx(ms(r.t)), snr.sy(r.snr), "dot", r, readingText(r));
  $("chart-snr").append(snr.plot);
  $("legend-snr").append(dotKey("dot", "Measured"),
    key(svg("line", { class: "model", x1: 0, x2: 14, y1: 5, y2: 5, style: "stroke-dasharray:4 2" }), "Expected from the link budget"),
    ms(p.t_max) <= x[1] && ms(p.t_max) >= x[0] ? key(svg("line", { class: "peak", x1: 7, x2: 7, y1: -2, y2: 12 }), "Highest point") : "");

  const ber = axes({ ...xAxis, y: [0.005, 0.5], yTicks: [0.005, 0.05, 0.5], yText: (v) => `${v * 100}%`, yLabel: "Log scale", yScale: Math.log10, height: 210 });
  peak(ber);
  const berPoints = locked.map((r) => [ber.sx(ms(r.t)), ber.sy(Math.max(0.005, r.ber))]);
  ber.plot.append(svg("path", { class: "line", d: path(berPoints) }));
  locked.forEach((r, i) => { const hit = svg("rect", { class: "hit", x: berPoints[i][0] - 6, y: ber.top, width: 12, height: ber.bottom - ber.top }); addTip(hit, readingText(r)); ber.plot.append(hit); });
  $("chart-ber").append(ber.plot);

  // Doppler shift over the whole pass, line brighter where there was lock
  const shift = (r) => (-r.rr / C_LIGHT) * p.frequency_hz / 1000;
  const dop = axes({ x: [ms(p.aos), ms(p.los)], xTicks: timeTicks(ms(p.aos), ms(p.los), 120), xText: hm, y: [-4, 4], yTicks: [-4, 0, 4], yText: (v) => (v > 0 ? `+${v}` : String(v).replace("-", "−")), yLabel: "kHz", height: 210 });
  const dopPoint = (r) => [dop.sx(ms(r.t)), dop.sy(shift(r))];
  peak(dop);
  dop.plot.append(svg("path", { class: "line line-faint", d: path(p.readings.map(dopPoint)) }), svg("path", { class: "line", d: path(locked.map(dopPoint)) }));
  for (const r of p.readings) { const hit = svg("rect", { class: "hit", x: dopPoint(r)[0] - 4, y: dop.top, width: 8, height: dop.bottom - dop.top }); addTip(hit, `${readingText(r)}\nDoppler    ${shift(r) > 0 ? "+" : "−"}${Math.abs(shift(r)).toFixed(2)} kHz`); dop.plot.append(hit); }
  $("chart-doppler").append(dop.plot);

  // residual against elevation, rising and setting half apart
  const limit = Math.max(4, Math.ceil(Math.max(...kept.map((r) => Math.abs(r.snr - r.model))) / 2) * 2);
  const yTicks = []; for (let v = -limit; v <= limit; v += limit > 6 ? 4 : 2) yTicks.push(v);
  const elFrom = Math.floor(Math.min(...kept.map((r) => r.el)) / 10) * 10;
  const elTo = Math.ceil(Math.max(...kept.map((r) => r.el)) / 10) * 10;
  const elStep = elTo - elFrom > 30 ? 10 : 5;
  const res = axes({ x: [elFrom, elTo], xTicks: Array.from({ length: (elTo - elFrom) / elStep + 1 }, (_, i) => elFrom + i * elStep), xText: (v) => `${v}°`, xLabel: "Elevation angle",
                     y: [-limit, limit], yTicks, yText: (v) => (v > 0 ? `+${v}` : String(v).replace("-", "−")), yLabel: "Residual (dB), measured − expected SNR", height: 400 });
  res.plot.append(svg("line", { class: "zero", x1: res.left, x2: res.right, y1: res.sy(0), y2: res.sy(0) }));
  for (const r of kept) addDot(res.plot, res.sx(r.el), res.sy(r.snr - r.model), r.t <= p.t_max ? "dot" : "dot-hollow", r, readingText(r));
  $("chart-res").append(res.plot);
  $("legend-res").append(
    kept.some((r) => r.t <= p.t_max) ? dotKey("dot", `Rising, from ${compass(first.az)}`) : "",
    kept.some((r) => r.t > p.t_max) ? dotKey("dot-hollow", `Setting, towards ${compass(last.az)}`) : "",
    html("span", "legend-stat", `RMS ${Math.sqrt(kept.reduce((sum, r) => sum + (r.snr - r.model) ** 2, 0) / kept.length).toFixed(1)} dB`));

  // sky map: north up, centre = overhead
  const xy = (az, el) => { const d = 180 * (90 - el) / 90, a = az * Math.PI / 180; return [d * Math.sin(a), -d * Math.cos(a)]; };
  const sky = svg("svg", { viewBox: "-215 -205 430 410", role: "img", "aria-label": "Sky map of the pass" });
  sky.append(svg("circle", { r: 180, style: "fill:var(--bg);stroke:#35495F" }), svg("circle", { class: "grid", r: 120, fill: "none" }), svg("circle", { class: "grid", r: 60, fill: "none" }),
             svg("path", { class: "grid", d: "M0 -180V180M-180 0H180" }));
  for (const [text, a, b] of [["N", 0, -188], ["E", 194, 4], ["S", 0, 198], ["W", -194, 4]]) sky.append(svg("text", { x: a, y: b, "text-anchor": "middle" }, text));
  for (const [text, r] of [["30°", 120], ["60°", 60]]) sky.append(svg("text", { x: r * 0.71 + 5, y: r * 0.71 + 11 }, text));
  sky.append(svg("path", { d: path(p.track.map(([az, el]) => xy(az, el))), style: "fill:none;stroke:#35495F;stroke-width:1.5" }));
  for (const r of p.readings) {
    const [cx, cy] = xy(r.az, r.el);
    addDot(sky, cx, cy, r.model === undefined ? "dot-none" : "dot", r, readingText(r), r.model === undefined ? 3 : 6);
    if (r.model !== undefined) sky.lastChild.previousSibling.style.fill = residualColour(r.snr - r.model, 4);
  }
  $("chart-sky").append(sky);
  $("legend-sky").append(html("span", "scale", "−4 dB", html("i", ""), "+4 dB"), dotKey("dot-none", "No lock"));

  // fact tables
  const doppler = Math.max(...p.readings.map((r) => Math.abs(r.rr))) / C_LIGHT * p.frequency_hz / 1000;
  const place = ([lat, lon]) => `${Math.abs(lat)}° ${lat < 0 ? "S" : "N"}, ${Math.abs(lon)}° ${lon < 0 ? "W" : "E"}`;
  for (const [name, rows] of [
    ["ORBIT", [["Direction", `${compass(p.track[0][0])} to ${compass(p.track.at(-1)[0])}`], ["Closest distance", `${p.min_range_km} km`], ["Above, at highest", place(p.sub_point)], ["Largest Doppler shift", `±${doppler.toFixed(2)} kHz`], ["Orbit data age", `${p.tle_age_days} days`]]],
    ["RECEPTION", [["First lock", `${time(first.t)}, ${first.el.toFixed(0)}° up`], ["Last lock", `${time(last.t)}, ${last.el.toFixed(0)}° up`], ["Readings locked", `${locked.length} of ${p.readings.length}`], ["Fitted link constant C", `${p.c_db.toFixed(1)} dB`], ["Image lines", p.image_lines.toLocaleString("en-GB")]]],
    ["SETUP", [["Antenna", p.antenna], ["Receiver", p.receiver], ["Frequency", `${(p.frequency_hz / 1e6).toFixed(3)} MHz`], ["Gain", `${p.gain_db} dB`], ["Decoded data", `${p.decoded_mb} MB`]]],
  ]) {
    const list = html("dl", "facts");
    for (const [k, v] of rows) list.append(html("div", "", html("dt", "", k), html("dd", "", v)));
    $("tables").append(html("section", "panel", html("p", "label accent", name), list));
  }

  // downloads
  for (const d of p.downloads) {
    const link = html("a", "", html("span", "file", d.name), html("span", "note", d.note), html("span", "size", d.kb < 1000 ? `${d.kb} KB` : `${(d.kb / 1024).toFixed(1)} MB`),
      svg("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }, svg("path", { d: "M8 2V11M4 7.5L8 11.5L12 7.5M2.5 14H13.5" })));
    link.href = d.href;
    link.download = d.name;
    $("downloads").append(html("li", "", link));
  }
}

const id = new URLSearchParams(location.search).get("pass") || "";
fetch(`data/passes/${encodeURIComponent(id)}.json`).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(fillPage)
  .catch(() => { $("title").textContent = "This pass has no page"; $("subtitle").textContent = "Go back to the pass log to pick another one."; });

const clock = () => { $("utc-clock").textContent = new Date().toISOString().slice(11, 19); };
clock();
setInterval(clock, 1000);
