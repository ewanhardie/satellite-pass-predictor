"""
Turns passes into SatDump commands, and runs them at the right time.

python scheduler.py         -> starts the scheduler (dry_run in config.toml decides: print or record)
python scheduler.py --list  -> only prints the SatDump command for every upcoming pass, then stops
"""

import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import load_config
from passes import upcoming_passes, remove_overlaps, recording_window

log = logging.getLogger("scheduler")

SITE_HEARTBEAT = timedelta(hours=1)  # update the website at least this often, so it doesn't show OFFLINE between passes
site_enabled = False                 # set from update_site in config.toml when run() starts
last_site_update = None              # UTC time of the last website update


def output_folder(p, config):
    """Folder for one pass: recordings/<AOS in UTC>_<satellite name>, e.g. 2026-12-20_09-11_METEOR-M2_3"""
    name = p["name"].replace(" ", "_")
    return config["paths"]["recordings"] / f"{p['aos']:%Y-%m-%d_%H-%M}_{name}"


def build_command(p, config, now=None):
    """SatDump command for pass p, as a list (ready for subprocess.run).

    The timeout runs from now (or the window start, if that is later) to the window end,
    so a pass that has already started still gets the right recording length.
    """
    now = now or datetime.now(timezone.utc)
    start, end = recording_window(p, config)
    timeout_s = int((end - max(start, now)).total_seconds())
    sdr = config["sdr"]

    cmd = [
        str(config["paths"]["satdump_exe"]),
        "live",
        p["pipeline"],
        str(output_folder(p, config)),
        "--source",     sdr["source"],
        "--samplerate", str(int(sdr["samplerate_hz"])),   # 1.024e6 -> "1024000"
        "--frequency",  str(int(p["frequency_hz"])),      # 137.9e6 -> "137900000"
        "--gain",       str(sdr["gain_db"]),
        "--timeout",    str(timeout_s),
    ]
    if sdr["bias_tee"]:
        cmd.append("--bias") # only powers an LNA through the coax when asked for
    return cmd


def now_utc():
    return datetime.now(timezone.utc)


def setup_logging(config):
    """Log to the console AND to logs/scheduler.log, with UTC timestamps."""
    config["paths"]["logs"].mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s UTC  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    formatter.converter = time.gmtime # timestamps in UTC, like everything else

    for handler in (logging.StreamHandler(), logging.FileHandler(config["paths"]["logs"] / "scheduler.log")):
        handler.setFormatter(formatter)
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def sleep_until(t):
    """Sleep until UTC datetime t, in chunks of max 60 s (Ctrl+C reacts fast, and a laptop
    waking from sleep doesn't oversleep, because the remaining time is re-checked every chunk).
    Every chunk also checks if the website is due its hourly heartbeat update."""
    while True:
        if site_enabled and now_utc() - last_site_update > SITE_HEARTBEAT:
            update_site("heartbeat")
        remaining = (t - now_utc()).total_seconds()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 60))


def record(p, config):
    """Record one pass: print the command (dry run) or run SatDump, with its output saved
    to satdump-live.log inside the pass folder. Afterwards the pass is analysed automatically."""
    cmd = build_command(p, config, now=now_utc())

    if config["scheduler"]["dry_run"]:
        log.info(f"DRY RUN  {subprocess.list2cmdline(cmd)}")
        return

    folder = output_folder(p, config)
    folder.mkdir(parents=True, exist_ok=True)
    timeout_s = int(cmd[cmd.index("--timeout") + 1])

    log.info(f"RECORDING {p['name']} for {timeout_s} s -> {folder.name}")
    try:
        with open(folder / "satdump-live.log", "w") as f: # name matches analyse_pass.find_log() ("satdump-*.log")
            result = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                                    timeout=timeout_s + 120) # safety net: kill SatDump if it hangs 2 min past its own timeout
        log.info(f"DONE     {p['name']} (SatDump exit code {result.returncode})")
    except subprocess.TimeoutExpired:
        log.error(f"SatDump did not stop by itself for {p['name']}, killed it")
    except OSError as e:
        log.error(f"could not start SatDump for {p['name']} ({e})")
        return # nothing recorded, so nothing to analyse

    analyse(p, folder)
    if site_enabled:
        update_site(f"after {p['name']}")


def analyse(p, folder):
    """Runs analyse_pass.py on the pass folder (as a separate process, so a crash in the analysis
    can't stop the scheduler). Its full output goes to analysis.txt in the pass folder,
    a one-line summary to the scheduler log."""
    script = Path(__file__).parent / "analyse_pass.py"
    env = dict(os.environ, MPLBACKEND="Agg", PYTHONIOENCODING="utf-8") # Agg: save plots without a screen (the Pi has none)

    try:
        result = subprocess.run([sys.executable, str(script), str(folder)], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", env=env, timeout=600)
    except subprocess.TimeoutExpired:
        log.error(f"ANALYSIS {p['name']} took longer than 10 min, stopped it")
        return

    (folder / "analysis.txt").write_text(result.stdout + result.stderr, encoding="utf-8")

    if result.returncode == 0: # pick the two summary lines out of analyse_pass.py's output
        lines = result.stdout.splitlines()
        counts = next((l for l in lines if "kept for link budget" in l), "")
        fit = next((l for l in lines if l.startswith("Fitted C")), "")
        log.info(f"ANALYSED {p['name']}: {counts}; {fit}")
    else: # e.g. no lock, or no SatDump log: the last line of the output says why
        reason = (result.stderr.strip() or result.stdout.strip() or "no output").splitlines()[-1]
        log.warning(f"ANALYSIS {p['name']} failed: {reason}")


def update_site(reason):
    """Runs generate_site.py (as a separate process, like analyse(), so a crash in the site code
    can't stop the scheduler). It rebuilds the website's data and pushes it to GitHub Pages.
    reason only goes in the log, e.g. "after METEOR-M2 3" or "heartbeat"."""
    global last_site_update
    last_site_update = now_utc() # set before running, so a failing update isn't retried every minute
    script = Path(__file__).parent / "generate_site.py"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    try:
        result = subprocess.run([sys.executable, str(script)], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    except subprocess.TimeoutExpired:
        log.error("SITE     generate_site.py took longer than 5 min, stopped it")
        return

    if result.returncode == 0:
        log.info(f"SITE     updated ({reason})")
    else: # e.g. no internet for git push: the last line of the output says why
        error = (result.stderr.strip() or result.stdout.strip() or "no output").splitlines()[-1]
        log.warning(f"SITE     update failed ({reason}): {error}")


def handle_passes(passes, config, stop_at):
    """Go through the passes in time order: skip finished ones, sleep until each window starts,
    record. Returns early at stop_at so the pass list can be refreshed."""
    for p in passes:
        start, end = recording_window(p, config)

        if end <= now_utc():
            log.info(f"SKIP     {p['name']} {p['aos']:%H:%M} (window already over)")
            continue
        if start >= stop_at:
            return # next pass is after the refresh moment: get a fresh list first

        log.info(f"NEXT     {p['name']}  record {start:%Y-%m-%d %H:%M:%S} -> {end:%H:%M:%S}  "
                 f"(MAX ELEVATION {p['max_elevation']:.1f}°)")
        sleep_until(start)
        record(p, config)


def run(config):
    """Main loop: get passes, handle them, refresh every refresh_hours (new TLEs + new pass list)."""
    global site_enabled
    refresh = timedelta(hours=config["tle"]["refresh_hours"])
    site_enabled = config["scheduler"]["update_site"]
    log.info(f"scheduler started (dry_run = {config['scheduler']['dry_run']}, update_site = {site_enabled})")
    if site_enabled:
        update_site("scheduler started") # fresh pass list and status on the website straight away

    while True:
        stop_at = now_utc() + refresh
        try:
            passes = remove_overlaps(upcoming_passes(config), config)
        except RuntimeError as e: # no TLE (e.g. internet down and no cache): try again later
            log.error(f"could not get passes ({e}), retrying in 10 min")
            sleep_until(now_utc() + timedelta(minutes=10))
            continue

        log.info(f"{len(passes)} passes in the next {config['passes']['lookahead_hours']} h")
        handle_passes(passes, config, stop_at)
        sleep_until(stop_at) # nothing left before the refresh moment: wait for it


if __name__ == "__main__":
    config = load_config()

    if "--list" in sys.argv: # preview: what would be recorded, and with which command
        passes = remove_overlaps(upcoming_passes(config), config)
        for p in passes:
            start, end = recording_window(p, config)
            print(f"{p['name']}  record {start:%Y-%m-%d %H:%M:%S} -> {end:%H:%M:%S} UTC  (MAX ELEVATION {p['max_elevation']:.1f}°)")
            print("  " + subprocess.list2cmdline(build_command(p, config, now=start)) + "\n")
        sys.exit()

    setup_logging(config)
    try:
        run(config)
    except KeyboardInterrupt:
        log.info("stopped by user (Ctrl+C)")