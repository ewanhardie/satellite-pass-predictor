# Compares track.py RISE/SET times against Skyfield's find_events()
#
# USAGE:
# python validate.py        # uses TOLERANCE_S from track.py
# python validate.py 0.01   # try a difference bisection tolerance (in seconds)

import sys
from skyfield.api import load
import track # track.py

def skyfield_crossings(sat, observer, t0, t1):
    """Rises and sets from Skyfield's built-in find_events(), as (event, Time)."""
    t_events, codes = sat.find_events(observer, t0, t1, altitude_degrees=0.0)
    names = {0: "RISE", 2: "SET"}  # code 1 = culmination, skipped for now
    return [(names[code], t_ev) for t_ev, code in zip(t_events, codes) if code in names]

def main():
    tolerance_s = float(sys.argv[1]) if len(sys.argv) > 1 else track.TOLERANCE_S # sys.argv[1] takes parameter from command line after validation.py

    try:
        sat = track.load_satellite(track.CATNR) # take satellite using track.py load_satellite()
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    ts = load.timescale()
    t = ts.now()

    observer = track.make_observer()
    difference = sat - observer
    times = track.sample_times(ts, t, track.WINDOW_HOURS, track.STEP_MINUTES)

    mine = track.find_crossings(difference, times, tolerance_s) # crossings determined from track.py
    ref = skyfield_crossings(sat, observer, times[0], times[-1]) # reference crossings from skyfield

    print(f"Validation against find_events() (tolerance: {tolerance_s} s)\n")

    if len(mine) != len(ref): # checks whether crossing count is the same
        print(f"WARNING: count mismatch: mine={len(mine)}, skyfield={len(ref)}")

    diffs = [] # difference in event times
    for (my_name, my_t), (sk_name, sk_t) in zip(mine, ref): # returns [(RISE, TIME), (REF_RISE, REF_TIME)] per step
        diff_s = (my_t - sk_t) * track.SECONDS_PER_DAY # my_t from track.py, sk_t from Skyfield
        diffs.append(abs(diff_s)) # appends the absolute difference in seconds to the list of differences
        flag = "" if my_name == sk_name else "  <-- event type mismatch!" # checks whether event is actually the same type
        print(f"{my_name:4s}  track.py {my_t.utc_iso(places=2)}  "
              f"skyfield {sk_t.utc_iso(places=2)}  diff {diff_s:+.2f} s{flag}")

    if diffs:
        print(f"\nLargest difference: {max(diffs):.2f} s over {len(diffs)} events") # prints largest differnence

# only run main() when this file is run directly, not when it is imported
if __name__ == "__main__":
    main()