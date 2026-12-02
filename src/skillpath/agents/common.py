from collections.abc import Iterable


def dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def ensure_missing_fields(
    status: str,
    missing_fields: list[str],
    fallback: str,
) -> list[str]:
    if status == "INCOMPLETE" and not missing_fields:
        return [fallback]
    return dedupe(missing_fields)
