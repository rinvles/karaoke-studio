"""Karaoke Studio'yu pencere açmadan başlatır (pythonw ile).
Çıktılar data/log.txt dosyasına yazılır. Zaten açıksa sadece tarayıcıyı açar.
Tarayıcı, sunucu gerçekten bağlantı kabul etmeye başlayınca açılır.
Açılışta hata olursa ekranda bir uyarı penceresi gösterilir."""
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"
ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "data" / "log.txt"


def port_open() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def alert(msg: str):
    """Windows'ta uyarı penceresi; diğer sistemlerde sadece log."""
    print(msg, flush=True)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "Karaoke Studio", 0x10)
    except Exception:
        pass


def open_when_ready(timeout: float = 120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if port_open():
            webbrowser.open(URL)
            return
        time.sleep(0.5)
    alert("Karaoke Studio 2 dakikada açılamadı.\n\nAyrıntılar: " + str(LOG))


def hide_child_consoles():
    """Windows: ffmpeg, yt-dlp, Whisper gibi alt programlar kendi siyah pencerelerini açmasın."""
    if not sys.platform.startswith("win"):
        return
    import subprocess
    NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
    orig = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | NO_WINDOW
        orig(self, *args, **kwargs)

    subprocess.Popen.__init__ = init


def main():
    hide_child_consoles()
    LOG.parent.mkdir(exist_ok=True)
    log = open(LOG, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    print(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} başlatılıyor =====", flush=True)
    if port_open():
        webbrowser.open(URL)
        return
    threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        import uvicorn
        uvicorn.run("app.server:app", host=HOST, port=PORT, use_colors=False)
    except BaseException as e:  # SystemExit dahil: uvicorn başlatamazsa
        traceback.print_exc()
        if not isinstance(e, KeyboardInterrupt):
            alert(f"Karaoke Studio açılırken hata oluştu:\n\n{e}\n\nAyrıntılar: {LOG}\nBu dosyanın son satırlarını Claude'a gönderebilirsin.")
        raise


if __name__ == "__main__":
    main()
