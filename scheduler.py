"""
Turns passes into SatDump commands, and runs them at the right time.

python scheduler.py         -> prints the SatDump command for every upcoming pass (runs nothing)
python scheduler.py --run   -> starts the scheduler loop (dry_run in config.toml decides: print or record)
python scheduler.py --test  -> scheduler loop on two fake passes starting in a few minutes
"""

import logging
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from config import load_config
from passes import upcoming_passes, remove_overlaps, recording_window

log = logging.getLogger("scheduler")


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
    waking from sleep doesn't oversleep, because the remaining time is re-checked every chunk)."""
    while True:
        remaining = (t - now_utc()).total_seconds()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 60))


def record(p, config):
    """Record one pass: print the command (dry run) or run SatDump, with its output saved
    to satdump-live.log inside the pass folder."""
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
    refresh = timedelta(hours=config["tle"]["refresh_hours"])
    log.info(f"scheduler started (dry_run = {config['scheduler']['dry_run']})")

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


def fake_passes(config):
    """Two 1-minute passes: AOS in 3 and 8 min. With the margins from config.toml
    the first window starts right away-ish and the windows don't overlap."""
    t0 = now_utc().replace(microsecond=0)
    sat = next(s for s in config["satellites"] if s.get("enabled", True))
    def fake(aos_min):
        return {"name": f"FAKE {sat['name']}", "norad_id": sat["norad_id"],
                "frequency_hz": sat["frequency_hz"], "pipeline": sat["pipeline"],
                "aos": t0 + timedelta(minutes=aos_min), "los": t0 + timedelta(minutes=aos_min + 1),
                "t_max": t0 + timedelta(minutes=aos_min, seconds=30), "max_elevation": 45.0}
    return [fake(3), fake(8)]



if __name__ == "__main__":
    config = load_config()

    if "--run" in sys.argv or "--test" in sys.argv:
        setup_logging(config)
        try:
            if "--test" in sys.argv:
                log.info("TEST MODE: two fake passes")
                handle_passes(fake_passes(config), config, stop_at=now_utc() + timedelta(hours=1))
                log.info("test finished")
            else:
                run(config)
        except KeyboardInterrupt:
            log.info("stopped by user (Ctrl+C)")
        sys.exit()

    passes = remove_overlaps(upcoming_passes(config), config)
    for p in passes:
        start, end = recording_window(p, config)
        print(f"{p['name']}  record {start:%Y-%m-%d %H:%M:%S} -> {end:%H:%M:%S} UTC  (MAX ELEVATION {p['max_elevation']:.1f}°)")
        print("  " + subprocess.list2cmdline(build_command(p, config, now=start)) + "\n")