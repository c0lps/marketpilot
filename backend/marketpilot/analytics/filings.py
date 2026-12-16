from defusedxml import ElementTree as ET

def parse_form4(xml,url,filed_at):
    root=ET.fromstring(xml)
    rows=[]
    def value(node,path):return node.findtext(path,default='').strip()
    for tx in root.findall('.//nonDerivativeTransaction'):
        code=value(tx,'transactionCoding/transactionCode')
        try:
            shares=float(value(tx,'transactionAmounts/transactionShares/value'))
            price=float(value(tx,'transactionAmounts/transactionPricePerShare/value'))
        except ValueError:continue
        rows.append({'code':code,'side':'purchase' if code=='P' else 'sale' if code=='S' else 'other','shares':shares,'price':price,'notional':shares*price,'transaction_date':value(tx,'transactionDate/value'),'filed_at':filed_at,'owner':value(root,'reportingOwner/reportingOwnerId/rptOwnerName'),'url':url,'source':'SEC Form 4','limitations':'Reported non-derivative transaction; not current market aggressor flow'})
    return rows
