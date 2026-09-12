from datetime import date

import pytest

from app.infrastructure.db.models import Extraccion, KPI, Reporte, Resumen
from app.infrastructure.db.repos import ExtraccionRepo, KPIRepo, ReporteRepo, ResumenRepo

pytestmark = pytest.mark.db


def _make_reporte(periodo: str = "2025-02", sufijo: str = "1") -> Reporte:
    return Reporte(
        nombre_archivo=f"reporte_{periodo}_{sufijo}.pdf",
        fecha_reporte=date(2025, 2, 15),
        periodo=periodo,
        municipio_area="Centro",
        hash_archivo=f"hash_{periodo}_{sufijo}",
    )


@pytest.fixture
def reporte_repo(test_session) -> ReporteRepo:
    return ReporteRepo(test_session)


def test_reporte_repo_save_and_get(reporte_repo):
    reporte = _make_reporte()

    guardado = reporte_repo.save(reporte)
    assert guardado.id is not None

    recuperado = reporte_repo.get_by_id(guardado.id)
    assert recuperado is not None
    assert recuperado.nombre_archivo == reporte.nombre_archivo
    assert recuperado.hash_archivo == reporte.hash_archivo


def test_reporte_repo_list_by_periodo(reporte_repo):
    reporte_repo.save(_make_reporte("2025-01"))
    reporte_repo.save(_make_reporte("2025-02", "1"))
    reporte_repo.save(_make_reporte("2025-02", "2"))

    por_periodo = reporte_repo.list_by_periodo("2025-02")

    assert len(por_periodo) == 2
    assert all(r.periodo == "2025-02" for r in por_periodo)


def test_reporte_repo_count(reporte_repo):
    assert reporte_repo.count() == 0
    reporte_repo.save(_make_reporte())
    assert reporte_repo.count() == 1


def test_kpi_repo_save_bulk(test_session):
    reporte_repo = ReporteRepo(test_session)
    kpi_repo = KPIRepo(test_session)
    reporte = reporte_repo.save(_make_reporte())

    kpis = [
        KPI(
            reporte_id=reporte.id,
            nombre_kpi="total_ingresos",
            valor=100.0,
            unidad="monto",
            periodo="2025-02",
        ),
        KPI(
            reporte_id=reporte.id,
            nombre_kpi="total_egresos",
            valor=80.0,
            unidad="monto",
            periodo="2025-02",
        ),
    ]
    kpi_repo.save_bulk(kpis)

    guardados = kpi_repo.get_by_periodo("2025-02")
    assert len(guardados) == 2
    assert {k.nombre_kpi for k in guardados} == {"total_ingresos", "total_egresos"}
    assert all(k.reporte_id == reporte.id for k in guardados)


def test_kpi_repo_get_tendencia(test_session):
    reporte_repo = ReporteRepo(test_session)
    kpi_repo = KPIRepo(test_session)

    for i, periodo in enumerate(["2025-01", "2025-02", "2025-03", "2025-04"], start=1):
        reporte = reporte_repo.save(_make_reporte(periodo, str(i)))
        kpi_repo.save(
            KPI(
                reporte_id=reporte.id,
                nombre_kpi="total_ingresos",
                valor=float(i),
                unidad="monto",
                periodo=periodo,
            )
        )

    tendencia = kpi_repo.get_tendencia("total_ingresos", periods=3)

    assert len(tendencia) == 3
    assert [k.periodo for k in tendencia] == ["2025-02", "2025-03", "2025-04"]
    assert [k.valor for k in tendencia] == [2.0, 3.0, 4.0]


def test_resumen_repo_save_and_get(test_session):
    repo = ResumenRepo(test_session)
    resumen = Resumen(
        periodo_inicio="2025-01",
        periodo_fin="2025-02",
        reportes_incluidos=[1, 2],
        kpis_consolidados={"total_ingresos": 300.0},
        texto_narrativo="Resumen de prueba",
        modelo_llm_usado="gpt-4o-mini",
    )

    guardado = repo.save(resumen)
    assert guardado.id is not None

    recuperado = repo.get_by_id(guardado.id)
    assert recuperado is not None
    assert recuperado.texto_narrativo == "Resumen de prueba"
    assert recuperado.kpis_consolidados == {"total_ingresos": 300.0}


def test_extraccion_repo_save_and_get(test_session):
    reporte_repo = ReporteRepo(test_session)
    extraccion_repo = ExtraccionRepo(test_session)
    reporte = reporte_repo.save(_make_reporte())

    extraccion = Extraccion(
        reporte_id=reporte.id,
        datos_extraidos={"tables": []},
        confianza_ocr=0.9,
        tiempo_procesamiento=1.0,
    )
    guardado = extraccion_repo.save(extraccion)

    recuperado = extraccion_repo.get_by_reporte_id(reporte.id)
    assert recuperado is not None
    assert recuperado.id == guardado.id
    assert recuperado.confianza_ocr == 0.9
    assert recuperado.datos_extraidos == {"tables": []}