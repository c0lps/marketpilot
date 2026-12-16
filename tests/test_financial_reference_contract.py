"""财务参考页签与前端的静态契约（能力目录 + 研究准备）。

只读、纯本地：不启动 Service、不联网、不调模型、不读真实数据。
覆盖两条独立约束：

* 能力目录新增 ``financial_reference`` 静态记录，但不把原有
  ``fundamentals_filings`` 提升为完整授权；出口不泄漏 URL 与凭据形态。
* 研究准备只声明"标准化参考可查"这一 partial 入口，不替代原始申报需求、
  不产生 DCF/PIT 就绪，也不改变费用与组合数值的未知语义。
"""

import json
import re
import socket


from marketpilot import capabilities as capabilities_module
from marketpilot import research_preflight as preflight_module

METRIC_LABELS = ("营业收入", "净利润", "经营现金流", "资本开支", "自由现金流",
                 "总资产", "总负债", "总债务", "现金及短期投资")


def _record(monkeypatch):
    monkeypatch.setattr(capabilities_module, "configured", lambda name: False)
    rows = {row["id"]: row for row in capabilities_module.capability_records()["records"]}
    return rows


def test_catalog_has_separate_financial_reference_record(monkeypatch):
    rows = _record(monkeypatch)
    row = rows["financial_reference"]
    assert row["category"] == "基本面"
    assert row["evidence_state"] == "partial"
    assert "美股" in row["market_scope"]
    assert any("ETF" in item for item in row["asset_scope"])
    assert row["entrypoints"] == ["/api/fundamentals/{symbol}"]
    assert row["code_contract"].endswith("service.py:financials")
    assert row["read_write_boundary"]["read_only"] is True
    assert row["read_write_boundary"]["external_requests"] is False
    # 原来的基本面/公告记录保持原样：独立参考不提升为完整授权或完整覆盖。
    assert rows["fundamentals_filings"]["evidence_state"] == "partial"
    assert "/api/fundamentals/{symbol}" not in rows["fundamentals_filings"]["endpoints"]


def test_catalog_contract_names_nine_amount_metrics_and_null_timestamps(monkeypatch):
    row = _record(monkeypatch)["financial_reference"]
    contract = row["data_contract"]
    for label in METRIC_LABELS:
        assert label in contract, label
    for field in ("timestamp=null", "FY", "FQ", "amount_currency", "source_period_anchor",
                  "published_at", "filed_at", "not_applicable", "underlying_company"):
        assert field in contract, field
    # 期间标签/锚点明确不是发行人日期，且时间语义不写成"查询时刻"。
    time = row["time_semantics"]
    assert "供应商标签锚点" in time["as_of"]
    assert "不是发行人财年" in time["as_of"] and "申报/披露时点" in time["as_of"]
    assert "未核验" in time["delay"]
    assert set(time) == {"as_of", "delay", "session"}


def test_catalog_permission_is_anonymous_not_a_commercial_claim(monkeypatch):
    row = _record(monkeypatch)["financial_reference"]
    permission = row["permission"]
    assert permission["state"] == "not_applicable"
    assert permission["required_config"] == []
    assert permission["public_endpoints"] is True
    assert permission["exchange_realtime"] == "unknown"
    note = permission.get("note")
    assert isinstance(note, str) and note.strip()
    # 目录记录只能写匿名公开读取与"未授权"语义，不能写成已获实时/商业权限。
    assert "不宣称商业或实时数据权限已授权" in note
    gaps = " ".join(row["gaps"])
    assert "不等于发行人真实财年" in gaps
    assert "issuer_reporting_currency" in gaps and "未核验" in gaps


def test_catalog_record_exports_no_url_or_secret(monkeypatch):
    row = _record(monkeypatch)["financial_reference"]
    encoded = json.dumps(row, ensure_ascii=False)
    assert not re.search(r"(?i)https?://", encoded)
    assert "token=" not in encoded.lower()
    capabilities_module._assert_exportable({"records": [row]})


def test_preflight_company_reference_is_partial_and_not_dcf_ready():
    payload = preflight_module.preflight("NVDA", "financial")
    references = [row for row in payload["evidence_required"]
                  if row["dataset"] == "financial_reference"]
    assert len(references) == 1
    entry = references[0]
    assert entry["id"] == "financial_reference"
    assert entry["state"] == "partial"
    assert entry["applies_to"] == "NVDA"
    assert "不能替代原始申报" in entry["note"]
    assert "不输出 DCF" in entry["note"] and "Point-in-Time" in entry["note"]
    # 研究准备仍是纯本地声明：不抓取、不调模型、不启任务。
    assert payload["read_only"] is True
    assert payload["external_requests"] is False
    assert payload["llm_calls"] is False
    assert payload["task_started"] is False
    # 原始申报需求仍在，参考项没有替换它。
    assert any(row["id"] == "fundamentals" and row["dataset"] == "fundamentals_filings"
               for row in payload["evidence_required"])
    assert payload["portfolio_checklist"]["computed_values"] is None


def test_preflight_leveraged_etf_reference_applies_to_underlying_only():
    payload = preflight_module.preflight("TSLL", "financial")
    references = [row for row in payload["evidence_required"]
                  if row["dataset"] == "financial_reference"]
    assert len(references) == 1
    assert references[0]["applies_to"] == "TSLA"
    assert not any(row["dataset"] == "financial_reference" and row["applies_to"] == "TSLL"
                   for row in payload["evidence_required"])
    assert "仅声明该参考可查" in references[0]["note"]
    assert payload["task_started"] is False


def test_preflight_plain_etf_and_unknown_get_no_company_reference():
    for symbol in ("XLK", "SPY"):
        payload = preflight_module.preflight(symbol, "financial")
        assert payload["identity"]["asset_type"] == "etf"
        assert not any(row["dataset"] == "financial_reference"
                       for row in payload["evidence_required"]), symbol
    unknown = preflight_module.preflight("ZZZZ", "financial")
    assert unknown["identity"]["asset_type"] == "unknown"
    assert not any(row["dataset"] == "financial_reference"
                   for row in unknown["evidence_required"])
    assert unknown["identity"]["research_applicability"]["company_financials"] == "unknown"
    assert "资产类型未确认" in " ".join(unknown["identity_gaps"])


def test_preflight_reference_does_not_open_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("financial reference preflight must stay local")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    for symbol in ("NVDA", "TSLL", "XLK", "ZZZZ"):
        preflight_module.preflight(symbol, "financial")


def test_catalog_and_preflight_agree_on_dataset_id(monkeypatch):
    rows = _record(monkeypatch)
    assert "financial_reference" in capabilities_module.dataset_ids()
    assert "financial_reference" in rows
    payload = preflight_module.preflight("NVDA", "financial")
    assert {row["dataset"] for row in payload["evidence_required"]
            if row["dataset"] == "financial_reference"} <= set(rows)
    # 不存在"参考记录存在=资料齐备"的推导：unknown 身份仍保持 unknown。
    assert preflight_module.profile("ZZZZ")["identity_state"] == "unconfirmed"
