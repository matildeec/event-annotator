from annotator.segment import segment_text

def test_splits_camera_and_senato_with_typo():
    raw = (
        "Camera dei deputati (atto n. 100): Presentato il 10 maggio 2000. "
        "Sentato della Repubblica (atto n. 200): Assegnato il 12 giugno 2000."
    )
    sections = segment_text(raw)
    assert [s["chamber"] for s in sections] == ["camera", "senato"]
    for s in sections:
        assert raw[s["start"] : s["end"]] == s["text"]


def test_no_header_returns_single_section():
    raw = "Testo senza intestazione di camera."
    sections = segment_text(raw)
    assert len(sections) == 1
    assert sections[0]["chamber"] is None
    assert sections[0]["text"] == raw