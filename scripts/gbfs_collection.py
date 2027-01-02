from pathlib import Path
import datetime as dt
import gzip
import requests
import time
import json

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "gbfs"
STATUS_URL = "https://gbfs.citibikenyc.com/gbfs/en/station_status.json"
STATION_INFO_URL = "https://gbfs.citibikenyc.com/gbfs/en/station_information.json"

def station_status() -> Path | None:

    #1: Download response
    with requests.get(STATUS_URL, stream=True, timeout=30) as r:
        r.raise_for_status()

        #2: Read JSON metadata first
        data = r.json()
        last_updated = data["last_updated"]
        day = dt.datetime.fromtimestamp(last_updated, dt.timezone.utc).strftime("%Y-%m-%d")

        path = (RAW_DIR / "station_status" / f"date={day}" / f"{last_updated}.json.gz")

        #3: Skip existing file
        if path.exists():
            print(f"Already exists: {path}")
            return None

        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")

        # Step 4: Save data safely
        try:
            with gzip.open(part, "wt", encoding="utf-8") as f:
                json.dump(data, f)

            # Step 5: Validate and rename
            actual = part.stat().st_size
            part.replace(path)
            print(f"Saved ({actual / 1e6:.2f} MB) -> {path}")
            return path
        except Exception:
            part.unlink(missing_ok=True)
            raise

def station_information() -> Path | None: 
   #1: Download response
    with requests.get(STATION_INFO_URL, stream=True, timeout=30) as r:
        r.raise_for_status()

        #2: Read JSON metadata first
        data = r.json()
        last_updated = data["last_updated"]
        day = dt.datetime.fromtimestamp(last_updated, dt.timezone.utc).strftime("%Y-%m-%d")

        path = (RAW_DIR / "station_info" / f"date={day}" / f"{last_updated}.json.gz")

        #3: Skip existing file
        if path.exists():
            print(f"Already exists: {path}")
            return None

        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")

        # Step 4: Save data safely
        try:
            with gzip.open(part, "wt", encoding="utf-8") as f:
                json.dump(data, f)

            # Step 5: Validate and rename
            actual = part.stat().st_size
            part.replace(path)
            print(f"Saved ({actual / 1e6:.2f} MB) -> {path}")
            return path
        except Exception:
            part.unlink(missing_ok=True)
            raise


def info_collected_today() -> bool:
    """True if a station_information snapshot already exists for today (UTC)"""
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    return any((RAW_DIR / "station_info" / f"date={today}").glob("*.json.gz"))


def main() -> None:
    """Poll station_status every 60 s and station_information once a day, until stopped"""
    while True:
        start = time.monotonic()

        # each feed has its own try: one failing must not stop the loop or the other feed
        try:
            station_status()
        except Exception as e:
            print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} status failed: {e}")
        try:
            if not info_collected_today():
                station_information()
        except Exception as e:
            print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} info failed: {e}")

        time.sleep(max(0, 60 - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
