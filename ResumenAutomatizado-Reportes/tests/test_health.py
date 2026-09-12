import pytest

from app.config import settings

pytestmark = pytest.mark.api


def test_health_endpoint_returns_200(client):
    response = client.get("/health")
    assert response.status_code == 200


def test_health_returns_service_name(client):
    response = client.get("/health")
    body = response.json()
    assert "service" in body
    assert body["service"]
    assert "reportes" in body["service"]


def test_health_includes_model_info(client):
    response = client.get("/health")
    body = response.json()
    assert "modelo" in body
    assert body["modelo"] == settings.MODELO_NOMBRE
    assert "stage" in body
    assert body["stage"] == settings.MODELO_STAGE