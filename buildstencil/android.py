"""Turn a reviewed, self-contained Studio page into a signed Android preview."""
import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from buildstencil.browser import chrome_path, exercise
from buildstencil.containers import docker
from buildstencil.deployments import _local_engine
from buildstencil.projects import load_project
from buildstencil.releases import replay_release, sha


ROOT = Path(__file__).resolve().parents[1] / "android"
IMAGE = "buildstencil-android:1"
POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"


def manifest(label, digest):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{0,39}", label):
        raise ValueError("Use a short plain application name")
    return f"""<manifest xmlns:android="http://schemas.android.com/apk/res/android"
        package="org.buildstencil.preview.p{digest[:16]}" android:versionCode="1" android:versionName="1">
      <uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/>
      <application android:label="{label}" android:allowBackup="false"
          android:theme="@android:style/Theme.Material.Light.NoActionBar">
        <activity android:name="org.buildstencil.Main" android:exported="true">
          <intent-filter><action android:name="android.intent.action.MAIN"/>
            <category android:name="android.intent.category.LAUNCHER"/></intent-filter>
        </activity>
      </application>
    </manifest>"""


def mobile_check(html, proof):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=chrome_path(), headless=True)
        try:
            for width in (320, 390):
                ctx = browser.new_context(viewport={"width": width, "height": 780}, is_mobile=True,
                                          has_touch=True, service_workers="block", accept_downloads=False)
                ctx.set_default_timeout(8000)
                ctx.route("**/*", lambda r: r.abort())
                ctx.route_web_socket("**/*", lambda ws: ws.close())
                page = ctx.new_page()
                page.set_content(html)
                if exercise(page, proof["journey"]) != proof["observations"]:
                    raise ValueError("Mobile observations differ from the reviewed journey")
                if page.evaluate("document.documentElement.scrollWidth") > width + 1:
                    raise ValueError("Mobile page exceeds viewport width")
                ctx.close()
        finally:
            browser.close()


def export(path, label, output):
    archive = path.read_bytes()
    proof = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
    if not proof.get("journey") or proof.get("review", {}).get("approved") is not True:
        raise ValueError("Use a reviewed web release with a browser journey")
    xml = manifest(label, sha(archive))
    _local_engine()
    replay_release(archive, proof)
    files, _ = load_project(archive)
    html = files["index.html"]
    head = re.search(r"<head\s*>", html, re.I)
    if not head:
        raise ValueError("Offline export requires a head element")
    policy = f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">'
    html = html[:head.end()] + policy + html[head.end():]
    mobile_check(html, proof)
    payload = {"AndroidManifest.xml": xml, "Main.smali": (ROOT / "Main.smali").read_text(),
               "assets/index.html": html}
    result = docker("run", "--rm", "--interactive", "--pull=never", "--network=none",
                    "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges=true",
                    "--memory=768m", "--cpus=2", "--pids-limit=128",
                    "--tmpfs", "/work:rw,uid=65534,gid=65534,size=64m",
                    "--tmpfs", "/tmp:rw,noexec,size=64m", IMAGE, "python", "-I", "-c",
                    (ROOT / "pack.py").read_text(), input_text=json.dumps(payload), timeout=150)
    if result.returncode:
        raise ValueError(result.stderr[-1500:])
    apk = base64.b64decode(result.stdout.strip(), validate=True)
    with ZipFile(BytesIO(apk)) as z:
        if z.read("assets/index.html") != html.encode() or not z.read("classes.dex").startswith(b"dex\n"):
            raise ValueError("Android payload mismatch")
    with output.open("xb") as stream:
        stream.write(apk)
    return dict(source=sha(archive), apk=sha(apk), widths=[320, 390], signature_verified=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("label")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(export(args.release, args.label, args.output), indent=2))
