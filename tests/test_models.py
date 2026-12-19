import pytest
from pydantic import ValidationError

from annotator.models import Event, validate_events

def make_event(**overrides) -> dict:
    """Restituisce un evento valido di base, modificando solo i campi passati."""
    base = {
        "sequence_id": 1,
        "activity": "presentazione",
        "date": "1988-01-18",
        "commissions": [],
        "sede": None,
        "persons": ["ANDREOTTI"],
        "co_firmatari": False,
        "con_modificazioni": False,
        "atti_unificati": [],
        "chamber": "senato",
    }
    base.update(overrides)
    return base

# Test 1: evento valido + ordine esatto delle 10 chiavi
def test_valid_event_and_key_order():
    """Un evento valido con 10 chiavi in ordine non deve causare errori."""
    ev = Event.model_validate(make_event())
    assert list(ev.model_dump().keys()) == [
        "sequence_id",
        "activity",
        "date",
        "commissions",
        "sede",
        "persons",
        "co_firmatari",
        "con_modificazioni",
        "atti_unificati",
        "chamber",
    ]

# Test 2: una chiave mancante deve essere rifiutata
def test_missing_key_fails():
    """Se manca una chiave obbligatoria (es. sede) la validazione fallisce."""
    raw = make_event()
    del raw["sede"]
    with pytest.raises(ValidationError) as excinfo:
        Event.model_validate(raw)
    assert "sede" in str(excinfo.value)

# Test 3: date invalide rifiutate, None accettato
@pytest.mark.parametrize("bad_date", ["2020-02-30", "1940-05-01", "18-01-1988"])
def test_invalid_dates_fail(bad_date):
    with pytest.raises(ValidationError):
        Event.model_validate(make_event(date=bad_date))

def test_null_date_allowed():
    ev = Event.model_validate(make_event(date=None))
    assert ev.date is None

# Test 4: persons accetta solo uppercase
@pytest.mark.parametrize("bad_person", ["andreotti", "Andreotti", "andreOtTi"])
def test_persons_uppercase_only(bad_person):
    with pytest.raises(ValidationError):
        Event.model_validate(make_event(persons=[bad_person]))

def test_persons_empty_list_allowed():
    ev = Event.model_validate(make_event(persons=[]))
    assert ev.persons == []


def test_persons_forbids_ed_altri():
    with pytest.raises(ValidationError):
        Event.model_validate(make_event(persons=["ROSSI ED ALTRI"]))


@pytest.mark.parametrize("bad_comm", ["commissione 1", "Commissione 1", ""])
def test_commissions_uppercase_non_empty(bad_comm):
    with pytest.raises(ValidationError):
        Event.model_validate(make_event(commissions=[bad_comm]))


# Test 5: vincoli cross-field su sede
def test_richiesta_parere_requires_consultiva():
    ev = Event.model_validate(make_event(activity="richiesta_parere", sede="consultiva"))
    assert ev.sede == "consultiva"

    for bad_sede in (None, "referente", "deliberante"):
        with pytest.raises(ValidationError):
            Event.model_validate(make_event(activity="richiesta_parere", sede=bad_sede))


@pytest.mark.parametrize("activity", ["presentazione", "esame_aula", "relazione"])
def test_activities_requiring_null_sede(activity):
    with pytest.raises(ValidationError):
        Event.model_validate(make_event(activity=activity, sede="referente"))


# Test 6: validate_events su lista vuota e su lista mista
def test_validate_events_empty_document():
    errors = validate_events([])
    assert len(errors) == 1
    assert errors[0][0] is None


def test_validate_events_mixed_rows():
    errors = validate_events([make_event(), make_event(chamber="falsa")])
    assert len(errors) >= 1
    assert all(row == 1 for row, _ in errors)
