from datetime import date

import pytest

from app.domain.entities import (
    DocumentoMaestro,
    PropuestaIA,
    EvaluacionInforme,
)
from app.infrastructure.db.repos import (
    DocumentoMaestroRepo,
    PropuestaRepo,
    EvaluacionRepo,
    ReporteRepo,
)

pytestmark = pytest.mark.db


def _reporte(test_session):
    from app.domain.entities import Reporte

    return ReporteRepo(test_session).save(
        Reporte(
            nombre_archivo="reporte_ia_2025.pdf",
            fecha_reporte=date(2025, 3, 1),
            periodo="2025-03",
            municipio_area="Norte",
            hash_archivo="hash-ia-2025",
        )
    )


def test_documento_maestro_repo_round_trip(test_session):
    repo = DocumentoMaestroRepo(test_session)
    maestro = repo.save(
        DocumentoMaestro(
            nombre="maestro-2024",
            tipo_informe="anual",
            periodo_origen="2024",
            contenido_texto="Informe de referencia institucional.",
            secciones_esperadas=["Contexto", "Avances"],
        )
    )

    recuperado = repo.get_by_id(maestro.id)

    assert recuperado is not None
    assert recuperado.nombre == "maestro-2024"
    assert recuperado.secciones_esperadas == ["Contexto", "Avances"]
    assert recuperado.activo is True


def test_documento_maestro_get_activo_y_lista(test_session):
    repo = DocumentoMaestroRepo(test_session)
    repo.save(DocumentoMaestro(nombre="v1", contenido_texto="x", activo=False))
    repo.save(DocumentoMaestro(nombre="v2", contenido_texto="y", activo=True))

    activo = repo.get_activo()
    assert activo is not None and activo.nombre == "v2"
    assert len(repo.list_all()) == 2


def test_propuesta_repo_upsert(test_session):
    repo = PropuestaRepo(test_session)
    propuesta = repo.save(
        PropuestaIA(
            reporte_id=None,
            tipo="consolidacion_institucional",
            reportes_incluidos=[1, 2],
            texto_propuesto="Propuesta inicial",
            modelo_llm_usado="mock",
        )
    )

    propuesta.estado = "aprobado"
    propuesta.texto_editado_humano = "Version humana"
    guardada = repo.save(propuesta)

    assert guardada.id == propuesta.id
    recuperada = repo.get_by_id(propuesta.id)
    assert recuperada.estado == "aprobado"
    assert recuperada.texto_editado_humano == "Version humana"
    assert recuperada.reportes_incluidos == [1, 2]


def test_propuesta_repo_list_by_reporte(test_session):
    repo = PropuestaRepo(test_session)
    reporte = _reporte(test_session)
    repo.save(
        PropuestaIA(
            reporte_id=reporte.id,
            tipo="mejora_informe",
            texto_propuesto="texto 1",
        )
    )
    repo.save(
        PropuestaIA(
            reporte_id=reporte.id,
            tipo="mejora_informe",
            texto_propuesto="texto 2",
        )
    )

    lista = repo.list_by_reporte(reporte.id)
    assert len(lista) == 2


def test_evaluacion_repo_round_trip(test_session):
    reporte = _reporte(test_session)
    maestro = DocumentoMaestroRepo(test_session).save(
        DocumentoMaestro(nombre="maestro", contenido_texto="ref")
    )
    repo = EvaluacionRepo(test_session)
    evaluacion = repo.save(
        EvaluacionInforme(
            reporte_id=reporte.id,
            documento_maestro_id=maestro.id,
            puntaje_global=85.0,
            veredicto="aprobar",
            secciones_esperadas=["Contexto"],
            secciones_presentes=["Contexto"],
            parrafos_inconsistentes=[{"parrafo": "x", "razon": "corto"}],
        )
    )

    recuperada = repo.get_by_id(evaluacion.id)

    assert recuperada is not None
    assert recuperada.veredicto == "aprobar"
    assert recuperada.puntaje_global == 85.0
    assert recuperada.parrafos_inconsistentes == [
        {"parrafo": "x", "razon": "corto"}
    ]
    assert len(repo.list_by_reporte(reporte.id)) == 1