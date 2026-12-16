import pytest
from marketpilot.public_document_policy import (
    CREDENTIAL_QUERY_KEYS, INVALID_DOCUMENT_PATH, INVALID_DOCUMENT_URL,
    ISSUER_DOCUMENT_RULES, MAX_DOCUMENT_URL_LENGTH, RESTRICTED_DOCUMENT_HOST,
    validate_public_document_url,
)
from marketpilot.news_intelligence import ALLOWED_HOSTS, public_document_url

APPLE_PDF = 'https://www.apple.com/newsroom/pdfs/fy2025-q4/FY25_Q4_Consolidated_Financial_Statements.pdf'
LEGACY_URLS = [
    'https://ir.tesla.com/press',
    'https://www.tesla.com/2025-q3-update',
    'https://nvidianews.nvidia.com/news/nvidia-announces-financial-results',
    'https://investor.nvidia.com/financial-info/quarterly-results',
    'https://www.federalreserve.gov/newsevents/pressreleases/monetary20251001a.htm',
    'https://www.bls.gov/news.release/empsit.nr0.htm',
    'https://www.bea.gov/news/2025/gross-domestic-product-3rd-quarter-2025-advance-estimate',
    'https://feeds.bbci.co.uk/news/business/rss.xml',
    'https://feeds.finance.yahoo.com/rss/2.0/headline?s=AAPL',
    'https://news.google.com/rss/search?q=AAPL',
    'https://www.census.gov/retail/index.html',
]
VALID = [APPLE_PDF,
         'https://assets-ir.tesla.com/',
         'https://assets-ir.tesla.com/2025-q3/tsla-20250930-gen.pdf',
         'https://digitalassets.tesla.com/tesla-contents/image/upload/IR/TSLA-Q1-2025-Update.pdf'] + LEGACY_URLS
INVALID = [
    'http://www.apple.com/newsroom/pdfs/fy2025-q4/x.pdf',
    'https://news.apple.com/newsroom/pdfs/x.pdf',
    'https://www.apple.com.evil.com/newsroom/pdfs/x.pdf',
    'https://evilwww.apple.com/newsroom/pdfs/x.pdf',
    'https://ir.tesla.com.evil.com/press',
    'https://assets-ir.tesla.com@evil.com/x.pdf',
    'https://evil.com/?assets-ir.tesla.com/x.pdf',
    'https://localhost/x.pdf',
    'https://127.0.0.1/x.pdf',
    'https://[::1]/x.pdf',
    'https://www.apple.com:444/newsroom/pdfs/x.pdf',
    'https://www.apple.com:abc/newsroom/pdfs/x.pdf',
    'https://www.apple.com:0/newsroom/pdfs/x.pdf',
    'https://www.apple.com/newsroom/pdfs',
    'https://www.apple.com/newsroom/pdfsevil/x.pdf',
    'https://www.apple.com/shop/pdfs/x.pdf',
    'https://www.apple.com/newsroom/pdfs/../admin/x.pdf',
    'https://www.apple.com/newsroom/pdfs/%2e%2e/admin/x.pdf',
    'https://www.apple.com/newsroom/pdfs/%252e%252e/admin/x.pdf',
    'https://www.apple.com/newsroom/pdfs%2f..%2fadmin/x.pdf',
    'https://www.apple.com/newsroom/pdfs/x%0d%0aSet-Cookie:y',
    'https://www.apple.com/newsroom/pdfs/x\\y.pdf',
    'https://www.apple.com/newsroom/pdfs/x y.pdf',
    'https://www.apple.com/newsroom/pdfs/x\x7fy.pdf',
    'https://www.apple.com/newsroom/pdfs/x\x01y.pdf',
    'https://cdn-dynmedia-1.microsoft.com/is/content/other-tenant/2025_AnnualReport.docx',
    'ftp://www.apple.com/newsroom/pdfs/x.pdf',
]


def test_valid_issuer_and_legacy_urls_pass_through_unchanged():
    for url in VALID:
        assert validate_public_document_url(url, ALLOWED_HOSTS) == url


def test_case_port_query_and_fragment_variants_accepted():
    for url in ['HTTPS://WWW.APPLE.COM/newsroom/pdfs/FY25_Q4.pdf',
                'https://www.apple.com:443/newsroom/pdfs/x.pdf',
                'https://www.apple.com/newsroom/pdfs/FY25%20Q4.pdf',
                'https://www.apple.com/newsroom/pdfs/x.pdf?utm_source=ir&page=3#page=2',
                'https://www.apple.com/newsroom/pdfs/%E8%B4%A2%E6%8A%A5.pdf']:
        assert validate_public_document_url(url, ALLOWED_HOSTS) == url


@pytest.mark.parametrize('url', INVALID)
def test_rejects_unverified_hosts_and_unsafe_urls(url):
    with pytest.raises(ValueError):
        validate_public_document_url(url, ALLOWED_HOSTS)


@pytest.mark.parametrize('key', ['token', 'ToKen', 'to%6ben', 'api_key', 'apikey',
                                 'password', 'signature', 'authorization', 'client_secret',
                                 'refresh_token', 'id_token', 'auth_token', 'session_token',
                                 'sig', 'x-amz-signature', 'x-amz-credential',
                                 'x-goog-signature', 'x-api-key'])
def test_credential_query_keys_rejected_without_echo(key):
    url = APPLE_PDF + '?' + key + '=SECRETVALUE'
    with pytest.raises(ValueError) as excinfo:
        validate_public_document_url(url, ALLOWED_HOSTS)
    assert 'SECRETVALUE' not in str(excinfo.value) and 'apple' not in str(excinfo.value)


def test_credential_fragment_and_userinfo_rejected():
    with pytest.raises(ValueError):
        validate_public_document_url(APPLE_PDF + '#access_token=x', ALLOWED_HOSTS)
    with pytest.raises(ValueError):
        validate_public_document_url('https://www.apple.com@evil.com/newsroom/pdfs/x.pdf', ALLOWED_HOSTS)


@pytest.mark.parametrize('bad', [None, 1, b'https://www.apple.com/', '', 'https://www.apple.com' + 'a' * MAX_DOCUMENT_URL_LENGTH])
def test_non_string_empty_and_overlong_rejected(bad):
    with pytest.raises(ValueError):
        validate_public_document_url(bad, ALLOWED_HOSTS)


def test_error_messages_are_fixed_constants():
    for url, expected in [('https://cdn-dynmedia-1.microsoft.com/x.docx', INVALID_DOCUMENT_PATH),
                          ('https://www.apple.com/newsroom/pdfsevil/x.pdf', INVALID_DOCUMENT_PATH),
                          ('https://www.apple.com/newsroom/pdfs/x.pdf?token=x', '不接收带凭据的材料链接'),
                          ('', INVALID_DOCUMENT_URL)]:
        with pytest.raises(ValueError) as excinfo:
            validate_public_document_url(url, ALLOWED_HOSTS)
        assert str(excinfo.value) == expected


def test_rule_table_and_legacy_hosts_unchanged():
    assert len(ALLOWED_HOSTS) == 11
    assert ALLOWED_HOSTS == {'ir.tesla.com', 'www.tesla.com', 'nvidianews.nvidia.com',
                             'investor.nvidia.com', 'www.federalreserve.gov', 'www.bls.gov',
                             'www.bea.gov', 'feeds.bbci.co.uk', 'feeds.finance.yahoo.com',
                             'news.google.com', 'www.census.gov'}
    assert set(ISSUER_DOCUMENT_RULES) == {'www.apple.com', 'assets-ir.tesla.com', 'digitalassets.tesla.com', 'cdn-dynmedia-1.microsoft.com'}
    assert ISSUER_DOCUMENT_RULES['www.apple.com']['path_prefix'] == '/newsroom/pdfs/'
    assert not {'x.com', 'bloomberg.com', 'q4cdn.com'} & set(ISSUER_DOCUMENT_RULES)


def test_legacy_six_credential_keys_still_blocked():
    for key in ('token', 'access_token', 'api_key', 'apikey', 'password', 'signature', 'authorization'):
        with pytest.raises(ValueError):
            public_document_url('https://ir.tesla.com/press?' + key + '=x')


def test_wrapper_returns_raw_value_and_shares_policy():
    for url in VALID:
        assert public_document_url(url) == url
    assert public_document_url(APPLE_PDF) is APPLE_PDF
    for url in ['https://x.com/i/status/123', 'https://www.apple.com/newsroom/pdfs/../x.pdf', 'http://ir.tesla.com/press']:
        with pytest.raises(ValueError):
            public_document_url(url)


def test_unverified_shared_domains_stay_closed():
    for url in ['https://q4cdn.com/x.pdf',
                'https://s201.q4cdn.com/ir/x.pdf',
                'https://cdn-dynmedia-1.microsoft.com.evil.example/is/content/microsoftcorp/report.docx',
                'https://www.microsoft.com/annual-report.docx']:
        with pytest.raises(ValueError) as excinfo:
            validate_public_document_url(url, ALLOWED_HOSTS)
        assert str(excinfo.value) == RESTRICTED_DOCUMENT_HOST


def test_credential_key_set_includes_social_and_extra():
    assert {'token', 'access_token', 'api_key', 'apikey', 'password', 'signature',
            'authorization'} <= set(CREDENTIAL_QUERY_KEYS)
    assert {'client_secret', 'sig', 'x-amz-signature', 'x-api-key'} <= set(CREDENTIAL_QUERY_KEYS)

# Independent prefix/fragment boundaries beyond the implementation brief.
@pytest.mark.parametrize('url',[
 'https://www.apple.com/newsroom/pdfs/report.pdf#?access_token=do-not-echo',
 'https://www.apple.com/newsroom/pdfs/report.pdf#route?token=do-not-echo',
 'https://www.apple.com/newsroom/pdfs/..;ignored/retail.pdf',
 'https://www.apple.com/newsroom/pdfs/%2e%2e%3bignored/retail.pdf',
])
def test_issuer_path_parameters_and_fragment_credentials_are_not_admitted(url):
    from marketpilot.news_intelligence import public_document_url
    with pytest.raises(ValueError) as caught:
        public_document_url(url)
    assert 'do-not-echo' not in str(caught.value)

def test_verified_microsoft_tenant_is_exact_and_not_another_tenant():
    url='https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/2025_AnnualReport.docx'
    assert public_document_url(url)==url
    with pytest.raises(ValueError):public_document_url(url.replace('/microsoftcorp/','/other-tenant/'))
