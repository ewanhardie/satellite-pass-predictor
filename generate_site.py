"""
Builds the website's data from the station: writes site/data/station.json, converts the newest images,
then commits and pushes the gh-pages branch so GitHub Pages shows it.

python generate_site.py            -> build and push
python generate_site.py --no-push  -> build only (preview with: python -m http.server, in the site folder)

What goes into station.json:
- passes:  the upcoming passes the scheduler will record (from passes.py), for the countdown and the status light
- log:     one row per recorded pass (lock time and peak SNR from its SatDump log), newest first.
           Rows already in station.json are kept, so passes recorded by hand before the scheduler stay in the log.
- latest:  the newest decoded image, as a wide strip for the pass log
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
from analyse_pass import parse_log
from config import load_config
from passes import upcoming_passes, remove_overlaps

FOLDER_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2})_(.+)$") # scheduler's pass folders: 2026-12-20_09-11_METEOR-M2_3
STRIP_SIZE = (2000, 343)       # size of images/latest.jpg, the wide strip above the pass log
MIN_BRIGHTNESS = 20            # 0-255: darker images are skipped (a colour composite of a night pass is almost black)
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


def max_elevation_of(sat_cfg, aos, config):
    """Highest elevation (deg) of the pass that rises around aos, from the cached TLE."""
    station = config["station"]
    observer = track.make_observer(station["latitude_deg"], station["longitude_deg"], station["altitude_m"])
    sat = track.load_satellite(sat_cfg["norad_id"], cache_dir=config["tle"]["cache_dir"])
    difference = sat - observer
    ts = load.timescale()

    _, sat_passes = track.find_passes(difference, ts, ts.from_datetime(aos - timedelta(minutes=10)), 0.75)
    if not sat_passes:
        return None
    rise, set_ = min(sat_passes, key=lambda p: abs(p[0].utc_datetime() - aos)) # the pass that rose closest to aos
    _, el_max = track.max_elevation(difference, ts, rise, set_)
    return round(float(el_max), 1)


def pick_image(folder):
    """The image to show for a pass: the 221 colour composite if it isn't too dark, else thermal infrared,
    else any other bright enough image SatDump made. None if the pass produced no usable image."""
    candidates = sorted(folder.glob("*/*.png")) # SatDump puts images in an instrument subfolder, e.g. MSU-MR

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

    return {
        "date": f"{aos:%Y-%m-%d}",
        "aos": iso(aos),
        "satellite": sat_cfg["name"],
        "max_elevation": max_elevation_of(sat_cfg, aos, config),
        "lock_s": int((synced[-1]["time"] - synced[0]["time"]).total_seconds()) if synced else 0,
        "peak_snr_db": max(r["snr"] for r in synced) if synced else None,
        "link": None,  # filled in below if the pass has an image
        "last_lock": iso(synced[-1]["time"]) if synced else None,
    }


def save_images(image_path, folder, site):
    """Saves the pass image as images/passes/<pass folder>.jpg, and the wide strip as images/latest.jpg.
    Returns the path of the full image, relative to the site folder."""
    out = site / "images" / "passes" / f"{folder.name}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(image_path) as im:
        im = im.convert("RGB")
        im.save(out, quality=85, progressive=True)

        # strip: image turned on its side (north on the left), scaled to the strip width, middle part cut out
        strip = im.rotate(90, expand=True)
        width, height = STRIP_SIZE
        strip = strip.resize((width, round(strip.height * width / strip.width)), Image.LANCZOS)
        top = max(0, (strip.height - height) // 2)
        strip = strip.crop((0, top, width, top + height))
        strip.save(site / "images" / "latest.jpg", quality=82, progressive=True)

    return f"images/passes/{folder.name}.jpg"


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
        image = pick_image(folder)
        if image:
            row["link"] = save_images(image, folder, site)
            latest = {"image": "images/latest.jpg", "full": row["link"],
                      "alt": f"Image from the {sat_cfg['name']} pass of {aos:%d %B %Y}, {aos:%H:%M} UTC."}
        if row["last_lock"] and (last_contact is None or row["last_lock"] > last_contact):
            last_contact = row["last_lock"]

        log_rows.append(row)
        added += 1
        print(f"added {folder.name}: lock {row['lock_s']} s, image {'yes' if image else 'no'}")

    log_rows.sort(key=lambda row: row.get("aos", row["date"]), reverse=True) # newest first

    passes = remove_overlaps(upcoming_passes(config), config) # what the scheduler will record
    station = {
        "generated": iso(now),
        "last_seen": iso(now),           # this script runs on the station, so running it means the station is alive
        "last_contact": last_contact,
        "health": read_health(config),
        "passes": [{"satellite": p["name"], "aos": iso(p["aos"]), "los": iso(p["los"]),
                    "max_elevation": round(p["max_elevation"], 1)} for p in passes],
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
