import hashlib
import shutil
from datetime import date, datetime
from pathlib import Path

from app.application.buckets import get_periodo_from_date
from app.config import settings
from app.domain.entities import Reporte, Extraccion
from app.domain.ports import IReporteRepo, IExtraccionRepo, IExtractor
from app.infrastructure.extraction import pdf_parser
from app.infrastructure.extraction.extractor import ExtractorRegular


class RegistroDuplicadoError(ValueError):
    """Se lanza cuando el PDF ya fue procesado con el mismo hash de archivo."""


class CargarReporte:
    """Caso de uso: ingesta de un reporte PDF y extracción de sus datos."""

    def __init__(
        self,
        reporte_repo: IReporteRepo,
        extraccion_repo: IExtraccionRepo,
        extractor: IExtractor | None = None,
        pdf_storage_dir: str | None = None,
    ):
        self._reporte_repo = reporte_repo
        self._extraccion_repo = extraccion_repo
        self._extractor = extractor or ExtractorRegular()
        self._storage_dir = Path(pdf_storage_dir or "data/pdfs")

    def execute(self, file_path: str, filename: str) -> Reporte:
        source = Path(file_path)
        if not source.exists():
            raise FileNotFoundError(f"Archivo no encontrado: {file_path}")
        if source.suffix.lower() != ".pdf":
            raise ValueError(f"Se esperaba un PDF, se recibió: {source.suffix}")
        if source.stat().st_size > settings.MAX_PDF_SIZE_MB * 1024 * 1024:
            raise ValueError(
                f"PDF excede el tamaño máximo de {settings.MAX_PDF_SIZE_MB} MB"
            )

        try:
            _ = pdf_parser.extract_metadata(str(source))
        except Exception:
            raise ValueError("PDF inválido o corrupto: no se pudo leer el documento")

        hash_archivo = self._hash_file(source)
        existente = self._reporte_repo.get_by_hash(hash_archivo)
        if existente is not None:
            raise RegistroDuplicadoError(
                f"El PDF ya fue procesado (reporte_id={existente.id})"
            )

        self._storage_dir.mkdir(parents=True, exist_ok=True)
        destino = self._storage_dir / f"{hash_archivo}.pdf"
        if not destino.exists():
            shutil.copy2(source, destino)

        fecha_reporte = self._obtener_fecha(source)
        periodo = get_periodo_from_date(fecha_reporte)

        reporte = self._reporte_repo.save(
            Reporte(
                nombre_archivo=filename,
                fecha_reporte=fecha_reporte,
                periodo=periodo,
                municipio_area=self._obtener_municipio(source),
                hash_archivo=hash_archivo,
                estado_procesamiento="procesando",
            )
        )

        try:
            datos, confianza = self._extractor.extract_with_confidence(str(destino))
            self._extraccion_repo.save(
                Extraccion(
                    reporte_id=reporte.id,
                    datos_extraidos=datos,
                    confianza_ocr=confianza,
                    tiempo_procesamiento=float(datos.get("tiempo_procesamiento", 0.0)),
                )
            )
            reporte.estado_procesamiento = "completado"
        except Exception as exc:
            reporte.estado_procesamiento = f"error: {exc}"
            raise

        return self._reporte_repo.save(reporte)

    @staticmethod
    def _hash_file(path: Path) -> str:
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    @staticmethod
    def _obtener_fecha(path: Path) -> date:
        metadata = pdf_parser.extract_metadata(str(path))
        fecha_creacion = metadata.get("fecha_creacion")
        if fecha_creacion:
            try:
                dt = datetime.strptime(fecha_creacion, "D:%Y%m%d%H%M%S%z")
                return dt.date()
            except ValueError:
                pass
        return date.today()

    @staticmethod
    def _obtener_municipio(path: Path) -> str:
        texto = pdf_parser.extract_text(str(path))
        primera_palabra = next(
            (w.strip() for w in texto.split() if w.strip()), ""
        )
        return primera_palabra or "desconocido"