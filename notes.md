## 11 Dec 2026: Project started

- Installed Skyfield; loaded the Meteor-M 2-3 TLE (NORAD 57166) from CelesTrak.
- TLE (two-line element set) caching: only re-download when the file is missing or > 1.5 days old.
  File age (`load.days_old`) ≠ TLE age (time since epoch); the epoch age is what limits accuracy.
- Error handling: expected a bad catalog number to give an empty file, but CelesTrak
  returns HTTP 404 -> Skyfield raises OSError. Two failure modes now handled:
  download fails (OSError) and download succeeds but contains no TLE (empty list).
- Current position from Brussels: elevation, azimuth, distance and range rate
  (range rate = ṙ for the Doppler formula later on). Negative range rate means the satellite is
  getting closer, not necessarily that it will rise; it can pass by below the horizon.
- Pass finding: sampled elevation every minute for 24 h (1441 samples),
  found sign changes with numpy -> RISE/SET intervals of 1 minute.
- Result: 8 passes in 24 h, in two groups (evening and morning), ~100 min apart.
  Sun-synchronous orbit, period ≈ 100 min. Pass durations 9–15 min
  (short = low pass, long = close to overhead).
- Refined each crossing with my own bisection: stop when interval < 1 s
  (60 s / 2⁶ ≈ 0.94 s, so 6 halvings).
- Set up Git + GitHub, `.gitignore` excludes cached TLE files.

## 12 Dec 2026: validation + restructure

- Validated my RISE/SET times against Skyfield's built-in `find_events()`
  over the same 24 h window: 17 events each, same order and type,
  max difference 0.44 s at 1 s bisection tolerance.
- 17 is odd because the last pass rises just before the end of the window
  and sets after it.
- Tolerance experiment (`python validate.py 0.01`): smaller tolerance -> the difference
  shrinks at first, then levels off and never reaches zero.
  At that point it's Skyfield's own precision limiting it, not my bisection.
  Very small tolerances make it wobble a bit (noise around that floor).
- Precision vs accuracy: my crossing times are precise to < 1 s, but the TLE itself
  is only accurate to roughly seconds, so extra decimals don't make the prediction better.
- Split the code into functions: `load_satellite`, `make_observer`, `current_position`,
  `sample_times`, `bisect_crossing`, `find_crossings`, and `main()`.
  `if __name__ == "__main__"` so `validate.py` can import `track.py` without running it.
- `load_satellite` raises a `RuntimeError` instead of exiting, so each script decides
  how to handle a failed download.
- Moved the validation into `validate.py`; tolerance can be set from the command line.
- Added sufficient commenting to document code
- Set up note taking in repo

![track.py output](docs/images/track_output.png)
![validate.py output](docs/images/validate_output.png)

### Evening: passes, max elevation, GOOD and DAY/NIGHT labels

- `make_passes`: pairs each RISE with the SET right after it (zip the list with
  itself shifted by one). Incomplete passes at the edges of the window drop out automatically.
- `max_elevation`: samples each pass every 10 s and takes the highest point with
  `np.argmax`, returning both the time and the elevation.
- Sanity check: long passes have high maximums (15 min -> 58.4°), short ones low
  (6.5 min -> 2.7°), and the maximum falls roughly in the middle of each pass.
- `MIN_MAX_ELEVATION_DEG = 30`: passes whose highest point reaches 30° are marked GOOD.
  Of 8 complete passes in 24 h, only 3 were GOOD (58.4°, 38.1°, 38.5°).
- `sun_elevation`: Sun's elevation at the moment of maximum, using Skyfield with the
  JPL DE421 planetary ephemeris (`de421.bsp`, ignored in `.gitignore`).
  Above 0° = DAY (visible + IR channels), below = NIGHT (IR only).
- Decided not to fully validate the max elevation: the method is simple and near the top
  the curve is flat, so a few seconds' error in time barely changes the elevation.
- Created preliminary README

![Passes with max elevation and labels](docs/images/DAYNIGHT_MAXEL.png)


## 13 Dec 2026: Hardware test (FM radio and SatDump setup)

- Installed the WinUSB driver for the RTL-SDR with Zadig
  (device "Bulk-In, Interface (Interface 0)", USB ID 0BDA 2838).
- Installed SDR++ (v1.3.2). It recognises the RTL-SDR Blog V4 natively,
  so no extra driver file was needed.
- FM test indoors: dipole arms horizontal in a straight line, received a station
  at 100.4 MHz in WFM mode, clearly audible even at 0 dB gain.
- Whole receive chain confirmed working: antenna -> coax-> dongle-> driver -> software.

![FM station received in SDR++](docs/images/fm_station_working.png)

- SatDump 1.2.2 (portable) installed; use satdump-ui.exe. RTL-SDR V4 recognised, FM station visible in Recorder tab.

## 14 Dec 2026: first reception attempt (Meteor-M 2-3)

### Pass
| | Local (CET) | UTC |
| --- | --- | --- |
| Rise | 10:50:25 | 09:50:25 |
| Max elevation **59.4°** | 10:58:05 | 09:58:05 |
| Set | 11:05:36 | 10:05:36 |

Location: Delftse Hout (52.02 N, 4.38 E). DAY pass, so visible + IR channels expected.

### Morning checklist (at home)
- [ ] Re-run `track.py` (fresh TLE) and confirm the pass times
- [ ] Check Meteor-M 2-3 status: github.com/happysat/Meteor-M-N-2-3-Satellite-Operational-Status
  - Frequency: ______ MHz (137.9 or 137.1)
  - Rate: ______ (72k or 80k)
- [ ] Laptop fully charged, enough disk space for a few GB of recording
- [ ] Pack: dongle, antenna base + 2 long elements, 3 m cable, tripod, tape measure, phone (compass + level)

### Timeline
- **10:30** arrive, find an open spot with as much sky as possible
- **10:35** antenna set up
- **10:45** SatDump running, processing started, recording on
- **10:50–11:06** pass; best signal expected around 10:54–11:02

### Antenna
- Arms **53 cm** each (measured from the base), V at **120°** (tips **~92 cm** apart)
- Horizontal, arms along **north–south** (phone compass)
- Bias-T **off**

### SatDump (satdump-ui.exe, Recorder tab)
- Source: RTL-SDR Blog V4, samplerate **1.024 MSPS**
- Frequency: from status page; gain ~**30–35 dB**, AGC off
- Pipeline: **METEOR M2-x LRPT** (72k or 80k, from status page)
- Output: `ground-station\recordings\` (outside the repo); baseband recording **on**

### What to watch during the pass
- Sloping band in the waterfall (Doppler shift)
- Constellation: cloud -> **4 dots** when the signal is good
- SNR and sync status (synced = data is being decoded)
- Image building up line by line

### Results (fill in afterwards)
- Gain used: ______
- Signal first seen at ______, lost at ______
- Max SNR: ______
- Image: none / partial / full
- What went well / what to change next time: