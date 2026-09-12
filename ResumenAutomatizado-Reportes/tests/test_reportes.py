import pytest
from sqlmodel import select

from app.infrastructure.db.models import Extraccion, Reporte

pytestmark = [pytest.mark.api, pytest.mark.db]


def test_upload_pdf_returns_201(client, pdf_bytes):
    response = client.post(
        "/reportes",
        files={"file": ("reporte_febrero_2025.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["nombre_archivo"] == "reporte_febrero_2025.pdf"


def test_upload_pdf_creates_db_record(client, test_session, pdf_bytes):
    response = client.post(
        "/reportes",
        files={"file": ("reporte_febrero_2025.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201
    reportes = test_session.exec(select(Reporte)).all()
    assert len(reportes) == 1
    assert reportes[0].nombre_archivo == "reporte_febrero_2025.pdf"


def test_list_reportes_returns_list(client, test_session, mock_reporte_data):
    test_session.add(Reporte(**mock_reporte_data))
    test_session.commit()

    response = client.get("/reportes")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) == 1
    assert body[0]["periodo"] == "2025-02"


def test_get_reporte_by_id(client, test_session, mock_reporte_data):
    reporte = Reporte(**mock_reporte_data)
    test_session.add(reporte)
    test_session.commit()
    test_session.refresh(reporte)

    response = client.get(f"/reportes/{reporte.id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == reporte.id
    assert body["hash_archivo"] == mock_reporte_data["hash_archivo"]


def test_get_reporte_not_found_returns_404(client):
    response = client.get("/reportes/9999")
    assert response.status_code == 404


def test_get_reporte_extraccion(client, test_session, mock_reporte_data):
    reporte = Reporte(**mock_reporte_data)
    test_session.add(reporte)
    test_session.commit()
    test_session.refresh(reporte)

    extraccion = Extraccion(
        reporte_id=reporte.id,
        datos_extraidos={"text": "datos extraidos de prueba"},
        confianza_ocr=0.92,
        tiempo_procesamiento=1.15,
    )
    test_session.add(extraccion)
    test_session.commit()

    response = client.get(f"/reportes/{reporte.id}/extraccion")
    assert response.status_code == 200
    body = response.json()
    assert body["reporte_id"] == reporte.id
    assert body["datos_extraidos"]["text"] == "datos extraidos de prueba"


def test_upload_invalid_file_returns_error(client, pdf_bytes):
    response = client.post(
        "/reportes",
        files={"file": ("notas.txt", b"texto plano", "text/plain")},
    )
    assert response.status_code == 400


def test_upload_invalid_pdf_content_returns_error(client):
    response = client.post(
        "/reportes",
        files={"file": ("falso.pdf", b"esto no es un pdf", "application/pdf")},
    )
    assert response.status_code == 400


def test_upload_deduplicates_by_hash(client, test_session, pdf_bytes):
    files = {"file": ("reporte_febrero_2025.pdf", pdf_bytes, "application/pdf")}

    first = client.post("/reportes", files=files)
    assert first.status_code == 201

    second = client.post("/reportes", files=files)
    assert second.status_code == 409

    reportes = test_session.exec(select(Reporte)).all()
    assert len(reportes) == 1