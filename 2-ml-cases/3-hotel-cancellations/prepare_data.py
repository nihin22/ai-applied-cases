"""Prepare the hotel data for Orange Data Mining.

historical.csv -> historical_orange.tab   (training data, IsCanceled marked as the target)
planned_reservations.csv -> planned_orange.tab   (the 200 planned reservations, same columns, no target)

Cleaning
 * strips the padding in text values ("BB " -> "BB", "No Deposit     " -> "No Deposit")
 * removes columns that would leak the answer or are unknown when a reservation is made:
   ReservationStatus and ReservationStatusDate (they record the cancellation itself),
   AssignedRoomType (only decided at check-in) and ArrivalDateYear (the planned stays are in another year)
 * adds TotalNights = weekend + week nights
The .tab format tells Orange which column is the target (class) and which columns are text, numbers or IDs.

Run:  py prepare_data.py            (download the Google Sheet as CSV first: File -> Download -> .csv,
                                     save it here as planned_reservations.csv)
"""
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DROP = ["ReservationStatus", "ReservationStatusDate", "AssignedRoomType", "ArrivalDateYear"]
DISCRETE = ["ArrivalDateMonth", "Meal", "DistributionChannel", "IsRepeatedGuest", "ReservedRoomType",
            "DepositType", "CustomerType"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def clean(df):
    df = df.copy()
    df.columns = [c.strip() for c in df.columns]
    for c in df.columns:
        if df[c].dtype == object or str(df[c].dtype).startswith("str"):
            df[c] = df[c].astype(str).str.strip()
    if {"StaysInWeekendNights", "StaysInWeekNights"} <= set(df.columns):
        df["TotalNights"] = df["StaysInWeekendNights"] + df["StaysInWeekNights"]
    return df


def write_tab(df, path, target=None, meta=()):
    """Orange .tab: row 1 names, row 2 types, row 3 flags (class / meta)."""
    types, flags = [], []
    for c in df.columns:
        if c in meta:
            types.append("string" if df[c].dtype == object else "continuous"); flags.append("meta")
        elif c == target:
            types.append("discrete"); flags.append("class")
        elif c in DISCRETE or df[c].dtype == object or str(df[c].dtype).startswith("str"):
            types.append("discrete"); flags.append("")
        else:
            types.append("continuous"); flags.append("")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(df.columns) + "\n" + "\t".join(types) + "\n" + "\t".join(flags) + "\n")
        df.to_csv(f, sep="\t", header=False, index=False)


hist = clean(pd.read_csv(os.path.join(HERE, "historical.csv")))
hist["IsCanceled"] = hist["IsCanceled"].map({0: "no", 1: "yes"})
train = hist.drop(columns=[c for c in DROP if c in hist.columns])
write_tab(train, os.path.join(HERE, "historical_orange.tab"), target="IsCanceled")
print(f"historical_orange.tab: {len(train)} rows, {train.shape[1] - 1} input columns, "
      f"cancellation rate {(train.IsCanceled == 'yes').mean():.1%}")

planned_path = os.path.join(HERE, "planned_reservations.csv")
if os.path.exists(planned_path):
    with open(planned_path, "rb") as fh:
        is_excel = fh.read(2) == b"PK"              # .xlsx saved with a .csv name (Google Sheets "Microsoft Excel")
    if is_excel:
        planned = clean(pd.read_excel(planned_path, sheet_name=0))
    else:
        try:
            planned = clean(pd.read_csv(planned_path, encoding="utf-8-sig"))
        except UnicodeDecodeError:
            planned = clean(pd.read_csv(planned_path, encoding="cp1252"))
    id_cols = [c for c in planned.columns if c.lower() in ("id", "reservationid", "bookingid", "reservation_id")]
    if not id_cols:
        planned.insert(0, "ReservationID", range(1, len(planned) + 1))
        id_cols = ["ReservationID"]
    keep = [c for c in planned.columns if c in train.columns or c in id_cols or c in ("ArrivalDateYear",)]
    planned = planned[keep].drop(columns=[c for c in ("IsCanceled",) if c in keep])
    missing = [c for c in train.columns if c not in planned.columns and c != "IsCanceled"]
    write_tab(planned, os.path.join(HERE, "planned_orange.tab"), meta=id_cols + ["ArrivalDateYear"])
    print(f"planned_orange.tab: {len(planned)} rows" + (f" – WARNING missing columns: {missing}" if missing else ""))
else:
    print("planned_reservations.csv not found – download the Google Sheet as CSV into this folder and rerun.")
