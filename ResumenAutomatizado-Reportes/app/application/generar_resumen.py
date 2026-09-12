import numpy as np

from app.config import settings
from app.domain.entities import Resumen
from app.domain.ports import IResumenRepo, IResumenGenerator


class GenerarResumen:
    """Caso de uso: genera un resumen consolidado para un rango de periodos."""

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

    def execute(self, periodo_inicio: str, periodo_fin: str) -> Resumen:
        reportes = []
        kpis = []
        for r in self._reporte_reader.list_all(0, 100000):
            if periodo_inicio <= r.periodo <= periodo_fin:
                reportes.append(r)
                kpis.extend(self._kpi_reader.get_by_periodo(r.periodo))

        if not kpis:
            raise ValueError(
                f"No hay KPIs en el rango {periodo_inicio}..{periodo_fin}"
            )

        datos = self._agregar_datos(reportes)
        kpis_agrupados = self._agregar_kpis(kpis)

        texto = self._generador.generate(
            periodo_inicio,
            periodo_fin,
            datos,
            kpis_agrupados,
        )

        resumen = Resumen(
            periodo_inicio=periodo_inicio,
            periodo_fin=periodo_fin,
            reportes_incluidos=[r.id for r in reportes if r.id is not None],
            kpis_consolidados={
                k: {"valor": f"{v:.2f}", "unidad": u}
                for k, (v, u) in kpis_agrupados.items()
            },
            texto_narrativo=texto,
            modelo_llm_usado=settings.OPENAI_MODEL,
        )
        return self._resumen_repo.save(resumen)

    def _agregar_datos(self, reportes) -> dict:
        outputs: dict = {}
        outputs["num_reportes"] = float(len(reportes))
        municipios = {r.municipio_area for r in reportes}
        outputs["municipios"] = list(municipios)
        outputs["periodos"] = sorted({r.periodo for r in reportes})
        return outputs

    def _agregar_kpis(self, kpis) -> dict[str, tuple[float, str]]:
        agrupado: dict[str, list[tuple[float, str]]] = {}
        for kpi in kpis:
            agrupado.setdefault(kpi.nombre_kpi, []).append((kpi.valor, kpi.unidad))

        consolidado: dict[str, tuple[float, str]] = {}
        for nombre, valores in agrupado.items():
            unidad = valores[0][1]
            numeros = np.array([v for v, _ in valores], dtype=float)
            if unidad == "%" or nombre.startswith("promedio"):
                consolidado[nombre] = (float(np.mean(numeros)), unidad)
            else:
                consolidado[nombre] = (float(np.sum(numeros)), unidad)
        return consolidado