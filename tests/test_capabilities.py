"""数据能力目录 fixture 测试：零网络、零模型调用、零券商账号。

覆盖：字段完整性、unknown 权限、时间口径语义、筛选、出口不泄漏密钥/URL/账户字段、
GET 端点不触发外部 I/O 或配置值导出。全部使用 mock，不访问真实供应商。
"""

import importlib
import json
import re

import pytest

from marketpilot import capabilities as module


def test_dataset_ids_cover_required_datasets():
    ids = module.dataset_ids()
    for required in ("quote", "history", "global_markets", "fundamentals_filings", "news",
                     "options", "trade_flow", "institutional", "research_backtest"):
        assert required in ids, required
    assert len(ids) == len(set(ids))


def test_record_fields_complete(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: False)
    payload = module.capability_records()
    assert payload["count"] == payload["total"] == len(payload["datasets"])
    for row in payload["records"]:
        for key in ("id", "label", "category", "market_scope", "asset_scope", "endpoints", "data_contract",
                    "source", "time_semantics", "permission", "gaps", "evidence_state",
                    "entrypoints", "code_contract", "read_write_boundary"):
            assert key in row, (row["id"], key)
        assert row["endpoints"] and all(isinstance(e, str) and e for e in row["endpoints"])
        assert row["data_contract"].strip()
        assert row["gaps"] and all(isinstance(g, str) and g for g in row["gaps"])
        assert row["market_scope"] and row["asset_scope"]
        assert row["evidence_state"] in module.EVIDENCE_STATES
        assert set(row["source"]) == {"provider", "interface", "verification"}
        assert set(row["time_semantics"]) == {"as_of", "delay", "session"}
        assert row["time_semantics"]["as_of"].strip() and row["time_semantics"]["delay"].strip()
        assert row["read_write_boundary"]["read_only"] is True
        assert row["read_write_boundary"]["external_requests"] is False
        assert row["read_write_boundary"]["writes"] == "none"


def test_permission_unknown_and_config_presence_is_not_realtime(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: False)
    rows = {row["id"]: row for row in module.capability_records()["records"]}
    for dataset_id in ("quote", "options", "trade_flow"):
        permission = rows[dataset_id]["permission"]
        assert permission["state"] in module.PERMISSION_STATES
        assert permission["state"] == "unknown"
        assert permission["exchange_realtime"] == "unknown"
        assert permission["required_config"] and all(k["configured"] is False for k in permission["required_config"])
        assert all(k["value"] is None for k in permission["required_config"])
    # 配置存在只改 state，不改实时权限，也不改时间口径。
    monkeypatch.setattr(module, "configured", lambda name: True)
    rows = {row["id"]: row for row in module.capability_records()["records"]}
    assert rows["quote"]["permission"]["state"] == "configured"
    assert rows["quote"]["permission"]["exchange_realtime"] == "unknown"
    assert rows["trade_flow"]["permission"]["broker_account"] == "not_applicable"
    assert rows["trade_flow"]["evidence_state"] == "partial"


def test_public_endpoint_flag_is_per_dataset_not_swallowed(monkeypatch):
    """回归：_datasets 内的 perm 闭包必须透传 public_endpoints，逐数据集生效。

    该参数曾被闭包吞掉，导致任何带 public_endpoints 的调用直接 TypeError，
    也会让"公开接口 / 需凭据入口"的区分退化为同一个默认值。
    """
    monkeypatch.setattr(module, "configured", lambda name: False)
    rows = {row["id"]: row for row in module.capability_records()["records"]}
    for dataset_id, expected in (("history", True), ("institutional", True), ("fundamentals_filings", True),
                                 ("news", True), ("quote", False), ("options", False),
                                 ("trade_flow", False), ("workspace_status", False),
                                 ("research_backtest", False)):
        flag = rows[dataset_id]["permission"]["public_endpoints"]
        assert flag is expected, (dataset_id, flag)


def test_date_semantics_are_data_dates_not_fetch_time(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: False)
    rows = {row["id"]: row for row in module.capability_records()["records"]}
    institutional = rows["institutional"]["time_semantics"]["as_of"]
    assert "数据日期" in institutional and "检索时刻" not in institutional
    # 申报在非交易时段也会提交，因此按申报节奏更新，而不是按交易日更新。
    filing_session = rows["institutional"]["time_semantics"]["session"]
    assert "非交易时段" in filing_session and "不按交易日更新" in filing_session
    assert "未验证" in rows["options"]["time_semantics"]["delay"] or "延迟" in rows["options"]["time_semantics"]["delay"]


def test_data_contract_matches_real_envelope_fields(monkeypatch):
    """data_contract 必须写真实的 envelope 字段（models.envelope），不能写成 as_of。"""
    monkeypatch.setattr(module, "configured", lambda name: False)
    rows = {row["id"]: row for row in module.capability_records()["records"]}
    quote = rows["quote"]["data_contract"]
    assert "timestamp" in quote and "retrieved_at" in quote and "as_of" not in quote
    history = rows["history"]["data_contract"]
    assert "timestamp" in history and "retrieved_at" in history and "as_of" not in history


def test_records_are_serializable_without_secrets(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: True)
    payload = module.capability_records()
    encoded = json.dumps(payload, ensure_ascii=False)
    assert not re.search(r"(?i)https?://", encoded)
    assert not re.search(r"(?i)(sk-[a-z0-9]{8,}|bearer\s+[a-z0-9._-]{12,})", encoded)
    for field in ("account_id", "trade_password", "unlock_password", "token="):
        assert field not in encoded.lower(), field
    # 配置键名（例如 *_API_KEY）是必要的元数据；凭据**值**绝不出现在响应里。
    values = [entry["value"] for row in payload["records"]
              for entry in row["permission"]["required_config"]]
    assert values and all(value is None for value in values)
    assert not re.search(r"(?i)(api_?key|token|secret)\s*[:=]\s*[^\s\"]", encoded)


def test_export_guard_rejects_credentials_and_accounts():
    with pytest.raises(ValueError):
        module._assert_exportable({"records": [{"note": "https://example.com/quote"}]})
    with pytest.raises(ValueError):
        module._assert_exportable({"records": [{"note": "sk-" + ("x" * 16)}]})
    with pytest.raises(ValueError):
        module._assert_exportable({"records": [{"fund_account": "123456"}]})
    module._assert_exportable({"records": [{"note": "只读目录"}]})


def test_filters_are_local_and_never_widen_scope(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: False)
    assert module.capability_records(dataset="news")["count"] == 1
    assert module.capability_records("美股", "news")["count"] == 1
    assert module.capability_records(market="本机")["count"] == 1
    assert module.capability_records("不存在的市场")["count"] == 0
    assert module.capability_records("all", "all")["total"] == module.capability_records()["total"]


def test_configured_probe_returns_boolean_only(monkeypatch):
    monkeypatch.setattr(module, "configured", module.configured)
    monkeypatch.setenv("SECRET_API_KEY", "fixture")
    from marketpilot import config
    monkeypatch.setattr(config, "setting", lambda name, default="": "fixture" if name == "SECRET_API_KEY" else default)
    assert module.configured("SECRET_API_KEY") is True
    assert module.configured("MISSING") is False


async def test_endpoint_has_no_external_io_and_does_not_construct_service(monkeypatch):
    """GET 端点不得发起外部请求、构造 Service、启动任务或产生模型调用。

    使用 httpx.ASGITransport：它只发送 http scope，不发送 lifespan 事件，因此
    请求期间不会执行 app 的 lifespan，Service 不会被构造。把 Service 换成构造即
    计数并失败的替身后，断言计数必须为 0 —— 这是真实断言，取代此前恒真的
    ``calls['service'] == 0 or True``。
    """
    import socket
    import httpx

    def blocked(*args, **kwargs):
        raise AssertionError("data-capabilities must not open network sockets")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)

    import marketpilot.app as app_module
    real_service = app_module.Service
    calls = {"service": 0}

    class NoService(real_service):
        def __init__(self, *a, **k):
            calls["service"] += 1
            raise AssertionError("data-capabilities must not construct Service")

    monkeypatch.setattr(app_module, "Service", NoService)
    before = app_module.service
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/data-capabilities")
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == body["total"] >= 9
        assert (await client.get("/api/data-capabilities?market=美股&dataset=news")).json()["count"] == 1
        assert (await client.get("/api/data-capabilities?dataset=不存在")).json()["count"] == 0
    assert calls["service"] == 0, "GET 不得构造 Service（否则会连带上游与模型依赖）"
    assert app_module.service is before, "GET 不得改变全局 Service/工作区状态"


def test_us_monetary_record_matches_real_quote_adapter(monkeypatch):
    """语义回归：us_monetary 必须描述真实的 MONETARY 报价路径。

    该记录曾被写成 FRED 式官方宏观序列（"公开页面聚合"、"官方发布节奏"、
    "盘中不更新"），而实现是 adapters.market_sentiment.MONETARY 的 7 个标的，
    经 dashboard_quote → Yahoo chart 最新报价（60 秒缓存、provider delay
    unverified）。本测试同时绑定符号、单位与实际代码路径，防止文案再次漂移。
    """
    monkeypatch.setattr(module, "configured", lambda name: False)
    from marketpilot.adapters.market_sentiment import MONETARY

    symbols = [symbol for symbol, _, _ in MONETARY]
    assert symbols == ["DX-Y.NYB", "EURUSD=X", "GBPUSD=X", "JPY=X", "^TNX", "^IRX", "CHF=X"]
    units = {unit for _, _, unit in MONETARY}

    row = next(r for r in module.capability_records()["records"] if r["id"] == "us_monetary")
    blob = json.dumps(row, ensure_ascii=False)
    for symbol in symbols:
        assert symbol in blob, symbol
    for unit in units:
        assert unit in row["data_contract"], unit
    assert row["code_contract"].endswith("market_sentiment.py:MONETARY")
    assert row["entrypoints"] == ["/api/us-monetary-indicators"]

    # 不是官方宏观序列：来源必须是报价接口，且不得再出现当时误写的节奏口径。
    assert "Yahoo" in row["source"]["provider"] and "FRED" not in row["source"]["provider"]
    assert "官方发布节奏" not in blob
    assert "盘中不更新" not in blob
    assert "官方发布数据" in blob  # 明确写出"没有官方发布数据"这一缺口

    time = row["time_semantics"]
    assert "regularMarketTime" in time["as_of"] and "不是数据期" in time["as_of"]
    assert "盘中更新" in time["delay"] and "未" in time["delay"]
    assert any("不是周月宏观序列" in gap for gap in row["gaps"])
    assert any("收益率百分数" in gap and "不是价格或货币金额" in gap for gap in row["gaps"])


def test_definitions_document_permission_and_evidence_states(monkeypatch):
    monkeypatch.setattr(module, "configured", lambda name: False)
    payload = module.capability_records()
    for state in module.PERMISSION_STATES:
        assert state in payload["definitions"]["permission_state"]
    for state in module.EVIDENCE_STATES:
        assert state in payload["definitions"]["evidence_state"]
    assert "不发起外部请求" in payload["limits"]
    assert payload["definitions"]["read_write_boundary"]
