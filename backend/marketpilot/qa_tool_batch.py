"""Bounded parallel execution of one QA round's independent tool calls.

Planning is completed before any read starts: duplicate ``(name, ticker)`` keys
share one read, the existing 12-evidence cap reserves a slot per first key, and
unknown tools stay denied. Reads run under a per-batch semaphore of three. The
original gather handle stays shielded, a normal failure cancels the remaining
batch reads, and ``complete_cleanup`` drains every task before the original
exception is re-raised.
"""
import asyncio
import copy
import json

from .accepted_work import complete_cleanup
from .models import ticker

EVIDENCE_LIMIT = 12
MAX_PARALLEL = 3
DENIED = {'status': 'forbidden_or_budget_exhausted'}


def _reply(name, result):
    """Existing per-key reply projection, truncation included."""
    compact = copy.deepcopy(result)
    if name == 'get_price_history' and isinstance(compact.get('data'), dict):
        compact['data']['bars'] = compact['data'].get('bars', [])[-30:]
        compact['data']['indicators'] = compact['data'].get('indicators', {}).get('latest', {})
    raw = json.dumps(compact, ensure_ascii=False)
    if len(raw) > 22000:
        raw = json.dumps({'status': 'truncated', 'source': result.get('source'),
                          'data': str(result.get('data'))[:18000]})
    return raw


async def read_qa_tool_batch(calls, dispatch, symbol, evidence):
    """Read this assistant round's unique tools and reply to every tool_call_id."""
    planned = []  # (call, name, key) in original call order
    entries = []  # unique first keys in first-appearance order
    positions = {}
    for call in calls:
        function = call['function']
        name = function['name']
        args = json.loads(function['arguments'])
        key = (name, ticker(args.get('ticker', symbol)))
        planned.append((call, name, key))
        if key in positions:
            continue
        index = len(entries)
        positions[key] = index
        entries.append({'name': name, 'target': key[1],
                        'read': name in dispatch and len(evidence) + index < EVIDENCE_LIMIT})

    # Only after the whole batch is planned may a real read be scheduled.
    semaphore = asyncio.Semaphore(MAX_PARALLEL)

    async def invoke(entry):
        async with semaphore:
            return await dispatch[entry['name']](entry['target'])

    tasks = [asyncio.ensure_future(invoke(entry)) if entry['read'] else None for entry in entries]
    group = asyncio.gather(*[task for task in tasks if task is not None])
    failure = None
    interrupted = None
    try:
        try:
            await asyncio.shield(group)
        except asyncio.CancelledError as exc:
            interrupted = exc
        except Exception as exc:  # normal read failure: stop waiting on siblings
            failure = exc
    finally:
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
        await complete_cleanup(asyncio.gather(*[task for task in tasks if task is not None],
                                              group, return_exceptions=True))

    if interrupted is not None:
        raise interrupted

    results = {}
    for entry, task in zip(entries, tasks):
        key = (entry['name'], entry['target'])
        if task is None:
            result = dict(DENIED)
        elif task.cancelled() or task.exception() is not None:
            continue  # never present a cancelled or failed read as evidence
        else:
            result = task.result()
        results[key] = result
        evidence.append({'tool': entry['name'], 'result': result})

    if failure is not None:
        raise failure

    raw_by_key = {key: _reply(key[0], result) for key, result in results.items()}
    replies = []
    for call, name, key in planned:
        replies.append({'role': 'tool', 'tool_call_id': call['id'],
                        'content': raw_by_key[key]})
    return replies
