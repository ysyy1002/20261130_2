import pytest
from fastapi.testclient import TestClient

from app.main import app, store


@pytest.fixture
def client():
    store.reset()
    return TestClient(app)


@pytest.fixture
def make_book(client):
    def _make(title="어린 왕자", author="생텍쥐페리"):
        res = client.post("/books", json={"title": title, "author": author})
        assert res.status_code == 201
        return res.json()

    return _make


def assert_error(res, status, code):
    assert res.status_code == status
    body = res.json()
    assert set(body) == {"code", "message"}
    assert body["code"] == code
