"""Inspect a local observation archive; restore/reconcile only with --apply."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from marketpilot.config import DATA
from marketpilot.observation_archives import inspect_archive,read_operations


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',nargs='?',type=Path)
    parser.add_argument('--data-dir',type=Path,default=DATA)
    parser.add_argument('--pending',action='store_true',help='Read pending operation metadata only')
    parser.add_argument('--reconcile',metavar='OPERATION_ID',help='Inspect/replay an accepted cross-store operation')
    parser.add_argument('--apply',action='store_true',help='Explicitly restore/replay after preview')
    args=parser.parse_args()
    if sum((args.archive is not None,args.pending,args.reconcile is not None))!=1:parser.error('Choose an archive, --pending, or --reconcile ID')
    if args.pending and args.apply:parser.error('--pending is read-only')
    try:
        if args.pending:result={'mode':'pending',**read_operations(args.data_dir)}
        elif args.reconcile:
            rows=read_operations(args.data_dir,args.reconcile)['operations']
            if not rows:raise ValueError('Unknown archive operation')
            record=rows[0];info=inspect_archive(args.data_dir,args.data_dir/'archives'/record['filename'])
            if info['fingerprint']!=record['fingerprint']:raise ValueError('Archive changed after operation was accepted')
            if args.apply:
                from marketpilot.storage import Store
                result={'mode':'reconcile',**Store(args.data_dir).reconcile_archive_operation(args.reconcile)}
            else:result={'mode':'reconcile_preview','operation':record,'archive':info}
        else:
            info=inspect_archive(args.data_dir,args.archive)
            if args.apply:
                from marketpilot.storage import Store
                result={'mode':'restore','restored':Store(args.data_dir).restore_archive(args.archive),'archive':info}
            else:result={'mode':'preview','archive':info,'database_conflicts':'checked before apply, not during file preview'}
        print(json.dumps(result,ensure_ascii=False));return 0
    except Exception as exc:
        result={'status':'failed_or_pending','error_type':type(exc).__name__,'hint':'Original archive retained; use --pending to inspect accepted operations.'}
        if isinstance(exc,ValueError):result['message']=str(exc)[:160]
        print(json.dumps(result,ensure_ascii=False));return 1

if __name__=='__main__':raise SystemExit(main())
