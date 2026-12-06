"""İsteğe bağlı: biten videoyu kendi YouTube kanalına GİZLİ olarak yükler (YouTube Data API v3).

Bir kerelik kurulum: Google Cloud'dan indirilen OAuth dosyası proje klasörüne
`client_secret.json` adıyla konur (README'de adım adım). Dosya yoksa uygulama
elle yükleme yolunu kullanır. İlk yüklemede bilgisayarda Google giriş penceresi açılır;
hangi hesabı/kanalı seçeceğine orada sen karar verirsin."""
from __future__ import annotations

from pathlib import Path

from . import store

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT = store.ROOT / "client_secret.json"
TOKEN = store.DATA / "youtube_token.json"


def status() -> dict:
    return {"configured": CLIENT.exists(), "connected": TOKEN.exists()}


def credentials(on_login=lambda: None):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if TOKEN.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
        except Exception:
            creds = None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if not creds or not creds.valid:
        if not CLIENT.exists():
            raise RuntimeError("client_secret.json bulunamadı (README → YouTube'a otomatik yükleme).")
        on_login()
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True, prompt="select_account consent",
                                      success_message="Karaoke Studio YouTube'a bağlandı. Bu sekmeyi kapatabilirsin.")
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return creds


def upload(path: Path, title: str, description: str, progress=lambda f: None, on_login=lambda: None) -> str:
    """Videoyu gizli yükler; YouTube video kimliğini döndürür."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=credentials(on_login), cache_discovery=False)
    body = {
        "snippet": {"title": title[:100], "description": description[:4900], "categoryId": "10"},
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=16 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        st, resp = req.next_chunk(num_retries=5)
        if st:
            progress(st.progress())
    return resp["id"]


def disconnect():
    TOKEN.unlink(missing_ok=True)
