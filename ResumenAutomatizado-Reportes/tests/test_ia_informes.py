from datetime import date
from unittest.mock import MagicMock

import pytest

from app.domain.entities import (
    Reporte,
    Extraccion,
    KPI,
    DocumentoMaestro,
    PropuestaIA,
    EvaluacionInforme,
    MejoraInformeResultado,
    EvaluacionResultado,
)
from app.application.informes_ia import (
    MejorarInforme,
    EvaluarInformeMaestro,
    ConsolidarInstitucional,
    GestionarPropuesta,
    CambiarEstadoAprobacion,
    ReporteNoEncontradoError,
    MaestroNoEncontradoError,
    PropuestaNoEncontradaError,
    TextoExtraidoNoDisponibleError,
    EvaluacionInformeError,
    GestionarPropuestaError,
)

pytestmark = pytest.mark.unit


class StubRepo:
    def __init__(self):
        self._entities = {}
        self._next_id = 1

    def save(self, entity):
        if entity.id is None:
            entity.id = self._next_id
            self._next_id += 1
        self._entities[entity.id] = entity
        return entity

    def get_by_id(self, id):
        return self._entities.get(id)

    def list_all(self, skip=0, limit=100):
        return list(self._entities.values())[skip : skip + limit]

    def list_by_reporte(self, reporte_id):
        return [
            e for e in self._entities.values() if e.reporte_id == reporte_id
        ]


class StubReporteRepo(StubRepo):
    def list_by_periodo(self, periodo):
        return [e for e in self._entities.values() if e.periodo == periodo]

    def get_by_hash(self, hash_archivo):
        for e in self._entities.values():
            if e.hash_archivo == hash_archivo:
                return e
        return None


class StubExtraccionRepo:
    def __init__(self):
        self._map = {}

    def save(self, entity):
        self._map[entity.reporte_id] = entity
        return entity

    def get_by_reporte_id(self, reporte_id):
        return self._map.get(reporte_id)


class StubKPIReader:
    def __init__(self, kpis=None):
        self._kpis = kpis or []

    def get_by_periodo(self, periodo):
        return [k for k in self._kpis if k.periodo == periodo]


def _reporte(periodo="2025-02", estado_procesamiento="completado"):
    return Reporte(
        nombre_archivo=f"reporte_{periodo}.pdf",
        fecha_reporte=date(2025, 2, 15),
        periodo=periodo,
        municipio_area="Centro",
        hash_archivo=f"hash_{periodo}",
        estado_procesamiento=estado_procesamiento,
    )


def _extraccion(reporte_id, texto):
    return Extraccion(
        reporte_id=reporte_id,
        datos_extraidos={
            "texto_completo": texto,
            "paginas": [{"texto": texto, "num_words": len(texto.split())}],
        },
        confianza_ocr=0.9,
        tiempo_procesamiento=0.5,
    )


def _assistente(texto_mejorado="texto mejorado", resultado_evaluacion=None):
    assistente = MagicMock()
    assistente.nombre_modelo = "mock-ia"
    assistente.mejorar_informe.return_value = MejoraInformeResultado(
        texto_mejorado=texto_mejorado,
        cambios=[{"tipo": "estructura", "descripcion": "Se agregaron secciones"}],
    )
    assistente.evaluar_contra_maestro.return_value = (
        resultado_evaluacion
        or EvaluacionResultado(
            puntaje_estructura=85.0,
            puntaje_redaccion=80.0,
            puntaje_coherencia=82.0,
            puntaje_global=82.6,
            secciones_esperadas=["Contexto"],
            secciones_presentes=["Contexto"],
            secciones_omitidas=[],
            secciones_extra=[],
            parrafos_inconsistentes=[],
            veredicto="aprobar",
            resumen_analisis="Buen cumplimiento",
        )
    )
    assistente.consolidar_institucional.return_value = (
        "# Informe institucional consolidado"
    )
    return assistente


# ---------------- MejorarInforme ----------------

def test_mejorar_informe_genera_propuesta():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    extracciones = StubExtraccionRepo()
    extracciones.save(_extraccion(reporte.id, "Texto del informe de area."))
    propuestas = StubRepo()
    assistente = _assistente()

    caso = MejorarInforme(reportes, extracciones, propuestas, assistente)
    propuesta = caso.execute(reporte.id)

    assert propuesta.tipo == "mejora_informe"
    assert propuesta.reporte_id == reporte.id
    assert propuesta.estado == "propuesta"
    assert propuesta.texto_propuesto == "texto mejorado"
    assert propuesta.texto_original == "Texto del informe de area."
    assert len(propuesta.cambios) == 1
    assert propuesta.modelo_llm_usado == "mock-ia"
    assistente.mejorar_informe.assert_called_once()


def test_mejorar_informe_reporte_inexistente_raisea():
    caso = MejorarInforme(StubReporteRepo(), StubExtraccionRepo(), StubRepo(), _assistente())
    with pytest.raises(ReporteNoEncontradoError):
        caso.execute(999)


def test_mejorar_informe_sin_extraccion_raisea():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    caso = MejorarInforme(reportes, StubExtraccionRepo(), StubRepo(), _assistente())
    with pytest.raises(TextoExtraidoNoDisponibleError):
        caso.execute(reporte.id)


def test_mejorar_informe_sin_texto_raisea():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    extracciones = StubExtraccionRepo()
    extracciones.save(
        Extraccion(
            reporte_id=reporte.id,
            datos_extraidos={"paginas": []},
            confianza_ocr=0.0,
            tiempo_procesamiento=0.0,
        )
    )
    caso = MejorarInforme(reportes, extracciones, StubRepo(), _assistente())
    with pytest.raises(TextoExtraidoNoDisponibleError):
        caso.execute(reporte.id)


# ---------------- EvaluarInformeMaestro ----------------

def test_evaluar_informe_guarda_evaluacion():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    extracciones = StubExtraccionRepo()
    extracciones.save(_extraccion(reporte.id, "Texto con Contexto presente."))
    maestros = StubRepo()
    maestro = maestros.save(
        DocumentoMaestro(
            nombre="maestro-2024",
            contenido_texto="Informe de referencia mas extenso.",
            secciones_esperadas=["Contexto", "Avances"],
        )
    )
    evaluaciones = StubRepo()
    assistente = _assistente()

    caso = EvaluarInformeMaestro(
        reportes, extracciones, maestros, evaluaciones, StubRepo(), assistente
    )
    evaluacion = caso.execute(reporte.id, maestro.id)

    assert isinstance(evaluacion, EvaluacionInforme)
    assert evaluacion.reporte_id == reporte.id
    assert evaluacion.documento_maestro_id == maestro.id
    assert evaluacion.veredicto == "aprobar"
    assert evaluacion.modelo_llm_usado == "mock-ia"
    assistente.evaluar_contra_maestro.assert_called_once()


def test_evaluar_maestro_inexistente_raisea():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    extracciones = StubExtraccionRepo()
    extracciones.save(_extraccion(reporte.id, "Texto."))
    caso = EvaluarInformeMaestro(
        reportes,
        extracciones,
        StubRepo(),
        StubRepo(),
        StubRepo(),
        _assistente(),
    )
    with pytest.raises(MaestroNoEncontradoError):
        caso.execute(reporte.id, 999)


# ---------------- ConsolidarInstitucional ----------------

def test_consolidar_institucional_solo_reportes_aprobados():
    reportes = StubReporteRepo()
    aprobado = reportes.save(_reporte())
    aprobado.estado_aprobacion = "aprobado"
    borrador = reportes.save(_reporte(periodo="2025-01"))
    borrador.estado_aprobacion = "borrador"

    extracciones = StubExtraccionRepo()
    extracciones.save(_extraccion(aprobado.id, "Informe del area aprobado."))
    extracciones.save(_extraccion(borrador.id, "Informe sin aprobar."))

    kpis = StubKPIReader(
        [KPI(reporte_id=aprobado.id, nombre_kpi="total", valor=10.0, unidad="monto", periodo="2025-02")]
    )
    propuestas = StubRepo()
    assistente = _assistente()

    caso = ConsolidarInstitucional(reportes, extracciones, kpis, propuestas, assistente)
    propuesta = caso.execute("2025-01", "2025-03", "cuatrimestral")

    assert propuesta.tipo == "consolidacion_institucional"
    assert propuesta.periodo_inicio == "2025-01"
    assert propuesta.periodo_fin == "2025-03"
    assert propuesta.reportes_incluidos == [aprobado.id]
    assert "consolidado" in propuesta.texto_propuesto
    assistente.consolidar_institucional.assert_called_once()


def test_consolidar_sin_reportes_aprobados_raisea():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    reporte.estado_aprobacion = "rechazado"
    extracciones = StubExtraccionRepo()
    extracciones.save(_extraccion(reporte.id, "Texto."))

    caso = ConsolidarInstitucional(
        reportes, extracciones, StubKPIReader(), StubRepo(), _assistente()
    )
    with pytest.raises(EvaluacionInformeError):
        caso.execute("2025-01", "2025-03", "anual")


# ---------------- GestionarPropuesta ----------------

def test_aprobar_propuesta_marca_reporte_aprobado():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    propuestas = StubRepo()
    propuesta = propuestas.save(
        PropuestaIA(reporte_id=reporte.id, tipo="mejora_informe", texto_propuesto="borrador IA")
    )

    caso = GestionarPropuesta(propuestas, reportes)
    aprobada = caso.aprobar(propuesta.id, usuario_revisor="planificacion")

    assert aprobada.estado == "aprobado"
    assert aprobada.texto_editado_humano == "borrador IA"
    assert aprobada.aprobado_en is not None
    assert reportes.get_by_id(reporte.id).estado_aprobacion == "aprobado"


def test_aprobar_propuesta_con_edicion_humana():
    reportes = StubReporteRepo()
    propuestas = StubRepo()
    propuesta = propuestas.save(
        PropuestaIA(reporte_id=None, tipo="consolidacion_institucional", texto_propuesto="x")
    )

    caso = GestionarPropuesta(propuestas, reportes)
    aprobada = caso.aprobar(propuesta.id, texto_editado="version editada por persona")

    assert aprobada.texto_editado_humano == "version editada por persona"
    assert aprobada.usuario_revisor is None


def test_rechazar_propuesta_marca_reporte_rechazado():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())
    propuestas = StubRepo()
    propuesta = propuestas.save(
        PropuestaIA(reporte_id=reporte.id, tipo="mejora_informe", texto_propuesto="x")
    )

    caso = GestionarPropuesta(propuestas, reportes)
    rechazada = caso.rechazar(propuesta.id, motivo="Estructura incompleta")

    assert rechazada.estado == "rechazado"
    assert rechazada.motivo_rechazo == "Estructura incompleta"
    assert reportes.get_by_id(reporte.id).estado_aprobacion == "rechazado"


def test_aprobar_dos_veces_raisea():
    propuestas = StubRepo()
    propuesta = propuestas.save(
        PropuestaIA(reporte_id=None, tipo="mejora_informe", texto_propuesto="x")
    )
    propuesta.estado = "aprobado"

    caso = GestionarPropuesta(propuestas, StubReporteRepo())
    with pytest.raises(GestionarPropuestaError):
        caso.aprobar(propuesta.id)


def test_rechazar_propuesta_inexistente_raisea():
    caso = GestionarPropuesta(StubRepo(), StubReporteRepo())
    with pytest.raises(PropuestaNoEncontradaError):
        caso.rechazar(999, motivo="test")


# ---------------- CambiarEstadoAprobacion ----------------

def test_cambiar_estado_aprobacion_valido():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())

    actualizado = CambiarEstadoAprobacion(reportes).execute(reporte.id, "aprobado")

    assert actualizado.estado_aprobacion == "aprobado"


def test_cambiar_estado_aprobacion_invalido():
    reportes = StubReporteRepo()
    reporte = reportes.save(_reporte())

    with pytest.raises(ValueError):
        CambiarEstadoAprobacion(reportes).execute(reporte.id, "inexistente")


def test_cambiar_estado_reporte_inexistente():
    with pytest.raises(ReporteNoEncontradoError):
        CambiarEstadoAprobacion(StubReporteRepo()).execute(999, "aprobado")