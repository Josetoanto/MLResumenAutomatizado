from app.domain.ports import IResumenRepo, IResumenGenerator


class CompararPeriodos:
    """Caso de uso: compara KPIs y datos entre dos periodos y genera narrativa."""

    def __init__(
        self,
        resumen_repo: IResumenRepo,
        kpi_reader,
        reporte_reader,
        generador: IResumenGenerator,
    ):
        self._resumen_repo = resumen_repo
        self._kpi_reader = kpi_reader
        self._reporte_reader = reporte_reader
        self._generador = generador

    def execute(self, periodo_anterior: str, periodo_actual: str) -> dict:
        kpis_anterior = self._kpi_reader.get_by_periodo(periodo_anterior)
        kpis_actual = self._kpi_reader.get_by_periodo(periodo_actual)

        if not kpis_anterior or not kpis_actual:
            raise ValueError(
                f"Se requieren KPIs en ambos periodos para comparar "
                f"({periodo_anterior}, {periodo_actual})."
            )

        datos_anterior = self._reunir_datos(periodo_anterior)
        datos_actual = self._reunir_datos(periodo_actual)

        variaciones = self._calcular_variaciones(kpis_anterior, kpis_actual)

        narrativa = self._generador.compare(
            datos_anterior,
            [self._to_dict(k) for k in kpis_anterior],
            datos_actual,
            [self._to_dict(k) for k in kpis_actual],
        )

        return {
            "periodo_anterior": periodo_anterior,
            "periodo_actual": periodo_actual,
            "kpis_anterior": [self._to_dict(k) for k in kpis_anterior],
            "kpis_actual": [self._to_dict(k) for k in kpis_actual],
            "variaciones": variaciones,
            "narrativa": narrativa,
        }

    def _reunir_datos(self, periodo: str) -> dict:
        reportes = self._reporte_reader.list_by_periodo(periodo)
        return {
            "periodo": periodo,
            "num_reportes": float(len(reportes)),
            "municipios": list({r.municipio_area for r in reportes}),
        }

    def _calcular_variaciones(self, anterior, actual) -> dict:
        mapa_anterior = {k.nombre_kpi: k for k in anterior}
        variaciones: dict = {}
        for kpi in actual:
            prev = mapa_anterior.get(kpi.nombre_kpi)
            if prev is None or prev.valor == 0:
                continue
            variacion = ((kpi.valor - prev.valor) / abs(prev.valor)) * 100
            variaciones[kpi.nombre_kpi] = round(variacion, 2)
        return variaciones

    @staticmethod
    def _to_dict(kpi) -> dict:
        return {
            "nombre_kpi": kpi.nombre_kpi,
            "valor": kpi.valor,
            "unidad": kpi.unidad,
            "periodo": kpi.periodo,
        }