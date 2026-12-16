#!/usr/bin/env python3
"""Preview/compact recoverable news revisions or restore an exact local archive."""
import argparse,json
from pathlib import Path
from marketpilot.storage import Store

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');parser.add_argument('--restore',type=Path)
    args=parser.parse_args();store=Store();store.init_news_intelligence()
    if args.restore:print(json.dumps({'restored':store.restore_news_revisions(args.restore)}));return
    rows=store.revision_archive_candidates()
    print(json.dumps({'mode':'archive' if args.apply else 'preview','candidates':len(rows),'item_count':len({r[1] for r in rows})}))
    if args.apply:print(json.dumps({'archived':store.archive_news_revisions()}))

if __name__=='__main__':main()
