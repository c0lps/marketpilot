"""Two-phase, read-only candidate reader over one SQLite snapshot.

The reader exists to remove the old global ``LIMIT 2000`` truncation that ran
before scope matching: a matching item older than the newest thousands of rows
must still be found, while full ``payload`` JSON is loaded only for items the
matcher actually accepted.

Phase 1 scans lightweight projection columns (``id`` plus six matcher fields)
with ``fetchmany`` batches, no global ``LIMIT`` and no ``fetchall``.  Phase 2
loads full rows only for matched ids, in bound batches, and calls the matcher
again on each complete row so SQLite projection artefacts (containers become
text, JSON booleans become integers) cannot produce false positives.

Both phases run in one explicit read transaction on the connection supplied by
``connect``, so a concurrent writer cannot change what the caller sees.  The
reader never writes business data and never changes pragmas or configuration.
"""

from __future__ import annotations

import json

#: Fields the matcher may rely on during the lightweight first phase.
MATCHER_FIELDS = ("title", "url", "scope", "source_primary", "user_material", "evidence_kind")

MAX_BATCH_SIZE = 500
DEFAULT_BATCH_SIZE = 256

_METADATA_SQL = (
    "SELECT id, "
    "json_extract(payload, '$.title'), "
    "json_extract(payload, '$.url'), "
    "json_extract(payload, '$.scope'), "
    "json_extract(payload, '$.source_primary'), "
    "json_extract(payload, '$.user_material'), "
    "json_extract(payload, '$.evidence_kind') "
    "FROM news_intelligence_items "
    "ORDER BY COALESCE(published, first_seen) DESC, rowid ASC"
)

_PAYLOAD_SQL = "SELECT id, payload FROM news_intelligence_items WHERE id IN ({placeholders})"


def _validate_batch_size(batch_size):
    # bool is an int subclass; reject it explicitly.
    if type(batch_size) is not int or not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(f"batch_size must be an int between 1 and {MAX_BATCH_SIZE}, got {batch_size!r}")


def read_news_candidates(connect, matcher, *, batch_size=DEFAULT_BATCH_SIZE):
    """Return ``[(row, classification), ...]`` in database order.

    ``connect`` is a zero-argument factory returning a new
    ``sqlite3.Connection``; the reader owns and closes it.  ``matcher`` is
    called first with a dict holding ``id`` and :data:`MATCHER_FIELDS`, then
    again with each complete parsed payload.  Only truthy results are kept, and
    a row is returned only when both calls accepted it.  Any error propagates
    after the connection is closed; no partial result is returned.
    """
    _validate_batch_size(batch_size)

    connection = connect()
    try:
        cursor = connection.cursor()
        # One explicit read transaction: phase 1 takes the snapshot, phase 2
        # sees exactly that snapshot even if another connection writes between.
        cursor.execute("BEGIN")
        cursor.execute(_METADATA_SQL)

        matched = []
        while True:
            metadata_rows = cursor.fetchmany(batch_size)
            if not metadata_rows:
                break
            for row in metadata_rows:
                metadata = {"id": row[0]}
                for name, value in zip(MATCHER_FIELDS, row[1:]):
                    metadata[name] = value
                classification = matcher(metadata)
                if classification:
                    matched.append((row[0], classification))

        if not matched:
            return []

        accepted = {}
        for start in range(0, len(matched), batch_size):
            batch = matched[start : start + batch_size]
            placeholders = ",".join("?" for _ in batch)
            cursor.execute(
                _PAYLOAD_SQL.format(placeholders=placeholders),
                tuple(item_id for item_id, _ in batch),
            )
            while True:
                payload_rows = cursor.fetchmany(batch_size)
                if not payload_rows:
                    break
                for item_id, payload in payload_rows:
                    row = json.loads(payload)
                    if not isinstance(row, dict):
                        raise ValueError("News candidate payload must be an object")
                    classification = matcher(row)
                    if classification:
                        accepted[item_id] = (row, classification)

        # Assemble in first-phase order; an IN query gives no row order.
        return [accepted[item_id] for item_id, _ in matched if item_id in accepted]
    finally:
        try:
            # Read-only: never commit.  Roll back the explicit transaction so
            # the caller's connection is left clean before it is closed.
            connection.rollback()
        except Exception:
            pass
        finally:
            connection.close()
