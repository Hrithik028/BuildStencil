"""Guide an operator through Android preview checks on one explicitly selected device."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys


JOURNEYS = {
    "offline": "With radios off, launch the freshly installed preview and complete the reviewed journey",
    "invalid_input": "Enter invalid data and verify a clear error and recovery",
    "rotation": "Rotate twice and verify controls and result remain usable",
    "large_text": "With enlarged text verify all controls and result are legible",
    "screen_reader": "Use TalkBack to navigate, submit and hear the expected result",
    "process_death": "After process termination verify a safe restart with no stale result",
    "relaunch": "Close, reopen and repeat the reviewed journey",
}


def observe(serial, source, apk, read=input, runner=None):
    runner = runner or subprocess.run
    package = "org.buildstencil.preview.p" + sha256(source.read_bytes()).hexdigest()[:16]
    digest = sha256(apk.read_bytes()).hexdigest()

    def query(*args):
        return runner(["adb", "-s", serial, "shell", *args], timeout=12, check=True,
                      capture_output=True, encoding="utf8").stdout.strip()

    def check_device():
        path = query("pm", "path", package)
        if not re.fullmatch(r"package:/data/app/[A-Za-z0-9_=/~.+-]+/base\.apk", path):
            raise ValueError("Expected one installed preview")
        checksum = query("sha256sum", path.removeprefix("package:"))
        if not checksum or checksum.split()[0] != digest:
            raise ValueError("Installed artifact mismatch")
        if query("settings", "get", "global", "airplane_mode_on") != "1":
            raise ValueError("Offline checks require airplane mode")

    check_device()
    device = dict(model=query("getprop", "ro.product.model"), api=int(query("getprop", "ro.build.version.sdk")),
                  emulator_hint=query("getprop", "ro.kernel.qemu") == "1")
    if device["api"] < 26 or not device["model"]:
        raise ValueError("Unsupported device")
    observations = {}
    for name, prompt in JOURNEYS.items():
        answer = read(prompt + " [pass/fail/blocked] ").strip()
        if answer not in ("pass", "fail", "blocked"):
            raise ValueError("Unrecognized observation")
        observations[name] = answer
    check_device()
    return dict(package=package, apk=digest, device=device, source="operator", observations=observations,
                upgrade="blocked_preview_identity", distribution="hold")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("serial")
    cli.add_argument("source", type=Path)
    cli.add_argument("apk", type=Path)
    args = cli.parse_args()
    try:
        result = observe(args.serial, args.source, args.apk, lambda message: (
            print(message, file=sys.stderr, flush=True) or input()))
    except (ValueError, OSError, subprocess.SubprocessError, EOFError):
        cli.error("Check ADB, authorized device, airplane mode, preview identity and operator input")
    print(json.dumps(result, indent=2))
    raise SystemExit(3 if set(result["observations"].values()) == {"pass"} else 1)
