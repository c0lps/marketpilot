from pathlib import Path
import pytest
from marketpilot.adapters.sectors import parse_weights, SECTOR_MAP

def html(rows,date='Oct 01 2026',title='Index Sector Breakdown'):
    return f'<h3>{title}<span>as of {date}</span></h3><table>'+''.join(f'<tr><td>{name}</td><td>{weight}%</td></tr>' for name,weight in rows)+'</table>'

def test_index_only_and_market_cap_denominator():
    rows=[(name,40 if i==0 else 6) for i,name in enumerate(SECTOR_MAP)]
    parsed=parse_weights(html([('Information Technology',99)],title='Fund Sector Breakdown')+html(rows))
    assert len(parsed['sectors'])==11 and parsed['weight_sum_pct']==100
    assert parsed['sectors'][0]['ticker']=='XLK' and parsed['sectors'][0]['weight_pct']==40
    assert parsed['as_of']=='2026-10-01' and parsed['basis']=='float_adjusted_market_cap_share'

@pytest.mark.parametrize('rows',[list(SECTOR_MAP.items())[:1],[(name,1) for name in SECTOR_MAP],[(name,10) for name in SECTOR_MAP]])
def test_missing_or_wrong_total_rejected(rows):
    with pytest.raises(ValueError):parse_weights(html(rows))

def test_duplicate_and_future_date_rejected():
    rows=[(name,40 if i==0 else 6) for i,name in enumerate(SECTOR_MAP)]
    with pytest.raises(ValueError):parse_weights(html(rows+[rows[0]]))
    with pytest.raises(ValueError):parse_weights(html(rows,date='Oct 01 2099'))
