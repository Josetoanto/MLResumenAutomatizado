from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import select

from app.infrastructure.api.routers import reportes, informes_ia
from app.infrastructure.db.session import get_session
from app.infrastructure.db.models import (
    Reporte as ReporteModel,
    Extraccion as ExtraccionModel,
    KPI as KPIModel,
    DocumentoMaestro as MaestroModel,
)

pytestmark = [pytest.mark.api, pytest.mark.db]

TEXTO_AREA = """Contexto: el municipio Centro reporta su avance del POA.

Actividades realizadas: se completaron las obras de la primera etapa.

Avances: cobertura de agua potable alcanzó el 90% de la población.

Indicadores: total invertido en infraestructura de 4,000,000.

Problemas y riesgos: falta de equipo técnico especializado.

Próximos pasos: iniciar la segunda etapa del mercado municipal.

Texto adicional con información congruente sobre ingresos y egresos del periodo, destacando
los resultados obtenidos durante el cuatrimestre que se reporta en el presente documento."""


@pytest.fixture
def ia_client(test_session):
    app = FastAPI()
    app.include_router(reportes.router)
    app.include_router(informes_ia.router)
    app.dependency_overrides[get_session] = lambda: test_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _crear_reporte(test_session, periodo="2025-02", estado="completado") -> ReporteModel:
    reporte = ReporteModel(
        nombre_archivo=f"reporte_{periodo}.pdf",
        fecha_reporte=date(2025, 2, 15),
        periodo=periodo,
        municipio_area="Centro",
        hash_archivo=f"hash-ia-{periodo}",
        estado_procesamiento=estado,
    )
    test_session.add(reporte)
    test_session.commit()
    test_session.refresh(reporte)
    return reporte


def _con_extraccion(test_session, reporte, texto=TEXTO_AREA):
    extraccion = ExtraccionModel(
        reporte_id=reporte.id,
        datos_extraidos={
            "texto_completo": texto,
            "paginas": [{"texto": texto, "num_words": len(texto.split())}],
        },
        confianza_ocr=0.9,
        tiempo_procesamiento=0.5,
    )
    test_session.add(extraccion)
    test_session.commit()


def _crear_maestro(test_session, nombre="maestro-2024", activo=True):
    maestro = MaestroModel(
        nombre=nombre,
        tipo_informe="anual",
        periodo_origen="2024",
        contenido_texto="Informe de referencia de años anteriores utilizado como modelo.",
        secciones_esperadas=[
            "Contexto",
            "Actividades realizadas",
            "Avances",
            "Indicadores",
            "Problemas y riesgos",
            "Próximos pasos",
        ],
        activo=activo,
    )
    test_session.add(maestro)
    test_session.commit()
    test_session.refresh(maestro)
    return maestro


# ---------------- maestros ----------------

def test_crear_maestro_texto(ia_client):
    body = {
        "nombre": "maestro-2023",
        "tipo_informe": "anual",
        "contenido_texto": "Informe institucional de referencia.",
        "secciones_esperadas": ["Contexto", "Avances"],
    }
    resp = ia_client.post("/ia/maestros/texto", json=body)

    assert resp.status_code == 201
    data = resp.json()
    assert data["nombre"] == "maestro-2023"
    assert data["secciones_esperadas"] == ["Contexto", "Avances"]
    assert data["activo"] is True


def test_crear_maestro_texto_vacio_400(ia_client):
    resp = ia_client.post(
        "/ia/maestros/texto",
        json={"nombre": "x", "contenido_texto": "   "},
    )
    assert resp.status_code == 400


def test_crear_maestro_desde_pdf(ia_client, pdf_bytes):
    resp = ia_client.post(
        "/ia/maestros",
        files={"file": ("maestro_2023.pdf", pdf_bytes, "application/pdf")},
        data={"nombre": "maestro-pdf", "tipo_informe": "anual"},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["nombre"] == "maestro-pdf"
    assert "Reporte mensual de ingresos" in data["contenido_texto"]


def test_crear_maestro_desde_txt(ia_client):
    resp = ia_client.post(
        "/ia/maestros",
        files={"file": ("maestro.txt", b"Informe de texto plano maestro.", "text/plain")},
        data={"nombre": "maestro-txt"},
    )

    assert resp.status_code == 201
    assert resp.json()["contenido_texto"] == "Informe de texto plano maestro."


def test_crear_maestro_formato_no_soportado_400(ia_client):
    resp = ia_client.post(
        "/ia/maestros",
        files={"file": ("maestro.docx", b"x", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert resp.status_code == 400


def test_listar_y_obtener_maestros(ia_client, test_session):
    maestro = _crear_maestro(test_session)

    lista = ia_client.get("/ia/maestros")
    assert lista.status_code == 200
    assert len(lista.json()) == 1

    detalle = ia_client.get(f"/ia/maestros/{maestro.id}")
    assert detalle.status_code == 200
    assert detalle.json()["nombre"] == "maestro-2024"

    no_existe = ia_client.get("/ia/maestros/9999")
    assert no_existe.status_code == 404


# ---------------- mejorar ----------------

def test_mejorar_informe_exitosa(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)

    resp = ia_client.post("/ia/mejorar", json={"reporte_id": reporte.id})

    assert resp.status_code == 201
    data = resp.json()
    assert data["tipo"] == "mejora_informe"
    assert data["estado"] == "propuesta"
    assert data["reporte_id"] == reporte.id
    assert data["texto_propuesto"]
    assert data["texto_original"] == TEXTO_AREA


def test_mejorar_reporte_inexistente_404(ia_client):
    resp = ia_client.post("/ia/mejorar", json={"reporte_id": 9999})
    assert resp.status_code == 404


def test_mejorar_reporte_sin_extraccion_400(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    resp = ia_client.post("/ia/mejorar", json={"reporte_id": reporte.id})
    assert resp.status_code == 400
    assert "extracción" in resp.json()["detail"].lower()


# ---------------- evaluar ----------------

def test_evaluar_informe_exitosa(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    maestro = _crear_maestro(test_session)

    resp = ia_client.post(
        "/ia/evaluar",
        json={"reporte_id": reporte.id, "documento_maestro_id": maestro.id},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["reporte_id"] == reporte.id
    assert data["documento_maestro_id"] == maestro.id
    assert data["veredicto"] in {"aprobar", "corregir", "rechazar"}
    assert data["puntaje_global"] >= 0


def test_evaluar_maestro_inexistente_404(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    resp = ia_client.post(
        "/ia/evaluar",
        json={"reporte_id": reporte.id, "documento_maestro_id": 9999},
    )
    assert resp.status_code == 404


def test_listar_evaluaciones(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    maestro = _crear_maestro(test_session)
    ia_client.post(
        "/ia/evaluar",
        json={"reporte_id": reporte.id, "documento_maestro_id": maestro.id},
    )

    lista = ia_client.get("/ia/evaluaciones")
    assert lista.status_code == 200
    assert len(lista.json()) == 1


# ---------------- consolidar ----------------

def test_consolidar_solo_con_reportes_aprobados(ia_client, test_session):
    aprobado = _crear_reporte(test_session, periodo="2025-02")
    aprobado.estado_aprobacion = "aprobado"
    test_session.add(aprobado)
    test_session.commit()
    _con_extraccion(test_session, aprobado)
    test_session.add(
        KPIModel(
            reporte_id=aprobado.id,
            nombre_kpi="total_invertido",
            valor=4000000.0,
            unidad="monto",
            periodo="2025-02",
        )
    )
    test_session.commit()

    resp = ia_client.post(
        "/ia/consolidar",
        json={"periodo_inicio": "2025-01", "periodo_fin": "2025-03", "tipo": "cuatrimestral"},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["tipo"] == "consolidacion_institucional"
    assert data["reportes_incluidos"] == [aprobado.id]
    assert data["periodo_inicio"] == "2025-01"
    assert data["estado"] == "propuesta"


def test_consolidar_sin_reportes_aprobados_400(ia_client, test_session):
    _crear_reporte(test_session)
    resp = ia_client.post(
        "/ia/consolidar",
        json={"periodo_inicio": "2025-01", "periodo_fin": "2025-03", "tipo": "anual"},
    )
    assert resp.status_code == 400


def test_consolidar_tipo_invalido_400(ia_client):
    resp = ia_client.post(
        "/ia/consolidar",
        json={"periodo_inicio": "2025-01", "periodo_fin": "2025-03", "tipo": "semestral"},
    )
    assert resp.status_code == 400


# ---------------- propuestas y aprobación ----------------

def test_aprobar_propuesta_marca_reporte_aprobado(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    propuesta = ia_client.post("/ia/mejorar", json={"reporte_id": reporte.id}).json()

    resp = ia_client.post(
        f"/ia/propuestas/{propuesta['id']}/aprobar",
        json={"texto_editado": "Versión final revisada por planificación", "usuario_revisor": "ana.plan"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["estado"] == "aprobado"
    assert data["texto_editado_humano"] == "Versión final revisada por planificación"
    assert data["usuario_revisor"] == "ana.plan"

    reporte_actualizado = test_session.get(ReporteModel, reporte.id)
    assert reporte_actualizado.estado_aprobacion == "aprobado"


def test_rechazar_propuesta_marca_reporte_rechazado(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    propuesta = ia_client.post("/ia/mejorar", json={"reporte_id": reporte.id}).json()

    resp = ia_client.post(
        f"/ia/propuestas/{propuesta['id']}/rechazar",
        json={"motivo": "Faltan indicadores de impacto", "usuario_revisor": "ana.plan"},
    )

    assert resp.status_code == 200
    assert resp.json()["estado"] == "rechazado"
    assert resp.json()["motivo_rechazo"] == "Faltan indicadores de impacto"


def test_aprobar_propuesta_inexistente_404(ia_client):
    resp = ia_client.post("/ia/propuestas/9999/aprobar", json={})
    assert resp.status_code == 404


def test_rechazar_propuesta_sin_motivo_422(ia_client):
    resp = ia_client.post("/ia/propuestas/1/rechazar", json={})
    assert resp.status_code == 422


def test_listar_y_obtener_propuestas(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    _con_extraccion(test_session, reporte)
    ia_client.post("/ia/mejorar", json={"reporte_id": reporte.id})

    lista = ia_client.get("/ia/propuestas")
    assert lista.status_code == 200
    assert len(lista.json()) == 1

    detalle = ia_client.get(f"/ia/propuestas/{lista.json()[0]['id']}")
    assert detalle.status_code == 200


# ---------------- aprobación de reportes ----------------

def test_cambiar_estado_aprobacion_reporte(ia_client, test_session):
    reporte = _crear_reporte(test_session)

    resp = ia_client.post(
        f"/reportes/{reporte.id}/aprobacion", json={"estado": "en_revision"}
    )

    assert resp.status_code == 200
    assert resp.json()["estado_aprobacion"] == "en_revision"


def test_cambiar_estado_aprobacion_invalido_400(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    resp = ia_client.post(
        f"/reportes/{reporte.id}/aprobacion", json={"estado": "parcial"}
    )
    assert resp.status_code == 400


def test_cambiar_estado_reporte_inexistente_404(ia_client):
    resp = ia_client.post("/reportes/9999/aprobacion", json={"estado": "aprobado"})
    assert resp.status_code == 404


def test_reporte_responde_estado_aprobacion(ia_client, test_session):
    reporte = _crear_reporte(test_session)
    resp = ia_client.get(f"/reportes/{reporte.id}")
    assert resp.status_code == 200
    assert resp.json()["estado_aprobacion"] == "borrador"