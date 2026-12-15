import re
import sys
from datetime import datetime, timezone
from collections import Counter
from skyfield.api import load

import numpy as np
import track

# one pattern per line type. SatDump log lines awlays start with a timestamp "[HH:MM:SS - DD/MM/YYYY]"
TIME = r"\[(\d{2}:\d{2}:\d{2} - \d{2}/\d{2}/\d{4})\]" # regex used to describe a regular expression so that it can be found
SNR_LINE = re.compile(TIME + r".*SNR : ([\d.]+)dB") 
SYNC_LINE = re.compile(TIME + r".*Viterbi : (\w+) BER : ([\d.]+)")
GAIN_LINE = re.compile(TIME + r".*Set RTL-SDR Gain to ([\d.]+)")

c = 299792458 # speed of light in m/s
FREQ_HZ = 137.9e6 # downlink frequency


def parse_time(text):
    """Turns a SatDump log timestamp ("09:58:20 - 14/12/2026") into a UTC datetime in proper format"""

    return datetime.strptime(text, "%H:%M:%S - %d/%m/%Y").replace(tzinfo=timezone.utc)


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

def fit_and_residuals(readings):
    """SNR + FSPL = constant. Fit constant C in SNR = C - FSPL, assigning model and residual to each reading"""

    for r in readings:
        r["fspl"] = fspl_db(r["range_km"], FREQ_HZ) # calculate FSPL for every reading
    C = np.mean([r["snr"] + r["fspl"] for r in readings]) # average of snr + fspl over all readings
    for r in readings:
        r["model"] = C - r["fspl"] # SNR expected from path loss alone
        r["residual"] = r["snr"] - r["model"] # measured minus expected (negative means worse than expected)
    return C

if __name__ == "__main__": # runs only if file was started directly
    readings = parse_log(sys.argv[1]) # takes log path in command line (with path adress in double quotes)
    synced = [r for r in readings if r["synced"]]
    kept = filter_readings(readings)
    print(f"{len(readings)} readings, {len(synced)} synced, {len(kept)} kept for link budget analysis\n") # summary on one line

    sat = track.load_satellite(track.CATNR)
    observer = track.make_observer()
    add_geometry(kept, sat, observer)
    C = fit_and_residuals(kept)
    print(f"Fitted C = SNR + FSPL = {C:.1f} dB\n")

    print(f"{'TIME (UTC)':>10}  {'SNR (dB)':>8}  {'ELEV (deg)':>10}  {'AZ (deg)':>8}  {'RANGE (km)':>10}  {'MODEL (dB)':>10}  {'RESID (dB)':>10}") # table header
    print("-" * 78) # line under the header
    for r in kept: # shows every kept reading with geometry, one row each
        print(f'{r["time"].strftime("%H:%M:%S"):>10}  {r["snr"]:8.1f}  {r["elevation"]:10.1f}  {r["azimuth"]:8.1f}  {r["range_km"]:10.0f}  {r["model"]:10.1f}  {r["residual"]:+10.1f}')