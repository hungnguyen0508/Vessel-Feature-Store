import requests
import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "holiday"

def year_range(start: int, end:int) -> list[int]: 
    """Collect all the years downlaoded if input has start and end year"""
    if start > end: 
        raise ValueError(f"start year ({start}) is after end year ({end})")
    years, y = [], start
    while y <= end: 
        years.append(y)
        y+= 1 
    return years

def download_holiday(url: str, file_name: str, overwrite: bool = False) -> Path: 
    final_path = RAW_DIR / file_name
    part_path = final_path.with_name(final_path.name + ".part")

    # Check idempotency
    if final_path.exists() and not overwrite: 
        print(f"skip {file_name} (already existed)")
        return final_path 

    with requests.get(url, stream = True, timeout = 60) as r: 
        r.raise_for_status()
        expected = int(r.headers.get("Content-Length", 0))

        with open(part_path, "wb") as f: 
            for chunk in r.iter_content(chunk_size= 1024 * 1024): # write every 1MB each chunk\
                f.write(chunk)

    # Check amount before finishing
    actual = part_path.stat().st_size
    if expected and actual != expected: 
        part_path.unlink()
        raise IOError(f"{file_name}: download missing ({actual}/{expected} bytes)")

    # change .part to final file name
    part_path.replace(final_path)
    print(f"saved  {file_name} ({actual / 1e6:.1f} MB) -> {final_path}")
    return final_path

def collect_holiday(country:str, year:int, overwrite: bool = False) -> Path:
    RAW_DIR.mkdir(parents = True, exist_ok = True)
    file_name = f"{country}_{year}.json"
    url = f"https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
    return download_holiday(url, file_name, overwrite)

def main() -> None:
    parser = argparse.ArgumentParser(description='Download holidays in the US for a specific year')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--year", type = int, help = "1 year download e.g 2026")
    group.add_argument("--start", type = int, help = "start year to download e.g. 2024")
    parser.add_argument("--country", type = str, required=True, help = "country in ISO 3166-1  alpha-2 code format")
    parser.add_argument("--end", type = int, help = "end year download e.g. 2026")
    parser.add_argument("--overwrite", action="store_true", help = "re-extract holiday in a year for a specific country")
    args = parser.parse_args()

    if args.year:
        # if args.year < 2025: 
        #     print("Data is only avaialble 2025 backwards")
        #     return None
        years = [args.year]
    else:
        if args.end is None: 
            parser.error("--start needs to have --end")
        # elif args.start < 2025: 
        #     print("Data is only avaialble 2025 backwards")
            # return None
        years = year_range(args.start, args.end)

    for year in years: 
        collect_holiday(args.country, year, args.overwrite)

if __name__ == "__main__": 
    main()