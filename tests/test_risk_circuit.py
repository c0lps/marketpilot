"""研究风险熔断：空状态允许研究；深回撤 / 缺数 fail-closed；HALTED 仅 advisory。"""
from __future__ import annotations

import pytest

from marketpilot.analytics import risk_circuit


def test_risk_circuit_empty_allows_research():
    decision = risk_circuit.evaluate({}, as_of='2026-12-13')
    assert decision['recommendation'] == 'TRADING_ALLOWED'
    assert decision['data_quality'] == 'EMPTY_STATE'
    assert decision['enforces_orders'] is False
    assert decision['advisory'] is True


def test_risk_circuit_halts_on_deep_drawdown():
    runs = {
        'trend': {'validated': True, 'run_id': 'r1', 'metrics': {'sharpe': 1.2, 'max_drawdown': -0.4}},
        'momentum': {'validated': True, 'run_id': 'r2', 'metrics': {'sharpe': 0.8, 'max_drawdown': -0.1}},
    }
    decision = risk_circuit.evaluate(runs)
    assert decision['recommendation'] == 'HALTED'
    assert decision['metrics']['worst_drawdown'] == pytest.approx(0.4)
    assert any(r['rule'] == 'max_strategy_drawdown' for r in decision['rules_triggered'])
    assert decision['enforces_orders'] is False


def test_risk_circuit_partial_incomplete_metrics():
    decision = risk_circuit.evaluate({
        'trend': {'validated': True, 'metrics': {'sharpe': None, 'max_drawdown': None}},
    })
    assert decision['recommendation'] == 'HALTED'
    assert decision['data_quality'] == 'PARTIAL'
