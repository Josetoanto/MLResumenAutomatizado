from sistema_lote.topics.modeling import model_topics
from sistema_lote.eval.scoring import score_topic_coherence, score_faithfulness, score_coverage, aggregate


def test_model_topics_multiple():
    texts = [
        "vacunas salud hospital pacientes clinica tratamiento",
        "medicina hospital doctores salud pacientes vacuna",
        "economia mercado inflacion precios comercio ventas",
        "finanzas mercado inversion precios economia crecimiento",
    ]
    ids = ["d1", "d2", "d3", "d4"]
    res = model_topics(texts, ids, n_topics=2)
    assert res["central_topic"] is not None
    assert len(res["topics"]) >= 1


def test_scoring_with_citations_and_coverage():
    ficha = "- Hallazgo importante [d1 p.1]\n- Otro hallazgo [d2 p.2]"
    evidence = [{"doc_id": "d1", "text": "Hallazgo importante sobre el tema"}, {"doc_id": "d2", "text": "Otro hallazgo clave"}]
    topics = {"topics": [{"keywords": ["tema"], "size": 1, "docs": ["d1"]}, {"keywords": ["otro"], "size": 1, "docs": ["d2"]}]}
    sc = {
        "extraction": 0.9,
        "topic_coherence": score_topic_coherence(topics),
        "faithfulness": score_faithfulness(ficha, evidence),
        "coverage": score_coverage(["d1", "d2"], evidence, topics),
    }
    agg = aggregate(sc)
    assert agg["faithfulness"] >= 0.9
    assert agg["coverage"] == 1.0
    assert 0 <= agg["global"] <= 1
