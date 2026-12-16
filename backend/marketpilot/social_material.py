"""Pure, network-free admission helpers for manual X/Reddit post excerpts.

The user has no X/Reddit platform API access, so this module only recognizes a
pasted public post URL and derives a stable identity. It never resolves
redirects, fetches pages, reads credentials from the URL, or invents any
publication time, author, engagement or verification value.
"""
import hashlib,re
from urllib.parse import urlparse,parse_qsl

VERSION='social-post:v1'
MAX_URL_LENGTH=2000
SOCIAL_HOSTS={'x.com':'x','www.x.com':'x','twitter.com':'x','www.twitter.com':'x',
              'reddit.com':'reddit','www.reddit.com':'reddit','old.reddit.com':'reddit',
              'np.reddit.com':'reddit','redd.it':'reddit'}
CREDENTIAL_QUERY_KEYS=frozenset({'token','access_token','api_key','apikey','password','signature',
                                 'authorization','oauth_token','session','sessionid','auth','key',
                                 'jwt','bearer'})
_X_ID=re.compile(r'[0-9]{1,25}')
_X_HANDLE=re.compile(r'[A-Za-z0-9_]{1,15}')
_MEDIA_INDEX=re.compile(r'\d{1,3}')
_REDDIT_ID=re.compile(r'[A-Za-z0-9]{3,16}')
_REDDIT_SUB=re.compile(r'[A-Za-z0-9_]{2,50}')
_REDDIT_SLUG=re.compile(r'[A-Za-z0-9_]{1,300}')
CONTROL_OR_SPACE=re.compile(r'[\x00-\x20\x7f]')


def _invalid(message='贴文链接格式无效'):
    raise ValueError(message)


def _segments(raw_path):
    path=raw_path or '/'
    if len(path)>1 and path.endswith('/'):path=path[:-1]
    pieces=path.split('/')
    if not pieces or pieces[0]!='':_invalid()
    segments=pieces[1:]
    if any(not segment for segment in segments):_invalid()
    return segments


def _x_post_id(segments):
    if len(segments)>=4 and segments[0]=='i' and segments[1]=='web' and segments[2]=='status':
        identifier=segments[3];rest=segments[4:]
    elif len(segments)>=3 and segments[0]=='i' and segments[1]=='status':
        identifier=segments[2];rest=segments[3:]
    elif len(segments)>=3 and _X_HANDLE.fullmatch(segments[0]) and segments[1]=='status':
        identifier=segments[2];rest=segments[3:]
    else:
        _invalid()
    if rest:
        if len(rest)!=2 or rest[0] not in ('photo','video') or not _MEDIA_INDEX.fullmatch(rest[1]):
            _invalid()
    if not _X_ID.fullmatch(identifier):_invalid()
    normalized=identifier.lstrip('0')
    if not normalized:_invalid()
    return normalized


def _reddit_post_id(segments,host):
    identifier=None
    if host=='redd.it' and len(segments)==1:
        identifier=segments[0]
    elif len(segments)==2 and segments[0]=='comments':
        identifier=segments[1]
    elif len(segments)==3 and segments[0]=='comments' and _REDDIT_SLUG.fullmatch(segments[2]):
        identifier=segments[1]
    elif len(segments) in (4,5) and segments[0]=='r' and _REDDIT_SUB.fullmatch(segments[1]) and segments[2]=='comments':
        if len(segments)==5 and not _REDDIT_SLUG.fullmatch(segments[4]):_invalid()
        identifier=segments[3]
    if not identifier or not _REDDIT_ID.fullmatch(identifier):_invalid()
    return identifier.lower()


def social_post_descriptor(url):
    """Return a descriptor for a supported public X/Reddit post URL.

    A non-social host returns ``None`` so callers keep their existing official
    link validation. A recognized social host with an unsupported scheme,
    port, credentials, query parameter or path raises a safe ``ValueError``
    that never echoes the input URL, query or text.
    """
    if not isinstance(url,str) or not url:_invalid()
    if len(url)>MAX_URL_LENGTH:_invalid()
    if CONTROL_OR_SPACE.search(url) or '\\' in url:_invalid()
    try:
        parsed=urlparse(url);host=parsed.hostname;port=parsed.port
    except ValueError:
        _invalid('贴文链接无法解析')
    if host not in SOCIAL_HOSTS:return None
    platform=SOCIAL_HOSTS[host]
    if parsed.scheme!='https':_invalid('仅支持 HTTPS 公开贴文链接')
    if parsed.username or parsed.password:_invalid('不接收带凭据的贴文链接')
    if port not in (None,443):_invalid('贴文链接端口不受支持')
    if any(key.strip().casefold() in CREDENTIAL_QUERY_KEYS for key,_ in parse_qsl(parsed.query,keep_blank_values=True)):
        _invalid('不接收带凭据的贴文链接')
    segments=_segments(parsed.path)
    post_id=_x_post_id(segments) if platform=='x' else _reddit_post_id(segments,host)
    canonical=('https://x.com/i/status/'+post_id if platform=='x'
               else 'https://www.reddit.com/comments/'+post_id)
    return {'source_platform':platform,'post_id':post_id,'canonical_url':canonical,
            'collection_mode':'user_excerpt','evidence_kind':'social_post_excerpt',
            'independent_confirmation':False,
            'supplied_host':host,'supplied_path':parsed.path or '/'}


def social_source_name(platform):
    return '用户提供的 '+('X' if platform=='x' else 'Reddit')+' 帖文摘录'


def social_document_scope(platform):
    return social_source_name(platform)+'：待核实的社交说法/观点；发布者身份尚未独立核验，不能当作已核实的发行人事实'


def post_identity(symbol,descriptor):
    """Stable 24-hex identity for one post as imported for one target symbol.

    The symbol is part of the digest, so the same post imported for a different
    target cannot overwrite another target's stored excerpt or event.
    """
    raw='|'.join((VERSION,str(symbol),str(descriptor['source_platform']),str(descriptor['post_id'])))
    digest=hashlib.sha256(raw.encode()).hexdigest()[:24]
    return {'id':digest,'event_id':digest}
