"""
Finds the upcoming passes of every enabled satellite in config.toml,
using the pass-finding functions from track.py.
Returns a list of passes (dicts), sorted by AOS, all times in UTC.
"""

from datetime import timedelta

from skyfield.api import load

import track
from config import load_config


def upcoming_passes(config):
    """List of passes above min_elevation_deg in the next lookahead_hours, sorted by AOS.
    Each pass is a dict: name, norad_id, frequency_hz, pipeline, aos, los, t_max, max_elevation.
    Times are UTC.

    Limitation: only compares with the last kept pass. In a chain where A overlaps B and
    B overlaps C, but A and C don't overlap, A can be dropped even though A and C could
    both be recorded. Can't happen with 2 satellites; fix with weighted interval
    scheduling if more satellites are added.
    """
    station = config["station"]
    observer = track.make_observer(station["latitude_deg"], station["longitude_deg"], station["altitude_m"])
    ts = load.timescale()
    t = ts.now()
    hours = config["passes"]["lookahead_hours"]
    min_el = config["passes"]["min_elevation_deg"]

    passes = []
    for sat_cfg in config["satellites"]:
        if not sat_cfg.get("enabled", True): # skip disabled satellites
            continue

        sat = track.load_satellite(sat_cfg["norad_id"], cache_dir=config["tle"]["cache_dir"])
        difference = sat - observer

        _, sat_passes = track.find_passes(difference, ts, t, hours) # complete passes only
        for rise, set_ in sat_passes:
            t_max, el_max = track.max_elevation(difference, ts, rise, set_)
            if el_max < min_el: # too low, skip
                continue

            passes.append({
                "name":          sat_cfg["name"],
                "norad_id":      sat_cfg["norad_id"],
                "frequency_hz":  sat_cfg["frequency_hz"],
                "pipeline":      sat_cfg["pipeline"],
                "aos":           rise.utc_datetime(),    # Skyfield Time -> normal UTC datetime
                "los":           set_.utc_datetime(),
                "t_max":         t_max.utc_datetime(),
                "max_elevation": float(el_max),
            })

    return sorted(passes, key=lambda p: p["aos"]) # time order, both satellites mixed


def recording_window(p, config):
    """Returns(start, end) of the recording for pass p: AOS - start margin to LOS + end margin."""
    start = p["aos"] - timedelta(seconds=config["passes"]["start_margin_s"])
    end = p["los"] + timedelta(seconds=config["passes"]["end_margin_s"])
    return start, end


def remove_overlaps(passes, config):
    """Drops passes whose recording windows overlap, keeping the one with the higher max elevation.
    passes must be sorted by AOS (upcoming_passes() already does this).

    Limitation: only compares with the last kept pass. In a chain where A overlaps B and
    B overlaps C, but A and C don't overlap, A can be dropped even though A and C could
    both be recorded. Can't happen with 2 satellites; fix with weighted interval
    scheduling if more satellites are added.
    """
    kept = []
    for p in passes:
        if kept:
            _, end_last = recording_window(kept[-1], config)
            start_p, _ = recording_window(p, config)
            if start_p < end_last: # windows overlap
                if p["max_elevation"] > kept[-1]["max_elevation"]:
                    kept[-1] = p   # new pass is higher: replace the last kept one
                continue           # otherwise drop the new pass
        kept.append(p)
    return kept


if __name__ == "__main__":
    config = load_config()
    passes = remove_overlaps(upcoming_passes(config), config)

    print(f"{len(passes)} passes above {config['passes']['min_elevation_deg']}° "
          f"in the next {config['passes']['lookahead_hours']} h (UTC):")
    for p in passes:
        print(f"{p['name']:12s}  AOS {p['aos']:%Y-%m-%d %H:%M:%S}  "
              f"LOS {p['los']:%H:%M:%S}  MAX ELEVATION {p['max_elevation']:5.1f}°")