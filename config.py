"""  
Reads config.toml, turns paths into absolute paths and
checks that the values make sense before anything runs, raises errors for defects in config
"""

import tomllib
from pathlib import Path

def load_config(path=Path(__file__).parent / "config.toml"):
    # find file
    config_path = Path(path).resolve()
    base = config_path.parent          # all relative paths hang off this folder

    # read file
    with open(config_path, "rb") as f:
        config = tomllib.load(f)

    # make every path absolute
    for key, value in config["paths"].items():
        config["paths"][key] = (base / value).resolve()
    config["tle"]["cache_dir"] = (base / config["tle"]["cache_dir"]).resolve()

    # check the values 
    station = config["station"]
    if not -90 <= station["latitude_deg"] <= 90:
        raise ValueError(f"latitude_deg must be between -90 and 90, got {station['latitude_deg']}")
    if not -180 <= station["longitude_deg"] <= 180:
        raise ValueError(f"longitude_deg must be between -180 and 180, got {station['longitude_deg']}")

    for sat in config["satellites"]:
        for field in ("name", "norad_id", "frequency_hz", "pipeline"):
            if field not in sat:
                raise ValueError(f"satellite {sat.get('name', '?')} is missing '{field}'")

    if not any(sat.get("enabled", True) for sat in config["satellites"]):
        raise ValueError("no satellites enabled - set enabled = true for at least one")

    passes = config["passes"]
    if not 0 <= passes["min_elevation_deg"] <= 90:
        raise ValueError(f"min_elevation_deg must be between 0 and 90, got {passes['min_elevation_deg']}")
    for key in ("lookahead_hours", "start_margin_s", "end_margin_s"):
        if passes[key] <= 0:
            raise ValueError(f"{key} must be positive, got {passes[key]}")

    # only check for SatDump when we will actually run it
    if not config["scheduler"]["dry_run"] and not config["paths"]["satdump_exe"].exists():
        raise ValueError(f"SatDump not found at {config['paths']['satdump_exe']}")

    return config


# ============================================================
#  TEST: python config.py
# ============================================================
if __name__ == "__main__":
    config = load_config()
    for section, values in config.items():
        print(f"[{section}]")
        print(f"  {values}\n")