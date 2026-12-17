"""Trusted runtime catalogue. Project contents never select a free-form image or command."""

import ast
from hashlib import sha256


PYTHON_IMAGE = "python:3.12-slim"  # Retain the v1 Python archive and probe format.
PYTHON_BASE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
NODE_IMAGE = "node@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498"

# Resolve only the trusted, hash-locked Flask wheels during explicit preparation.
# The native MarkupSafe wheel is for CPython 3.12 on Linux x86-64.
FLASK_LOCK = """Flask==3.1.2 --hash=sha256:ca1d8112ec8a6158cc29ea4858963350011b5c846a414cdb7a954aa9e967d03c
blinker==1.9.0 --hash=sha256:ba0efaa9080b619ff2f3459d1d500c57bddea4a6b424b60a91141db6fd2f08bc
click==8.5.1 --hash=sha256:8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37
itsdangerous==2.2.0 --hash=sha256:c6242fc49e35958c8b15141343aa660db5fc54d4f13a1db01a3f5891b98700ef
Jinja2==3.1.6 --hash=sha256:85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67
MarkupSafe==3.0.4 --hash=sha256:8e124f974786f831d6043728e38296969d3579db8896fe004682f5758e613581
Werkzeug==3.1.9 --hash=sha256:6392e50c78460ba618e5b21f08a71f59c99ce99cdc6cf6e3dd7e6ccca8754fab
"""
FLASK_PREPARE = (
    f"FROM {PYTHON_BASE}\n"
    "COPY wheels.lock /tmp/wheels.lock\n"
    "RUN python -m pip install --disable-pip-version-check --no-cache-dir --no-deps "
    "--only-binary=:all: --require-hashes -r /tmp/wheels.lock && python -m pip check\n"
)
FLASK_PIN = sha256((FLASK_PREPARE + FLASK_LOCK).encode()).hexdigest()
FLASK_IMAGE = "buildstencil-flask:3.1.2-" + FLASK_PIN[:16]
IMAGES = {"python": PYTHON_IMAGE, "node": NODE_IMAGE, "flask": FLASK_IMAGE, "sqlite": PYTHON_BASE}


def sandbox_storage(runtime):
    if runtime == "sqlite":
        return ("--tmpfs", "/data:rw,noexec,nosuid,nodev,size=16m,uid=65534,gid=65534,mode=0700")
    return ()


def detect_runtime(files: dict[str, str]) -> str:
    """Prefer app.py when app.js is a companion browser script in an existing app."""
    if "app.py" not in files:
        if files.get("app.js", "").strip():
            return "node"
        raise ValueError("Expected an app.py or app.js entry point")
    if not files["app.py"].strip():
        raise ValueError("Expected a non-empty app.py")
    if files.get("storage.txt", "").strip() == "stencil-sqlite-v1":
        return "sqlite"
    for name, contents in files.items():
        if not name.endswith(".py"):
            continue
        try:
            nodes = ast.walk(ast.parse(contents))
        except (SyntaxError, ValueError, RecursionError):
            # Incomplete builder snippets are checked again on container startup.
            continue
        for node in nodes:
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").split(".")[0] == "flask":
                return "flask"
            if isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "flask" for alias in node.names):
                return "flask"
    return "python"


def runtime_dockerfile(name: str) -> str:
    if name not in IMAGES:
        raise ValueError("Unsupported application runtime")
    command = '["node", "app.js"]' if name == "node" else '["python", "-B", "app.py"]'
    setup = ("RUN mkdir /data && chown 65534:65534 /data && chmod 700 /data\n"
             "ENV STENCIL_DB=/data/app.sqlite\n" if name == "sqlite" else "")
    return (
        f"FROM {IMAGES[name]}\n"
        f"{setup}"
        "WORKDIR /app\n"
        "COPY project/ /app/\n"
        "USER 65534:65534\n"
        "EXPOSE 8000\n"
        f"CMD {command}\n"
    )


def runtime_prompt(name: str) -> str:
    descriptions = {
        "sqlite": ("Write storage.txt containing exactly stencil-sqlite-v1 and app.py using Python 3.12 "
                   "standard library HTTP and sqlite3. Open os.environ['STENCIL_DB'] for persistent data. "
                   "Use transactional, idempotent migrations with PRAGMA user_version. Never reset existing "
                   "data. Only /data is writable. Start with python app.py"),
        "python": "Build a small Python 3.12 HTTP app using the standard library. Run it with python app.py",
        "flask": ("Build a Python 3.12 Flask 3.1.2 app. Import Flask from flask in app.py. "
                  "Disable debugging and reload. Start the server with python app.py"),
        "node": ("Build a Node.js 22 CommonJS HTTP app with built-in modules only. "
                 "Use app.js, logic.js and index.html. Do not include app.py. Start with node app.js"),
    }
    if name not in descriptions:
        raise ValueError("Unsupported application runtime")
    return descriptions[name] + (
        " from the project root. Listen on 0.0.0.0:8000 and serve GET /healthz with HTTP 200. "
        "The verification container has no external network, credentials, or writable project files. "
        "For integrations, implement an offline demo as the default and document optional production "
        "configuration. Do not install dependencies."
    )
