from datetime import datetime

from app.domain.entities import (
    Reporte,
    PropuestaIA,
    EvaluacionInforme,
    ESTADOS_APROBACION_REPORTE,
)
from app.domain.ports import (
    IAssistenteInformes,
    IReporteRepo,
    IExtraccionRepo,
    IKPIRepo,
    IDocumentoMaestroRepo,
    IPropuestaRepo,
    IEvaluacionRepo,
)


class ReporteNoEncontradoError(ValueError):
    pass


class MaestroNoEncontradoError(ValueError):
    pass


class PropuestaNoEncontradaError(ValueError):
    pass


class TextoExtraidoNoDisponibleError(ValueError):
    pass


class EvaluacionInformeError(ValueError):
    pass


class GestionarPropuestaError(ValueError):
    pass


def _texto_y_datos_extraidos(
    extraccion_repo: IExtraccionRepo, reporte_id: int
) -> tuple[str, dict]:
    extraccion = extraccion_repo.get_by_reporte_id(reporte_id)
    if extraccion is None:
        raise TextoExtraidoNoDisponibleError(
            f"El reporte {reporte_id} no tiene extracción registrada"
        )
    datos = extraccion.datos_extraidos or {}
    texto = datos.get("texto_completo") or ""
    if not texto.strip():
        paginas = datos.get("paginas") or []
        texto = "\n\n".join(
            p.get("texto", "") for p in paginas if isinstance(p, dict)
        )
    if not texto.strip():
        raise TextoExtraidoNoDisponibleError(
            f"El reporte {reporte_id} no tiene texto extraído para analizar"
        )
    return texto, datos


class MejorarInforme:
    """Caso de uso: la IA propone una versión mejorada de un informe de área."""

    def __init__(
        self,
        reporte_repo: IReporteRepo,
        extraccion_repo: IExtraccionRepo,
        propuesta_repo: IPropuestaRepo,
        assistente: IAssistenteInformes,
    ):
        self._reporte_repo = reporte_repo
        self._extraccion_repo = extraccion_repo
        self._propuesta_repo = propuesta_repo
        self._assistente = assistente

    def execute(self, reporte_id: int) -> PropuestaIA:
        reporte = self._reporte_repo.get_by_id(reporte_id)
        if reporte is None:
            raise ReporteNoEncontradoError(f"Reporte {reporte_id} no encontrado")
        if reporte.estado_procesamiento != "completado":
            raise TextoExtraidoNoDisponibleError(
                f"El reporte {reporte_id} no terminó de procesarse "
                f"(estado: {reporte.estado_procesamiento})"
            )

        texto, datos = _texto_y_datos_extraidos(self._extraccion_repo, reporte_id)
        resultado = self._assistente.mejorar_informe(texto, datos=datos)

        return self._propuesta_repo.save(
            PropuestaIA(
                reporte_id=reporte.id,
                tipo="mejora_informe",
                texto_original=texto,
                texto_propuesto=resultado.texto_mejorado,
                cambios=resultado.cambios or [],
                modelo_llm_usado=self._assistente.nombre_modelo,
            )
        )


class EvaluarInformeMaestro:
    """Caso de uso: el equipo planificador evalúa un informe contra un modelo maestro."""

    def __init__(
        self,
        reporte_repo: IReporteRepo,
        extraccion_repo: IExtraccionRepo,
        maestro_repo: IDocumentoMaestroRepo,
        evaluacion_repo: IEvaluacionRepo,
        propuesta_repo: IPropuestaRepo,
        assistente: IAssistenteInformes,
    ):
        self._reporte_repo = reporte_repo
        self._extraccion_repo = extraccion_repo
        self._maestro_repo = maestro_repo
        self._evaluacion_repo = evaluacion_repo
        self._propuesta_repo = propuesta_repo
        self._assistente = assistente

    def execute(
        self, reporte_id: int, documento_maestro_id: int
    ) -> EvaluacionInforme:
        reporte = self._reporte_repo.get_by_id(reporte_id)
        if reporte is None:
            raise ReporteNoEncontradoError(f"Reporte {reporte_id} no encontrado")

        maestro = self._maestro_repo.get_by_id(documento_maestro_id)
        if maestro is None:
            raise MaestroNoEncontradoError(
                f"Documento maestro {documento_maestro_id} no encontrado"
            )

        texto_estudiante, _ = _texto_y_datos_extraidos(
            self._extraccion_repo, reporte_id
        )
        secciones_esperadas = maestro.secciones_esperadas or []
        resultado = self._assistente.evaluar_contra_maestro(
            texto_estudiante=texto_estudiante,
            secciones_esperadas=secciones_esperadas,
            texto_maestro=maestro.contenido_texto,
        )

        evaluacion = self._evaluacion_repo.save(
            EvaluacionInforme(
                reporte_id=reporte_id,
                documento_maestro_id=documento_maestro_id,
                puntaje_estructura=resultado.puntaje_estructura,
                puntaje_redaccion=resultado.puntaje_redaccion,
                puntaje_coherencia=resultado.puntaje_coherencia,
                puntaje_global=resultado.puntaje_global,
                secciones_esperadas=resultado.secciones_esperadas,
                secciones_presentes=resultado.secciones_presentes,
                secciones_omitidas=resultado.secciones_omitidas,
                secciones_extra=resultado.secciones_extra,
                parrafos_inconsistentes=resultado.parrafos_inconsistentes or [],
                veredicto=resultado.veredicto,
                resumen_analisis=resultado.resumen_analisis,
                modelo_llm_usado=self._assistente.nombre_modelo,
            )
        )
        return evaluacion


class ConsolidarInstitucional:
    """Caso de uso: consolida los informes de área aprobados en un informe institucional."""

    def __init__(
        self,
        reporte_repo: IReporteRepo,
        extraccion_repo: IExtraccionRepo,
        kpi_reader: IKPIRepo,
        propuesta_repo: IPropuestaRepo,
        assistente: IAssistenteInformes,
    ):
        self._reporte_repo = reporte_repo
        self._extraccion_repo = extraccion_repo
        self._kpi_reader = kpi_reader
        self._propuesta_repo = propuesta_repo
        self._assistente = assistente

    def execute(
        self,
        periodo_inicio: str,
        periodo_fin: str,
        tipo: str = "cuatrimestral",
    ) -> PropuestaIA:
        reportes = [
            r
            for r in self._reporte_repo.list_all(0, 100000)
            if periodo_inicio <= r.periodo <= periodo_fin
            and r.estado_procesamiento == "completado"
            and r.estado_aprobacion == "aprobado"
        ]
        if not reportes:
            raise EvaluacionInformeError(
                f"No hay reportes de área aprobados en el rango "
                f"{periodo_inicio}..{periodo_fin}"
            )

        informes = []
        for r in reportes:
            texto = self._texto_de_reporte(r.id)
            kpis = [
                self._to_dict(k)
                for k in self._kpi_reader.get_by_periodo(r.periodo) or []
            ]
            informes.append(
                {
                    "reporte_id": r.id,
                    "municipio_area": r.municipio_area,
                    "periodo": r.periodo,
                    "texto": texto,
                    "kpis": kpis,
                }
            )

        propuesto = self._assistente.consolidar_institucional(
            informes=informes,
            periodo_inicio=periodo_inicio,
            periodo_fin=periodo_fin,
            tipo=tipo,
        )

        return self._propuesta_repo.save(
            PropuestaIA(
                reporte_id=None,
                tipo="consolidacion_institucional",
                periodo_inicio=periodo_inicio,
                periodo_fin=periodo_fin,
                reportes_incluidos=[r.id for r in reportes],
                texto_original="",
                texto_propuesto=propuesto,
                modelo_llm_usado=self._assistente.nombre_modelo,
            )
        )

    def _texto_de_reporte(self, reporte_id: int) -> str:
        try:
            texto, _ = _texto_y_datos_extraidos(self._extraccion_repo, reporte_id)
        except TextoExtraidoNoDisponibleError:
            return ""
        return texto

    @staticmethod
    def _to_dict(kpi) -> dict:
        return {
            "nombre_kpi": kpi.nombre_kpi,
            "valor": kpi.valor,
            "unidad": kpi.unidad,
            "periodo": kpi.periodo,
        }


class GestionarPropuesta:
    """Caso de uso: el equipo planificador aprueba o rechaza una propuesta de la IA."""

    def __init__(
        self,
        propuesta_repo: IPropuestaRepo,
        reporte_repo: IReporteRepo,
    ):
        self._propuesta_repo = propuesta_repo
        self._reporte_repo = reporte_repo

    def aprobar(
        self,
        propuesta_id: int,
        texto_editado: str | None = None,
        usuario_revisor: str | None = None,
    ) -> PropuestaIA:
        propuesta = self._propuesta_repo.get_by_id(propuesta_id)
        if propuesta is None:
            raise PropuestaNoEncontradaError(
                f"Propuesta {propuesta_id} no encontrada"
            )
        if propuesta.estado == "aprobado":
            raise GestionarPropuestaError("La propuesta ya está aprobada")
        if propuesta.estado == "rechazado":
            raise GestionarPropuestaError("La propuesta ya fue rechazada")

        propuesta.estado = "aprobado"
        propuesta.texto_editado_humano = texto_editado or propuesta.texto_propuesto
        propuesta.usuario_revisor = usuario_revisor
        propuesta.aprobado_en = datetime.now()
        guardada = self._propuesta_repo.save(propuesta)

        self._marcar_reporte(guardada, "aprobado")
        return guardada

    def rechazar(
        self,
        propuesta_id: int,
        motivo: str,
        usuario_revisor: str | None = None,
    ) -> PropuestaIA:
        propuesta = self._propuesta_repo.get_by_id(propuesta_id)
        if propuesta is None:
            raise PropuestaNoEncontradaError(
                f"Propuesta {propuesta_id} no encontrada"
            )
        if propuesta.estado in {"aprobado", "rechazado"}:
            raise GestionarPropuestaError(
                f"La propuesta ya está {propuesta.estado}"
            )

        propuesta.estado = "rechazado"
        propuesta.motivo_rechazo = motivo
        propuesta.usuario_revisor = usuario_revisor
        guardada = self._propuesta_repo.save(propuesta)

        self._marcar_reporte(guardada, "rechazado")
        return guardada

    def _marcar_reporte(self, propuesta: PropuestaIA, estado: str) -> None:
        if propuesta.reporte_id is None:
            return
        reporte = self._reporte_repo.get_by_id(propuesta.reporte_id)
        if reporte is None:
            return
        reporte.estado_aprobacion = estado
        self._reporte_repo.save(reporte)


class CambiarEstadoAprobacion:
    """Caso de uso: el equipo planificador actualiza el estado de aprobación de un reporte."""

    def __init__(self, reporte_repo: IReporteRepo):
        self._reporte_repo = reporte_repo

    def execute(self, reporte_id: int, estado: str) -> Reporte:
        reporte = self._reporte_repo.get_by_id(reporte_id)
        if reporte is None:
            raise ReporteNoEncontradoError(f"Reporte {reporte_id} no encontrado")
        estado_normalizado = (estado or "").strip().lower()
        if estado_normalizado not in ESTADOS_APROBACION_REPORTE:
            raise ValueError(
                f"Estado de aprobación inválido: {estado}. "
                f"Válidos: {sorted(ESTADOS_APROBACION_REPORTE)}"
            )
        reporte.estado_aprobacion = estado_normalizado
        return self._reporte_repo.save(reporte)