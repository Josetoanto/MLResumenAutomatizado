from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.infrastructure.ml.resumen_llm import ResumenLLM

pytestmark = pytest.mark.llm

PROMPTS_DIR = str(Path(__file__).resolve().parents[1] / "config" / "prompts")


def _openai_response(texto: str) -> MagicMock:
    mensaje = MagicMock()
    mensaje.content = texto
    choice = MagicMock()
    choice.message = mensaje
    respuesta = MagicMock()
    respuesta.choices = [choice]
    return respuesta


def test_resumen_generator_with_mock(sample_extracted_data, sample_kpis):
    client = MagicMock()
    client.chat.completions.create.return_value = _openai_response(
        "Resumen generado por OpenAI."
    )
    generator = ResumenLLM(
        client=client, model="gpt-4o-mini", prompts_dir=PROMPTS_DIR
    )

    texto = generator.generate("2025-01", "2025-02", sample_extracted_data, sample_kpis)

    assert texto == "Resumen generado por OpenAI."
    client.chat.completions.create.assert_called_once()
    assert (
        client.chat.completions.create.call_args.kwargs.get("model") == "gpt-4o-mini"
    )


def test_compare_periods_with_mock(sample_extracted_data, sample_kpis):
    client = MagicMock()
    client.chat.completions.create.return_value = _openai_response(
        "Analisis comparativo de periodos."
    )
    generator = ResumenLLM(client=client, prompts_dir=PROMPTS_DIR)

    texto = generator.compare(
        sample_extracted_data,
        sample_kpis,
        sample_extracted_data,
        sample_kpis[:2],
    )

    assert texto == "Analisis comparativo de periodos."
    client.chat.completions.create.assert_called_once()


def test_resumen_generator_no_api_key_uses_mock(sample_extracted_data, sample_kpis):
    generator = ResumenLLM(api_key="")

    with patch("app.infrastructure.ml.resumen_llm.httpx.Client") as mock_httpx:
        texto = generator.generate("2025-01", "2025-02", sample_extracted_data, sample_kpis)

    mock_httpx.assert_not_called()
    assert isinstance(texto, str)
    assert texto
    assert "2025-01" in texto and "2025-02" in texto


def test_prompt_loading():
    generator = ResumenLLM(api_key="", prompts_dir=PROMPTS_DIR)

    prompt_general = generator.cargar_prompt("resumen_general.txt")
    prompt_comparativo = generator.cargar_prompt("resumen_comparativo.txt")

    assert "{periodo_inicio}" in prompt_general
    assert "{kpis}" in prompt_general
    assert "resumen" in prompt_general.lower()
    assert "periodo_anterior" in prompt_comparativo
    assert "periodo_actual" in prompt_comparativo