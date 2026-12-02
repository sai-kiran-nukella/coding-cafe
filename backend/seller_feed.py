"""Official monthly wholesale tomato reports from one Hyderabad market yard."""
import base64
import calendar
import csv
import hashlib
import io
import json
import re
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

import pandas as pd

from . import data, store


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FEED = "telangana-tomato-gudumalkapur"
CATALOGUE = "https://data.telangana.gov.in/api/1/search?fulltext=market%20prices"
PAGE = "https://data.telangana.gov.in/dataset/daily-prices-market-yard-commodities-telangana"
CATALOGUE_ID = "ffbdd40f-573f-4160-9bea-3fba961834c5"
PUBLISHER = "Telangana Open Data, Agricultural Marketing and Co-operation Department"
IDENTITY = {"AmcCode": "367", "AmcName": "Gudimalkapur", "YardCode": "1571",
            "YardName": "Gudumalkapur", "CommCode": "114", "CommName": "Tomato",
            "VarityCode": "114", "VarityName": "Common"}
META = {"kind": "seller", "city": "Hyderabad", "product": "Tomato", "market": "Gudumalkapur",
        "variety": "Common", "grade": "Not reported", "basis": "wholesale", "unit": "quintal",
        "source": PUBLISHER, "synthetic": False}
FIELDS = ["date", "price", "unit", "product", "city", "market", "variety",
          "grade", "basis", "source", "arrivals", "arrivals_unit"]


class SourceUnavailable(RuntimeError):
    """The live report could not be verified. Existing datasets are still usable."""
    status = 503


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _download(url):
    for attempt in range(2):
        try:
            with urlopen(url, timeout=18) as response:
                if urlsplit(response.url).hostname != "data.telangana.gov.in":
                    raise SourceUnavailable("Telangana Open Data redirected to a different publisher.")
                raw = response.read(16_000_001)
                if len(raw) > 16_000_000:
                    raise SourceUnavailable("The official report exceeds the supported file size.")
                return raw
        except HTTPError as error:
            if attempt or error.code not in (408, 429, 500, 502, 503, 504):
                raise SourceUnavailable(f"Telangana Open Data returned HTTP {error.code}. Try again later.") from error
        except (TimeoutError, URLError, OSError) as error:
            if attempt:
                raise SourceUnavailable("Telangana Open Data could not be reached. Try again later.") from error
        time.sleep(0.4)


def _catalogue():
    try:
        listing = json.loads(_download(CATALOGUE))
        dataset = next(item for item in listing["results"].values() if item["identifier"] == CATALOGUE_ID)
        months = {}
        for item in dataset["distribution"]:
            url = item["downloadURL"]
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc != "data.telangana.gov.in" or not parts.path.startswith("/sites/default/files/"):
                continue
            name = unquote(parts.path.rsplit("/", 1)[-1])
            match = re.fullmatch(r"day_prices_between_01-(\d\d)-(\d{4})_(\d\d)-\1-\2\.csv", name)
            if not match:
                continue
            month, year, end_day = map(int, match.groups())
            if calendar.monthrange(year, month)[1] != end_day:
                continue
            key = f"{year:04}-{month:02}"
            if key in months and months[key] != url:
                raise SourceUnavailable("The official catalogue has two different releases for " + key + ".")
            months[key] = url
        if not months:
            raise ValueError("No monthly releases")
        return months
    except (KeyError, ValueError, TypeError, AttributeError, StopIteration) as error:
        raise SourceUnavailable("The layout of the official Telangana catalogue has changed.") from error


def _number(value):
    try:
        number = Decimal((value or "").strip().replace(",", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _parse_month(raw, month):
    """Return unambiguous date -> (modal price, arrivals) pairs for the published yard."""
    reports = defaultdict(set)
    invalid = 0
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        columns = set(reader.fieldnames or [])
        modal = "Model" if "Model" in columns else "Modal"
        if not columns.issuperset(set(IDENTITY) | {"DDate", "Minimum", "Maximum", "Arrivals", modal}):
            raise ValueError("Unknown report columns")
        any_rows = False
        for row in reader:
            any_rows = True
            if not all((row[key] or "").strip() == value for key, value in IDENTITY.items()):
                continue
            day = date.fromisoformat(row["DDate"].strip()[:10]).isoformat()
            if day[:7] != month:
                raise ValueError("Observation outside the published month")
            low, price, high = (_number(row[key]) for key in ("Minimum", modal, "Maximum"))
            if low is None or price is None or high is None or not 0 < low <= price <= high:
                invalid += 1
                continue
            arrivals = _number(row["Arrivals"])
            reports[day].add((price, arrivals if arrivals is not None and arrivals >= 0 else None))
        if not any_rows:
            raise ValueError("Empty official report")
    except (csv.Error, UnicodeError, ValueError, TypeError, AttributeError) as error:
        raise SourceUnavailable("Could not verify the Telangana report for " + month + ".") from error
    conflicts = sum(len(values) > 1 for values in reports.values())
    return ({day: next(iter(values)) for day, values in reports.items() if len(values) == 1},
            {"invalid_price_rows": invalid, "conflicting_dates": conflicts})


def _points(raw):
    return {row["date"]: (_number(row["price"]), _number(row["arrivals"]))
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8")))}


def _csv(reports):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    labels = {k: META[k] for k in ("unit", "product", "city", "market", "variety", "grade", "basis", "source")}
    for day, (price, arrivals) in sorted(reports.items()):
        writer.writerow({**labels, "date": day, "price": format(price, "f"),
                         "arrivals": "" if arrivals is None else format(arrivals, "f"), "arrivals_unit": "quintal"})
    return buf.getvalue().encode("utf-8")


def _latest(connection):
    row = connection.execute("SELECT payload FROM pw_datasets WHERE id LIKE ? ORDER BY created DESC LIMIT 1",
                             (FEED + "-%",)).fetchone()
    return json.loads(row[0]) if row else None


def _summary(record, status, added=0, revised=0, removed=0, checked=()):
    return {**{k: v for k, v in record.items() if k not in ("rows", "raw_base64")},
            "changes": {"status": status, "added": added, "revised": revised, "removed": removed,
                        "months_checked": list(checked)}}


def _make_record(raw, files, retrieved_at):
    meta = dict(META)
    frame, checks = data.parse(raw, "seller", meta)
    if checks["rejected_rows"]:
        raise SourceUnavailable("The converted Telangana history did not pass price and date checks.")
    dates = frame.date.dt.tz_convert("Asia/Kolkata")
    fingerprint = _digest(raw)
    return {**meta, **checks, "feed_id": FEED, "source_verified": True, "source_url": PAGE,
            "source_files": files, "arrivals_unit": "quintal", "through_month": files[-1]["month"],
            "first_report": dates.iloc[0].date().isoformat(), "last_report": dates.iloc[-1].date().isoformat(),
            "retrieved_at": retrieved_at, "filename": "hyderabad-tomato.csv", "fingerprint": fingerprint,
            "quality": data.quality(frame, "seller"), "count": len(frame),
            "raw_base64": base64.b64encode(raw).decode("ascii"),
            "rows": json.loads(frame.to_json(orient="records", date_format="iso"))}


def _bundled():
    manifest = json.loads((EXAMPLES / "source-record.json").read_text(encoding="utf-8"))
    raw = (EXAMPLES / "hyderabad-tomato.csv").read_bytes()
    if manifest["csv_sha256"] != _digest(raw) or manifest["filter"] != IDENTITY:
        raise SourceUnavailable("The bundled tomato file failed its source check. Extract a fresh copy of PriceWise.")
    return _make_record(raw, manifest["files"], manifest["retrieval_date"])


def seed():
    """Open the newest official local snapshot, or import the verified bundled vintage."""
    with closing(store.db()) as conn:
        existing = _latest(conn)
    if existing:
        return _summary(existing, "already_saved")
    record = _bundled()
    with closing(store.db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = _latest(conn)
        if existing:
            return _summary(existing, "already_saved")
        saved = store.save("datasets", record, id=FEED + "-" + record["fingerprint"], connection=conn)
    return _summary(saved, "loaded", added=saved["count"])


def refresh():
    """Re-read the last two published months and all newly released months before saving once."""
    with closing(store.db()) as conn:
        previous = _latest(conn)
    base = previous or _bundled()
    raw = base64.b64decode(base["raw_base64"])
    old = _points(raw)
    points = dict(old)
    sources = {file["month"]: file for file in base["source_files"]}
    months = _catalogue()
    this_month = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m")
    newest = max((month for month in months if month <= this_month), default="")
    if newest < base["through_month"]:
        raise SourceUnavailable("The official catalogue is older than the saved history. Try again later.")
    start = date.fromisoformat(sorted(sources)[-min(2, len(sources))] + "-01")
    checked = []
    while start.strftime("%Y-%m") <= newest:
        month = start.strftime("%Y-%m")
        if month not in months:
            raise SourceUnavailable("The official catalogue is missing the release for " + month + ".")
        url = months[month]
        content = _download(url)
        new_hash = _digest(content)
        if new_hash != sources.get(month, {}).get("sha256"):
            updates, exclusions = _parse_month(content, month)
            prior = {day for day in points if day[:7] == month}
            if prior and not updates:
                raise SourceUnavailable("The revised report contains no usable rows for the saved market in " + month + ".")
            for day in prior:
                del points[day]
            points.update(updates)
            sources[month] = {"month": month, "url": url, "sha256": new_hash, **exclusions}
        else:
            sources[month] = {**sources[month], "url": url}
        checked.append(month)
        start += timedelta(days=calendar.monthrange(start.year, start.month)[1])
    added = len(points.keys() - old.keys())
    removed = len(old.keys() - points.keys())
    revised = sum(points[day] != old[day] for day in old.keys() & points.keys())
    changed = bool(added or removed or revised)
    checked_at = pd.Timestamp.now(tz="UTC").isoformat()
    files = [sources[k] for k in sorted(sources)]
    if changed:
        record = _make_record(_csv(points), files, checked_at)
    else:
        record = {**base, "source_files": files, "through_month": files[-1]["month"]}
    record["source_checked_at"] = checked_at
    with closing(store.db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        latest = _latest(conn)
        if latest and latest.get("source_checked_at", "") > base.get("source_checked_at", ""):
            return _summary(latest, "checked_by_another_request")
        saved = store.save("datasets", record, id=FEED + "-" + record["fingerprint"], connection=conn)
    return _summary(saved, "updated" if changed else "up_to_date", added, revised, removed, checked)
