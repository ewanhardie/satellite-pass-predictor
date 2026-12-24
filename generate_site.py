"""
Builds the website's data from the station: writes site/data/station.json, converts the newest images,
then commits and pushes the gh-pages branch so GitHub Pages shows it.

python generate_site.py            -> build and push
python generate_site.py --no-push  -> build only (preview with: python -m http.server, in the site folder)

What goes into station.json:
- passes:  the upcoming passes the scheduler will record (from passes.py), for the countdown and the status light,
           with the path across the sky and the peak SNR the link budget expects
- log:     one row per recorded pass (lock time and peak SNR from its SatDump log), newest first.
           Rows already in station.json are kept, so passes recorded by hand before the scheduler stay in the log.
- latest:  the newest decoded image, as a wide strip for the pass log
           Every pass with a lock also gets its own page, made by pass_page.py.
- health:  CPU temp, uptime (Pi only, "--" on Windows) and free disk space
"""

import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageStat
from skyfield.api import load

import track
from analyse_pass import parse_log, fspl_db
from config import load_config
from passes import upcoming_passes, remove_overlaps
from pass_page import LINK_C_DB, make_page, usable_images

FOLDER_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2})_(.+)$") # scheduler's pass folders: 2026-12-20_09-11_METEOR-M2_3
STRIP_SIZE = (2000, 343)       # size of images/latest.jpg, the wide strip above the pass log
MIN_BRIGHTNESS = 20            # 0-255: darker images are skipped (a colour composite of a night pass is almost black)
TRACK_POINTS = 25              # points along each pass for the sky track on the website
STILL_RECORDING_S = 120        # a SatDump log written to in the last 2 min means the pass is still being recorded


def iso(t):
    """UTC datetime -> "2026-12-20T09:11:10Z", the format script.js reads"""
    return f"{t:%Y-%m-%dT%H:%M:%SZ}"


def load_existing(site):
    """The current station.json, so rows from earlier runs (and hand-entered ones) are kept."""
    path = site / "data" / "station.json"
    if not path.exists():
        return {"log": [], "latest": None, "last_contact": None}
    return json.loads(path.read_text(encoding="utf-8"))


def pass_folders(config):
    """(folder, aos, satellite config) for every pass folder the scheduler made, oldest first.
    Folders that don't match a satellite in config.toml (e.g. older hand-named recordings) are ignored."""
    satellites = {s["name"].replace(" ", "_"): s for s in config["satellites"]}
    found = []
    for folder in sorted(config["paths"]["recordings"].glob("*")):
        match = FOLDER_NAME.match(folder.name)
        if folder.is_dir() and match and match.group(2) in satellites:
            aos = datetime.strptime(match.group(1), "%Y-%m-%d_%H-%M").replace(tzinfo=timezone.utc)
            found.append((folder, aos, satellites[match.group(2)]))
    return found


def expected_snr(difference, t_max, freq_hz):
    """Peak SNR (dB) the link budget expects: C - FSPL at the highest point, where the satellite is closest."""
    _, _, distance = difference.at(t_max).altaz()
    return round(float(LINK_C_DB - fspl_db(distance.km, freq_hz)), 1)


def sky_track(p, config):
    """(track, expected peak SNR) for an upcoming pass. track is a list of [azimuth, elevation] in deg, from AOS to LOS."""
    station = config["station"]
    observer = track.make_observer(station["latitude_deg"], station["longitude_deg"], station["altitude_m"])
    difference = track.load_satellite(p["norad_id"], cache_dir=config["tle"]["cache_dir"]) - observer
    ts = load.timescale()

    times = ts.linspace(ts.from_datetime(p["aos"]), ts.from_datetime(p["los"]), TRACK_POINTS)
    alt, az, _ = difference.at(times).altaz()
    points = [[round(float(a), 1), round(max(0.0, float(e)), 1)] for a, e in zip(az.degrees, alt.degrees)]
    return points, expected_snr(difference, ts.from_datetime(p["t_max"]), p["frequency_hz"])


def predict_pass(sat_cfg, aos, config):
    """(highest elevation in deg, expected peak SNR in dB) of the pass that rises around aos, from the cached TLE."""
    station = config["station"]
    observer = track.make_observer(station["latitude_deg"], station["longitude_deg"], station["altitude_m"])
    sat = track.load_satellite(sat_cfg["norad_id"], cache_dir=config["tle"]["cache_dir"])
    difference = sat - observer
    ts = load.timescale()

    _, sat_passes = track.find_passes(difference, ts, ts.from_datetime(aos - timedelta(minutes=10)), 0.75)
    if not sat_passes:
        return None, None
    rise, set_ = min(sat_passes, key=lambda p: abs(p[0].utc_datetime() - aos)) # the pass that rose closest to aos
    t_max, el_max = track.max_elevation(difference, ts, rise, set_)
    return round(float(el_max), 1), expected_snr(difference, t_max, sat_cfg["frequency_hz"])


def pick_image(folder):
    """The image to show for a pass: the 221 colour composite if it isn't too dark, else thermal infrared,
    else any other bright enough image SatDump made. None if the pass produced no usable image."""
    candidates = usable_images(folder) # no visible light images if it was a night pass

    def preference(path):
        name = path.name.lower()
        kind = 0 if "221" in name else 1 if ("thermal" in name or "ir" in name) else 2
        return (kind, "corrected" not in name) # geometrically corrected versions first

    for path in sorted(candidates, key=preference):
        with Image.open(path) as im:
            small = im.convert("L")
            small.thumbnail((200, 200))
            if ImageStat.Stat(small).mean[0] >= MIN_BRIGHTNESS:
                return path
    return None


def pass_row(folder, aos, sat_cfg, config):
    """One pass log row: lock time and peak SNR from the SatDump log, max elevation from the TLE."""
    readings = []
    for log_file in folder.glob("satdump-*.log"):
        readings += parse_log(log_file)
    synced = [r for r in readings if r["synced"]]
    el_max, expected = predict_pass(sat_cfg, aos, config)

    return {
        "date": f"{aos:%Y-%m-%d}",
        "aos": iso(aos),
        "satellite": sat_cfg["name"],
        "max_elevation": el_max,
        "lock_s": int((synced[-1]["time"] - synced[0]["time"]).total_seconds()) if synced else 0,
        "peak_snr_db": max(r["snr"] for r in synced) if synced else None,
        "expected_snr_db": expected,
        "link": None,  # filled in below: the page of this pass
        "last_lock": iso(synced[-1]["time"]) if synced else None,
    }


def save_strip(image_path, site):
    """Saves the wide strip above the pass log as images/latest.jpg."""
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        # strip: image turned on its side (north on the left), scaled to the strip width, middle part cut out
        strip = im.rotate(90, expand=True)
        width, height = STRIP_SIZE
        strip = strip.resize((width, round(strip.height * width / strip.width)), Image.LANCZOS)
        top = max(0, (strip.height - height) // 2)
        strip = strip.crop((0, top, width, top + height))
        strip.save(site / "images" / "latest.jpg", quality=82, progressive=True)


def page_link(name):
    """Link to the page of a pass (pass.html is one page that loads the data of the pass in its address)."""
    return f"pass.html?pass={name}"


def link_manual_passes(site, log_rows):
    """Hand-entered log rows (no aos) get the numbers and link of their page, if one was made with pass_page.py."""
    for path in (site / "data" / "passes").glob("*.json"):
        page = json.loads(path.read_text(encoding="utf-8"))
        for row in log_rows:
            if "aos" not in row and row["date"] == page["aos"][:10] and row["satellite"] == page["satellite"]:
                row.update({key: page[key] for key in ("aos", "max_elevation", "lock_s", "peak_snr_db", "expected_snr_db")})
                row["link"] = page_link(page["id"])
                print(f"linked {row['date']} to its page")


def read_health(config):
    """Station health. CPU temp and uptime only exist on Linux (the Pi), so they stay None on Windows."""
    health = {"outside_temp_c": None, "cpu_temp_c": None, "uptime_s": None, "disk_free_gb": None}
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            health["cpu_temp_c"] = round(int(f.read()) / 1000, 1) # file is in millidegrees
    except OSError:
        pass
    try:
        with open("/proc/uptime") as f:
            health["uptime_s"] = int(float(f.read().split()[0]))
    except OSError:
        pass
    recordings = config["paths"]["recordings"]
    recordings.mkdir(parents=True, exist_ok=True)
    health["disk_free_gb"] = round(shutil.disk_usage(recordings).free / 1e9, 1) # free space where recordings go
    return health


def build(config):
    """Writes site/data/station.json and the images. Returns the number of new passes added to the log."""
    site = config["paths"]["site"]
    old = load_existing(site)
    now = datetime.now(timezone.utc)

    log_rows = old["log"]
    latest = old.get("latest")
    last_contact = old.get("last_contact")
    known = {row["aos"] for row in log_rows if "aos" in row} # passes already in the log

    added = 0
    for folder, aos, sat_cfg in pass_folders(config): # oldest first, so the newest pass ends up as "latest"
        if iso(aos) in known:
            continue
        logs = list(folder.glob("satdump-*.log"))
        if not logs: # dry run, or SatDump never started
            continue
        if any(now.timestamp() - f.stat().st_mtime < STILL_RECORDING_S for f in logs):
            print(f"skipped {folder.name}: still recording")
            continue
        if not any(r["synced"] for f in logs for r in parse_log(f)): # no lock, so nothing to show on the site
            print(f"skipped {folder.name}: no lock")
            continue

        row = pass_row(folder, aos, sat_cfg, config)
        try:
            page = make_page(folder, config, sat_cfg)
            row["link"] = page_link(page["id"])
        except Exception as e: # a problem with one page shouldn't stop the website update
            print(f"no page for {folder.name}: {e}")
        image = pick_image(folder)
        if image:
            save_strip(image, site)
            latest = {"image": "images/latest.jpg", "full": row["link"],
                      "alt": f"Image from the {sat_cfg['name']} pass of {aos:%d %B %Y}, {aos:%H:%M} UTC."}
        if row["last_lock"] and (last_contact is None or row["last_lock"] > last_contact):
            last_contact = row["last_lock"]

        log_rows.append(row)
        added += 1
        print(f"added {folder.name}: lock {row['lock_s']} s, image {'yes' if image else 'no'}")

    link_manual_passes(site, log_rows)
    log_rows.sort(key=lambda row: row.get("aos", row["date"]), reverse=True) # newest first

    if latest and log_rows and not (latest["full"] or "").startswith("pass.html"): # strip of a hand-entered pass
        latest["full"] = log_rows[0]["link"]

    passes = remove_overlaps(upcoming_passes(config), config) # what the scheduler will record
    for p in passes:
        p["track"], p["expected_snr_db"] = sky_track(p, config)
    station = {
        "generated": iso(now),
        "last_seen": iso(now),           # this script runs on the station, so running it means the station is alive
        "last_contact": last_contact,
        "health": read_health(config),
        "passes": [{"satellite": p["name"], "aos": iso(p["aos"]), "los": iso(p["los"]),
                    "max_elevation": round(p["max_elevation"], 1), "expected_snr_db": p["expected_snr_db"],
                    "track": p["track"]} for p in passes],
        "latest": latest,
        "log": log_rows,
    }

    out = site / "data" / "station.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(station, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(passes)} upcoming passes, {len(log_rows)} passes in the log)")
    return added


def push(site, added):
    """Commits everything in the site folder (the gh-pages worktree) and pushes it. Does nothing if nothing changed."""
    git = ["git", "-C", str(site)]
    subprocess.run(git + ["add", "-A"], check=True)
    if not subprocess.run(git + ["status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip():
        print("site unchanged, nothing to push")
        return
    message = f"Station update: {added} new pass{'es' if added != 1 else ''}" if added else "Station update"
    subprocess.run(git + ["commit", "-q", "-m", message], check=True)
    if subprocess.run(git + ["pull", "-q", "--rebase"]).returncode != 0: # get changes pushed from the laptop first
        subprocess.run(git + ["rebase", "--abort"])
        sys.exit("pull failed (the same file was changed on GitHub), not pushed")
    subprocess.run(git + ["push", "-q"], check=True)
    print(f"pushed: {message}")


if __name__ == "__main__":
    config = load_config()
    added = build(config)
    if "--no-push" not in sys.argv:
        push(config["paths"]["site"], added)
