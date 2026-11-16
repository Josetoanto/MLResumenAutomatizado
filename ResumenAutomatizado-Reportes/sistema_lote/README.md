# Sistema de lote: ficha temática consolidada (privado/offline)

Pipeline local para: ingesta (PDF/DOCX/XLSX/TXT) -> OCR/verificación -> indexación híbrida (BM25+embeddings) -> grafo -> tópicos -> síntesis con LLM local -> evaluación con puntajes y memoria JSON reanudable. **No envía documentos ni datos a la red.**

## Privacidad
- Modo **offline por defecto**: `sistema_lote/privacy.py` fuerza `HF/TRANSFORMERS offline` y bloquea sockets salientes en el proceso (evita descargas/llamadas accidentales).
- Solo usa rutas/modelos **locales** (`models/llm/*.gguf`, `models/embeddings/*`); si no hay embeddings locales cae a TF-IDF local.
- Datos, índices, grafo, estado y salidas quedan en `data_lote/` (ignorado por git).
- Para permitir red (no recomendado): `--allow-network`.

## Ejecución
```bash
python -m sistema_lote.pipeline doc1.pdf doc2.docx doc3.xlsx --config config_lote/settings.yaml
```
Salidas: `data_lote/outputs/ficha.md`, `ficha.scores.json`, `extraction_report.json`, estado en `data_lote/state/`.

## Dependencias (offline, preinstalar)
- Base: `pymupdf pdfplumber python-docx openpyxl pandas numpy scikit-learn rank-bm25 networkx jinja2 pyyaml`
- Embeddings (opcional, recomendado): `sentence-transformers` + modelo local en `models/embeddings/` (fallback TF-IDF si no está)
- LLM local (opcional): `llama-cpp-python` + GGUF en `models/llm/qwen2.5-7b-instruct-q4_k_m.gguf` (sin modelo usa síntesis extractiva determinista)
- OCR: `pytesseract`, `Pillow` y binario `tesseract` (spa+eng)

## Pruebas
```bash
PYTHONPATH=. .venv/bin/pytest -q tests_lote
```
