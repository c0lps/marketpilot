"""Independent financial-label, complete-line and evidence-scope acceptance."""
from types import SimpleNamespace
import pytest
from marketpilot.evidence_passages import reviewed_document_passages
from marketpilot.news_intelligence import NewsIntelligence,pdf_passages
from marketpilot.storage import Store

HEADER='[PDF p.1]\nExample Inc.\nFinancial statements\nIn millions, except per share\n2025 | 2024\nQuarter ended\nUnaudited\n'
TABLE=HEADER+'Earnings per share:\nBasic 1.85 | 0.97\nDiluted 1.85 | 0.97'


def test_label_keeps_two_adjacent_values_beyond_six_header_lines():
    text=TABLE+'\nThird 4.00'
    for fn in (reviewed_document_passages,pdf_passages):
        out=fn(text,['earnings'])
        assert all(v in out for v in ('Earnings per share:','Basic 1.85','Diluted 1.85','2025 | 2024'))
        assert 'Third 4.00' not in out


@pytest.mark.parametrize('boundary',[
    '[PDF p.2]\nBasic 8.88',
    '[DOCX b1] Basic 8.88',
    'Another topic\nBasic 8.88',
    'Fiscal 2025:\nBasic 8.88',
])
def test_adjacent_values_cannot_cross_a_page_format_or_label(boundary):
    out=reviewed_document_passages(HEADER+'Earnings per share:\n'+boundary,['earnings'])
    assert 'Basic 8.88' not in out


def test_matched_budget_does_not_cut_a_financial_row():
    text=HEADER+'Revenue '+('1 | '*400)+'\nCash 7.77'
    out=reviewed_document_passages(text,['revenue','cash'])
    assert len(out)<=1200 and all(line in text.splitlines() for line in out.splitlines())
    assert not out.splitlines()[-1].startswith('[PDF p.')


def test_oversized_first_value_keeps_page_marker_when_partial_fallback_needed():
    text='[PDF p.8]\nRevenue '+('1'*2000)
    out=reviewed_document_passages(text,['revenue'])
    assert out.startswith('[PDF p.8]\nRevenue ') and len(out)<=1200
    assert out.splitlines()[-1] not in text.splitlines()
    assert reviewed_document_passages(text,['revenue'],limit=3)==''


def test_no_page_pdf_returns_legacy_empty_and_no_match_is_bounded():
    assert pdf_passages('Revenue 123',['revenue'])==''
    assert len(reviewed_document_passages('[PDF p.1]\n'+'x'*2000,['no-match']))<=1200


class Forbidden:
    def __getattr__(self,name):raise AssertionError('No network, budget or model: '+name)


@pytest.mark.asyncio
@pytest.mark.parametrize('text',[TABLE,'Revenue increased 20 percent.\nOther source line.', 'Revenue '+('🧪'*1195)])
async def test_saved_source_scope_roundtrips_free_preview_without_calls(tmp_path,text):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=Forbidden(),llm=Forbidden(),budget=Forbidden()))
    saved=await ni.add_material('TSLA','Tesla public financial excerpt','https://ir.tesla.com/press/test',text)
    bundle=await ni.research_evidence('TSLA',[saved['event_id']]);doc=bundle['documents'][0];m=doc['passage_selection']
    assert m=={'source_text_chars':len(text),'returned_chars':len(doc['passages']),'limit_chars':1200,
               'full_text_returned':text==doc['passages'],
               'complete_lines':all(line in text.splitlines() for line in doc['passages'].splitlines() if line.strip()),
               'source_scope':'saved_excerpt'}
    preview=await ni.evidence_preview('TSLA',[saved['event_id']])
    assert preview['checks'][0]['document']['passage_selection']==m
    assert doc['origin']=='user_excerpt' and bundle['events'][0]['published_at'] is None
    assert '待核实' in bundle['events'][0]['verification'] and ni.quick_jobs=={}
    assert (await ni.documents(await ni._events_for_evidence('TSLA',[saved['event_id']])))[0]['text']==text


@pytest.mark.asyncio
async def test_unavailable_does_not_inherit_or_invent_source_scope(tmp_path):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))
    async def docs(events):
        return [{'event_id':'synthetic','status':'unavailable','code':'timeout','passage_selection':{'raw':'bad'}}]
    ni.documents=docs
    out=await ni._research_evidence_bundle('TSLA',[{'event_id':'synthetic','source_primary':True}])
    assert 'passage_selection' not in out['documents'][0]
