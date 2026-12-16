"""Pure projection of the latest news-research job for a summary read path.

This module is intentionally standalone: it performs no IO, does not touch
``Workspace``, and never mutates its input.  The caller (Codex wiring) is
responsible for passing the live job mapping and for normalising ``symbol`` to
upper case.

Contract
--------
``latest_news_summary(jobs, symbol)``:

1. Take every dict entry of ``jobs.values()`` (non-dict junk is skipped).
2. Sort the *whole* collection by ``created_at`` string, descending, stably.
   A missing or non-string ``created_at`` sorts as ``""`` and therefore last.
   Equal timestamps keep their original insertion order.
3. Keep only the global first 100 entries, then pick the first one whose
   ``ticker`` equals ``symbol`` and whose ``news_request`` is truthy.
   No extra status filter: running/failed jobs are selectable.
4. Return ``None`` when nothing matches, otherwise exactly five fields:
   ``id``, ``ticker``, ``status``, ``actual_engine``, ``fallback``.

Engine resolution mirrors the existing semantics, in priority order:

* ``result.data.analysis_engine`` (``result``/``data`` that are not dicts count
  as empty),
* the job-level ``actual_engine``,
* a ``result.source`` string starting with ``"Dexter"`` -> ``"Dexter"``,
* otherwise ``"not_recorded"``.

Engines are never guessed from report prose, and the job's own stored
``fallback`` marker is not trusted: ``fallback`` is derived only from the
resolved engine and is true exactly when that engine is
``"MarketPilot evidence reasoning"``.

Heavy payloads (``evidence``, ``result`` bodies) are never iterated, copied or
serialised; only the small fields listed above are read.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

__all__ = ["GLOBAL_WINDOW", "FALLBACK_ENGINE", "latest_news_summary"]

#: Number of globally newest jobs considered before matching on symbol.
GLOBAL_WINDOW = 100

#: Engine whose result is the generic reasoning fallback.
FALLBACK_ENGINE = "MarketPilot evidence reasoning"

#: Engine recorded when nothing usable was persisted.
NOT_RECORDED_ENGINE = "not_recorded"

#: Source prefix used by the Dexter runner as a last-resort engine hint.
DEXTER_SOURCE_PREFIX = "Dexter"


def _mapping(value: Any) -> Mapping[str, Any]:
    """Return ``value`` when it is an explicit dict, else an empty mapping."""

    return value if isinstance(value, dict) else {}


def _created_at(entry: Mapping[str, Any]) -> str:
    """Sort key: the stored ``created_at`` string, or ``""`` when unusable."""

    value = entry.get("created_at")
    return value if isinstance(value, str) else ""


def _project(job: Mapping[str, Any]) -> Dict[str, Any]:
    """Project one job down to the five summary fields."""

    output = _mapping(job.get("result"))
    data = _mapping(output.get("data"))

    actual = data.get("analysis_engine") or job.get("actual_engine")
    if not actual:
        source = output.get("source")
        if isinstance(source, str) and source.startswith(DEXTER_SOURCE_PREFIX):
            actual = DEXTER_SOURCE_PREFIX
    actual_engine = actual or NOT_RECORDED_ENGINE

    return {
        "id": job.get("id"),
        "ticker": job.get("ticker"),
        "status": job.get("status"),
        "actual_engine": actual_engine,
        "fallback": actual_engine == FALLBACK_ENGINE,
    }


def _ordered_entries(jobs: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    """Globally newest-first dict entries, capped at the global window."""

    entries = [job for job in jobs.values() if isinstance(job, dict)]
    ordered = sorted(entries, key=_created_at, reverse=True)
    return ordered[:GLOBAL_WINDOW]


def latest_news_summary(
    jobs: Mapping[str, Any],
    symbol: str,
) -> Optional[Dict[str, Any]]:
    """Return the newest news-research job summary for ``symbol``.

    ``symbol`` is expected to be already normalised (upper case) by the caller.
    Returns ``None`` when no job in the global newest-100 window matches.
    """

    for job in _ordered_entries(jobs):
        if job.get("ticker") != symbol:
            continue
        if not job.get("news_request"):
            continue
        return _project(job)
    return None
