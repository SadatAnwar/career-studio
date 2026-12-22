"""applications.csv: the job application tracker's data. Shared by server.py and resume.py.

The CSV is the source of truth and safe to edit by hand (keep the header row).
Columns you add yourself are kept when the dashboard writes the file.
"""
import csv
import os
import re
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "applications.csv"

FIELDS = ["id", "company", "role", "location", "link", "status", "seen", "applied",
          "channel", "referrer", "folder", "next_step", "next_date", "notes", "updated"]
STATUSES = ["interested", "preparing", "applied", "interviewing", "offer",
            "rejected", "withdrawn", "closed"]
CHANNELS = ["", "referral", "direct", "recruiter", "other"]
DATE_FIELDS = {"seen", "applied", "next_date"}


def today():
    return date.today().isoformat()


def read():
    """Return (fieldnames, rows). Unknown columns in the file are kept."""
    if not CSV_PATH.exists():
        return list(FIELDS), []
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        extra = [c for c in (reader.fieldnames or []) if c and c not in FIELDS]
        rows = [{k: (v or "") for k, v in r.items() if k} for r in reader]
    fields = FIELDS + extra
    return fields, [{k: r.get(k, "") for k in fields} for r in rows]


def write(fields, rows):
    """Write atomically, so a crash never leaves a half-written CSV."""
    fd, tmp = tempfile.mkstemp(dir=ROOT, prefix=".applications.", suffix=".csv.tmp")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, CSV_PATH)


def clean(data):
    """Keep known fields only and validate them. Raises ValueError on bad input."""
    out = {}
    for key in FIELDS:
        if key in ("id", "updated") or key not in data:
            continue
        value = str(data[key] or "").strip().replace("\r", "")
        if key in DATE_FIELDS and value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError(f"{key} must be a date like 2027-01-31")
        if key == "status" and value not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if key == "channel" and value not in CHANNELS:
            raise ValueError(f"channel must be one of {', '.join(c for c in CHANNELS if c)}")
        if key == "link" and value and not re.match(r"https?://", value):
            raise ValueError("link must start with http:// or https://")
        if key == "folder" and value and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", value):
            raise ValueError("folder must be an applications/ slug like 2027-01-acme-engineer")
        out[key] = value
    return out


def _stamp(row):
    if row.get("status") in ("applied", "interviewing", "offer") and not row.get("applied"):
        row["applied"] = today()
    row["updated"] = today()


def create(data):
    fields, rows = read()
    row = {k: "" for k in fields}
    row.update({"status": "interested", "seen": today()})
    row.update(clean(data))
    row["id"] = str(max([int(r["id"]) for r in rows if r["id"].isdigit()] + [0]) + 1)
    _stamp(row)
    rows.append(row)
    write(fields, rows)
    return row


def update(app_id, data):
    fields, rows = read()
    for row in rows:
        if row["id"] == str(app_id):
            row.update(clean(data))
            _stamp(row)
            write(fields, rows)
            return row
    raise KeyError(app_id)


def delete(app_id):
    fields, rows = read()
    kept = [r for r in rows if r["id"] != str(app_id)]
    if len(kept) == len(rows):
        raise KeyError(app_id)
    write(fields, kept)
