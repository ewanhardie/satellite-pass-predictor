from skyfield.api import load, wgs84
import numpy as np
import os
import sys

#observer coordinates: BRUSSELS
LATITUDE = 50.85
LONGITUDE = 4.35
ELEVATION_M = 75.0

catnr = 57166 #METEOR-M2 3 catalogue number
url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={catnr}&FORMAT=tle"
filename = f"tle_{catnr}.txt"

#download with caching (reload if missing or more than 1.5 days old)
reload_needed = not load.exists(filename) or load.days_old(filename) > 1.5

try:
    satellites = load.tle_file(url, filename=filename, reload=reload_needed)
except OSError as e:
    print(f"Download failed: could not download TLE for {catnr} ({e})")
    sys.exit(1)


if not satellites:
    if os.path.exists(filename):
        os.remove(filename)
    print(f"Error: No TLE found for catalog number {catnr}, bad cache file removed.")
    sys.exit(1)

ts = load.timescale()
t = ts.now()

sat = satellites[0]
print("Satellite:", sat) #prints the first satellite from the list

print("Epoch (UTC):", sat.epoch.utc_iso()) #iso time: YYYY-MM-DDThh:mm:ssZ
tle_days_old = t - sat.epoch #epoch is timestamp when TLE is accurate
print(f"TLE Age: {tle_days_old:.2f} days old")

#ground observer coordinates sets
observer = wgs84.latlon(LATITUDE, LONGITUDE, elevation_m=ELEVATION_M)

#vector from observer to satellite at time t
difference = sat - observer
topocentric = difference.at(t)

#elevation (alt), azimuth (az), and distance
alt, az, distance = topocentric.altaz()

print(f"\nElevation:  {alt.degrees:.2f}°")
print(f"Azimuth:    {az.degrees:.2f}°")
print(f"Distance:   {distance.km:.1f} km")

#range rate (km/s)
_, _, _, _, _, range_rate = topocentric.frame_latlon_and_rates(observer)
print(f"Range rate: {range_rate.km_per_s:.3f} km/s")

year, month, day, hour, minute, second = t.utc

#sample every minute for next 24 hours, including 1 endpoint (1441 samples)
minutes = np.arange(0, 24 * 60 + 1)
times = ts.utc(year, month, day, hour, minute + minutes, second)

topo_series = difference.at(times)
alt_series, az_series, distance_series = topo_series.altaz()

elev_deg = alt_series.degrees
above = elev_deg > 0 #boolean to check if satellite is above horizon

transitions = np.where(above[:-1] != above[1:])[0]

ONE_SECOND_IN_DAYS = 1.0 / 86400.0

my_events = []

for i in transitions:
    event = "RISE" if above[i + 1] else "SET"
    t_left = times[i]
    t_right = times[i + 1]

    #the left sign has already been determined
    sign_left = above[i]

    #bisect until the interval is smaller than 1 second
    while (t_right - t_left) > ONE_SECOND_IN_DAYS:
        t_mid = t_left + (t_right - t_left) / 2.0
        alt_mid, _, _ = difference.at(t_mid).altaz()
        sign_mid = alt_mid.degrees > 0

        if sign_mid == sign_left:
            t_left = t_mid
        else:
            t_right = t_mid

    exact_time = t_left + (t_right - t_left) / 2.0
    print(f"{event:4s}: {exact_time.utc_iso(places=2)}")
    my_events.append((event, exact_time))

#VALIDATION: compares rise/set times with skyfield's find_events()
t0 = times[0]   #start of 24h window
t1 = times[-1]  #end of 24h window

sk_times, sk_codes = sat.find_events(observer, t0, t1, altitude_degrees=0.0)

#event codes: 0 = rise, 1 = culmination, 2 = set
names = {0: "RISE", 1: "CULM", 2: "SET"}

#keep only rises and sets (skip culminations for now)
sk_events = []
for sk_t, code in zip(sk_times, sk_codes):
    if code != 1:
        sk_events.append((names[code], sk_t))

print("\nValidation against find_events():")

if len(my_events) != len(sk_events):
    print(f"WARNING: count mismatch: mine={len(my_events)}, skyfield={len(sk_events)}")

for (my_name, my_t), (sk_name, sk_t) in zip(my_events, sk_events):
    diff_s = (my_t - sk_t) * 86400.0  #time difference is in days, convert to seconds
    flag = "" if my_name == sk_name else "  <-- event type mismatch!"
    print(f"{my_name:4s}  mine {my_t.utc_iso(places=2)}  "
          f"skyfield {sk_t.utc_iso(places=2)}  diff {diff_s:+.2f} s{flag}")