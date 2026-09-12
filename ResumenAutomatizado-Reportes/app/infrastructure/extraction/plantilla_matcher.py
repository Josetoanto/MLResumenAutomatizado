import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.domain.entities import Plantilla

MIN_SIMILARITY = 0.3


def _columns_to_vector(nombre: str, columnas: list[str]) -> np.ndarray:
    combined = f"{nombre} {' '.join(columnas)}"
    return np.asarray([combined])


class PlantillaMatcher:
    """Compara columnas detectadas con plantillas conocidas usando similitud coseno.

    Construye vectores binarios de pertenencia de columnas y calcula la similitud
    coseno entre el conjunto detectado y cada plantilla. Devuelve la plantilla con
    mayor similitud siempre que supere el umbral configurado.
    """

    def __init__(self, threshold: float = MIN_SIMILARITY):
        self.threshold = threshold

    @staticmethod
    def _similitud(
        columnas_detectadas: list[str], columnas_plantilla: list[str]
    ) -> float:
        if not columnas_detectadas or not columnas_plantilla:
            return 0.0
        det = set(c.lower() for c in columnas_detectadas)
        plant = set(c.lower() for c in columnas_plantilla)
        interseccion = len(det & plant)
        if not interseccion:
            return 0.0
        return interseccion / (len(det) ** 0.5 * len(plant) ** 0.5)

    def match(
        self, columnas_detectadas: list[str], plantillas: list[Plantilla]
    ) -> Plantilla | None:
        if not plantillas or not columnas_detectadas:
            return None

        mejor: Plantilla | None = None
        mejor_sim = self.threshold
        for plantilla in plantillas:
            sim = self._similitud(columnas_detectadas, plantilla.columnas_esperadas)
            if sim >= mejor_sim:
                mejor = plantilla
                mejor_sim = sim
        return mejor


def match_plantilla(extracted_data: dict, plantillas: list[Plantilla]) -> Plantilla | None:
    """Selecciona la plantilla más probable usando similitud coseno.

    Compara las claves de datos extraídos con el nombre + columnas esperadas
    de cada plantilla mediante representaciones TF-IDF.
    """
    if not plantillas:
        return None

    keys = list(extracted_data.keys())
    if not keys:
        return None

    candidate_text = " ".join(keys)
    candidate_vec = _columns_to_vector(candidate_text, keys)

    vectorizer = TfidfVectorizer()
    corpus = [
        _columns_to_vector(p.nombre, p.columnas_esperadas)[0] for p in plantillas
    ]
    corpus.append(candidate_vec[0])

    try:
        tfidf = vectorizer.fit_transform(corpus)
    except ValueError:
        return plantillas[0]

    candidate_tfidf = tfidf[-1]
    plantilla_tfidfs = tfidf[:-1]

    sims = cosine_similarity(candidate_tfidf, plantilla_tfidfs).flatten()
    best_idx = int(np.argmax(sims))
    if sims[best_idx] >= MIN_SIMILARITY:
        return plantillas[best_idx]
    return None


def match_by_regex(extracted_data: dict, plantillas: list[Plantilla]) -> Plantilla | None:
    """Alternativa: usa patrones regex de la plantilla para clasificar datos."""
    for plantilla in plantillas:
        matched = True
        for campo, patron in plantilla.patrones_regex.items():
            value = extracted_data.get(campo, "")
            if value is None:
                value = ""
            if not re.search(patron, str(value)):
                matched = False
                break
        if matched:
            return plantilla
    return None
