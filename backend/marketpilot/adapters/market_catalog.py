"""Read-only market overview catalog; symbols are provider-specific, not order instruments."""
INDICES=[
 ('^DJI','道琼斯指数','americas',[-74,40.7],[-90,-25],'DIA'),
 ('^GSPC','标普500指数','americas',[-74,40.7],[-95,30],'SPY'),
 ('^IXIC','纳斯达克综合','americas',[-74,40.7],[10,5],None),
 ('^GSPTSE','加拿大 TSX','americas',[-79.4,43.7],[-75,-65],None),
 ('^FTSE','英国富时100','europe',[-0.12,51.5],[-100,-45],None),
 ('^GDAXI','德国 DAX','europe',[8.7,50.1],[20,-40],None),
 ('^FCHI','法国 CAC40','europe',[2.3,48.9],[-55,30],None),
 ('FTSEMIB.MI','意大利 MIB','europe',[9.2,45.5],[25,40],None),
 ('^KS11','韩国 KOSPI','asia',[127,37.5],[10,-60],None),
 ('^N225','日经225','asia',[139.7,35.7],[45,-10],None),
 ('000001.SS','上证指数','asia',[121.5,31.2],[-65,-18],None),
 ('399001.SZ','深证成指','asia',[114.1,22.5],[-110,10],None),
 ('^HSI','恒生指数','asia',[114.2,22.3],[-30,50],None),
 ('^TWII','台湾加权','asia',[121.5,25],[40,20],None),
 ('^STI','新加坡海峡','asia',[103.8,1.3],[0,60],None),
 ('^KLSE','马来西亚 KLCI','asia',[101.7,3.1],[-130,40],None),
 ('^AXJO','澳洲 ASX200','oceania',[151.2,-33.9],[-25,40],None),
]
GLOBAL_MARKETS=[dict(symbol=s,label=n,group='indices',region=r,coordinates=c,label_offset=o,etf=e,unit='点') for s,n,r,c,o,e in INDICES]
for group,rows in [
 ('index_futures',[('ES=F','标普500期货','点'),('NQ=F','纳指100期货','点'),('YM=F','道琼斯期货','点'),('RTY=F','罗素2000期货','点')]),
 ('commodities',[('CL=F','WTI 原油','$ / 桶'),('GC=F','黄金期货','$ / 盎司'),('SI=F','白银期货','$ / 盎司')]),
 ('fx',[('DX-Y.NYB','美元指数','点'),('EURUSD=X','欧元 / 美元','USD/EUR'),('GBPUSD=X','英镑 / 美元','USD/GBP'),('JPY=X','美元 / 日元','JPY/USD'),('CHF=X','美元 / 瑞郎','CHF/USD')]),
 ('bonds',[('^IRX','13周国库券贴现率','%'),('^FVX','美债5年收益率','%'),('^TNX','美债10年收益率','%'),('ZN=F','10年美债期货','点')]),
 ('crypto',[('BTC-USD','比特币','$'),('ETH-USD','以太坊','$'),('SOL-USD','Solana','$')]),
]:
 GLOBAL_MARKETS.extend(dict(symbol=s,label=n,group=group,unit=u,region=None,coordinates=None,label_offset=None,etf=None) for s,n,u in rows)
GLOBAL_SYMBOLS={r['symbol'] for r in GLOBAL_MARKETS}
