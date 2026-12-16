"""Build the pinned offline US-exchange name directory; never downloads or executes data.

Usage: .venv/bin/python scripts/build_finance_directory.py --source-dir DIR --output FILE
DIR contains source-profile.json and raw/ files from the inspected FinanceDatabase commit.
--dry-run validates and profiles without writing the directory or license.
"""
import argparse,collections,csv,hashlib,json,os,re,tempfile
from datetime import datetime,timezone
from pathlib import Path

COMMIT='7a441e3faa4df27a8e67c212c9db95e9e828a1b8'
EXCHANGES=('NMS','NGM','NCM','NYQ','ASE','PCX','BTS')
TICKER=re.compile(r'^[A-Z][A-Z0-9.-]{0,9}$')
EXPECTED={f'database/equities/{x}.csv' for x in EXCHANGES}|{f'database/etfs/{x}.csv' for x in EXCHANGES if x!='ASE'}

def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def atomic(path,body):
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
  tmp=Path(f.name);f.write(body)
 try:os.replace(tmp,path)
 finally:tmp.unlink(missing_ok=True)

def build(source):
 manifest=json.loads((source/'source-profile.json').read_text())
 if manifest['commit']!=COMMIT:raise ValueError('unexpected source commit')
 entries={x['path']:x for x in manifest['files']}
 if set(entries)!=EXPECTED|{'LICENSE'}:raise ValueError('unexpected source file set')
 counts=collections.Counter();records=[];seen=set();sources=[]
 for name in sorted(entries):
  path=source/'raw'/name.replace('/','__');body=path.read_bytes()
  if len(body)>10*1024*1024 or hashlib.sha256(body).hexdigest()!=entries[name]['sha256']:raise ValueError('source hash or size mismatch')
  if name=='LICENSE':continue
  asset='equity' if '/equities/' in name else 'etf';exchange=Path(name).stem
  with path.open(newline='') as f:
   reader=csv.DictReader(f)
   if not {'symbol','name','exchange','mic','currency','delisted'}<=set(reader.fieldnames or []):raise ValueError('source schema mismatch')
   n=0
   for row in reader:
    n+=1;counts['source_rows']+=1
    if row['exchange']!=exchange:raise ValueError('exchange/file mismatch')
    if row['delisted']!='False':counts['excluded_delisted' if row['delisted']=='True' else 'excluded_unknown_delisted']+=1;continue
    symbol=row['symbol'].strip();name_text=row['name'].strip()
    if not TICKER.fullmatch(symbol):counts['excluded_unsupported_symbol']+=1;continue
    if not name_text or len(name_text)>500:counts['excluded_invalid_name']+=1;continue
    key=(symbol,asset,exchange)
    if key in seen:raise ValueError('duplicate directory key')
    seen.add(key)
    currency=row['currency'].strip();mic=row['mic'].strip()
    records.append({'symbol':symbol,'name':name_text,'directory_asset_type':asset,'directory_exchange':exchange,'mic':mic or None,'currency':currency if re.fullmatch('[A-Z]{3}',currency) else None})
  sources.append({'path':name,'sha256':entries[name]['sha256'],'rows':n})
 records.sort(key=lambda r:(r['symbol'],r['directory_asset_type'],r['directory_exchange']))
 symbols=collections.Counter(r['symbol'] for r in records)
 counts.update({'exported_rows':len(records),'ambiguous_symbols':sum(n>1 for n in symbols.values())})
 metadata={'schema_version':'security-directory-v1','source':'FinanceDatabase pinned directory reference','repository':'https://github.com/JerBouma/FinanceDatabase','commit':COMMIT,'repository_commit_at':manifest['commit_at'],'source_retrieved_at':datetime.fromtimestamp(max((source/'raw'/n.replace('/','__')).stat().st_mtime for n in entries),timezone.utc).isoformat(),'built_at':datetime.now(timezone.utc).isoformat(),'source_as_of':None,'license':'MIT','license_file':'FINANCEDATABASE_LICENSE.txt','sources':sources,'counts':dict(counts),'grain':'symbol + directory_asset_type + directory_exchange','records_sha256':hashlib.sha256(encode(records)).hexdigest(),'limitations':['美国交易所分片目录参考，非完整证券主数据；目录delisted=False不证明当前可交易。','目录币种、分类与交易所代码不替代行情确认、发行人报告币种或实时权限。','不改本地研究身份；多条同代码候选不得自动合并或选择；未匹配不等于代码不存在。','来源记录更新时间未知，仓库提交时间与下载时间不充当证券记录的有效时点。']}
 return {'metadata':metadata,'records':records},(source/'raw'/'LICENSE').read_bytes()

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source-dir',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--dry-run',action='store_true');args=parser.parse_args()
 result,license_body=build(args.source_dir)
 if not args.dry_run:
  atomic(args.output,encode(result));atomic(args.output.parent/'FINANCEDATABASE_LICENSE.txt',license_body)
 print(json.dumps({'counts':result['metadata']['counts'],'bytes':len(encode(result)),'hash':result['metadata']['records_sha256'],'written':not args.dry_run,'examples':[r for r in result['records'] if r['symbol'] in ('AAPL','BABA','VTI','SPY','TSLL')]},ensure_ascii=False))
