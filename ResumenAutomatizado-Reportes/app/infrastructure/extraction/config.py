from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_RAIZ = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = _RAIZ / "config" / "02-config-extraction.yaml"

_DEFAULT_RAW: dict[str, Any] = {
    "ocr": {
        "engine": "tesseract",
        "confidence_threshold": 0.6,
        "languages": ["spa", "eng"],
        "preprocess": {"grayscale": True, "threshold": 150, "denoise": True},
    },
    "extraccion": {
        "tabla_min_rows": 2,
        "tabla_min_cols": 2,
        "tabla_detection_method": "camelot",
        "max_pages": 50,
    },
}


@dataclass
class PreprocessOptions:
    grayscale: bool = True
    threshold: int = 150
    denoise: bool = True


@dataclass
class OCROptions:
    engine: str = "tesseract"
    confidence_threshold: float = 0.6
    languages: list[str] = field(default_factory=lambda: ["spa", "eng"])
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)

    @property
    def lang_string(self) -> str:
        langs = self.languages or ["spa"]
        return "+".join(langs)


@dataclass
class ExtraccionOptions:
    tabla_min_rows: int = 2
    tabla_min_cols: int = 2
    tabla_detection_method: str = "camelot"
    max_pages: int = 50


@dataclass
class ExtractionConfig:
    ocr: OCROptions
    extraccion: ExtraccionOptions


def _deep_update(base: dict, overlay: dict) -> None:
    for clave, valor in overlay.items():
        if isinstance(valor, dict) and isinstance(base.get(clave), dict):
            _deep_update(base[clave], valor)
        else:
            base[clave] = valor


def _preprocess(pre: dict) -> PreprocessOptions:
    return PreprocessOptions(
        grayscale=bool(pre.get("grayscale", True)),
        threshold=int(pre.get("threshold", 150) or 0),
        denoise=bool(pre.get("denoise", True)),
    )


def _ocr(cfg: dict) -> OCROptions:
    return OCROptions(
        engine=str(cfg.get("engine") or "tesseract"),
        confidence_threshold=float(cfg.get("confidence_threshold", 0.6)),
        languages=[str(l) for l in cfg.get("languages") or ["spa", "eng"]],
        preprocess=_preprocess(cfg.get("preprocess") or {}),
    )


def _extraccion(cfg: dict) -> ExtraccionOptions:
    return ExtraccionOptions(
        tabla_min_rows=int(cfg.get("tabla_min_rows", 2)),
        tabla_min_cols=int(cfg.get("tabla_min_cols", 2)),
        tabla_detection_method=str(
            cfg.get("tabla_detection_method") or "camelot"
        ),
        max_pages=int(cfg.get("max_pages", 50)),
    )


def load_extraction_config(path: str | None = None) -> ExtractionConfig:
    """Carga la configuracion de extraccion desde el YAML del proyecto.

    Prioridad: argumento explicito > env ``EXTRACTION_CONFIG_PATH`` >
    ``config/02-config-extraction.yaml``. Si el archivo no existe o está
    mal formado, se usan los valores por defecto con la misma semántica de
    ``training/train.py``.
    """
    ruta = Path(path or os.getenv("EXTRACTION_CONFIG_PATH") or DEFAULT_CONFIG_PATH)
    data: dict[str, Any] = {}
    if ruta.exists():
        try:
            with ruta.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except yaml.YAMLError:
            data = {}

    import copy

    raw = copy.deepcopy(_DEFAULT_RAW)
    if isinstance(data.get("ocr"), dict):
        _deep_update(raw["ocr"], data["ocr"])
    if isinstance(data.get("extraccion"), dict):
        _deep_update(raw["extraccion"], data["extraccion"])

    return ExtractionConfig(ocr=_ocr(raw["ocr"]), extraccion=_extraccion(raw["extraccion"]))