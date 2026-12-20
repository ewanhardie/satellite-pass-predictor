// Fills the page from data/station.json and keeps it live:
//   - UTC clock in the navbar and countdown to the next pass (every second)
//   - status light: RECORDING during a pass, OFFLINE if the station has gone quiet, else STANDBY
//   - station health, last contact, latest image and pass log
// The site generator rewrites station.json after every pass; an open page re-reads it every 5 minutes.
// Viewing locally: fetch() doesn't work on file:// pages, so run `python -m http.server` in this folder
// and open http://localhost:8000

const DATA_URL = "data/station.json";
const OFFLINE_AFTER_MIN = 120;                  // no heartbeat for this long -> OFFLINE
const REFRESH_MIN = 5;

let station = null;
let passes = [];

const $ = (id) => document.getElementById(id);
const pad = (n) => String(n).padStart(2, "0");
const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

const hms = (d) => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
const dayMonth = (d) => `${pad(d.getUTCDate())} ${MONTHS[d.getUTCMonth()]}`;
const fullDate = (d) => `${dayMonth(d)} ${d.getUTCFullYear()}`;                               // 19 DEC 2026
const stamp = (d) => `${dayMonth(d)} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;  // 19 DEC 21:11 UTC

// null -> dash, otherwise format the value
const show = (value, format) => (value === null || value === undefined ? "–" : format(value));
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
  $("latest-link").href = latest.full;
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

    const linkCell = document.createElement("td");
    linkCell.className = "row-link";
    const link = document.createElement("a");
    link.href = pass.link || "#";
    link.textContent = "VIEW PASS";
    linkCell.append(link);
    row.append(linkCell);

    return row;
  });

  $("pass-rows").replaceChildren(...rows);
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
  if (!next) {                                  // pass list ran out: site not updated recently
    $("countdown").textContent = "--:--:--";
    $("next-sat").textContent = "Awaiting new pass list";
    $("next-aos").textContent = "–";
    $("next-el").textContent = "–";
    return;
  }

  const s = Math.floor((next.aosTime - now) / 1000);
  $("countdown").textContent = `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  $("next-sat").textContent = next.satellite;
  $("next-aos").textContent = hms(next.aosTime);
  $("next-el").textContent = `${next.max_elevation.toFixed(1)}°`;
}

load();
tick();
setInterval(tick, 1000);
setInterval(load, REFRESH_MIN * 60 * 1000);
