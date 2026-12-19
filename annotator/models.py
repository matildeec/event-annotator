from datetime import date as dt_date
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

ACTIVITIES = (
    "presentazione",
    "assegnazione",
    "richiesta_parere",
    "esame_commissione",
    "relazione",
    "esame_aula",
    "approvazione",
    "stralcio",
)
SEDI = ("referente", "legislativa", "deliberante", "redigente", "consultiva")
CHAMBERS = ("camera", "senato")

Activity = Literal[
    "presentazione",
    "assegnazione",
    "richiesta_parere",
    "esame_commissione",
    "relazione",
    "esame_aula",
    "approvazione",
    "stralcio",
]
Sede = Literal["referente", "legislativa", "deliberante", "redigente", "consultiva"]
Chamber = Literal["camera", "senato"]

MIN_DATE = dt_date(1948, 1, 1)
MAX_DATE = dt_date(2027, 12, 31)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence_id: int = Field(ge=1)
    activity: Activity
    date: str | None
    commissions: list[str]
    sede: Sede | None
    persons: list[str]
    co_firmatari: bool
    con_modificazioni: bool
    atti_unificati: list[str]
    chamber: Chamber

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not ISO_DATE_RE.match(v):
            raise ValueError("date must be YYYY-MM-DD")
        parsed = dt_date.fromisoformat(v)  # rifiuta es. 2020-02-30
        if not (MIN_DATE <= parsed <= MAX_DATE):
            raise ValueError(f"date must be between {MIN_DATE} and {MAX_DATE}")
        return v

    @field_validator("commissions")
    @classmethod
    def check_commissions(cls, v: list[str]) -> list[str]:
        for item in v:
            if not item or item != item.upper():
                raise ValueError(f"commission must be non-empty uppercase: {item!r}")
        return v

    @field_validator("persons")
    @classmethod
    def check_persons(cls, v: list[str]) -> list[str]:
        for item in v:
            if not item or item != item.upper():
                raise ValueError(f"person must be non-empty uppercase: {item!r}")
            if "ed altri" in item.lower():
                raise ValueError("persons must not contain 'ed altri' (use co_firmatari)")
        return v

    @model_validator(mode="after")
    def check_sede_constraints(self) -> "Event":
        if self.activity == "richiesta_parere" and self.sede != "consultiva":
            raise ValueError("richiesta_parere requires sede='consultiva'")
        if self.activity in {"presentazione", "esame_aula", "relazione"} and self.sede is not None:
            raise ValueError(f"{self.activity} requires sede=null")
        return self


class CaseAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str
    eventi: list[Event]


class AnnotationFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    casi: list[CaseAnnotation]


def validate_events(raw_events: list[dict]) -> list[tuple[int | None, str]]:
    """Valida la lista di eventi di un documento. Ritorna lista di (row_index, messaggio).
    row_index=None indica un errore a livello documento (es. 0 eventi).
    """
    errors: list[tuple[int | None, str]] = []
    if not raw_events:
        return [(None, "Document must contain at least one event")]
    for idx, raw in enumerate(raw_events):
        try:
            Event.model_validate(raw)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"])
                msg = f"{loc}: {err['msg']}" if loc else err["msg"]
                errors.append((idx, msg))
    return errors