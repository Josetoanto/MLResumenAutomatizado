"""Validacion del pipeline de ResumenAutomatizado contra datos ground truth.

Compara las predicciones (``documentation/ground_truth/`` contra ``data/predicciones/``,
o los directorios que se indiquen por CLI) y calcula:

* ``extraction_accuracy``: porcentaje de campos coincidentes.
* ``kpi_accuracy``: porcentaje de KPIs dentro de la tolerancia.
* ``field_precision_per_type``: precision por tipo de campo (numerico, texto, etc.).

Genera un reporte JSON, registra las metricas en MLflow y sale con codigo 0 si
todas las metricas superan el umbral y 1 en caso contrario.

Uso::

    python -m training.validar \\
        --ground-truth-dir documentation/ground_truth/resumenes_esperados \\
        --predictions-dir data/predicciones \\
        --mlflow-uri http://localhost:5000
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import mlflow

_logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GROUND_TRUTH_DIR = _ROOT / "documentation" / "ground_truth" / "resumenes_esperados"
DEFAULT_PREDICTIONS_DIR = _ROOT / "data" / "predicciones"
DEFAULT_REPORT_DIR = _ROOT / "data" / "validacion"

_PATRON_FECHA = re.compile(
    r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}$"
)


# ---------------------------------------------------------------------------
# Inferencia de tipo y normalizacion de valores.
# ---------------------------------------------------------------------------
def _to_float(valor):
    """Convierte a float soportando separadores de miles y decimales localizados."""
    if isinstance(valor, (int, float)):
        return float(valor)
    if not isinstance(valor, str):
        return None
    limpio = (
        valor.strip()
        .replace("$", "")
        .replace(" ", "")
        .replace("%", "")
        .replace("\u2212", "-")
    )
    if not limpio:
        return None
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        partes = limpio.split(",")
        if (len(partes) == 2 and len(partes[1]) == 3) or len(partes) > 2:
            limpio = limpio.replace(",", "")
        else:
            limpio = limpio.replace(",", ".")
    elif "." in limpio:
        if limpio.count(".") > 2:
            limpio = limpio.replace(".", "")
    try:
        return float(limpio)
    except ValueError:
        return None


def _inferir_tipo(valor) -> str:
    """Clasifica un valor de ground truth en: numerico, porcentaje, booleano, fecha o texto."""
    if isinstance(valor, bool):
        return "booleano"
    if isinstance(valor, (int, float)):
        return "porcentaje" if isinstance(valor, float) and valor != int(valor) and 0 <= valor <= 1 else "numerico"
    if not isinstance(valor, str):
        return "texto"
    v = valor.strip()
    if v.lower() in {"true", "false", "si", "no", "verdadero", "falso"}:
        return "booleano"
    if v.endswith("%"):
        return "porcentaje"
    if _to_float(v) is not None:
        return "numerico"
    if _PATRON_FECHA.match(v):
        return "fecha"
    return "texto"


def _valores_coinciden(actual, esperado, tipo, tolerancia: float) -> bool:
    """Compara un valor extraido contra el ground truth segun su tipo."""
    if tipo in ("numerico", "porcentaje"):
        a = _to_float(actual)
        e = _to_float(esperado)
        if a is None or e is None:
            return False
        return abs(a - e) <= max(abs(e) * tolerancia, 1e-9)
    if tipo == "booleano":
        return str(actual).strip().lower() == str(esperado).strip().lower()
    if tipo == "fecha":
        return str(actual).strip() == str(esperado).strip()
    return str(actual).strip() == str(esperado).strip()


# ---------------------------------------------------------------------------
# Carga de ground truth y predicciones.
# ---------------------------------------------------------------------------
def _normalizar_campo_verdad(entrada) -> tuple:
    """Acepta ``{"campo": valor}`` o ``{"campo": {"valor": v, "tipo": t}}``."""
    if isinstance(entrada, dict) and set(entrada).intersection({"valor", "tipo"}):
        valor = entrada.get("valor", "")
        tipo = entrada.get("tipo") or _inferir_tipo(valor)
        return valor, tipo
    valor = entrada
    return valor, _inferir_tipo(valor)


def _cargar_ground_truth(directorio: Path) -> dict:
    """Devuelve ``{nombre_archivo: {"campos": {...}, "kpis": {...}}}``."""
    verdades: dict = {}
    if not directorio.exists():
        return verdades
    for archivo in sorted(directorio.glob("*.json")):
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            _logger.error("Ground truth ilegible %s: %s", archivo.name, exc)
            continue
        campos = {
            nombre: _normalizar_campo_verdad(valor)
            for nombre, valor in (datos.get("campos", datos) or {}).items()
        }
        kpis = {}
        for nombre, valor in (datos.get("kpis", {}) or {}).items():
            if isinstance(valor, dict):
                kpis[nombre] = (
                    valor.get("valor", valor),
                    float(valor.get("tolerancia", 0.05)),
                )
            else:
                kpis[nombre] = (valor, 0.05)
        verdades[archivo.stem] = {
            "archivo": datos.get("archivo", archivo.name),
            "campos": campos,
            "kpis": kpis,
        }
    return verdades


def _cargar_predicciones(directorio: Path) -> dict:
    """Devuelve ``{nombre_archivo: {...}}`` con ``datos_extraidos`` y ``kpis``."""
    predicciones: dict = {}
    if not directorio.exists():
        return predicciones
    for archivo in sorted(directorio.glob("*.json")):
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            _logger.error("Prediccion ilegible %s: %s", archivo.name, exc)
            continue
        predicciones[archivo.stem] = datos
    return predicciones


def _aplicar_movimientos(datos: dict) -> dict:
    """Aplana los campos extraidos: subdict ``campos`` + claves top-level no estructurales."""
    campos = {}
    extraccion = datos.get("datos_extraidos", datos)
    if not isinstance(extraccion, dict):
        return campos
    sub_campos = extraccion.get("campos")
    if isinstance(sub_campos, dict):
        campos.update(sub_campos)
    for nombre, valor in extraccion.items():
        if nombre in {"texto", "tablas", "estructuras", "archivo", "paginas", "ocr_usado", "campos"}:
            continue
        campos[nombre] = valor
    return campos


# ---------------------------------------------------------------------------
# Calculo de metricas.
# ---------------------------------------------------------------------------
def _evaluar_campos(campos_verdad: dict, campos_extraidos: dict, tolerancia: float) -> dict:
    total = len(campos_verdad)
    coincidentes = 0
    detalles = []
    por_tipo: dict[str, list[bool]] = {}
    for nombre, (esperado, tipo) in campos_verdad.items():
        actual = campos_extraidos.get(nombre)
        coincide = _valores_coinciden(actual, esperado, tipo, tolerancia)
        if coincide:
            coincidentes += 1
        por_tipo.setdefault(tipo, []).append(coincide)
        detalles.append(
            {
                "campo": nombre,
                "tipo": tipo,
                "esperado": esperado,
                "extraido": actual,
                "coincide": bool(coincide),
            }
        )
    return {
        "total": total,
        "coincidentes": coincidentes,
        "accuracy": float(coincidentes / total) if total else 1.0,
        "precision_por_tipo": {
            t: float(sum(r) / len(r)) for t, r in por_tipo.items() if r
        },
        "detalles": detalles,
    }


def _evaluar_kpis(kpis_verdad: dict, kpis_predichos: dict, tolerancia_default: float) -> dict:
    total = len(kpis_verdad)
    coincidentes = 0
    detalles = []
    for nombre, (esperado, tolerancia) in kpis_verdad.items():
        item = next((k for k in kpis_predichos if k.get("nombre") == nombre or k.get("nombre") in (nombre,)), None)
        if item is None:
            actual = None
        else:
            actual = item.get("valor")
        coincide = _valores_coinciden(actual, esperado, "numerico", tolerancia or tolerancia_default)
        if coincide:
            coincidentes += 1
        detalles.append(
            {
                "kpi": nombre,
                "esperado": esperado,
                "extraido": actual,
                "tolerancia": tolerancia or tolerancia_default,
                "coincide": bool(coincide),
            }
        )
    return {
        "total": total,
        "coincidentes": coincidentes,
        "accuracy": float(coincidentes / total) if total else 1.0,
        "detalles": detalles,
    }


# ---------------------------------------------------------------------------
# Reporte y orquestacion.
# ---------------------------------------------------------------------------
def _generar_reporte(
    prediccion_nombres, resultados_por_reporte, metricas_globales, umbrales, tolerancia_campos
) -> dict:
    return {
        "fecha_generado": datetime.now(timezone.utc).isoformat(),
        "umbrales": umbrales,
        "tolerancia_campos": tolerancia_campos,
        "metricas": metricas_globales,
        "resultado_global": (
            "pasa"
            if metricas_globales["extraction_accuracy"] >= umbrales["extraction"] >= 0
            and metricas_globales["kpi_accuracy"] >= umbrales["kpi"] >= 0
            else "falla"
        ),
        "n_predicciones_validadas": len(prediccion_nombres),
        "por_reporte": resultados_por_reporte,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validacion de extracciones contra ground truth.")
    parser.add_argument(
        "--ground-truth-dir", default=str(DEFAULT_GROUND_TRUTH_DIR),
        help="Directorio con los JSONs de ground truth.",
    )
    parser.add_argument(
        "--predictions-dir", default=str(DEFAULT_PREDICTIONS_DIR),
        help="Directorio con los JSONs de predicciones generados por training.train.",
    )
    parser.add_argument("--mlflow-uri", default="http://localhost:5000", help="URI de MLflow.")
    parser.add_argument("--experiment-name", default="resumen-automatizado-validacion")
    parser.add_argument(
        "--threshold-extraction", type=float, default=0.8,
        help="Umbral minimo de extraction_accuracy (exit code 1 si no se supera).",
    )
    parser.add_argument(
        "--threshold-kpi", type=float, default=0.8,
        help="Umbral minimo de kpi_accuracy (exit code 1 si no se supera).",
    )
    parser.add_argument(
        "--tolerance-campos", type=float, default=0.05,
        help="Tolerancia relativa para campos numericos.",
    )
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    args = parser.parse_args(argv)

    ground_truth_dir = Path(args.ground_truth_dir)
    predicciones_dir = Path(args.predictions_dir)
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    verdades = _cargar_ground_truth(ground_truth_dir)
    predicciones = _cargar_predicciones(predicciones_dir)
    if not verdades:
        _logger.error("No hay ground truth en %s", ground_truth_dir)
        return 2
    if not predicciones:
        _logger.error("No hay predicciones en %s", predicciones_dir)
        return 2

    resultados_por_reporte = []
    contadores_campo = {"total": 0, "coincidentes": 0}
    contadores_kpi = {"total": 0, "coincidentes": 0}
    precision_por_tipo_acumulada: dict[str, list[bool]] = {}

    for nombre, verdad in sorted(verdades.items()):
        if nombre not in predicciones:
            _logger.warning("No hay prediccion para %s; se omite de la validacion.", nombre)
            continue
        pred = predicciones[nombre]
        campos_extraidos = _aplicar_movimientos(pred)

        resultado_campos = _evaluar_campos(
            verdad["campos"], campos_extraidos, args.tolerance_campos
        )
        resultado_kpis = _evaluar_kpis(verdad["kpis"], pred.get("kpis", []), args.tolerance_campos)

        contadores_campo["total"] += resultado_campos["total"]
        contadores_campo["coincidentes"] += resultado_campos["coincidentes"]
        contadores_kpi["total"] += resultado_kpis["total"]
        contadores_kpi["coincidentes"] += resultado_kpis["coincidentes"]
        for tipo, precision in resultado_campos["precision_por_tipo"].items():
            precision_por_tipo_acumulada.setdefault(tipo, [])
            precision_por_tipo_acumulada[tipo].append(precision)

        resultados_por_reporte.append(
            {
                "archivo": verdad["archivo"],
                "extraction_accuracy": resultado_campos["accuracy"],
                "kpi_accuracy": resultado_kpis["accuracy"],
                "n_campos": resultado_campos["total"],
                "n_kpis": resultado_kpis["total"],
                "campo_detalles": resultado_campos["detalles"],
                "kpi_detalles": resultado_kpis["detalles"],
            }
        )

    if not resultados_por_reporte:
        _logger.error("Ninguna prediccion pudo emparejarse con el ground truth.")
        return 2

    metricas_globales = {
        "extraction_accuracy": (
            contadores_campo["coincidentes"] / contadores_campo["total"]
            if contadores_campo["total"]
            else 1.0
        ),
        "kpi_accuracy": (
            contadores_kpi["coincidentes"] / contadores_kpi["total"] if contadores_kpi["total"] else 1.0
        ),
        "field_precision_per_type": {
            tipo: float(sum(valores) / len(valores))
            for tipo, valores in precision_por_tipo_acumulada.items()
        },
        "n_campos": contadores_campo["total"],
        "n_kpis": contadores_kpi["total"],
    }

    umbrales = {
        "extraction": args.threshold_extraction,
        "kpi": args.threshold_kpi,
    }
    reporte = _generar_reporte(
        list(predicciones), resultados_por_reporte, metricas_globales, umbrales, args.tolerance_campos
    )

    ruta_reporte = report_dir / "reporte_validacion.json"
    ruta_reporte.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    _logger.info("Reporte de validacion guardado en %s", ruta_reporte)

    # --- Registro en MLflow. ---
    mlflow.set_tracking_uri(args.mlflow_uri)
    mlflow.set_experiment(args.experiment_name)
    with mlflow.start_run(run_name="validacion-resumen-automatizado") as run:
        mlflow.log_params(
            {
                "ground_truth_dir": str(ground_truth_dir),
                "predictions_dir": str(predicciones_dir),
                "threshold_extraction": args.threshold_extraction,
                "threshold_kpi": args.threshold_kpi,
                "tolerance_campos": args.tolerance_campos,
            }
        )
        mlflow.log_metric("extraction_accuracy", metricas_globales["extraction_accuracy"])
        mlflow.log_metric("kpi_accuracy", metricas_globales["kpi_accuracy"])
        for tipo, precision in metricas_globales["field_precision_per_type"].items():
            mlflow.log_metric(f"field_precision_{tipo}", precision)
        mlflow.log_artifact(str(ruta_reporte), artifact_path="validacion")
        _logger.info("Metricas registradas en run %s", run.info.run_id)

    supera_extraccion = metricas_globales["extraction_accuracy"] >= args.threshold_extraction
    supera_kpi = metricas_globales["kpi_accuracy"] >= args.threshold_kpi
    if supera_extraccion and supera_kpi:
        _logger.info(
            "Validacion OK: extraction=%.4f kpi=%.4f",
            metricas_globales["extraction_accuracy"],
            metricas_globales["kpi_accuracy"],
        )
        return 0

    _logger.error(
        "Validacion FALLIDA: extraction=%.4f (umbral %.2f) kpi=%.4f (umbral %.2f)",
        metricas_globales["extraction_accuracy"],
        args.threshold_extraction,
        metricas_globales["kpi_accuracy"],
        args.threshold_kpi,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())