import json
import re
from pathlib import Path

import httpx

from app.config import settings
from app.domain.entities import MejoraInformeResultado, EvaluacionResultado
from app.domain.ports import IAssistenteInformes

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "config" / "prompts"

VEREDICTO_APROBAR = 80.0
VEREDICTO_CORREGIR = 50.0


class AssistenteInformesLLM(IAssistenteInformes):
    """Implementación de IAssistenteInformes con OpenAI.

    Sin OPENAI_API_KEY genera resultados deterministas (modo mock) para desarrollo
    y pruebas. Las propuestas/veredictos son SIEMPRE preliminares: la aprobación
    final la realiza el equipo planificador vía GestionarPropuesta/CambiarEstadoAprobacion.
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
        return _default_prompt(nombre_archivo)

    def _call_openai(self, system: str, user: str, max_tokens: int = 2500) -> str:
        if self._client is not None:
            respuesta = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                max_tokens=max_tokens,
                temperature=0.3,
            )
            return respuesta.choices[0].message.content.strip()

        if not self._api_key:
            return self._fallback(system, user)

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
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
        with httpx.Client(timeout=60.0) as http_client:
            response = http_client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"].strip()

    def _fallback(self, system: str, user: str) -> str:
        return (
            "[PROPUESTA PRELIMINAR EN MODO MOCK - no hay OPENAI_API_KEY configurada]\n"
            f"{system}\n\n{user}"
        )

    # ------------------------------------------------------------------ mejorar
    def mejorar_informe(
        self,
        texto_original: str,
        datos: dict | None = None,
    ) -> MejoraInformeResultado:
        prompt = self.cargar_prompt("mejorar_informe.txt").format(
            texto_original=texto_original,
            datos=json.dumps(datos or {}, ensure_ascii=False),
        )
        system = (
            "Genera una versión mejorada (estructura + redacción) del informe del área. "
            "Tu salida es una PROPUESTA PRELIMINAR que será revisada por el equipo planificador."
        )
        salida = self._call_openai(system, prompt)

        if not self._api_key and self._client is None:
            return self._mock_mejorar(texto_original)

        cambios = _extraer_cambios(salida)
        texto = _quitar_bloque_json(salida)
        return MejoraInformeResultado(texto_mejorado=texto, cambios=cambios)

    def _mock_mejorar(self, texto_original: str) -> MejoraInformeResultado:
        cambios = [
            {
                "tipo": "estructura",
                "descripcion": "Se propusieron títulos de sección para el informe mejorado.",
            },
            {
                "tipo": "redaccion",
                "descripcion": "Revisión gramatical y de coherencia propuesta (modo mock).",
            },
        ]
        return MejoraInformeResultado(
            texto_mejorado=(
                "# Informe POA del área (versión mejorada - propuesta)\n\n"
                "## Contexto\n"
                f"{texto_original.strip()}\n\n"
                "## Avances y compromisos\n"
                "Revisado preliminarmente por el asistente de IA (modo mock). "
                "La versión final queda sujeta a la revisión del equipo planificador."
            ),
            cambios=cambios,
        )

    # ----------------------------------------------------------------- evaluar
    def evaluar_contra_maestro(
        self,
        texto_estudiante: str,
        secciones_esperadas: list[str],
        texto_maestro: str,
    ) -> EvaluacionResultado:
        prompt = self.cargar_prompt("evaluar_maestro_estudiante.txt").format(
            secciones_esperadas=json.dumps(
                secciones_esperadas, ensure_ascii=False
            ),
            texto_maestro=texto_maestro,
            texto_estudiante=texto_estudiante,
        )
        system = (
            "Evalúa el informe del área contra el documento maestro. "
            "Devuelve únicamente el JSON pedido."
        )
        salida = self._call_openai(system, prompt, max_tokens=2000)

        if not self._api_key and self._client is None:
            return self._mock_evaluar(
                texto_estudiante, secciones_esperadas, texto_maestro
            )

        datos = _parse_json(salida)
        if not datos:
            return self._mock_evaluar(
                texto_estudiante, secciones_esperadas, texto_maestro
            )
        if not datos.get("secciones_esperadas"):
            datos["secciones_esperadas"] = secciones_esperadas
        return _evaluacion_desde_dict(datos)

    def _mock_evaluar(
        self,
        texto_estudiante: str,
        secciones_esperadas: list[str],
        texto_maestro: str,
    ) -> EvaluacionResultado:
        texto_normalizado = texto_estudiante.lower()
        presentes = [
            s
            for s in secciones_esperadas
            if s.lower() in texto_normalizado
        ]
        omitidas = [
            s for s in secciones_esperadas if s.lower() not in texto_normalizado
        ]
        extras = self._secciones_extra(
            texto_estudiante, presentes + omitidas
        )

        puntaje_estructura = (
            (len(presentes) / len(secciones_esperadas)) * 100.0
            if secciones_esperadas
            else 100.0
        )
        parrafos = [
            p.strip() for p in texto_estudiante.splitlines() if p.strip()
        ]
        parrafos_inconsistentes = [
            {"parrafo": p[:200], "razon": "Párrafo demasiado corto o inconexo"}
            for p in parrafos
            if len(p) < 40
        ][:5]
        n = max(len(parrafos), 1)
        puntaje_redaccion = max(
            0.0, 100.0 - (len(parrafos_inconsistentes) * 15.0) - (n * 2.0)
        )
        puntaje_coherencia = max(0.0, puntaje_estructura - (n * 1.0))

        puntaje_global = round(
            0.5 * puntaje_estructura
            + 0.3 * puntaje_redaccion
            + 0.2 * puntaje_coherencia,
            2,
        )
        veredicto = _veredicto(puntaje_global)

        resumen = (
            f"Elaboración preliminar (modo mock): {len(presentes)} de "
            f"{len(secciones_esperadas)} secciones esperadas presentes; "
            f"{len(parrafos_inconsistentes)} párrafos marcados para revisión."
        )

        return EvaluacionResultado(
            puntaje_estructura=round(puntaje_estructura, 2),
            puntaje_redaccion=round(puntaje_redaccion, 2),
            puntaje_coherencia=round(puntaje_coherencia, 2),
            puntaje_global=puntaje_global,
            secciones_esperadas=secciones_esperadas,
            secciones_presentes=presentes,
            secciones_omitidas=omitidas,
            secciones_extra=extras,
            parrafos_inconsistentes=parrafos_inconsistentes,
            veredicto=veredicto,
            resumen_analisis=resumen,
        )

    @staticmethod
    def _secciones_extra(texto: str, conocidas: list[str]) -> list[str]:
        marcadas = [
            "contexto",
            "actividades",
            "avances",
            "indicadores",
            "problemas",
            "proximos",
            "próximos",
            "riesgos",
            "compromisos",
        ]
        extras: list[str] = []
        for marca in marcadas:
            if marca in texto.lower():
                matches = [s for s in extras if marca == s.lower()]
                if matches:
                    continue
                if not any(marca == s.lower() or marca in s.lower() for s in conocidas):
                    extras.append(marca.capitalize())
        return extras

    # -------------------------------------------------------------- consolidar
    def consolidar_institucional(
        self,
        informes: list[dict],
        periodo_inicio: str,
        periodo_fin: str,
        tipo: str,
    ) -> str:
        prompt = self.cargar_prompt("consolidar_institucional.txt").format(
            periodo_inicio=periodo_inicio,
            periodo_fin=periodo_fin,
            tipo=tipo,
            informes=json.dumps(informes, ensure_ascii=False),
        )
        system = (
            "Genera el informe institucional consolidado (Markdown). "
            "Tu salida es una PROPUESTA PRELIMINAR para el equipo planificador."
        )
        salida = self._call_openai(system, prompt, max_tokens=3000)

        if not self._api_key and self._client is None:
            return self._mock_consolidar(informes, periodo_inicio, periodo_fin, tipo)
        return salida.strip()

    def _mock_consolidar(
        self,
        informes: list[dict],
        periodo_inicio: str,
        periodo_fin: str,
        tipo: str,
    ) -> str:
        areas = [i.get("municipio_area", f"Área {idx + 1}") for idx, i in enumerate(informes)]
        lineas_areas = "\n".join(f"- {a}" for a in areas)
        return (
            f"# Informe institucional consolidado (propuesta preliminar - modo mock)\n\n"
            f"**Período:** {periodo_inicio} a {periodo_fin}  \n"
            f"**Tipo:** {tipo}  \n\n"
            f"## Contexto institucional\n"
            f"{len(informes)} informes de área aprobados fueron integrados.\n\n"
            f"## Areas incluidas\n{lineas_areas}\n\n"
            f"## Metas globales del POA\n"
            f"La consolidación definitiva, con cifras y KPIs integrados, será elaborada "
            f"y validada por el equipo planificador antes de su difusión."
        )


def _veredicto(puntaje_global: float) -> str:
    if puntaje_global >= VEREDICTO_APROBAR:
        return "aprobar"
    if puntaje_global >= VEREDICTO_CORREGIR:
        return "corregir"
    return "rechazar"


def _quiero_json(salida: str) -> str | None:
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", salida, re.DOTALL)
    if match:
        return match.group(1)
    inicio = salida.find("{")
    fin = salida.rfind("}")
    if inicio != -1 and fin > inicio:
        return salida[inicio : fin + 1]
    return None


def _parse_json(salida: str) -> dict | None:
    texto = _quiero_json(salida)
    if not texto:
        return None
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        return None
    return datos if isinstance(datos, dict) else None


def _extraer_cambios(salida: str) -> list[dict]:
    datos = _parse_json(salida)
    if datos and isinstance(datos.get("cambios"), list):
        return datos["cambios"]
    return []


def _quitar_bloque_json(salida: str) -> str:
    datos = _parse_json(salida)
    if datos is None:
        return salida.strip()
    try:
        bloque = _quiero_json(salida)
        if bloque is None:
            return salida.strip()
        pos = salida.rfind(bloque)
        return salida[:pos].strip()
    except Exception:
        return salida.strip()


def _evaluacion_desde_dict(datos: dict) -> EvaluacionResultado:
    presentes = list(datos.get("secciones_presentes") or [])
    omitidas = list(datos.get("secciones_omitidas") or [])
    esperadas = list(datos.get("secciones_esperadas") or []) or presentes + omitidas
    extras = list(datos.get("secciones_extra") or [])
    parrafos = list(datos.get("parrafos_inconsistentes") or [])

    puntaje_global = float(datos.get("puntaje_global", 0.0))
    return EvaluacionResultado(
        puntaje_estructura=float(datos.get("puntaje_estructura", 0.0)),
        puntaje_redaccion=float(datos.get("puntaje_redaccion", 0.0)),
        puntaje_coherencia=float(datos.get("puntaje_coherencia", 0.0)),
        puntaje_global=puntaje_global,
        secciones_esperadas=esperadas,
        secciones_presentes=presentes,
        secciones_omitidas=omitidas,
        secciones_extra=extras,
        parrafos_inconsistentes=parrafos,
        veredicto=str(datos.get("veredicto", _veredicto(puntaje_global))),
        resumen_analisis=str(datos.get("resumen_analisis", "")),
    )


def _default_prompt(nombre_archivo: str) -> str:
    if nombre_archivo == "mejorar_informe.txt":
        return (
            "Mejora la estructura y redacción del siguiente informe del área. "
            "Conserva las cifras. Devuelve el texto mejorado en Markdown.\n\n{texto_original}\n\nDatos: {datos}"
        )
    if nombre_archivo == "evaluar_maestro_estudiante.txt":
        return (
            "Evalúa el informe del área contra el documento maestro y las secciones "
            "esperadas. Devuelve un JSON con puntajes (0-100) y veredicto "
            "(aprobar|corregir|rechazar).\n\nSecciones: {secciones_esperadas}\n"
            "Maestro:\n{texto_maestro}\n\nEstudiante:\n{texto_estudiante}"
        )
    return (
        "Consolida los informes de área aprobados en un informe institucional (Markdown).\n\n"
        "Período: {periodo_inicio} a {periodo_fin} ({tipo})\n\nInformes:\n{informes}"
    )