"""Cross-day / buried pending charges and non-blocking budget reads.

Every case builds a real ``LLMBudget`` on a temporary directory (real SQLite),
never touches production ``data/``, and no request is sent to a provider.
"""
import asyncio
import contextlib
import json
import threading
import time
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from marketpilot.llm_budget import LLMBudget, PENDING_LIMIT

MODEL = 'deepseek-flash'


def insert(budget, rid, day, status, purpose='news', reserved='0.100000', settled=None,
           created=None, detail=None):
    """Insert one ledger row directly so any persisted (even malformed) state is tested."""
    stamp = time.time() if created is None else created
    db = budget._tx()
    try:
        db.execute('INSERT INTO llm_budget_ledger VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (rid, day, status, MODEL, purpose, reserved, settled, stamp, stamp, detail))
        budget._close(db)
    except BaseException:
        budget._rollback(db)
        db.close()
        raise


def snapshot(budget):
    """Ledger rows and config exactly as persisted (used to prove status is read-only)."""
    db = budget._tx()
    try:
        rows = db.execute('SELECT * FROM llm_budget_ledger ORDER BY id').fetchall()
        config = db.execute('SELECT key, value FROM llm_budget_config ORDER BY key').fetchall()
        budget._close(db)
    except BaseException:
        budget._rollback(db)
        db.close()
        raise
    return rows, config


def ids(state):
    return [row['id'] for row in state['pending_unknown_charges']]


def test_previous_day_uncertain_survives_fifty_newer_today_rows(tmp_path):
    budget = LLMBudget(tmp_path)
    day = budget.status()['day']
    previous = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    insert(budget, 'prev-uncertain', previous, 'uncertain', reserved='1.500000',
           settled='1.500000', created=time.time() - 90000,
           detail=json.dumps({'reason': 'usage_missing'}))
    base = time.time() - 3600
    for index in range(51):
        insert(budget, f'today-settled-{index:02d}', day, 'settled', reserved='0.100000',
               settled='0.010000', created=base + index)
    state = budget.status()
    assert ids(state) == ['prev-uncertain']
    assert state['pending_unknown_count'] == 1
    assert state['pending_unknown_limit'] == PENDING_LIMIT
    assert state['pending_unknown_truncated'] is False
    assert state['pending_unknown_charges'][0]['day'] == previous
    assert state['pending_unknown_charges'][0]['reason_code'] == 'usage_missing'
    # Today's own view is unchanged: 50 newest rows and today's totals only.
    assert len(state['recent']) == 50
    assert all(row['id'].startswith('today-settled') for row in state['recent'])
    assert state['charged_today'] == '0.510000'
    assert state['uncertain_today'] == '0.000000'


def test_today_pending_buried_by_fifty_recent_rows_is_still_reported(tmp_path):
    budget = LLMBudget(tmp_path)
    day = budget.status()['day']
    now = time.time()
    insert(budget, 'old-pending', day, 'uncertain', purpose='research', reserved='2.000000',
           settled='2.000000', created=now - 7200,
           detail=json.dumps({'reason': 'usage_invalid'}))
    for index in range(50):
        insert(budget, f'newer-settled-{index:02d}', day, 'settled', reserved='0.100000',
               settled='0.010000', created=now - 1800 + index)
    state = budget.status()
    assert ids(state) == ['old-pending']
    assert 'old-pending' not in [row['id'] for row in state['recent']]
    assert state['pending_unknown_count'] == 1
    assert state['uncertain_today'] == '2.000000'
    assert state['charged_today'] == '2.500000'          # old uncertain 2.0 + 50 x 0.01
    assert state['pending_unknown_charges'][0]['status'] == 'uncertain'


def test_more_than_limit_pending_is_bounded_but_count_and_order_are_complete(tmp_path):
    budget = LLMBudget(tmp_path)
    day = budget.status()['day']
    for index in range(63):
        # Identical ``created`` proves the explicit id tie-break keeps the order stable.
        insert(budget, f'pending-{index:03d}', day,
               'uncertain' if index % 2 == 0 else 'over_reserved',
               reserved='0.100000', settled='0.120000', created=5000.0,
               detail=json.dumps({'reason': 'exceeded_reservation' if index % 2 else 'request_not_ok'}))
    state = budget.status()
    pending = state['pending_unknown_charges']
    assert len(pending) == PENDING_LIMIT == 50
    assert state['pending_unknown_count'] == 63
    assert state['pending_unknown_truncated'] is True
    assert [row['id'] for row in pending] == [f'pending-{index:03d}' for index in range(62, 12, -1)]
    assert pending[0]['status'] == 'uncertain'
    assert pending[1]['status'] == 'over_reserved'       # over_reserved included
    assert state['uncertain_today'] == '3.840000'        # 32 uncertain rows x 0.12 settled


def test_detail_is_reduced_to_known_reasons_and_raw_text_never_escapes(tmp_path):
    budget = LLMBudget(tmp_path)
    day = budget.status()['day']
    marker = 'SECRET-MARKER-9f3a'
    insert(budget, 'bad-json', day, 'uncertain', detail='{not json ' + marker)
    insert(budget, 'unknown-reason', day, 'uncertain',
           detail=json.dumps({'reason': 'made_up_' + marker, 'note': marker}))
    insert(budget, 'no-detail', day, 'uncertain', detail=None)
    insert(budget, 'list-detail', day, 'uncertain', detail=json.dumps([marker]))
    insert(budget, 'allowed', day, 'over_reserved',
           detail=json.dumps({'reason': 'exceeded_reservation', 'note': marker}))
    state = budget.status()
    payload = json.dumps(state, ensure_ascii=False)
    assert marker not in payload
    assert 'not json' not in payload
    reasons = {row['id']: row['reason_code'] for row in state['pending_unknown_charges']}
    assert reasons == {'bad-json': 'unknown', 'unknown-reason': 'unknown',
                       'no-detail': 'unknown', 'list-detail': 'unknown',
                       'allowed': 'exceeded_reservation'}
    assert all('detail' not in row for row in state['pending_unknown_charges'])


def test_pending_amounts_keep_real_zero_and_report_missing_as_none(tmp_path):
    budget = LLMBudget(tmp_path)
    day = budget.status()['day']
    insert(budget, 'zero', day, 'uncertain', reserved='0.000000', settled='0.000000',
           detail=json.dumps({'reason': 'usage_missing'}))
    insert(budget, 'no-settled', day, 'uncertain', reserved='0.500000', settled=None,
           detail=json.dumps({'reason': 'usage_missing'}))
    insert(budget, 'bad-reserved', day, 'over_reserved', reserved='', settled='0.900000',
           detail=json.dumps({'reason': 'exceeded_reservation'}))
    rows = {row['id']: row for row in budget.status()['pending_unknown_charges']}
    assert rows['zero']['reserved_cny'] == '0.000000'
    assert rows['zero']['settled_cny'] == '0.000000'
    assert rows['no-settled']['settled_cny'] is None
    assert rows['bad-reserved']['reserved_cny'] is None
    assert rows['bad-reserved']['settled_cny'] == '0.900000'


def test_status_is_one_read_only_transaction_and_keeps_today_compatibility(tmp_path, monkeypatch):
    budget = LLMBudget(tmp_path)
    budget.set_daily_limit('20')
    day = budget.status()['day']
    insert(budget, 'review-row', day, 'uncertain', reserved='1.000000', settled='1.000000',
           detail=json.dumps({'reason': 'usage_missing'}))
    before = snapshot(budget)
    calls = []
    real_tx = budget._tx

    def counted_tx():
        calls.append(1)
        return real_tx()

    monkeypatch.setattr(budget, '_tx', counted_tx)
    state = budget.status()
    assert len(calls) == 1, 'policy, totals, recent and pending must share one transaction'
    monkeypatch.setattr(budget, '_tx', real_tx)
    assert snapshot(budget) == before, 'status must not write ledger or config'
    assert state['needs_review'] is False
    assert state['daily_limit'] == '20.000000'
    assert state['configured'] is True and state['paused'] is False
    assert state['remaining'] == '19.000000'
    assert set(state['recent'][0]) >= {'id', 'status', 'model', 'purpose',
                                       'reserved_cny', 'settled_cny', 'created', 'day'}
    assert set(state['pending_unknown_charges'][0]) == {'id', 'day', 'status', 'model',
                                                        'purpose', 'reserved_cny',
                                                        'settled_cny', 'created', 'reason_code'}


@pytest.mark.parametrize('route,read', [('llm_budget_get', lambda result: result['configured']),
                                        ('llm_usage', lambda result: result['budget']['configured'])])
async def test_budget_reads_do_not_block_the_event_loop(monkeypatch, route, read):
    """Prove the route offloads status(): a heartbeat must tick while SQLite is slow.

    A watchdog thread bounds the failure case so a regression fails the assertion
    instead of hanging the suite.
    """
    from marketpilot import app as app_module

    ticks = 0
    entered = threading.Event()
    release = threading.Event()
    ticks_when_status_returns = []

    class SlowLedger:
        def status(self):
            entered.set()
            try:
                assert release.wait(8)
            finally:
                ticks_when_status_returns.append(ticks)
            return {'configured': True, 'available': True, 'needs_review': False,
                    'pending_unknown_count': 0}

    fake = SimpleNamespace(budget=SlowLedger(), llm=SimpleNamespace(usage_record_errors=0),
                           store=SimpleNamespace(llm_usage=lambda: []))
    monkeypatch.setattr(app_module, 'service', fake)

    async def heartbeat():
        nonlocal ticks
        while not release.is_set():
            ticks += 1
            await asyncio.sleep(0.005)

    def watchdog():
        release.wait(8)
        release.set()

    timer = threading.Thread(target=watchdog, daemon=True)
    timer.start()
    beat = asyncio.create_task(heartbeat())
    task = asyncio.create_task(getattr(app_module, route)())
    try:
        assert await asyncio.wait_for(asyncio.to_thread(entered.wait, 3), 5), 'status was never called'
        for _ in range(400):
            if ticks >= 3:
                break
            await asyncio.sleep(0.005)
        assert ticks >= 3, 'a slow budget read blocked the event loop'
        assert not task.done()
        release.set()
        result = await asyncio.wait_for(task, 5)
        assert read(result) is True
        assert ticks_when_status_returns and ticks_when_status_returns[0] >= 3
    finally:
        release.set()
        beat.cancel()
        if not task.done():
            task.cancel()
        await asyncio.gather(beat, task, return_exceptions=True)
