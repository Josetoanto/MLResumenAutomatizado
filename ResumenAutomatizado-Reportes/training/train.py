"""Entrenamiento del pipeline de ResumenAutomatizado.

Carga los PDFs de ``documentation/reportes_ejemplo``, extrae texto (nativo u OCR)
y tablas, detecta la plantilla dominante clusterizando las estructuras de columnas
con similitud coseno de scikit-learn, calcula KPIs, genera resumenes de prueba con un
LLM, evalua metricas de calidad y registra parametros, metricas y artefactos en MLflow.

Un PDF que falle no detiene el pipeline: se registra el fallo y se continua con el resto.

Uso::

    python -m training.train --pdf-dir documentation/reportes_ejemplo \\
        --mlflow-uri http://localhost:5000
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import yaml

try:
    import camelot
except ImportError:  # pragma: no cover - opcional
    camelot = None

try:
    import fitz  # PyMuPDF
except ImportError:  # pragma: no cover
    fitz = None

import pdfplumber
import pytesseract
from PIL import Image
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

import mlflow

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - el fallback heuristico cubre la ausencia
    OpenAI = None

_logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# ---------------------------------------------------------------------------
# Rutas por defecto relativas a la raiz del proyecto.
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PDFS_DIR = _ROOT / "documentation" / "reportes_ejemplo"
DEFAULT_CONFIG_PATH = _ROOT / "config" / "02-config-extraction.yaml"
DEFAULT_PREDICTIONS_DIR = _ROOT / "data" / "predicciones"

# ---------------------------------------------------------------------------
# Configuracion por defecto (misma semantica que config/02-config-extraction.yaml).
# ---------------------------------------------------------------------------
_DEFAULT_CONFIG = {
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
    "plantilla_matching": {"similarity_threshold": 0.7, "min_columns_match": 3},
    "kpi": {"periods_default": 3, "decimal_precision": 2},
    "resumen": {"max_tokens": 2000, "temperature": 0.3},
}

# Umbral de palabras nativas por pagina para decidir si se dispara OCR.
_MINIMO_PALABRAS_PAGINA = 30

DEFAULT_PROMPT_TEMPLATE = (
    "Genera un resumen ejecutivo en espanol a partir de los datos extraidos de "
    "un reporte. Incluye los KPIs mas relevantes y su evolucion.\n\n"
    "Archivo: {archivo}\n"
    "Texto extraido (truncado): {texto}\n"
    "KPIs calculados: {kpis}"
)


# ---------------------------------------------------------------------------
# Utilidades.
# ---------------------------------------------------------------------------
def _deep_update(base: dict, overlay: dict) -> None:
    """Actualiza ``base`` en profundidad con los valores de ``overlay``."""
    for clave, valor in overlay.items():
        if isinstance(valor, dict) and isinstance(base.get(clave), dict):
            _deep_update(base[clave], valor)
        else:
            base[clave] = valor


def load_config(ruta: str | Path | None = None) -> dict:
    """Carga la configuracion YAML y la completa con los valores por defecto."""
    config = json.loads(json.dumps(_DEFAULT_CONFIG))
    if ruta and Path(ruta).exists():
        cargado = yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}
        _deep_update(config, cargado)
    else:
        _logger.info("No se encontro el archivo de configuracion, se usan valores por defecto.")
    return config


def _to_float(valor) -> float | None:
    """Convierte a float soportando separadores de miles y decimales localizados."""
    if isinstance(valor, (int, float)):
        return float(valor)
    if not isinstance(valor, str):
        return None
    limpio = (
        valor.strip()
        .replace("$", "")
        .replace(" ", "")
        .replace("%", "")
        .replace("\u2212", "-")
    )
    if not limpio:
        return None
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        partes = limpio.split(",")
        if len(partes) == 2 and len(partes[1]) == 3:
            limpio = limpio.replace(",", "")
        elif len(partes) > 2:
            limpio = limpio.replace(",", "")
        else:
            limpio = limpio.replace(",", ".")
    elif "." in limpio:
        if limpio.count(".") > 2:
            limpio = limpio.replace(".", "")
    try:
        return float(limpio)
    except ValueError:
        return None


def _limpiar_celda(valor) -> str:
    if valor is None:
        return ""
    texto = str(valor).strip().replace("\n", " ")
    return texto


def _limpiar_columnas(encabezado: list) -> list[str]:
    columnas: list[str] = []
    vistos: set[str] = set()
    for raw in encabezado:
        col = _limpiar_celda(raw)
        if not col:
            col = "columna_sin_nombre"
        sufijo = 2
        base = col
        while col in vistos:
            col = f"{base}_{sufijo}"
            sufijo += 1
        vistos.add(col)
        columnas.append(col)
    return list(columnas)


# ---------------------------------------------------------------------------
# Extraccion de texto.
# ---------------------------------------------------------------------------
def _normalizar_paginas(pdf: "fitz.Document", max_pages: int) -> list:
    paginas = list(pdf)
    if max_pages and max_pages > 0 and len(paginas) > max_pages:
        paginas = paginas[:max_pages]
    return paginas


def _extraer_texto_nativo(pdf: "fitz.Document", max_pages: int) -> str:
    texto = ""
    for pagina in _normalizar_paginas(pdf, max_pages):
        texto += pagina.get_text("text") + "\n"
    return texto


def _aplicar_ocr(pagina: "fitz.Page", config: dict) -> str:
    ocr_cfg = config["ocr"]
    matrix = fitz.Matrix(200 / 72, 200 / 72)
    pix = pagina.get_pixmap(matrix=matrix)
    imagen = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    pre = ocr_cfg.get("preprocess", {})
    if pre.get("grayscale", True):
        imagen = imagen.convert("L")
        if pre.get("threshold"):
            imagen = imagen.point(lambda p: 255 if p > pre["threshold"] else 0)
    lenguajes = ocr_cfg.get("languages", ["spa", "eng"])
    lang = "+".join(lenguajes) if lenguajes else "spa"
    try:
        return pytesseract.image_to_string(imagen, lang=lang, config="--psm 6")
    except pytesseract.TesseractError as exc:
        _logger.warning("OCR fallo para una pagina: %s", exc)
        return ""


def _extraer_texto_ocr(pdf: "fitz.Document", config: dict) -> str:
    texto = ""
    for pagina in _normalizar_paginas(pdf, config["extraccion"].get("max_pages", 50)):
        texto += _aplicar_ocr(pagina, config) + "\n"
    return texto


def extract_text(pdf_path: Path, config: dict) -> tuple[str, int, bool]:
    """Extrae texto nativo y, si es demasiado pobre, aplica OCR como respaldo.

    Devuelve ``(texto, n_paginas, ocr_usado)``.
    """
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) no esta instalado.")
    with fitz.open(pdf_path) as pdf:
        paginas = _normalizar_paginas(pdf, config["extraccion"].get("max_pages", 50))
        texto = _extraer_texto_nativo(pdf, config["extraccion"].get("max_pages", 50))
        palabras = len(texto.split())
        minimo_esperado = max(1, len(paginas) * (_MINIMO_PALABRAS_PAGINA / 100))
        ocr_usado = False
        if palabras < minimo_esperado:
            _logger.info("Texto nativo pobre (%d palabras), aplicando OCR a %s", palabras, pdf_path.name)
            ocr = _extraer_texto_ocr(pdf, config)
            if len(ocr.split()) > palabras:
                texto = ocr
                ocr_usado = True
        return texto, len(paginas), ocr_usado


# ---------------------------------------------------------------------------
# Deteccion de tablas.
# ---------------------------------------------------------------------------
def _tablas_camelot(pdf_path: Path, config: dict) -> list[list[list]]:
    """Extrae tablas con camelot (requiere ghostscript/poppler)."""
    max_pages = config["extraccion"].get("max_pages", 50)
    tablas: list[list[list]] = []
    try:
        tablas_camelot = camelot.read_pdf(str(pdf_path), pages="1-END", flavor="lattice")
        for tm in tablas_camelot:
            try:
                tablas.append(tm.df.astype(str).values.tolist())
            except Exception:
                tablas.append(tm.df.fillna("").values.tolist())
            if len(tablas) >= max_pages:
                break
    except Exception as exc:  # pragma: no cover - depende del entorno
        _logger.warning("camelot fallo para %s: %s", pdf_path.name, exc)
    return tablas


def _tablas_pdfplumber(pdf_path: Path, config: dict) -> list[list[list]]:
    tablas: list[list[list]] = []
    max_pages = config["extraccion"].get("max_pages", 50)
    with pdfplumber.open(pdf_path) as pdf:
        for pagina in pdf.pages[:max_pages]:
            try:
                for extraida in pagina.extract_tables():
                    tablas.append([[c if c is not None else "" for c in fila] for fila in extraida])
            except Exception as exc:
                _logger.debug("Fallo al extraer tablas de pagina %s: %s", pagina.page_number, exc)
    return tablas


def detect_tables(pdf_path: Path, config: dict) -> list[list[list]]:
    """Detecta tablas usando el motor configurado, con pdfplumber como respaldo."""
    metodo = config["extraccion"].get("tabla_detection_method", "pdfplumber")
    tablas: list[list[list]] = []
    if metodo == "camelot" and camelot is not None:
        tablas = _tablas_camelot(pdf_path, config)
    if not tablas:
        tablas = _tablas_pdfplumber(pdf_path, config)
    cfg_min_rows = config["extraccion"].get("tabla_min_rows", 2)
    cfg_min_cols = config["extraccion"].get("tabla_min_cols", 2)
    return [t for t in tablas if len(t) >= cfg_min_rows and (len(t[0]) if t else 0) >= cfg_min_cols]


# ---------------------------------------------------------------------------
# Estructuras de columnas y deteccion de plantillas por clustering.
# ---------------------------------------------------------------------------
def extract_column_structures(pdf_path: Path, tablas: list[list[list]], config: dict) -> list[dict]:
    """Convierte las tablas en estructuras de columnas anonimizadas para clustering."""
    min_cols = config["plantilla_matching"].get("min_columns_match", 3)
    estructuras: list[dict] = []
    for idx, tabla in enumerate(tablas):
        columnas = _limpiar_columnas(tabla[0])
        if len(columnas) < min_cols:
            continue
        estructuras.append(
            {
                "archivo": pdf_path.name,
                "tabla_idx": idx,
                "columnas": columnas,
                "n_filas": max(len(tabla) - 1, 0),
            }
        )
    return estructuras


def _doc_columnas(columnas: list[str]) -> str:
    return " ".join(columnas)


def detect_best_template(estructuras: list[dict], config: dict) -> dict:
    """Clusterea las estructuras de columnas y devuelve la plantilla dominante.

    Se vectorizan los encabezados con TF-IDF, se calcula la similitud coseno entre
    cada par de tablas y se clusteriza con agglomerative (distancia = 1 - coseno).
    El representante del cluster mas grande es la plantilla ganadora.
    """
    if not estructuras:
        return {}
    umbral = config["plantilla_matching"].get("similarity_threshold", 0.7)

    vectorizer = TfidfVectorizer(lowercase=True, token_pattern=r"(?u)\b\w+\b")
    documentos = [_doc_columnas(es["columnas"]) for es in estructuras]
    vectors = vectorizer.fit_transform(documentos)
    similitud = cosine_similarity(vectors)
    distancia = 1.0 - similitud

    clustering = AgglomerativeClustering(
        n_clusters=None,
        distance_threshold=1.0 - umbral,
        metric="precomputed",
        linkage="average",
    )
    etiquetas = clustering.fit_predict(distancia)
    if len(etiquetas) == 0:
        return {}

    conteo = Counter(etiquetas.tolist())
    cluster_ganador = max(conteo, key=conteo.get)
    indices = [i for i, et in enumerate(etiquetas.tolist()) if et == cluster_ganador]

    if len(indices) == 1:
        representante = estructuras[indices[0]]
    else:
        sub = vectors[indices]
        centroide = np.asarray(sub.mean(axis=0)).ravel()
        sims = cosine_similarity(sub, centroide.reshape(1, -1)).ravel()
        representante = estructuras[indices[int(np.argmax(sims))]]

    columnas = representante["columnas"]
    nombre = "plantilla_" + "_".join(columnas[:3]).lower().replace(" ", "_") or "plantilla_generica"

    n_filas = [int(es["n_filas"]) for es in estructuras if es["columnas"] == columnas]
    return {
        "nombre": nombre,
        "columnas_esperadas": list(columnas),
        "n_filas_promedio": float(np.mean(n_filas)) if n_filas else 0.0,
        "frecuencia_relativa": float(len(indices) / len(estructuras)),
        "n_clusters": int(len(conteo)),
        "umbral_similitud": float(umbral),
        "version": 1,
    }


def match_tables_to_template(estructuras: list[dict], plantilla: dict) -> list[dict]:
    """Calcula la similitud coseno de cada tabla contra la plantilla detectada."""
    if not plantilla:
        coincidencias = []
        for es in estructuras:
            coincidencias.append({**es, "similitud": 0.0, "corresponde_plantilla": False})
        return coincidencias

    vectorizer = TfidfVectorizer(lowercase=True, token_pattern=r"(?u)\b\w+\b")
    vector_plantilla = vectorizer.fit_transform([_doc_columnas(plantilla["columnas_esperadas"])])

    coincidencias = []
    for es in estructuras:
        vec = vectorizer.transform([_doc_columnas(es["columnas"])])
        sim = float(cosine_similarity(vec, vector_plantilla)[0][0])
        coincidencias.append(
            {**es, "similitud": sim, "corresponde_plantilla": sim >= plantilla["umbral_similitud"]}
        )
    return coincidencias


# ---------------------------------------------------------------------------
# Calculo de KPIs sobre los datos extraidos.
# ---------------------------------------------------------------------------
def _detectar_columnas_numericas(tabla: dict) -> list[str]:
    columnas = tabla.get("columnas", [])
    filas = tabla.get("filas", [])
    numericas: list[str] = []
    if not columnas or not filas:
        return numericas
    for i, col in enumerate(columnas):
        valores = [_to_float(fila[i]) if i < len(fila) else None for fila in filas]
        if valores and sum(v is not None for v in valores) / len(valores) >= 0.5:
            numericas.append(col)
    return numericas


def _definiciones_kpi_por_defecto(columnas_numericas: list[str]) -> list[dict]:
    if not columnas_numericas:
        return []
    columna = columnas_numericas[0]
    return [
        {"nombre": "total", "operacion": "sum", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "promedio", "operacion": "mean", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "minimo", "operacion": "min", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "maximo", "operacion": "max", "columna": columna, "unidad": "", "decimales": 2},
        {"nombre": "variacion", "operacion": "delta", "columna": columna, "unidad": "", "decimales": 2},
    ]


def _aplicar_operacion(definicion: dict, tabla: dict, columnas_numericas: list[str]) -> float | None:
    columna = definicion.get("columna") or (columnas_numericas[0] if columnas_numericas else None)
    if columna is None:
        return None
    columnas = tabla.get("columnas", [])
    if columna not in columnas:
        return None
    idx = columnas.index(columna)
    valores = [
        _to_float(fila[idx]) if idx < len(fila) else None
        for fila in tabla.get("filas", [])
    ]
    numeros = [v for v in valores if v is not None]
    if not numeros:
        return None

    operacion = definicion.get("operacion", "sum")
    if operacion == "sum":
        return float(sum(numeros))
    if operacion == "mean":
        return float(np.mean(numeros))
    if operacion in ("min", "minimo"):
        return float(min(numeros))
    if operacion in ("max", "maximo"):
        return float(max(numeros))
    if operacion == "count":
        return float(len(numeros))
    if operacion in ("delta", "variacion"):
        return float(numeros[-1] - numeros[0])
    if operacion in ("pct_change", "variacion_porcentual"):
        if numeros[0] == 0:
            return None
        return float((numeros[-1] - numeros[0]) / abs(numeros[0]))
    if operacion in ("first", "primer"):
        return float(numeros[0])
    if operacion in ("last", "ultimo"):
        return float(numeros[-1])
    raise ValueError(f"Operacion KPI desconocida: {operacion}")


def calculate_kpis(datos_extraidos: dict, kpi_definitions: list[dict], config: dict) -> list[dict]:
    """Calcula los KPIs a partir de las tablas extraidas."""
    tablas = datos_extraidos.get("tablas", [])
    tabla_principal = tablas[0] if tablas else {"columnas": [], "filas": []}
    numericas = _detectar_columnas_numericas(tabla_principal)
    definiciones = kpi_definitions if kpi_definitions else _definiciones_kpi_por_defecto(numericas)
    decimales = config["kpi"].get("decimal_precision", 2)

    kpis: list[dict] = []
    for definicion in definiciones:
        try:
            valor = _aplicar_operacion(definicion, tabla_principal, numericas)
        except Exception as exc:
            _logger.debug("KPI '%s' no calculable: %s", definicion.get("nombre"), exc)
            valor = None
        kpis.append(
            {
                "nombre": definicion.get("nombre"),
                "valor": round(float(valor), decimales) if isinstance(valor, (int, float)) else None,
                "unidad": definicion.get("unidad", ""),
                "operacion": definicion.get("operacion"),
            }
        )
    return kpis


# ---------------------------------------------------------------------------
# Generacion de resumenes mediante LLM.
# ---------------------------------------------------------------------------
def _construir_prompt(extraccion: dict, kpis: list[dict], prompt_template: str) -> str:
    texto = (extraccion.get("texto") or "")[:8000]
    return (
        prompt_template
        .replace("{archivo}", extraccion.get("archivo", ""))
        .replace("{texto}", texto)
        .replace("{kpis}", json.dumps(kpis, ensure_ascii=False))
    )


def _resumen_heuristico(extraccion: dict, kpis: list[dict]) -> str:
    nombre = extraccion.get("archivo", "reporte")
    partes = [f"Resumen heuristico del reporte {nombre}."]
    kpis_validos = [k for k in kpis if k.get("valor") is not None]
    if kpis_validos:
        partes.append("KPIs principales: " + "; ".join(
            f"{k['nombre']}={k['valor']}{k.get('unidad','')}" for k in kpis_validos[:5]
        ))
    else:
        partes.append("No fue posible calcular KPIs a partir de los datos extraidos.")
    n_tablas = len(extraccion.get("tablas", []))
    partes.append(f"Se detectaron {n_tablas} tabla(s) en el documento.")
    return " ".join(partes)


def generate_summary(extraccion: dict, kpis: list[dict], config: dict, prompt_template: str) -> tuple[str, str]:
    """Genera el resumen con el LLM configurado; usa un fallback heuristico si no puede."""
    modelo_usado = "heuristico"
    try:
        from openai import OpenAI
    except ImportError:
        _logger.warning("openai no instalado; se genera resumen heuristico.")
        texto = _resumen_heuristico(extraccion, kpis)
        return texto, modelo_usado

    prompt = _construir_prompt(extraccion, kpis, prompt_template)
    try:
        kwargs: dict = {}
        if os.environ.get("OPENAI_BASE_URL"):
            kwargs["base_url"] = os.environ["OPENAI_BASE_URL"]
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY no esta definida.")
        cliente = OpenAI(**kwargs)
        modelo = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        respuesta = cliente.chat.completions.create(
            model=modelo,
            messages=[
                {
                    "role": "system",
                    "content": "Eres un analista de reportes. Genera resumenes concisos en espanol.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=config["resumen"].get("temperature", 0.3),
            max_tokens=config["resumen"].get("max_tokens", 2000),
        )
        texto = respuesta.choices[0].message.content.strip()
        return texto, modelo
    except Exception as exc:
        _logger.warning("Fallo al invocar LLM (%s); se genera resumen heuristico.", exc)
        return _resumen_heuristico(extraccion, kpis), modelo_usado


# ---------------------------------------------------------------------------
# Evaluacion de calidad de extraccion / resumen.
# ---------------------------------------------------------------------------
def evaluate_quality(extraccion: dict, kpis: list[dict], resumen: str, config: dict) -> dict:
    palabras = len((extraccion.get("texto") or "").split())
    n_tablas = len(extraccion.get("tablas", []))
    n_kpis_validos = sum(1 for k in kpis if k.get("valor") is not None)
    cobertura_texto = min(palabras / 100.0, 1.0)
    cobertura_tablas = min(n_tablas / 3.0, 1.0)
    cobertura_kpis = n_kpis_validos / max(len(kpis), 1)
    calidad = 0.4 * cobertura_texto + 0.4 * cobertura_tablas + 0.2 * cobertura_kpis
    return {
        "calidad_total": round(float(calidad), 4),
        "palabras_texto": int(palabras),
        "n_tablas": int(n_tablas),
        "n_kpis_validos": int(n_kpis_validos),
        "longitud_resumen": int(len(resumen.split())),
        "cobertura_texto": round(float(cobertura_texto), 4),
        "cobertura_tablas": round(float(cobertura_tablas), 4),
        "cobertura_kpis": round(float(cobertura_kpis), 4),
    }


# ---------------------------------------------------------------------------
# Procesado de un PDF.
# ---------------------------------------------------------------------------
def procesar_pdf(pdf_path: Path, config: dict, kpi_definitions: list[dict]) -> dict:
    """Procesa un PDF: texto, tablas, KPIs, resumen y calidad."""
    texto, n_paginas, ocr_usado = extract_text(pdf_path, config)
    tablas_raw = detect_tables(pdf_path, config)
    tablas = [
        {
            "columnas": _limpiar_columnas(t[0]),
            "filas": [[_limpiar_celda(c) for c in fila] for fila in t[1:]],
        }
        for t in tablas_raw
    ]
    estructuras = extract_column_structures(pdf_path, tablas_raw, config)
    extraccion = {
        "archivo": pdf_path.name,
        "texto": texto,
        "paginas": int(n_paginas),
        "palabras_texto": int(len(texto.split())),
        "ocr_usado": bool(ocr_usado),
        "tablas": tablas,
        "estructuras": estructuras,
    }

    datos_para_kpis = {"archivo": pdf_path.name, "texto": texto, "tablas": tablas}
    kpis = calculate_kpis(datos_para_kpis, kpi_definitions, config)
    resumen, modelo = generate_summary(extraccion, kpis, config, DEFAULT_PROMPT_TEMPLATE)
    calidad = evaluate_quality(extraccion, kpis, resumen, config)

    return {
        "archivo": pdf_path.name,
        "extraccion": extraccion,
        "kpis": kpis,
        "resumen": resumen,
        "modelo_llm": modelo,
        "calidad": calidad,
    }


def _guardar_prediccion(resultado: dict, plantilla: dict, destino: Path) -> None:
    prediccion = {
        "archivo": resultado["archivo"],
        "datos_extraidos": resultado["extraccion"],
        "kpis": resultado["kpis"],
        "resumen": resultado["resumen"],
        "modelo_llm": resultado["modelo_llm"],
        "plantilla": plantilla.get("nombre", ""),
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(prediccion, ensure_ascii=False, indent=2), encoding="utf-8")


def _cargar_definiciones_kpi(ruta: str | None) -> list[dict]:
    if not ruta:
        return []
    path = Path(ruta)
    if not path.exists():
        _logger.error("Archivo de definiciones KPI no encontrado: %s", ruta)
        return []
    datos = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(datos, dict):
        return datos.get("kpis", [])
    return datos


# ---------------------------------------------------------------------------
# Orquestacion con MLflow.
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entrenamiento del pipeline de resumen automatizado.")
    parser.add_argument(
        "--pdf-dir", default=str(DEFAULT_PDFS_DIR),
        help="Directorio con los PDFs de ejemplo.",
    )
    parser.add_argument(
        "--mlflow-uri", default="http://localhost:5000",
        help="URI del servidor de seguimiento de MLflow.",
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Configuracion YAML.")
    parser.add_argument(
        "--experiment-name", default="resumen-automatizado-entrenamiento",
        help="Nombre del experimento en MLflow.",
    )
    parser.add_argument(
        "--output-dir", default=str(DEFAULT_PREDICTIONS_DIR),
        help="Directorio donde se guardan las predicciones (JSON) por PDF.",
    )
    parser.add_argument(
        "--kpi-definitions", default=None,
        help="JSON opcional con las definiciones de KPIs a calcular.",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    pdf_dir = Path(args.pdf_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not pdf_dir.exists():
        _logger.error("El directorio de PDFs no existe: %s", pdf_dir)
        return 2
    pdfs = sorted(list(pdf_dir.glob("*.pdf")) + list(pdf_dir.glob("*.PDF")))
    if not pdfs:
        _logger.error("No se encontraron PDFs en %s", pdf_dir)
        return 2

    kpi_definitions = _cargar_definiciones_kpi(args.kpi_definitions)

    mlflow.set_tracking_uri(args.mlflow_uri)
    mlflow.set_experiment(args.experiment_name)

    with mlflow.start_run(run_name="entrenamiento-resumen-automatizado") as run:
        mlflow.log_params(
            {
                "pdf_dir": str(pdf_dir),
                "n_pdfs": len(pdfs),
                "metodo_tablas": config["extraccion"].get("tabla_detection_method", "pdfplumber"),
                "umbral_similitud": config["plantilla_matching"].get("similarity_threshold", 0.7),
                "modelo_llm": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                "kpi_definitions": len(kpi_definitions),
            }
        )

        # --- Pase 1: extraccion de todos los PDFs (un fallo no detiene el run). ---
        resultados: dict[str, dict] = {}
        fallos: list[str] = []
        estructuras_acumuladas: list[dict] = []
        for pdf in pdfs:
            try:
                resultado = procesar_pdf(pdf, config, kpi_definitions)
                resultados[pdf.name] = resultado
                estructuras_acumuladas.extend(resultado["extraccion"].get("estructuras", []))
                with mlflow.start_run(nested=True, run_name=f"pdf-{pdf.name}") as hijos:
                    mlflow.log_params(
                        {
                            "archivo": pdf.name,
                            "paginas": resultado["extraccion"].get("paginas", 0),
                            "ocr_usado": resultado["extraccion"].get("ocr_usado", False),
                        }
                    )
                    mlflow.log_metrics(resultado["calidad"])
            except Exception:
                fallos.append(pdf.name)
                _logger.exception("Fallo al procesar el PDF %s", pdf.name)
                continue

        # --- Pase 2: detectar la plantilla dominante por clustering. ---
        plantilla = detect_best_template(estructuras_acumuladas, config)
        _logger.info("Plantilla detectada: %s", plantilla.get("nombre", "<ninguna>"))
        mlflow.log_dict(plantilla, "plantilla.json")
        (output_dir / "plantilla.json").write_text(
            json.dumps(plantilla, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # --- Pase 3: ajustar cada extraccion a la plantilla, guardar predicciones. ---
        coincidencias = match_tables_to_template(estructuras_acumuladas, plantilla)
        para_reporte: list[dict] = []
        for pdf_name, resultado in resultados.items():
            coincidencias_pdf = [c for c in coincidencias if c["archivo"] == pdf_name]
            max_sim = max((c["similitud"] for c in coincidencias_pdf), default=0.0)
            resultado["similitud_plantilla"] = max_sim
            resultado["plantilla"] = plantilla.get("nombre", "")
            para_reporte.append(
                {
                    "archivo": pdf_name,
                    "similitud": round(float(max_sim), 4),
                    "corresponde": bool(coincidencias_pdf) and any(c["corresponde_plantilla"] for c in coincidencias_pdf),
                }
            )
            _guardar_prediccion(resultado, plantilla, output_dir / f"{Path(pdf_name).stem}.json")
            mlflow.log_dict(resultado, f"predicciones/{Path(pdf_name).stem}.json")

        # --- Metricas agregadas del run. ---
        mlflow.log_metrics(
            {
                "n_pdfs_procesados": len(resultados),
                "n_fallos": len(fallos),
                "calidad_promedio": float(np.mean([r["calidad"]["calidad_total"] for r in resultados.values()]))
                if resultados
                else 0.0,
                "n_estructuras": len(estructuras_acumuladas),
                "frecuencia_plantilla": plantilla.get("frecuencia_relativa", 0.0),
            }
        )

        if fallos:
            mlflow.log_dict({"archivos_fallidos": fallos}, "fallos.json")
            _logger.warning("PDFs que fallaron (%d): %s", len(fallos), ", ".join(fallos))

        _logger.info(
            "Run MLflow %s - procesados: %d, fallos: %d",
            run.info.run_id, len(resultados), len(fallos),
        )

        if vector := para_reporte:
            mlflow.log_dict(para_reporte, "coincidencias_plantilla.json")

    return 0


if __name__ == "__main__":
    sys.exit(main())