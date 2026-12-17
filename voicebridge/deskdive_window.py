"""Small Hyprland front end for DeskDive's interactive stdin protocol."""
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter.scrolledtext import ScrolledText


def main(args):
    root = tk.Tk(className="QubitDeskDive")
    root.title("DeskDive")
    root.configure(bg="#171923", padx=12, pady=10)
    root.attributes("-topmost", True)
    root.attributes("-type", "dialog")
    root.resizable(True, False)
    root.columnconfigure(1, weight=1)
    status = tk.StringVar(value="Starting…")
    tk.Label(root, textvariable=status, width=11, bg="#171923", fg="#76e9ce").grid(row=0, column=0)
    entry = tk.Entry(root, width=46, bg="#292d3b", fg="white", insertbackground="white",
                     highlightcolor="#76e9ce", relief="flat", state="disabled")
    entry.grid(row=0, column=1, sticky="ew", ipady=7)
    output = ScrolledText(root, width=65, height=5, wrap="word", state="disabled",
                          bg="#171923", fg="#e1e5f1", relief="flat", highlightthickness=0)
    output.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(8, 0))

    def append(line):
        output.configure(state="normal")
        output.insert("end", line)
        output.delete("1.0", "end-300lines")
        output.see("end")
        output.configure(state="disabled")

    child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = queue.SimpleQueue()

    def read():
        for line in child.stdout:
            lines.put(line)
        lines.put(None)

    def send(event=None):
        value = entry.get().strip()
        if not value or child.poll() is not None:
            return
        try:
            child.stdin.write(value + "\n")
            child.stdin.flush()
        except OSError:
            status.set("Stopped")
            return
        entry.delete(0, "end")
        append("› " + value + "\n")

    def close(event=None):
        root.withdraw()
        if child.poll() is None:
            try:
                child.stdin.write("/stop\n")
                child.stdin.flush()
                child.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                child.kill()
                child.wait()
        root.destroy()

    def poll():
        for _ in range(50):
            try:
                line = lines.get_nowait()
            except queue.Empty:
                break
            if line is None:
                status.set("Stopped")
                entry.configure(state="disabled")
                submit.configure(state="disabled")
                return
            if line.startswith("Type a command,"):
                append("Enter a request above or type /resume after a pause. Esc stops DeskDive.\n")
            elif line.strip() in {"Ready", "Paused", "Running", "Listening", "Reviewing"}:
                status.set(line.strip())
                if entry["state"] == "disabled":
                    entry.configure(state="normal")
                    submit.configure(state="normal")
                    entry.focus_set()
            else:
                append(line)
        root.after(40, poll)

    submit = tk.Button(root, text="Send", command=send, state="disabled", bg="#76e9ce", relief="flat")
    submit.grid(row=0, column=2, padx=8)
    tk.Button(root, text="Stop", command=close, bg="#be2949", fg="white", relief="flat").grid(row=0, column=3)
    entry.bind("<Return>", send)
    root.bind("<Escape>", close)
    root.protocol("WM_DELETE_WINDOW", close)
    threading.Thread(target=read, daemon=True).start()
    poll()
    try:
        root.mainloop()
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


if __name__ == "__main__":
    main(sys.argv[1:])
