"""Native desktop runner for offline Studio text tools."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from buildstencil.deployments import _local_engine
from buildstencil.jobs import tool


def window(root, archive, evidence):
    import tkinter as tk
    from tkinter import ttk

    root.title("BuildStencil · " + archive.stem)
    root.geometry("720x540")
    root.minsize(420, 360)
    root.columnconfigure(0, weight=1)
    for row in (1, 4):
        root.rowconfigure(row, weight=1)
    pool = ThreadPoolExecutor(max_workers=1)
    status = tk.StringVar(value="Ready")
    ttk.Label(root, text="Input").grid(row=0, sticky="w", padx=16, pady=8)
    source = tk.Text(root, height=6, undo=True, wrap="word")
    source.grid(row=1, sticky="nsew", padx=16)
    bar = ttk.Frame(root)
    bar.grid(row=2, sticky="ew", padx=16, pady=10)
    ttk.Label(bar, textvariable=status).pack(side="right")
    ttk.Label(root, text="Output").grid(row=3, sticky="w", padx=16, pady=8)
    output = tk.Text(root, height=6, state="disabled", wrap="word")
    output.grid(row=4, sticky="nsew", padx=16, pady=(0, 16))

    def display(text):
        output.configure(state="normal")
        output.delete("1.0", "end")
        output.insert("1.0", text)
        output.configure(state="disabled")

    def execute(text):
        _local_engine()
        run = tool(archive.read_bytes(), json.loads(evidence.read_text(encoding="utf8")))
        return run(text)

    def poll(future):
        if not future.done():
            root.after(100, poll, future)
            return
        try:
            display(future.result())
            status.set("Complete")
        except Exception as exc:
            status.set("Failed · " + type(exc).__name__)
        button.configure(state="normal")

    def start():
        text = source.get("1.0", "end-1c")
        display("")
        if len(json.dumps({"input": text})) > 8192:
            status.set("Input exceeds the 8192-byte request limit")
            return
        button.configure(state="disabled")
        status.set("Verifying and running in Docker…")
        poll(pool.submit(execute, text))

    button = ttk.Button(bar, text="Run tool", command=start)
    button.pack(side="left")
    root.bind("<Control-Return>", lambda _: button.invoke())
    root.bind("<Destroy>", lambda event: pool.shutdown(wait=False) if event.widget is root else None)
    source.focus_set()
    return source, button, output, status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    args = parser.parse_args()
    import tkinter
    root = tkinter.Tk()
    window(root, args.release, args.release.with_suffix(".json"))
    root.mainloop()
