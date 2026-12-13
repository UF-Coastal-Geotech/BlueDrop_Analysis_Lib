"""
Compare detected drops with the field logs of the Jaber (VT 19986026) and Bilici (VT 14099306) datasets.

The logs are a reference, not ground truth: file numbers were written by hand during the survey, some entries
are approximate ("around there") and some drops are marked bad. Every disagreement should be checked in the
signal before deciding which side is wrong.

Each parser returns log entries: (folder, first file, last file, notes). A single file entry is one logged drop
in that file; a range (dissipation tests, station file ranges) means at least one drop somewhere in it.

    python -m tools.field_log_check --out field_log_check.csv
"""
import argparse
import os
import re
import time
from dataclasses import dataclass

import pandas as pd

import bluedrop as bd

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO_DIR, "test_data")
JABER = os.path.join(DATA, "VT-19986026-Jaber", "Mixed Sediments-Data repository")
BILICI = os.path.join(DATA, "VT-14099306-Bilici")

HEX = re.compile(r"^(?:blog)?([0-9a-f]{3,4})$", re.I)


@dataclass
class Entry:
    folder: str
    first: str
    last: str
    notes: str = ""

    @property
    def is_range(self):
        return self.first != self.last


def file_number(value):
    """'bLog00CD', '00CD', '0158' read by Excel as 158 -> 'bLog00CD' style name, else None."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        value = f"{value:04d}" if 0 <= value <= 9999 else ""
    match = HEX.match(str(value).strip())
    return f"bLog{match.group(1).upper().zfill(4)}.bin" if match else None


def file_range(value):
    """'bLog001B-bLog0029' or '0861-086A' -> (first, last), single file -> (file, file), else None."""
    parts = re.split(r"\s*-\s*", str(value).strip())
    names = [file_number(p) for p in parts]
    if len(names) in (1, 2) and all(names):
        return names[0], names[-1]
    return None


def notes_of(row, skip):
    return "; ".join(str(v) for i, v in row.items() if i not in skip and isinstance(v, str) and v.strip()
                     and not file_range(v) and not re.match(r"^\d{1,2}:\d{2}", v))


# ---------- parsers ----------

def james_river():
    log = os.path.join(JABER, "James River", "Data logsheet.xlsx")
    base = os.path.join(JABER, "James River", "Field measurements", "BD Raw data")
    entries = []
    for day in ("April 21", "April 22", "April 23"):
        df = pd.read_excel(log, sheet_name=day, header=None)
        unit_col, file_col = (1, 3) if day == "April 23" else (0, 2)
        unit = None
        for _, row in df.iterrows():
            u = re.search(r"#\s*([13])", str(row[unit_col]))
            if u:
                unit = u.group(1)
            rng = file_range(row[file_col])
            if rng and unit:
                entries.append(Entry(os.path.join(base, day, f"BD {unit} bin files"), *rng,
                                     notes_of(row, {unit_col, file_col})))
    return entries


def delaware_bay():
    log = os.path.join(JABER, "Delaware Bay", "Field measurements", "Data logsheet.xlsx")
    base = os.path.join(JABER, "Delaware Bay", "Field measurements", "Bluedrop Raw data")
    entries = []
    for sheet, day in (("BD 1-5-14-2019", "May 14th"), ("BD 1-5-15-2019", "May 15th")):
        df = pd.read_excel(log, sheet_name=sheet, header=None)
        for _, row in df.iterrows():
            rng = file_range(row[3])
            if rng:
                entries.append(Entry(os.path.join(base, day, "BD 1 bin files"), *rng, notes_of(row, {3})))
    # BD 2 on May 15th: dissipation tests only (start and end file)
    df = pd.read_excel(log, sheet_name="BD 2-5-15-2019", header=None)
    for _, row in df.iterrows():
        a, b = file_number(row[3]), file_number(row[4])
        if a and b:
            entries.append(Entry(os.path.join(base, "May 15th", "BD 2 bin files"), a, b, "dissipation test"))
    return entries


def york_jaber():
    """The drop tables are blocks of (drop number, time, file) columns below the chirp and core tables."""
    log = os.path.join(JABER, "York River", "Field measurements", "York_datalog.xlsx")
    folders = {"May 27th": "May survey/May 27th/Raw data/Bluedrop/BD bin files", "May 28th": "May survey/May 28th/Raw data/Bluedrop/BD bin files",
               "July 19th": "July survey/July 19th/Raw data/Bluedrop/BD bin files",
               "July 20th": "July survey/July 20th/Raw data/Bluedrop/BD bin files"}
    entries = []
    for sheet, sub in folders.items():
        folder = os.path.join(JABER, "York River", "Field measurements", sub)
        df = pd.read_excel(log, sheet_name=sheet, header=None)
        start = next(i for i, row in df.iterrows() if row.astype(str).str.contains(r"^\s*1(?: to \d+)?\s*$").any() and i > 20)
        for i in range(start, len(df)):
            row = df.iloc[i]
            for j in range(2, df.shape[1]):
                drop = str(row.iloc[j - 2]).strip()
                if not re.match(r"^\d{1,2}(\.0)?( to \d+)?$", drop):
                    continue
                rng = file_range(row.iloc[j])
                if rng:
                    note = " ".join(str(row.iloc[k]) for k in (j + 1,) if k < df.shape[1] and isinstance(row.iloc[k], str))
                    entries.append(Entry(folder, *rng, note))
    return entries


def louisiana():
    entries = []
    for day, name in (("30OCT14", "LouisianaWetlands30OCT14raw"), ("31OCT14", "LouisianaWetlands31OCT14raw"),
                      ("01NOV14", "LouisianaWetlands01NOV14raw")):
        log = os.path.join(BILICI, name, f"{day}_NOLA.xlsx")
        folder = os.path.join(BILICI, name, "Raw")
        for _, df in pd.read_excel(log, sheet_name=None, header=None).items():
            for _, row in df.iterrows():
                if not row.astype(str).str.contains("blueDrop", case=False).any():
                    continue
                values = [v for v in row if isinstance(v, str) and v.lower().startswith("blog")]
                if values and file_number(values[0]):
                    entries.append(Entry(folder, file_number(values[0]), file_number(values[0]), notes_of(row, set())))
                elif values:
                    print(f"{day}: unreadable file name {values[0]!r} in the log, skipped")
    return entries


def york_2016():
    log = os.path.join(BILICI, "YorkRiver05AUG16RAW", "VIMS2016log.xlsx")
    folder = os.path.join(BILICI, "YorkRiver05AUG16RAW", "raw")
    df = pd.read_excel(log, header=None)
    entries = []
    for _, row in df.iterrows():
        if re.match(r"^VIMS", str(row[0])) and file_number(row[6]):
            entries.append(Entry(folder, file_number(row[6]), file_number(row[6]), notes_of(row, {6})))
    return entries


def pea_island_total():
    """Pea Island's log has stations and drop numbers but no files: total logged drops only."""
    df = pd.read_excel(os.path.join(JABER, "Pea Island", "Data logsheet.xlsx"), sheet_name="Data_coordinates_comments")
    return int(df["Drop"].notna().sum())


PARSERS = [james_river, delaware_bay, york_jaber, louisiana, york_2016]


# ---------- comparison ----------

def process(folder, workers, detection=None):
    unit, calibration, fit, _ = bd.best_calibration(folder)
    best = f"BD{unit} {calibration}" + ("" if fit == "fits" else f" ({fit})")
    cfg = bd.SurveyConfig(data_dir=folder, unit=unit, calibration=calibration)
    if detection is not None:
        cfg.detection = detection
    return bd.Survey(cfg).process(workers=workers), best


def check_all(workers=8, detection=None):
    """Comparison table over every log (one row per log entry) and the Pea Island totals."""
    tables = []
    for parse in PARSERS:
        entries = parse()
        for folder in sorted({e.folder for e in entries}):
            if not os.path.isdir(folder):
                continue
            t = time.perf_counter()
            result, calibration = process(folder, workers, detection)
            print(f"{time.strftime('%H:%M:%S')}  log {os.path.relpath(folder, DATA)[-60:]}: {len(result.files)} files "
                  f"({calibration}) in {time.perf_counter() - t:.0f} s", flush=True)
            table = compare([e for e in entries if e.folder == folder], result)
            table.insert(0, "survey", os.path.relpath(folder, DATA))
            table.insert(1, "calibration", calibration)
            table["verdict"] = table.apply(verdict, axis=1)
            tables.append(table)
    pea = os.path.join(JABER, "Pea Island", "Field measurements", "Raw data", "BD bin files")
    result, calibration = process(pea, workers, detection)
    pea_island = {"logged": pea_island_total(), "processed": int(result.drops_table().processed.sum()),
                  "review_files": len(result.needs_review()), "calibration": calibration}
    return pd.concat(tables, ignore_index=True), pea_island


def compare(entries, result):
    """One row per log entry: logged drops vs drops found in the file (or range)."""
    files = {f.file: f for f in result.files}
    names = sorted(files)
    singles = pd.Series([e.first for e in entries if not e.is_range]).value_counts().to_dict()
    rows, done = [], set()
    for e in entries:
        if e.is_range:
            span = [n for n in names if e.first <= n <= e.last]
            found = [f for n in span for f in [files[n]]]
            rows.append({"file": f"{e.first}-{e.last}", "logged": "range", "processed": sum(sum(d.processed for d in f.drops) for f in found),
                         "rejected": sum(sum(bool(d.rejected) for d in f.drops) for f in found),
                         "status": ",".join(sorted({f.status for f in found})) or "missing", "notes": e.notes})
            continue
        if e.first in done:
            continue
        done.add(e.first)
        f = files.get(e.first)
        notes = "; ".join(x.notes for x in entries if x.first == e.first and not x.is_range and x.notes)
        if f is None:
            rows.append({"file": e.first, "logged": singles[e.first], "status": "missing", "notes": notes})
            continue
        rows.append({"file": e.first, "logged": singles[e.first], "processed": sum(d.processed for d in f.drops),
                     "candidates": len(f.drops), "rejected": sum(bool(d.rejected) for d in f.drops), "status": f.status,
                     "reasons": "; ".join(f.reasons), "notes": notes})
    logged = {e.first for e in entries if not e.is_range} | {n for e in entries if e.is_range for n in names if e.first <= n <= e.last}
    for n in names:
        f = files[n]
        if n not in logged and any(d.processed for d in f.drops):
            rows.append({"file": n, "logged": 0, "processed": sum(d.processed for d in f.drops), "candidates": len(f.drops),
                         "rejected": sum(bool(d.rejected) for d in f.drops), "status": f.status, "reasons": "; ".join(f.reasons)})
    return pd.DataFrame(rows)


def verdict(row):
    if row["logged"] == "range":
        return "ok" if row.get("processed", 0) > 0 else ("review" if "needs_review" in row["status"] else "MISSED")
    if row["status"] == "missing":
        return "file missing"
    if row["logged"] == 0:
        return "unlogged drop"
    if row["processed"] == row["logged"]:
        return "ok"
    if row["status"] == "needs_review":
        return "review"
    return "fewer" if row["processed"] < row["logged"] else "more"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="CSV with one row per log entry")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    df, pea_island = check_all(args.workers)
    pd.set_option("display.width", 220)
    df["survey_short"] = df.survey.str.replace(r".*(VT-\d+)-(\w+)/(?:Mixed Sediments-Data repository/)?", r"\2 ", regex=True).str.slice(0, 60)
    single = df[df.logged != "range"]
    print(single.pivot_table(index="survey_short", columns="verdict", values="file", aggfunc="count", fill_value=0).to_string())
    print("\nlogged drops (single file entries):", int(single[single.logged != 0].logged.astype(int).sum()),
          "| found in those files (capped at logged):",
          int(single[single.logged != 0].apply(lambda r: min(r.get("processed", 0) or 0, r.logged), axis=1).sum()))
    ranges = df[df.logged == "range"]
    if len(ranges):
        print("ranges:", ranges.verdict.value_counts().to_dict())
    print(f"Pea Island: {pea_island['logged']} drops logged, {pea_island['processed']} processed, "
          f"{pea_island['review_files']} files for review ({pea_island['calibration']})")
    if args.out:
        df.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
