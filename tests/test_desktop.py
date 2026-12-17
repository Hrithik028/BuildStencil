import os
from pathlib import Path
import time

import pytest


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_DESKTOP_SMOKE") != "1", reason="Requires Tk and local Docker")
def test_desktop_duration():
    import tkinter
    from buildstencil.desktop import window
    root = tkinter.Tk()
    root.withdraw()
    archive = Path("artifacts/adaptive/136f88168051/A-2.zip")
    try:
        source, button, output, status = window(root, archive, archive.with_suffix(".json"))
        source.insert("1.0", "30:15\n42:50")
        button.invoke()
        end = time.monotonic() + 120
        while str(button["state"]) == "disabled" and time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        assert status.get() == "Complete"
        assert output.get("1.0", "end-1c") == "1:13:05\n"
        source.insert("end", "x" * 8193)
        button.invoke()
        assert "limit" in status.get()
        assert output.get("1.0", "end-1c") == ""
    finally:
        root.destroy()
