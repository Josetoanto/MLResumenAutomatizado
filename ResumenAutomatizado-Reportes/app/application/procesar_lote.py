import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from app.application.cargar_reporte import CargarReporte
from app.domain.entities import Reporte
from app.domain.ports import IReporteRepo


@dataclass
class ResultadoLote:
    reportes: list[Reporte] = field(default_factory=list)
    errores: list[dict] = field(default_factory=list)

    @property
    def procesados(self) -> int:
        return len(self.reportes)


class ProcesarLote:
    """Caso de uso: procesa múltiples PDFs, deduplica por hash y extrae en batch.

    Devuelve un ``ResultadoLote`` con los reportes procesados y los errores
    por archivo (nombre del archivo + motivo), sin abortar el lote completo.
    """

    def __init__(
        self,
        cargar_reporte: CargarReporte,
        reporte_repo: IReporteRepo,
    ):
        self._cargar = cargar_reporte
        self._reporte_repo = reporte_repo

    def execute(
        self,
        file_paths: list[str],
        nombres_originales: dict[str, str] | None = None,
    ) -> ResultadoLote:
        vistos: dict[str, str] = {}
        for r in self._reporte_repo.list_all(skip=0, limit=100000):
            vistos[r.hash_archivo] = r.nombre_archivo

        nombres = nombres_originales or {}
        resultado = ResultadoLote()
        nuevos = [p for p in file_paths if not self._duplicado(p, vistos)]

        for path in nuevos:
            try:
                nombre = nombres.get(path, Path(path).name)
                reporte = self._cargar.execute(path, nombre)
                resultado.reportes.append(reporte)
            except Exception as exc:
                resultado.errores.append(
                    {"archivo": nombres.get(path, Path(path).name), "error": str(exc)}
                )

        return resultado

    def _duplicado(self, file_path: str, vistos: dict[str, str]) -> bool:
        try:
            with open(file_path, "rb") as f:
                contenido = f.read()
        except OSError:
            return False
        hash_archivo = hashlib.sha256(contenido).hexdigest()
        return hash_archivo in vistos