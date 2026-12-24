// Fills the page from data/station.json and keeps it live:
//   - UTC clock in the navbar and countdown to the next pass (every second)
//   - status light: RECORDING during a pass, OFFLINE if the station has gone quiet, else STANDBY
//   - NEXT ACQUISITION panel: countdown to the next pass, or the pass being recorded right now
//   - upcoming passes table with a sky track per pass (rows marked PASSED / RECORDING / NEXT as time goes on)
//   - station health, last contact, latest image and pass log
// The site generator rewrites station.json after every pass; an open page re-reads it every 5 minutes.
// Viewing locally: fetch() doesn't work on file:// pages, so run `python -m http.server` in this folder
// and open http://localhost:8000

const DATA_URL = "data/station.json";
const OFFLINE_AFTER_MIN = 120;                  // no heartbeat for this long -> OFFLINE
const REFRESH_MIN = 5;
const STATION_LAT = 50.846;                     // same as config.toml, for the sun / moon icons
const STATION_LON = 4.430;

let station = null;
let passes = [];
let upcomingKey = "";                           // upcoming table is redrawn when this changes

const $ = (id) => document.getElementById(id);
const pad = (n) => String(n).padStart(2, "0");
const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

const hm = (d) => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
const hms = (d) => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
const dayMonth = (d) => `${pad(d.getUTCDate())} ${MONTHS[d.getUTCMonth()]}`;
const fullDate = (d) => `${dayMonth(d)} ${d.getUTCFullYear()}`;                               // 19 DEC 2026
const stamp = (d) => `${dayMonth(d)} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;  // 19 DEC 21:11 UTC

// null -> dash, otherwise format the value
const show = (value, format) => (value === null || value === undefined ? "–" : format(value));
const decibels = (x) => `${x.toFixed(1)} dB`;
const degrees = (x) => `${+x.toFixed(1)}°`;                                                   // 87 -> 87°, 29.8 -> 29.8°
const lockTime = (s) => (s < 120 ? `${s} s` : `${+(s / 60).toFixed(1)} min`);                 // 70 -> 70 s, 450 -> 7.5 min
const uptime = (s) => (s < 86400 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`);

async function load() {
  try {
    const response = await fetch(DATA_URL, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    station = await response.json();
  } catch (err) {
    console.warn(`Could not load ${DATA_URL}:`, err);
    return;                                     // keep whatever is on the page
  }

  passes = station.passes
    .map((p) => ({ ...p, aosTime: new Date(p.aos), losTime: p.los ? new Date(p.los) : null }))
    .sort((a, b) => a.aosTime - b.aosTime);

  fillHealth();
  fillLog();
  upcomingKey = "";                             // new data: redraw the upcoming table
  tick();
}

function fillHealth() {
  const h = station.health;
  $("health-outside").textContent = h.outside_temp_c === null ? "-- °C" : `${h.outside_temp_c.toFixed(1)} °C`;
  $("health-cpu").textContent = h.cpu_temp_c === null ? "-- °C" : `${Math.round(h.cpu_temp_c)} °C`;
  $("health-uptime").textContent = h.uptime_s === null ? "--" : uptime(h.uptime_s);
  $("health-disk").textContent = h.disk_free_gb === null ? "--" : `${Math.round(h.disk_free_gb)} GB`;
  $("health-seen").textContent = show(station.last_seen, (t) => stamp(new Date(t)));
  $("last-contact").textContent = show(station.last_contact, (t) => stamp(new Date(t)));
}

function fillLog() {
  const latest = station.latest;
  $("latest-link").href = latest.full || "#log";
  $("latest-img").src = latest.image;
  $("latest-img").alt = latest.alt;

  const rows = station.log.map((pass, i) => {
    const row = document.createElement("tr");

    const date = document.createElement("td");
    date.textContent = fullDate(new Date(pass.date));
    if (i === 0) {                              // log is newest first
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = "LATEST";
      date.append(" ", tag);
    }
    row.append(date);

    for (const text of [
      pass.satellite,
      show(pass.max_elevation, degrees),
      show(pass.lock_s, lockTime),
      show(pass.peak_snr_db, (x) => `${+x.toFixed(1)} dB`),
    ]) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    }
    if (pass.expected_snr_db != null) {         // measured next to what the link budget predicted
      row.lastChild.append(span("expected", `expected ${decibels(pass.expected_snr_db)}`));
    }

    const linkCell = document.createElement("td");
    linkCell.className = "row-link";
    if (pass.link) {                            // only passes that have a page
      const link = document.createElement("a");
      link.href = pass.link;
      link.textContent = "VIEW PASS";
      linkCell.append(link);
    }
    row.append(linkCell);

    return row;
  });

  $("pass-rows").replaceChildren(...rows);
}

// Sun elevation in degrees at the station (low-precision solar position, good to ~1°)
function sunElevation(date) {
  const rad = Math.PI / 180;
  const d = (date - Date.UTC(2000, 0, 1, 12)) / 86400000;                    // days since J2000
  const g = (357.529 + 0.98560028 * d) * rad;                                // mean anomaly
  const lambda = (280.459 + 0.98564736 * d + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * rad;
  const eps = (23.439 - 0.00000036 * d) * rad;                               // tilt of the Earth's axis
  const dec = Math.asin(Math.sin(eps) * Math.sin(lambda));
  const ra = Math.atan2(Math.cos(eps) * Math.sin(lambda), Math.cos(lambda));
  const hourAngle = (280.46061837 + 360.98564736629 * d + STATION_LON) * rad - ra;
  const lat = STATION_LAT * rad;
  return Math.asin(Math.sin(lat) * Math.sin(dec) + Math.cos(lat) * Math.cos(dec) * Math.cos(hourAngle)) / rad;
}

// Roughly how soon: "in 23 minutes", "in 7 hours"
function timeUntil(ms) {
  const minutes = Math.max(1, Math.ceil(ms / 60000));
  const [n, unit] = minutes < 60 ? [minutes, "minute"] : [Math.round(minutes / 60), "hour"];
  return `in ${n} ${unit}${n === 1 ? "" : "s"}`;
}

function cell(className, ...content) {
  const td = document.createElement("td");
  if (className) td.className = className;
  td.append(...content);
  return td;
}

function span(className, text) {
  const s = document.createElement("span");
  s.className = className;
  s.textContent = text;
  return s;
}

function svg(tag, attributes) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) el.setAttribute(name, value);
  return el;
}

const compass = (az) => ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][Math.floor((az + 22.5) / 45) % 8];

// Mini sky plot of a pass, same projection as skyplot.py: azimuth clockwise from north, radius = 90 - elevation.
// Open circle = AOS, arrow = LOS, white dot = where the satellite is now (only while recording)
function skyPlot(p, now, recording) {
  const R = 32;                                 // horizon radius, in an 84 x 84 drawing centred on 0,0
  const xy = ([az, el]) => {
    const r = (R * (90 - el)) / 90;
    const a = (az * Math.PI) / 180;
    return [r * Math.sin(a), -r * Math.cos(a)];
  };
  const points = p.track.map(xy);
  const text = `Rises in the ${compass(p.track[0][0])}, sets in the ${compass(p.track.at(-1)[0])}`;

  const plot = svg("svg", { class: "sky", viewBox: "-42 -42 84 84", role: "img", "aria-label": text });
  const title = svg("title", {});
  title.textContent = text;
  plot.append(title,
    svg("circle", { class: "sky-ring sky-horizon", r: R }),
    svg("path", { class: "sky-cross", d: `M0 ${-R}V${R}M${-R} 0H${R}` }),
    svg("circle", { class: "sky-ring", r: (R * 2) / 3 }),      // 30° elevation
    svg("circle", { class: "sky-ring", r: R / 3 }));           // 60°
  for (const [letter, x, y] of [["N", 0, -38.5], ["E", 38.5, 0], ["S", 0, 38.5], ["W", -38.5, 0]]) {
    const label = svg("text", { class: "sky-label", x, y });
    label.textContent = letter;
    plot.append(label);
  }

  const [x1, y1] = points.at(-2);
  const [x2, y2] = points.at(-1);
  const angle = (Math.atan2(y2 - y1, x2 - x1) * 180) / Math.PI;
  plot.append(
    svg("path", { class: "sky-path", d: "M" + points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L") }),
    svg("circle", { class: "sky-aos", cx: points[0][0], cy: points[0][1], r: 2.5 }),
    svg("path", { class: "sky-arrow", d: "M2 0L-6 -4V4Z", transform: `translate(${x2} ${y2}) rotate(${angle})` }));

  if (recording) {                              // track points are evenly spaced in time, so interpolate between them
    const f = ((now - p.aosTime) / (p.losTime - p.aosTime)) * (points.length - 1);
    const i = Math.min(points.length - 2, Math.floor(f));
    const [cx, cy] = [0, 1].map((k) => points[i][k] + (points[i + 1][k] - points[i][k]) * (f - i));
    plot.append(svg("circle", { class: "sky-now", cx, cy, r: 4 }));
  }
  return plot;
}

// Sun for a day pass, moon for a night pass
function lightIcon(day) {
  const icon = svg("svg", { class: `light-icon ${day ? "sun" : "moon"}`, viewBox: "-12 -12 24 24", role: "img", "aria-label": day ? "Day pass" : "Night pass" });
  const title = svg("title", {});
  title.textContent = day ? "Day pass" : "Night pass";
  icon.append(title);
  if (day) {
    icon.append(svg("circle", { r: 4.5 }));
    for (let a = 0; a < 360; a += 45) icon.append(svg("path", { d: "M7.5 0H10", transform: `rotate(${a})` }));   // rays
  } else {
    icon.append(svg("path", { d: "M8.5 2.8A8.5 8.5 0 1 1 -2.8 -8.5A6.8 6.8 0 0 0 8.5 2.8Z" }));
  }
  return icon;
}

function fillUpcoming(now, current, next) {
  if (!passes.length) {
    const row = document.createElement("tr");
    row.append(cell(null, "No passes planned yet. The station updates this list every hour."));
    row.firstChild.colSpan = 5;
    $("upcoming-rows").replaceChildren(row);
    return;
  }

  const rows = passes.map((p) => {
    const row = document.createElement("tr");
    const passed = p.losTime < now;
    if (passed) row.className = "passed";

    const when = document.createElement("div");  // AOS time, with how soon it is underneath
    when.append(span("aos", hm(p.aosTime)));
    if (p.aosTime.getUTCDate() !== now.getUTCDate()) when.append(span("aos-day", dayMonth(p.aosTime)));
    if (passed) when.append(span("passed-text", "PASSED"));
    else if (p === current) when.append(span("tag tag-recording", "RECORDING"));
    else if (p === next) when.append(span("tag", "NEXT"));
    if (p.aosTime > now) when.append(span("in", timeUntil(p.aosTime - now)));

    const fill = span("el-fill", "");
    fill.style.width = `${Math.min(100, (p.max_elevation / 90) * 100)}%`;
    const track = span("el-track", "");
    track.append(fill);
    const bar = document.createElement("div");
    bar.className = "el-bar";
    bar.append(track, degrees(p.max_elevation));

    const middle = new Date((p.aosTime.getTime() + p.losTime.getTime()) / 2);
    const aos = document.createElement("div");
    aos.className = "aos-cell";
    aos.append(lightIcon(sunElevation(middle) > 0), when);

    row.append(cell(null, aos), cell(null, p.satellite),
               cell(null, p.track ? skyPlot(p, now, p === current) : "–"),
               cell(null, bar), cell(null, show(p.expected_snr_db, decibels)));
    return row;
  });

  $("upcoming-rows").replaceChildren(...rows);
}

// OFFLINE if the station hasn't checked in recently, RECORDING if a pass is overhead, else STANDBY
function stationStatus(now) {
  if (!station.last_seen || (now - new Date(station.last_seen)) / 60000 > OFFLINE_AFTER_MIN) return "OFFLINE";
  const overhead = passes.some((p) => p.losTime && p.aosTime <= now && now <= p.losTime);
  return overhead ? "RECORDING" : "STANDBY";
}

function tick() {
  const now = new Date();
  $("utc-clock").textContent = hms(now);
  if (!station) return;                         // data not loaded (yet)

  const status = stationStatus(now);
  $("status-text").textContent = status;
  $("status-light").dataset.state = status.toLowerCase();

  const next = passes.find((p) => p.aosTime > now);
  const current = status === "RECORDING" ? passes.find((p) => p.losTime && p.aosTime <= now && now <= p.losTime) : null;

  // upcoming table: redraw once a minute, and as soon as a pass starts or ends
  const key = `${Math.floor(now / 60000)} ${current ? current.aos : ""} ${next ? next.aos : ""}`;
  if (key !== upcomingKey) {
    upcomingKey = key;
    fillUpcoming(now, current, next);
  }

  // NEXT ACQUISITION panel: while recording, show the current pass (time since AOS, progress, LOS)
  const shown = current || next;
  $("next-panel").classList.toggle("recording", Boolean(current));
  $("next-label").textContent = current ? "NOW RECORDING" : "NEXT ACQUISITION";
  $("countdown-sign").textContent = current ? "T+" : "T−";
  $("next-time-label").textContent = current ? "LOS" : "AOS";
  $("pass-progress").hidden = !current;

  if (!shown) {                                 // pass list ran out: site not updated recently
    $("countdown").textContent = "--:--:--";
    $("next-sat").textContent = "Awaiting new pass list";
    $("next-aos").textContent = "–";
    $("next-el").textContent = "–";
    return;
  }

  const s = Math.floor(Math.abs(shown.aosTime - now) / 1000);   // time to AOS, or since AOS while recording
  $("countdown").textContent = `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  $("next-sat").textContent = shown.satellite;
  $("next-aos").textContent = hms(current ? current.losTime : shown.aosTime);
  $("next-el").textContent = `${shown.max_elevation.toFixed(1)}°`;
  if (current) {
    const progress = (now - current.aosTime) / (current.losTime - current.aosTime);
    $("pass-progress-bar").style.width = `${(progress * 100).toFixed(1)}%`;
  }
}

load();
tick();
setInterval(tick, 1000);
setInterval(load, REFRESH_MIN * 60 * 1000);
