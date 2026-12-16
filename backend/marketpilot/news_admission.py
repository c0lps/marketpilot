"""Reject identifiable utility pages without pretending to verify news facts."""
import re,threading
from collections import OrderedDict
from urllib.parse import urlparse

# 准入判定只依赖 title/url，属纯文本规则；缓存精确的原始 title+url 键以便
# 重复扫描时省掉正则。键为不可变字符串，值为不可变 str/None，不缓存 item
# 字典或任何调用方可变对象。超长或非字符串输入直接走原逻辑，避免缓存被
# 超大字符串撑大；条目数上限固定，模块重载后自然清空。
CACHE_LIMIT=4096
MAX_CACHED_TITLE=1000
MAX_CACHED_URL=2048
_CACHE=OrderedDict()
_LOCK=threading.Lock()


def _rejection(title,url):
    title=re.sub(r'\s+', ' ', title or '').strip()
    path=urlparse(url or '').path.lower()
    if path.startswith('/quote/') or path.startswith('/symbols/'):
        return 'quotation_or_chart_page'
    if re.search(r'interactive\s+stock\s+chart|historical\s+(?:stock\s+)?(?:prices|data)\s*(?:[-|]|$)', title, re.I):
        return 'quotation_or_chart_page'
    if re.search(r'\b(?:stock quote|options? chain)\s*(?:[-|]|$)|\bstock price,?\s+news,?\s+quote', title, re.I):
        return 'quotation_or_chart_page'
    if re.search(r'\b(?:convert|conversion|exchange rate)\b', title, re.I) and re.search(r'\b(?:tokenized|ETF|USD|EUR|USDT)\b', title, re.I):
        return 'conversion_page'
    if re.search(r'\btokenized\b.*\bto\s+(?:USD|EUR|USDT|GBP)\b', title, re.I):
        return 'conversion_page'
    return None


def rejection_reason(item):
    title=item.get('title');url=item.get('url')
    # 异常类型（非字符串）或超长输入保持原有行为与异常，不进缓存。
    if (isinstance(title,str) and isinstance(url,str)
        and len(title)<=MAX_CACHED_TITLE and len(url)<=MAX_CACHED_URL):
        key=(title,url)
        with _LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key);return _CACHE[key]
        reason=_rejection(title,url)
        with _LOCK:
            _CACHE[key]=reason
            if len(_CACHE)>CACHE_LIMIT:_CACHE.popitem(last=False)
        return reason
    return _rejection(title,url)
