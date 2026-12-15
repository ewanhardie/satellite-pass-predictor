import re
import sys
from datetime import datetime, timezone

import numpy as np
import track

# one pattern per line type. SatDump log lines awlays start with a timestamp "[HH:MM:SS - DD/MM/YYYY]"
TIME = r"\[(\d{2}:\d{2}:\d{2} - \d{2}/\d{2}/\d{4})\]" # regex used to describe a regular expression so that it can be found
SNR_LINE = re.compile(TIME + r".*SNR : ([\d.]+)dB") 
SYNC_LINE = re.compile(TIME + r".*Viterbi : (\w+) BER : ([\d.]+)")
GAIN_LINE = re.compile(TIME + r".*Set RTL-SDR Gain to ([\d.]+)")


def parse_time(text):
    """Turns a SatDump log timestamp ("09:58:20 - 14/12/2026") into a UTC datetime in proper format"""

    return datetime.strptime(text, "%H:%M:%S - %d/%m/%Y").replace(tzinfo=timezone.utc)


def parse_log(log_path):
    """This function parses the log of a recorded pass, returning one reading per SNR line.
    Each reading is a python dict (key, value) with: (time, UTC datetime); (snr, dB), gain (dB); (synced, True/False); (ber, bit error rate)"""

    readings = [] # list of readings (one dict each)
    current_gain = None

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
                    "synced": None,   # filled in by the Viterbi line that follows (boolean type)
                    "ber": None,
                })
                continue

            if SYNC_LINE.search(line) and readings: # check if line is a sync reading and readings is not empty (prevents Viterbi line showing up before any snr line, then there would be no reading to fill in)
                readings[-1]["synced"] = SYNC_LINE.search(line).group(2) == "SYNCED" # check if the group(2) value reads SYNCED, and set the last appended reading to True/False
                readings[-1]["ber"] = float(SYNC_LINE.search(line).group(3)) # set the last appended ber reading to group(3) value
    return readings

def filter_readings(readings):
    """Returns only the readings that can be trusted for the link budget (readings that are synced)"""
    synced = [r for r in readings if r["synced"]] # new list with only synced readings
    gains = [r["gain"] for r in synced] # new list with gains with synced readins
    return synced

if __name__ == "__main__": # runs only if file was started directly
    readings = parse_log(sys.argv[1]) # takes log path in command line (with path adress in double quotes)
    synced = [r for r in readings if r["synced"]]
    print(len(readings), "readings,", len(synced), "synced") # prints number of readings and synced