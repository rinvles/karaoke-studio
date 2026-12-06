"""Karaoke Studio'yu pencere açmadan başlatır (pythonw ile).
Çıktılar data/log.txt dosyasına yazılır. Zaten açıksa sadece tarayıcıyı açar."""
import socket
import sys
import threading
import webbrowser
from pathlib import Path

HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"
ROOT = Path(__file__).resolve().parent.parent


def already_running() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def main():
    (ROOT / "data").mkdir(exist_ok=True)
    log = open(ROOT / "data" / "log.txt", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    if already_running():
        webbrowser.open(URL)
        return
    import uvicorn
    threading.Timer(2.5, webbrowser.open, [URL]).start()
    uvicorn.run("app.server:app", host=HOST, port=PORT, use_colors=False)


if __name__ == "__main__":
    main()
