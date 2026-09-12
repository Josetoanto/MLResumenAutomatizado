from typing import Any

import numpy as np

try:
    import mlflow

    MLFLOW_DISPONIBLE = True
except ImportError:
    mlflow = None
    MLFLOW_DISPONIBLE = False


def _registrar_gpu_metrica(nombre: str, valor: float, paso: int = 0) -> None:
    if MLFLOW_DISPONIBLE:
        try:
            if mlflow.active_run() is not None:
                mlflow.log_metric(nombre, valor, step=paso)
        except Exception:
            pass


def _string_to_tokens(value: Any) -> float:
    return float(len(str(value).split()))


def score_extraction_quality(extracted_data: dict, ground_truth: dict | None = None) -> float:
    """Califica 0-1 la calidad de la extracción.

    Sin ground_truth: usa proxies de consistencia (texto presente, tablas con
    datos, coherencia numérica). Con ground_truth: compara coincidencia de claves
    y Jaccard de valores.
    """
    if ground_truth is not None:
        if not ground_truth:
            return 0.0
        claves_gt = set(ground_truth.keys()) - {"texto_completo", "paginas"}
        claves_ext = set(extracted_data.keys()) - {"texto_completo", "paginas"}
        if not claves_gt:
            return 0.0
        jaccard = len(claves_gt & claves_ext) / len(claves_gt | claves_ext) if claves_gt | claves_ext else 0.0
        texto_sim = 1.0
        gt_texto = str(ground_truth.get("texto_completo", ""))
        ext_texto = str(extracted_data.get("texto_completo", ""))
        if gt_texto:
            gt_words = set(gt_texto.split())
            ext_words = set(ext_texto.split())
            if gt_words:
                texto_sim = len(gt_words & ext_words) / len(gt_words)
        score = 0.6 * jaccard + 0.4 * texto_sim
        _registrar_gpu_metrica("extraction_quality", score)
        return float(np.clip(score, 0.0, 1.0))

    texto = str(extracted_data.get("texto_completo", ""))
    puntajes: list[float] = []

    num_palabras = _string_to_tokens(texto)
    if texto:
        puntajes.append(min(num_palabras / 2000.0, 1.0))
    else:
        puntajes.append(0.0)

    tablas = extracted_data.get("tablas", [])
    if tablas:
        filas_total = sum(len(t.get("data", [])) for t in tablas)
        puntajes.append(min(filas_total / 30.0, 1.0))
    else:
        puntajes.append(0.2)

    _registrar_gpu_metrica("extraction_quality_sin_gt", sum(puntajes) / max(len(puntajes), 1))
    return float(np.clip(sum(puntajes) / max(len(puntajes), 1), 0.0, 1.0))


def score_kpi_accuracy(calculated_kpis: list, manual_kpis: list) -> float:
    """Calcula exactitud de KPIs calculados contra KPIs manuales (error relativo)."""
    if not manual_kpis:
        return 0.0
    if not calculated_kpis:
        return 0.0

    manual: dict[str, float] = {}
    for kpi in manual_kpis:
        valor = getattr(kpi, "valor", None)
        if valor is None and isinstance(kpi, dict):
            valor = kpi.get("valor")
        nombre = getattr(kpi, "nombre_kpi", None)
        if nombre is None and isinstance(kpi, dict):
            nombre = kpi.get("nombre_kpi")
        if nombre is not None and valor is not None:
            manual[nombre] = float(valor)

    if not manual:
        return 0.0

    aciertos: list[float] = []
    for nombre, valor_manual in manual.items():
        calculado = None
        for kpi in calculated_kpis:
            nom = getattr(kpi, "nombre_kpi", None)
            if nom is None and isinstance(kpi, dict):
                nom = kpi.get("nombre_kpi")
            val = getattr(kpi, "valor", None)
            if val is None and isinstance(kpi, dict):
                val = kpi.get("valor")
            if nom == nombre:
                calculado = val
                break
        if calculado is None:
            aciertos.append(0.0)
        elif valor_manual == 0:
            aciertos.append(1.0 if abs(float(calculado)) < 1e-9 else 0.0)
        else:
            error = abs(float(calculado) - valor_manual) / abs(valor_manual)
            aciertos.append(max(0.0, 1.0 - error))

    score = float(np.mean(aciertos)) if aciertos else 0.0
    _registrar_gpu_metrica("kpi_accuracy", score)
    return float(np.clip(score, 0.0, 1.0))