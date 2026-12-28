"""Download hourly NYC weather from the Open-Meteo archive API, one raw JSON file per month.

Output: data/raw/weather/month=YYYY-MM/open_meteo_nyc.json (the API response, saved unchanged).
Times are requested in UTC (timezone=GMT) so every hour is unique; Silver converts them to New York time.
"""
from pathlib import Path
import datetime as dt
import argparse
import requests

# reuse the month helpers and repo root from the trip collector (same folder)
from data_collection import PROJECT_ROOT, parse_month, month_range

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "weather"
FILE_NAME = "open_meteo_nyc.json"
LATITUDE, LONGITUDE = 40.7128, -74.0060          # Manhattan: one weather series for the whole city
HOURLY_VARS = [
    "temperature_2m", "apparent_temperature", "relative_humidity_2m",
    "precipitation", "rain", "snowfall", "snow_depth",
    "weather_code", "cloud_cover", "wind_speed_10m", "wind_gusts_10m",
]


def month_window(month: dt.date) -> tuple[dt.date, dt.date]:
    """Month plus 1 day on each side: New York time is 4-5 h behind UTC, so the UTC series
    must start a day early and end a day late to cover the whole local month.
    The overlap between months is removed later by the Silver MERGE."""
    start = month - dt.timedelta(days=1)
    next_month = (month.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    end = next_month                               # first day of next month
    yesterday = dt.date.today() - dt.timedelta(days=1)
    if start > yesterday:
        raise ValueError(f"{month:%Y-%m} has no weather data yet")
    return start, min(end, yesterday)              # archive goes up to yesterday


def collect_weather(month: dt.date, overwrite: bool = False) -> Path:
    """Download one month of hourly weather. Skip if the file exists (unless overwrite)."""
    out_dir = RAW_DIR / f"month={month:%Y-%m}"
    final_path = out_dir / FILE_NAME
    part_path = final_path.with_name(final_path.name + ".part")

    # 1. idempotency: same as the other collectors
    if final_path.exists() and not overwrite:
        print(f"skip {month:%Y-%m} ({final_path.name} already exists)")
        return final_path

    # 2. call the API (small JSON, so no streaming needed)
    start, end = month_window(month)
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "GMT",
    }
    r = requests.get(BASE_URL, params=params, timeout=60)
    if not r.ok:                                   # the body says why (e.g. bad date)
        print(f"{r.status_code} {r.url}\n{r.text[:300]}")
    r.raise_for_status()

    # 3. check before saving: one value per hour, no hour missing
    hourly = r.json()["hourly"]
    expected = ((end - start).days + 1) * 24
    n_hours = len(hourly["time"])
    if n_hours != expected:
        raise ValueError(f"{month:%Y-%m}: got {n_hours} hours, expected {expected}")
    n_null = sum(v is None for v in hourly["temperature_2m"])
    if n_null:
        print(f"warn {month:%Y-%m}: {n_null} hours without temperature (recent data? re-run later with --overwrite)")

    # 4. save the raw response unchanged: write .part, then rename
    out_dir.mkdir(parents=True, exist_ok=True)
    part_path.write_bytes(r.content)
    part_path.replace(final_path)
    print(f"saved  {month:%Y-%m} ({n_hours} hours, {start} -> {end} UTC) -> {final_path}")
    return final_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Download hourly NYC weather (Open-Meteo) by month")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--month", type=parse_month, help="1 month, e.g. 2024-06")
    group.add_argument("--start", type=parse_month, help="first month")
    parser.add_argument("--end", type=parse_month, help="last month (with --start)")
    parser.add_argument("--overwrite", action="store_true", help="download again even if the file exists")
    args = parser.parse_args()

    if args.month:
        months = [args.month]
    else:
        if args.end is None:
            parser.error("--start needs to have --end")
        months = month_range(args.start, args.end)

    for m in months:
        collect_weather(m, args.overwrite)


if __name__ == "__main__":
    main()
