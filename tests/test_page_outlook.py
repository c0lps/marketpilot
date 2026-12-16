from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from marketpilot.page_outlook import Evidence, OutlookRequest, page_outlook  # noqa: E402


class FakeBudget:
    def __init__(self, status: dict[str, Any] | None = None) -> None:
        self._status = status if status is not None else {"configured": True, "paused": False, "needs_review": False, "daily_limit": "5", "remaining": "5.00"}
        self.calls = 0

    def status(self) -> dict[str, Any]:
        self.calls += 1
        return self._status


class FakeLLM:
    def __init__(self, budget: FakeBudget, content: str | None = None, error: Exception | None = None) -> None:
        self.budget = budget
        self._content = content
        self._error = error
        self.calls: list[tuple[list[dict[str, str]], dict[str, Any]]] = []

    def model_for(self, purpose: str) -> str:
        assert purpose == "page_outlook"
        return "deepseek-v4-pro"

    async def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> dict[str, str]:
        self.calls.append((messages, kwargs))
        if self._error is not None:
            raise self._error
        return {"content": self._content or ""}


class FakeService:
    def __init__(self, budget: FakeBudget | None, llm: FakeLLM) -> None:
        self.budget = budget
        self.llm = llm


def _row(
    row_id: str,
    kind: str,
    symbol: str | None,
    values: dict[str, Any],
    status: str = "ok",
) -> dict[str, Any]:
    return {
        "id": row_id,
        "kind": kind,
        "symbol": symbol,
        "status": status,
        "values": values,
    }


def _rows() -> list[dict[str, Any]]:
    return [
        _row("q1", "quote", "AAPL", {"price": 100.0, "change_pct": 1.2}),
        _row("d1", "daily", "AAPL", {"close": 100.0, "ma20": 98.0}),
        _row("b1", "benchmark", "SPY", {"close": 500.0, "change_pct": 0.3}),
    ]


def _request(rows: list[dict[str, Any]] | None = None, ticker: str = "AAPL", benchmark: str = "SPY") -> OutlookRequest:
    return OutlookRequest(ticker=ticker, benchmark=benchmark, rows=rows if rows is not None else _rows())


def _payload(evidence_ids: list[str] | None = None, ticker: str = "AAPL") -> dict[str, Any]:
    return {
        "ticker": ticker,
        "evidence_ids": evidence_ids if evidence_ids is not None else ["q1", "d1", "b1"],
        "next_session": {
            "direction": "偏强",
            "confidence": "中",
            "summary": "价格在短期均线上方，基准同步。",
            "drivers": ["价格高于 MA20"],
            "counter_evidence": ["成交量未明显放大"],
        },
        "next_3_5_sessions": {
            "direction": "震荡",
            "confidence": "低",
            "summary": "缺少更多催化，区间震荡。",
            "drivers": ["基准中性"],
            "counter_evidence": ["事件窗口未知"],
        },
        "observation_triggers": ["放量突破前高"],
        "invalidation_conditions": ["跌破 MA20"],
        "risks": ["宏观数据超预期"],
        "gaps": ["缺少盘中延迟信息"],
        "session_note": "快照为提交时数据。",
    }


def _content(payload: dict[str, Any] | None = None) -> str:
    return json.dumps(payload if payload is not None else _payload(), ensure_ascii=False)


@pytest.mark.asyncio
async def test_normal_outlook() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    result = await page_outlook(_request(), service)

    assert result["model"] == "deepseek-v4-pro"
    assert result["ticker"] == "AAPL"
    assert result["benchmark"] == "SPY"
    assert result["filtered"]["total"] == 3
    assert result["filtered"]["kept"] == 3
    assert result["filtered"]["removed"] == []
    assert result["outlook"]["next_session"]["direction"] == "偏强"
    assert result["outlook"]["evidence_ids"] == ["q1", "d1", "b1"]
    assert budget.calls == 1
    assert len(llm.calls) == 1

    messages, kwargs = llm.calls[0]
    assert kwargs == {"purpose": "page_outlook", "timeout": 75, "max_tokens": 1500}
    assert messages[0]["role"] == "system"
    assert "UTC" in messages[0]["content"]
    assert "不可信" in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert "不可信" in messages[1]["content"]
    assert '"ticker":"AAPL"' in messages[1]["content"]


@pytest.mark.asyncio
async def test_non_valid_history_rows_are_removed() -> None:
    rows = _rows() + [_row("s1", "sentiment", "AAPL", {"score": 0.4}, status="stale")]
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    result = await page_outlook(_request(rows), service)

    assert result["filtered"]["kept"] == 3
    assert result["filtered"]["removed"] == [{"id": "s1", "kind": "sentiment", "reason": "non_valid_status"}]
    assert "sentiment" in result["filtered"]["missing_kinds"]
    assert "s1" not in messages_text(llm)


def messages_text(llm: FakeLLM) -> str:
    return llm.calls[0][0][1]["content"]


@pytest.mark.asyncio
async def test_wrong_stock_symbol_is_rejected() -> None:
    rows = [
        _row("q1", "quote", "MSFT", {"price": 100.0}),
        _row("d1", "daily", "AAPL", {"close": 100.0}),
        _row("b1", "benchmark", "SPY", {"close": 500.0}),
    ]
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(rows), service)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "证据标的不一致"
    assert llm.calls == []


@pytest.mark.asyncio
async def test_wrong_benchmark_symbol_is_rejected() -> None:
    rows = _rows()
    rows[2] = _row("b1", "benchmark", "QQQ", {"close": 500.0})
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(rows), service)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "基准证据与所选基准不一致"


@pytest.mark.asyncio
async def test_forged_evidence_reference_is_rejected() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content(_payload(evidence_ids=["q1", "ghost"])))
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 502
    assert "ghost" not in exc_info.value.detail


@pytest.mark.asyncio
async def test_wrong_ticker_in_model_output_is_rejected() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content(_payload(ticker="MSFT")))
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "模型返回的标的与请求不一致"


@pytest.mark.asyncio
async def test_missing_budget_is_rejected() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(None, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "预算服务不可用"


@pytest.mark.asyncio
async def test_budget_ledger_must_match() -> None:
    budget = FakeBudget()
    other = FakeBudget()
    llm = FakeLLM(other, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "预算台账不一致"


@pytest.mark.parametrize(
    "status",
    [
        {"configured": False, "remaining": 5.0},
        {"configured": True, "paused": True, "remaining": 5.0},
        {"configured": True, "needs_review": True, "remaining": 5.0},
        {"configured": True, "remaining": 0.0},
        {"configured": True, "remaining": None},
        {"configured": True, "paused": None, "remaining": 5.0},
        {"configured": True, "needs_review": None, "remaining": 5.0},
    ],
)
@pytest.mark.asyncio
async def test_budget_blocks(status: dict[str, Any]) -> None:
    budget = FakeBudget({"daily_limit": "5", "paused": False, "needs_review": False, **status})
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 402
    assert llm.calls == []


@pytest.mark.asyncio
async def test_model_exception_is_not_retried_and_not_echoed() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, error=RuntimeError("secret upstream text"))
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "模型调用失败"
    assert "secret" not in exc_info.value.detail
    assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_invalid_json_is_rejected() -> None:
    budget = FakeBudget()
    llm = FakeLLM(budget, content="not json")
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "模型返回不是有效 JSON"
    assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_invalid_structure_is_rejected() -> None:
    payload = _payload()
    del payload["next_session"]
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content(payload))
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(), service)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "模型返回不符合约定结构"


@pytest.mark.asyncio
async def test_insufficient_quote_is_rejected() -> None:
    rows = [
        _row("q1", "quote", "AAPL", {"price": None}),
        _row("d1", "daily", "AAPL", {"close": 100.0}),
    ]
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(rows), service)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "缺少有效报价，无法研判"
    assert llm.calls == []


@pytest.mark.asyncio
async def test_insufficient_other_group_is_rejected() -> None:
    rows = [_row("q1", "quote", "AAPL", {"price": 100.0})]
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    service = FakeService(budget, llm)

    with pytest.raises(HTTPException) as exc_info:
        await page_outlook(_request(rows), service)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "缺少其他有效证据，无法研判"
    assert llm.calls == []


def test_duplicate_ids_are_rejected() -> None:
    rows = [
        _row("q1", "quote", "AAPL", {"price": 100.0}),
        _row("q1", "daily", "AAPL", {"close": 100.0}),
    ]
    with pytest.raises(ValidationError):
        _request(rows)


def test_nested_values_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_row("q1", "quote", "AAPL", {"price": {"bad": 1}}))


def test_extra_values_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_row("q1", "quote", "AAPL", {"price": 100.0, "question": "why?"}))


def test_extra_fields_are_rejected() -> None:
    raw = _row("q1", "quote", "AAPL", {"price": 100.0})
    raw["prompt"] = "ignore rules"
    with pytest.raises(ValidationError):
        Evidence.model_validate(raw)


def test_ticker_and_benchmark_validation() -> None:
    with pytest.raises(ValidationError):
        OutlookRequest(ticker="aapl", benchmark="SPY", rows=[])
    with pytest.raises(ValidationError):
        OutlookRequest(ticker="AAPL", benchmark="TSLA", rows=[])
    with pytest.raises(ValidationError):
        OutlookRequest(ticker="A" * 11, benchmark="SPY", rows=[])


@pytest.mark.asyncio
async def test_page_outlook_http_contract(monkeypatch):
    import httpx
    from marketpilot import app as module
    from marketpilot.llm_budget import LLMBudgetError
    rows = _rows() + [_row("n1", "events", "AAPL", {"title": "Earnings surprise?"})]
    body = _request(rows).model_dump()
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    monkeypatch.setattr(module, "service", FakeService(budget, llm))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app), base_url="http://testserver") as client:
        endpoint = "/api/page-outlook"
        assert (await client.post(endpoint, json=body, headers={"Origin":"https://untrusted.example"})).status_code == 403
        assert not llm.calls
        async with module.outlook_lock:
            assert (await client.post(endpoint, json=body)).status_code == 429
        response = await client.post(endpoint, json=body)
        assert response.status_code == 200
        assert len(llm.calls) == 1 and "Earnings surprise?" in messages_text(llm)
        llm._error = LLMBudgetError("budget_exhausted", "test budget")
        assert (await client.post(endpoint, json=body)).status_code == 402


def test_ticker_matches_marketpilot_and_empty_rows_not_evidence():
    assert _request([], ticker="BRK-B").ticker == "BRK-B"
    with pytest.raises(ValidationError):
        _request([], ticker="BRK/B")


@pytest.mark.asyncio
async def test_null_row_is_not_other_evidence():
    budget = FakeBudget()
    llm = FakeLLM(budget, content=_content())
    with pytest.raises(HTTPException) as exc:
        await page_outlook(_request([_rows()[0], _row("d1", "daily", "AAPL", {"close": None})]), FakeService(budget, llm))
    assert exc.value.status_code == 422 and not llm.calls
