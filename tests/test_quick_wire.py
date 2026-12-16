"""Lossless reference expansion and malformed-wire boundaries; no model calls."""
import copy
import importlib

import pytest

from marketpilot.news_intelligence import QUICK_PROMPT, validate_quick_result


def module():
    return importlib.import_module('marketpilot.quick_wire')


def source(n=2):
    return {'ticker':'TSLL','instrument':{'asset_type':'etf','underlying':'TSLA'},'events':[
        {'event_id':'original-id-'+str(i),'title':'用户观点 '+str(i),'excerpt':'只是合成摘录，未独立核验。',
         'published_at':None,'verification':'用户摘录 · 待核实','matched_scope':'underlying',
         'source_primary':False,'user_material':True,'source_platform':'reddit',
         'input_scope':{'material_coverage':'partial_supplied_excerpt'}} for i in range(n)]}


def wire_report():
    return {'summary':'来源观点待核实',
            'stock_impacts':[['e2','uncertain','unknown','只是来源观点，不能确认实际财务方向。','unknown'],
                             ['e1','uncertain','unknown','只是来源观点，不能确认实际财务方向。','unknown']],
            'facts':[{'claim':'来源表达了观点','evidence_ids':['e2','e1'],'pathway':'若后续核实再评估',
                      'horizon':'unknown','confirmation':'核对原始公告'}],
            'scenarios':[],'limitations':['原帖未独立核验']}


def test_pack_preserves_all_nonreference_values_and_isolates_input():
    m=module();raw=source();before=copy.deepcopy(raw)
    packed,refs=m.pack_quick_input(raw)
    assert tuple(refs)==tuple(e['event_id'] for e in raw['events'])
    assert [e['event_id'] for e in packed['events']]==['e1','e2']
    restored=copy.deepcopy(packed)
    for i,e in enumerate(restored['events']):e['event_id']=refs[i]
    assert restored==before and raw==before
    packed['events'][0]['input_scope']['material_coverage']='changed'
    assert raw==before


@pytest.mark.parametrize('n',[1,6])
def test_boundary_event_count_and_reference_order(n):
    packed,refs=module().pack_quick_input(source(n))
    assert len(refs)==n and [e['event_id'] for e in packed['events']]==['e'+str(i+1) for i in range(n)]


@pytest.mark.parametrize('mutate',[
    lambda x:x.update(events=[]),lambda x:x.update(events=source(7)['events']),
    lambda x:x.update(events=None),lambda x:x['events'].__setitem__(0,None),
    lambda x:x['events'][0].update(event_id=True),lambda x:x['events'][0].update(event_id=''),
    lambda x:x['events'][0].update(event_id='  '),lambda x:x['events'][0].update(event_id='x'*81),
    lambda x:x['events'][0].update(event_id=x['events'][1]['event_id']),
])
def test_pack_rejects_unmappable_input_without_mutation(mutate):
    m=module();raw=source();mutate(raw);before=copy.deepcopy(raw)
    with pytest.raises(m.QuickWireError):m.pack_quick_input(raw)
    assert raw==before


def test_expansion_preserves_text_enums_order_and_current_business_validation():
    m=module();_,refs=m.pack_quick_input(source());raw=wire_report();before=copy.deepcopy(raw)
    out=m.unpack_quick_output(raw,refs)
    assert [e['event_id'] for e in out['stock_impacts']]==[refs[1],refs[0]]
    assert out['facts'][0]['evidence_ids']==[refs[1],refs[0]]
    assert out['summary']==raw['summary'] and out['limitations']==raw['limitations']
    for decoded,encoded in zip(out['stock_impacts'],raw['stock_impacts']):
        assert [decoded[k] for k in ('direction','magnitude','reason','horizon')]==encoded[1:]
    assert validate_quick_result(out,source()['events']).model_dump()==out
    assert raw==before
    out['facts'][0]['evidence_ids'][0]='mutated'
    assert raw==before


@pytest.mark.parametrize('alias',[0,-1,3,True,1.0,'1',None,{},[],'e0','e3','e01','E1','e1 '])
def test_label_alias_must_be_an_exact_in_range_short_string(alias):
    m=module();raw=wire_report();raw['stock_impacts'][0][0]=alias
    with pytest.raises(m.QuickWireError):m.unpack_quick_output(raw,('id-a','id-b'))


@pytest.mark.parametrize('alias',[0,3,True,1.0,'1',None,'e0','e3','e01','E1','e1 '])
def test_fact_alias_must_be_an_exact_in_range_short_string(alias):
    m=module();raw=wire_report();raw['facts'][0]['evidence_ids']=[alias]
    with pytest.raises(m.QuickWireError):m.unpack_quick_output(raw,('id-a','id-b'))


@pytest.mark.parametrize('mutate',[
    lambda x:x.update(stock_impacts=None),lambda x:x.update(stock_impacts=[{}]),
    lambda x:x.update(stock_impacts=[x['stock_impacts'][0][:4]]),
    lambda x:x.update(stock_impacts=[[*x['stock_impacts'][0],'extra']]),
    lambda x:x['stock_impacts'][0].__setitem__(3,42),
    lambda x:x['stock_impacts'][0].__setitem__(0,'e1'),
    lambda x:x.update(facts=[None]),lambda x:x['facts'][0].update(evidence_ids='1'),
    lambda x:x['facts'][0].update(evidence_ids=[]),
])
def test_malformed_shapes_and_duplicate_labels_fail_closed(mutate):
    m=module();raw=wire_report();mutate(raw)
    with pytest.raises(m.QuickWireError) as error:m.unpack_quick_output(raw,('id-a','id-b'))
    assert 'original-id' not in str(error.value)


@pytest.mark.parametrize('refs',[(),('id',)*2,(True,),(' ',),tuple('abcdefg'),('x'*81,),
                                  {'id-a','id-b'},frozenset(('id-a','id-b')),{'id-a':1}])
def test_mapping_itself_is_validated(refs):
    m=module()
    with pytest.raises(m.QuickWireError):m.unpack_quick_output(wire_report(),refs)


def test_invalid_semantic_enum_still_rejected_by_original_validator():
    m=module();raw=wire_report();raw['stock_impacts'][0][1]='buy-now'
    with pytest.raises(ValueError):validate_quick_result(m.unpack_quick_output(raw,('id-a','id-b')),[{'event_id':'id-a'},{'event_id':'id-b'}])


def test_prompt_retains_evidence_and_scope_instructions_byte_for_byte():
    text=module().compact_system_prompt(QUICK_PROMPT)
    assert text.split('\n',1)[1]==QUICK_PROMPT.split('\n',1)[1]
    contract=text.split('\n',1)[0]
    assert '[event_id,direction,magnitude,reason,horizon]' in contract
    for value in ('summary','facts','scenarios','limitations','positive','uncertain','unknown','10到50字','最多1项'):
        assert value in contract
    assert 'e1..e6' in contract and '短字符串' in contract and '整数' not in contract
    assert '中文快速初筛' in contract


@pytest.mark.parametrize('prompt',[None,'contract without rules',' \nmissing first line'])
def test_prompt_without_a_clear_contract_boundary_fails_closed(prompt):
    m=module()
    with pytest.raises(m.QuickWireError):m.compact_system_prompt(prompt)
