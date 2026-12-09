from datetime import datetime, timezone

from app.services.volc_sign import sign_request


TS = datetime(2026, 12, 5, 3, 4, 5, tzinfo=timezone.utc)


def sign(**overrides):
    kwargs = {
        "method": "POST",
        "host": "visual.volcengineapi.com",
        "path": "/",
        "query": {"Action": "CVSubmitTask", "Version": "2022-08-31"},
        "body": b'{"req_key":"realman_avatar_creation_task"}',
        "access_key": "AK-test",
        "secret_key": "SK-test",
        "region": "cn-north-1",
        "service": "visual",
        "timestamp": TS,
    }
    kwargs.update(overrides)
    return sign_request(**kwargs)


def test_headers_shape_and_scope():
    headers = sign()
    assert headers["X-Date"] == "20261205T030405Z"
    auth = headers["Authorization"]
    assert auth.startswith("HMAC-SHA256 Credential=AK-test/20261205/cn-north-1/visual/request, ")
    assert "SignedHeaders=content-type;host;x-date" in auth
    assert "Signature=" in auth


def test_signature_is_deterministic():
    assert sign()["Authorization"] == sign()["Authorization"]


def test_body_changes_signature():
    assert sign(body=b'{"a":1}')["Authorization"] != sign(body=b'{"a":2}')["Authorization"]


def test_secret_and_access_key_changes_signature():
    assert sign(secret_key="other")["Authorization"] != sign()["Authorization"]
    # AK 出现在 Credential 中，更换后整串不同
    assert sign(access_key="AK-other")["Authorization"] != sign()["Authorization"]


def test_query_order_irrelevant():
    first = sign(query={"Action": "CVGetResult", "Version": "2022-08-31"})
    second = sign(query={"Version": "2022-08-31", "Action": "CVGetResult"})
    assert first["Authorization"] == second["Authorization"]


def test_query_changes_signature():
    other = sign(query={"Action": "CVGetResult", "Version": "2022-08-31"})
    assert other["Authorization"] != sign()["Authorization"]
