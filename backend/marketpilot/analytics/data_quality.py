"""研究输出数据质量 advisory 校验。

参考 tradermonty/claude-trading-skills 的 data-quality-checker：量纲、单位、日期、
来源时点一致性。全部为警告级，不阻断研究任务，不补造数值。
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

PRICE_SCALE_HINTS = (
    (re.compile(r'\b(ES=F|NQ=F|YM=F|RTY=F)\b', re.I), 'futures_point'),
    (re.compile(r'\b(SPY|QQQ|IWM|DIA)\b'), 'etf_price'),
    (re.compile(r'\b\^VIX\b|\bVIX\b'), 'index_points'),
)
UNIT_PATTERNS = (
    (re.compile(r'\b(\d+(?:\.\d+)?)\s*%'), 'percent'),
    (re.compile(r'\b(\d+(?:\.\d+)?)\s*bp\b', re.I), 'basis_points'),
    (re.compile(r'\$\s*(\d+(?:\.\d+)?)'), 'usd'),
)


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _parse_iso(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed


def check_payload(payload: dict[str, Any], *, as_of: str | None = None) -> dict:
    """对研究报告 / 聚合 payload 做 advisory 质量检查。"""
    findings: list[dict] = []
    text_blobs: list[str] = []

    def walk(node, path='$'):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f'{path}.{key}')
        elif isinstance(node, list):
            for i, value in enumerate(node[:50]):
                walk(value, f'{path}[{i}]')
        elif isinstance(node, str):
            text_blobs.append(node)

    if not isinstance(payload, dict):
        return {
            'ok': False,
            'finding_count': 1,
            'findings': [{'code': 'invalid_payload', 'severity': 'error',
                         'message': '输入不是对象，无法做质量检查', 'path': '$'}],
            'advisory': True,
        }

    walk(payload)

    # 来源时点 vs 检索时点
    source_ts = _parse_iso(payload.get('timestamp') or (payload.get('data') or {}).get('timestamp')
                           if isinstance(payload.get('data'), dict) else payload.get('timestamp'))
    retrieved = _parse_iso(payload.get('retrieved_at'))
    if source_ts and retrieved and retrieved < source_ts:
        findings.append({
            'code': 'retrieved_before_source',
            'severity': 'warning',
            'message': '检索时间早于来源时间，可能是字段错位',
            'path': '$.retrieved_at',
        })

    # stale 却带可交易价位
    status = payload.get('status')
    data = payload.get('data') if isinstance(payload.get('data'), dict) else payload
    if status == 'stale' and isinstance(data, dict):
        if data.get('action') in ('BUY', 'SELL') or (_finite(data.get('size_pct')) and data.get('size_pct') > 0):
            findings.append({
                'code': 'stale_actionable_fields',
                'severity': 'warning',
                'message': '状态为 stale 但仍含可交易动作或仓位，需人工复核',
                'path': '$.data',
            })

    # 价格量纲：同一文本同时出现期货点位与 ETF 价格暗示
    joined = '\n'.join(text_blobs)
    scales = {name for pattern, name in PRICE_SCALE_HINTS if pattern.search(joined)}
    if 'futures_point' in scales and 'etf_price' in scales:
        findings.append({
            'code': 'mixed_price_scale',
            'severity': 'warning',
            'message': '同一材料同时出现期货点位与 ETF 价格符号，注意量纲不可直接比较',
            'path': '$.text',
        })

    # 单位混用：同一数值上下文既有 % 又有 bp 且疑似未换算
    units = {name for pattern, name in UNIT_PATTERNS if pattern.search(joined)}
    if 'percent' in units and 'basis_points' in units:
        findings.append({
            'code': 'mixed_percent_bp',
            'severity': 'info',
            'message': '同时出现百分比与基点，确认是否已换算（1%=100bp）',
            'path': '$.text',
        })

    # 日期星期一致性：YYYY-MM-DD 与中文/英文星期
    weekday_cn = {'一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6, '天': 6}
    for match in re.finditer(r'(\d{4}-\d{2}-\d{2}).{0,12}(?:周|星期)([一二三四五六日天])', joined):
        dt = _parse_iso(match.group(1))
        if dt and dt.weekday() != weekday_cn[match.group(2)]:
            findings.append({
                'code': 'weekday_mismatch',
                'severity': 'warning',
                'message': f'{match.group(1)} 与星期{match.group(2)}不一致',
                'path': '$.text',
            })

    # 分配合计
    for key in ('weights', 'allocation', 'allocations'):
        block = data.get(key) if isinstance(data, dict) else None
        if isinstance(block, dict):
            values = [v for v in block.values() if _finite(v)]
            if values:
                total = sum(values)
                if abs(total - 1.0) > 0.02 and abs(total - 100.0) > 2.0:
                    findings.append({
                        'code': 'allocation_total',
                        'severity': 'warning',
                        'message': f'{key} 合计为 {total}，既不是约 1 也不是约 100',
                        'path': f'$.{key}',
                    })

    as_of_dt = _parse_iso(as_of) if as_of else None
    if as_of_dt and source_ts and source_ts.date() > as_of_dt.date():
        findings.append({
            'code': 'source_after_as_of',
            'severity': 'info',
            'message': '来源日期晚于给定 as_of，可能用了未来或错配样本',
            'path': '$.timestamp',
        })

    return {
        'ok': not any(f['severity'] == 'error' for f in findings),
        'finding_count': len(findings),
        'findings': findings,
        'advisory': True,
        'note': '仅提示人工复核，不阻断研究任务，不修改原数据。',
    }
