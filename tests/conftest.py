"""Deterministic proxy parsing without disabling approved external proxies."""
import os,pytest
@pytest.fixture(autouse=True)
def valid_no_proxy(monkeypatch):
    for key in ('NO_PROXY','no_proxy'):
        value=os.getenv(key)
        if value:monkeypatch.setenv(key,','.join(part.strip()[1:-1] if part.strip().startswith('[') and part.strip().endswith(']') else part.strip() for part in value.split(',')))
