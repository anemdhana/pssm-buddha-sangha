#!/usr/bin/env python3
"""
Import PSSM Buddha Sangha Google Form responses into the people registry.

Source: CSV export of the linked Responses sheet
  (Form → Responses → Link to Sheets → File → Download → CSV).

Rules (agreed):
  - Duplicate mobile → keep the latest Timestamp row
  - Relationship + Primary Mobile set → attach under that primary only (no own people row)
  - Filled by → log only
  - ID type → leave blank
  - Place → comma-separated; parsed into village/city/district/state/country by Place type
  - Passport-size Photo / ID Proof → download Drive links into data URLs
  - No stay bookings (allot later)

Usage:
  pip install -r scripts/requirements-db.txt
  python scripts/import_sangha_registry_form.py --file path/to/responses.xlsx --dry-run
  python scripts/import_sangha_registry_form.py --file path/to/responses.csv
  python scripts/import_sangha_registry_form.py --file path/to/responses.xlsx --only-mobile 9841122364
"""

from __future__ import annotations

import argparse
import base64
import csv
import http.cookiejar
import mimetypes
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _require_mongo():
    try:
        from pymongo.errors import PyMongoError
        from sangha_mongo_common import bcrypt_hash, composed_password, connect, utc_now
    except ImportError:
        print(
            "Install deps first:  pip install -r scripts/requirements-db.txt",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    return PyMongoError, bcrypt_hash, composed_password, connect, utc_now

# ---------------------------------------------------------------------------
# Column aliases (Google Forms may rename slightly)
# ---------------------------------------------------------------------------

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": ("timestamp", "time stamp"),
    "filled_by": ("filled by", "volunteer", "volunteer's name"),
    "full_name": ("full name", "visitor full name", "name"),
    "mobile": ("mobile number", "visitor mobile", "mobile"),
    "relationship": ("relationship", "relation"),
    "primary_mobile": ("primary mobile", "primary mobile number"),
    "gender": ("gender",),
    "age_group": ("age group", "age"),
    "birth_day": ("birth date (day)", "birth date", "birth day", "day"),
    "birth_month": ("birth month", "month"),
    "meditation": ("meditation", "how long into meditation"),
    "place_type": ("place type",),
    "place": ("place", "village / town / city", "location"),
    "live_photo": (
        "passport-size photo",
        "passport size photo",
        "passport photo",
        "live photo",
        "photo",
    ),
    "id_proof": (
        "id proof (aadhaar or another id)",
        "id proof",
        "id proof photo",
        "identity proof",
    ),
}

MONTH_NAMES = {
    "january": "01",
    "jan": "01",
    "february": "02",
    "feb": "02",
    "march": "03",
    "mar": "03",
    "april": "04",
    "apr": "04",
    "may": "05",
    "june": "06",
    "jun": "06",
    "july": "07",
    "jul": "07",
    "august": "08",
    "aug": "08",
    "september": "09",
    "sep": "09",
    "sept": "09",
    "october": "10",
    "oct": "10",
    "november": "11",
    "nov": "11",
    "december": "12",
    "dec": "12",
}

MEDITATION_MAP = {
    "very new": "new",
    "new": "new",
    "new to meditation": "new",
    "under 1 year": "1",
    "under 1 yr": "1",
    "1-2 years": "2",
    "1–2 years": "2",
    "1 to 2 years": "2",
    "2-5 years": "4",
    "2–5 years": "4",
    "2 to 5 years": "4",
    "over 5 years": "6",
    "over 5 yr": "6",
    "> 5 yr": "6",
    ">5 years": "6",
}

COUNTRY_WORDS = {"india", "bharat", "भारत"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def normalize_header(value: str) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("\ufeff", "")
    text = re.sub(r"\s+", " ", text)
    return text


def pick_column(fieldnames: list[str], key: str) -> str | None:
    aliases = COLUMN_ALIASES[key]
    normalized = {normalize_header(name): name for name in fieldnames}
    for alias in aliases:
        if alias in normalized:
            return normalized[alias]
    # soft contains match
    for alias in aliases:
        for norm, original in normalized.items():
            if alias in norm:
                return original
    return None


def cell_text(value: Any) -> str:
    """Normalize Excel/CSV cell values to plain strings."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value).strip()
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def cell(row: dict[str, Any], columns: dict[str, str | None], key: str) -> str:
    col = columns.get(key)
    if not col:
        return ""
    return cell_text(row.get(col))


def normalize_mobile(value: Any) -> str:
    digits = "".join(ch for ch in cell_text(value) if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    text = cell_text(value)
    if not text:
        return datetime.min.replace(tzinfo=timezone.utc)
    formats = (
        "%Y/%m/%d %I:%M:%S %p",  # Sheets often
        "%Y-%m-%d %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%m/%d/%Y %H:%M",
    )
    for fmt in formats:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def normalize_gender(value: str) -> str:
    key = value.strip().lower()
    if key.startswith("m"):
        return "male"
    if key.startswith("f"):
        return "female"
    return key


def normalize_age_group(value: str) -> str:
    key = value.strip().lower()
    if key.startswith("c"):
        return "child"
    if key.startswith("s"):
        return "senior"
    if key.startswith("a"):
        return "adult"
    return key or "adult"


def normalize_birth_day(value: str) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return ""
    day = int(digits[:2])
    if day < 1 or day > 31:
        return ""
    return f"{day:02d}"


def normalize_birth_month(value: str) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if text in MONTH_NAMES:
        return MONTH_NAMES[text]
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits:
        month = int(digits[:2])
        if 1 <= month <= 12:
            return f"{month:02d}"
    # "November 2020" style → first token
    first = re.split(r"[\s,/|-]+", text)[0]
    if first in MONTH_NAMES:
        return MONTH_NAMES[first]
    return ""


def normalize_meditation(value: str) -> str:
    key = str(value or "").strip().lower()
    key = key.replace("—", "-").replace("–", "-")
    if key in MEDITATION_MAP:
        return MEDITATION_MAP[key]
    compact = re.sub(r"\s+", " ", key)
    if compact in MEDITATION_MAP:
        return MEDITATION_MAP[compact]
    return key


def normalize_place_kind(value: str) -> str:
    key = value.strip().lower()
    return "rural" if key.startswith("r") else "urban"


def looks_like_country(part: str) -> bool:
    return part.strip().lower() in COUNTRY_WORDS


def parse_place(place_text: str, place_type: str) -> dict[str, str]:
    """Parse comma-separated place into PlaceInfo fields."""
    kind = normalize_place_kind(place_type) if place_type else "urban"
    parts = [p.strip() for p in str(place_text or "").split(",") if p.strip()]
    out: dict[str, str] = {
        "kind": kind,
        "village": "",
        "town": "",
        "district": "",
        "city": "",
        "state": "",
        "country": "",
    }
    if not parts:
        return out

    if looks_like_country(parts[-1]):
        out["country"] = parts[-1]
        parts = parts[:-1]
    else:
        out["country"] = "India"

    n = len(parts)
    if kind == "rural":
        if n == 1:
            out["village"] = parts[0]
        elif n == 2:
            out["village"], out["district"] = parts[0], parts[1]
        elif n == 3:
            out["village"], out["district"], out["state"] = parts[0], parts[1], parts[2]
        else:
            out["village"], out["district"], out["state"] = parts[0], parts[1], parts[2]
            if not out["country"] or out["country"] == "India":
                # leftover after village,district,state
                if n > 3 and looks_like_country(parts[3]):
                    out["country"] = parts[3]
                elif n > 3:
                    out["state"] = ", ".join(parts[2:])
    else:
        if n == 1:
            out["city"] = parts[0]
        elif n == 2:
            out["city"], out["state"] = parts[0], parts[1]
        elif n == 3:
            # City, District, State  OR  City, State, Country(already peeled)
            out["city"], out["district"], out["state"] = parts[0], parts[1], parts[2]
        else:
            out["city"], out["district"], out["state"] = parts[0], parts[1], parts[2]
            if n > 3 and not looks_like_country(parts[3]):
                out["state"] = ", ".join(parts[2:])
    return out


def extract_drive_file_id(url: str) -> str | None:
    text = str(url or "").strip()
    if not text:
        return None
    # First URL if multiple
    text = re.split(r"[\s,]+", text)[0]
    patterns = (
        r"/file/d/([a-zA-Z0-9_-]+)",
        r"[?&]id=([a-zA-Z0-9_-]+)",
        r"/open\?id=([a-zA-Z0-9_-]+)",
        r"/uc\?.*id=([a-zA-Z0-9_-]+)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{20,}", text):
        return text
    return None


def _looks_like_html(data: bytes, content_type: str) -> bool:
    head = data[:200].lower()
    if b"<!doctype html" in head or b"<html" in head:
        return True
    return "text/html" in (content_type or "").lower()


def _read_drive_bytes(file_id: str, timeout: int = 45) -> tuple[bytes, str]:
    """Download a Drive file; handle the large-file confirm interstitial when needed.

    Form upload files must be shared at least as \"Anyone with the link\" (Viewer),
    otherwise Google returns a Sign-in HTML page.
    """
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    ua = {"User-Agent": "Mozilla/5.0 (compatible; pssm-sangha-import/1.0)"}

    def open_url(url: str) -> tuple[bytes, str, str]:
        req = urllib.request.Request(url, headers=ua)
        with opener.open(req, timeout=timeout) as resp:
            return resp.read(), (resp.headers.get("Content-Type") or ""), resp.geturl()

    data, content_type, final_url = open_url(
        f"https://drive.google.com/uc?export=download&id={file_id}&confirm=t"
    )

    if _looks_like_html(data, content_type):
        html = data.decode("utf-8", errors="ignore")
        if re.search(r"accounts\.google\.com|Sign in|You need access", html, re.I):
            raise RuntimeError(
                f"Drive file not publicly readable (sign-in required): {file_id}"
            )
        token_match = re.search(r"confirm=([0-9A-Za-z_-]+)", html)
        if not token_match:
            token_match = re.search(r'name="confirm"\s+value="([^"]+)"', html)
        if token_match:
            confirm = token_match.group(1)
            data, content_type, final_url = open_url(
                f"https://drive.google.com/uc?export=download&confirm={confirm}&id={file_id}"
            )

    if _looks_like_html(data, content_type):
        raise RuntimeError(f"Drive download blocked or not shared publicly: {file_id}")

    # Reject tiny/non-image payloads
    mime = content_type.split(";")[0].strip() if content_type else ""
    if not mime.startswith("image/") and not data.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF")):
        if not mime or mime == "application/octet-stream":
            guessed, _ = mimetypes.guess_type(final_url)
            mime = guessed or "image/jpeg"
        if not str(mime).startswith("image/") and not data.startswith(
            (b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF")
        ):
            raise RuntimeError(f"Drive download was not an image ({mime}): {file_id}")
    elif not mime.startswith("image/"):
        if data.startswith(b"\xff\xd8"):
            mime = "image/jpeg"
        elif data.startswith(b"\x89PNG"):
            mime = "image/png"
        elif data.startswith(b"GIF8"):
            mime = "image/gif"
        elif data.startswith(b"RIFF"):
            mime = "image/webp"
        else:
            mime = mime or "image/jpeg"
    return data, mime


def drive_url_to_data_url(url: str, cache: dict[str, str]) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if text.startswith("data:"):
        return text
    file_id = extract_drive_file_id(text)
    cache_key = file_id or text
    if cache_key in cache:
        return cache[cache_key]
    if not file_id:
        # Direct image URL
        if text.startswith("http"):
            req = urllib.request.Request(text, headers={"User-Agent": "pssm-sangha-import/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = resp.read()
                mime = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0]
            data_url = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
            cache[cache_key] = data_url
            return data_url
        return ""
    data, mime = _read_drive_bytes(file_id)
    data_url = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
    cache[cache_key] = data_url
    return data_url


def is_member_row(primary_mobile: str, own_mobile: str) -> bool:
    if not primary_mobile:
        return False
    if own_mobile and primary_mobile == own_mobile:
        return False
    return True


def member_dedupe_key(primary_mobile: str, mobile: str, name: str, relation: str) -> str:
    if mobile:
        return f"{primary_mobile}|m:{mobile}"
    return f"{primary_mobile}|n:{name.lower()}|r:{(relation or '').lower()}"


def map_row(
    row: dict[str, str],
    columns: dict[str, str | None],
    *,
    skip_photos: bool,
    photo_cache: dict[str, str],
) -> dict[str, Any] | None:
    filled_by = cell(row, columns, "filled_by")
    full_name = cell(row, columns, "full_name")
    mobile = normalize_mobile(cell(row, columns, "mobile"))
    primary_mobile = normalize_mobile(cell(row, columns, "primary_mobile"))
    relationship = cell(row, columns, "relationship")
    ts_col = columns.get("timestamp")
    ts = parse_timestamp(row.get(ts_col) if ts_col else None)

    if not full_name:
        return None
    # Member without own mobile is allowed; primary must have mobile.
    # Relationship=Self with Primary Mobile == own mobile → primary.
    member = is_member_row(primary_mobile, mobile)
    if not member and not mobile:
        return None

    live_photo = ""
    id_proof = ""
    if not skip_photos:
        try:
            live_photo = drive_url_to_data_url(cell(row, columns, "live_photo"), photo_cache)
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            print(f"  WARN photo download failed ({full_name}): {exc}", file=sys.stderr)
        try:
            id_proof = drive_url_to_data_url(cell(row, columns, "id_proof"), photo_cache)
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            print(f"  WARN id-proof download failed ({full_name}): {exc}", file=sys.stderr)

    place = parse_place(cell(row, columns, "place"), cell(row, columns, "place_type"))
    return {
        "timestamp": ts,
        "filled_by": filled_by,
        "is_member": member,
        "primary_mobile": primary_mobile,
        "person": {
            "fullName": full_name,
            "mobile": mobile,
            "gender": normalize_gender(cell(row, columns, "gender")),
            "ageGroup": normalize_age_group(cell(row, columns, "age_group")),
            "birthDate": normalize_birth_day(cell(row, columns, "birth_day")),
            "birthMonth": normalize_birth_month(cell(row, columns, "birth_month")),
            "meditation": normalize_meditation(cell(row, columns, "meditation")),
            "place": place,
            "livePhoto": live_photo,
            "idProofPhoto": id_proof,
            "idType": "",
            "relation": relationship,
        },
    }


def latest_by_key(rows: list[dict[str, Any]], key_fn) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = key_fn(row)
        if not key:
            continue
        prev = best.get(key)
        if prev is None or row["timestamp"] >= prev["timestamp"]:
            best[key] = row
    return list(best.values())


def upsert_primary(db, mapped: dict[str, Any], *, dry_run: bool) -> str:
    person = mapped["person"]
    mobile = person["mobile"]
    if dry_run:
        return "insert"

    _, bcrypt_hash, composed_password, _, utc_now = _require_mongo()
    now = utc_now()
    existing = db["people"].find_one({"mobile": mobile})

    doc: dict[str, Any] = {
        "mobile": mobile,
        "fullName": person["fullName"],
        "gender": person["gender"],
        "ageGroup": person["ageGroup"],
        "birthDate": person["birthDate"],
        "birthMonth": person["birthMonth"],
        "meditation": person["meditation"],
        "place": person["place"],
        "idType": "",
        "updatedAt": now,
        # Form row is source of truth for photos on import (may be empty if Drive blocked).
        "livePhoto": person.get("livePhoto") or "",
        "idProofPhoto": person.get("idProofPhoto") or "",
    }

    if existing:
        update = {
            **doc,
            "passwordHash": existing.get("passwordHash") or "",
            "roles": existing.get("roles") or [],
            "members": existing.get("members") or [],
            "createdAt": existing.get("createdAt") or now,
        }
        for key in (
            "hotelId",
            "email",
            "altMobile",
            "profession",
            "language",
            "pyramidCenter",
            "sinceYear",
        ):
            if existing.get(key):
                update[key] = existing[key]
        db["people"].replace_one(
            {"_id": existing["_id"]},
            {**existing, **update, "_id": existing["_id"]},
        )
        return "update"

    plain = composed_password(
        person["fullName"], person["birthDate"], person["birthMonth"]
    )
    if not plain:
        plain = f"Sangha{mobile[-4:]}" if mobile else "Sangha0000"
    db["people"].insert_one(
        {
            **doc,
            "email": "",
            "altMobile": "",
            "profession": "",
            "language": "",
            "pyramidCenter": "",
            "sinceYear": "",
            "passwordHash": bcrypt_hash(plain),
            "roles": [],
            "members": [],
            "createdAt": now,
        }
    )
    return "insert"


def attach_member(db, mapped: dict[str, Any], *, dry_run: bool) -> str:
    person = mapped["person"]
    primary_mobile = mapped["primary_mobile"]
    if dry_run:
        return "member_attach"

    _, _, _, _, utc_now = _require_mongo()
    primary = db["people"].find_one({"mobile": primary_mobile})
    if not primary:
        return "skipped_no_primary"

    member_doc = {
        "sortOrder": 0,
        "name": person["fullName"],
        "relation": person.get("relation") or "",
        "mobile": person.get("mobile") or "",
        "gender": person.get("gender") or "",
        "ageGroup": person.get("ageGroup") or "adult",
        "meditation": person.get("meditation") or "",
        "profession": "",
        "addrMode": "same",
        "idType": "",
        "livePhoto": person.get("livePhoto") or "",
        "idProofPhoto": person.get("idProofPhoto") or "",
        "place": person.get("place") or {},
    }

    members = list(primary.get("members") or [])
    replaced = False
    for i, existing in enumerate(members):
        same_mobile = (
            member_doc["mobile"]
            and normalize_mobile(existing.get("mobile", "")) == member_doc["mobile"]
        )
        same_name = (
            not member_doc["mobile"]
            and str(existing.get("name") or "").strip().lower()
            == member_doc["name"].lower()
            and str(existing.get("relation") or "").strip().lower()
            == member_doc["relation"].lower()
        )
        if same_mobile or same_name:
            if not member_doc["livePhoto"] and existing.get("livePhoto"):
                member_doc["livePhoto"] = existing["livePhoto"]
            if not member_doc["idProofPhoto"] and existing.get("idProofPhoto"):
                member_doc["idProofPhoto"] = existing["idProofPhoto"]
            member_doc["sortOrder"] = existing.get("sortOrder", i)
            members[i] = member_doc
            replaced = True
            break
    if not replaced:
        member_doc["sortOrder"] = len(members)
        members.append(member_doc)

    for i, m in enumerate(members):
        m["sortOrder"] = i

    db["people"].update_one(
        {"_id": primary["_id"]},
        {"$set": {"members": members, "updatedAt": utc_now()}},
    )
    return "member_update" if replaced else "member_add"


def load_csv(path: Path) -> tuple[list[dict[str, Any]], dict[str, str | None]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise SystemExit(f"No header row in {path}")
        fieldnames = list(reader.fieldnames)
        columns = {key: pick_column(fieldnames, key) for key in COLUMN_ALIASES}
        rows = [dict(r) for r in reader]
    return rows, columns


def load_xlsx(path: Path) -> tuple[list[dict[str, Any]], dict[str, str | None]]:
    try:
        import openpyxl
    except ImportError:
        print("Install openpyxl:  pip install -r scripts/requirements-db.txt", file=sys.stderr)
        raise SystemExit(1) from None
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    raw = list(ws.iter_rows(values_only=True))
    if not raw:
        raise SystemExit(f"Empty workbook: {path}")
    fieldnames = [cell_text(h) if h is not None else f"col{i}" for i, h in enumerate(raw[0])]
    columns = {key: pick_column(fieldnames, key) for key in COLUMN_ALIASES}
    rows: list[dict[str, Any]] = []
    for values in raw[1:]:
        row = {fieldnames[i]: (values[i] if i < len(values) else None) for i in range(len(fieldnames))}
        rows.append(row)
    return rows, columns


def load_responses(path: Path) -> tuple[list[dict[str, Any]], dict[str, str | None]]:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        return load_xlsx(path)
    if suffix == ".csv":
        return load_csv(path)
    raise SystemExit(f"Unsupported file type {suffix}; use .csv or .xlsx")


def print_column_map(columns: dict[str, str | None]) -> None:
    print("Column map:")
    for key, col in columns.items():
        mark = col if col else "(missing)"
        print(f"  {key:16} → {mark}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Import Google Form sangha registry responses into MongoDB people"
    )
    p.add_argument(
        "--file",
        "--csv",
        dest="file",
        required=True,
        type=Path,
        help="Responses export (.xlsx or .csv)",
    )
    p.add_argument("--uri", default="mongodb://localhost:27017/?replicaSet=rs0")
    p.add_argument("--database", default="pssm_sangha")
    p.add_argument("--dry-run", action="store_true", help="Parse and report only")
    p.add_argument(
        "--skip-photos",
        action="store_true",
        help="Do not download Drive photo/ID attachments",
    )
    p.add_argument(
        "--only-mobile",
        action="append",
        default=[],
        help="Import only this mobile (repeatable). Useful to test one row.",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if not args.file.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1

    raw_rows, columns = load_responses(args.file)
    print_column_map(columns)
    required = ["full_name", "mobile"]
    missing_required = [k for k in required if not columns.get(k)]
    if missing_required:
        print(f"Missing required columns: {missing_required}", file=sys.stderr)
        return 1

    only_mobiles = {normalize_mobile(m) for m in args.only_mobile if normalize_mobile(m)}

    photo_cache: dict[str, str] = {}
    mapped_rows: list[dict[str, Any]] = []
    skipped = 0
    for raw in raw_rows:
        try:
            mapped = map_row(
                raw, columns, skip_photos=args.skip_photos, photo_cache=photo_cache
            )
        except Exception as exc:  # noqa: BLE001 — continue import
            skipped += 1
            print(f"  WARN skip row: {exc}", file=sys.stderr)
            continue
        if mapped is None:
            skipped += 1
            continue
        if only_mobiles:
            own = mapped["person"]["mobile"]
            primary = mapped["primary_mobile"]
            if own not in only_mobiles and primary not in only_mobiles:
                continue
        mapped_rows.append(mapped)

    primaries = [r for r in mapped_rows if not r["is_member"]]
    members = [r for r in mapped_rows if r["is_member"]]

    primaries = latest_by_key(primaries, lambda r: r["person"]["mobile"])
    members = latest_by_key(
        members,
        lambda r: member_dedupe_key(
            r["primary_mobile"],
            r["person"]["mobile"],
            r["person"]["fullName"],
            r["person"].get("relation") or "",
        ),
    )

    print(
        f"\nRows: raw={len(raw_rows)} mapped={len(mapped_rows)} "
        f"skipped={skipped} primaries={len(primaries)} members={len(members)}"
        f"{'  [dry-run]' if args.dry_run else ''}"
    )

    db = None
    if not args.dry_run:
        PyMongoError, _, _, connect, _ = _require_mongo()
        try:
            client = connect(args.uri)
            client.admin.command("ping")
            db = client[args.database]
        except PyMongoError as exc:
            print(f"MongoDB error: {exc}", file=sys.stderr)
            return 1

    counts = {
        "insert": 0,
        "update": 0,
        "member_add": 0,
        "member_update": 0,
        "member_attach": 0,
        "skipped_no_primary": 0,
    }

    for row in sorted(primaries, key=lambda r: r["timestamp"]):
        person = row["person"]
        action = upsert_primary(db, row, dry_run=args.dry_run)
        counts[action] = counts.get(action, 0) + 1
        print(
            f"  primary  {person['mobile']}  {person['fullName']}"
            f"  filled_by={row['filled_by'] or '—'}  [{action}]"
        )

    for row in sorted(members, key=lambda r: r["timestamp"]):
        person = row["person"]
        action = attach_member(db, row, dry_run=args.dry_run)
        counts[action] = counts.get(action, 0) + 1
        print(
            f"  member   →{row['primary_mobile']}  {person['fullName']}"
            f"  ({person.get('relation') or '—'})"
            f"  filled_by={row['filled_by'] or '—'}  [{action}]"
        )

    print("\nSummary:", ", ".join(f"{k}={v}" for k, v in counts.items() if v))
    if counts.get("skipped_no_primary"):
        print(
            "Hint: import primaries first, or re-run after primary rows exist.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
