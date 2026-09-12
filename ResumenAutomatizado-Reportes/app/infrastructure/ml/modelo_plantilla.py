import json
from typing import Any

import pandas as pd

try:
    import mlflow

    MLFLOW_DISPONIBLE = True
    _PyFuncBase = mlflow.pyfunc.PythonModel
except ImportError:
    mlflow = None
    MLFLOW_DISPONIBLE = False

    class _PyFuncBase:
        """Fallback para entornos sin mlflow."""

        def __init__(self, *args: Any, **kwargs: Any):
            pass

from app.config import settings


class ResumenPlantillaModel(_PyFuncBase):
    """Modelo PyFunc que serializa un extractor, definiciones de KPIs y prompt.

    El método `predict` recibe payloads con el texto extraído (o datos crudos) y
    define KPIs, devolviendo el resumen estructurado aplicando la plantilla.
    """

    def __init__(self, extractor: Any = None, kpi_defs: list[dict] | None = None, prompt_template: str = ""):
        super().__init__()
        self.extractor = extractor
        self.kpi_defs = kpi_defs or []
        self.prompt_template = prompt_template

    def predict(self, context: Any, model_input: pd.DataFrame) -> list[dict]:
        resultados: list[dict] = []
        for _, fila in model_input.iterrows():
            texto = str(fila.get("texto", ""))
            periodo = str(fila.get("periodo", ""))

            kpis: list[float] = []
            for def_kpi in self.kpi_defs:
                nombre = def_kpi.get("nombre")
                patron = def_kpi.get("pattern")
                default = def_kpi.get("default", 0.0)
                if not nombre:
                    continue
                valor = default
                if patron:
                    try:
                        import re

                        match = re.search(patron, texto)
                        if match:
                            valor = float(match.group(1).replace(",", "."))
                    except (ValueError, IndexError):
                        valor = default
                kpis.append(valor)

            respuesta = {
                "periodo": periodo,
                "kpis": {
                    def_kpi.get("nombre", f"kpi_{i}"): valor
                    for i, (def_kpi, valor) in enumerate(zip(self.kpi_defs, kpis))
                },
                "num_palabras": float(len(texto.split())),
            }
            resultados.append(respuesta)
        return resultados


def save_model(
    extractor: Any,
    kpi_defs: list[dict],
    prompt_template: str,
    model_name: str | None = None,
) -> str:
    """Guarda el modelo en MLflow y lo registra en el Model Registry."""
    if not MLFLOW_DISPONIBLE:
        raise RuntimeError("mlflow no está instalado")

    model_name = model_name or settings.MODELO_NOMBRE
    mlflow.set_tracking_uri(settings.MLFLOW_TRACKING_URI)

    with mlflow.start_run():
        artifact_path = "model"
        mlflow.pyfunc.log_model(
            artifact_path=artifact_path,
            python_model=ResumenPlantillaModel(
                extractor=extractor,
                kpi_defs=kpi_defs,
                prompt_template=prompt_template,
            ),
            artifacts={
                "kpi_defs": _write_json_artifact(kpi_defs),
                "prompt": _write_json_artifact({"prompt_template": prompt_template}),
            },
            registered_model_name=model_name,
        )
        run_id = mlflow.active_run().info.run_id
    return run_id


def load_model(model_name: str | None = None, stage: str | None = None) -> ResumenPlantillaModel:
    """Carga el modelo registrado en MLflow."""
    if not MLFLOW_DISPONIBLE:
        raise RuntimeError("mlflow no está instalado")

    model_name = model_name or settings.MODELO_NOMBRE
    stage = stage or settings.MODELO_STAGE
    mlflow.set_tracking_uri(settings.MLFLOW_TRACKING_URI)
    return mlflow.pyfunc.load_model(model_uri=f"models:/{model_name}/{stage}")


def _write_json_artifact(data: Any) -> str:
    import tempfile

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        json.dump(data, f, ensure_ascii=False)
        return f.name