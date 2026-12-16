"""Period-label ambiguity checks for financial source envelopes.

This module is pure: no network, clock, database, cache or model access. It
reports only two kinds of ambiguity -- a repeated period label, and labels
whose rank runs backwards against their ``source_period_anchor`` dates. It
never edits rows, values, ordering, timestamps, dataset hashes, eligibility
or limitations of the input envelope; annotating adds warning entries only.

Public API::

    period_quality_issues(envelope) -> list[dict]
    annotate_period_quality(envelope) -> dict

Input contract (the JSON-style envelope)::

    {
      "status": "ok" | "partial" | "stale",
      "source": ...,
      "timestamp": None,
      "retrieved_at": ...,
      "dataset_hash": ...,
      "data": {
        "ticker": ...,
        "periods": {
          "FY": {"period_kind": "FY",
                 "rows": [{"provider_period_label": "2024",
                           "source_period_anchor": "2025-01-26",
                           "values": {...}, "reported_period_end": None,
                           "published_at": None, "filed_at": None}],
                 "issues": []},
          "FQ": {...},
        },
        "quality": {"available_cells": 0, "total_cells": 0,
                    "missing_cells": 0, "issue_count": 0, "issues": []},
        "limitations": [],
        "eligibility": {"point_in_time": False, "valuation": False},
      },
    }

Rules:

* Only ``status`` in ``{"ok", "partial", "stale"}`` is inspected, and only
  when ``data`` / ``data.periods`` are dicts.
* FY labels must be exactly four ASCII digits; FQ labels must be exactly
  ``YYYY-Q1`` .. ``YYYY-Q4``; ``source_period_anchor`` must be a strict ISO
  ``YYYY-MM-DD`` calendar date. Rows that fail any check are skipped, never
  repaired. At least two fully valid rows are needed before a period is
  judged.
* A period with more than 64 rows is skipped; the source contract is expected
  to reject it.
* Duplicate legal labels produce one ``period_label_repeated`` warning. After
  sorting the valid metadata by anchor date, a smaller rank after a larger
  rank produces one ``period_label_order`` warning; equal ranks (duplicate
  labels) are not an inversion.
* Ranks are ``int(year)`` for FY and ``year * 4 + quarter`` for FQ. Sparse
  labels, year transitions and a fiscal year mapping to a later calendar date
  (for example FY2025 anchored in 2026) are allowed.
* At most two warnings per period, ordered FY before FQ and then by code.
* ``annotate_period_quality`` appends the same entries to ``periods`` issues
  and ``data.quality.issues`` without duplicating an existing code, bumps
  ``quality.issue_count`` only by newly added global entries and downgrades
  ``ok`` to ``partial``. ``partial`` stays ``partial`` and ``stale`` stays
  ``stale``. Non-list ``issues`` are never replaced or guessed at: the input
  is returned unchanged. Repeated annotation is a no-op.
"""

from __future__ import annotations

import copy
import datetime
import re
from typing import Any

__all__ = ["annotate_period_quality", "period_quality_issues"]

_MAX_ROWS_PER_PERIOD = 64
_ORDERED_PERIODS = ("FY", "FQ")
_INPUT_STATUSES = frozenset({"ok", "partial", "stale"})

_FY_RE = re.compile(r"[0-9]{4}")
_FQ_RE = re.compile(r"([0-9]{4})-Q([1-4])")
_ANCHOR_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_REPEATED_CODE = "period_label_repeated"
_ORDER_CODE = "period_label_order"


def _parse_label(period: str, value: Any) -> int | None:
    """Return the label rank, or ``None`` when the label is not legal."""
    if not isinstance(value, str):
        return None
    if period == "FY":
        if _FY_RE.fullmatch(value) is None:
            return None
        return int(value)
    match = _FQ_RE.fullmatch(value)
    if match is None:
        return None
    return int(match.group(1)) * 4 + int(match.group(2))


def _parse_anchor(value: Any) -> datetime.date | None:
    """Return a parsed anchor date, or ``None`` when it is not an ISO date."""
    if not isinstance(value, str):
        return None
    if _ANCHOR_RE.fullmatch(value) is None:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _valid_rows(rows: list[Any], period: str) -> list[dict[str, Any]]:
    """Keep only rows with a legal label and a legal anchor; never repair."""
    valid: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = row.get("provider_period_label")
        rank = _parse_label(period, label)
        if rank is None:
            continue
        anchor = _parse_anchor(row.get("source_period_anchor"))
        if anchor is None:
            continue
        valid.append({"label": label, "rank": rank, "anchor": anchor})
    return valid


def _label_span(valid: list[dict[str, Any]]) -> tuple[str, str]:
    ordered = sorted(valid, key=lambda item: item["rank"])
    return ordered[0]["label"], ordered[-1]["label"]


def _sequence_text(ordered: list[dict[str, Any]]) -> str:
    labels = [item["label"] for item in ordered]
    if len(labels) > 8:
        labels = labels[:8] + ["…"]
    return "、".join(labels)


def _repeated_message(
    period: str, valid: list[dict[str, Any]], labels: list[str]
) -> str:
    ranks = {item["label"]: item["rank"] for item in valid}
    ordered_labels = sorted(labels, key=lambda label: (ranks[label], label))
    low, high = _label_span(valid)
    return (
        f"{period} 期间标签重复：{'、'.join(ordered_labels)} 出现多次"
        f"（{period} 范围 {low}–{high}）；可能是修订或过渡期数据，"
        "期间归属需核对，原始值已保留，请勿直接视为错误。"
    )


def _order_message(period: str, valid: list[dict[str, Any]]) -> str:
    low, high = _label_span(valid)
    ordered = sorted(valid, key=lambda item: (item["anchor"], item["rank"]))
    return (
        f"{period} 期间标签顺序与来源日期锚点倒序：按来源日期锚点由早到晚，"
        f"标签依次为 {_sequence_text(ordered)}（{period} 范围 {low}–{high}）；"
        "可能是修订或过渡期数据，期间归属需核对，原始值已保留，"
        "请勿直接视为错误。"
    )


def _period_warnings(period: str, rows: list[Any]) -> list[dict[str, Any]]:
    if len(rows) > _MAX_ROWS_PER_PERIOD:
        return []
    valid = _valid_rows(rows, period)
    if len(valid) < 2:
        return []

    counts: dict[str, int] = {}
    for item in valid:
        label = item["label"]
        counts[label] = counts.get(label, 0) + 1
    repeated = [label for label, count in counts.items() if count > 1]

    ordered = sorted(valid, key=lambda item: (item["anchor"], item["rank"]))
    inverted = any(
        ordered[index]["rank"] < ordered[index - 1]["rank"]
        for index in range(1, len(ordered))
    )

    warnings: list[dict[str, Any]] = []
    if inverted:
        warnings.append(
            {"code": _ORDER_CODE, "message": _order_message(period, valid)}
        )
    if repeated:
        warnings.append(
            {
                "code": _REPEATED_CODE,
                "message": _repeated_message(period, valid, repeated),
            }
        )
    return warnings


def period_quality_issues(envelope: Any) -> list[dict[str, str]]:
    """Return duplicate/order warnings for the envelope, never raising."""
    if not isinstance(envelope, dict):
        return []
    status = envelope.get("status")
    if not isinstance(status, str) or status not in _INPUT_STATUSES:
        return []
    data = envelope.get("data")
    if not isinstance(data, dict):
        return []
    periods = data.get("periods")
    if not isinstance(periods, dict):
        return []

    issues: list[dict[str, str]] = []
    for period in _ORDERED_PERIODS:
        block = periods.get(period)
        if not isinstance(block, dict):
            continue
        rows = block.get("rows")
        if not isinstance(rows, list):
            continue
        for warning in _period_warnings(period, rows):
            issues.append(
                {"period": period, "code": warning["code"], "message": warning["message"]}
            )
    return issues


def _codes(issues: Any) -> set[str]:
    codes: set[str] = set()
    if not isinstance(issues, list):
        return codes
    for item in issues:
        if isinstance(item, dict) and isinstance(item.get("code"), str):
            codes.add(item["code"])
    return codes


def _global_codes(issues: Any) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    if not isinstance(issues, list):
        return pairs
    for item in issues:
        if not isinstance(item, dict):
            continue
        period = item.get("period")
        code = item.get("code")
        if isinstance(period, str) and isinstance(code, str):
            pairs.add((period, code))
    return pairs


def annotate_period_quality(envelope: Any) -> Any:
    """Attach the issues from :func:`period_quality_issues` to the envelope.

    The input is never mutated. The original object is returned when there is
    nothing to add. Otherwise a deep copy is modified: only the affected
    ``periods.*.issues``, ``data.quality.issues``, ``data.quality.issue_count``
    and a downgrade of ``status`` from ``ok`` to ``partial`` may change.
    """
    warnings = period_quality_issues(envelope)
    if not warnings:
        return envelope

    data = envelope["data"]
    periods = data["periods"]
    quality = data.get("quality")
    if not isinstance(quality, dict):
        return envelope

    for warning in warnings:
        block = periods.get(warning["period"])
        if not isinstance(block, dict):
            return envelope
        if "issues" in block and not isinstance(block["issues"], list):
            return envelope
    if "issues" in quality and not isinstance(quality["issues"], list):
        return envelope

    period_codes: dict[str, set[str]] = {}
    for warning in warnings:
        period = warning["period"]
        if period not in period_codes:
            period_codes[period] = _codes(periods[period].get("issues"))
    global_codes = _global_codes(quality.get("issues"))

    new_period: list[dict[str, str]] = []
    new_global: list[dict[str, str]] = []
    for warning in warnings:
        if warning["code"] not in period_codes[warning["period"]]:
            new_period.append(warning)
        if (warning["period"], warning["code"]) not in global_codes:
            new_global.append(warning)
    if not new_period and not new_global and envelope.get("status") != "ok":
        return envelope

    result = copy.deepcopy(envelope)
    result_data = result["data"]
    result_periods = result_data["periods"]
    result_quality = result_data["quality"]

    for warning in new_period:
        block = result_periods[warning["period"]]
        if not isinstance(block.get("issues"), list):
            block["issues"] = []
        block["issues"].append(
            {"code": warning["code"], "message": warning["message"]}
        )

    for warning in new_global:
        if not isinstance(result_quality.get("issues"), list):
            result_quality["issues"] = []
        result_quality["issues"].append(
            {
                "period": warning["period"],
                "code": warning["code"],
                "message": warning["message"],
            }
        )

    if new_global:
        original_issues = quality.get("issues")
        baseline = quality.get("issue_count")
        if (
            isinstance(baseline, bool)
            or not isinstance(baseline, int)
            or baseline < 0
        ):
            baseline = len(original_issues) if isinstance(original_issues, list) else 0
        result_quality["issue_count"] = baseline + len(new_global)

    if result.get("status") == "ok":
        result["status"] = "partial"
    return result
