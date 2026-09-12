import pytest
from pathlib import Path
from sqlmodel import select

from app.infrastructure.db.models import Extraccion, Reporte
from app.infrastructure.api.routers.reportes import UPLOAD_DIR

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


def test_reprocesar_reporte_actualiza_extraccion(
    client, test_session, pdf_bytes, monkeypatch
):
    files = {"file": ("reporte_febrero_2025.pdf", pdf_bytes, "application/pdf")}
    creado = client.post("/reportes", files=files)
    assert creado.status_code == 201
    reporte_id = creado.json()["reporte_id"]

    reporte = test_session.get(Reporte, reporte_id)
    pdf_guardado = UPLOAD_DIR / f"{reporte.hash_archivo}.pdf"

    try:
        resp = client.post(f"/reportes/{reporte_id}/reprocesar")
        assert resp.status_code == 200
        body = resp.json()
        assert body["estado_procesamiento"] == "completado"
        assert body["confianza_ocr"] is not None

        extracciones = test_session.exec(
            select(Extraccion).where(Extraccion.reporte_id == reporte_id)
        ).all()
        assert len(extracciones) == 1
        assert "metodo" in extracciones[0].datos_extraidos
        assert pdf_guardado.exists()
    finally:
        pdf_guardado.unlink(missing_ok=True)


def test_reprocesar_reporte_inexistente_404(client):
    resp = client.post("/reportes/9999/reprocesar")
    assert resp.status_code == 404


def test_reprocesar_sin_pdf_almacenado_404(client, test_session, mock_reporte_data):
    from app.infrastructure.db.models import Reporte

    reporte = Reporte(**mock_reporte_data)
    test_session.add(reporte)
    test_session.commit()
    test_session.refresh(reporte)

    resp = client.post(f"/reportes/{reporte.id}/reprocesar")
    assert resp.status_code == 404


def test_subir_lote_reporta_errores_por_archivo(client, pdf_bytes):
    resp = client.post(
        "/reportes/lote",
        files=[
            ("files", ("ok.pdf", pdf_bytes, "application/pdf")),
            ("files", ("roto.pdf", b"esto no es un pdf", "application/pdf")),
        ],
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["procesados"] == 1
    assert len(body["reportes"]) == 1
    assert len(body["errores"]) == 1
    assert body["errores"][0]["archivo"] == "roto.pdf"
    assert "error" in body["errores"][0]


def test_subir_reporte_excede_tamano_400(client, pdf_bytes, monkeypatch):
    from app.infrastructure.api.routers.reportes import settings

    monkeypatch.setattr(settings, "MAX_PDF_SIZE_MB", 0)

    resp = client.post(
        "/reportes",
        files={"file": ("grande.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 400
    assert "tamaño máximo" in resp.json()["detail"]


def test_subir_reporte_ruta_trayecto_se_sanitiza(client, test_session, pdf_bytes):
    resp = client.post(
        "/reportes",
        files={"file": ("../fuera/ruta.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 201
    assert resp.json()["nombre_archivo"] == "ruta.pdf"