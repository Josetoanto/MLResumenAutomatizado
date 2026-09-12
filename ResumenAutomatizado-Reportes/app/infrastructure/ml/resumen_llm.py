import json
from pathlib import Path

import httpx

from app.config import settings
from app.domain.ports import IResumenGenerator

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "config" / "prompts"


def _load_prompt(name: str) -> str:
    candidates = ["resumen_general.txt", "resumen_comparativo.txt"]
    if name == "comparar":
        candidates = ["resumen_comparativo.txt"]

    for filename in candidates:
        path = PROMPTS_DIR / filename
        if path.exists():
            return path.read_text(encoding="utf-8")
    return _default_prompt(name)


def _default_prompt(name: str) -> str:
    if name == "resumen":
        return (
            "Eres un analista financiero experto. Redacta un resumen narrativo "
            "en español, claro y conciso, con base en los siguientes datos y KPIs.\n\n"
            "Periodo: de {periodo_inicio} a {periodo_fin}\n\n"
            "Datos:\n{datos_extraidos}\n\nKPIs:\n{kpis}"
        )
    return (
        "Eres un analista financiero experto. Compara los datos y KPIs de dos "
        "periodos y redacta un análisis narrativo en español destacando variaciones "
        "y tendencias.\n\nPeriodo anterior:\nDatos: {datos_anterior}\nKPIs: {kpis_anterior}\n\n"
        "Periodo actual:\nDatos: {datos_actual}\nKPIs: {kpis_actual}\n\nVariaciones: {variaciones}"
    )


class ResumenLLM(IResumenGenerator):
    """Implementación de IResumenGenerator usando OpenAI.

    Si se inyecta un `client` compatible con el SDK de OpenAI (contiene
    `chat.completions.create`), se usa directamente. Si hay `OPENAI_API_KEY`
    se llama a la API vía httpx. Sin API key se genera un mock determinista
    para desarrollo y pruebas.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        prompts_dir: str | None = None,
        client=None,
        nombre_modelo: str | None = None,
    ):
        self._api_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        self._model = model if model is not None else settings.OPENAI_MODEL
        self._prompts_dir = Path(prompts_dir) if prompts_dir else PROMPTS_DIR
        self._client = client
        self.nombre_modelo = nombre_modelo or self._model

    def cargar_prompt(self, nombre_archivo: str) -> str:
        path = self._prompts_dir / nombre_archivo
        if path.exists():
            return path.read_text(encoding="utf-8")
        if nombre_archivo.startswith("resumen_general"):
            return _load_prompt("resumen")
        return _load_prompt("comparar")

    def _call_openai(self, system: str, user: str) -> str:
        if self._client is not None:
            respuesta = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                max_tokens=2000,
                temperature=0.3,
            )
            return respuesta.choices[0].message.content.strip()

        if not self._api_key:
            return self._mock(f"{system}\n\n{user}")

        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": 2000,
            "temperature": 0.3,
        }
        with httpx.Client(timeout=60.0) as http_client:
            response = http_client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"].strip()

    def _mock(self, content: str) -> str:
        return (
            "[RESUMEN GENERADO EN MODO MOCK - no hay OPENAI_API_KEY configurada]\n"
            + content
        )

    def generate(
        self,
        periodo_inicio: str,
        periodo_fin: str,
        datos: dict,
        kpis: list[dict],
    ) -> str:
        prompt = self.cargar_prompt("resumen_general.txt").format(
            periodo_inicio=periodo_inicio,
            periodo_fin=periodo_fin,
            datos_extraidos=json.dumps(datos, ensure_ascii=False),
            kpis=json.dumps(kpis, ensure_ascii=False),
        )
        system = (
            f"Resumen ejecutivo del periodo {periodo_inicio} a {periodo_fin}. "
            "Genera únicamente el texto del resumen en Markdown."
        )
        return self._call_openai(system, prompt)

    def compare(
        self,
        datos_anterior: dict,
        kpis_anterior: list[dict],
        datos_actual: dict,
        kpis_actual: list[dict],
    ) -> str:
        variaciones = self._compute_variaciones(kpis_anterior, kpis_actual)
        prompt = self.cargar_prompt("resumen_comparativo.txt").format(
            periodo_anterior=datos_anterior.get("periodo", "anterior"),
            periodo_actual=datos_actual.get("periodo", "actual"),
            datos_anterior=json.dumps(datos_anterior, ensure_ascii=False),
            kpis_anterior=json.dumps(kpis_anterior, ensure_ascii=False),
            datos_actual=json.dumps(datos_actual, ensure_ascii=False),
            kpis_actual=json.dumps(kpis_actual, ensure_ascii=False),
            variaciones=json.dumps(variaciones, ensure_ascii=False),
        )
        system = "Genera únicamente el texto del análisis comparativo en Markdown."
        return self._call_openai(system, prompt)

    @staticmethod
    def _compute_variaciones(kpis_anterior: list[dict], kpis_actual: list[dict]) -> dict:
        mapa = {}
        for kpi in kpis_anterior:
            mapa[kpi.get("nombre_kpi")] = kpi.get("valor")
        variaciones = {}
        for kpi in kpis_actual:
            nombre = kpi.get("nombre_kpi")
            prev = mapa.get(nombre)
            if prev is None or float(prev) == 0:
                continue
            variaciones[nombre] = round(
                ((float(kpi.get("valor", 0)) - float(prev)) / abs(float(prev))) * 100, 2
            )
        return variaciones