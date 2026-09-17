import hashlib
import re
import shutil
from datetime import date
from pathlib import Path

from app.application.buckets import get_periodo_from_date
from app.config import settings
from app.domain.entities import Reporte, Extraccion
from app.domain.ports import IReporteRepo, IExtraccionRepo, IExtractor
from app.infrastructure.extraction import pdf_parser
from app.infrastructure.extraction.config import load_extraction_config
from app.infrastructure.extraction.extractor import ExtractorRegular
from app.infrastructure.extraction.pdf_parser import ParsedPDF

_MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_MESES_RE = "|".join(sorted(_MESES, key=len, reverse=True))

_PDF_DATE_RE = re.compile(r"D:(\d{4})(\d{2})(\d{2})")
_PERIODO_RE = re.compile(r"(?:19|20)\d{2}[-/](0[1-9]|1[0-2])")
_MES_ANIO_RE = re.compile(
    rf"\b({_MESES_RE})[a-z]*\s+(20\d{{2}})", re.IGNORECASE
)
_MUNICIPIO_RE = re.compile(
    r"[Mm]unicipio(?:\s+de)?\s+([A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ-]*)"
)
_PALABRA_MAYUSCULA_RE = re.compile(r"\b([A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ]{2,})\b")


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
        with source.open("rb") as f:
            if f.read(5) != b"%PDF-":
                raise ValueError("El archivo no es un PDF válido (firma %PDF ausente)")

        cfg = load_extraction_config()
        try:
            parsed = pdf_parser.parse_pdf(
                str(source), max_pages=cfg.extraccion.max_pages
            )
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

        fecha_reporte = self._obtener_fecha(parsed)
        periodo = get_periodo_from_date(fecha_reporte)

        reporte = self._reporte_repo.save(
            Reporte(
                nombre_archivo=filename,
                fecha_reporte=fecha_reporte,
                periodo=periodo,
                municipio_area=self._obtener_municipio(parsed),
                hash_archivo=hash_archivo,
                estado_procesamiento="procesando",
            )
        )

        try:
            datos, confianza = self._extractor.extract_with_confidence(
                str(destino), parsed_pdf=parsed
            )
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
    def _parse_pdf_date(raw: str | None) -> date | None:
        if not raw:
            return None
        m = _PDF_DATE_RE.search(str(raw))
        if not m:
            return None
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _fecha_desde_texto(parsed: ParsedPDF) -> date | None:
        fragmentos = [
            str(parsed.metadata.get("titulo") or ""),
            parsed.texto_completo(),
        ]
        texto = " ".join(fragmentos)

        m = _PERIODO_RE.search(texto)
        if m:
            try:
                mes = int(m.group(1))
                anio = int(texto[m.start() : m.start() + 4])
                return date(anio, mes, 1)
            except (ValueError, TypeError):
                pass

        m = _MES_ANIO_RE.search(texto)
        if m:
            try:
                return date(int(m.group(2)), _MESES[m.group(1).lower()], 1)
            except (ValueError, KeyError, TypeError):
                pass
        return None

    @classmethod
    def _obtener_fecha(cls, parsed: ParsedPDF) -> date:
        fecha = cls._parse_pdf_date(parsed.metadata.get("fecha_creacion"))
        if fecha is not None:
            return fecha
        fecha = cls._fecha_desde_texto(parsed)
        if fecha is not None:
            return fecha
        return date.today()

    @staticmethod
    def _obtener_municipio(parsed: ParsedPDF) -> str:
        fragmentos = [str(parsed.metadata.get("titulo") or "")]
        for p in parsed.pages[:2]:
            fragmentos.append(p["text"])
        for frag in fragmentos:
            m = _MUNICIPIO_RE.search(frag)
            if m:
                return m.group(1)
        for p in parsed.pages:
            m = _PALABRA_MAYUSCULA_RE.search(p["text"])
            if m:
                return m.group(1)
        return "desconocido"