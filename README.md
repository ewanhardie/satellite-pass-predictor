# Satellite Pass Predictor

![Python](https://img.shields.io/badge/python-3-3776AB?logo=python&logoColor=white)
![Skyfield](https://img.shields.io/badge/orbits-Skyfield%20%2F%20SGP4-1f6feb)
![NumPy](https://img.shields.io/badge/numerics-NumPy-013243?logo=numpy&logoColor=white)

Predicts when a satellite will pass over a ground station, using a custom root-finding algorithm on top of SGP4 orbit propagation. Rise and set times are found to sub-second precision for a configurable time window, and each pass is checked against a minimum peak elevation to decide whether it is worth receiving.

This is the first part of a home-built ground station for receiving images directly from **Meteor-M** weather satellites (LRPT, ~137 MHz) with an RTL-SDR. The predictor decides *when* to point the antenna at the sky; reception and signal analysis follow in later phases.

## Features

- **Live position:** elevation, azimuth, slant range and range rate of the satellite as seen from the ground station
- **Rise and set times** for the next 24 hours, refined to sub-second precision with a custom bisection search
- **Pass analysis:** pairs crossings into complete passes and finds each pass's maximum elevation
- **Reception filter:** marks passes that climb above 30° as `GOOD`
- **Daylight check:** labels each pass `DAY` or `NIGHT` from the Sun's elevation at closest approach (visible channels need sunlight; infrared works at night)
- **Robust data handling:** cached TLE downloads with clear errors for failed downloads and invalid catalog numbers
- **Validation script** that compares the results against Skyfield's reference implementation

## How it works

```mermaid
flowchart LR
    A[TLE from CelesTrak] --> B[SGP4 propagation<br/>via Skyfield]
    B --> C[Elevation sampled<br/>every 60 s for 24 h]
    C --> D[Detect sign changes<br/>= horizon crossings]
    D --> E[Bisection to<br/>under 1 s]
    E --> F[Pair RISE/SET<br/>into passes]
    F --> G[Max elevation,<br/>GOOD and DAY/NIGHT]
```

1. **Orbit.** The latest two-line element set (TLE) is downloaded from CelesTrak and cached locally; it is only re-downloaded when older than 1.5 days.
2. **Coarse search.** The satellite's elevation above the local horizon is evaluated at 1,441 instants (every minute for 24 h) in one vectorised call. A change of sign between two samples brackets a rise or a set.
3. **Refinement.** Each one-minute bracket is narrowed with bisection until it is shorter than the tolerance (1 s by default), giving the crossing time to within half a second.
4. **Passes.** Each `RISE` directly followed by a `SET` forms a complete pass; partial passes at the edges of the window are discarded.
5. **Maximum elevation.** Each pass is sampled every 10 s and the highest point is taken. Near the peak the elevation curve is flat, so this sampling error is negligible for the 30° threshold.
6. **Daylight.** The Sun's elevation at the moment of maximum is computed with the JPL DE421 planetary ephemeris.

The step size is chosen to be much shorter than the shortest pass (~6 min), so no pass can fall between two samples.

## Validation

`validate.py` runs the same 24 h window through Skyfield's built-in `find_events()` and compares every crossing.

| Metric | Result |
| --- | --- |
| Horizon crossings found | 17 in both, same order and type |
| Largest timing difference | **0.44 s** (1 s bisection tolerance) |

Reducing the tolerance (e.g. `python validate.py 0.01`) shrinks the differences until they level off at the precision of the reference implementation itself, so the remaining offset is no longer limited by this algorithm.

**Precision vs. accuracy:** the computed crossing times are precise to well under a second, but the real-world accuracy is limited by the TLE, which degrades by roughly seconds per day of age. The script reports the TLE age on every run for this reason.

## Getting started

### Requirements

- Python 3
- [Skyfield](https://rhodesmill.org/skyfield/) and NumPy

```bash
pip install skyfield numpy
```

### Usage

```bash
python track.py              # current position and upcoming passes
python validate.py           # compare against Skyfield's find_events()
python validate.py 0.01      # same, with a 0.01 s bisection tolerance
```

> [!NOTE]
> On the first run, the TLE and the DE421 ephemeris (~17 MB) are downloaded into the project folder. Both are excluded from version control.

### Configuration

All settings are constants at the top of `track.py`:

| Setting | Default | Description |
| --- | --- | --- |
| `LATITUDE`, `LONGITUDE`, `ELEVATION_M` | Brussels | Ground station location |
| `CATNR` | `57166` | NORAD catalog number (Meteor-M2 3) |
| `MAX_FILE_AGE_DAYS` | `1.5` | Re-download the TLE when the cached file is older |
| `WINDOW_HOURS` | `24` | How far ahead to search for passes |
| `STEP_MINUTES` | `1` | Coarse sampling step |
| `TOLERANCE_S` | `1.0` | Bisection stopping tolerance |
| `MIN_MAX_ELEVATION_DEG` | `30` | Minimum peak elevation for a `GOOD` pass |

Any satellite with a public TLE can be tracked by changing `CATNR`, e.g. `25544` for the ISS.

## Project structure

```
satellite-pass-predictor/
├── track.py        # pass predictor: TLE loading, crossings, passes, labels
├── validate.py     # comparison against Skyfield's find_events()
├── notes.md        # development log with results per session
└── docs/images/    # screenshots of outputs
```

## Project roadmap

- [x] **Pass predictor:** validated rise/set times, maximum elevation and reception filters
- [ ] **First image:** receive and decode a Meteor-M LRPT pass with an RTL-SDR and V-dipole
- [ ] **Automation:** schedule and record passes automatically on a Raspberry Pi
- [ ] **Link budget:** compare predicted and measured signal strength over a pass
- [ ] **Doppler analysis:** estimate the TLE's along-track error from the measured Doppler shift, Δf = −(ṙ/c)·f
- [ ] **Wind analysis:** derive cloud motion from consecutive Meteor-M 2-3 and 2-4 passes
- [ ] **Cloud-top height:** from infrared cloud-top temperatures and radiosonde profiles
- [ ] **Image website:** publish received images automatically

## Acknowledgements

- [Skyfield](https://rhodesmill.org/skyfield/) by Brandon Rhodes for SGP4 propagation and coordinate transforms
- [CelesTrak](https://celestrak.org/) for orbital element data
- NASA JPL for the DE421 planetary ephemeris
