import re
import sys
from datetime import datetime, timezone
from collections import Counter
from skyfield.api import load, EarthSatellite
import glob
import shutil
import os
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

import numpy as np
import cbor2
import track
from config import load_config

# one pattern per line type. SatDump log lines awlays start with a timestamp "[HH:MM:SS - DD/MM/YYYY]"
TIME = r"\[(\d{2}:\d{2}:\d{2} - \d{2}/\d{2}/\d{4})\]" # regex used to describe a regular expression so that it can be found
SNR_LINE = re.compile(TIME + r".*SNR : ([\d.]+)dB") 
SYNC_LINE = re.compile(TIME + r".*Viterbi : (\w+) BER : ([\d.]+)")
GAIN_LINE = re.compile(TIME + r".*Set RTL-SDR Gain to ([\d.]+)")

c = 299792458 # speed of light in m/s
DEFAULT_FREQ_HZ = 137.9e6 # downlink frequency, only used if the pass's satellite is not in config.toml
SATDUMP_LOG_DIR = os.path.join(os.environ["APPDATA"], "satdump") if "APPDATA" in os.environ else os.path.expanduser("~/.config/satdump") # where SatDump writes its logs (different for Windows/Linux)


def parse_time(text):
    """Turns a SatDump log timestamp ("09:58:20 - 14/12/2026") into a UTC datetime in proper format"""

    return datetime.strptime(text, "%H:%M:%S - %d/%m/%Y").replace(tzinfo=timezone.utc)

def find_log(pass_folder):
    """Returns the path of the SatDump log for this pass. Looks in the pass folder first; if it isn't there,
    searches SatDump's own log folder for the log that created this pass folder and copies it in."""

    pass_folder = os.path.normpath(pass_folder) # removes a trailing slash, so basename below works
    logs_here = glob.glob(os.path.join(pass_folder, "satdump-*.log")) # logs already in the pass folder
    if len(logs_here) == 1: # check for log in the pass folder
        return logs_here[0]
    if len(logs_here) > 1: # case where there are more than 1 logs in the folder
        sys.exit(f"More than one SatDump log in {pass_folder}: {logs_here}. Keep only the one for this pass.")

    folder_name = os.path.basename(pass_folder) # e.g. "2026-12-15_09-25_meteor_m2-x_lrpt_137.9 MHz"
    for log in glob.glob(os.path.join(SATDUMP_LOG_DIR, "satdump-*.log")): # every log SatDump still has
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "Generated folder name" in line and folder_name in line: # this log created the pass folder
                    copy = shutil.copy2(log, pass_folder) # archive it in the pass folder (SatDump deletes logs after 3 days)
                    print(f"Copied {os.path.basename(log)} from SatDump's log folder into the pass folder\n")
                    return copy
    sys.exit(f"No SatDump log found for {folder_name} in {SATDUMP_LOG_DIR}. SatDump deletes logs after 3 days.")

def load_satellite_from_pass(pass_folder):
    """Returns the satellite object from the TLE that SatDump saved in the pass folder (product.cbor).

    This is the satellite that was actually received, with the orbit as known on that day.
    Falls back to track.CATNR with a current TLE if no product.cbor in the folder holds a TLE.
    """
    for product in glob.glob(os.path.join(pass_folder, "*", "product.cbor")): # product.cbor sits in an instrument subfolder, e.g. MSU-MR
        with open(product, "rb") as f:
            data = cbor2.load(f)
        tle = data.get("tle") # missing when SatDump had no TLEs (e.g. no internet before the pass)
        if tle:
            sat = EarthSatellite(tle["line1"], tle["line2"], tle["name"], load.timescale())
            print(f"Satellite from product.cbor: {tle['name']} (NORAD {tle['norad']}), TLE epoch {sat.epoch.utc_strftime('%Y-%m-%d %H:%M')} UTC\n")
            return sat

    print(f"WARNING: no TLE found in product.cbor, using current TLE of default satellite {track.CATNR} instead\n")
    return track.load_satellite(track.CATNR)

def parse_log(log_path):
    """This function parses the log of a recorded pass, returning one reading per SNR line.
    Each reading is a python dict (key, value) with: (time, UTC datetime); (snr, dB), gain (dB); (synced, True/False); (ber, bit error rate)"""

    readings = [] # list of readings (one dict each)
    current_gain = None
    pending_sync = None # holds a Viterbi line (=synced status) that arrived before its SNR line (the two are written by different threads, so the order can swap)

    with open(log_path, encoding="utf-8") as f: # opens the log file for reading
        for line in f: # one line of the file at a time is checked
            if GAIN_LINE.search(line): # check if line is a gain reading
                current_gain = float(GAIN_LINE.search(line).group(2)) # group(2) takes the value in the second pair of brackets in GAIN_LINE
                continue

            if SNR_LINE.search(line): # check if line is a snr reading
                readings.append({
                    "time": parse_time(SNR_LINE.search(line).group(1)), # group(1) takes the value in the first pair of brackets in SNR_LINE (time)
                    "snr": float(SNR_LINE.search(line).group(2)), # group(2) then takes the snr value
                    "gain": current_gain,
                    "synced": None,   # filled in by the Viterbi line with the same timestamp (boolean type)
                    "ber": None,
                })
                if pending_sync and pending_sync["time"] == readings[-1]["time"]: # the Viterbi line for this second came first, so use it now
                    readings[-1]["synced"] = pending_sync["synced"]
                    readings[-1]["ber"] = pending_sync["ber"]
                pending_sync = None
                continue

            if SYNC_LINE.search(line): # check if line is a sync reading
                sync_time = parse_time(SYNC_LINE.search(line).group(1)) # timestamp of this Viterbi line
                synced = SYNC_LINE.search(line).group(2) == "SYNCED" # check if the group(2) value reads SYNCED (True/False)
                ber = float(SYNC_LINE.search(line).group(3)) # group(3) is the ber value
                if readings and readings[-1]["time"] == sync_time: # normal case: the SNR line with the same timestamp came first
                    readings[-1]["synced"] = synced # set the last appended sycned reading to True/False
                    readings[-1]["ber"] = ber # set the last appended ber reading
                else: # the SNR line for this second hasn't arrived yet, so keep the values until it does
                    pending_sync = {"time": sync_time, "synced": synced, "ber": ber}
    return readings

def filter_readings(readings):
    """Returns only the readings that can be trusted for the link budget (readings that are synced)"""

    synced = [r for r in readings if r["synced"]] # new list with only synced readings
    if not synced: # no lock at all during the pass: nothing to analyse
        return []
    gains = [r["gain"] for r in synced] # new list with gains with synced readins
    main_gain = Counter(gains).most_common(1)[0][0] # most common gain among synced readings
    readings_at_main_gain = [r for r in synced if r["gain"] == main_gain] # only readings at the most common gain
    return readings_at_main_gain

def add_geometry(readings, sat, observer):
    """Adds satellite elevation (deg), azimuth (deg), range (km) and range rate (km/s) to each reading."""

    ts = load.timescale()        # Skyfield timescale
    difference = sat - observer  # satellite position relative to the ground station (same as in track.py's main)
    for r in readings:
        t = ts.from_datetime(r["time"])  # turn the UTC datetime into Skyfield time
        elev, az, dist_km, range_rate = track.current_position(difference, t, observer)
        r["elevation"] = elev
        r["azimuth"] = az
        r["range_km"] = dist_km
        r["range_rate"] = range_rate
    return readings

def fspl_db(range_km, freq_hz):
    """Returns free-space path loss (dB) over a distance range_km at frequency freq_hz."""

    wavelength = c / freq_hz
    d = range_km * 1000.0 # km to metres
    return 20 * np.log10(4 * np.pi * d / wavelength) # FSPL formula

def frequency_for(sat, config):
    """Downlink frequency (Hz) of this satellite, looked up by NORAD number in config.toml."""

    norad = sat.model.satnum # NORAD number of the satellite from its TLE
    for s in config["satellites"]:
        if s["norad_id"] == norad:
            return s["frequency_hz"]
    print(f"WARNING: NORAD {norad} not in config.toml, using {DEFAULT_FREQ_HZ / 1e6} MHz\n")
    return DEFAULT_FREQ_HZ

def fit_and_residuals(readings, freq_hz):
    """SNR + FSPL = constant. Fit constant C in SNR = C - FSPL, assigning model and residual to each reading"""

    for r in readings:
        r["fspl"] = fspl_db(r["range_km"], freq_hz) # calculate FSPL for every reading
    C = np.mean([r["snr"] + r["fspl"] for r in readings]) # average of snr + fspl over all readings
    for r in readings:
        r["model"] = C - r["fspl"] # SNR expected from path loss alone
        r["residual"] = r["snr"] - r["model"] # measured minus expected (negative means worse than expected)
    return C

def make_plots(readings, C, out_path):
    """Generates plots measured SNR against the FSPL model over time, and the residual against elevation. Saves figure to out_path."""

    times = [r["time"] for r in readings]
    snr = [r["snr"] for r in readings]
    model = [r["model"] for r in readings]
    top = max(readings, key=lambda r: r["elevation"]) # highest kept reading (closest approach, if the lock covered it)
    rising = [r for r in readings if r["time"] <= top["time"]] # first half of the pass (up to the highest point)
    setting = [r for r in readings if r["time"] > top["time"]] # second half of the pass (after the highest point)
    rise_dir = track.compass(rising[0]["azimuth"]) if rising else "-" # direction of the first kept reading
    set_dir = track.compass(setting[-1]["azimuth"]) if setting else "-" # direction of the last kept reading

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 8))

    # plot 1: SNR over the pass, measured vs model
    ax1.plot(times, snr, "o", label="Measured SNR (SatDump)")
    ax1.plot(times, model, "-", label=f"FSPL model (C = {C:.1f} dB)")
    ax1.axvline(top["time"], color="grey", linestyle="--", label=f'Highest point in data ({top["elevation"]:.0f}°)')
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=timezone.utc))
    ax1.set_xlabel("Time (UTC)")
    ax1.set_ylabel("SNR (dB)")
    ax1.set_title(f'Pass of {times[0].strftime("%d %b %Y")}: measured SNR vs free-space path loss')
    ax1.grid(alpha=0.3)
    ax1.legend()

    # plot 2: residual vs elevation, split into the half before and after the highest point
    ax2.plot([r["elevation"] for r in rising], [r["residual"] for r in rising], "o", label=f"Rising half (from {rise_dir})")
    ax2.plot([r["elevation"] for r in setting], [r["residual"] for r in setting], "s", label=f"Setting half (towards {set_dir})")
    ax2.axhline(0, color="grey", linestyle="--") # zero line: exactly as the model predicts
    ax2.set_xlabel("Elevation (deg)")
    ax2.set_ylabel("Residual: measured - model (dB)")
    ax2.set_title("Residual vs elevation")
    ax2.grid(alpha=0.3)
    ax2.legend()

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    print(f"Plot saved to {out_path}")

def make_sky_map(readings, no_lock, out_path):
    """Polar sky plot of the pass: each kept reading at its azimuth and elevation, coloured by its residual,
    and each reading where the satellite was up but there was no lock as a grey dot. Saves the figure to out_path."""
    theta = np.radians([r["azimuth"] for r in readings]) # polar plot angle = azimuth, in rad
    radius = [90 - r["elevation"] for r in readings]     # polar plot radius = 90 - elevation (zenith in the centre)
    resid = [r["residual"] for r in readings]
    limit = max(abs(x) for x in resid) # same range above and below 0, so 0 is always the middle colour

    fig, ax = plt.subplots(subplot_kw={"projection": "polar"}, figsize=(7, 7)) # polar plot projection (same set-up as skyplot.py)
    ax.set_theta_zero_location("N")     # north at the top
    ax.set_theta_direction(-1)          # azimuth runs clockwise
    ax.set_rlim(0, 90)                  # radius between 0 and 90deg
    ax.set_thetagrids(range(0, 360, 45), ["N", "NE", "E", "SE", "S", "SW", "W", "NW"])
    ax.set_rticks([30, 60, 90])
    ax.set_yticklabels(["60°", "30°", "0°"])   # elevation labels
    ax.set_rlabel_position(22.5)               # between N and NE, so they don't overlap the N

    ax.plot(theta, radius, "-", color="grey", linewidth=1, alpha=0.5) # the track itself, thin line underneath the dots
    dots = ax.scatter(theta, radius, c=resid, cmap="RdBu", vmin=-limit, vmax=limit, s=45, edgecolors="black", linewidths=0.3) # red = worse than model, blue = better
    if no_lock: # satellite above the horizon but no lock: observed, but nothing decoded
        ax.plot(np.radians([r["azimuth"] for r in no_lock]), [90 - r["elevation"] for r in no_lock], "o", color="grey", markersize=6, label="Satellite up, no lock")
        ax.legend(loc="lower left", bbox_to_anchor=(-0.1, -0.1), fontsize=9)
    ax.annotate("start", xy=(theta[0], radius[0]), xytext=(8, 0), textcoords="offset points", fontsize=9)
    ax.annotate("end", xy=(theta[-1], radius[-1]), xytext=(8, 0), textcoords="offset points", fontsize=9)

    cbar = fig.colorbar(dots, ax=ax, shrink=0.7, pad=0.08)
    cbar.set_label("Residual: measured - model (dB)")
    ax.set_title(f'Sky map of pass {readings[0]["time"].strftime("%d %b %Y")}: where the signal was better or worse than path loss predicts', fontsize=10, pad=20)

    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"Sky map saved to {out_path}")

if __name__ == "__main__": # runs only if file was started directly
    pass_folder = sys.argv[1] # takes the pass folder in command line (with path adress in double quotes)
    log_path = find_log(pass_folder) # the SatDump log for this pass (copied in from SatDump's log folder if needed)
    readings = parse_log(log_path)    
    synced = [r for r in readings if r["synced"]]
    kept = filter_readings(readings)
    print(f"{len(readings)} readings, {len(synced)} synced, {len(kept)} kept for link budget analysis\n") # summary on one line
    if not kept: # e.g. rain, a low pass or an obstacle: report it instead of crashing
        sys.exit("No synced readings: no lock during this pass, nothing to analyse.")
    gains_used = sorted(set(r["gain"] for r in readings if r["gain"] is not None)) # every gain value that occurs in the log
    if len(gains_used) > 1:
        print(f"WARNING: gain changed during the session {gains_used}; readings at other gains are left out of the analysis\n")

    config = load_config()
    sat = load_satellite_from_pass(pass_folder) # the satellite received in this pass, with that day's TLE
    freq_hz = frequency_for(sat, config)
    if len(sys.argv) > 2: # older pass at another site, e.g. python analyse_pass.py "<folder>" delft
        site = sys.argv[2]
        lat, lon, elevation_m = track.SITES[site]
    else: # default: the station in config.toml, the same one the scheduler predicts passes for
        station = config["station"]
        site = station["name"]
        lat, lon, elevation_m = station["latitude_deg"], station["longitude_deg"], station["altitude_m"]
    observer = track.make_observer(lat, lon, elevation_m)
    print(f"Station: {site} ({lat}, {lon})\n")
    add_geometry(readings, sat, observer) # geometry for every reading, not only the kept ones (kept readings are the same dicts, so they get it too)
    no_lock = [r for r in readings if not r["synced"] and r["elevation"] > 0 and r["gain"] == kept[0]["gain"]] # satellite up, same gain as the kept readings, but no lock
    print(f"{len(no_lock)} no lock readings\n")
    C = fit_and_residuals(kept, freq_hz)
    print(f"Fitted C = SNR + FSPL = {C:.1f} dB\n")

    print(f"{'TIME (UTC)':>10}  {'SNR (dB)':>8}  {'ELEV (deg)':>10}  {'AZ (deg)':>8}  {'RANGE (km)':>10}  {'MODEL (dB)':>10}  {'RESID (dB)':>10}") # table header
    print("-" * 78) # line under the header
    for r in kept: # shows every kept reading with geometry, one row each
        print(f'{r["time"].strftime("%H:%M:%S"):>10}  {r["snr"]:8.1f}  {r["elevation"]:10.1f}  {r["azimuth"]:8.1f}  {r["range_km"]:10.0f}  {r["model"]:10.1f}  {r["residual"]:+10.1f}')
    
    out_path = os.path.join(pass_folder, "link_budget.png") # save in the pass folder
    make_plots(kept, C, out_path)

    sky_path = os.path.join(pass_folder, "sky_map.png") # also save in the pass folder
    make_sky_map(kept, no_lock, sky_path)