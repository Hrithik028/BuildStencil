from collections import Counter
import re

MODE = "__MODE__"
ENDPOINT = "/grid" if MODE == "grid" else "/compare"
LABEL = re.compile(r"[a-z0-9][a-z0-9:_-]{0,23}")
DAY = re.compile(r"mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?")
TIME = re.compile(r"\d{1,4}(?::\d{2})?(?:am|pm)?|am|pm|noon|morning|afternoon|evening|night")
PROSE = {"and", "or", "not", "no", "none", "except", "only", "after", "before", "at", "until",
         "but", "can", "cannot", "cant", "free", "busy", "available", "unavailable", "maybe"}


def solve(data):
    rows = data.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError()
    people = []
    for row in rows:
        if not isinstance(row, list) or not 1 <= len(row) <= 40:
            raise ValueError()
        if any(not isinstance(key, str) or not LABEL.fullmatch(key) or key in PROSE
               for key in row):
            raise ValueError()
        # Splitting "Mon 9am" into two independent votes invents a shared Monday.
        if (any(DAY.fullmatch(key) for key in row) and any(TIME.fullmatch(key) for key in row)
                or len(row) > 1 and any(key in {"am", "pm"} for key in row)):
            raise ValueError()
        people.append(set(row))
    counts = Counter(key for person in people for key in person)
    labels = sorted(counts)
    if MODE == "grid":
        return {"labels": labels, "matrix": [[int(k in person) for k in labels] for person in people]}
    common = [key for key in labels if counts[key] == len(people)]
    if MODE == "partial" and not common:
        best = max(counts.values())
        return {"common": [], "alternatives": [k for k in labels if counts[k] == best],
                "attending": best, "total": len(people)}
    return {"common": common}
