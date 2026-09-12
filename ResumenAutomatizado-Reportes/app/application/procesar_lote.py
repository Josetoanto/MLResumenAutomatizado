import hashlib
from pathlib import Path

from app.application.cargar_reporte import CargarReporte
from app.domain.entities import Reporte
from app.domain.ports import IReporteRepo


class ProcesarLote:
    """Caso de uso: procesa múltiples PDFs, deduplica por hash y extrae en batch."""

    def __init__(
        self,
        cargar_reporte: CargarReporte,
        reporte_repo: IReporteRepo,
    ):
        self._cargar = cargar_reporte
        self._reporte_repo = reporte_repo

    def execute(self, file_paths: list[str]) -> list[Reporte]:
        vistos: dict[str, str] = {}
        for r in self._reporte_repo.list_all(skip=0, limit=100000):
            vistos[r.hash_archivo] = r.nombre_archivo

        resultados: list[Reporte] = []
        errores: list[tuple[str, str]] = []
        nuevos = [p for p in file_paths if not self._duplicado(p, vistos)]

        for path in nuevos:
            try:
                reporte = self._cargar.execute(path, Path(path).name)
                resultados.append(reporte)
            except Exception as exc:
                errores.append((path, str(exc)))

        return resultados

    def _duplicado(self, file_path: str, vistos: dict[str, str]) -> bool:
        try:
            with open(file_path, "rb") as f:
                contenido = f.read()
        except OSError:
            return False
        hash_archivo = hashlib.sha256(contenido).hexdigest()
        return hash_archivo in vistos