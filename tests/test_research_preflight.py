"""批次2 fixture：标的身份与只读研究准备接口。

覆盖：显式板块 ETF 不误当公司、TSLL 底层关联保留、未知标的仍 unknown、
比较问题不误报、市场身份不混同、零值/缺失语义（费用与组合数值不得伪造），
以及 GET 研究准备接口不构造 Service、不联网、不调模型、不启任务。
全部为合成 fixture 与本地只读调用，不访问真实供应商、不启动付费研究。
"""

import json
import socket

import httpx
import pytest

from marketpilot import research_preflight as module
from marketpilot.adapters.market import SECTORS
from marketpilot.instruments import profile, validate_question


def test_sector_etfs_are_explicit_etfs_not_companies():
    """已有 SECTORS 清单里的板块 ETF 身份为 etf，不套用公司财务模板。"""
    assert SECTORS, "SECTORS 清单为空，测试前提不成立"
    for symbol, sector in SECTORS.items():
        row = profile(symbol)
        assert row["asset_type"] == "etf", symbol
        assert row["identity_state"] == "confirmed", symbol
        assert row["sector"] == sector, symbol
        assert row["company_financials_owner"] is None, symbol
        assert row["research_applicability"]["company_financials"] == "not_applicable", symbol
        assert row["research_applicability"]["sector_exposure"] == "applicable", symbol
        assert row["underlying"] is None, symbol
        assert "板块 ETF" in row["note"], symbol


def test_unknown_symbols_stay_unknown_and_never_guessed():
    """未知标的保持 unknown；币种/交易所不因代码后缀被猜出，保持 null。"""
    for symbol in ("ZZZZ", "QQZZ", "BRK.B", "ABCDEF"):
        row = profile(symbol)
        assert row["asset_type"] == "unknown", symbol
        assert row["identity_state"] == "unconfirmed", symbol
        assert row["currency"] is None and row["exchange"] is None, symbol
        assert row["company_financials_owner"] is None, symbol
        assert set(row["research_applicability"].values()) == {"unknown"}, symbol
        assert row["unconfirmed_fields"] == ["currency", "exchange"]


def test_confidence_is_two_state_and_never_a_market_claim():
    """confirmed/unconfirmed 只表示清单命中情况，不等于市场或交易所身份。"""
    assert profile("NVDA")["identity_state"] == "confirmed"
    assert profile("ZZZZ")["identity_state"] == "unconfirmed"
    for symbol in ("XLK", "NVDA", "TSLL", "ZZZZ"):
        row = profile(symbol)
        assert row["currency"] is None and row["exchange"] is None
    # 市场/交易所字段在任何身份下都不从后缀推断。
    assert profile("BRK.B")["sector"] is None


def test_tsll_underlying_association_is_preserved():
    """保留原有 TSLL→TSLA 关联与 validate_question 兼容行为。"""
    row = profile("TSLL")
    assert row["asset_type"] == "etf"
    assert row["underlying"] == "TSLA"
    assert row["related_symbols"] == ["TSLL", "TSLA"]
    assert row["company_financials_owner"] == "TSLA"
    assert row["research_applicability"]["underlying_company_financials"] == "applicable"
    assert row["research_applicability"]["company_financials"] == "not_applicable"
    assert validate_question("TSLL", "分析 Tesla 对底层标的的影响")["underlying"] == "TSLA"


def test_validate_question_allows_comparisons_but_blocks_unanchored_mismatch():
    assert validate_question("NVDA", "比较 NVDA 与 XLK 的板块暴露")["ticker"] == "NVDA"
    assert validate_question("ZZZZ", "核对 ZZZZ 的资产类型")["asset_type"] == "unknown"
    with pytest.raises(ValueError):
        validate_question("NVDA", "分析 XLK 板块表现")


def test_preflight_separates_identity_evidence_and_phases():
    payload = module.preflight("XLK", "financial")
    assert payload["symbol"] == "XLK"
    assert payload["read_only"] is True
    assert payload["external_requests"] is False and payload["llm_calls"] is False
    assert payload["task_started"] is False
    assert payload["identity"]["asset_type"] == "etf"
    assert payload["identity"]["company_financials_owner"] is None
    assert payload["evidence_required"], "必须给出需要的证据"
    assert payload["gaps"], "已知缺口不能为空"
    stages = [stage["stage"] for stage in payload["plan"]]
    assert stages == [1, 2, 3, 4]
    assert payload["plan"][1]["status"] == "blocked_pending_evidence"
    assert any("基金" in task for task in payload["plan"][2]["tasks"])
    assert not any("公司财务模板（适用" in task for task in payload["plan"][2]["tasks"])
    assert set(payload["separation"]) == {"raw_facts", "model_interpretation", "trade_conclusion"}


def test_preflight_unknown_symbol_needs_confirmation_first():
    payload = module.preflight("ZZZZ", "general")
    assert payload["plan"][0]["status"] == "needs_confirmation"
    assert payload["plan"][2]["status"] == "needs_confirmation"
    assert any("资产类型未确认" in gap for gap in payload["identity_gaps"])
    assert payload["identity"]["research_applicability"]["company_financials"] == "unknown"


def test_preflight_marks_etf_fund_and_underlying_financials_separately():
    tsll = module.preflight("TSLL", "financial")
    labels = {row["id"]: row for row in tsll["evidence_required"]}
    assert labels["underlying_financials"]["applies_to"] == "TSLA"
    assert labels["fund_issuer"]["applies_to"] == "TSLL"
    assert labels["fund_issuer"]["state"] == "gap"
    assert not any(row["id"] == "fundamentals" and row["applies_to"] == "TSLL"
                   for row in tsll["evidence_required"])
    broad = module.preflight("SPY", "financial")
    ids = {row["id"] for row in broad["evidence_required"]}
    assert "fund_issuer" in ids and "underlying_financials" not in ids
    assert "fundamentals" not in ids


def test_cost_and_portfolio_values_are_unknown_not_zero():
    """费用与组合计算未配置/缺输入时为 null/unknown，不写 0、不伪造数值。"""
    payload = module.preflight("XLK", "general", ["XLK", "NVDA"])
    cost = payload["cost"]
    assert cost["amount"] is None and cost["budget_limit"] is None and cost["currency"] is None
    assert cost["status"] == "unknown"
    checklist = payload["portfolio_checklist"]
    assert checklist["status"] == "prepared_checklist_only"
    assert checklist["computed_values"] is None
    assert checklist["symbols"] == ["XLK", "NVDA"]
    blocked = {row["blocks"] for row in checklist["requirements"]}
    assert "持仓曝露与权重贡献" in blocked
    assert "组合收益与相关系数" in blocked
    encoded = json.dumps(payload, ensure_ascii=False)
    assert "DCF" not in encoded or "不输出 DCF" in encoded
    assert "sharpe" not in encoded.lower() and "annual_return" not in encoded


async def test_preflight_get_has_no_service_no_network_no_model(monkeypatch):
    """GET 研究准备接口：不构造 Service、不联网、不调模型、不启动任务。"""
    def blocked(*args, **kwargs):
        raise AssertionError("research-preflight must not open network sockets")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)

    import marketpilot.app as app_module
    real_service = app_module.Service
    calls = {"service": 0}

    class NoService(real_service):
        def __init__(self, *a, **k):
            calls["service"] += 1
            raise AssertionError("research-preflight must not construct Service")

    monkeypatch.setattr(app_module, "Service", NoService)
    before = app_module.service
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/research-preflight/XLK?research_profile=financial")
        assert response.status_code == 200
        body = response.json()
        assert body["llm_calls"] is False and body["task_started"] is False
        assert body["external_requests"] is False and body["read_only"] is True
        assert body["cost"]["amount"] is None
        bad = await client.get("/api/research-preflight/XLK?research_profile=nonsense")
        assert bad.status_code == 422, "不支持的 research_profile 必须明确报错，不得静默回落到 general"
        assert "unsupported_research_profile" in bad.json()["detail"]
        accepted = await client.get("/api/research-preflight/NVDA?research_profile=options")
        assert accepted.status_code == 200
        assert accepted.json()["research_profile"] == "options"
        combo = await client.get("/api/research-preflight/XLK?symbols=XLK,NVDA,ZZZZ")
        assert combo.json()["portfolio_checklist"]["symbols"] == ["XLK", "NVDA", "ZZZZ"]
        too_many = await client.get("/api/research-preflight/XLK?symbols=" + ",".join(["AAA"] * 21))
        assert too_many.status_code == 422
    assert calls["service"] == 0, "GET 不得构造 Service"
    assert app_module.service is before, "GET 不得改变全局 Service/工作区状态"


def test_unsupported_profile_is_rejected_not_fallen_back():
    """未知研究类型不得悄悄套用 general；合法取值保持原有行为。"""
    for value in ("general", "event", "financial", "trend", "options", "risk"):
        payload = module.preflight("NVDA", value)
        assert payload["research_profile"] == value
        assert payload["research_profile_label"]
    for value in ("nonsense", "", "GENERAL", "general ", "risk;drop"):
        with pytest.raises(ValueError):
            module.profile_key(value)
        with pytest.raises(ValueError):
            module.preflight("NVDA", value)


def test_preflight_module_has_no_service_or_llm_dependency():
    """模块级自检：研究准备契约不依赖 service / LLM / 券商适配器。"""
    source = __import__("inspect").getsource(module)
    for forbidden in ("from .service", "import llm", "LLM(", "workspace.start", "broker"):
        assert forbidden not in source, forbidden
    assert module.AVAILABLE == "available" and module.GAP == "gap"


def test_preflight_quality_summary_machine_readable():
    """quality_summary 聚合缺口/身份/blocking，不做报文量纲质检、不调 LLM。"""
    payload = module.preflight("XLK", "financial")
    summary = payload["quality_summary"]
    assert summary["readiness"] in (
        "ready", "partial_coverage", "blocked_pending_evidence", "needs_identity",
    )
    assert "evidence_counts" in summary
    assert summary["evidence_counts"]["gap"] == len(payload["gaps"])
    assert "报文量纲" in summary["note"] or "research-quality" in summary["note"]
    assert isinstance(summary["blocking_gaps"], list)


def test_preflight_quality_summary_unknown_needs_identity():
    payload = module.preflight("ZZZZ", "general")
    assert payload["quality_summary"]["readiness"] == "needs_identity"
    assert payload["quality_summary"]["identity_gap_count"] >= 1
