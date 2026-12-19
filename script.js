// Live UTC clock in the navbar + countdown to the next pass.
// The pass list comes from the <script id="station-data"> block in index.html,
// which the site generator rewrites after every pass.

const passes = JSON.parse(document.getElementById("station-data").textContent).passes
  .map((p) => ({ ...p, aosTime: new Date(p.aos) }))
  .sort((a, b) => a.aosTime - b.aosTime);

const pad = (n) => String(n).padStart(2, "0");
const hms = (d) => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;

function tick() {
  const now = new Date();
  document.getElementById("utc-clock").textContent = hms(now);

  const next = passes.find((p) => p.aosTime > now);
  if (!next) {                                  // pass list ran out: site not updated recently
    document.getElementById("countdown").textContent = "--:--:--";
    document.getElementById("next-sat").textContent = "Awaiting new pass list";
    document.getElementById("next-aos").textContent = "–";
    document.getElementById("next-el").textContent = "–";
    return;
  }

  const s = Math.floor((next.aosTime - now) / 1000);
  document.getElementById("countdown").textContent =
    `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  document.getElementById("next-sat").textContent = next.satellite;
  document.getElementById("next-aos").textContent = hms(next.aosTime);
  document.getElementById("next-el").textContent = `${next.max_elevation.toFixed(1)}°`;
}

tick();
setInterval(tick, 1000);
