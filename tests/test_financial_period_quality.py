"""Unit tests for the pure financial period-label quality checks.

All samples are small synthetic envelopes defined inline; no provider files,
caches or real market data are touched.
"""

from __future__ import annotations

import copy
import datetime
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from marketpilot.financial_period_quality import (  # noqa: E402
    annotate_period_quality,
    period_quality_issues,
)


def _row(label, anchor, values=None, reported_period_end=None):
    return {
        "provider_period_label": label,
        "source_period_anchor": anchor,
        "values": {"revenue": 1.0} if values is None else values,
        "reported_period_end": reported_period_end,
        "published_at": None,
        "filed_at": None,
    }


def _period(kind, rows, issues=None):
    block = {"period_kind": kind, "rows": list(rows)}
    if issues is not None:
        block["issues"] = list(issues)
    return block


def _envelope(
    status="ok",
    fy_rows=(),
    fq_rows=(),
    fy_issues=None,
    fq_issues=None,
    quality=None,
    with_issues=True,
):
    if with_issues:
        fy_block = _period("FY", fy_rows, [] if fy_issues is None else fy_issues)
        fq_block = _period("FQ", fq_rows, [] if fq_issues is None else fq_issues)
    else:
        fy_block = _period("FY", fy_rows)
        fq_block = _period("FQ", fq_rows)
    return {
        "status": status,
        "source": "synthetic",
        "timestamp": None,
        "retrieved_at": "2026-10-24T00:00:00Z",
        "dataset_hash": "sha256:synthetic",
        "data": {
            "ticker": "TEST",
            "periods": {"FY": fy_block, "FQ": fq_block},
            "quality": (
                {
                    "available_cells": 10,
                    "total_cells": 12,
                    "missing_cells": 2,
                    "issue_count": 0,
                    "issues": [],
                }
                if quality is None
                else quality
            ),
            "limitations": ["provider lag"],
            "eligibility": {"point_in_time": False, "valuation": False},
        },
    }


def _codes(issues):
    return [(issue["period"], issue["code"]) for issue in issues]


# ---------------------------------------------------------------------------
# Normal and non-ambiguous label layouts
# ---------------------------------------------------------------------------


def test_normal_fy_and_fq_have_no_warnings():
    envelope = _envelope(
        fy_rows=[_row("2022", "2022-12-31"), _row("2023", "2023-12-31"), _row("2024", "2024-12-31")],
        fq_rows=[
            _row("2024-Q1", "2024-03-31"),
            _row("2024-Q2", "2024-06-30"),
            _row("2024-Q3", "2024-09-30"),
            _row("2024-Q4", "2024-12-31"),
        ],
    )
    assert period_quality_issues(envelope) == []
    assert annotate_period_quality(envelope) is envelope
    assert envelope["status"] == "ok"


def test_sparse_labels_gaps_and_year_transition_are_allowed():
    envelope = _envelope(
        fy_rows=[_row("2018", "2018-12-31"), _row("2024", "2024-12-31")],
        fq_rows=[_row("2022-Q3", "2022-09-30"), _row("2024-Q1", "2024-03-31")],
    )
    assert period_quality_issues(envelope) == []


def test_nvda_fiscal_offset_anchors_are_allowed():
    # NVDA labels run ahead of their January anchors; FY2025 sits in 2026.
    envelope = _envelope(
        fy_rows=[
            _row("2022", "2022-01-30"),
            _row("2023", "2023-01-29"),
            _row("2024", "2024-01-28"),
            _row("2025", "2026-01-25"),
        ]
    )
    assert period_quality_issues(envelope) == []
    assert annotate_period_quality(envelope) is envelope


# ---------------------------------------------------------------------------
# Duplicates and inversions
# ---------------------------------------------------------------------------


def test_repeated_fy_label_reported_once_without_order_warning():
    envelope = _envelope(
        fy_rows=[
            _row("2023", "2023-01-01"),
            _row("2023", "2024-01-01"),
            _row("2023", "2025-01-01"),
        ]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [("FY", "period_label_repeated")]
    assert "FY" in issues[0]["message"]
    assert "2023" in issues[0]["message"]
    assert "范围" in issues[0]["message"]
    assert "造假" not in issues[0]["message"]


def test_repeated_fq_label_reported_once():
    envelope = _envelope(
        fq_rows=[_row("2023-Q2", "2023-06-30"), _row("2023-Q2", "2023-09-30")]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [("FQ", "period_label_repeated")]
    assert "FQ" in issues[0]["message"]


def test_reversed_fy_labels_reported_once():
    envelope = _envelope(
        fy_rows=[_row("2024", "2023-01-01"), _row("2023", "2024-01-01")]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [("FY", "period_label_order")]
    assert "FY" in issues[0]["message"]
    assert "范围 2023–2024" in issues[0]["message"]
    assert "核对" in issues[0]["message"]
    assert "造假" not in issues[0]["message"]


def test_reversed_fq_labels_reported_once():
    envelope = _envelope(
        fq_rows=[_row("2023-Q4", "2022-05-01"), _row("2023-Q1", "2023-05-01")]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [("FQ", "period_label_order")]


def test_multiple_repeated_labels_yield_one_warning():
    envelope = _envelope(
        fy_rows=[
            _row("2022", "2022-01-01"),
            _row("2022", "2023-01-01"),
            _row("2023", "2024-01-01"),
            _row("2023", "2025-01-01"),
        ]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [("FY", "period_label_repeated")]
    assert "2022" in issues[0]["message"] and "2023" in issues[0]["message"]


def test_period_with_both_ambiguities_has_exactly_two_stable_entries():
    envelope = _envelope(
        fy_rows=[
            _row("2023", "2023-01-01"),
            _row("2022", "2024-01-01"),
            _row("2022", "2025-01-01"),
        ]
    )
    issues = period_quality_issues(envelope)
    assert _codes(issues) == [
        ("FY", "period_label_order"),
        ("FY", "period_label_repeated"),
    ]
    assert len(issues) == 2


def test_fy_precedes_fq_and_codes_stay_stable():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        fq_rows=[_row("2024-Q1", "2024-03-31"), _row("2024-Q1", "2024-06-30")],
    )
    assert _codes(period_quality_issues(envelope)) == [
        ("FY", "period_label_repeated"),
        ("FQ", "period_label_repeated"),
    ]


# ---------------------------------------------------------------------------
# Anchor sorting, not the incoming row order
# ---------------------------------------------------------------------------


def test_anchor_sort_wins_over_descending_row_order():
    envelope = _envelope(
        fy_rows=[
            _row("2024", "2024-01-01"),
            _row("2023", "2023-01-01"),
            _row("2022", "2022-01-01"),
        ]
    )
    assert period_quality_issues(envelope) == []


def test_row_order_inversion_is_not_reported_when_anchors_ascend():
    # Row order (2024, 2022, 2023) looks inverted; anchors sort 2022 -> 2024.
    envelope = _envelope(
        fy_rows=[
            _row("2024", "2024-02-01"),
            _row("2022", "2022-02-01"),
            _row("2023", "2023-02-01"),
        ]
    )
    assert period_quality_issues(envelope) == []


def test_anchor_order_reveals_inversion_hidden_by_row_order():
    # Row order (2022 then 2024) looks fine; anchors run 2024 -> 2022.
    envelope = _envelope(
        fy_rows=[_row("2022", "2024-02-01"), _row("2024", "2022-02-01")]
    )
    assert _codes(period_quality_issues(envelope)) == [("FY", "period_label_order")]


def test_equal_anchor_ranks_are_not_an_inversion():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-05-01"), _row("2023", "2023-05-01")]
    )
    assert _codes(period_quality_issues(envelope)) == [("FY", "period_label_repeated")]


# ---------------------------------------------------------------------------
# Values, rows and other envelope fields stay untouched
# ---------------------------------------------------------------------------


def test_annotate_preserves_rows_values_order_and_metadata():
    rows = [
        _row("2023", "2023-01-01", {"revenue": 0, "profit": -1.5, "currency": "USD"}),
        _row("2023", "2024-01-01", {"revenue": None, "profit": None, "currency": "USD"}),
    ]
    envelope = _envelope(status="ok", fy_rows=rows)
    envelope["data"]["periods"]["FY"]["rows"][0]["reported_period_end"] = None
    snapshot = copy.deepcopy(envelope)
    result = annotate_period_quality(envelope)

    assert result is not envelope
    assert result["data"]["periods"]["FY"]["rows"] == snapshot["data"]["periods"]["FY"]["rows"]
    assert result["data"]["periods"]["FY"]["rows"] is not rows
    assert [r["provider_period_label"] for r in result["data"]["periods"]["FY"]["rows"]] == [
        "2023",
        "2023",
    ]
    assert result["data"]["periods"]["FY"]["rows"][0]["values"] == {
        "revenue": 0,
        "profit": -1.5,
        "currency": "USD",
    }
    assert result["data"]["periods"]["FY"]["rows"][1]["values"]["revenue"] is None
    for key in (
        "source",
        "timestamp",
        "retrieved_at",
        "dataset_hash",
    ):
        assert result[key] == snapshot[key]
    assert result["data"]["limitations"] == snapshot["data"]["limitations"]
    assert result["data"]["eligibility"] == snapshot["data"]["eligibility"]
    assert result["data"]["quality"]["available_cells"] == 10
    assert result["data"]["quality"]["total_cells"] == 12
    assert result["data"]["quality"]["missing_cells"] == 2


def test_input_envelope_is_never_mutated():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")]
    )
    snapshot = copy.deepcopy(envelope)
    annotate_period_quality(envelope)
    assert envelope == snapshot


# ---------------------------------------------------------------------------
# Status transitions and annotation bookkeeping
# ---------------------------------------------------------------------------


def test_ok_is_downgraded_to_partial():
    envelope = _envelope(
        status="ok",
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    result = annotate_period_quality(envelope)
    assert result["status"] == "partial"
    assert envelope["status"] == "ok"
    assert result["data"]["periods"]["FY"]["issues"] == [
        {
            "code": "period_label_repeated",
            "message": period_quality_issues(envelope)[0]["message"],
        }
    ]
    assert result["data"]["quality"]["issues"] == [
        {
            "period": "FY",
            "code": "period_label_repeated",
            "message": period_quality_issues(envelope)[0]["message"],
        }
    ]
    assert result["data"]["quality"]["issue_count"] == 1


def test_partial_is_kept():
    envelope = _envelope(
        status="partial",
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    assert annotate_period_quality(envelope)["status"] == "partial"


def test_stale_is_kept_even_when_annotating():
    envelope = _envelope(
        status="stale",
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    result = annotate_period_quality(envelope)
    assert result["status"] == "stale"
    assert len(result["data"]["quality"]["issues"]) == 1


def test_idempotent_annotate_does_not_double_count():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")]
    )
    first = annotate_period_quality(envelope)
    second = annotate_period_quality(first)
    third = annotate_period_quality(second)
    assert second is first
    assert third is second
    assert second["data"]["quality"]["issue_count"] == 1
    assert len(second["data"]["periods"]["FY"]["issues"]) == 1
    assert len(second["data"]["quality"]["issues"]) == 1
    assert json.dumps(second, sort_keys=True) == json.dumps(third, sort_keys=True)


def test_existing_quality_issues_and_count_are_preserved():
    existing = [
        {"period": "FQ", "code": "other_issue", "message": "keep me"},
    ]
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        quality={
            "available_cells": 7,
            "total_cells": 9,
            "missing_cells": 2,
            "issue_count": 3,
            "issues": existing,
        },
    )
    result = annotate_period_quality(envelope)
    assert result["data"]["quality"]["issues"][0] == existing[0]
    assert result["data"]["quality"]["issue_count"] == 4
    assert result["data"]["quality"]["available_cells"] == 7
    assert result["data"]["quality"]["total_cells"] == 9
    assert result["data"]["quality"]["missing_cells"] == 2
    assert result["status"] == "partial"


def test_existing_period_issue_entry_is_kept():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        fy_issues=[{"code": "other_issue", "message": "keep"}],
    )
    result = annotate_period_quality(envelope)
    assert result["data"]["periods"]["FY"]["issues"][0] == {
        "code": "other_issue",
        "message": "keep",
    }
    assert len(result["data"]["periods"]["FY"]["issues"]) == 2


def test_already_annotated_code_is_not_duplicated_or_recounted():
    envelope = _envelope(
        status="ok",
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        fy_issues=[{"code": "period_label_repeated", "message": "old"}],
        quality={
            "available_cells": 10,
            "total_cells": 12,
            "missing_cells": 2,
            "issue_count": 1,
            "issues": [
                {"period": "FY", "code": "period_label_repeated", "message": "old"}
            ],
        },
    )
    snapshot = copy.deepcopy(envelope)
    result = annotate_period_quality(envelope)
    assert result['status'] == 'partial'
    assert result['data'] == snapshot['data']
    assert envelope == snapshot
    assert result["data"]["quality"]["issue_count"] == 1


def test_issue_count_falls_back_to_original_list_length():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        quality={
            "available_cells": 1,
            "total_cells": 2,
            "missing_cells": 1,
            "issue_count": None,
            "issues": [{"period": "FQ", "code": "other", "message": "keep"}],
        },
    )
    result = annotate_period_quality(envelope)
    assert result["data"]["quality"]["issue_count"] == 2


# ---------------------------------------------------------------------------
# Bad input, insufficient metadata and clipping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "envelope",
    [
        None,
        "not an envelope",
        [],
        {},
        {"status": "ok"},
        {"status": "ok", "data": {}},
        {"status": "ok", "data": {"periods": []}},
        {"status": "ok", "data": {"periods": {"FY": [], "FQ": {}}}},
        {"status": "ok", "data": {"periods": {"FY": {"rows": "nope"}}}},
        {"status": "ok", "data": {"periods": {"FY": {"rows": [1, "x", None]}}}},
        {"status": "not_applicable", "data": {"periods": {}}},
        {"status": "unavailable", "data": {"periods": {}}},
        {"status": "error", "data": {"periods": {}}},
        {"status": None, "data": {"periods": {}}},
    ],
)
def test_bad_envelopes_do_not_raise_or_fabricate_warnings(envelope):
    assert period_quality_issues(envelope) == []
    assert annotate_period_quality(envelope) is envelope


def test_insufficient_or_bad_metadata_is_not_judged():
    one_valid = _envelope(fy_rows=[_row("2023", "2023-01-01")])
    assert period_quality_issues(one_valid) == []

    one_valid_one_bad = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2022", "2024-13-40")]
    )
    assert period_quality_issues(one_valid_one_bad) == []

    all_bad = _envelope(
        fy_rows=[
            _row("2024-2025", "2024-01-01"),
            _row("24", "2024-01-01"),
            _row("FY2024", "2024-01-01"),
            _row("2024", "2024-02-30"),
            _row("2024", "01/02/2024"),
            _row("2024", None),
        ],
        fq_rows=[
            _row("2024-Q0", "2024-01-01"),
            _row("2024-Q5", "2024-01-01"),
            _row("2024Q1", "2024-01-01"),
            _row("2024-q1", "2024-01-01"),
        ],
    )
    assert period_quality_issues(all_bad) == []


def test_over_64_rows_are_skipped_but_64_are_checked():
    start = datetime.date(2000, 1, 1)
    too_many = [
        _row("2023", (start + datetime.timedelta(days=index)).isoformat())
        for index in range(65)
    ]
    assert period_quality_issues(_envelope(fy_rows=too_many)) == []

    boundary = too_many[:64]
    assert _codes(period_quality_issues(_envelope(fy_rows=boundary))) == [
        ("FY", "period_label_repeated")
    ]


def test_bad_rows_are_skipped_without_repair():
    envelope = _envelope(
        fy_rows=[
            _row("2022", "2022-01-01"),
            _row("garbage", "2023-01-01"),
            _row("2023", "2023-01-01"),
            _row("2024", "2024-01-01", {"revenue": -5}),
        ]
    )
    assert period_quality_issues(envelope) == []
    result = annotate_period_quality(envelope)
    assert result is envelope


# ---------------------------------------------------------------------------
# Issues shapes: missing may be filled, broken shapes are never guessed at
# ---------------------------------------------------------------------------


def test_missing_issues_lists_are_filled():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
        with_issues=False,
        quality={
            "available_cells": 1,
            "total_cells": 2,
            "missing_cells": 1,
            "issue_count": 0,
        },
    )
    result = annotate_period_quality(envelope)
    assert isinstance(result["data"]["periods"]["FY"]["issues"], list)
    assert len(result["data"]["periods"]["FY"]["issues"]) == 1
    assert len(result["data"]["quality"]["issues"]) == 1
    assert result["data"]["quality"]["issue_count"] == 1


def test_broken_period_issues_shape_is_left_alone():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    envelope["data"]["periods"]["FY"]["issues"] = {"code": "period_label_repeated"}
    snapshot = copy.deepcopy(envelope)
    assert annotate_period_quality(envelope) is envelope
    assert envelope == snapshot


def test_broken_quality_issues_shape_is_left_alone():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    envelope["data"]["quality"]["issues"] = "not-a-list"
    snapshot = copy.deepcopy(envelope)
    assert annotate_period_quality(envelope) is envelope
    assert envelope == snapshot


def test_missing_quality_block_is_left_alone():
    envelope = _envelope(
        fy_rows=[_row("2023", "2023-01-01"), _row("2023", "2024-01-01")],
    )
    del envelope["data"]["quality"]
    assert annotate_period_quality(envelope) is envelope
