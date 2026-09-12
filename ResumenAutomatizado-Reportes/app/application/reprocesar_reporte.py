from pathlib import Path

from app.domain.entities import Reporte, Extraccion
from app.domain.ports import IReporteRepo, IExtraccionRepo, IKPIRepo, IExtractor
from app.infrastructure.extraction import pdf_parser
from app.infrastructure.extraction.config import load_extraction_config
from app.infrastructure.extraction.extractor import ExtractorRegular
from app.infrastructure.ml.kpi_calculator import calculate_kpis


class ReporteNoEncontradoError(ValueError):
    """Se lanza cuando el reporte a reprocesar no existe."""


class PdfOrigenFaltanteError(FileNotFoundError):
    """Se lanza cuando el PDF almacenado del reporte ya no existe en disco."""


class ReprocesarReporte:
    """Caso de uso: re-ejecuta la extracción de un reporte almacenado.

    Reemplaza la extracción y los KPIs vigentes con los del pipeline actual.
    Es la vía de recuperación cuando un reporte quedó en estado de error o
    cuando se quiere re-evaluar la extracción sin volver a subir el PDF.
    """

    def __init__(
        self,
        reporte_repo: IReporteRepo,
        extraccion_repo: IExtraccionRepo,
        kpi_repo: IKPIRepo,
        extractor: IExtractor | None = None,
        pdf_storage_dir: str | None = None,
    ):
        self._reporte_repo = reporte_repo
        self._extraccion_repo = extraccion_repo
        self._kpi_repo = kpi_repo
        self._extractor = extractor or ExtractorRegular()
        self._storage_dir = Path(pdf_storage_dir or "data/pdfs")

    def execute(self, reporte_id: int) -> Reporte:
        reporte = self._reporte_repo.get_by_id(reporte_id)
        if reporte is None:
            raise ReporteNoEncontradoError(
                f"Reporte {reporte_id} no encontrado"
            )

        pdf_path = self._storage_dir / f"{reporte.hash_archivo}.pdf"
        if not pdf_path.exists():
            raise PdfOrigenFaltanteError(
                f"PDF almacenado no encontrado para el reporte {reporte_id}"
            )

        cfg = load_extraction_config()
        try:
            parsed = pdf_parser.parse_pdf(
                str(pdf_path), max_pages=cfg.extraccion.max_pages
            )
            datos, confianza = self._extractor.extract_with_confidence(
                str(pdf_path), parsed_pdf=parsed
            )
        except Exception as exc:
            reporte.estado_procesamiento = f"error: {exc}"
            self._reporte_repo.save(reporte)
            raise

        self._extraccion_repo.delete_by_reporte_id(reporte_id)
        self._kpi_repo.delete_by_reporte_id(reporte_id)

        self._extraccion_repo.save(
            Extraccion(
                reporte_id=reporte.id,
                datos_extraidos=datos,
                confianza_ocr=confianza,
                tiempo_procesamiento=float(
                    datos.get("tiempo_procesamiento", 0.0)
                ),
            )
        )

        kpis = calculate_kpis(datos, reporte.id, reporte.periodo)
        if kpis:
            self._kpi_repo.save_bulk(kpis)

        reporte.estado_procesamiento = "completado"
        return self._reporte_repo.save(reporte)