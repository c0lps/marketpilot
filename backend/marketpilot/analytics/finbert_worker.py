"""Persistent JSON-line CPU worker; no broker or LLM credentials in its environment."""
import json
import sys
from .sentiment import FinBert


def main():
    model=FinBert()
    for line in sys.stdin:
        try:
            items=json.loads(line)
            if not isinstance(items,list): raise ValueError('items must be a list')
            result=model.score_sync(items)
        except Exception as exc:
            result={'status':'unavailable','reason':type(exc).__name__,'score':None,'items':[]}
        sys.stdout.write(json.dumps(result,allow_nan=False)+'\n')
        sys.stdout.flush()


if __name__=='__main__': main()
