"""
Makes the website page of one recorded pass: its data file, images and downloads.
pass.html on the website is the same page for every pass and fills itself from these files:

site/data/passes/<id>.json       -> all numbers and readings on the page
site/images/passes/<id>/*.jpg    -> every image SatDump made, with a label
site/downloads/<id>/*            -> SatDump log, readings as CSV, analysis.txt (if there is one)

generate_site.py calls make_page() for every new pass. For an older recording made by hand:
python pass_page.py "<pass folder>"         -> received at the station in config.toml
python pass_page.py "<pass folder>" delft   -> received at another site from track.SITES
"""

import csv
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import cbor2
from PIL import Image, ImageStat
from skyfield.api import EarthSatellite, load

import track
from analyse_pass import parse_log, filter_readings, add_geometry, fit_and_residuals, fspl_db
from config import load_config

LINK_C_DB = 144.4              # C in SNR = C - FSPL, fitted by analyse_pass.py (15 Dec Delft: 144.4, 19 Dec Brussels: 144.5)
ANTENNA = "V-dipole"           # saved with each pass, so change it here when the antenna changes
RECEIVER = "RTL-SDR Blog V4"
TRACK_POINTS = 41              # points along the pass for the sky map
IMAGE_SIZE = 1400              # longest side in pixels (keeps a pass at 1-2 MB, GitHub Pages allows 1 GB in total)
NIGHT_BRIGHTNESS = 20          # 0-255: if channel 1 (visible light) is darker than this, it was a night pass
NEEDS_DAYLIGHT = ("221", "124", "msa", "msu-mr-1", "msu-mr-2", "msu-mr-3") # only noise at night, so left out then

# (text in SatDump's file name, label, description), in the order they appear on the page
IMAGE_TYPES = [
    ("221",      "221 false colour", "Visible and near-infrared"),
    ("mcir",     "Infrared clouds",  "Clouds from IR over a map"),
    ("msa",      "Multispectral",    "Visible, IR and a map"),
    ("3.9_um",   "Shortwave IR",     "3.9 µm, brightness adjusted"),
    ("124",      "124 false colour", "Channels 1, 2 and 4"),
    ("msu-mr-1", "Channel 1",        "Visible, 0.5 to 0.7 µm"),
    ("msu-mr-2", "Channel 2",        "Near-infrared, 0.7 to 1.1 µm"),
    ("msu-mr-3", "Channel 3",        "Shortwave IR, 1.6 to 1.8 µm"),
    ("msu-mr-4", "Channel 4",        "Shortwave IR, 3.5 to 4.1 µm"),
    ("msu-mr-5", "Channel 5",        "Thermal IR, 10.5 to 11.5 µm"),
    ("msu-mr-6", "Channel 6",        "Thermal IR, 11.5 to 12.5 µm"),
]


def iso(t):
    """UTC datetime -> "2026-12-20T09:11:10Z", the format the website reads"""
    return f"{t:%Y-%m-%dT%H:%M:%SZ}"


def page_id(folder):
    """Name of the pass on the website: the folder name without the part SatDump adds for manual recordings."""
    return re.sub(r"_meteor_m2-x_lrpt.*$", "", folder.name)


def without_paths(text):
    """Hides the home folder (and with it the username) in text that goes on the public website."""
    return re.sub(r"(?i)([a-z]:[\\/]+users[\\/]+|/home/)[^\\/\s\"']+", "~", text)


def tle_from_pass(folder):
    """The TLE SatDump saved with the images (product.cbor), or None if it had none."""
    for product in folder.glob("*/product.cbor"):
        with open(product, "rb") as f:
            tle = cbor2.load(f).get("tle")
        if tle:
            return tle
    return None


def brightness(path):
    """Mean brightness of an image, 0-255."""
    with Image.open(path) as im:
        small = im.convert("L")
        small.thumbnail((200, 200))
        return ImageStat.Stat(small).mean[0]


def usable_images(folder):
    """All images SatDump made of a pass, without the visible light ones if it was a night pass."""
    images = sorted(folder.glob("*/*.png")) # SatDump puts images in an instrument subfolder, e.g. MSU-MR
    visible = next((p for p in images if p.stem == "MSU-MR-1"), None)
    if visible and brightness(visible) < NIGHT_BRIGHTNESS:
        images = [p for p in images if not any(text in p.stem.lower() for text in NEEDS_DAYLIGHT)]
    return images


def label_for(name):
    """(order, label, description) of an image, from its file name."""
    for i, (text, label, note) in enumerate(IMAGE_TYPES):
        if text in name.lower():
            return i, label, note
    label = re.sub(r"(?i)^msu_mr_(rgb_)?|\(uncalibrated\)", "", name).replace("_um_", " µm ").replace("_", " ").strip()
    return len(IMAGE_TYPES), label, "SatDump composite" # a type that isn't in the list yet


def save_images(folder, out_dir, url):
    """Saves one jpg per image type. SatDump makes up to 4 versions of each: the geometrically
    corrected one with a map overlay is used if it exists. Returns (list for the page, lines in the image)."""
    versions = {}
    for path in usable_images(folder):
        kind = re.sub(r"(_corrected)?(_map)?$", "", path.stem)
        score = ("_corrected" in path.stem) * 2 + path.stem.endswith("_map")
        if kind not in versions or score > versions[kind][0]:
            versions[kind] = (score, path)

    images, lines = [], 0
    out_dir.mkdir(parents=True, exist_ok=True)
    for kind, (_, path) in sorted(versions.items(), key=lambda item: (label_for(item[0])[0], item[0])):
        _, label, note = label_for(kind)
        with Image.open(path) as im:
            lines = max(lines, im.height)
            im = im.convert("RGB")
            im.thumbnail((IMAGE_SIZE, IMAGE_SIZE))
        name = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") + ".jpg"
        im.save(out_dir / name, quality=78, progressive=True)
        images.append({"src": f"{url}/{name}", "label": label, "note": note})
    return images, lines


def save_downloads(folder, readings, out_dir, url):
    """SatDump log, all readings as CSV and the output of analyse_pass.py. Returns the list for the page."""
    out_dir.mkdir(parents=True, exist_ok=True)
    log = "".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted(folder.glob("satdump-*.log")))
    (out_dir / "satdump.log").write_text(without_paths(log), encoding="utf-8")

    with open(out_dir / "readings.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time_utc", "snr_db", "synced", "ber", "gain_db", "elevation_deg", "azimuth_deg", "range_km", "range_rate_km_s", "expected_snr_db"])
        for r in readings:
            writer.writerow([iso(r["time"]), r["snr"], r["synced"], r["ber"], r["gain"], round(float(r["elevation"]), 2), round(float(r["azimuth"]), 2),
                             round(float(r["range_km"]), 1), round(float(r["range_rate"]), 4), round(float(r["expected"]), 2)])

    notes = {"satdump.log": "Everything SatDump printed during the pass",
             "readings.csv": "SNR, bit errors, position and expected SNR every 10 s"}
    if (folder / "analysis.txt").exists():
        text = (folder / "analysis.txt").read_text(encoding="utf-8", errors="replace")
        (out_dir / "analysis.txt").write_text(without_paths(text), encoding="utf-8")
        notes["analysis.txt"] = "Output of my link budget analysis"
    return [{"href": f"{url}/{name}", "name": name, "note": note, "kb": max(1, round((out_dir / name).stat().st_size / 1024))}
            for name, note in notes.items()]


def make_page(folder, config, sat_cfg=None, place=None):
    """Writes all files for the page of one pass and returns its data (dict), or None if the pass had no lock.
    sat_cfg is the satellite from config.toml (None: look it up from the TLE in the folder).
    place is a name from track.SITES (None: the station in config.toml)."""
    folder, site = Path(folder), config["paths"]["site"]
    readings = [r for log in sorted(folder.glob("satdump-*.log")) for r in parse_log(log)]
    locked = filter_readings(readings) # synced, at the gain used for most of the pass
    if not locked:
        return None

    # satellite: the TLE of that day if SatDump saved it, else the cached one
    ts = load.timescale()
    tle = tle_from_pass(folder)
    if sat_cfg is None:
        norad = int(tle["norad"]) if tle else track.CATNR
        sat_cfg = next(s for s in config["satellites"] if s["norad_id"] == norad)
    if tle and int(tle["norad"]) == sat_cfg["norad_id"]:
        sat = EarthSatellite(tle["line1"], tle["line2"], tle["name"], ts)
    else:
        sat = track.load_satellite(sat_cfg["norad_id"], cache_dir=config["tle"]["cache_dir"])

    station = config["station"]
    if place:
        observer, station_name = track.make_observer(*track.SITES[place]), place.capitalize()
    else:
        observer, station_name = track.make_observer(station["latitude_deg"], station["longitude_deg"], station["altitude_m"]), station["name"]
    difference = sat - observer

    # the pass: the one that was up at the middle of the lock
    middle = locked[len(locked) // 2]["time"]
    _, sat_passes = track.find_passes(difference, ts, ts.from_datetime(middle - timedelta(minutes=30)), 1)
    rise, set_ = next(p for p in sat_passes if p[0].utc_datetime() <= middle <= p[1].utc_datetime())
    t_max, el_max = track.max_elevation(difference, ts, rise, set_, step_s=1)
    alt, az, _ = difference.at(ts.linspace(rise, set_, TRACK_POINTS)).altaz()
    below = sat.at(t_max).subpoint()

    # position and expected SNR for every reading while the satellite was up
    freq_hz = sat_cfg["frequency_hz"]
    readings = [r for r in add_geometry(readings, sat, observer) if r["elevation"] > 0]
    for r in readings:
        r["expected"] = LINK_C_DB - fspl_db(r["range_km"], freq_hz)
    C = fit_and_residuals(locked, freq_hz) # C fitted to this pass only
    kept = {id(r) for r in locked}
    synced = [r for r in readings if r["synced"]]
    _, _, closest = difference.at(t_max).altaz()

    name = page_id(folder)
    images, lines = save_images(folder, site / "images" / "passes" / name, f"images/passes/{name}")
    downloads = save_downloads(folder, readings, site / "downloads" / name, f"downloads/{name}")

    page = {
        "id": name,
        "satellite": sat_cfg["name"],
        "station": station_name,
        "aos": iso(rise.utc_datetime()),
        "los": iso(set_.utc_datetime()),
        "t_max": iso(t_max.utc_datetime()),
        "max_elevation": round(float(el_max), 1),
        "lock_s": int((synced[-1]["time"] - synced[0]["time"]).total_seconds()),
        "peak_snr_db": round(max(r["snr"] for r in synced), 1),
        "expected_snr_db": round(float(LINK_C_DB - fspl_db(closest.km, freq_hz)), 1),
        "c_db": round(float(C), 1),
        "min_range_km": round(float(closest.km)),
        "sub_point": [round(float(below.latitude.degrees), 1), round(float(below.longitude.degrees), 1)],
        "tle_age_days": round(abs(float(t_max - sat.epoch)), 1),
        "frequency_hz": freq_hz,
        "gain_db": locked[0]["gain"],
        "antenna": ANTENNA,
        "receiver": RECEIVER,
        "image_lines": lines,
        "decoded_mb": round(sum(f.stat().st_size for f in folder.glob("*.cadu")) / 1e6, 1),
        "track": [[round(float(a), 1), round(max(0.0, float(e)), 1)] for a, e in zip(az.degrees, alt.degrees)],
        "readings": [{"t": iso(r["time"]), "snr": round(r["snr"], 2), "lock": bool(r["synced"]), "ber": r["ber"],
                      "el": round(float(r["elevation"]), 1), "az": round(float(r["azimuth"]), 1), "km": round(float(r["range_km"])),
                      "rr": round(float(r["range_rate"]), 3), **({"model": round(float(r["expected"]), 2)} if id(r) in kept else {})}
                     for r in readings],
        "images": images,
        "downloads": downloads,
    }
    out = site / "data" / "passes" / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return page


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('usage: python pass_page.py "<pass folder>" [site from track.SITES]')
    page = make_page(Path(sys.argv[1]), load_config(), place=sys.argv[2] if len(sys.argv) > 2 else None)
    if page is None:
        sys.exit("no lock during this pass, so no page")
    print(f"made page {page['id']}: {len(page['images'])} images, lock {page['lock_s']} s")
