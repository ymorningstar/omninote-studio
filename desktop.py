"""Windows desktop launcher for OmniNote Studio.

Double-click → first-run PIN setup → local FastAPI + built React UI opens in the
default browser. No terminal required. LAN mode is still available via `omninote serve`.
"""
from __future__ import annotations
import json, os, socket, sys, threading, time, webbrowser
from pathlib import Path


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); return int(sock.getsockname()[1])


def main() -> int:
    data = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OmniNote"
    if "--smoke" in sys.argv:
        import tempfile
        data = Path(tempfile.mkdtemp(prefix="omninote-smoke-"))
    data.mkdir(parents=True, exist_ok=True)
    config_path = data / "desktop.json"
    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    pin = config.get("pin")
    passphrase = config.get("vault_passphrase")
    if "--smoke" in sys.argv and (not pin or not passphrase):
        pin, passphrase = "0000", "smoke-passphrase"
    elif not pin or not passphrase:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.title("OmniNote Studio — first run"); root.geometry("460x260"); root.resizable(False, False)
        tk.Label(root, text="OmniNote Studio", font=("Georgia", 22)).pack(pady=(22, 4))
        tk.Label(root, text="Choose a PIN and a vault passphrase.\nThey stay on this machine.", justify="center").pack()
        pin_var = tk.StringVar(); pass_var = tk.StringVar()
        tk.Label(root, text="PIN (4+ digits)").pack(pady=(14, 0)); tk.Entry(root, textvariable=pin_var, show="•").pack()
        tk.Label(root, text="Vault passphrase (8+ chars)").pack(pady=(8, 0)); tk.Entry(root, textvariable=pass_var, show="•").pack()
        def save():
            if len(pin_var.get()) < 4 or len(pass_var.get()) < 8:
                messagebox.showerror("OmniNote", "PIN needs 4+ chars and passphrase 8+ chars."); return
            config_path.write_text(json.dumps({"pin": pin_var.get(), "vault_passphrase": pass_var.get()}), encoding="utf-8")
            try: config_path.chmod(0o600)
            except OSError: pass
            root.destroy()
        tk.Button(root, text="Start Studio", command=save).pack(pady=16)
        root.mainloop()
        config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
        pin, passphrase = config.get("pin"), config.get("vault_passphrase")
        if not pin or not passphrase: return 0
    os.environ["OMNINOTE_PIN"] = pin
    os.environ["OMNINOTE_VAULT_PASSPHRASE"] = passphrase
    os.environ["OMNINOTE_DB"] = str(data / "omninote.db")
    os.environ["OMNINOTE_DUCKDB"] = str(data / "omninote.duckdb")
    os.environ["OMNINOTE_UPLOADS"] = str(data / "uploads")
    os.environ["OMNINOTE_UI"] = str(resource("ui"))
    os.environ["OMNINOTE_SECRET"] = config.get("secret") or __import__("secrets").token_hex(32)
    if "secret" not in config:
        config["secret"] = os.environ["OMNINOTE_SECRET"]; config_path.write_text(json.dumps(config), encoding="utf-8")
    import uvicorn
    from omninote.app import create_app
    port = free_port()
    app = create_app()
    if "--smoke" in sys.argv:
        import uvicorn as u
        server = u.Server(u.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True); thread.start()
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
            except OSError: time.sleep(0.05)
        server.should_exit = True; thread.join(timeout=5); return 0
    import tkinter as tk
    root = tk.Tk(); root.title("OmniNote Studio"); root.geometry("420x210"); root.resizable(False, False)
    tk.Label(root, text="OmniNote Studio", font=("Georgia", 22)).pack(pady=(24, 6))
    url = f"http://127.0.0.1:{port}"
    tk.Label(root, text=f"Running at {url}\nPIN is the one you chose on first run.").pack()
    tk.Button(root, text="Open Studio", command=lambda: webbrowser.open(url)).pack(pady=18)
    threading.Thread(target=lambda: uvicorn.run(app, host="127.0.0.1", port=port, log_level="error"), daemon=True).start()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
