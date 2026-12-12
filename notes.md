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

![Passes with max elevation and labels](docs/images/DAYNIGHT_MAXEL.png)

Phase 1 pass predictor complete. Next: first README, then Phase 2 (FM test with the dongle).
