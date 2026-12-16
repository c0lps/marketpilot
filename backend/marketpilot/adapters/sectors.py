"""S&P 500 sector float-adjusted market-cap shares from the publisher's SPY page."""
import re
from html import unescape
from datetime import datetime, timezone
from ..models import envelope

SOURCE_URL='https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy'
SECTOR_MAP={
 'Information Technology':('XLK','信息技术'), 'Financials':('XLF','金融'),
 'Communication Services':('XLC','通信服务'), 'Health Care':('XLV','医疗保健'),
 'Consumer Discretionary':('XLY','可选消费'), 'Industrials':('XLI','工业'),
 'Consumer Staples':('XLP','必需消费'), 'Energy':('XLE','能源'),
 'Utilities':('XLU','公用事业'), 'Real Estate':('XLRE','房地产'), 'Materials':('XLB','原材料'),
}
def text(value):return unescape(re.sub(r'<[^>]+>','',value)).strip()
def parse_weights(html):
    # Scope to INDEX table: holdings, fund assets and fund sector weights are different denominators.
    block=re.search(r'<h3[^>]*>\s*Index Sector Breakdown\b(.*?)</table>',html,re.S|re.I)
    if not block:raise ValueError('index_sector_table_missing')
    date=re.search(r'as of\s+([A-Za-z]{3}\s+\d{1,2}\s+\d{4})',text(block[1]))
    if not date:raise ValueError('sector_weight_date_missing')
    as_of=datetime.strptime(date[1],'%b %d %Y').date()
    if as_of>datetime.now(timezone.utc).date():raise ValueError('future_sector_weight_date')
    rows=[];seen=set()
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>',block[1],re.S|re.I):
        cells=re.findall(r'<td[^>]*>(.*?)</td>',row,re.S|re.I)
        if len(cells)!=2:continue
        sector=text(cells[0]);raw=text(cells[1])
        if sector not in SECTOR_MAP or sector in seen:raise ValueError('unknown_or_duplicate_sector')
        if not re.fullmatch(r'\d+(?:\.\d+)?%',raw):raise ValueError('invalid_sector_weight')
        weight=float(raw[:-1])
        if not 0<weight<=100:raise ValueError('invalid_sector_weight')
        seen.add(sector);ticker,name=SECTOR_MAP[sector]
        rows.append({'sector':sector,'name':name,'ticker':ticker,'weight_pct':weight})
    total=sum(r['weight_pct'] for r in rows)
    if len(rows)!=11 or not 99.8<=total<=100.2:raise ValueError('incomplete_sector_weights')
    return {'as_of':as_of.isoformat(),'weight_sum_pct':round(total,2),'sectors':sorted(rows,key=lambda r:r['weight_pct'],reverse=True),
            'universe':'S&P 500','basis':'float_adjusted_market_cap_share','source_url':SOURCE_URL,
            'scope':'标普500流通市值权重；不是全美股总市值或板块ETF资产规模'}

class SectorAdapter:
    def __init__(self,http):self.http=http
    async def weights(self):
        response=await self.http.get(SOURCE_URL)
        data=parse_weights(response.text)
        age=(datetime.now(timezone.utc).date()-datetime.fromisoformat(data['as_of']).date()).days
        return envelope(data,'State Street · S&P 500 Index Sector Breakdown','daily published weights; not intraday',
                        status='stale' if age>7 else 'ok',timestamp=data['as_of']+'T00:00:00+00:00')
