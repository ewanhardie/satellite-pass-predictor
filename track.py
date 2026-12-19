#
# SATELLITE PASS PREDICTOR: current position of CelesTrak object catnr and
# its rise & set times according to observer position
#

import os
import sys

import numpy as np
from skyfield.api import load, wgs84, Loader

GREEN = "\033[32m"  # ANSI code: switch text colour to green
RESET = "\033[0m"   # ANSI code: back to the normal colour

# SETTINGS
SITES = {                                   # ground station locations
    "delft":    (52.02, 4.38, 0.0),         # Delftse Hout
    "brussels": (50.846, 4.430, 0.0),       # Sint-Lambrechts-Woluwe
}
SITE = "brussels"                           # which site to use for predictions and pass analysis
LATITUDE, LONGITUDE, ELEVATION_M = SITES[SITE]

CATNR = 57166            # default catalogue number: METEOR-M2 3, 57166. Meteor-M2 4: 59051
MAX_FILE_AGE_DAYS = 1.5  # redownload the TLE file when it is older than this
WINDOW_HOURS = 24        # how far ahead to check for passes
STEP_MINUTES = 1         # coarse sampling step (must be shorter than any pass)
TOLERANCE_S = 1.0        # bisection process stops when the interval is shorter than this (when determining rise/set times)
MIN_MAX_ELEVATION_DEG = 30  # passes whose highest elevation reach above this are marked GOOD

SECONDS_PER_DAY = 86400.0 # pretty obvious I think

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data") # ground-station/data, outside the repo
TLE_DIR = os.path.join(DATA_DIR, "tle")                                            # same folder as cache_dir in config.toml


# FUNCTIONS
def load_satellite(catnr, max_age_days=MAX_FILE_AGE_DAYS, cache_dir=TLE_DIR):
    """load_satellite() returns satellite object data built from TLE.

    Only downloads an updated TLE when the file is missing OR older than MAX_AGE_DAYS.
    If that download fails (e.g. no internet) but an older cached TLE exists, that one is used instead.
    TLE files are kept in cache_dir (created if missing).
    RuntimeError if no valid TLE can be acquired.
    """
    url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={catnr}&FORMAT=tle" # object's CelesTrak catnr URL
    filename = f"tle_{catnr}.txt"
    loader = Loader(cache_dir) # like load, but reads/saves files in cache_dir

    reload_needed = not loader.exists(filename) or loader.days_old(filename) > max_age_days # check for missing file OR MAX_AGE_DAYS exceeded

    try:
        satellites = loader.tle_file(url, filename=filename, reload=reload_needed) # load TLE file
    except OSError as e:
        if not loader.exists(filename): # no download AND no cached copy: nothing to fall back on
            raise RuntimeError(f"could not download TLE for {catnr} ({e})") from e
        print(f"WARNING: could not download TLE for {catnr}, using cached TLE "
              f"(file {loader.days_old(filename):.1f} days old)", file=sys.stderr)
        satellites = loader.tle_file(url, filename=filename, reload=False) # the old file is still usable for a few days

    if not satellites: # check whether satellites is empty
        if os.path.exists(loader.path_to(filename)):
            os.remove(loader.path_to(filename))
        raise RuntimeError(f"no TLE found for catalog number {catnr}, bad cache file removed")

    return satellites[0]


def load_ephemeris():
    """Sun/planet positions (de421.bsp), downloaded once into DATA_DIR."""
    return Loader(DATA_DIR)("de421.bsp")


def make_observer(lat=LATITUDE, lon=LONGITUDE, elevation_m=ELEVATION_M):
    """Groud station position, from SETTINGS unless other values are given."""
    return wgs84.latlon(lat, lon, elevation_m=elevation_m)


def current_position(difference, t, observer):
    """Elevation (deg), azimuth (deg), distance (km) and range rate (km/s) at time t."""
    topocentric = difference.at(t) # gets relative position of satellite at time t through SGP4 (Skyfield) and TLE
    alt, az, distance = topocentric.altaz()
    _, _, _, _, _, range_rate = topocentric.frame_latlon_and_rates(observer) # gets range rate in km/s
    return alt.degrees, az.degrees, distance.km, range_rate.km_per_s


def sample_times(ts, t_start, hours, step_minutes):
    """Time array from t_start to t_start + hours (endpoint included)."""
    year, month, day, hour, minute, second = t_start.utc
    offsets = np.arange(0, hours * 60 + step_minutes, step_minutes)
    return ts.utc(year, month, day, hour, minute + offsets, second)


def bisect_crossing(difference, t_left, t_right, above_left, tolerance_s):
    """Bisect the interval [t_left, t_right] around the 0deg elevation crossing and return its midpoint.

    above_left is boolean for whether the satellite is above the horizon at t_left.
    """
    tolerance_days = tolerance_s / SECONDS_PER_DAY # converts from seconds to days

    while (t_right - t_left) > tolerance_days: # keeps bisecting until the interval length is less than tolerance_days
        t_mid = t_left + (t_right - t_left) / 2.0 # find midpoint
        alt_mid, _, _ = difference.at(t_mid).altaz() # find altitude (=elevation) at midpoint

        if (alt_mid.degrees > 0) == above_left:
            t_left = t_mid   # same sign as the left end means crossing is in right half
        else:
            t_right = t_mid  # sign changed means crossing is in left half

    return t_left + (t_right - t_left) / 2.0


def find_crossings(difference, times, tolerance_s=TOLERANCE_S):
    """Returns a list of (event, Time) for every horizion crossing within times.

    event is either RISE or SET. Coarse sampling fins the one step intervals where the elevation changes sign, bisection then refines each one.
    """
    alt_series, _, _ = difference.at(times).altaz()
    above = alt_series.degrees > 0

    transitions = np.where(above[:-1] != above[1:])[0]

    events = []
    for i in transitions:
        event = "RISE" if above[i + 1] else "SET"
        exact = bisect_crossing(difference, times[i], times[i + 1], above[i], tolerance_s)
        events.append((event, exact))
    return events

def make_passes(events):
    """Turns a list of (event, Time) crossings into a list of (rise_time, set_time) passes.

    Only complete passes are kept: a SET without a preceding RISE at the start,
    or a RISE without a following SET at the end, is skipped, as that does not count as a complete pass.
    """

    passes = []
    for (name_a, t_a), (name_b, t_b) in zip(events, events[1:]): # zips the events so that an event is paired with the event after it
        if name_a == "RISE" and name_b == "SET": # append the pass if a RISE is followed by a SET
            passes.append((t_a, t_b))
    return passes

def find_passes(difference, ts, t_start, hours, step_minutes=STEP_MINUTES):
    """Returns (events, passes) for the next hours: all horizon crossings and the complete (rise, set) passes."""
    times = sample_times(ts, t_start, hours, step_minutes)
    events = find_crossings(difference, times)
    return events, make_passes(events)

def max_elevation(difference, ts, rise, set_, step_s=10):
    """Return (time, elevation_deg) of the highest point between rise and set_."""
    n = int((set_ - rise)*SECONDS_PER_DAY/step_s) + 1 # number of samples for step_s spacing during a pass (samples = gaps + 1)
    times = ts.linspace(rise, set_, n)
    alt, _, _ = difference.at(times).altaz()
    elev_deg = alt.degrees # convert to deg
    i = np.argmax(elev_deg) # index of highest elevation
    return times[i], elev_deg[i] # returns the max elevation and the time it happens in a pass

def sun_elevation(eph, observer, t):
    """Returns the elevation of the sun (in deg) as seen from the observer at time t."""
    earth = eph["earth"]
    sun = eph["sun"]
    alt, _, _ = (earth + observer).at(t).observe(sun).apparent().altaz() # earth + observer gives position in the solar system, which is then compared to the sun's position
    return alt.degrees

def azimuth_deg(difference, t):
    """Returns azimuth (deg) of the satellite at time t."""
    _, az, _ = difference.at(t).altaz()
    return az.degrees

def compass(az):
    """Turn an azimuth in degrees into an 8-point compass direction."""
    directions = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    i = int((az + 22.5) // 45) % 8  # shift by half a slice, 45 deg per slice, wrap 360 back to N
    return directions[i]

# MAIN PROGRAM
def main():
    catnr = int(sys.argv[1]) if len(sys.argv) > 1 else CATNR # NORAD number from command line, else CATNR from SETTINGS

    try:
        sat = load_satellite(catnr)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    ts = load.timescale()
    t = ts.now()
    eph = load_ephemeris()

    print("Satellite:", sat)                    # prints satellite catnr
    print("Epoch (UTC):", sat.epoch.utc_iso())  # prints epoch (timestamp at which TLE is fully accurate)
    print(f"TLE age: {t - sat.epoch:.2f} days") # prints days since epoch (when orbit was measured)

    observer = make_observer()
    difference = sat - observer

    elev, az, dist_km, range_rate = current_position(difference, t, observer)
    print(f"\nElevation:  {elev:.2f}°")
    print(f"Azimuth:    {az:.2f}°")
    print(f"Distance:   {dist_km:.1f} km")
    print(f"Range rate: {range_rate:.3f} km/s")

    events, passes = find_passes(difference, ts, t, WINDOW_HOURS) # gets all horizon crosses and complete passes

    print(f"\nHorizon crossings in the next {WINDOW_HOURS} h (UTC):") # prints all RISE/SET events in the next WINDOW_HOURS
    for event, when in events:
        print(f"{event:4s} {when.utc_iso(places=2)}")

    print(f"\nCOMPLETE PASSES: {len(passes)}") # prints number of complete passes
    for rise, set_ in passes: # prints all complete passes timestamps with directions
        t_max, el_max = max_elevation(difference, ts, rise, set_)
        marker = f"{GREEN}[GOOD]{RESET}" if el_max >= MIN_MAX_ELEVATION_DEG else "" # highlights passes that reach a maximum elevation above the minimum setting

        sun_el = sun_elevation(eph, observer, t_max)
        light = "DAY" if sun_el >= 0 else "NIGHT"

        az_rise = azimuth_deg(difference, rise)
        az_max = azimuth_deg(difference, t_max)
        az_set = azimuth_deg(difference, set_)

        print(f"RISE {rise.utc_strftime('%H:%M:%S')} {compass(az_rise):2s} ({az_rise:3.0f}°)  "
              f"MAX ELEVATION {t_max.utc_strftime('%H:%M:%S')} {el_max:5.1f}° {compass(az_max):2s} ({az_max:3.0f}°)  "
              f"SET {set_.utc_strftime('%H:%M:%S')} {compass(az_set):2s} ({az_set:3.0f}°)  "
              f"{light:6s} {marker}")


# only run main() when this file is run directly, not when it is imported
if __name__ == "__main__":
    main()