import base64
import json

import pytest
from nacl import public

from wcs import ghadmin


def test_save_secret_seals_with_repo_key():
    sk = public.PrivateKey.generate()
    pk_b64 = base64.b64encode(bytes(sk.public_key)).decode()
    calls = []

    def req(method, url, headers=None, data=None, timeout=120):
        calls.append((method, url))
        assert headers["Authorization"] == "Bearer T"
        if url.endswith("/actions/secrets/public-key"):
            return 200, {}, json.dumps({"key": pk_b64, "key_id": "k1"}).encode()
        if url.endswith("/actions/secrets/TT_REFRESH_TOKEN") and method == "PUT":
            body = json.loads(data)
            plain = public.SealedBox(sk).decrypt(base64.b64decode(body["encrypted_value"])).decode()
            assert plain == "new-token" and body["key_id"] == "k1"
            return 204, {}, b""
        raise AssertionError(url)

    assert ghadmin.save_secret("me/repo", "TT_REFRESH_TOKEN", "new-token", "T", req)
    with pytest.raises(ghadmin.AdminError, match="GH_ADMIN_TOKEN"):
        ghadmin.save_secret("me/repo", "X", "v", "", req)


def test_save_report_goes_to_private_repo():
    calls = []

    def req(method, url, headers=None, data=None, timeout=120):
        calls.append((method, url))
        if method == "GET":
            return 404, {}, b"{}"
        if "/contents/" in url:
            assert json.loads(data)["content"]
            return 201, {}, b"{}"
        if url.endswith("/issues"):
            assert json.loads(data)["title"] == "Weekly report"
            return 201, {}, b'{"html_url": "https://github.com/me/wealthcode-reports/issues/1"}'
        raise AssertionError(url)

    env = {"GH_ADMIN_TOKEN": "T", "GITHUB_REPOSITORY": "me/wealthcode-shorts"}
    url = ghadmin.save_report("# Weekly report\n\nhi", "reports/2026-12-01.md", env, req)
    assert url.endswith("/issues/1")
    assert calls[1][1] == "https://api.github.com/repos/me/wealthcode-reports/contents/reports/2026-12-01.md"
    assert ghadmin.save_report("# x", "r.md", {}, req) is None
