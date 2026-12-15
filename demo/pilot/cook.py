import re
from fractions import Fraction

MODE = "__MODE__"
ENDPOINT = "/scale"
GLYPHS = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅓": "1/3", "⅔": "2/3",
          "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}


def quantity(raw):
    if type(raw) in (float, int) and 0 < raw <= 1000000:
        return Fraction(str(raw))
    if not isinstance(raw, str) or not 1 <= len(raw) <= 32:
        raise ValueError()
    text = raw.strip()
    if text and text[-1] in GLYPHS:
        text = (text[:-1] + " " + GLYPHS[text[-1]]).strip()
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+", text):
        value = Fraction(text)
    else:
        match = re.fullmatch(r"(?:([0-9]+)[ \t]+)?([0-9]+)[ \t]*/[ \t]*([0-9]+)", text)
        if not match:
            raise ValueError()
        whole, top, bottom = match.groups()
        if not int(bottom) or (whole and int(top) >= int(bottom)):
            raise ValueError()
        value = int(whole or 0) + Fraction(int(top), int(bottom))
    if not 0 < value <= 1000000:
        raise ValueError()
    return value


def solve(data):
    start, target = data.get("from"), data.get("to")
    if any(type(n) is not int or not 1 <= n <= 48 for n in (start, target)):
        raise ValueError()
    amounts = data["amounts"] if "amounts" in data else []
    if not isinstance(amounts, list) or not 1 <= len(amounts) <= 32:
        raise ValueError()
    amounts = [quantity(raw) for raw in amounts]

    def portion(n, servings):
        return str(n * servings / start)
    if MODE == "table":
        return {"portions": [[portion(n, 1), portion(n, target)] for n in amounts]}
    return {"scaled": [portion(n, target) for n in amounts]}
