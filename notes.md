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


## 13 Dec 2026: hardware test, directions and sky plot

### Hardware test (FM radio and SatDump)
- Installed the WinUSB driver for the RTL-SDR with Zadig
  (device "Bulk-In, Interface (Interface 0)", USB ID 0BDA 2838).
- Installed SDR++ (v1.3.2). It recognises the RTL-SDR Blog V4 natively,
  so no extra driver file was needed.
- FM test indoors: dipole arms horizontal in a straight line, received a station
  at 100.4 MHz in WFM mode, clearly audible even at 0 dB gain.
- Whole receive chain confirmed working: antenna -> coax -> dongle -> driver -> software.
- SatDump 1.2.2 (portable) installed; use `satdump-ui.exe` (`satdump.exe` is the
  command-line version). RTL-SDR V4 recognised, FM station visible in the Recorder tab.

![FM station received in SDR++](docs/images/fm_station_working.png)

### Predictor: directions in the pass list
- Added `azimuth_deg()` (satellite azimuth at a given time) and `compass()`
  (azimuth -> 8-point direction: N, NE, E, ...), so each pass now shows where it
  rises, peaks and sets, e.g. `RISE 09:50:25 N (355°)`.
- `compass()` shifts the azimuth by 22.5° so each direction covers a 45° slice
  centred on it, then wraps 360° back to N with `% 8`.
- GOOD passes are now marked in green in the terminal (ANSI colour codes).

### Sky plot (`skyplot.py`)
- New script that reuses the functions from `track.py` and draws a polar sky plot
  of the next GOOD pass (optionally daylight only, `ONLY_DAY`).
- Plot convention: angle = azimuth (N at the top, clockwise like a compass),
  distance from the centre = 90° - elevation, so the zenith is in the centre
  and the horizon is the outer circle. Reads like a map, looking down.
- Shows the path with direction arrows, RISE / MAX / SET markers with UTC times,
  the max elevation, and the area above the 30° GOOD threshold.
- First result: tonight's near-overhead pass (84°), rising SSE and setting NNW,
  a northbound evening pass, as expected for a sun-synchronous orbit.


## 14 Dec 2026: first reception attempt (Meteor-M 2-3)

**Pass:** 10:50 – 11:06 (local), highest at **10:58** (59°). Daylight, so a colour image.

**Location:** Delftse Hout, open sky.

![Sky plot of the 14 Dec pass (59°)](docs/images/skyplot_2026-12-14_overhead.png)

### Before reception
1. Run `track.py`: check the 09:50 UTC pass is `[GOOD]` `DAY`, and note where it rises: N
2. Status page (github.com/happysat/Meteor-M-N-2-3-Satellite-Operational-Status):
   frequency (MHz) = 137.9, rate (72k/80k) = 72k
3. Pack: dongle, antenna + long arms, cable, tripod, tape measure, phone

### On site (10:30)
1. **Antenna:** arms 53 cm, V shape with tips 92 cm apart (120deg), flat, pointing north–south

2. **SatDump** (`satdump-ui.exe` -> Recorder):
   - RTL-SDR, 1.024 MSPS, frequency from step 2, gain ~30 dB, bias-T off
   - Pipeline: METEOR M2-x LRPT (72k/80k), recording on
3. Press **Start** at **10:45**

### During the pass
Look for a sloping line in the waterfall, then **4 dots** in the constellation.

### Afterwards
- Image: partial (~2.5 min of sync, 10:58:20 – 11:00:40)
- Gain used: 32.8–49.6 dB (mostly 49.6). Turning it down to 32.8 at 10:58:24 dropped SNR from 13 to 2 dB and lost sync; turning it back up recovered it. Lesson: set the gain before the pass and don't touch it. 
- Notes: 
  - Started the pipeline late (10:58 instead of 10:45). 
  - Lost sync at 11:00:40, then stopped the device at 11:00:54, 5 min before LOS. 
  - Peak SNR 14.2 dB, BER down to 0.006. 

## 15 Dec 2026: first full pass (Meteor-M 2-3)

**Pass:** RISE 10:27:08 N, MAX 10:34:48 (86.6°), SET 10:42:29 S (local time; track.py prints UTC). Daylight.

![Sky plot of the 15 Dec pass (86.6°)](docs/images/skyplot_2026-12-15_overhead.png)

**Place:** Delftse Hout, near a tree (see below)

**Setup:** 137.9 MHz, METEOR M2-x LRPT 72k, 1.024 MSPS, AGC and bias-T off.
Gain: started at 36.4 dB, changed several times between 10:28 and 10:31 (up to 49.6), then fixed at 37.2 dB from 10:31.
Opened SatDump online before leaving, so TLEs were current and the map overlay worked.

### Result
- Image data from 10:30:38 to 10:38:09: 7.5 min, 3x yesterday. One strip from Norway to Spain.
- First image line at ~17° elevation (north); last at ~24° (south), ~4 min before LOS.
- SNR 12.5 dB at 10:32 (peak 13.6 dB), BER 0.007, all Reed-Solomon blocks OK. Down to 7.0 dB at 10:36:34.
- One 6 s dropout at 10:36:55 (~39° elevation, south): the black band near the bottom of the image.
- Antenna was under a tree: the south half of the pass was weaker than the north half at similar range, so the tree blocked signal (not just path loss). Next time: open sky, at least 10 m from trees.

### Doppler sanity check
| Time     | SatDump Freq | Predicted Doppler | Offset    |
|----------|--------------|-------------------|-----------|
| 10:32:13 | +0.10 kHz    | +2.61 kHz         | −2.51 kHz |
| 10:36:34 | −4.69 kHz    | −2.17 kHz         | −2.52 kHz |

The offset is constant, so SatDump's Freq = Doppler + offset. About 18 ppm: too large for the V4's 1 ppm crystal, so probably the satellite's transmitter. Confirm with the full time series.
Predicted Doppler computed with Skyfield from the TLE in `product.cbor`, observer at Delftse Hout. To redo with track.py.



### Link budget, first results (`analyse_pass.py`)

New script that analyses one pass folder:
1. Finds the SatDump log; if it's not in the pass folder, copies it from SatDump's log folder (SatDump deletes logs after 3 days)
2. Reads SNR, sync status and gain every 10 s. Lines are paired by timestamp, because SatDump's demodulator
   and decoder run in separate threads and sometimes write their lines in swapped order (happened once at 09:35:40 UTC)
3. Keeps only synced readings at the main gain: 43 of 82 today
4. Adds elevation, azimuth and range for each reading using track.py
5. Fits SNR = C − FSPL (C = 144.4 dB) and computes the residual (measured − model) for each reading
6. Saves `link_budget.png` and `sky_map.png` in the pass folder

**Results:**
- Rising half (from N): mostly 1–3 dB above the model. Setting half (towards S, behind the tree): 0–5 dB below.
  At the same elevation the south is ~4–6 dB weaker, so the tree costs signal, not just distance.
- Dip at the highest point: residual about −4 dB at 87° (822 km), the opposite of what path loss predicts.
  Possible causes: the satellite's antenna pattern, the dipole's pattern.
- Lock lost at ~22° in the SSW while the satellite was still up (grey dots in the sky map).
- North side below 17° not usable: the gain was being changed until 10:31.

![Link budget, 15 Dec 2026](docs/images/link_budget_dec15.png)
![Sky map, 15 Dec 2026](docs/images/sky_map_dec15.png)

**Lessons:**
- Set the gain before processing and don't touch it during the pass
- Stop processing only after LOS
- Set up in open sky, at least 10 m from trees

