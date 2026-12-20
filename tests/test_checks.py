from annotator.checks import check_warnings


def _ev(**overrides) -> dict:
    base = {
        "sequence_id": 1,
        "activity": "presentazione",
        "date": "2000-01-10",
        "commissions": [],
        "sede": None,
        "persons": [],
        "co_firmatari": False,
        "con_modificazioni": False,
        "atti_unificati": [],
        "chamber": "camera",
    }
    base.update(overrides)
    return base


def test_clean_sequence_has_no_warnings():
    events = [
        _ev(activity="presentazione", date="2000-01-10"),
        _ev(activity="esame_aula", date="2000-02-01"),
        _ev(activity="approvazione", date="2000-02-01"),
    ]
    assert check_warnings(events) == []


def test_detects_chronology_inversion_and_unauthorized_approval():
    events = [
        _ev(activity="approvazione", date="2000-02-01"),
        _ev(activity="presentazione", date="2000-01-10"),
    ]
    warnings = check_warnings(events)
    messages = " | ".join(msg for _, msg in warnings)
    assert "without any prior examination" in messages
    assert "inversion" in messages.lower() or "earlier" in messages.lower()


def test_committee_deliberante_approval_does_not_warn_missing_esame_aula():
    events = [
        _ev(activity="esame_commissione", date="2000-01-15", sede="deliberante", commissions=["COMMISSIONE 1"]),
        _ev(activity="approvazione", date="2000-01-15", sede="deliberante", commissions=["COMMISSIONE 1"]),
    ]
    assert check_warnings(events) == []


def test_committee_approval_with_null_sede_does_not_warn_missing_esame_aula():
    events = [
        _ev(activity="esame_commissione", date="2000-01-15", sede="legislativa", commissions=["COMMISSIONE 7"]),
        _ev(activity="approvazione", date="2000-01-16", sede=None, commissions=["COMMISSIONE 7"]),
    ]
    assert check_warnings(events) == []


def test_warns_on_title_prefix_in_persons():
    events = [_ev(activity="presentazione", date="2000-01-10", persons=["ON. ROSSI"])]
    warnings = check_warnings(events)
    assert any("title prefix" in msg for _, msg in warnings)


def test_duplicate_and_null_date():
    events = [
        _ev(activity="presentazione", date=None),
        _ev(activity="presentazione", date=None),
    ]
    warnings = check_warnings(events)
    messages = " | ".join(msg for _, msg in warnings)
    assert "Date is null" in messages
    assert "Duplicate identical event" in messages
