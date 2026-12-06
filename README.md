# 🎤 Karaoke Studio

Uzun karaoke oturumları için video hazırlayıcı. Şarkıyı adıyla ara, kırp, vokali istediğin kadar kıs; sözler otomatik bulunur ve zamanlanır, bütün oturum tek bir videoda toplanır. Bilgisayarında çalışır, tarayıcıda açılır.

**🌐 Tanıtım sayfası:** https://rinvles.github.io/karaoke-studio/  
**⬇ İndir:** [karaoke-studio-main.zip](https://github.com/rinvles/karaoke-studio/archive/refs/heads/main.zip)

![Karaoke Studio arayüzü](docs/img/editor.webp)

## Kurulum (bir kere)

1. Klasörü bir yere çıkar. Yolunda Türkçe karakter ve boşluk olmaması iyi olur, ör. `C:\KaraokeStudio`.
2. **`1-Kurulum.bat`** dosyasına çift tıkla. Python 3.11, ffmpeg, Deno, PyTorch (CUDA) ve yapay zeka modelleri kurulur (~5 GB, 10–20 dk).
   - Windows "bilinmeyen uygulama" uyarısı verirse: *Ek bilgi → Yine de çalıştır*.
   - Python/ffmpeg ilk kez kurulduysa ve sonraki adımda "bulunamadı" derse: pencereyi kapatıp `1-Kurulum.bat`'ı **bir kez daha** çalıştır.

## Kullanım

**`2-Baslat.bat`**'a çift tıkla. Birkaç saniye sonra tarayıcıda `http://127.0.0.1:8765` açılır (açılmazsa bu adresi kendin yaz). Uygulama arka planda çalışır; kapatmak için sağ üstteki **⏻ Kapat** butonunu kullan.

1. **Şarkı ekle:** Sol üstteki arama kutusuna şarkı ya da sanatçı adını yaz, çıkan sonuçlardan istediğine tıkla. "Stüdyo kaydı" etiketli olanlar sözlerle en iyi eşleşir. (Link yapıştırmak da hâlâ çalışır.)
2. Her şarkı sırayla **indirilir → vokal ayrılır → sözleri bulunur**. RTX 4060'ta şarkı başına yaklaşık 20–40 sn sürer.
3. Bir şarkıya tıkla:
   - **Kırp:** Dalga formunun kenarlarındaki tutamaçları sürükle ya da çalarken *Şu an*'a bas. *Bitişi dinle* ile kesilen yeri kontrol et.
   - **Vokal seviyesi:** %0 = tamamen karaoke, %10 = arkada hafif vokal, %100 = orijinal.
   - **Söz kaydırma:** Sözler sesten önce ya da sonra geliyorsa kaydır.
   - **Sözler yanlışsa:** Genius'tan doğru metni kopyala → *Doğru metni yapıştır* → *Zamanla*. Whisper her satırın ne zaman söylendiğini bulur.
   - Tek bir satırın zamanı kaymışsa: imleci o satıra koy, şarkıda doğru yerde *⏱ Bu satırın zamanı = şu an*'a bas, sonra *Kaydet*.
4. **Video ayarları:** Arka plan seç ya da kendi görselini/videonu yükle. Yazı rengi arka plana göre otomatik seçilir, istersen elle değiştir.
5. Alttan önce **İlk 60 sn'yi dene**, beğenince **Videoyu oluştur**. Video `Videolar` klasörüne kaydedilir.
6. Video bitince **YouTube'a yüklemek ister misin?** diye sorar. *YouTube'da yükle* dersen:
   - YouTube'un yükleme sayfası açılır (kanal, başlık, gizlilik seçimlerini sen yaparsın),
   - video dosyası klasörde seçili olarak açılır — YouTube'a sürükleyip bırak,
   - şarkı listesi panoya kopyalanır — YouTube'da *Açıklama* kutusuna yapıştır, videoda şarkı bölümleri olur.
   Yükleme bitince **Yükledim, temizle** → **Eminim, sil** dersen oturumdaki şarkılar ve video bilgisayardan silinir.

1 saatlik 1080p video, NVIDIA kodlayıcıyla (NVENC) genelde birkaç dakikada çıkar. *720p* seçersen daha da hızlı olur.

## Sözler nereden geliyor?

1. **LRCLIB** (lrclib.net): Ücretsiz, satır satır zamanlı sözler. Çoğu bilinen şarkı burada var.
2. Zamanlı söz yoksa **düz metin + Whisper** ile otomatik zamanlanır.
3. Hiç yoksa **Whisper** kulaktan yazar (vokal kanalını dinler). Bunu mutlaka kontrol et.

> İpucu: Klip versiyonları (başında intro olan) LRCLIB zamanlamasıyla kayabilir. Mümkünse "Official Audio" linklerini kullan ya da *Söz kaydırma* ile düzelt.

## Spotify (isteğe bağlı)

Spotify linkleri anahtarsız da çalışır. Çalışmazsa developer.spotify.com'da ücretsiz bir uygulama oluştur. `config.example.json`'u `config.json` olarak kopyala ve Client ID / Secret'ı yaz.

## Sorun giderme

- **İndirme hatası (YouTube):** `2-Baslat.bat` her açılışta yt-dlp'yi günceller; kapatıp tekrar aç. Hâlâ olmuyorsa *Yanlış şarkı mı indi?* bölümüne başka bir link yapıştır.
- **"GPU bulunamadı":** NVIDIA sürücünü güncelle (GeForce Experience / NVIDIA App).
- Bir şey ters giderse hata kayıtları `data\log.txt` dosyasında; içeriğini kopyalayıp sorabilirsin.

## Klasörler

- `data/` — indirilen şarkılar, ayrılmış vokaller, ayarlar (silersen proje sıfırlanır)
- `data/fonts/` — kendi `.ttf` fontların
- `Videolar/` — oluşturulan videolar

## Teknik yapı

- `app/run.py` — pencere açmadan başlatıcı (kayıtlar `data/log.txt`)
- `app/server.py` — FastAPI ile yerel web sunucusu (`127.0.0.1:8765`)
- `app/sources.py` — YouTube araması ve indirme (yt-dlp), Spotify listelerini okuma
- `app/ml.py` — Demucs (vokal ayırma) ve Whisper (söz çıkarma/zamanlama)
- `app/lyrics.py` — LRCLIB, LRC okuma/yazma, metin–ses hizalama, ekran blokları
- `app/render.py` — ASS altyazı ve ffmpeg (NVENC) ile video üretimi
- `app/static/index.html` — arayüz
- `docs/` — GitHub Pages tanıtım sayfası

## Sorumlu kullanım

Kişisel kullanım içindir. Şarkılar ve sözler sahiplerine aittir. İndirdiğin içerikler için YouTube'un kullanım koşullarına ve telif haklarına uymak senin sorumluluğunda.

## Lisans

MIT
