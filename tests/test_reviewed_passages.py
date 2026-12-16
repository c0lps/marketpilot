"""Reviewed excerpt anchors: saved PDF/DOCX location context survives research."""
import asyncio
import re
from types import SimpleNamespace

import pytest

from marketpilot.evidence_passages import (
    REVIEWED_PASSAGE_LIMIT,
    has_reviewed_markers,
    reviewed_document_passages,
)
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

PDF_TABLE = """用户备注：Tesla revenue 需要核对。
[PDF p.2]
CONSOLIDATED STATEMENTS
(In millions, except per share data)
2025 | 2024
Revenue | 125.50 | 110.25
Cash | 22.75 | 20.50"""

TERMS = ["TSLA", "revenue", "cash"]


def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))


def test_saved_pdf_excerpt_keeps_page_units_year_and_user_note():
    result = reviewed_document_passages(PDF_TABLE, TERMS)
    assert result.startswith("用户备注：Tesla revenue 需要核对。")
    for value in ("[PDF p.2]", "CONSOLIDATED STATEMENTS",
                  "(In millions, except per share data)", "2025 | 2024",
                  "Revenue | 125.50 | 110.25", "Cash | 22.75 | 20.50"):
        assert value in result


def test_page_two_hit_never_carries_page_one_data():
    text = "[PDF p.1]\nOLD PAGE HEADING\nAssets | 1.00\n[PDF p.2]\nRevenue | 2.00"
    result = reviewed_document_passages(text, ["revenue"])
    assert result == "[PDF p.2]\nRevenue | 2.00"
    assert "p.1" not in result and "1.00" not in result


def test_mixed_pdf_then_docx_keeps_each_source_location_in_order():
    text = """Note revenue needs checking.
[PDF p.3]
In millions
2025 | 2024
Revenue | 9.99
[DOCX b1] Results of operations
[DOCX b2 r1] Metric | 2025
[DOCX b2 r2] Revenue | 9.99"""
    result = reviewed_document_passages(text, ["revenue"])
    assert "Note revenue needs checking." in result
    assert "[PDF p.3]" in result and "In millions" in result and "2025 | 2024" in result
    assert "[DOCX b1] Results of operations" in result
    assert "[DOCX b2 r1] Metric | 2025" in result and "[DOCX b2 r2] Revenue | 9.99" in result
    order = [result.index(value) for value in (
        "Note revenue", "[PDF p.3]", "[DOCX b1]", "[DOCX b2 r2]")]
    assert order == sorted(order)


def test_mixed_docx_then_pdf_keeps_each_source_location_in_order():
    text = """[DOCX b1] Segment note
[DOCX b2 r1] Cash | 22.75
[PDF p.4]
CONSOLIDATED STATEMENTS
In millions
Cash | 20.50"""
    result = reviewed_document_passages(text, ["cash"])
    assert "[DOCX b1] Segment note" in result
    assert "[DOCX b2 r1] Cash | 22.75" in result
    assert "[PDF p.4]" in result and "In millions" in result and "Cash | 20.50" in result
    assert result.index("[DOCX b2 r1]") < result.index("[PDF p.4]")


def test_docx_table_heading_is_not_borrowed_across_a_pdf_page():
    text = """[DOCX b1] PDF page heading
[PDF p.5]
Revenue table
[PDF p.6]
Other page
[DOCX b2 r1] Cash | 3.00"""
    result = reviewed_document_passages(text, ["cash"])
    assert result == "[DOCX b2 r1] Cash | 3.00"
    assert "[DOCX b1]" not in result and "[PDF p." not in result


def test_docx_table_keeps_heading_units_and_year_rows():
    text = """[DOCX b1] CONSOLIDATED STATEMENTS
[DOCX b2 r1] In millions, except per share data
[DOCX b2 r2] 2025 | 2024
[DOCX b2 r3] Revenue | 125.50
[DOCX b2 r4] Cash | 22.75"""
    result = reviewed_document_passages(text, ["revenue"])
    assert "[DOCX b1] CONSOLIDATED STATEMENTS" in result
    for value in ("In millions", "2025 | 2024", "Revenue | 125.50"):
        assert value in result
    assert "Cash | 22.75" not in result


def test_user_preface_hit_is_kept_with_the_anchored_page():
    text = "用户备注：需要核对 revenue。\n[PDF p.2]\nMargin detail\nRevenue | 1.00"
    result = reviewed_document_passages(text, ["revenue"])
    assert "用户备注：需要核对 revenue。" in result
    assert "[PDF p.2]" in result and "Revenue | 1.00" in result


def test_long_multi_page_multi_format_output_is_bounded_and_anchored():
    pages = []
    for page in range(1, 31):
        pages.append(f"[PDF p.{page}]")
        pages.extend([f"Page {page} filler line {row} revenue context" for row in range(40)])
    pages.append("[DOCX b1] Tail heading")
    pages.extend([f"[DOCX b2 r{row}] Revenue row {row}" for row in range(1, 41)])
    result = reviewed_document_passages("\n".join(pages), ["revenue"])
    assert len(result) <= REVIEWED_PASSAGE_LIMIT
    lines = result.split("\n")
    seen_anchor = None
    for line in lines:
        match = re.fullmatch(r"\[PDF p\.(\d+)\]", line)
        if match:
            seen_anchor = int(match.group(1))
            continue
        if line.startswith("[DOCX"):
            seen_anchor = None
            continue
        assert seen_anchor is not None, f"PDF body without its page anchor: {line!r}"


def test_no_match_falls_back_to_bounded_original_start():
    text = "[PDF p.7]\nNothing relevant here\nMore prose"
    result = reviewed_document_passages(text, ["revenue"])
    assert result == text[:REVIEWED_PASSAGE_LIMIT]
    assert result.startswith("[PDF p.7]")
    long_text = "[PDF p.1]\n" + "x" * 3000
    assert len(reviewed_document_passages(long_text, ["revenue"])) == REVIEWED_PASSAGE_LIMIT


@pytest.mark.parametrize("text", [
    "see [PDF p.2] inline mention",
    "[PDF p.0]",
    "[PDF p.02]",
    "[PDF p.x]",
    "[PDF p.2] trailing words",
    "note [DOCX b1] inline",
    "[DOCX b0] Revenue",
    "[DOCX b1 r0] Revenue",
    "[DOCX b01] Revenue",
    "plain social post about revenue",
])
def test_inline_or_malformed_markers_are_plain_text(text):
    assert has_reviewed_markers(text) is False


def test_strict_markers_are_detected_on_their_own_line():
    assert has_reviewed_markers("[PDF p.2]\nRevenue") is True
    assert has_reviewed_markers("[DOCX b1] Revenue") is True
    assert has_reviewed_markers("  [PDF p.12]  \nCash") is True


@pytest.mark.parametrize("text", ["", None, 123, "   "])
def test_empty_or_non_text_has_no_markers(text):
    assert has_reviewed_markers(text) is False


async def _preview_of(tmp_path, text):
    intelligence = ni(tmp_path)
    saved = await intelligence.add_material(
        "TSLA", "User reviewed financial table", "https://ir.tesla.com/press", text)
    async def forbidden(*args, **kwargs):
        raise AssertionError("Reviewed excerpt must not be refetched or modelled")
    intelligence.service.http = SimpleNamespace(get=forbidden)
    intelligence.service.budget = None
    return intelligence, saved


@pytest.mark.asyncio
async def test_research_evidence_keeps_page_units_and_audit_fields(tmp_path):
    intelligence, saved = await _preview_of(tmp_path, PDF_TABLE)
    result = await intelligence.research_evidence("TSLA", [saved["event_id"]])
    document = result["documents"][0]
    passages = document["passages"]
    for value in ("[PDF p.2]", "(In millions, except per share data)",
                  "2025 | 2024", "Revenue | 125.50", "用户备注"):
        assert value in passages
    assert document["origin"] == "user_excerpt"
    assert len(passages) <= 1200
    event = result["events"][0]
    assert event["verification"] == "用户摘录 · 待核实"
    assert event["published_at"] is None
    assert intelligence.quick_jobs == {}


@pytest.mark.asyncio
async def test_evidence_preview_keeps_page_context_without_model_or_network(tmp_path):
    intelligence, _ = await _preview_of(tmp_path, PDF_TABLE)
    result = await intelligence.evidence_preview("TSLA")
    check = result["checks"][0]
    assert check["status"] == "available" and check["user_material"] is True
    assert check["published_at"] is None and check["time_precision"] == "unknown"
    document = check["document"]
    assert document["origin"] == "user_excerpt"
    assert "[PDF p.2]" in document["passages"]
    assert "Revenue | 125.50" in document["passages"]
    assert result["llm_calls"] is False and result["task_started"] is False
    assert intelligence.quick_jobs == {}


@pytest.mark.asyncio
async def test_mixed_saved_excerpt_keeps_pdf_anchor_and_docx_rows(tmp_path):
    intelligence, saved = await _preview_of(tmp_path, """用户前言 revenue 待核。
[PDF p.2]
CONSOLIDATED STATEMENTS
In millions
2025 | 2024
Revenue | 125.50
[DOCX b1] Segment note
[DOCX b2 r1] Segment | 2025
[DOCX b2 r2] Revenue | 125.50""")
    result = await intelligence.research_evidence("TSLA", [saved["event_id"]])
    passages = result["documents"][0]["passages"]
    assert "用户前言 revenue 待核。" in passages
    assert "[PDF p.2]" in passages and "In millions" in passages
    assert "[DOCX b1] Segment note" in passages
    assert "[DOCX b2 r2] Revenue | 125.50" in passages
    assert passages.index("[PDF p.2]") < passages.index("[DOCX b1]")


@pytest.mark.asyncio
async def test_plain_and_social_excerpts_keep_the_existing_plain_branch(tmp_path):
    intelligence, saved = await _preview_of(tmp_path, """Revenue increased 20 percent.
This is a user supplied public financial table.
Nothing else matches here.""")
    result = await intelligence.research_evidence("TSLA", [saved["event_id"]])
    passages = result["documents"][0]["passages"]
    assert passages == "Revenue increased 20 percent."
    assert "[PDF p." not in passages and "[DOCX" not in passages


def test_pdf_financial_dates_after_three_header_lines_stay_with_values():
    text = '\n'.join([
        '[PDF p.1]', 'Example Inc.',
        'CONDENSED CONSOLIDATED STATEMENTS (Unaudited)',
        '(In millions, except per share data)',
        'Three Months Ended | Twelve Months Ended',
        'September 27, 2025 | September 28, 2024',
        'Net sales:', 'Revenue | 125.50 | 110.25',
    ])
    result = reviewed_document_passages(text, ['revenue'])
    for value in ('[PDF p.1]', 'In millions', 'Three Months Ended',
                  'September 27, 2025 | September 28, 2024', 'Revenue | 125.50 | 110.25'):
        assert value in result
    assert len(result) <= 1200
