# Bitacora de desarrollo

- 2026-09-13: Se crea la bitacora para registrar avances del proyecto.
- 2026-09-13: Arquitectura hexagonal: dominio, casos de uso e infraestructura.
- 2026-09-13: cargar_reporte recibe el PDF, lo guarda y dispara la extraccion.
- 2026-09-13: pdf_parser obtiene texto y tablas por pagina.
- 2026-09-14: ocr.py se usa cuando la pagina no tiene capa de texto.
- 2026-09-17: tabla_detector identifica encabezados y filas de KPIs.
- 2026-09-17: Se compara la estructura del reporte contra plantillas conocidas.
- 2026-09-18: Pendiente: normalizar fechas y nombres de periodos.
- 2026-09-21: Umbrales de confianza y rutas de plantillas configurables.
- 2026-09-22: models.py define reportes, resumenes y KPIs.
- 2026-09-22: repos.py encapsula las consultas; session.py maneja conexiones.
- 2026-09-24: /health para monitoreo; /reportes para carga y consulta.
- 2026-09-25: kpi_calculator obtiene indicadores agregados por periodo.
- 2026-09-25: Router kpis expone indicadores por reporte y periodo.
- 2026-09-26: Se asigna puntaje de calidad a la extraccion.
- 2026-09-26: resumen_llm arma el prompt a partir de resumen_general.txt.
- 2026-09-26: resumen_general, resumen_comparativo, mejorar_informe y otros.
- 2026-09-27: comparar_periodos calcula variaciones entre reportes.
