import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


from buildstencil.runtimes import (FLASK_IMAGE, FLASK_LOCK, FLASK_PIN, FLASK_PREPARE, IMAGES,
                                   NODE_IMAGE, PYTHON_BASE, PYTHON_IMAGE, detect_runtime,
                                   runtime_dockerfile, sandbox_storage)


DOCKERFILE = runtime_dockerfile("python")
RUN_OPTIONS = (
    "--rm", "--pull=never", "--read-only", "--cap-drop=ALL",
    "--security-opt=no-new-privileges=true", "--user=65534:65534",
    "--cpus=1", "--memory=128m", "--pids-limit=32", "--log-driver=none",
)


class ContainerError(RuntimeError):
    pass


def docker(*args: str, timeout: int = 15, input_text: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["docker", *args], input=input_text, encoding="utf-8", errors="replace",
            capture_output=True, timeout=timeout,
        )
    except FileNotFoundError as error:
        raise ContainerError("Install Docker to run project verification") from error
    except subprocess.TimeoutExpired as error:
        raise ContainerError("Docker did not respond before the verification deadline") from error


def ensure_runtime(name: str = "python") -> None:
    if name not in IMAGES:
        raise ContainerError("Unsupported application runtime")
    if docker("info", "--format", "{{.OSType}}").stdout.strip() != "linux":
        raise ContainerError("Start the Docker Linux engine to run project verification")
    for image in dict.fromkeys((PYTHON_IMAGE, IMAGES[name])):
        info = docker("image", "inspect", image, "--format", "{{json .Config.Labels}}")
        if info.returncode:
            raise ContainerError(f"Prepare the runtime with python -m buildstencil.containers --prepare {name}")
        if image == FLASK_IMAGE and (json.loads(info.stdout) or {}).get("buildstencil.lock") != FLASK_PIN:
            raise ContainerError("Flask image does not match the pinned runtime lock")


def prepare_runtime(name: str) -> None:
    """Opt-in network use for trusted base images, never for generated projects."""
    if name not in IMAGES:
        raise ContainerError("Unsupported application runtime")
    images = [PYTHON_IMAGE]
    if name != "python":
        images.append(NODE_IMAGE if name == "node" else PYTHON_BASE)
    for image in images:
        if docker("image", "inspect", image).returncode:
            result = docker("pull", image, timeout=300)
            if result.returncode:
                raise ContainerError(f"Could not pull {image}: {result.stderr[-500:]}")
    if name == "flask":
        with TemporaryDirectory(prefix="buildstencil-runtime-") as directory:
            root = Path(directory)
            (root / "Dockerfile").write_bytes(FLASK_PREPARE.encode())
            (root / "wheels.lock").write_bytes(FLASK_LOCK.encode())
            result = docker("build", "--pull=false", "--label", "buildstencil.lock=" + FLASK_PIN,
                            "-t", FLASK_IMAGE, str(root), timeout=300)
            if result.returncode:
                raise ContainerError(f"Failed to prepare the pinned Flask image: {result.stderr[-1500:]}")
    ensure_runtime(name)


def verify_http_project(files: dict[str, str], checks: list[dict], *, browser=None) -> list[dict]:
    from buildstencil.projects import validate_files
    files = validate_files([{"path": path, "contents": text} for path, text in files.items()])
    runtime = detect_runtime(files)
    if runtime != "python":
        ensure_runtime(runtime)
    candidate = f"buildstencil-app-{uuid4().hex}"
    probe = f"{candidate}-probe"
    script = Path(__file__).with_name("_http_probe.py").read_text(encoding="utf-8")
    with TemporaryDirectory(prefix="buildstencil-project-") as directory:
        root = Path(directory)
        (root / "Dockerfile").write_bytes(runtime_dockerfile(runtime).encode("utf-8"))
        for path, contents in files.items():
            target = root / "project" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents.encode("utf-8"))
        try:
            built = docker(
                "build", "--network=none", "--pull=false", "--tag", candidate,
                str(root), timeout=60,
            )
            if built.returncode != 0:
                raise ContainerError("Docker could not build the deployment image")
            app = docker(
                "run", *RUN_OPTIONS, *sandbox_storage(runtime), "--detach", "--name", candidate, "--network=none",
                candidate,
            )
            if app.returncode != 0:
                raise ContainerError("Docker could not launch the candidate container")
            checked = docker(
                "run", *RUN_OPTIONS, "--interactive", "--name", probe,
                "--network", f"container:{candidate}", PYTHON_IMAGE, "python", "-I", "-c", script,
                input_text=json.dumps(checks, ensure_ascii=True), timeout=40,
            )
            if checked.returncode != 0:
                state = docker("inspect", "--format", "{{.State.Running}}", candidate)
                if state.stdout.strip() != "true":
                    return [{"id": "startup", "passed": False, "error": "Application exited before verification"}]
                raise ContainerError("Docker could not run the independent HTTP probes")
            try:
                results = json.loads(checked.stdout)
            except ValueError as error:
                raise ContainerError("HTTP probe did not return its results") from error
            if browser and all(item["passed"] for item in results):
                browser(candidate)
            return results
        finally:
            for name in (probe, candidate):
                try:
                    docker("rm", "--force", name, timeout=5)
                except ContainerError:
                    pass
            try:
                docker("image", "rm", candidate, timeout=5)
            except ContainerError:
                pass


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Prepare trusted offline BuildStencil verification runtimes")
    cli.add_argument("--prepare", nargs="+", choices=tuple(IMAGES), required=True)
    for name in cli.parse_args().prepare:
        try:
            prepare_runtime(name)
        except ContainerError as error:
            cli.error(str(error))
        print(name, IMAGES[name], "ready")
