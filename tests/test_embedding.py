import json

import httpx
import numpy as np
import pytest

from app import embedding


@pytest.fixture
def cf_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "cloudflare")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc123")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")


def fake_client(calls: list, dim: int = embedding.DIMENSION) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((str(request.url), request.headers["authorization"], body))
        # 故意倒序回傳，確認程式依 index 排回原順序；值未正規化
        data = [{"index": i, "embedding": [float(i + 1)] + [0.0] * (dim - 1)} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": list(reversed(data))})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_backend_defaults_to_local(monkeypatch):
    monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
    assert embedding.backend() == "local"


def test_backend_rejects_unknown(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "openai")
    with pytest.raises(ValueError):
        embedding.backend()


def test_cloudflare_request_and_normalize(cf_env):
    calls = []
    vecs = embedding._cloudflare(["甲", "乙"], client=fake_client(calls))
    url, auth, body = calls[0]
    assert url == "https://api.cloudflare.com/client/v4/accounts/acc123/ai/v1/embeddings"
    assert auth == "Bearer test-token"
    assert body == {"model": "@cf/baai/bge-m3", "input": ["甲", "乙"]}
    assert vecs.shape == (2, 1024)
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0)


def test_cloudflare_batches(cf_env):
    calls = []
    texts = [str(i) for i in range(embedding.CLOUDFLARE_BATCH + 3)]
    vecs = embedding._cloudflare(texts, client=fake_client(calls))
    assert [len(c[2]["input"]) for c in calls] == [embedding.CLOUDFLARE_BATCH, 3]
    assert vecs.shape == (len(texts), 1024)


def test_cloudflare_wrong_dimension(cf_env):
    with pytest.raises(RuntimeError, match="維度"):
        embedding._cloudflare(["甲"], client=fake_client([], dim=768))


def test_cloudflare_requires_credentials(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
    with pytest.raises(RuntimeError, match="CLOUDFLARE_ACCOUNT_ID"):
        embedding._cloudflare(["甲"])


def test_cloudflare_http_error(cf_env):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(httpx.HTTPStatusError):
        embedding._cloudflare(["甲"], client=client)
