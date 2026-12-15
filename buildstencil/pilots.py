"""Auditable offline builder fixtures. No model credentials or participant data."""
import json
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "demo" / "pilot"
STUDY = json.loads((DEMO.parents[1] / "docs/examples/study-group.json").read_text(encoding="utf8"))
MODES = {"V1": "compare", "B1": "grid", "V2": "partial", "S1": "scale", "T1": "table"}


def source(version):
    mode = MODES[version]
    cook = mode in ("scale", "table")
    endpoint = "/scale" if cook else "/grid" if mode == "grid" else "/compare"
    fields = {
        "TITLE": "Measure" if cook else "Overlap",
        "MODE": mode, "ENDPOINT": endpoint,
        "HEADING": "Resize your recipe." if cook else "Find a time together.",
        "HELP": ("Enter one quantity per line, like 0.5, 1/3 or 1 1/2. Leave out ingredient names and units." if cook
                 else "Use one line per person. Separate options with spaces or commas. Join each day and time with a hyphen, like mon-09:00."),
        "LABEL": "Original quantities" if cook else "Available times",
        "BUTTON": {"grid": "Show availability", "table": "Show portions",
                   "scale": "Scale quantities"}.get(mode, "Find common times"),
        "SAMPLE": "2&#10;1 1/2&#10;1/3" if cook else "mon, tue&#10;tue, wed&#10;tue",
        "FOOT": ("Answers are exact fractions in the original units." if cook
                 else "Use the same labels for everyone. Leave out names and sentences."),
    }
    html = (DEMO / "index.html").read_text(encoding="utf8")
    for name, value in fields.items():
        html = html.replace("__" + name + "__", value)
    logic = (DEMO / ("cook.py" if cook else "study.py")).read_text(encoding="utf8")
    return {"app.py": (DEMO / "app.py").read_text(encoding="utf8"),
            "logic.py": logic.replace("__MODE__", mode), "index.html": html}


def tasks(brief):
    return [
        {"id": "logic", "owns": ["logic.py"], "depends_on": [], "brief": brief},
        {"id": "ui", "owns": ["index.html"], "depends_on": [], "brief": brief},
        {"id": "server", "owns": ["app.py"], "depends_on": ["logic", "ui"], "brief": brief},
    ]


def contract(version):
    if version in ("V1", "V2"):
        steps = STUDY["iterations"][:2 if version == "V2" else 1]
        checks = [check for step in steps for check in step["new_checks"]]
        holdouts = [item for step in steps for item in step["holdout_ids"]]
    elif version == "B1":
        grid = STUDY["comparison"]["grid_candidate"]
        checks, holdouts = grid["checks"], grid["holdout_ids"]
    else:
        expected = {"scaled": ["3", "3/4"]} if version == "S1" else {"portions": [["1/2", "3"], ["1/8", "3/4"]]}
        checks = [
            {"id": "resize", "method": "POST", "path": "/scale", "status": 200,
             "body_json": '{"from":4,"to":6,"amounts":[2,0.5]}', "json_equals": json.dumps(expected),
             "body_contains": [], "json_nonempty": []},
            {"id": "zero", "method": "POST", "path": "/scale", "status": 400,
             "body_json": '{"from":0,"to":3,"amounts":[2]}', "json_equals": "",
             "body_contains": [], "json_nonempty": ["error"]}]
        holdouts = ["zero"]
    return {"checks": checks, "holdout_ids": holdouts, "journey": journey(version)}


def journey(version):
    def check(rows, *expected):
        return [["fill", "rows", rows], ["click", "submit"], ["expect", "result", *expected]]
    if version in ("S1", "T1"):
        return (check("3\n1.5", "For 6 servings", "9/2", "9/4")
                + check("1/3\n1 1/2", "1/2", "9/4")
                + check("-2", "Check each entry"))
    if version == "B1":
        steps = check("sat fri\nsun fri\nfri", "fri sat sun", "1 Yes Yes No", "2 Yes No Yes", "3 Yes No No")
    else:
        steps = check("sat fri\nsun fri\nfri", "Everyone can attend", "fri")
        expected = ["No common option"]
        if version == "V2":
            expected.append("Partial attendance only: sat, sun (2 of 3)")
        steps += check("sun sun\nsat sun\nsat", *expected)
    return steps + check("fri\n\nsat", "Check each entry") + check("Mon 9am\nMon 3pm", "Check each entry")
