"""Generates a sky plot of the next good satellite pass, as seen from the ground station in track.py."""

import os
import sys

import matplotlib.pyplot as plt
import numpy as np
from skyfield.api import load

import track

# SETTINGS
ONLY_DAY = True   # TRUE = good night passes are skipped
STEP_S = 5        # sampling step along the pass (seconds)
OUTPUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "images", "skyplot_next_pass.png") # next to this script, from any folder

# colours
GRID, ZONE, TEXT = "#878787", "#378ADD", "#2C2C2C"
PATH, RISE_C, MAX_C, SET_C = "#264653", "#309D2A", "#E9A23B", "#E76F51"


# load satellite, time and observer from track.py load_satellite()
try:
    sat = track.load_satellite(track.CATNR)
except RuntimeError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)

ts = load.timescale()
t = ts.now()
eph = track.load_ephemeris()
observer = track.make_observer()
difference = sat - observer

# find all complete passes in the window
times = track.sample_times(ts, t, track.WINDOW_HOURS, track.STEP_MINUTES)
passes = track.make_passes(track.find_crossings(difference, times))

# pick the first GOOD pass (ONLY_DAY for passes during the day)
chosen = None
for rise, set_ in passes:
    t_max, el_max = track.max_elevation(difference, ts, rise, set_)
    if el_max < track.MIN_MAX_ELEVATION_DEG:
        continue  # pass max elevation too low
    is_day = track.sun_elevation(eph, observer, t_max) >= 0
    if ONLY_DAY and not is_day:
        continue  # night pass, so skip
    chosen = (rise, t_max, set_, el_max, is_day)
    break  # stop at the first one

if chosen is None:
    print("NO SUITABLE PASS IN THE NEXT", track.WINDOW_HOURS, "HOURS")
    sys.exit(0)

rise, t_max, set_, el_max, is_day = chosen

# sample that pass every STEP_S seconds
n = int((set_ - rise) * track.SECONDS_PER_DAY / STEP_S) + 1
pass_times = ts.linspace(rise, set_, n)
alt, az, _ = difference.at(pass_times).altaz()
theta = np.radians(az.degrees)   # polar plot angle = azimuth, in rad
r = 90 - alt.degrees             # polar plot radius = 90 - elevation (zenith in the centre)

# figure and axes
fig, ax = plt.subplots(subplot_kw={"projection": "polar"}, figsize=(7, 7))  # polar plot projection
ax.set_theta_zero_location("N")     # north at the top
ax.set_theta_direction(-1)          # azimuth runs clockwise
ax.set_rlim(0, 90)                  # radius between 0 and 90deg

ax.set_thetagrids(range(0, 360, 45), ["N", "NE", "E", "SE", "S", "SW", "W", "NW"])
ax.set_rticks([30, 60, 90])
ax.set_yticklabels(["60°", "30°", "0°"])   # elevation labels
ax.set_rlabel_position(22.5)               # between N and NE, so they don't overlap the N
ax.grid(color=GRID, alpha=0.25, linewidth=0.8)
ax.spines["polar"].set_color(GRID)
ax.tick_params(colors=TEXT, labelsize=11)

# slightly shaded area where r is higher than GOOD threshold
ring = np.linspace(0, 2 * np.pi, 300)
ax.fill_between(ring, 0, 90 - track.MIN_MAX_ELEVATION_DEG, color=ZONE, alpha=0.07)

# the pass
ax.plot(theta, r, color=PATH, linewidth=2.8, zorder=2)

# arrows showing the direction
for i in (n // 4, 3 * n // 4):
    ax.annotate("", xy=(theta[i + 2], r[i + 2]), xytext=(theta[i], r[i]),
                arrowprops=dict(arrowstyle="-|>", color=PATH, lw=2.5, mutation_scale=18))

# rise, max and set markers
points = [("RISE", rise, "o", RISE_C), ("MAX", t_max, "D", MAX_C), ("SET", set_, "s", SET_C)]
for label, t_point, marker, colour in points:
    a, z, _ = difference.at(t_point).altaz()
    ax.plot(np.radians(z.degrees), 90 - a.degrees, marker, color=colour, markersize=11,
            markeredgecolor="white", markeredgewidth=1.2, zorder=3,
            label=f"{label}  {t_point.utc_strftime('%H:%M:%S')} UTC")

# elevation value next to the highest point
a_max, z_max, _ = difference.at(t_max).altaz()
ax.annotate(f"{el_max:.0f}°", xy=(np.radians(z_max.degrees), 90 - a_max.degrees),
            xytext=(12, 8), textcoords="offset points", color=MAX_C, fontsize=12)

# title and legend
light = "DAY" if is_day else "NIGHT"
ax.set_title(f"{sat.name} (NORAD {track.CATNR})"
             f"\n{rise.utc_strftime('%Y-%m-%d')} | MAX ELEVATION {el_max:.1f}° | {light}",
             color=TEXT, fontsize=14, pad=24)
leg = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=3,
                frameon=False, fontsize=10)
for txt in leg.get_texts():
    txt.set_color(TEXT)

plt.savefig(OUTPUT, dpi=150, bbox_inches="tight")
plt.show()