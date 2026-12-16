"""All available Nasdaq screener industries. Missing caps never get invented tile areas."""
import math,re
from collections import defaultdict
from ..models import envelope,now
SOURCE='https://api.nasdaq.com/api/screener/stocks'
PAGE='https://www.nasdaq.com/market-activity/stocks/screener'
SECTOR_NAMES={'Technology':'科技','Finance':'金融','Health Care':'医疗保健','Industrials':'工业','Consumer Discretionary':'可选消费','Consumer Staples':'必需消费','Real Estate':'房地产','Energy':'能源','Utilities':'公用事业','Basic Materials':'基础材料','Telecommunications':'通信','Miscellaneous':'综合','Unclassified':'未分类'}
INDUSTRY_NAMES={'Semiconductors':'半导体','Banks':'银行','Major Banks':'大型银行','Commercial Banks':'商业银行','Investment Managers':'资产管理','Investment Bankers/Brokers/Service':'投行与券商','Diversified Financial Services':'多元金融','Finance Companies':'金融服务','Finance/Investors Services':'投资服务','Finance: Consumer Services':'消费金融','Real Estate':'房地产','Real Estate Investment Trusts':'房地产信托','Computer Software: Prepackaged Software':'软件产品','Computer Software: Programming Data Processing':'软件与数据处理','EDP Services':'数据处理服务','Computer Manufacturing':'计算机制造','Computer peripheral equipment':'计算机外设','Computer Communications Equipment':'通信设备','Electronic Components':'电子元器件','Consumer Electronics/Appliances':'消费电子与家电','Telecommunications Equipment':'电信设备','Auto Manufacturing':'汽车制造','Auto Parts:O.E.M.':'汽车零部件','Automotive Aftermarket':'汽车售后','Motor Vehicles':'机动车','Oil & Gas Production':'油气开采','Integrated oil Companies':'综合石油','Oil Refining/Marketing':'炼油与销售','Oil/Gas Transmission':'油气输送','Oilfield Services/Equipment':'油田服务与设备','Oil and Gas Field Machinery':'油气机械','Electric Utilities: Central':'电力公用事业','Power Generation':'发电','Natural Gas Distribution':'天然气分销','Water Supply':'供水','Precious Metals':'贵金属','Metal Mining':'金属矿业','Steel/Iron Ore':'钢铁与铁矿','Aluminum':'铝业','Major Chemicals':'基础化工','Specialty Chemicals':'特种化工','Agricultural Chemicals':'农用化工','Building Materials':'建筑材料','Engineering & Construction':'工程建设','Homebuilding':'住宅建设','Aerospace':'航空航天','Industrial Machinery/Components':'工业机械','Air Freight/Delivery Services':'航空货运','Integrated Freight & Logistics':'综合物流','Railroads':'铁路','Marine Transportation':'海运','Trucking Freight/Courier Services':'公路货运与快递','Restaurants':'餐饮','Hotels/Resorts':'酒店与度假','Movies/Entertainment':'影视娱乐','Advertising':'广告','Broadcasting':'广播','Publishing':'出版','Beverages (Production/Distribution)':'饮料','Packaged Foods':'包装食品','Food Chains':'食品零售','Food Distributors':'食品分销','Tobacco':'烟草','Apparel':'服装','Textiles':'纺织','Garments and Clothing':'服饰','Life Insurance':'人寿保险','Property-Casualty Insurers':'财产意外险','Specialty Insurers':'专业保险','Accident &Health Insurance':'意外与健康险','Managed Health Care':'管理式医疗','Hospital/Nursing Management':'医院与护理','Medical/Nursing Services':'医疗护理服务','Medical/Dental Instruments':'医疗与牙科器械','Medical Specialities':'专业医疗','Other Pharmaceuticals':'其他制药','Pharmaceuticals and Biotechnology':'制药与生物科技','Biotechnology: Pharmaceutical Preparations':'生物科技：制药','Biotechnology: Laboratory Analytical Instruments':'生物科技：实验分析仪器','Biotechnology: In Vitro & In Vivo Diagnostic Substances':'生物科技：诊断制剂','Biotechnology: Electromedical & Electrotherapeutic Apparatus':'生物科技：电医疗设备','Business Services':'商业服务','Professional Services':'专业服务','Environmental Services':'环境服务','Blank Checks':'空白支票公司','Miscellaneous':'综合行业','Unclassified':'未分类行业'}

INDUSTRY_NAMES.update({"Auto & Home Supply Stores": "汽车与家居用品零售", "Biotechnology: Biological Products (No Diagnostic Substances)": "生物科技：非诊断生物制品", "Biotechnology: Commercial Physical & Biological Resarch": "生物科技：商业研发", "Books": "图书", "Building Products": "建筑产品", "Building operators": "楼宇运营", "Cable & Other Pay Television Services": "有线与付费电视", "Catalog/Specialty Distribution": "目录与专业分销", "Clothing/Shoe/Accessory Stores": "服装鞋类与配饰零售", "Coal Mining": "煤炭开采", "Construction/Ag Equipment/Trucks": "工程农业设备与卡车", "Consumer Electronics/Video Chains": "消费电子与影音零售", "Consumer Specialties": "专业消费品", "Containers/Packaging": "容器与包装", "Department/Specialty Retail Stores": "百货与专业零售", "Diversified Commercial Services": "多元商业服务", "Durable Goods": "耐用消费品", "Electrical Products": "电气产品", "Electronics Distribution": "电子产品分销", "Farming/Seeds/Milling": "农业种子与粮食加工", "Fluid Controls": "流体控制", "Forest Products": "林业产品", "General Bldg Contractors - Nonresidential Bldgs": "非住宅建筑承包", "Home Furnishings": "家居用品", "Industrial Specialties": "专业工业产品", "Meat/Poultry/Fish": "肉类禽类与水产", "Medical Electronics": "医疗电子", "Medicinal Chemicals and Botanical Products": "药用化学与植物制品", "Metal Fabrications": "金属加工", "Military/Government/Technical": "军工与政府技术服务", "Mining & Quarrying of Nonmetallic Minerals (No Fuels)": "非金属矿产开采（不含燃料）", "Misc Corporate Leasing Services": "企业租赁服务", "Misc Health and Biotechnology Services": "综合医疗与生物科技服务", "Miscellaneous manufacturing industries": "其他制造业", "Multi-Sector Companies": "跨行业企业", "Newspapers/Magazines": "报纸与杂志", "Office Equipment/Supplies/Services": "办公设备用品与服务", "Ophthalmic Goods": "眼科用品", "Ordnance And Accessories": "军械与配件", "Other Consumer Services": "其他消费服务", "Other Metals and Minerals": "其他金属与矿物", "Other Specialty Stores": "其他专业零售", "Other Transportation": "其他运输", "Package Goods/Cosmetics": "包装消费品与化妆品", "Paints/Coatings": "涂料", "Paper": "纸业", "Plastic Products": "塑料制品", "Pollution Control Equipment": "污染控制设备", "Precision Instruments": "精密仪器", "Professional and commerical equipment": "专业与商业设备", "RETAIL: Building Materials": "建材零售", "Radio And Television Broadcasting And Communications Equipment": "广播电视与通信设备", "Recreational Games/Products/Toys": "娱乐游戏与玩具", "Rental/Leasing Companies": "租赁企业", "Retail-Auto Dealers and Gas Stations": "汽车经销与加油站", "Retail-Drug Stores and Proprietary Stores": "药店与医药零售", "Retail: Computer Software & Peripheral Equipment": "软件与计算机外设零售", "Savings Institutions": "储蓄机构", "Services-Misc. Amusement & Recreation": "综合娱乐休闲服务", "Shoe Manufacturing": "制鞋", "Specialty Foods": "特色食品", "Tools/Hardware": "工具与五金", "Transportation Services": "运输服务", "Trusts Except Educational Religious and Charitable": "非教育宗教慈善信托", "Water Sewer Pipeline Comm & Power Line Construction": "水管通信与电力线路建设", "Wholesale Distributors": "批发分销"})

def number(v):
    try:
        n=float(str(v).strip().replace('$','').replace(',','').replace('%',''))
        return n if math.isfinite(n) else None
    except (TypeError,ValueError):return None

def aggregate(rows):
    cap=sum(r['market_cap'] for r in rows)
    quoted=[r for r in rows if r['change_pct'] is not None]
    covered=sum(r['market_cap'] for r in quoted)
    return {'market_cap':cap,'count':len(rows),'change_pct':sum(r['market_cap']*r['change_pct'] for r in quoted)/covered if covered else None,
            'coverage_pct':covered/cap*100 if cap else 0,'up':sum(r['change_pct']>0 for r in quoted),'down':sum(r['change_pct']<0 for r in quoted)}

def parse_screener(payload):
    source=payload.get('data') or {};raw=source.get('rows') or []
    if not raw:raise ValueError('empty_screener')
    rows=[];seen=set();excluded=0
    for r in raw:
        symbol=(r.get('symbol') or '').strip().upper();cap=number(r.get('marketCap'))
        if re.search(r'\b(?:preferred|warrants?|rights|units|debentures)\b',r.get('name') or '',re.I) or not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,9}',symbol) or symbol in seen or cap is None or cap<=0:
            excluded+=1;continue
        seen.add(symbol);sector=(r.get('sector') or '').strip() or 'Unclassified';industry=(r.get('industry') or '').strip() or 'Unclassified'
        rows.append({'symbol':symbol,'name':(r.get('name') or symbol).strip(),'sector':sector,'sector_name':SECTOR_NAMES.get(sector,sector),
                     'industry':industry,'industry_name':INDUSTRY_NAMES.get(industry,'待映射 · '+industry),'classification_mapped':industry in INDUSTRY_NAMES,'market_cap':cap,
                     'price':number(r.get('lastsale')),'change_pct':number(r.get('pctchange')),'volume':number(r.get('volume'))})
    if not rows:raise ValueError('no_valid_market_caps')
    rows.sort(key=lambda r:r['market_cap'],reverse=True)
    groups=defaultdict(list)
    for r in rows:groups[(r['sector'],r['industry'])].append(r)
    industries=[dict(sector=sector,sector_name=SECTOR_NAMES.get(sector,sector),industry=industry,name=INDUSTRY_NAMES.get(industry,'待映射 · '+industry),**aggregate(items)) for (sector,industry),items in groups.items()]
    industries.sort(key=lambda r:r['market_cap'],reverse=True)
    sectors=sorted({r['sector'] for r in rows})
    return {'rows':rows,'industries':industries,'sectors':[{'id':s,'name':SECTOR_NAMES.get(s,s)} for s in sectors],
            'stats':aggregate(rows),'source_count':len(raw),'excluded_count':excluded,'source_as_of':source.get('asOf'),
            'retrieved_at':now(),'source_url':PAGE,'scope':'Nasdaq股票筛选器覆盖的美国上市证券；含多股类，不等于全美股公司总市值',
            'area_basis':'provider_security_market_cap','color_basis':'market-cap weighted quoted percentage changes',
            'source_time_note':'数据源未提供逐股行情时间；抓取时间不等于成交时间' if not source.get('asOf') else '源时间见source_as_of'}

class IndustryHeatmapAdapter:
    def __init__(self,http):self.http=http
    async def fetch(self):
        r=await self.http.get(SOURCE,params={'tableonly':'true','download':'true'},headers={'User-Agent':'Mozilla/5.0'},timeout=20)
        data=parse_screener(r.json())
        return envelope(data,'Nasdaq Stock Screener','snapshot; per-security delay/time unspecified')
