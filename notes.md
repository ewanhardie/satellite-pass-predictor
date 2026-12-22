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

## 19 Dec 2026: automation software (scheduler)
 
Goal: get from manual recordings to a station that predicts, records and analyses every pass on its own.
No passes could be recorded for now, so everything was built and tested on the laptop with dry runs and fake passes.
 
### SatDump from the command line
- `satdump.exe live [pipeline] [output folder] --source rtlsdr --samplerate ... --frequency ... --gain ... --timeout ...`
  records and decodes a pass without the GUI (SatDump 1.2.x syntax; 2.0 uses `satdump legacy live`).
- The CLI logs in UTC, like the GUI.
 
### Config file (`config.toml` + `config.py`)
- All settings in one file: station, satellites (NORAD, frequency, SatDump pipeline), pass thresholds, margins, TLE, SDR, paths, dry run.
  Moving the station or adding a satellite = editing the config, not the code.
- `load_config()` reads it with the built-in `tomllib`, makes every path absolute (relative to the config file, not the folder
  the script is run from) and checks the values before anything runs (latitude, enabled satellites, elevation, margins, SatDump path).
- Not used by the code yet: `url_template`, `overlap_rule`, `record_baseband`.
 
### Data outside the repo
- The repo only holds code, config and docs. Everything the station produces lives next to it:
  `ground-station/recordings`, `ground-station/logs`, `ground-station/data/tle` (TLEs) and `ground-station/data/de421.bsp`.
- Reason: recordings are far too big for GitHub, and the Pi can `git pull` or re-clone without touching any data.
 
### `track.py` changes
- `make_observer(lat, lon, elevation_m)` and `load_satellite(catnr, cache_dir=...)` take parameters, with the old settings as defaults,
  so the older scripts keep working unchanged. `track.py` stays a standalone tool and doesn't read the config itself.
- New `find_passes()`: sample times -> crossings -> complete passes in one call.
- TLEs and the ephemeris go to `ground-station/data` by default (`TLE_DIR`, `load_ephemeris()`), from any folder.
- If CelesTrak can't be reached but an older cached TLE exists, that one is used with a warning, so an internet outage doesn't stop the station.
 
### Pass list (`passes.py`)
- `upcoming_passes(config)`: passes above `min_elevation_deg` in the next `lookahead_hours` for every enabled satellite,
  as dicts with UTC datetimes, sorted by AOS.
- `remove_overlaps()`: one SDR, so if two recording windows (AOS − 2 min to LOS + 1 min) overlap, only the higher pass is kept.
  Limitation: in a chain (A overlaps B, B overlaps C, A and C don't) A can be dropped although A and C could both be recorded.
  Can't happen with 2 satellites; weighted interval scheduling if more are added.
- Result for 20 Dec from Brussels: 5 passes above 30° (M2-4 63.2°, M2-3 75.0°, M2-4 51.7°, M2-3 33.3°, M2-3 44.8°).
![5 upcoming passes for 21 Dec from Brussels](docs/images/passes_working.png)
 
### Scheduler (`scheduler.py`)
- `build_command()`: SatDump command per pass. The timeout runs from *now* to the end of the window, so a pass that has already
  started when the scheduler starts is still recorded for the right remaining time.
- Loop: get passes -> sleep until each recording window starts (in chunks of max 60 s) -> run SatDump -> refresh passes and TLEs every 24 h.
  No TLE at all -> logs an error and retries every 10 min instead of crashing.
- SatDump output goes to `satdump-live.log` in the pass folder, so `analyse_pass.py` finds it. SatDump is killed if it runs 2 min past its own timeout.
- After each pass, `analyse_pass.py` runs automatically in a separate process (a crash there can't stop the scheduler),
  with its output in `analysis.txt` and a one-line summary in `logs/scheduler.log`.
- `dry_run = true`: only logs the commands at the right moments. `python scheduler.py --list` prints the upcoming commands and exits.
- Tested: dry run on fake passes on the laptop (commands at exactly the window start, right timeout), and with a fake SatDump
  writing a realistic log: recording, log, analysis and plots all ended up in the pass folder; a pass with no lock was reported, not crashed on.
 
### `analyse_pass.py` changes
- Station and frequency now come from `config.toml` (same source as the scheduler). Older passes at another site:
  `python analyse_pass.py "<pass folder>" delft` (uses `track.SITES`).
- A pass with no lock no longer crashes: it stops with "No synced readings".
 
### Station site and hardware
- Permanent site: the flat roof outside my bedroom window in Brussels. The house roof and chimney block the low sky towards the
  WSW, so the mast goes on the garden-side edge, ≥ 2 m from the chimney.
- Antenna: fixed V-dipole (2 × ~53 cm aluminium/brass rods at 120°) in an IP65 junction box on a ~1–1.5 m mast in a ballasted base
  (no drilling into the roof). Coax with a drip loop into the window; Pi and SDR indoors.
- Computer: Raspberry Pi 5 planned. A Pi 3 might be too slow for live decoding; then record the baseband during the pass and decode
  afterwards (`record_baseband` in the config, not implemented yet).

  ## 20 Dec 2026: website data and automatic publishing
 
Goal: the website shows live station data and updates itself after every pass, without hand-editing HTML.
 
### One data file (`site/data/station.json`)
- Everything that changes lives in one JSON file: upcoming passes (AOS, LOS, max elevation), pass log rows, latest image,
  station health (CPU temp, uptime, disk free), last seen and last contact.
- `script.js` fetches it and fills the page; an open page re-reads it every 5 min. `index.html` never needs editing for new data.
- `fetch()` doesn't work on `file://` pages, so local preview needs `python -m http.server` in the site folder.
- Status light: OFFLINE if `last_seen` is more than 120 min old, RECORDING between AOS and LOS of a pass, otherwise STANDBY.
- Hero image: `hero.png` (7.5 MB) replaced by `hero.jpg` (443 KB, 2000 px wide).
 
### Site generator (`generate_site.py`)
- Builds `station.json`: upcoming passes from `upcoming_passes()` + `remove_overlaps()` (what the scheduler will actually record),
  then commits and pushes the `gh-pages` worktree. `--no-push` builds only.
- One pass log row per scheduler pass folder: lock time = first to last synced reading, peak SNR of the synced readings
  (both via `analyse_pass.parse_log()`), max elevation from the TLE. Rows already in `station.json` are kept, so the
  hand-recorded 14, 15 and 19 Dec passes stay in the log.
- Image choice: the 221 colour composite, unless it's nearly black (night pass, mean brightness < 20/255), then thermal.
  Saved as `images/passes/<pass folder>.jpg` plus a 2000 x 343 strip for the front page.
- Skips dry-run folders without a log and a pass that is still being recorded (log written in the last 2 min).
- Tested on fake passes (day, night, no lock, still recording), a second run adding nothing, and push to a test remote.
 
### Scheduler publishes the site
- `update_site()` runs `generate_site.py` in a separate process (5 min timeout), so a crash in the site code can't stop the scheduler.
- Runs at scheduler start, after every pass, and as an hourly heartbeat so the site doesn't show OFFLINE between passes.
- Switched with `update_site` in `config.toml` (off while testing on the laptop, and on the Pi until it has a GitHub deploy key).
 
### Website design
- Pass pages: three layouts drafted (image column, report, image as a timeline next to the SNR trace).
- Upcoming passes: going with a table section on the homepage (time, satellite, max elevation bar, day/night, countdown).
- To do: while recording, the next-acquisition panel should show the current pass instead of the countdown.
 
## 20-21 Dec 2026: station on the Raspberry Pi
 
Goal: the station running on its own at the Brussels house, controllable from abroad.
 
### Setup
- Raspberry Pi 3 for now (from an old kit), Raspberry Pi OS Lite 64-bit, hostname `groundstation`, SSH.
- SatDump 1.2.2 straight from apt (Debian packages it for arm64), plus `rtl-sdr`. First `rtl_test` gave `usb_open error -3`
  (device permissions): fixed by a reboot after installing, then "RTL-SDR Blog V4 Detected".
- Repo cloned, Python venv, `config.toml` with `satdump_exe = "/usr/bin/satdump"`, `dry_run = false`, `update_site = false`.
- Live decoding is fine on a Pi 3: SatDump uses ~75% of one of the four cores during a pass.
 
### Running unattended
- `groundstation.service` (systemd): starts the scheduler at boot after network and clock sync, restarts it if it crashes.
  `systemd-time-wait-sync` enabled because a Pi 3 has no clock battery and gets its time from the internet.
  Checked: after a reboot the scheduler came back on its own.
- Wi-Fi power saving turned off (`nmcli ... wifi.powersave 2`) after repeated SSH drops.
- Tailscale on the Pi and laptop (key expiry disabled) for SSH from anywhere.
- `vcgencmd get_throttled` = `0x50000`: under-voltage has happened since boot. The cheap USB charger needs replacing.
 
### First automatic passes: no lock at all
- Six passes recorded and analysed automatically (20 Dec 20:37 UTC to 21 Dec 20:14 UTC, both satellites, mostly 30-50° max elevation),
  every one with zero synced readings. SNR stayed at 0 dB (one pass peaked at 1.7 dB).
- The scheduler, recording, analysis and logging all worked as designed; the problem is the signal.
 
## 21-22 Dec 2026: why nothing locks (noise diagnosis)
 
Method: `rtl_power` measurements on the Pi, mostly the mean level over 137-139 MHz at gain 38 (relative dB, uncalibrated).
 
### Cable, antenna and dongle
- FM band (88-108 MHz): stations clearly visible with the antenna, everything ~30 dB lower with the coax unplugged.
- 137 MHz band: antenna connected -19.2 dB, coax unplugged -38.2 dB -> the antenna adds 19 dB of noise.
- Window open (cable free) -20.9 vs closed -21.3: the window isn't crushing the coax.
- Dongle on a USB hub away from the Pi: -21.3 vs -19.2 directly on the Pi: the Pi adds ~2 dB, not the main cause.
- Antenna: arms 53 cm, tips 92 cm apart (120°), tips level. Orientation ruled out.
 
### Overload?
- Gain 38 / 28 / 18: -21.1 / -32.6 / -40.0 dB. The level follows the gain step (38.6 -> 28.0 dB gives 11.5 dB), so no
  overload, and lowering the gain wouldn't improve the SNR.
 
### Is the satellite there at all?
- 21 Dec, Meteor-M2 4 at 76°: SatDump paused, `rtl_power` over 137.5-138.3 MHz in 2 kHz bins for 20 min.
- Power at 137.84-137.96 MHz vs the band next to it: up to +3.6 dB, all top values within the same 2 minutes around
  the highest point of the pass. So the signal arrives, but only a few dB above the noise.
- For comparison: 15 Dec in the Delftse Hout (a park): peak SNR 13.6 dB. 19 Dec on the Brussels balcony: 7.7 dB, 70 s of lock.
 
### Where does the noise come from?
- Noise logged every 15 min from 15:40 to 23:12: -21.1 to -20.4 dB, flat through sunset. Not the solar panels producing power
  (midday still to check).
- Wide scan 100-180 MHz: plateau around -20 dB from 108 to 137 MHz, falling ~15 dB towards 160 MHz.
  Only two narrow peaks (113.19 and 115.95 MHz, aircraft navigation beacons); no comb of evenly spaced spikes, so no obvious
  single switching power supply.
- Conclusion: broadband man-made noise from the surroundings, roughly what a residential area gives at 137 MHz.
  The V-dipole also hears a lot towards the horizon, where that noise comes from.
 
### Next steps
- Back home: balcony vs roof noise level, ferrites on the coax, main breaker test (laptop on battery), better Pi power supply.
- Build a QFH: matches Meteor's circular polarisation (+3 dB over a dipole) and hears less from below and the horizon.
  Design started: 137.5 MHz, half turn, 6 mm copper tube loops (~2223 and ~2105 mm), 1 m 40 mm PVC mast on the tripod.
  Loop sizes to be checked against a QFH calculator before cutting.