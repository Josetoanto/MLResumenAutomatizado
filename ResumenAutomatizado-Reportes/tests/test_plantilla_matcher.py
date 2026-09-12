import pytest

from app.domain.entities import Plantilla
from app.infrastructure.extraction.plantilla_matcher import PlantillaMatcher

pytestmark = pytest.mark.extraction


def _plantilla(nombre: str, columnas: list[str]) -> Plantilla:
    return Plantilla(nombre=nombre, columnas_esperadas=columnas, patrones_regex={})


def test_match_exact_columns():
    plantilla = _plantilla(
        "plantilla_ingresos", ["fecha", "municipio", "ingresos", "egresos"]
    )
    matcher = PlantillaMatcher()

    resultado = matcher.match(["fecha", "municipio", "ingresos", "egresos"], [plantilla])

    assert resultado is not None
    assert resultado == plantilla


def test_match_partial_columns():
    plantilla = _plantilla(
        "plantilla_ingresos",
        ["fecha", "municipio", "ingresos", "egresos", "observaciones"],
    )
    matcher = PlantillaMatcher(threshold=0.7)

    resultado = matcher.match(
        ["fecha", "municipio", "ingresos", "egresos"], [plantilla]
    )

    assert resultado is not None
    assert resultado.nombre == "plantilla_ingresos"


def test_no_match_returns_none():
    plantilla = _plantilla(
        "plantilla_ingresos",
        ["fecha", "municipio", "ingresos", "egresos", "observaciones"],
    )
    matcher = PlantillaMatcher(threshold=0.7)

    resultado = matcher.match(["nombre", "apellido", "cedula"], [plantilla])

    assert resultado is None


def test_similarity_threshold():
    plantilla = _plantilla(
        "plantilla_ingresos",
        ["fecha", "municipio", "ingresos", "egresos", "observaciones"],
    )
    columnas_detectadas = ["fecha", "municipio", "ingresos", "egresos"]

    estricto = PlantillaMatcher(threshold=0.9)
    permisivo = PlantillaMatcher(threshold=0.5)

    assert estricto.match(columnas_detectadas, [plantilla]) is None
    assert permisivo.match(columnas_detectadas, [plantilla]) is not None


def test_chooses_best_plantilla():
    ingresos = _plantilla(
        "plantilla_ingresos",
        ["fecha", "municipio", "ingresos", "egresos", "observaciones"],
    )
    nomina = _plantilla(
        "plantilla_nomina",
        ["empleado", "cargo", "salario", "deducciones", "neto", "firma"],
    )
    matcher = PlantillaMatcher(threshold=0.7)

    resultado = matcher.match(
        ["fecha", "municipio", "ingresos", "egresos"], [ingresos, nomina]
    )

    assert resultado == ingresos