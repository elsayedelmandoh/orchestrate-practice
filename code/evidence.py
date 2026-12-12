"""Assemble the evidence pack for one marketing request.

Everything here is deterministic: the dataset is read once, and each case gets the
records that belong to it, filtered to what was visible at the request's `as_of`
cutoff. Records published after the cutoff are kept but labelled, because the plan
often has to say that a pending report cannot change today's booking.

The pack is a plain dict; prompt.py turns it into text and llm.py sends it.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

DATASET = Path(__file__).resolve().parent.parent / "dataset"

# Record ids the answer may cite. Anything the grader can match back to a source.
OUTCOME_STAGE_OUTCOME = "outcome"


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, args)]


def _num(value):
    """sqlite gives us '' and 'None' strings; turn them into None or float."""
    if value is None:
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"none", "null", "nan"}:
        return None
    try:
        return float(text)
    except ValueError:
        return text


def _fmt(value, digits: int = 2) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return str(value)


@dataclass
class Dataset:
    """All the supplied files, loaded once."""

    requests: list[dict]
    samples: dict[str, dict]
    briefs: dict[str, str]
    conns: dict[str, sqlite3.Connection]

    @classmethod
    def load(cls, dataset_dir: Path = DATASET) -> "Dataset":
        with (dataset_dir / "marketing_requests.csv").open(newline="", encoding="utf-8") as fh:
            requests = list(csv.DictReader(fh))
        samples = {}
        sample_path = dataset_dir / "sample_output.csv"
        if sample_path.is_file():
            with sample_path.open(newline="", encoding="utf-8") as fh:
                samples = {row["case_id"]: row for row in csv.DictReader(fh)}
        briefs = {}
        for path in sorted((dataset_dir / "campaign_briefs").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            match = re.search(r"(campaign_\d+)", text)
            if match:
                briefs[match.group(1)] = text
        conns = {
            name: sqlite3.connect(dataset_dir / f"{name}.sqlite")
            for name in (
                "ads",
                "ad_limits",
                "case_scopes",
                "delivery_report",
                "outcome_reports",
                "secondary_reports",
                "ab_tests",
                "video_segment_metrics",
            )
        }
        return cls(requests=requests, samples=samples, briefs=briefs, conns=conns)


def _qualifying(delivery_ids: list[str], success_event: str, secondary_metric: str, as_of: str):
    """Outcome and secondary records for these deliveries, split by the cutoff."""
    return delivery_ids


def build_pack(ds: Dataset, request: dict) -> dict:
    case_id = request["case_id"]
    campaign_id = request["campaign_id"]
    as_of = request["as_of"]

    scopes = _rows(
        ds.conns["case_scopes"],
        "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
        (case_id,),
    )
    scope_ids = [s["scope_id"] for s in scopes]
    scope_marks = ",".join("?" * len(scope_ids)) or "''"

    ads = _rows(
        ds.conns["ads"],
        "SELECT ad_id, campaign_id, ad_source, brand, ad_copy, cta, media_path"
        " FROM ads WHERE campaign_id = ? ORDER BY ad_source, ad_id",
        (campaign_id,),
    )
    ad_ids = [a["ad_id"] for a in ads]
    ad_marks = ",".join("?" * len(ad_ids)) or "''"

    deliveries = _rows(
        ds.conns["delivery_report"],
        f"SELECT * FROM delivery_report WHERE scope_id IN ({scope_marks}) ORDER BY scope_id, ad_id, delivery_date",
        tuple(scope_ids),
    )
    delivery_ids = [d["delivery_id"] for d in deliveries]
    del_marks = ",".join("?" * len(delivery_ids)) or "''"

    outcomes = _rows(
        ds.conns["outcome_reports"],
        f"SELECT * FROM outcome_reports WHERE delivery_id IN ({del_marks}) ORDER BY delivery_id, reported_on",
        tuple(delivery_ids),
    ) if delivery_ids else []
    secondaries = _rows(
        ds.conns["secondary_reports"],
        f"SELECT * FROM secondary_reports WHERE delivery_id IN ({del_marks}) ORDER BY delivery_id, reported_on",
        tuple(delivery_ids),
    ) if delivery_ids else []
    segments = _rows(
        ds.conns["video_segment_metrics"],
        f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({del_marks}) ORDER BY delivery_id, segment_start_ms",
        tuple(delivery_ids),
    ) if delivery_ids else []
    limits = _rows(
        ds.conns["ad_limits"],
        f"SELECT * FROM ad_limits WHERE scope_id IN ({scope_marks}) ORDER BY scope_id, ad_id",
        tuple(scope_ids),
    ) if scope_ids else []

    # Completed comparisons whose arms ran inside this case's scopes.
    arms = _rows(
        ds.conns["ab_tests"],
        f"SELECT * FROM ab_tests WHERE delivery_id IN ({del_marks}) ORDER BY comparison_id, arm_id",
        tuple(delivery_ids),
    ) if delivery_ids else []

    return {
        "case_id": case_id,
        "request": request,
        "brief": ds.briefs.get(campaign_id, ""),
        "scopes": scopes,
        "ads": ads,
        "deliveries": deliveries,
        "outcomes": outcomes,
        "secondaries": secondaries,
        "segments": segments,
        "limits": limits,
        "arms": arms,
        "as_of": as_of,
        "success_event": request.get("success_event", ""),
        "secondary_metric": request.get("secondary_metric", ""),
    }


def derived(pack: dict) -> dict:
    """Numbers the answer must get right, computed here so the model can check them.

    Cost per outcome uses spend over qualifying outcomes recorded on or before the
    cutoff. A secondary rate pools numerator and denominator from the same window.
    """
    as_of = pack["as_of"]
    success_event = pack["success_event"]
    secondary_metric = pack["secondary_metric"]

    by_delivery_outcomes: dict[str, list[dict]] = {}
    for row in pack["outcomes"]:
        by_delivery_outcomes.setdefault(row["delivery_id"], []).append(row)
    by_delivery_secondary: dict[str, list[dict]] = {}
    for row in pack["secondaries"]:
        by_delivery_secondary.setdefault(row["delivery_id"], []).append(row)

    cells = {}
    for delivery in pack["deliveries"]:
        key = (delivery["ad_id"], delivery["scope_id"])
        cell = cells.setdefault(
            key,
            {
                "ad_id": delivery["ad_id"],
                "scope_id": delivery["scope_id"],
                "delivery_ids": [],
                "spend_usd": 0.0,
                "impressions": 0,
                "clicks": 0,
                "interactions": 0,
                "video_starts": 0,
                "outcomes_by_event": {},
                "pending_by_event": {},
                "secondary": {},
                "secondary_pending": {},
                "dates": [],
            },
        )
        cell["delivery_ids"].append(delivery["delivery_id"])
        cell["dates"].append(delivery["delivery_date"])
        for field in ("spend_usd", "impressions", "clicks", "interactions", "video_starts"):
            value = _num(delivery[field])
            if isinstance(value, (int, float)):
                cell[field] += value

        for row in by_delivery_outcomes.get(delivery["delivery_id"], []):
            count = _num(row["count"])
            if not isinstance(count, (int, float)):
                continue
            target = (
                cell["outcomes_by_event"]
                if row["reported_on"] <= as_of
                else cell["pending_by_event"]
            )
            target[row["event"]] = target.get(row["event"], 0) + count

        for row in by_delivery_secondary.get(delivery["delivery_id"], []):
            if row["metric"] != secondary_metric:
                continue
            num, den = _num(row["numerator"]), _num(row["denominator"])
            if not isinstance(num, (int, float)) or not isinstance(den, (int, float)) or not den:
                continue
            target = cell["secondary"] if row["reported_on"] <= as_of else cell["secondary_pending"]
            agg = target.setdefault(
                row["metric"],
                {"numerator": 0.0, "denominator": 0.0, "windows": set(), "settles_on": None, "reported_on": None},
            )
            agg["numerator"] += num
            agg["denominator"] += den
            agg["windows"].add(row["window_days"])
            agg["settles_on"] = agg["settles_on"] or row["settles_on"]
            agg["reported_on"] = max(filter(None, [agg["reported_on"], row["reported_on"]]))

    for cell in cells.values():
        outcomes = cell["outcomes_by_event"].get(success_event)
        cell["qualifying_outcomes"] = outcomes
        spend = cell["spend_usd"]
        cell["cost_per_outcome"] = round(spend / outcomes, 4) if outcomes else None
        for bucket in ("secondary", "secondary_pending"):
            for metric, agg in cell[bucket].items():
                agg["windows"] = sorted(w for w in agg["windows"] if w is not None)
                agg["rate_pct"] = (
                    round(100.0 * agg["numerator"] / agg["denominator"], 4)
                    if agg["denominator"]
                    else None
                )
        cell["dates"] = sorted(set(d for d in cell["dates"] if d))
        for field in ("spend_usd", "impressions", "clicks", "interactions", "video_starts"):
            cell[field] = round(cell[field], 2)

    return {"cells": cells, "as_of": as_of, "success_event": success_event,
            "secondary_metric": secondary_metric}


def load_requests(path: Path | None = None) -> list[dict]:
    target = path or (DATASET / "marketing_requests.csv")
    with target.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))
