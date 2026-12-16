from datetime import datetime, timezone
from typing import Any, Literal
import re
from pydantic import BaseModel, Field

def now(): return datetime.now(timezone.utc).isoformat()
def ticker(value):
    value = value.strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,9}', value):
        raise ValueError('Invalid US ticker')
    return value

def envelope(data: Any, source: str, delay: str = 'unknown', status='ok', timestamp=None, **extra):
    return dict(data=data, timestamp=timestamp or now(), retrieved_at=now(), source=source,
                delay=delay, delay_level=('stale' if status=='stale' else 'historical' if 'historical' in delay else 'delayed' if '15 minutes' in delay else 'unknown'), status=status, **extra)

class Signal(BaseModel):
    strategy: str
    action: Literal['BUY','HOLD','SELL'] = 'HOLD'
    confidence: float = Field(default=0, ge=0, le=1)
    entry_low: float | None = None
    entry_high: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    size_pct: float = 0
    horizon: str = '5–20 trading days'
    rationale: str
    evidence: list[dict] = Field(default_factory=list)
    validation: str = 'unvalidated'
    backtest_run: str | None = None

class SummaryPoint(BaseModel):
    text: str
    kind: Literal['fact','inference']
    news_ids: list[str]
class NewsSummary(BaseModel):
    points: list[SummaryPoint]
    bullish: list[str]
    bearish: list[str]
    impact: Literal['low','medium','high','unknown']
    horizon: str
    confidence: float = Field(ge=0, le=1)

class ResearchAnswer(BaseModel):
    answer: str
    facts: list[str]
    inferences: list[str]
    limitations: list[str]
