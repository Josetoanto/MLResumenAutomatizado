import csv
import json
from pathlib import Path

from app.domain.entities import Plantilla


def load_plantillas_from_json(path: str) -> list[Plantilla]:
    """Carga plantillas desde un archivo JSON."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Archivo no encontrado: {path}")

    with file_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict):
        data = data.get("plantillas", [])

    plantillas = []
    for item in data:
        plantillas.append(
            Plantilla(
                nombre=item["nombre"],
                columnas_esperadas=item.get("columnas_esperadas", []),
                patrones_regex=item.get("patrones_regex", {}),
                ejemplo_pdf=item.get("ejemplo_pdf"),
                version=item.get("version", 1),
            )
        )
    return plantillas


def load_plantillas_from_csv(path: str) -> list[Plantilla]:
    """Carga plantillas desde un CSV. Columnas: nombre,columnas_esperadas,patrones_regex.

    `columnas_esperadas` y `patrones_regex` se interpretan como JSON cuando es
    posible; de lo contrario se separa por ';'.
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Archivo no encontrado: {path}")

    plantillas: list[Plantilla] = []
    with file_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            nombre = row.get("nombre") or row.get("Nombre")
            if not nombre:
                continue

            columnas = row.get("columnas_esperadas", "")
            columnas = _parse_json_or_split(columnas)

            patrones = row.get("patrones_regex", "")
            patrones = _parse_json_or_dict(patrones)

            plantillas.append(
                Plantilla(
                    nombre=nombre,
                    columnas_esperadas=columnas,
                    patrones_regex=patrones,
                    ejemplo_pdf=row.get("ejemplo_pdf") or None,
                    version=int(row.get("version", 1) or 1),
                )
            )
    return plantillas


def get_default_plantillas() -> list[Plantilla]:
    """Plantillas base del dominio: reporte municipal mensual."""
    return [
        Plantilla(
            nombre="Reporte Municipal Mensual",
            columnas_esperadas=[
                "categoria",
                "categoría",
                "monto",
                "partida",
                "desarrollo",
                "social",
                "infraestructura",
                "educación",
                "salud",
                "total",
            ],
            patrones_regex={
                "periodo": r"\d{4}-\d{2}",
                "total": r"[Tt]otal",
            },
            ejemplo_pdf="data/pdfs/ejemplo_reporte_municipal.pdf",
            version=1,
        ),
        Plantilla(
            nombre="Reporte Presupuestal",
            columnas_esperadas=[
                "partida",
                "presupuesto",
                "devengado",
                "pagado",
                "disponible",
            ],
            patrones_regex={
                "presupuesto": r"[Pp]resupuesto",
                "devengado": r"[Dd]evengado",
            },
            ejemplo_pdf="data/pdfs/ejemplo_reporte_presupuestal.pdf",
            version=1,
        ),
    ]


def _parse_json_or_split(raw: str) -> list[str]:
    raw = raw.strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            return [str(c) for c in parsed] if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            pass
    return [item.strip() for item in raw.split(";") if item.strip()]


def _parse_json_or_dict(raw: str) -> dict:
    raw = raw.strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            pass
    result: dict[str, str] = {}
    for pair in raw.split(";"):
        if ":" in pair:
            key, value = pair.split(":", 1)
            result[key.strip()] = value.strip()
    return result