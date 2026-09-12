import pandas as pd

from app.domain.entities import KPI


def _flatten_tablas(datos: dict) -> list[dict]:
    """Convierte las tablas detectadas en una lista de filas con columnas y página."""
    filas: list[dict] = []
    for tabla in datos.get("tablas", []):
        data = tabla.get("data", [])
        if len(data) < 2:
            continue
        headers = [str(h).strip() for h in data[0]]
        for fila in data[1:]:
            if not any(str(c).strip() for c in fila):
                continue
            fila_dict = {
                "pagina": tabla.get("page"),
                "accuracy": tabla.get("accuracy", 0.0),
            }
            for idx, header in enumerate(headers):
                if idx < len(fila):
                    fila_dict[header] = str(fila[idx]).strip()
            filas.append(fila_dict)
    return filas


def _series_numerica(valores) -> pd.Series:
    serie = pd.to_numeric(
        pd.Series(valores).astype(str).str.replace(",", "").str.replace("%", "").str.replace("$", ""),
        errors="coerce",
    )
    return serie.dropna()


def _nuevo_kpi(reporte_id, nombre_kpi, valor, unidad, periodo) -> KPI:
    return KPI(
        reporte_id=reporte_id if reporte_id is not None else 0,
        nombre_kpi=nombre_kpi,
        valor=round(float(valor), 2),
        unidad=unidad,
        periodo=periodo,
    )


def _calc_gasto_total(df: pd.DataFrame) -> float | None:
    categorias = ["categoria", "categoría", "partida", "concepto", "rubro"]
    for cat in categorias:
        if cat in df.columns:
            grupo = df.groupby(cat).sum(numeric_only=True)
            if grupo.empty:
                continue
            columna_suma = grupo.sum()
            if columna_suma.empty:
                continue
            return float(columna_suma.max())
    return None


def _kpis_de_tablas(datos: dict, reporte_id: int | None, periodo: str) -> list[KPI]:
    kpis: list[KPI] = []
    filas = _flatten_tablas(datos)
    df = pd.DataFrame(filas)

    if not df.empty:
        for columna in df.columns:
            if columna in ("pagina", "accuracy"):
                continue
            valores = pd.to_numeric(
                df[columna]
                .astype(str)
                .str.replace(",", "")
                .str.replace("%", "")
                .str.replace("$", ""),
                errors="coerce",
            ).fillna(0)
            if valores.sum() == 0:
                continue
            kpis.append(
                _nuevo_kpi(reporte_id, f"total_{columna}", float(valores.sum()), "unidades", periodo)
            )
            kpis.append(
                _nuevo_kpi(reporte_id, f"promedio_{columna}", float(valores.mean()), "unidades", periodo)
            )

    gasto_total = _calc_gasto_total(df) if not df.empty else None
    if gasto_total is not None:
        kpis.append(
            _nuevo_kpi(reporte_id, "monto_acumulado_tabla", gasto_total, "unidades", periodo)
        )
    return kpis


def _kpis_de_series(datos: dict, reporte_id: int | None, periodo: str) -> list[KPI]:
    """Procesa entradas de tipo {columna: [valores]} calculando total/promedio/variación."""
    kpis: list[KPI] = []
    for columna, valor in datos.items():
        if columna in ("kpis_anterior", "tablas", "texto_completo", "metadata", "paginas", "texto"):
            continue
        if not isinstance(valor, (list, tuple)) or len(valor) == 0:
            continue
        serie = _series_numerica(valor)
        if serie.empty:
            continue

        kpis.append(
            _nuevo_kpi(reporte_id, f"total_{columna}", float(serie.sum()), "unidades", periodo)
        )
        kpis.append(
            _nuevo_kpi(reporte_id, f"promedio_{columna}", float(serie.mean()), "unidades", periodo)
        )

        primero = float(serie.iloc[0])
        ultimo = float(serie.iloc[-1])
        if primero != 0:
            variacion = ((ultimo - primero) / abs(primero)) * 100
            kpis.append(
                _nuevo_kpi(reporte_id, f"variacion_{columna}", variacion, "%", periodo)
            )
    return kpis


def _kpis_variacion_anterior(datos: dict, kpis: list[KPI]) -> list[KPI]:
    previos = datos.get("kpis_anterior")
    if not isinstance(previos, list):
        return []
    variaciones: list[KPI] = []
    for prev in previos:
        nombre = prev.get("nombre_kpi")
        valor_previo = prev.get("valor")
        if not nombre or valor_previo is None:
            continue
        base = next(
            (k for k in kpis if k.nombre_kpi == nombre),
            None,
        )
        if base is not None and float(valor_previo) != 0:
            variacion = ((base.valor - float(valor_previo)) / abs(float(valor_previo))) * 100
            variaciones.append(
                _nuevo_kpi(
                    base.reporte_id,
                    f"variacion_{nombre}",
                    variacion,
                    "%",
                    base.periodo,
                )
            )
    return variaciones


def calculate_kpis(extracted_data: dict, reporte_id: int | None = None, periodo: str = "") -> list[KPI]:
    """Calcula KPIs de tipo totals, averages y variación porcentual.

    Soporta dos formatos de entrada:
    - Soporta tablas detectadas (formato 'tablas') o
    - series planas por columna, p.ej. {"ingresos": [100, 200, 300]}.
    """
    if not isinstance(extracted_data, dict):
        return []

    kpis: list[KPI] = []
    kpis.extend(_kpis_de_tablas(extracted_data, reporte_id, periodo))
    kpis.extend(_kpis_de_series(extracted_data, reporte_id, periodo))
    kpis.extend(_kpis_variacion_anterior(extracted_data, kpis))

    texto = extracted_data.get("texto_completo", "")
    if texto:
        kpis.append(
            _nuevo_kpi(
                reporte_id,
                "num_palabras_texto",
                float(len(str(texto).split())),
                "palabras",
                periodo,
            )
        )

    return kpis