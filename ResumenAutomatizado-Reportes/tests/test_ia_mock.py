from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.config import settings
from app.infrastructure.ml.assistente_llm import AssistenteInformesLLM, _veredicto

pytestmark = pytest.mark.llm

PROMPTS_DIR = str(Path(__file__).resolve().parents[1] / "config" / "prompts")

TEXTO_COMPLETO = """Contexto: el municipio Centro ejecutó su plan operativo con éxito.

Actividades realizadas: se completaron las obras de la primera etapa del mercado municipal.

Avances: la cobertura de agua potable alcanzó el noventa por ciento de la población.

Indicadores: total invertido en infraestructura ascendió a cuatro millones de pesos.

Problemas y riesgos: falta de equipo técnico especializado en la dirección de obras.

Próximos pasos: iniciar la segunda etapa de las obras del mercado municipal durante el próximo cuatrimestre."""


def _openai_response(texto: str) -> MagicMock:
    mensaje = MagicMock()
    mensaje.content = texto
    choice = MagicMock()
    choice.message = mensaje
    respuesta = MagicMock()
    respuesta.choices = [choice]
    return respuesta


# ---------------- mejorar ----------------

def test_mejorar_informe_mock_sin_api_key():
    assistente = AssistenteInformesLLM(api_key="")

    with patch("app.infrastructure.ml.assistente_llm.httpx.Client") as mock_httpx:
        resultado = assistente.mejorar_informe(TEXTO_COMPLETO, datos={"periodo": "2025-02"})

    mock_httpx.assert_not_called()
    assert "Informe POA" in resultado.texto_mejorado
    assert "Contexto" in resultado.texto_mejorado
    assert len(resultado.cambios) == 2
    assert assistente.nombre_modelo == settings.OPENAI_MODEL


def test_mejorar_informe_llm_extrae_cambios():
    client = MagicMock()
    client.chat.completions.create.return_value = _openai_response(
        "# Informe mejorado\n\nContenido.\n\n```json\n"
        '{"cambios": [{"tipo": "redaccion", "descripcion": "Se pulio la redaccion"}]}\n' "```"
    )
    assistente = AssistenteInformesLLM(client=client, prompts_dir=PROMPTS_DIR)

    resultado = assistente.mejorar_informe(TEXTO_COMPLETO)

    assert resultado.texto_mejorado.startswith("# Informe mejorado")
    assert resultado.cambios[0]["tipo"] == "redaccion"
    client.chat.completions.create.assert_called_once()


# ---------------- evaluar ----------------

def test_evaluar_aprueba_cuando_hay_estructura_y_redaccion():
    assistente = AssistenteInformesLLM(api_key="")
    secciones = [
        "Contexto",
        "Actividades realizadas",
        "Avances",
        "Indicadores",
        "Problemas y riesgos",
        "Próximos pasos",
    ]

    with patch("app.infrastructure.ml.assistente_llm.httpx.Client") as mock_httpx:
        resultado = assistente.evaluar_contra_maestro(
            TEXTO_COMPLETO, secciones, "Maestro de referencia de años anteriores."
        )

    mock_httpx.assert_not_called()
    assert resultado.puntaje_estructura == 100.0
    assert resultado.secciones_omitidas == []
    assert all(s in resultado.secciones_presentes for s in secciones)
    assert resultado.veredicto == "aprobar"


def test_evaluar_detecta_parrafos_inconsistentes():
    assistente = AssistenteInformesLLM(api_key="")
    texto = "Corto\n\nOtro\n\nAvances: largo y consistente con la meta original."
    secciones = ["Contexto", "Avances"]

    resultado = assistente.evaluar_contra_maestro(texto, secciones, "referencia")

    assert len(resultado.parrafos_inconsistentes) >= 1
    assert "Contexto" in resultado.secciones_omitidas
    assert resultado.veredicto in {"corregir", "rechazar"}


def test_evaluar_parsea_json_de_llm():
    client = MagicMock()
    client.chat.completions.create.return_value = _openai_response(
        '{"puntaje_estructura": 90.0, "puntaje_redaccion": 80.0, '
        '"puntaje_coherencia": 85.0, "puntaje_global": 86.0, '
        '"secciones_presentes": ["Avances"], "secciones_omitidas": [], '
        '"secciones_extra": [], "parrafos_inconsistentes": [], '
        '"veredicto": "aprobar", "resumen_analisis": "Muy buen informe"}'
    )
    assistente = AssistenteInformesLLM(client=client, prompts_dir=PROMPTS_DIR)

    resultado = assistente.evaluar_contra_maestro(
        TEXTO_COMPLETO, ["Contexto", "Avances"], "referencia"
    )

    assert resultado.puntaje_global == 86.0
    assert resultado.veredicto == "aprobar"
    assert resultado.secciones_presentes == ["Avances"]
    assert resultado.secciones_esperadas == ["Contexto", "Avances"]


def test_evaluar_fallback_cuando_json_invalido():
    client = MagicMock()
    client.chat.completions.create.return_value = _openai_response("no es un json")
    assistente = AssistenteInformesLLM(client=client, prompts_dir=PROMPTS_DIR)

    resultado = assistente.evaluar_contra_maestro(
        TEXTO_COMPLETO, ["Contexto"], "referencia"
    )

    assert resultado.secciones_esperadas == ["Contexto"]
    assert resultado.veredicto in {"aprobar", "corregir", "rechazar"}


# ---------------- consolidar ----------------

def test_consolidar_mock_enumera_areas():
    assistente = AssistenteInformesLLM(api_key="")
    informes = [
        {"reporte_id": 1, "municipio_area": "Centro", "texto": "x", "kpis": []},
        {"reporte_id": 2, "municipio_area": "Norte", "texto": "y", "kpis": []},
    ]

    with patch("app.infrastructure.ml.assistente_llm.httpx.Client") as mock_httpx:
        texto = assistente.consolidar_institucional(
            informes, "2025-01", "2025-04", "cuatrimestral"
        )

    mock_httpx.assert_not_called()
    assert "Centro" in texto and "Norte" in texto
    assert "2025-01" in texto and "2025-04" in texto
    assert "cuatrimestral" in texto


# ---------------- prompts y utilidades ----------------

def test_prompts_se_pueden_cargar():
    assistente = AssistenteInformesLLM(api_key="", prompts_dir=PROMPTS_DIR)

    mejorar = assistente.cargar_prompt("mejorar_informe.txt")
    evaluar = assistente.cargar_prompt("evaluar_maestro_estudiante.txt")
    consolidar = assistente.cargar_prompt("consolidar_institucional.txt")

    assert "{texto_original}" in mejorar and "{datos}" in mejorar
    assert "{secciones_esperadas}" in evaluar
    assert "{texto_maestro}" in evaluar and "{texto_estudiante}" in evaluar
    assert "{informes}" in consolidar
    assert "{periodo_inicio}" in consolidar and "{periodo_fin}" in consolidar and "{tipo}" in consolidar


def test_veredicto_umbrales():
    assert _veredicto(95.0) == "aprobar"
    assert _veredicto(60.0) == "corregir"
    assert _veredicto(30.0) == "rechazar"