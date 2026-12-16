"""Flash 四格式实验的只读分析器。

只读 ``plan.json`` / ``frozen-input.json`` / ``screen.json`` / ``confirm.json``，
在实验目录内写 ``analysis.json`` 与 ``report.md``。绝不读模型、账本、网络或生产
``data``；拒绝任何指向生产 data 的输出目录。不自动确认、不自动上线：机械最优
候选始终标记 ``pending_manual_review``，语义签核只属于 Codex 独立审查。

用法::

    .venv/bin/python scripts/flash_format_lab/analyze.py --out DIR
"""

import argparse
import json
import math
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(HERE))

import protocol as wire_protocol  # noqa: E402
import runner  # noqa: E402  (复用 schedule / digest / 生产 data 防线)

SCREEN_ROUNDS = 2
CONFIRM_ROUNDS = 3
GROUP_COUNT = 7
GATE_KEYS = ('protocol', 'coverage', 'social')
# 距最快 ≤ 该值视为并列，再按格式优先级破平。
TIE_EPSILON = 0.03
# 格式优先级：ids_only 优先于 arrays_only，其次 combined（ids_and_arrays）。
PREFERENCE = {'ids_only': 0, 'arrays_only': 1, 'ids_and_arrays': 2}
FASTER_RATIO = 1.00          # 候选/基线 比值 < 1 视为“更快”
MEDIAN_RATIO_CAP = 0.90      # 七组比值中位 ≤ 0.90
GROUP_RATIO_CAP = 1.10       # 任一组比值不得 > 1.10
FASTER_GROUPS_MIN = 5        # 至少 5/7 组更快

# 候选格式：baseline 只作参照，不参与排名。
CANDIDATES = ('ids_only', 'arrays_only', 'ids_and_arrays')
# 只有这些状态代表请求已发出，才可能计费；planned/skipped 未请求，不能假设已计费。
CALLED_STATUSES = ('completed', 'failed', 'eliminated', 'interrupted', 'started')
# 每候选资格 = baseline + 该候选 × 7 组 × 2 轮；screen 完整语义仍按四格式全量核对。
PAIRING_VARIANTS = ('baseline',) + CANDIDATES
# Flash 高峰保守估算价（CNY / 百万 tokens），非官方账单口径。
PEAK_PRICE_CNY_PER_MILLION = {
    'input_cache_hit': '0.04',
    'input_cache_miss': '2',
    'output': '8',
}
PRICE_SOURCE = 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'
PRICING_BASIS = 'deepseek-flash 高峰保守估算，非官方账单'


def _median(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    if n % 2:
        return float(s[n // 2])
    return float((s[n // 2] + s[n // 2 - 1]) / 2)


def _key(row):
    return (row.get('slot'), row.get('round'), row.get('group'), row.get('variant'))


def sample_rows(state):
    return [r for r in state.get('samples', []) if isinstance(r, dict)]


def _gates_pass(row):
    gates = row.get('gates')
    if not isinstance(gates, dict):
        return False
    return all(gates.get(k) is True for k in GATE_KEYS)


def _positive_metric(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _exact_int(value):
    """非负精确 int；bool 不算。"""
    return type(value) is int and value >= 0


def _row_usage(row):
    record = row.get('usage_record')
    if isinstance(record, dict) and isinstance(record.get('usage'), dict):
        return record['usage']
    usage = row.get('usage')
    return usage if isinstance(usage, dict) else None


def usage_cost(usage):
    """按 Flash 高峰保守价估算单行 usage 费用。

    返回 ``(Decimal 费用, None)``；无法可靠计价时返回 ``(None, 原因)``，绝不伪装 0。
    """
    if not isinstance(usage, dict):
        return None, 'missing_usage'
    prompt = usage.get('prompt_tokens')
    completion = usage.get('completion_tokens')
    if not _exact_int(prompt) or not _exact_int(completion):
        return None, 'bad_counts'
    total = usage.get('total_tokens')
    if total is not None and (not _exact_int(total) or total != prompt + completion):
        return None, 'total_mismatch'
    hit = usage.get('prompt_cache_hit_tokens')
    miss = usage.get('prompt_cache_miss_tokens')
    if hit is None and miss is None:
        # 两个缓存字段都缺 = 全部按 miss，不判 0 费用。
        hit, miss = 0, prompt
    elif hit is None or miss is None:
        return None, 'partial_cache'
    elif not _exact_int(hit) or not _exact_int(miss) or hit + miss != prompt:
        return None, 'cache_mismatch'
    prices = {k: Decimal(v) for k, v in PEAK_PRICE_CNY_PER_MILLION.items()}
    return (Decimal(hit) * prices['input_cache_hit']
            + Decimal(miss) * prices['input_cache_miss']
            + Decimal(completion) * prices['output']) / Decimal(1000000), None


def _reservation_amount(row):
    value = row.get('estimate_cny')
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return amount


def _usage_record(subtotal, unknown_count, priced_rows, not_called_rows):
    return {
        'known_subtotal_cny': str(subtotal),
        'is_total': False,  # 已知小计不是总费用；未知条数 > 0 时总额不可知。
        'unknown_count': unknown_count,
        'priced_rows': priced_rows,
        'not_called_rows': not_called_rows,
        'currency': 'CNY',
        'pricing_cny_per_million': dict(PEAK_PRICE_CNY_PER_MILLION),
        'basis': PRICING_BASIS,
        'source': PRICE_SOURCE,
    }


def _reservation_record(subtotal, unknown_count, priced_rows):
    return {
        'subtotal_cny': str(subtotal),
        'unknown_count': unknown_count,
        'priced_rows': priced_rows,
    }


def assess_phase(schedule, rows):
    """对单个阶段做完整性与机械门槛核查，并产出 (group, variant) 聚合。

    返回 dict：
      - ``expected``: 期望槽集合 (slot,round,group,variant)
      - ``missing`` / ``duplicated``: 缺槽 / 重复槽
      - ``failed`` / ``bad_gate`` / ``skipped``: 失败 / 门槛未过 / 跳过槽
      - ``complete``: 是否 2/3 轮完整且全门槛通过
      - ``variant_qualified``: 每格式是否在全部组完整合格
      - ``groups``: 每组聚合 {variant: {n, failed, skipped, latency, tokens, estimate}}
      - ``unqualified``: 不合格 (group, variant) 集合
      - ``usage_cost`` / ``reservation``: usage 估价与预留估价，均与未知条数分开
    """
    expected = {_key(s) for s in schedule}
    seen = set()
    duplicated = []
    extra = []
    unqualified = set()
    failed_slots = []
    bad_gate_slots = []
    skipped_slots = []
    by_group_variant = {}
    usage_known = Decimal(0)
    usage_rows = 0
    usage_unknown = 0
    reserved_known = Decimal(0)
    reserved_rows = 0
    reserved_unknown = 0
    usage_not_called = 0

    for row in rows:
        key = _key(row)
        if key in seen:
            duplicated.append(key)
            continue
        seen.add(key)
        status = row.get('status')
        # 重复行已在上方跳过：不重复计费、不进入资格。
        # 额外行（key 不在冻结 schedule 的期望槽）不是本阶段请求：同样不参与
        # usage / 预留计价，但仍会通过下方 ``key not in expected`` 淘汰对应候选。
        in_expected = key in expected
        if in_expected and status in CALLED_STATUSES:
            # 失败 / eliminated 等实际调用也要计价；无 usage 记未知，不记 0。
            cost, _ = usage_cost(_row_usage(row))
            if cost is None:
                usage_unknown += 1
            else:
                usage_known += cost
                usage_rows += 1
        elif in_expected:
            # planned / skipped 未发出请求：既不计费，也不计入“调用但未知”。
            usage_not_called += 1
        else:
            extra.append(key)
        if in_expected and status in CALLED_STATUSES:
            reserved = _reservation_amount(row)
            if reserved is None:
                reserved_unknown += 1
            else:
                reserved_known += reserved
                reserved_rows += 1
        g, v = key[2], key[3]
        bucket = by_group_variant.setdefault((g, v), {
            'n': 0, 'failed': 0, 'skipped': 0, 'latency': [], 'tokens': [], 'estimate': [],
        })
        if key not in expected or not all(_positive_metric(row.get(k)) for k in
                                         ('end_to_end_ms', 'output_tokens')):
            unqualified.add((g, v))
        bucket['n'] += 1
        if status == 'completed' and _gates_pass(row):
            if isinstance(row.get('end_to_end_ms'), (int, float)):
                bucket['latency'].append(float(row['end_to_end_ms']))
            if isinstance(row.get('output_tokens'), (int, float)):
                bucket['tokens'].append(float(row['output_tokens']))
            if isinstance(row.get('estimate_cny'), str):
                bucket['estimate'].append(row['estimate_cny'])
        elif status == 'failed':
            bucket['failed'] += 1
            failed_slots.append(key)
            unqualified.add((g, v))
        elif status == 'skipped':
            bucket['skipped'] += 1
            skipped_slots.append(key)
            unqualified.add((g, v))
        else:
            # planned / started / interrupted / eliminated 等都视为未完成。
            unqualified.add((g, v))
        if status == 'completed' and not _gates_pass(row):
            bad_gate_slots.append(key)
            unqualified.add((g, v))

    missing = sorted(expected - seen)
    duplicated = sorted(duplicated)

    # 每个 (group, variant) 必须存在且完整（2/3 轮全部 completed + 全门槛）。
    complete = True
    for g in {s['group'] for s in schedule}:
        for v in {s['variant'] for s in schedule}:
            if (g, v) not in by_group_variant:
                complete = False
            elif (g, v) in unqualified:
                complete = False

    groups = {}
    for (g, v), bucket in by_group_variant.items():
        groups.setdefault(g, {})[v] = {
            'n': bucket['n'],
            'failed': bucket['failed'],
            'skipped': bucket['skipped'],
            'latency_median': _median(bucket['latency']),
            'latency_min': min(bucket['latency']) if bucket['latency'] else None,
            'latency_max': max(bucket['latency']) if bucket['latency'] else None,
            'output_tokens_median': _median(bucket['tokens']),
            'estimate_cny_total': bucket['estimate'],
            'qualified': (g, v) not in unqualified and
                         not any(k[2:4] == (g, v) for k in missing + duplicated),
        }

    return {
        'expected': sorted(expected),
        'missing': missing,
        'duplicated': duplicated,
        'extra': sorted(extra),
        'failed': sorted(failed_slots),
        'bad_gate': sorted(bad_gate_slots),
        'skipped': sorted(skipped_slots),
        'complete': complete and not missing and not duplicated and seen == expected,
        'groups': groups,
        'unqualified': sorted(unqualified),
        'usage': _usage_record(usage_known, usage_unknown, usage_rows, usage_not_called),
        'reservation': _reservation_record(reserved_known, reserved_unknown, reserved_rows),
    }


def pairing_assessment(schedule, rows, candidate):
    """baseline + 单个候选的 7 组 × 2 格式 × 2 轮配对子集评估。

    无关候选的行不参与本候选资格；额外/重复/gate/数值问题只淘汰本候选。
    """
    allowed = ('baseline', candidate)
    sub_schedule = [s for s in schedule if s.get('variant') in allowed]
    sub_rows = [r for r in rows if r.get('variant') in allowed]
    return assess_phase(sub_schedule, sub_rows)


def baseline_assessment(schedule, rows):
    return assess_phase(
        [s for s in schedule if s.get('variant') == 'baseline'],
        [r for r in rows if r.get('variant') == 'baseline'],
    )


def screen_ranking(groups, allowed=None):
    """按七组 候选/基线 耗时中位比值之中位数排序，返回 (排名, 各候选分数)。"""
    variants = [v for v in wire_protocol.VARIANTS
                if v != 'baseline' and (allowed is None or v in allowed)]
    group_names = list(groups)
    scores = {}
    details = {}
    for v in variants:
        ratios = []
        for gname in group_names:
            base = groups.get(gname, {}).get('baseline', {}).get('latency_median')
            cand = groups.get(gname, {}).get(v, {}).get('latency_median')
            if base is None or cand is None or base <= 0:
                ratios.append(None)
            else:
                ratios.append(cand / base)
        scores[v] = _median(ratios)
        details[v] = ratios
    return scores, details


def mechanical_candidate(groups, allowed=None):
    scores, details = screen_ranking(groups, allowed)
    variants = [v for v in scores if scores[v] is not None]
    if not variants:
        return None, scores, details, None
    fastest = min(scores[v] for v in variants)
    within = [v for v in variants if scores[v] <= fastest + TIE_EPSILON]
    winner = min(within, key=lambda v: (PREFERENCE.get(v, 99), scores[v]))
    return winner, scores, details, fastest


def confirm_decision(groups, candidate, screen_candidate, screen_pairing_ok):
    """第二阶段资格：全部机械门槛 + 更快组数 + 比值中位 + 组上限 + tokens 中位。"""
    if not screen_pairing_ok:
        return {'decision': 'keep_baseline', 'reason': 'screen_pairing_ineligible'}
    if candidate is None or candidate == 'baseline' or candidate not in wire_protocol.VARIANTS:
        return {'decision': 'keep_baseline', 'reason': 'invalid_candidate'}
    if candidate != screen_candidate:
        return {'decision': 'keep_baseline', 'reason': 'candidate_mismatch_screen'}

    group_names = list(groups)
    ratios = {}
    token_ratios = {}
    faster = 0
    for gname in group_names:
        base = groups.get(gname, {}).get('baseline', {}).get('latency_median')
        cand = groups.get(gname, {}).get(candidate, {}).get('latency_median')
        if not _positive_metric(base) or not _positive_metric(cand):
            return {'decision': 'keep_baseline', 'reason': 'missing_latency'}
        ratio = cand / base
        ratios[gname] = ratio
        if ratio < FASTER_RATIO:
            faster += 1
        base_tok = groups.get(gname, {}).get('baseline', {}).get('output_tokens_median')
        cand_tok = groups.get(gname, {}).get(candidate, {}).get('output_tokens_median')
        if not _positive_metric(base_tok) or not _positive_metric(cand_tok):
            return {'decision': 'keep_baseline', 'reason': 'missing_tokens'}
        token_ratios[gname] = cand_tok / base_tok

    median_ratio = _median(list(ratios.values()))
    median_token_ratio = _median(list(token_ratios.values())) if token_ratios else None
    worst_ratio = max(ratios.values())

    if faster < FASTER_GROUPS_MIN:
        return {'decision': 'keep_baseline', 'reason': 'fewer_than_five_faster',
                'faster_groups': faster, 'median_ratio': median_ratio}
    if median_ratio > MEDIAN_RATIO_CAP:
        return {'decision': 'keep_baseline', 'reason': 'median_ratio_over_cap',
                'faster_groups': faster, 'median_ratio': median_ratio}
    if worst_ratio > GROUP_RATIO_CAP:
        return {'decision': 'keep_baseline', 'reason': 'group_ratio_over_cap',
                'faster_groups': faster, 'median_ratio': median_ratio,
                'worst_ratio': worst_ratio}
    if median_token_ratio is not None and median_token_ratio > MEDIAN_RATIO_CAP:
        return {'decision': 'keep_baseline', 'reason': 'token_ratio_over_cap',
                'faster_groups': faster, 'median_ratio': median_ratio,
                'token_median_ratio': median_token_ratio}

    return {
        'decision': 'pending_manual_review',
        'reason': 'mechanical_confirm_pass',
        'faster_groups': faster,
        'median_ratio': median_ratio,
        'worst_ratio': worst_ratio,
        'token_median_ratio': median_token_ratio,
        'ratios': ratios,
    }


def analyze(out_dir):
    out = Path(out_dir)
    runner.guard_write_path(out, 'out')
    plan = runner.read_json(out / 'plan.json')
    frozen = runner.read_json(out / 'frozen-input.json')
    if plan.get('schema') != 'flash-format-lab-plan:v1':
        raise runner.LabError('plan schema mismatch')
    if runner.digest(frozen) != plan.get('frozen_sha256'):
        raise runner.LabError('frozen input hash mismatch')
    groups = frozen['groups']
    if len(groups) != GROUP_COUNT:
        raise runner.LabError('frozen groups must be exactly seven')

    screen_state = None
    if (out / 'screen.json').exists():
        screen_state = runner.read_json(out / 'screen.json')
    confirm_state = None
    if (out / 'confirm.json').exists():
        confirm_state = runner.read_json(out / 'confirm.json')

    manual_review = {g['name']: bool(g.get('manual_review')) for g in groups}

    result = {
        'out': str(out.resolve()),
        'schema': 'flash-format-lab-analysis:v1',
        'executed': screen_state is not None,
        'screen': None,
        'confirm': None,
        'mechanical_candidate': None,
        'manual_review': None,
        'decision': 'not_executed',
    }

    if screen_state is None:
        return result

    screen_schedule = runner.build_screen_schedule(groups)
    screen_rows = sample_rows(screen_state)
    screen = assess_phase(screen_schedule, screen_rows)
    screen_finished = screen_state.get('status') == 'finished'
    # screen.complete 保留“四格式全量完整”的严格语义，只用于展示。
    screen['complete'] = screen['complete'] and screen_finished

    # baseline 失败/缺槽 ⇒ 全部候选拒绝；其它候选缺槽只淘汰它自己。
    baseline = baseline_assessment(screen_schedule, screen_rows)
    baseline_ok = screen_finished and baseline['complete']
    pairing_complete = {}
    candidate_eligible = {}
    for v in CANDIDATES:
        pair = pairing_assessment(screen_schedule, screen_rows, v)
        pairing_complete[v] = bool(screen_finished and pair['complete'])
        candidate_eligible[v] = bool(baseline_ok and pairing_complete[v])
    eligible = [v for v in CANDIDATES if candidate_eligible[v]]

    scores, details = screen_ranking(screen['groups'])
    candidate, _, _, fastest = mechanical_candidate(screen['groups'], set(eligible))
    screen_report = {
        'status': screen_state.get('status'),
        'stop_reason': screen_state.get('stop_reason'),
        'complete': screen['complete'],
        'baseline_complete': baseline_ok,
        'pairing_complete': pairing_complete,
        'candidate_eligible': candidate_eligible,
        'eligible_candidates': eligible,
        'missing': screen['missing'],
        'duplicated': screen['duplicated'],
        'extra': screen['extra'],
        'failed': screen['failed'],
        'bad_gate': screen['bad_gate'],
        'skipped': screen['skipped'],
        'groups': screen['groups'],
        'usage': screen['usage'],
        'reservation': screen['reservation'],
        'manual_review_groups': manual_review,
        'candidate_scores': scores,
        'candidate_ratios': details,
        'mechanical_candidate': candidate,
        'fastest_score': fastest,
    }
    result['screen'] = screen_report
    result['mechanical_candidate'] = screen_report['mechanical_candidate']

    if not baseline_ok or not eligible or candidate is None:
        result['decision'] = 'screen_incomplete'
        result['manual_review'] = None
        return result

    result['manual_review'] = 'pending_manual_review'
    result['decision'] = 'pending_manual_review'

    if confirm_state is not None:
        confirm_candidate = confirm_state.get('candidate')
        # 非法候选必须在 build_confirm_schedule 之前保守拒绝，不能崩溃。
        if confirm_candidate not in CANDIDATES:
            decision = {'decision': 'keep_baseline', 'reason': 'invalid_candidate'}
            result['confirm'] = {
                'status': confirm_state.get('status'),
                'stop_reason': confirm_state.get('stop_reason'),
                'candidate': confirm_candidate,
                'complete': False,
                'invalid_candidate': True,
                'missing': [], 'duplicated': [], 'extra': [], 'failed': [], 'bad_gate': [], 'skipped': [],
                'groups': {},
                'usage': None,
                'reservation': None,
                'decision': decision,
            }
            result['decision'] = 'keep_baseline'
            return result
        confirm_schedule = runner.build_confirm_schedule(groups, confirm_candidate)
        confirm = assess_phase(confirm_schedule, sample_rows(confirm_state))
        confirm['complete'] = confirm['complete'] and confirm_state.get('status') == 'finished'
        pairing_ok = bool(candidate_eligible.get(confirm_candidate))
        if confirm['complete']:
            decision = confirm_decision(
                confirm['groups'], confirm_candidate,
                screen_report['mechanical_candidate'], pairing_ok,
            )
        else:
            decision = {'decision': 'keep_baseline', 'reason': 'confirm_incomplete'}
        confirm_report = {
            'status': confirm_state.get('status'),
            'stop_reason': confirm_state.get('stop_reason'),
            'candidate': confirm_candidate,
            'complete': confirm['complete'],
            'missing': confirm['missing'],
            'duplicated': confirm['duplicated'],
            'extra': confirm['extra'],
            'failed': confirm['failed'],
            'bad_gate': confirm['bad_gate'],
            'skipped': confirm['skipped'],
            'groups': confirm['groups'],
            'usage': confirm['usage'],
            'reservation': confirm['reservation'],
            'decision': decision,
        }
        result['confirm'] = confirm_report
        if not confirm['complete'] or decision['decision'] != 'pending_manual_review':
            result['decision'] = 'keep_baseline'

    return result


# ---------------------------------------------------------------- report
def _fmt(v, nd=2):
    if v is None:
        return '-'
    if isinstance(v, float):
        return f'{v:.{nd}f}'
    return str(v)


def _ratio(v):
    return '%.3f' % v if isinstance(v, (int, float)) else '-'


def render_report(result):
    lines = ['# Flash 四格式实验结果', '']
    lines.append(f"- 目录：`{result['out']}`")
    lines.append(f"- 已执行：{'是' if result['executed'] else '否（无 screen 阶段，尚未执行）'}")
    if not result['executed']:
        lines.append('')
        lines.append('**状态：未执行** —— 没有 screen 阶段产物，不产生任何候选或上线判断。')
        return '\n'.join(lines) + '\n'

    lines.append(f"- 机械候选：`{result['mechanical_candidate'] or '无（screen 不完整）'}`")
    lines.append(f"- 人工复核：`{result['manual_review'] or '-'}`（机械候选一律待人工签核，不自动确认）")
    lines.append(f"- 最终判定：`{result['decision']}`")
    lines.append('')

    screen = result['screen']
    lines.append('## screen 阶段')
    lines.append('')
    lines.append(f"- 状态：`{screen['status']}` / 停止原因：`{screen['stop_reason']}`")
    lines.append(f"- 机械完整：{'是' if screen['complete'] else '否'}"
                 f"（缺槽 {len(screen['missing'])}，重复 {len(screen['duplicated'])}，"
                 f"失败 {len(screen['failed'])}，门槛未过 {len(screen['bad_gate'])}，跳过 {len(screen['skipped'])}）")
    lines.append(f"- 四格式全量完整（展示口径）：{'是' if screen['complete'] else '否'}"
                 f"；baseline 合格：{'是' if screen['baseline_complete'] else '否'}")
    usage = screen['usage']
    reservation = screen['reservation']
    lines.append(f"- usage 高峰估价：已知小计 ¥{_dec(usage['known_subtotal_cny']):.6f}"
                 f"（{usage['priced_rows']} 条已计价，**不是总费用**）")
    lines.append(f"- usage 未知：调用但无法计价 {usage['unknown_count']} 条（未知不等于 0）；"
                 f"未请求 {usage['not_called_rows']} 条（planned/skipped，不计费）")
    lines.append(f"- 预留估价：小计 ¥{_dec(reservation['subtotal_cny']):.6f}"
                 f"（{reservation['priced_rows']} 条）；未知 {reservation['unknown_count']} 条")
    if screen['missing']:
        lines.append(f"- 缺槽：`{screen['missing']}`")
    if screen['duplicated']:
        lines.append(f"- 重复槽：`{screen['duplicated']}`")
    if screen.get('extra'):
        lines.append(f"- 额外槽（不在期望 schedule，不计费只淘汰对应候选）：`{screen['extra']}`")
    if screen['failed']:
        lines.append(f"- 失败槽：`{screen['failed']}`")
    if screen['bad_gate']:
        lines.append(f"- 门槛未过槽：`{screen['bad_gate']}`")
    lines.append('')

    # 候选资格（独立于无关候选）
    lines.append('### 候选资格（baseline + 该候选 7 组 × 2 格式 × 2 轮配对）')
    lines.append('')
    lines.append('| 候选 | 配对完整 | 资格 | 比值中位 |')
    lines.append('| --- | --- | --- | --- |')
    for v in CANDIDATES:
        lines.append(f"| `{v}` | {'是' if screen['pairing_complete'].get(v) else '否'} | "
                     f"{'合格' if screen['candidate_eligible'].get(v) else '淘汰'} | "
                     f"{_ratio(screen['candidate_scores'].get(v))} |")
    lines.append('')
    lines.append(f"- 合格候选：`{screen['eligible_candidates']}`；机械候选：`{screen['mechanical_candidate'] or '无'}`")
    lines.append('')

    # 候选分数表
    lines.append('### 候选耗时比值中位（七组 候选/基线）')
    lines.append('')
    lines.append('| 候选 | 比值中位 |')
    lines.append('| --- | --- |')
    for v in wire_protocol.VARIANTS:
        if v == 'baseline':
            continue
        lines.append(f"| `{v}` | {_ratio(screen['candidate_scores'].get(v))} |")
    lines.append('')

    lines.append('### 每组 / 每格式明细')
    lines.append('')
    lines.append('| 组 | 格式 | n | failed | skipped | 耗时中位 | 耗时范围 | tokens 中位 | 估价(¥) | 机械门槛 | 人工待核对 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for gname in sorted(screen['groups']):
        for v in wire_protocol.VARIANTS:
            cell = screen['groups'][gname].get(v, {})
            est = cell.get('estimate_cny_total') or []
            est_sum = sum((_dec(e) for e in est), _dec(0)) if est else None
            gates_ok = cell.get('qualified') is True
            lat = cell.get('latency_median')
            lat_min = cell.get('latency_min')
            lat_max = cell.get('latency_max')
            lat_range = f'{_fmt(lat_min, 1)}–{_fmt(lat_max, 1)}' if lat_min is not None else '-'
            manual = '是' if screen['manual_review_groups'].get(gname) else '否'
            lines.append(
                f"| {gname} | `{v}` | {cell.get('n', 0)} | {cell.get('failed', 0)} | "
                f"{cell.get('skipped', 0)} | {_fmt(lat)} | {lat_range} | "
                f"{_fmt(cell.get('output_tokens_median'))} | {_fmt(est_sum, 4)} | "
                f"{'过' if gates_ok else '不过'} | {manual} |"
            )
    lines.append('')
    lines.append('> 估价口径：usage 按 Flash 高峰保守价（命中 0.04 / 未命中 2 / 输出 8 元每百万 tokens）'
                 '估算，`已知小计` 不是总费用，未知条数不能按 0 处理；表内“估价(¥)”仅为本地预留 '
                 '`estimate_cny` 之和，非账单。planned/skipped 未请求不计 usage，重复/额外行不重复计费。'
                 'tokens 中位为“非账单口径”的原始用量；机械门槛只核对协议/覆盖/社会保守性，不含人工签核。')

    if result['confirm'] is not None:
        c = result['confirm']
        lines.append('')
        lines.append('## confirm 阶段')
        lines.append('')
        lines.append(f"- 显式候选：`{c['candidate']}` / 状态：`{c['status']}` / 停止原因：`{c['stop_reason']}`")
        lines.append(f"- 机械完整：{'是' if c['complete'] else '否'}"
                     f"（缺槽 {len(c['missing'])}，重复 {len(c['duplicated'])}，失败 {len(c['failed'])}，跳过 {len(c['skipped'])}）")
        if c.get('extra'):
            lines.append(f"- 额外槽（不计费只淘汰候选）：`{c['extra']}`")
        if c.get('usage'):
            cu = c['usage']
            cr = c['reservation']
            lines.append(f"- usage 高峰估价：已知小计 ¥{_dec(cu['known_subtotal_cny']):.6f}"
                         f"（{cu['priced_rows']} 条已计价，**不是总费用**）；"
                         f"调用但无法计价 {cu['unknown_count']} 条；未请求 {cu['not_called_rows']} 条")
            lines.append(f"- 预留估价：小计 ¥{_dec(cr['subtotal_cny']):.6f}"
                         f"（{cr['priced_rows']} 条）；未知 {cr['unknown_count']} 条")
        d = c['decision']
        lines.append(f"- 判定：`{d.get('decision')}` / 原因：`{d.get('reason')}`")
        lines.append(f"- 更快组数：{d.get('faster_groups', '-')} / 7；比值中位：{_ratio(d.get('median_ratio'))}；"
                     f"最差组比值：{_ratio(d.get('worst_ratio'))}；tokens 比值中位：{_ratio(d.get('token_median_ratio'))}")
        lines.append('')
    else:
        lines.append('')
        lines.append('## confirm 阶段')
        lines.append('')
        lines.append('**未执行** —— 机械候选仍待 Codex 独立签核后，才可显式发起 confirm。')

    lines.append('')
    lines.append('> 本报告不修改原始数据、不臆造批准；`pending_manual_review` 表示结构门槛之外仍需人工核对，'
                 '本分析器不自行 confirm 或上线。')
    return '\n'.join(lines) + '\n'


def _dec(value):
    from decimal import Decimal
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(0)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Flash four-format lab read-only analyzer')
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    result = analyze(args.out)
    out = Path(args.out)
    runner.write_json(out / 'analysis.json', result)
    report = render_report(result)
    (out / 'report.md').write_text(report)
    summary = {
        'executed': result['executed'],
        'mechanical_candidate': result['mechanical_candidate'],
        'decision': result['decision'],
        'manual_review': result['manual_review'],
        'screen_complete': result['screen']['complete'] if result['screen'] else None,
    }
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


if __name__ == '__main__':
    main()
