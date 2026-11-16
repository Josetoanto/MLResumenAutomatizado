from sistema_lote.ingest.verify import score_paragraph, verify_document


class P:
    def __init__(self, text, page=1):
        self.text = text
        self.page = page


class D:
    def __init__(self, pages, doc_id="d1", doc_type="txt"):
        self.pages = pages
        self.doc_id = doc_id
        self.doc_type = doc_type


def test_clean_paragraph_ok():
    q = score_paragraph("Este es un párrafo claro con suficiente contenido y palabras normales.", page=1)
    assert q.status == "ok"
    assert q.score >= 0.75


def test_noisy_paragraph_flagged():
    q = score_paragraph("### $$$ %%% \uFFFD\uFFFD", page=1)
    assert q.status in {"dudoso", "malo"}
    assert q.score < 0.75


def test_verify_document_needs_review_on_empty_page():
    doc = D([P(""), P("Texto válido suficiente para pasar como contenido en la página.")])
    rep = verify_document(doc)
    assert rep["needs_review"] is True
    assert rep["empty_pages"] == 1
