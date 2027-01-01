"""
downloads/ ki PDFs -> mahine-war Parquet.

    python scripts/download_causelists.py
    python scraper/update_balochistan.py

Jo PDF jaanch mein fail ho woh save nahi hoti: rejected/ mein copy hoti hai aur script fail (exit 1) hoti hai.
"""
import os
import shutil
import sys
from pathlib import Path

import pandas as pd

from balochistan_parser import BENCHES, ParseError, parse_pdf

ROOT = Path(__file__).resolve().parent.parent
DOWNLOADS, REJECTED = ROOT / "downloads", ROOT / "rejected"
DATA = ROOT / "data" / "balochistan" / "cases"
LOG = ROOT / "data" / "balochistan" / "update_log.csv"


def save(new):
    for month, part in new.groupby(new["Date"].dt.strftime("%Y-%m")):
        path = DATA / f"{month}.parquet"
        template = pd.read_parquet(path if path.exists() else sorted(DATA.glob("*.parquet"))[-1])
        old = template if path.exists() else template.iloc[0:0]
        part = part.reindex(columns=template.columns)
        part["Quality"] = "ok"
        for c in ("CMAs_Unverified", "Raw_Text"):
            part[c] = ""
        part = part.astype(template.dtypes.to_dict())
        keys = pd.MultiIndex.from_frame(part[["City", "Source_File"]]).unique()
        stay = old[~pd.MultiIndex.from_frame(old[["City", "Source_File"]]).isin(keys)]
        out = pd.concat([stay, part], ignore_index=True) if len(stay) else part
        out = out.sort_values(["Date", "City", "Source_File", "Page"], kind="stable").reset_index(drop=True)
        if path.exists() and out.equals(old):
            continue
        out.to_parquet(path.with_suffix(".tmp"), compression="zstd", index=False)
        os.replace(path.with_suffix(".tmp"), path)
        print(f"[SAVE] {path.name}: {len(out):,} rows")


def write_log():
    d = pd.concat(pd.read_parquet(p, columns=["City", "Date"]) for p in sorted(DATA.glob("*.parquet")))
    t = d.groupby(["Date", "City"]).size().unstack(fill_value=0)
    t = t.reindex(pd.bdate_range(t.index.min(), t.index.max()).union(t.index), fill_value=0)
    t.index.name = "Date"
    t["Total"] = t.sum(axis=1)
    t.to_csv(LOG, date_format="%Y-%m-%d")


def main():
    pdfs = [p for p in sorted(DOWNLOADS.glob("*/*.pdf")) if any(p.parent.name.startswith(k) for k in BENCHES)]
    rows, bad = [], []
    for p in pdfs:
        try:
            r = parse_pdf(p, p.parent.name)
            rows += r
            print(f"[OK]   {p.parent.name}/{p.name}: {len(r)} cases")
        except ParseError as e:
            bad.append(p)
            (REJECTED / p.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, REJECTED / p.parent.name / p.name)
            print(f"[ROKA] {p.parent.name}/{p.name}: {e}")
    if rows:
        df = pd.DataFrame(rows)
        df["Date"] = pd.to_datetime(df["Date"]).astype("datetime64[us]")
        df["Judge_Count"] = df["Judges"].str.count(" & ") + 1
        save(df)
        write_log()
    print(f"\nPDFs: {len(pdfs)} | save: {len(pdfs) - len(bad)} | roki gayin: {len(bad)}")
    if not pdfs:
        print("[ALERT] Koi PDF nahi mili.")
    return 1 if bad or not pdfs else 0


if __name__ == "__main__":
    sys.exit(main())
