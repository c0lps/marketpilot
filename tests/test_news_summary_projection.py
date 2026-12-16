"""Unit tests for the pure news-summary projection.

Only the projection module is exercised: fixed, explicit expectations, no
network, model, disk or business calls.  The algorithm is not re-implemented
here; each case spells out the expected five-field record.
"""

import copy

import pytest

from marketpilot.news_summary_projection import latest_news_summary


class ExplodingPayload:
    """A heavy report body: any traversal attempt is a defect."""

    def __iter__(self):
        raise AssertionError("report body must not be iterated")

    def __getitem__(self, key):
        raise AssertionError("report body must not be indexed")

    def __len__(self):
        raise AssertionError("report body must not be measured")

    def __repr__(self):
        return "<heavy-payload>"


def _job(job_id, ticker, created_at, *, news_request=True, status="completed", **extra):
    job = {
        "id": job_id,
        "ticker": ticker,
        "status": status,
        "created_at": created_at,
        "news_request": news_request,
    }
    job.update(extra)
    return job


def test_empty_mapping_returns_none():
    assert latest_news_summary({}, "AAPL") is None


def test_no_matching_symbol_returns_none():
    jobs = {
        "a": _job("a", "MSFT", "2026-10-01T00:00:00Z"),
        "b": _job("b", "NVDA", "2026-10-02T00:00:00Z", news_request=False),
    }
    assert latest_news_summary(jobs, "AAPL") is None


def test_non_news_job_for_same_ticker_is_skipped():
    jobs = {
        "news": _job("news", "AAPL", "2026-10-01T00:00:00Z"),
        "backtest": _job("backtest", "AAPL", "2026-10-02T00:00:00Z", news_request=False),
    }
    assert latest_news_summary(jobs, "AAPL") == {
        "id": "news",
        "ticker": "AAPL",
        "status": "completed",
        "actual_engine": "not_recorded",
        "fallback": False,
    }


def test_picks_newest_matching_job():
    jobs = {
        "old": _job("old", "AAPL", "2026-10-01T00:00:00Z"),
        "new": _job("new", "AAPL", "2026-10-03T00:00:00Z"),
        "middle": _job("middle", "AAPL", "2026-10-02T00:00:00Z"),
        "other": _job("other", "MSFT", "2026-10-04T00:00:00Z"),
    }
    assert latest_news_summary(jobs, "AAPL")["id"] == "new"


def test_window_is_global_and_applied_before_symbol_filter():
    # 100 strictly newer jobs for another symbol push the only AAPL job to
    # rank 101: filtering by symbol first would wrongly return it.
    jobs = {
        "match": _job("match", "AAPL", "2026-10-01T00:00:00Z"),
    }
    for index in range(100):
        key = "filler{}".format(index)
        jobs[key] = _job(key, "MSFT", "2026-10-02T00:00:{:02d}Z".format(index))

    assert len(jobs) == 101
    assert latest_news_summary(jobs, "AAPL") is None


def test_match_exactly_at_window_boundary_is_returned():
    jobs = {
        "match": _job("match", "AAPL", "2026-10-01T00:00:00Z"),
    }
    for index in range(99):
        key = "filler{}".format(index)
        jobs[key] = _job(key, "MSFT", "2026-10-02T00:00:{:02d}Z".format(index))

    assert len(jobs) == 100
    assert latest_news_summary(jobs, "AAPL")["id"] == "match"


def test_equal_timestamps_keep_insertion_order():
    jobs = {
        "first": _job("first", "AAPL", "2026-10-01T00:00:00Z"),
        "second": _job("second", "AAPL", "2026-10-01T00:00:00Z"),
    }
    assert latest_news_summary(jobs, "AAPL")["id"] == "first"


def test_missing_and_bad_entries_sort_last():
    jobs = {
        "no_created_at": _job("no_created_at", "AAPL", "2026-10-06T00:00:00Z"),
        "dated": _job("dated", "AAPL", "2026-10-01T00:00:00Z"),
        "junk_string": "not a job",
        "junk_none": None,
    }
    del jobs["no_created_at"]["created_at"]

    assert latest_news_summary(jobs, "AAPL")["id"] == "dated"
    assert latest_news_summary({"only": _job("only", "AAPL", "2026-10-01T00:00:00Z")}, "AAPL")["id"] == "only"


def test_data_analysis_engine_wins():
    jobs = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            actual_engine="job-level-engine",
            result={"data": {"analysis_engine": "data-engine"}, "source": "Dexter-runner"},
        )
    }
    record = latest_news_summary(jobs, "AAPL")
    assert record["actual_engine"] == "data-engine"
    assert record["fallback"] is False


def test_job_actual_engine_used_when_data_engine_absent():
    jobs = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            actual_engine="job-level-engine",
            result={"data": {}, "source": "Dexter-runner"},
        )
    }
    assert latest_news_summary(jobs, "AAPL")["actual_engine"] == "job-level-engine"


def test_falsy_data_engine_falls_through_to_job_engine():
    jobs = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            actual_engine="job-level-engine",
            result={"data": {"analysis_engine": ""}},
        )
    }
    assert latest_news_summary(jobs, "AAPL")["actual_engine"] == "job-level-engine"


def test_dexter_source_is_last_resort_engine():
    jobs = {"job": _job("job", "AAPL", "2026-10-01T00:00:00Z", result={"source": "Dexter fallback"})}
    record = latest_news_summary(jobs, "AAPL")
    assert record["actual_engine"] == "Dexter"
    assert record["fallback"] is False


def test_lowercase_source_is_not_treated_as_dexter():
    jobs = {"job": _job("job", "AAPL", "2026-10-01T00:00:00Z", result={"source": "dexter"})}
    assert latest_news_summary(jobs, "AAPL")["actual_engine"] == "not_recorded"


def test_missing_engine_is_not_recorded():
    jobs = {"job": _job("job", "AAPL", "2026-10-01T00:00:00Z")}
    record = latest_news_summary(jobs, "AAPL")
    assert record["actual_engine"] == "not_recorded"
    assert record["fallback"] is False


def test_non_dict_result_and_data_are_empty():
    jobs = {
        "string_result": _job("string_result", "AAPL", "2026-10-02T00:00:00Z", result="oops"),
        "list_data": _job(
            "list_data",
            "AAPL",
            "2026-10-01T00:00:00Z",
            result={"data": ["not", "a", "mapping"], "source": "Dexter"},
        ),
    }
    string_record = latest_news_summary({"job": jobs["string_result"]}, "AAPL")
    assert string_record["actual_engine"] == "not_recorded"
    assert latest_news_summary({"job": jobs["list_data"]}, "AAPL")["actual_engine"] == "Dexter"


def test_fallback_only_follows_derived_engine():
    fallback_engine = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            result={"data": {"analysis_engine": "MarketPilot evidence reasoning"}},
        )
    }
    assert latest_news_summary(fallback_engine, "AAPL")["fallback"] is True

    stored_flag = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            fallback=True,
            result={"data": {"analysis_engine": "Dexter"}},
        )
    }
    record = latest_news_summary(stored_flag, "AAPL")
    assert record["actual_engine"] == "Dexter"
    assert record["fallback"] is False

    stored_not_recorded = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            result={"data": {"analysis_engine": "not_recorded"}},
        )
    }
    assert latest_news_summary(stored_not_recorded, "AAPL")["fallback"] is False


@pytest.mark.parametrize("status", ["running", "failed"])
def test_running_and_failed_jobs_are_selectable(status):
    jobs = {"job": _job("job", "AAPL", "2026-10-01T00:00:00Z", status=status)}
    assert latest_news_summary(jobs, "AAPL")["status"] == status


def test_heavy_bodies_are_never_traversed():
    jobs = {
        "job": _job(
            "job",
            "AAPL",
            "2026-10-01T00:00:00Z",
            result={
                "data": {
                    "analysis_engine": "Dexter",
                    "evidence": ExplodingPayload(),
                    "report_body": ExplodingPayload(),
                },
                "evidence": ExplodingPayload(),
                "summary_text": ExplodingPayload(),
            },
        )
    }
    record = latest_news_summary(jobs, "AAPL")
    assert record == {
        "id": "job",
        "ticker": "AAPL",
        "status": "completed",
        "actual_engine": "Dexter",
        "fallback": False,
    }


def test_record_has_exactly_the_five_fields_in_order():
    jobs = {"job": _job("job", "AAPL", "2026-10-01T00:00:00Z")}
    record = latest_news_summary(jobs, "AAPL")
    assert list(record) == ["id", "ticker", "status", "actual_engine", "fallback"]


def test_input_is_not_mutated():
    jobs = {
        "a": _job(
            "a",
            "AAPL",
            "2026-10-02T00:00:00Z",
            actual_engine="job-level-engine",
            result={"data": {"analysis_engine": "data-engine"}, "source": "Dexter"},
        ),
        "b": _job("b", "AAPL", "2026-10-01T00:00:00Z"),
        "junk": 17,
    }
    before = copy.deepcopy(jobs)
    latest_news_summary(jobs, "AAPL")
    latest_news_summary(jobs, "MSFT")
    assert jobs == before
