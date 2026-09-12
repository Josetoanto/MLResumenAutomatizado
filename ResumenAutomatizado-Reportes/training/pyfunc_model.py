"""Modelo PyFunc de MLflow para el pipeline de ResumenAutomatizado.

Envuelve el pipeline de extraccion en un modelo ``mlflow.pyfunc.PythonModel``
para poder servirlo y registrarlo en el Model Registry de MLflow.

La ``predict()`` recibe un dict (o un DataFrame de una fila) con los datos
extraidos de un reporte, aplica la plantilla cargada, calcula los KPIs y
construye el prompt listo para el LLM.

Uso::

    from training.pyfunc_model import save_custom_model, load_custom_model

    save_custom_model(
        extractor_config=config,
        kpi_definitions=[{...}],
        prompt_template="...",
        artifact_path="modelos/resumen_plantilla",
    )
    modelo = load_custom_model("modelos/resumen_plantilla")
    resultado = modelo.predict(None, {"datos_extraidos": {...}})
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Prompt por defecto si no se provee uno al guardar el modelo.
# ---------------------------------------------------------------------------
DEFAULT_PROMPT_TEMPLATE = (
    "Genera un resumen ejecutivo en espanol a partir de los datos extraidos de "
    "un reporte. Incluye los KPIs mas relevantes y su evolucion.\n\n"
    "Datos extraidos: {datos_extraidos}\n"
    "KPIs calculados: {kpis}"
)

# Claves de artefactos usadas al guardar el modelo con save_model().
_ARTIFACT_KEY_CONFIG = "extractor_config"
_ARTIFACT_KEY_KPIS = "kpi_definitions"
_ARTIFACT_KEY_PROMPT = "prompt_template"
_ARTIFACT_KEY_PLANTILLA = "plantilla"

_ARCHIVOS_ARTEFACTOS = {
    _ARTIFACT_KEY_CONFIG: "extractor_config.json",
    _ARTIFACT_KEY_KPIS: "kpi_definitions.json",
    _ARTIFACT_KEY_PROMPT: "prompt_template.txt",
    _ARTIFACT_KEY_PLANTILLA: "plantilla.json",
}


# ---------------------------------------------------------------------------
# Utilidades de lectura / parseo.
# ---------------------------------------------------------------------------
def _leer_json(ruta: str, fallback):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except Exception:
        return fallback


def _to_float(valor) -> float | None:
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        limpio = valor.strip().replace(",", ".").replace("%", "").replace("$", "").replace(" ", "")
        if not limpio:
            return None
        try:
            return float(limpio)
        except ValueError:
            return None
    return None


def obtener_datos_extraidos(model_input) -> dict:
    """Normaliza el input (dict o DataFrame) a un dict de datos extraidos."""
    if isinstance(model_input, pd.DataFrame):
        if model_input.empty:
            raise ValueError("El DataFrame de entrada esta vacio.")
        if "datos_extraidos" in model_input.columns:
            raw = model_input.iloc[0]["datos_extraidos"]
        else:
            raw = model_input.iloc[0].to_dict()
    elif isinstance(model_input, dict):
        raw = model_input
    else:
        raise TypeError(
            f"Input no soportado: {type(model_input)!r}. Use dict o DataFrame."
        )

    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"No se pudo parsear 'datos_extraidos' como JSON: {exc}") from exc
    if isinstance(raw, dict):
        datos = raw
        if "datos_extraidos" in datos and isinstance(datos["datos_extraidos"], dict):
            datos = datos["datos_extraidos"]
        return datos
    raise TypeError(
        f"'datos_extraidos' debe ser un dict o JSON string, se recibio {type(raw)!r}."
    )


def _aplicar_plantilla(datos_extraidos: dict, plantilla: dict) -> dict:
    """Valida/alinea las tablas extraidas contra la plantilla cargada.

    Devuelve una copia aumentada con la informacion de alineacion; nunca
    elimina columnas del dato original para no perder informacion.
    """
    columnas_esperadas = plantilla.get("columnas_esperadas", [])
    tablas = list(datos_extraidos.get("tablas", []))
    alineaciones = []
    for tabla in tablas:
        columnas = list(tabla.get("columnas", []))
        coincidencias = [
            col for col in columnas
            if col in columnas_esperadas or col.lower() in {c.lower() for c in columnas_esperadas}
        ]
        alineaciones.append({"n_columnas": len(columnas), "coinciden_con_plantilla": coincidencias})
    resultado = dict(datos_extraidos)
    resultado["_plantilla_aplicada"] = {
        "nombre": plantilla.get("nombre", ""),
        "columnas_esperadas": columnas_esperadas,
        "alineaciones": alineaciones,
    }
    return resultado


# ---------------------------------------------------------------------------
# Calculo de KPIs (logica autocontenida para no depender de training.train).
# ---------------------------------------------------------------------------
def _detectar_columnas_numericas(tabla: dict) -> list[str]:
    columnas = tabla.get("columnas", [])
    filas = tabla.get("filas", [])
    numericas: list[str] = []
    if not columnas or not filas:
        return numericas
    for i, col in enumerate(columnas):
        valores = [_to_float(fila[i]) if i < len(fila) else None for fila in filas]
        if valores and sum(v is not None for v in valores) / len(valores) >= 0.5:
            numericas.append(col)
    return numericas


def _definiciones_por_defecto(columnas_numericas: list[str]) -> list[dict]:
    if not columnas_numericas:
        return []
    columna = columnas_numericas[0]
    return [
        {"nombre": "total", "operacion": "sum", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "promedio", "operacion": "mean", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "minimo", "operacion": "min", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "maximo", "operacion": "max", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "variacion", "operacion": "delta", "columna": columna, "unidad": "", "decimales": 2},
    ]


def _aplicar_operacion(definicion: dict, tabla: dict, columnas_numericas: list[str]) -> float | None:
    columna = definicion.get("columna") or (columnas_numericas[0] if columnas_numericas else None)
    if columna is None:
        return None
    columnas = tabla.get("columnas", [])
    if columna not in columnas:
        return None
    idx = columnas.index(columna)
    numeros = [
        _to_float(fila[idx]) if idx < len(fila) else None
        for fila in tabla.get("filas", [])
    ]
    numeros = [v for v in numeros if v is not None]
    if not numeros:
        return None

    operacion = definicion.get("operacion", "sum")
    if operacion == "sum":
        return float(sum(numeros))
    if operacion == "mean":
        return float(np.mean(numeros))
    if operacion in ("min", "minimo"):
        return float(min(numeros))
    if operacion in ("max", "maximo"):
        return float(max(numeros))
    if operacion == "count":
        return float(len(numeros))
    if operacion in ("delta", "variacion"):
        return float(numeros[-1] - numeros[0])
    if operacion in ("pct_change", "variacion_porcentual"):
        if numeros[0] == 0:
            return None
        return float((numeros[-1] - numeros[0]) / abs(numeros[0]))
    if operacion in ("first", "primer"):
        return float(numeros[0])
    if operacion in ("last", "ultimo"):
        return float(numeros[-1])
    raise ValueError(f"Operacion KPI desconocida: {operacion}")


def calcular_kpis(datos_extraidos: dict, kpi_definitions: list[dict], decimales: int = 2) -> list[dict]:
    """Calcula los KPIs a partir de los datos extraidos."""
    tablas = datos_extraidos.get("tablas", [])
    tabla_principal = tablas[0] if tablas else {"columnas": [], "filas": []}
    numericas = _detectar_columnas_numericas(tabla_principal)
    definiciones = kpi_definitions if kpi_definitions else _definiciones_por_defecto(numericas)

    kpis: list[dict] = []
    for definicion in definiciones:
        try:
            valor = _aplicar_operacion(definicion, tabla_principal, numericas)
        except Exception:
            valor = None
        kpis.append(
            {
                "nombre": definicion.get("nombre"),
                "valor": round(float(valor), decimales) if isinstance(valor, (int, float)) else None,
                "unidad": definicion.get("unidad", ""),
                "operacion": definicion.get("operacion"),
            }
        )
    return kpis


def construir_prompt(datos_extraidos: dict, kpis: list[dict], prompt_template: str) -> str:
    """Rellena la plantilla de prompt con los datos y KPIs filtrados."""
    texto = (datos_extraidos.get("texto") or "")[:8000]
    return (
        (prompt_template or DEFAULT_PROMPT_TEMPLATE)
        .replace("{archivo}", datos_extraidos.get("archivo", ""))
        .replace("{texto}", texto)
        .replace("{datos_extraidos}", json.dumps(texto or datos_extraidos, ensure_ascii=False))
        .replace("{kpis}", json.dumps(kpis, ensure_ascii=False))
    )


# ---------------------------------------------------------------------------
# Modelo PyFunc.
# ---------------------------------------------------------------------------
class ResumenPlantillaModel(mlflow.pyfunc.PythonModel):
    """Envuelve la logica de extraccion + plantilla + KPIs + prompt como modelo PyFunc."""

    def __init__(self) -> None:
        self._extractor_config: dict = {}
        self._kpi_definitions: list[dict] = []
        self._prompt_template: str = DEFAULT_PROMPT_TEMPLATE
        self._plantilla: dict = {}

    def load_context(self, context) -> None:
        """Carga los artefactos (configuracion, KPIs, prompt, plantilla) al desplegar."""
        artefactos = context.artifacts
        self._extractor_config = _leer_json(artefactos[_ARTIFACT_KEY_CONFIG], {})
        self._kpi_definitions = _leer_json(artefactos[_ARTIFACT_KEY_KPIS], []) or []
        self._plantilla = _leer_json(artefactos[_ARTIFACT_KEY_PLANTILLA], {})

        ruta_prompt = artefactos.get(_ARTIFACT_KEY_PROMPT)
        if ruta_prompt:
            try:
                self._prompt_template = Path(ruta_prompt).read_text(encoding="utf-8")
            except OSError:
                self._prompt_template = DEFAULT_PROMPT_TEMPLATE
        else:
            self._prompt_template = DEFAULT_PROMPT_TEMPLATE

    def predict(self, context, model_input) -> dict:
        """Aplica plantilla, calcula KPIs y devuelve el prompt listo para el LLM.

        ``model_input`` es un dict (o DataFrame de una fila) con los datos
        extraidos del reporte.

        Returns:
            dict con las claves ``datos_extraidos``, ``kpis`` y ``prompt_listo``.
        """
        datos = obtener_datos_extraidos(model_input)
        datos_aplicados = _aplicar_plantilla(datos, self._plantilla)
        kpis = calcular_kpis(
            datos_aplicados,
            self._kpi_definitions,
            int(self._extractor_config.get("kpi", {}).get("decimal_precision", 2)),
        )
        prompt_listo = construir_prompt(datos_aplicados, kpis, self._prompt_template)
        return {
            "datos_extraidos": datos_aplicados,
            "kpis": kpis,
            "prompt_listo": prompt_listo,
        }


# ---------------------------------------------------------------------------
# Guardado / carga.
# ---------------------------------------------------------------------------
def _escribir_json(destino: Path, contenido) -> None:
    destino.write_text(json.dumps(contenido, ensure_ascii=False, indent=2), encoding="utf-8")


def save_custom_model(
    extractor_config: dict,
    kpi_definitions: list[dict],
    prompt_template: str,
    artifact_path: str,
) -> Path:
    """Guarda un modelo PyFunc completo (config + KPIs + prompt + plantilla) en ``artifact_path``.

    La plantilla se extrae de ``extractor_config.get("plantilla")`` si existe; en caso
    contrario se guarda una plantilla generica que solo calcula KPIs sobre lo recibido.

    ``mlflow.pyfunc.save_model`` exige que el path de destino este vacio o no exista,
    y copia los artefactos dento del directorio del modelo; por eso los asset se
    preparan en un directorio temporal antes de guardar.
    """
    destino = Path(artifact_path)
    if destino.exists() and any(destino.iterdir()):
        raise FileExistsError(
            f"El path '{destino}' ya existe y no esta vacio. "
            "Use otro artifact_path o elimine el directorio antes de guardar."
        )

    plantilla = (extractor_config or {}).get("plantilla") or {
        "nombre": "plantilla_generica",
        "columnas_esperadas": [],
        "version": 1,
    }

    modulo_dir = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="model-assets-") as temp_dir:
        assets_dir = Path(temp_dir)
        _escribir_json(assets_dir / _ARCHIVOS_ARTEFACTOS[_ARTIFACT_KEY_CONFIG], extractor_config or {})
        _escribir_json(assets_dir / _ARCHIVOS_ARTEFACTOS[_ARTIFACT_KEY_KPIS], kpi_definitions or [])
        _escribir_json(assets_dir / _ARCHIVOS_ARTEFACTOS[_ARTIFACT_KEY_PLANTILLA], plantilla)
        (assets_dir / _ARCHIVOS_ARTEFACTOS[_ARTIFACT_KEY_PROMPT]).write_text(
            prompt_template or DEFAULT_PROMPT_TEMPLATE, encoding="utf-8"
        )

        mlflow.pyfunc.save_model(
            path=str(destino),
            python_model=ResumenPlantillaModel(),
            artifacts={
                clave: str(assets_dir / archivo)
                for clave, archivo in _ARCHIVOS_ARTEFACTOS.items()
            },
            pip_requirements=["mlflow", "pandas", "numpy"],
            code_paths=[str(modulo_dir)],
        )
    return destino


def load_custom_model(model_uri: str):
    """Carga un modelo guardado con :func:`save_custom_model` mediante ``model_uri``."""
    return mlflow.pyfunc.load_model(model_uri)