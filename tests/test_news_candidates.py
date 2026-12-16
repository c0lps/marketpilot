"""Contract tests for the two-phase news candidate reader.

These tests build their own temporary SQLite databases and assert expected
results independently of the production implementation.
"""

import json
import sqlite3

import pytest

from marketpilot.news_candidates import read_news_candidates

SCHEMA = (
    "CREATE TABLE news_intelligence_items ("
    "id TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT, published TEXT, payload TEXT)"
)


def make_db(path):
    db = sqlite3.connect(path)
    db.execute(SCHEMA)
    db.commit()
    return db


def payload(item_id, title, *, url="https://example.com/item", scope="company",
            source_primary=False, user_material=False, evidence_kind=None, **extra):
    data = {
        "id": item_id,
        "title": title,
        "url": url,
        "scope": scope,
        "source_primary": source_primary,
        "user_material": user_material,
        "evidence_kind": evidence_kind,
    }
    data.update(extra)
    return data


def insert(db, item_id, title, *, published=None,
           first_seen="2026-01-01T00:00:00+00:00", **fields):
    db.execute(
        "INSERT INTO news_intelligence_items VALUES (?,?,?,?,?)",
        (item_id, first_seen, first_seen, published, json.dumps(payload(item_id, title, **fields))),
    )


def snapshot(db):
    return db.execute(
        "SELECT id, first_seen, last_seen, published, payload FROM news_intelligence_items ORDER BY rowid"
    ).fetchall()


def only_titles(rows):
    return [row["title"] for row, _ in rows]


class CursorProxy:
    """Records every cursor call and forbids fetchall / oversized fetchmany."""

    def __init__(self, real, limit, log):
        self._real = real
        self._limit = limit
        self._log = log
        self._sql = ""

    def execute(self, sql, params=()):
        self._sql = " ".join(sql.split())
        self._log.append(("execute", self._sql, len(tuple(params))))
        self._real.execute(sql, params)
        return self

    def fetchmany(self, size=-1):
        assert size is not None and size >= 0, "fetchmany requires a positive batch size"
        assert size <= self._limit, f"fetchmany({size}) exceeds batch_size={self._limit}"
        self._log.append(("fetchmany", self._sql, size))
        return self._real.fetchmany(size)

    def fetchall(self):
        raise AssertionError("fetchall is forbidden in the candidate reader")


class ConnectionProxy:
    """Wraps a real connection so the reader's access pattern is observable."""

    def __init__(self, real, limit):
        self._real = real
        self.limit = limit
        self.log = []
        self.closed = False

    def cursor(self):
        return CursorProxy(self._real.cursor(), self.limit, self.log)

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)

    def rollback(self):
        self._real.rollback()

    def close(self):
        self.closed = True
        self._real.close()


def test_target_beyond_two_thousand_unrelated_rows_still_matches(tmp_path):
    db = make_db(tmp_path / "beyond.db")
    for index in range(2001):
        insert(db, f"flood-{index}", f"Unrelated market chatter {index}",
               published=f"2026-10-2{index % 9}T00:00:0{index % 10}+00:00")
    insert(db, "target", "Intel quarterly earnings release", published="2020-01-01T00:00:00+00:00")
    db.commit()
    real = sqlite3.connect(tmp_path / "beyond.db")

    rows = read_news_candidates(lambda: real, lambda item: "company" if "Intel" in item["title"] else None)

    assert [(row["id"], classification) for row, classification in rows] == [("target", "company")]
    assert only_titles(rows) == ["Intel quarterly earnings release"]


def test_order_uses_published_then_first_seen_and_rowid(tmp_path):
    db = make_db(tmp_path / "order.db")
    insert(db, "a", "A older", published="2026-10-01T00:00:00+00:00")
    insert(db, "b", "B newest", published="2026-10-03T00:00:00+00:00")
    insert(db, "c", "C undated", published=None, first_seen="2026-10-02T00:00:00+00:00")
    insert(db, "d", "D undated tie", published=None, first_seen="2026-10-02T00:00:00+00:00")
    insert(db, "e", "E newest tie", published="2026-10-03T00:00:00+00:00")
    db.commit()
    real = sqlite3.connect(tmp_path / "order.db")

    rows = read_news_candidates(lambda: real, lambda item: "label", batch_size=2)

    assert [row["id"] for row, _ in rows] == ["b", "e", "c", "d", "a"]
    assert [classification for _, classification in rows] == ["label"] * 5
    assert only_titles(rows) == ["B newest", "E newest tie", "C undated", "D undated tie", "A older"]


def test_zero_matches_never_reads_payload(tmp_path):
    db = make_db(tmp_path / "zero.db")
    insert(db, "a", "Alpha")
    insert(db, "b", "Beta")
    db.commit()
    real = sqlite3.connect(tmp_path / "zero.db")
    proxy = ConnectionProxy(real, limit=2)

    rows = read_news_candidates(lambda: proxy, lambda item: None, batch_size=2)

    assert rows == []
    executed = [sql for kind, sql, _ in proxy.log if kind == "execute"]
    assert not any(sql.startswith("SELECT id, payload") for sql in executed)
    assert not any("WHERE id IN" in sql for sql in executed)
    assert proxy.closed


def test_batches_are_bounded_and_ordered(tmp_path):
    db = make_db(tmp_path / "batch.db")
    for index in range(20):
        insert(db, f"id-{index:02d}", f"Item {index:02d}",
               published=f"2026-10-0{index % 9 + 1}T00:00:00+00:00")
    db.commit()
    real = sqlite3.connect(tmp_path / "batch.db")
    proxy = ConnectionProxy(real, limit=7)

    rows = read_news_candidates(lambda: proxy, lambda item: "all", batch_size=7)

    expected = [f"id-{index:02d}" for index in
                sorted(range(20), key=lambda index: (-(index % 9), index))]
    assert [row["id"] for row, _ in rows] == expected
    fetch_sizes = [size for kind, _, size in proxy.log if kind == "fetchmany"]
    assert fetch_sizes and max(fetch_sizes) <= 7
    payload_queries = [(sql, size) for kind, sql, size in proxy.log
                       if kind == "execute" and "WHERE id IN" in sql]
    assert len(payload_queries) == 3  # ceil(20 / 7)
    assert all(1 <= size <= 7 for _, size in payload_queries)
    assert proxy.closed


def test_full_row_recheck_filters_projection_artifact(tmp_path):
    db = make_db(tmp_path / "artifact.db")
    insert(db, "user", "User excerpt", user_material=True)
    db.commit()
    real = sqlite3.connect(tmp_path / "artifact.db")
    seen = []

    def matcher(item):
        seen.append(item)
        # Phase 1 projects JSON true as integer 1; phase 2 has a real bool.
        value = item.get("user_material")
        return "user-material" if type(value) is int and value == 1 else None

    rows = read_news_candidates(lambda: real, matcher)

    assert rows == []
    assert len(seen) == 2
    assert isinstance(seen[0]["user_material"], int) and not isinstance(seen[0]["user_material"], bool)
    assert seen[1]["user_material"] is True


@pytest.mark.parametrize("where", ["phase1", "phase2"])
def test_error_closes_connection_and_leaves_database_unchanged(tmp_path, where):
    db = make_db(tmp_path / f"error-{where}.db")
    insert(db, "a", "Alpha")
    insert(db, "b", "Beta")
    db.commit()
    before = snapshot(db)
    db.close()
    real = sqlite3.connect(tmp_path / f"error-{where}.db")
    proxy = ConnectionProxy(real, limit=256)

    def matcher(item):
        if where == "phase1":
            raise RuntimeError("matcher failed while scanning metadata")
        if item.get("id") == "b":
            raise RuntimeError("matcher failed on full row")
        return "all"

    with pytest.raises(RuntimeError):
        read_news_candidates(lambda: proxy, matcher)

    assert proxy.closed
    with pytest.raises(sqlite3.ProgrammingError):
        real.execute("SELECT 1")
    check = sqlite3.connect(tmp_path / f"error-{where}.db")
    assert snapshot(check) == before
    check.close()


def test_success_closes_connection_and_leaves_database_unchanged(tmp_path):
    db = make_db(tmp_path / "success.db")
    insert(db, "a", "Alpha", published="2026-10-01T00:00:00+00:00")
    insert(db, "b", "Beta")
    db.commit()
    before = snapshot(db)
    real = sqlite3.connect(tmp_path / "success.db")
    proxy = ConnectionProxy(real, limit=1)

    rows = read_news_candidates(lambda: proxy, lambda item: "kept", batch_size=1)

    assert [row["id"] for row, _ in rows] == ["a", "b"]
    assert proxy.closed
    with pytest.raises(sqlite3.ProgrammingError):
        real.execute("SELECT 1")
    assert snapshot(db) == before


def test_sees_one_snapshot_even_if_matcher_writes_between_phases(tmp_path):
    path = tmp_path / "wal.db"
    db = make_db(path)
    db.execute("PRAGMA journal_mode=WAL")
    insert(db, "target", "Original headline", published="2026-10-05T00:00:00+00:00", excerpt="body")
    insert(db, "other", "Another headline", published="2026-10-04T00:00:00+00:00", excerpt="body")
    db.commit()
    db.close()

    writer = sqlite3.connect(path)
    mutated = []

    def matcher(item):
        if "excerpt" not in item:  # metadata pass; full payloads carry excerpt
            if item["id"] == "target" and not mutated:
                writer.execute(
                    "UPDATE news_intelligence_items SET payload=? WHERE id=?",
                    (json.dumps(payload("target", "Changed headline", excerpt="body")), "target"),
                )
                writer.commit()
                mutated.append(item["id"])
        return "article"

    real = sqlite3.connect(path)
    rows = read_news_candidates(lambda: real, matcher, batch_size=1)

    assert mutated == ["target"]
    assert [row["id"] for row, _ in rows] == ["target", "other"]
    assert [row["title"] for row, _ in rows] == ["Original headline", "Another headline"]
    assert writer.execute(
        "SELECT json_extract(payload,'$.title') FROM news_intelligence_items WHERE id='target'"
    ).fetchone()[0] == "Changed headline"
    writer.close()
    with pytest.raises(sqlite3.ProgrammingError):
        real.execute("SELECT 1")


@pytest.mark.parametrize("bad", [0, -1, 501, True, False, 1.5, "256", None])
def test_invalid_batch_size_is_rejected_before_connecting(bad):
    calls = []

    def connect():
        calls.append(bad)
        raise AssertionError("connect must not be called for an invalid batch_size")

    with pytest.raises(ValueError):
        read_news_candidates(connect, lambda item: None, batch_size=bad)
    assert calls == []


def test_full_payload_is_not_repaired_with_a_generated_id(tmp_path):
    path=tmp_path/'no-repair.db';db=make_db(path)
    original={'title':'Target','url':'https://example.com/target','scope':'INTC'}
    db.execute('INSERT INTO news_intelligence_items VALUES (?,?,?,?,?)',('physical-id','2026-01-01',None,None,json.dumps(original)));db.commit()
    rows=read_news_candidates(lambda:sqlite3.connect(path),lambda item:'company' if item.get('title')=='Target' else None)
    assert rows==[(original,'company')]
    assert 'id' not in rows[0][0]
    assert json.loads(db.execute('SELECT payload FROM news_intelligence_items').fetchone()[0])==original


def test_non_object_payload_does_not_return_a_partial_success(tmp_path):
    path=tmp_path/'non-object.db';db=make_db(path)
    db.execute('INSERT INTO news_intelligence_items VALUES (?,?,?,?,?)',('bad','2026-01-01',None,None,'[]'));db.commit()
    connection=sqlite3.connect(path)
    with pytest.raises(ValueError):read_news_candidates(lambda:connection,lambda item:'candidate')
    with pytest.raises(sqlite3.ProgrammingError):connection.execute('SELECT 1')
