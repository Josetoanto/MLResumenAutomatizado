import pytest

from app.infrastructure.ml.kpi_calculator import calculate_kpis

pytestmark = pytest.mark.unit


def test_calculate_kpis_returns_list():
    kpis = calculate_kpis({"ingresos": [100.0, 200.0, 300.0]}, None, "2025-02")
    assert isinstance(kpis, list)
    assert kpis


def test_kpi_values_are_numeric():
    kpis = calculate_kpis({"ingresos": [100.0, 200.0, 300.0]}, None, "2025-02")
    for kpi in kpis:
        assert kpi.valor is not None
        assert isinstance(kpi.valor, (int, float))


def test_kpi_total_calculation():
    kpis = calculate_kpis({"ingresos": [100.0, 200.0, 300.0]}, None, "2025-02")
    total = next(k for k in kpis if k.nombre_kpi == "total_ingresos")
    assert total.valor == pytest.approx(600.0)
    assert total.periodo == "2025-02"


def test_kpi_average_calculation():
    kpis = calculate_kpis({"ingresos": [100.0, 200.0, 300.0]}, None, "2025-02")
    promedio = next(k for k in kpis if k.nombre_kpi == "promedio_ingresos")
    assert promedio.valor == pytest.approx(200.0)


@pytest.mark.parametrize(
    "series,esperado",
    [
        ([100.0, 200.0, 300.0], 200.0),
        ([50.0, 50.0], 0.0),
        ([200.0, 100.0], -50.0),
    ],
)
def test_kpi_variacion_porcentual(series, esperado):
    kpis = calculate_kpis({"ingresos": series}, None, "2025-02")
    variacion = next(k for k in kpis if k.nombre_kpi == "variacion_ingresos")
    assert variacion.valor == pytest.approx(esperado)


def test_kpi_ignores_non_numeric_values():
    kpis = calculate_kpis({"ingresos": ["n/a", None, 100.0, 200.0]}, None, "2025-02")
    total = next(k for k in kpis if k.nombre_kpi == "total_ingresos")
    assert total.valor == pytest.approx(300.0)


def test_kpi_empty_series_produce_no_kpi():
    kpis = calculate_kpis({"ingresos": []}, None, "2025-02")
    assert kpis == []