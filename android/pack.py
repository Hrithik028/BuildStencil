"""Runs inside the build image with no network and no host mounts."""
import base64
import json
from pathlib import Path
import secrets
import subprocess
import sys


def run(*args):
    subprocess.run(args, check=True, stdout=sys.stderr, timeout=45)


payload = json.load(sys.stdin)
for name in ("AndroidManifest.xml", "Main.smali", "assets/index.html"):
    target = Path(name)
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(payload[name].encode())
run("java", "-cp", "/usr/share/java/*", "org.jf.smali.Main", "assemble", "Main.smali", "-o", "classes.dex")
run("aapt", "package", "-f", "-M", "AndroidManifest.xml", "-A", "assets",
    "-I", "/usr/share/android-framework-res/framework-res.apk", "-F", "raw.apk")
run("aapt", "add", "raw.apk", "classes.dex")
run("zipalign", "-f", "4", "raw.apk", "aligned.apk")
password = secrets.token_hex(24)
run("keytool", "-genkeypair", "-alias", "trial", "-keystore", "trial.p12", "-storepass", password,
    "-keyalg", "RSA", "-keysize", "2048", "-validity", "365", "-dname", "CN=BuildStencil Local Preview")
run("apksigner", "sign", "--ks", "trial.p12", "--ks-pass", "pass:" + password, "--out", "preview.apk", "aligned.apk")
run("apksigner", "verify", "--verbose", "preview.apk")
run("aapt", "dump", "badging", "preview.apk")
print(base64.b64encode(Path("preview.apk").read_bytes()).decode())
