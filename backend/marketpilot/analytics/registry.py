"""Validate a reviewed manifest against immutable hashes and real Vibe artifacts.
A manifest never supplies its own performance numbers. They are read from the run.
"""
import csv,hashlib,json,math
from pathlib import Path
from ..config import DATA,VIBE_DIR
from .strategies import strategy_fingerprint
REQUIRED=('annual_return','sharpe','sortino','max_drawdown','win_rate','profit_loss_ratio','avg_turnover')
def load_evidence(symbol,manifest=None,roots=None):
    manifest=manifest or DATA/'validated-runs.json'
    roots=roots or [DATA/'vibe/runs',VIBE_DIR/'state/runs']
    if not manifest.exists():return {},[]
    entries=json.loads(manifest.read_text()).get(symbol,{})
    valid={};rejected=[]
    for strategy,entry in entries.items():
        try:
            if not entry.get('reviewed') or entry.get('strategy_fingerprint')!=strategy_fingerprint(strategy):raise ValueError('strategy_changed_or_not_reviewed')
            run_id=entry['run_id']
            if not run_id.replace('_','').isalnum():raise ValueError('invalid_run_id')
            run=next((r/run_id for r in roots if (r/run_id).is_dir()),None)
            if run is None:raise ValueError('missing_run')
            config=json.loads((run/'config.json').read_text())
            if config.get('codes')!=[symbol+'.US'] or config.get('interval')!='1D':raise ValueError('ticker_or_interval_mismatch')
            for file,key in [('code/signal_engine.py','code_sha256'),('config.json','config_sha256'),('artifacts/metrics.csv','metrics_sha256'),('artifacts/validation.json','validation_sha256')]:
                if hashlib.sha256((run/file).read_bytes()).hexdigest()!=entry.get(key):raise ValueError('artifact_changed')
            with (run/'artifacts/metrics.csv').open() as f:raw=next(csv.DictReader(f))
            metrics={k:float(raw[k]) for k in REQUIRED}
            if not all(math.isfinite(v) for v in metrics.values()):raise ValueError('nonfinite_metrics')
            validation=json.loads((run/'artifacts/validation.json').read_text());wf=validation.get('walk_forward')
            if not wf or not wf.get('windows'):raise ValueError('missing_walk_forward')
            valid[strategy]={'run_id':run_id,'validated':True,'metrics':metrics,'walk_forward':wf,'config':config,'artifact':str(run/'artifacts/metrics.csv'),'review_note':entry.get('review_note'),'strategy_fingerprint':entry['strategy_fingerprint']}
        except (ValueError,KeyError,OSError,StopIteration) as exc:rejected.append({'strategy':strategy,'reason':str(exc)})
    return valid,rejected
