# Ficha temática consolidada

## Tema central
{{ central_topic }}

## Subtemas
{% for t in topics -%}
- **{{ t.label }}** ({{ t.size }} doc(s), cobertura {{ t.coverage_pct }}%): {{ t.summary }}
{% endfor %}

## Hallazgos clave
{% for h in findings -%}
- {{ h }}
{% endfor %}

## Fuentes
| Doc | Página/Sección | Evidencia |
|-----|-----------------|-----------|
{% for s in sources -%}
| {{ s.doc_id }} | {{ s.page }} {{ s.section }} | {{ s.snippet }} |
{% endfor %}

## Documentos procesados y calidad de extracción
| Doc | Tipo | Puntaje extracción | Estado |
|-----|------|--------------------|--------|
{% for d in docs_quality -%}
| {{ d.doc_id }} | {{ d.doc_type }} | {{ d.doc_score }} | {{ d.status }} |
{% endfor %}

{% if flagged_docs %}
## Documentos dudosos (requieren revisión)
{% for d in flagged_docs -%}
- {{ d }}
{% endfor %}
{% endif %}

## Puntajes de calidad
- Extracción: {{ scores.extraction }}
- Coherencia de tópicos: {{ scores.topic_coherence }}
- Fidelidad a fuentes: {{ scores.faithfulness }}
- Cobertura de documentos: {{ scores.coverage }}
- **Global: {{ scores.global }}**

---
*Generado localmente. {{ scores.notes }}*
