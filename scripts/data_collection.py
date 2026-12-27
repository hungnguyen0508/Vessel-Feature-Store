from dateutil.relativedelta import relativedelta
from pathlib import Path
import datetime as dt 
import requests
import argparse
import shutil
import zipfile

BASE_URL = "https://s3.amazonaws.com/tripdata"
# repo folder
PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "citibike" / "zips"
UNZIP_DIR = PROJECT_ROOT / "data" / "raw" / "citibike" / "csv"
MIN_MONTH = dt.date(2021, 2, 1)   # new schema starts from 1/2/2021
FILE_NAME = "-citibike-tripdata.zip"
# CSV_FILE_NAME = f"-citibike-tripdata.csv.zip"


def download_file(file_name: str, overwrite: bool = False) -> Path:
    """Download 1 file from bucket to RAW_DIR. skip file already downloaded, nested year logic added here"""

    # parents for automatically create parent directory if not exist, exists_ok to not notify if directory already exists
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    final_path = RAW_DIR / file_name
    part_path = final_path.with_name(final_path.name + ".part") # add .part into current file name

    # 1. Check Idempotency, skip if folder existed. 
    if final_path.exists() and not overwrite:
        print(f"skip {file_name} (already existed)")
        return final_path

    url = f"{BASE_URL}/{file_name}"
    # stream = False default download the whole file into RAM before returning response
    # 2. stream=True: do not ingest whole file into RAM but chunk; timeout: không treo mãi
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()                      # 403/404 -> ném HTTPError
        expected = int(r.headers.get("Content-Length", 0))

        # 3. send each chunk 1 MB into file .part, mode as "wb" (binary)
        with open(part_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)

    # 4. Check amount before finishing
    actual = part_path.stat().st_size
    if expected and actual != expected:
        part_path.unlink()
        raise IOError(f"{file_name}: download missing ({actual}/{expected} bytes)")

    # 5. change .part -> final file name (never final if the file is in the process of download)
    part_path.replace(final_path)
    print(f"saved  {file_name} ({actual / 1e6:.1f} MB) -> {final_path}")
    return final_path 


def extract_member(year_zip: Path, month: dt.date) -> Path:
    """From a yearly zip (e.g. 2021-citibike-tripdata.zip), copy out the monthly zip
    (e.g. 202102-citibike-tripdata.zip) into RAW_DIR. Skip if it is already there."""
    target = f"{month:%Y%m}{FILE_NAME}"
    dst = RAW_DIR / target
    if dst.exists():
        print(f"skip {target} (already extracted from {year_zip.name})")
        return dst

    with zipfile.ZipFile(year_zip) as z:
        # search by name ending instead of hardcoding the inner folder; drop macOS junk copies
        # z.namelist() list all file and folder inside ZIP.
        members = [n for n in z.namelist() if n.endswith(target) and "__MACOSX" not in n]
        if not members:
            raise FileNotFoundError(f"{target} not found in {year_zip.name}")
        part = dst.with_name(dst.name + ".part")
        with z.open(members[0]) as src, open(part, "wb") as out: # open monthly zip inside yearly ZIP and open temp file to write binary data
            shutil.copyfileobj(src, out, length=1024 * 1024)   # stream, not into RAM, copy data from src to out. 
    part.replace(dst)
    print(f"saved  {target} (from {year_zip.name})")
    return dst


def extract_month(zip_path: Path, month: dt.date) -> Path:
    """Unzip one monthly zip into UNZIP_DIR/month=YYYY-MM/ (csv files only).
    Writes into a .tmp folder first and renames it at the end, so a half-done month never looks finished."""
    out_dir = UNZIP_DIR / f"{month:%Y-%m}" # sink directory
    tmp_dir = out_dir.with_name(out_dir.name + ".tmp") # temp sink directory when extracting

    if tmp_dir.exists():                 # leftovers of an interrupted run
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)

    n_csv = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = Path(info.filename).name          # file name only: drops sub-folders (and zip-slip paths)
            if (info.is_dir()
                    or "__MACOSX" in info.filename
                    or name.startswith("._")
                    or not name.endswith(".csv")):
                continue
            with z.open(info) as src, open(tmp_dir / name, "wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
            n_csv += 1

    # checks before calling the month done
    if n_csv == 0:
        shutil.rmtree(tmp_dir)
        raise ValueError(f"{zip_path.name}: no csv inside (print z.namelist() to see what is there)")
    for csv_file in tmp_dir.glob("*.csv"):
        with open(csv_file, encoding="utf-8") as fh:
            header = fh.readline().lstrip("\ufeff").replace('"', "")
        if not header.startswith("ride_id"):
            raise ValueError(f"{csv_file.name}: unexpected header (old schema?): {header[:80]}")

    # replace the old partition (only happens with --overwrite)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    tmp_dir.replace(out_dir)
    print(f"extracted {n_csv} csv -> {out_dir}")
    return out_dir


def parse_month(value: str) -> dt.date:
    """Check data type for each date argument input by user"""
    try:
        month = dt.datetime.strptime(value, "%Y-%m").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' The input is not as YYYY-MM format")
    if month < MIN_MONTH:
        raise argparse.ArgumentTypeError(f"{value} < 2021-02 (old schema, not supported)")
    return month


def month_range(start: dt.date, end: dt.date) -> list[dt.date]:
    """ Collect all the months downloaded if input has start and end date"""
    if start > end:
        raise ValueError(f"start {start:%Y-%m} > end {end:%Y-%m}")
    months, m = [], start
    while m <= end:
        months.append(m)
        m += relativedelta(months=1)
    return months

def collect_month(month: dt.date, overwrite: bool = False) -> Path:
    """Download + extract one month. --overwrite only re-extracts the csv; downloaded zips are reused."""
    out_dir = UNZIP_DIR / f"month={month:%Y-%m}"

    # month already extracted -> nothing to do (no download, no unzip)
    if out_dir.exists() and not overwrite:
        print(f"skip {month:%Y-%m} ({out_dir.name} already exists)")
        return out_dir

    if month.year < 2024:
        # before 2024 the bucket has one zip per year, with the monthly zips inside it
        year_zip = download_file(f"{month.year}{FILE_NAME}")
        month_zip = extract_member(year_zip, month)
    else:
        month_zip = download_file(f"{month:%Y%m}{FILE_NAME}")

    return extract_month(month_zip, month)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download rides by Citi Bike by Month")
    group = parser.add_mutually_exclusive_group(required=True)   # chọn 1 trong 2 cách
    # argument signed using group still managed by parser, group responsible for setting constraint between arguments defined. 
    group.add_argument("--month", type=parse_month, help="1 monthly download, e.g. 2024-06")
    group.add_argument("--start", type=parse_month, help="first month")
    parser.add_argument("--end", type=parse_month, help="last month(accompanied by --start)")
    parser.add_argument("--overwrite", action="store_true", help="re-extract the csv even if the month exists (zips are reused)")
    args = parser.parse_args()

    if args.month:
        months = [args.month]
    else:
        if args.end is None:
            parser.error("--start needs to have --end")
        months = month_range(args.start, args.end)

    for m in months:
        collect_month(m, args.overwrite)   
    
if __name__ == "__main__":
    main()
