from datetime import date
from unittest.mock import MagicMock

import pytest

from app.application.comparar_periodos import CompararPeriodos
from app.application.generar_resumen import GenerarResumen
from app.config import settings
from app.domain.entities import KPI, Reporte, Resumen as ResumenDominio
from app.infrastructure.db.models import Resumen as ResumenModelo
from app.infrastructure.db.repos import ResumenRepo

pytestmark = [pytest.mark.unit, pytest.mark.db]


@pytest.fixture
def stub_generator():
    generator = MagicMock()
    generator.generate.return_value = "Resumen ejecutivo generado automaticamente."
    generator.compare.return_value = "Analisis comparativo del periodo."
    return generator


def _reporte_fake(periodo: str) -> Reporte:
    return Reporte(
        id=1,
        nombre_archivo=f"reporte_{periodo}.pdf",
        fecha_reporte=date(2025, 1, 15),
        periodo=periodo,
        municipio_area="Centro",
        hash_archivo=f"hash_{periodo}",
    )


def _kpi_fake(periodo: str, nombre: str = "total_ingresos", valor: float = 100.0) -> KPI:
    return KPI(
        id=1,
        reporte_id=1,
        nombre_kpi=nombre,
        valor=valor,
        unidad="unidades",
        periodo=periodo,
    )


@pytest.fixture
def kpi_reader_fake():
    reader = MagicMock()
    reader.get_by_periodo.return_value = [_kpi_fake("2025-02")]
    return reader


@pytest.fixture
def reporte_reader_fake():
    reader = MagicMock()
    reader.list_all.return_value = [_reporte_fake("2025-01"), _reporte_fake("2025-02")]
    reader.list_by_periodo.return_value = [_reporte_fake("2025-02")]
    return reader


@pytest.fixture
def stub_repo():
    repo = MagicMock()
    repo.save.side_effect = lambda resumen: resumen
    return repo


def test_generar_resumen_returns_resumen(stub_repo, kpi_reader_fake, reporte_reader_fake, stub_generator):
    caso = GenerarResumen(
        resumen_repo=stub_repo,
        kpi_reader=kpi_reader_fake,
        reporte_reader=reporte_reader_fake,
        generador=stub_generator,
    )

    resumen = caso.execute("2025-01", "2025-02")

    assert isinstance(resumen, ResumenDominio)
    assert resumen.texto_narrativo == "Resumen ejecutivo generado automaticamente."
    assert resumen.periodo_inicio == "2025-01"
    assert resumen.periodo_fin == "2025-02"


def test_generar_resumen_includes_kpis(stub_repo, kpi_reader_fake, reporte_reader_fake, stub_generator):
    caso = GenerarResumen(
        resumen_repo=stub_repo,
        kpi_reader=kpi_reader_fake,
        reporte_reader=reporte_reader_fake,
        generador=stub_generator,
    )

    resumen = caso.execute("2025-01", "2025-02")

    stub_generator.generate.assert_called_once()
    assert resumen.kpis_consolidados.get("total_ingresos") is not None
    assert resumen.modelo_llm_usado == settings.OPENAI_MODEL


def test_list_resumenes(test_session):
    resumen_1 = ResumenModelo(
        periodo_inicio="2025-01",
        periodo_fin="2025-01",
        reportes_incluidos=[1],
        kpis_consolidados={},
        texto_narrativo="primer resumen",
        modelo_llm_usado="mock",
    )
    resumen_2 = ResumenModelo(
        periodo_inicio="2025-02",
        periodo_fin="2025-02",
        reportes_incluidos=[2],
        kpis_consolidados={},
        texto_narrativo="segundo resumen",
        modelo_llm_usado="mock",
    )
    test_session.add_all([resumen_1, resumen_2])
    test_session.commit()

    repo = ResumenRepo(test_session)
    resumenes = repo.list_all()

    assert len(resumenes) == 2
    assert {r.periodo_inicio for r in resumenes} == {"2025-01", "2025-02"}


def test_comparar_periodos(stub_repo, kpi_reader_fake, reporte_reader_fake, stub_generator):
    kpi_reader_fake.get_by_periodo.return_value = [_kpi_fake("2025-01", valor=50.0)]
    caso = CompararPeriodos(
        resumen_repo=stub_repo,
        kpi_reader=kpi_reader_fake,
        reporte_reader=reporte_reader_fake,
        generador=stub_generator,
    )

    resultado = caso.execute("2025-01", "2025-02")

    assert isinstance(resultado, dict)
    assert resultado["narrativa"] == "Analisis comparativo del periodo."
    assert resultado["periodo_anterior"] == "2025-01"
    assert resultado["periodo_actual"] == "2025-02"


def test_resumen_saved_to_db(test_session, kpi_reader_fake, reporte_reader_fake, stub_generator):
    repo = ResumenRepo(test_session)

    caso = GenerarResumen(
        resumen_repo=repo,
        kpi_reader=kpi_reader_fake,
        reporte_reader=reporte_reader_fake,
        generador=stub_generator,
    )
    resumen = caso.execute("2025-01", "2025-02")
    assert resumen.id is not None

    guardado = repo.get_by_id(resumen.id)
    assert guardado is not None
    assert guardado.texto_narrativo == "Resumen ejecutivo generado automaticamente."


def test_generar_resumen_sin_kpis_raisea(stub_repo, reporte_reader_fake, stub_generator):
    kpi_reader_vacio = MagicMock()
    kpi_reader_vacio.get_by_periodo.return_value = []
    caso = GenerarResumen(
        resumen_repo=stub_repo,
        kpi_reader=kpi_reader_vacio,
        reporte_reader=reporte_reader_fake,
        generador=stub_generator,
    )

    with pytest.raises(ValueError):
        caso.execute("2025-01", "2025-02")