import re

SECTION_HEADER_RE = re.compile(
    r"(Camera\s+dei\s+deputati|Sen[a-z]{1,3}to\s+della\s+Repubblica)\s*\([^)]*\)\s*:?",
    re.IGNORECASE,
)


def segment_text(text: str) -> list[dict]:
    """Divide il testo per camera mantenendo gli offset esatti nel testo originale."""
    matches = list(SECTION_HEADER_RE.finditer(text))
    if not matches:
        return [{"chamber": None, "header": "", "text": text, "start": 0, "end": len(text)}]

    sections = []
    if matches[0].start() > 0 and text[: matches[0].start()].strip():
        end = matches[0].start()
        sections.append({"chamber": None, "header": "", "text": text[:end], "start": 0, "end": end})

    for i, m in enumerate(matches):
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chamber = "camera" if m.group(1).lower().startswith("camera") else "senato"
        sections.append(
            {
                "chamber": chamber,
                "header": m.group(0).strip(),
                "text": text[body_start:body_end],
                "start": body_start,
                "end": body_end,
            }
        )
    return sections