"""Per-client proxy routing; never rewrite process environment to build a client."""
import ipaddress
from urllib.request import getproxies
import httpx


def client_options(local=False):
    return {'trust_env':not local}


def _proxy_routes(proxy_info):
    # Match HTTPX 0.28's environment precedence and patterns, but parse the
    # bracketed IPv6 exception locally. getproxies retains platform fallback
    # and urllib's lowercase/CGI policy; no credentials or proxy URLs are logged.
    routes={}
    for scheme in ('http','https','all'):
        value=proxy_info.get(scheme)
        if value:routes[scheme+'://']=value if '://' in value else 'http://'+value
    for raw in proxy_info.get('no','').split(','):
        host=raw.strip()
        if host=='*':return {}
        if not host:continue
        if host.startswith('[') and host.endswith(']'):host=host[1:-1]
        if '://' in host:pattern=host
        else:
            try:address=ipaddress.ip_address(host.split('/')[0])
            except ValueError:address=None
            if isinstance(address,ipaddress.IPv4Address):pattern='all://'+host
            elif isinstance(address,ipaddress.IPv6Address):pattern='all://['+host+']'
            elif host.lower()=='localhost':pattern='all://'+host
            else:pattern='all://*'+host
        routes[pattern]=None
    return routes


def external_client(**kwargs):
    # Native explicit proxy/transport/trust_env settings already avoid automatic
    # environment-proxy parsing. Delegate unchanged, including TLS env behavior.
    if not kwargs.get('trust_env',True) or kwargs.get('transport') is not None or kwargs.get('proxy') is not None:
        return httpx.AsyncClient(**kwargs)
    routes=_proxy_routes(dict(getproxies()))
    options={key:kwargs[key] for key in ('verify','cert','trust_env','http1','http2','limits') if key in kwargs}
    # An explicit base transport prevents HTTPX from reading proxy env again,
    # while trust_env=True on the transports still honors SSL_CERT_FILE/DIR.
    kwargs['transport']=httpx.AsyncHTTPTransport(**options)
    mounts={pattern:None if proxy is None else httpx.AsyncHTTPTransport(proxy=proxy,**options)
            for pattern,proxy in routes.items()}
    mounts.update(kwargs.get('mounts') or {})
    kwargs['mounts']=mounts
    return httpx.AsyncClient(**kwargs)
