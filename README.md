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
6. **Geçişler** (*Görünüm → Şarkı geçişleri*): 🔥 *Yaratıcı* (ritmi bulup son ölçüyü hızlanarak döndürür, yeni şarkı tam vuruşta “drop” ile girer), 🎧 *DJ geçişi* (filtre + bas değişimi), 🌊 *Eko çıkışı*, 〰 *Yumuşak*, ⏸ *Sessiz boşluk*. Bir şarkıda **⇄ Geçişi dinle** ile sonraki şarkıya geçişi videoyu oluşturmadan duyabilirsin. **Nefes arası** (0–20 sn) açıksa geçişten sonra yeni şarkının sözsüz ilk ölçüsü filtreli döner ve ekranda “Sıradaki” yazar; söyleyenler dinlenir.
7. Video bitince **YouTube'a yüklemek ister misin?** diye sorar. Aşağıdaki kurulumu yaptıysan **Gizli yükle** ile video başlığı ve şarkı listesiyle kanalına gizli yüklenir, sonra YouTube Studio'da açıp kontrol edersin. Kurulum yoksa (ya da *Kendim yükleyeceğim* dersen):
   - YouTube'un yükleme sayfası açılır (kanal, başlık, gizlilik seçimlerini sen yaparsın),
   - video dosyası klasörde seçili olarak açılır — YouTube'a sürükleyip bırak,
   - şarkı listesi panoya kopyalanır — YouTube'da *Açıklama* kutusuna yapıştır, videoda şarkı bölümleri olur.
   Yükleme bitince **Temizle / Yükledim, temizle** → **Eminim, sil** dersen oturumdaki şarkılar ve video bilgisayardan silinir.

1 saatlik 1080p video, NVIDIA kodlayıcıyla (NVENC) genelde birkaç dakikada çıkar. *720p* seçersen daha da hızlı olur.

## Sözler nereden geliyor?

1. **LRCLIB** (lrclib.net): Ücretsiz, satır satır zamanlı sözler. Çoğu bilinen şarkı burada var.
2. Zamanlı söz yoksa **düz metin + Whisper** ile otomatik zamanlanır.
3. Hiç yoksa **Whisper** kulaktan yazar (vokal kanalını dinler). Bunu mutlaka kontrol et.

> İpucu: Klip versiyonları (başında intro olan) LRCLIB zamanlamasıyla kayabilir. Mümkünse "Official Audio" linklerini kullan ya da *Söz kaydırma* ile düzelt.

## YouTube'a otomatik gizli yükleme (isteğe bağlı, bir kerelik ~10 dk)

1. **console.cloud.google.com** → üstten yeni bir proje oluştur (ör. *Karaoke Studio*).
2. *APIs & Services → Library* → **YouTube Data API v3** → **Enable**.
3. *Google Auth Platform* (ya da *OAuth consent screen*) → **Get started**: uygulama adı ve e-postanı yaz, kitle (Audience) olarak **External** seç.
4. *Audience* → **Test users** → kendi Gmail adresini ekle.
5. *Clients* → **Create client** → tür: **Desktop app** → oluştur → **Download JSON**.
6. İnen dosyanın adını **`client_secret.json`** yap ve `C:\KaraokeStudio` klasörüne koy.

İlk yüklemede bilgisayarda Google giriş penceresi açılır; hesabını/kanalını seçip izin verirsin. Videolar her zaman **gizli** yüklenir; yayınlamak istersen Studio'dan sen değiştirirsin.
Not: Uygulama Google'da “test” modunda kaldığı için giriş yaklaşık haftada bir yenilenebilir; o zaman pencere tekrar açılır.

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
- `app/transitions.py`, `app/beats.py` — şarkı geçişleri (DJ, eko, yaratıcı loop-roll) ve ritim analizi
- `app/youtube.py` — isteğe bağlı gizli YouTube yükleme
- `app/static/index.html` — arayüz
- `docs/` — GitHub Pages tanıtım sayfası

## Sorumlu kullanım

Kişisel kullanım içindir. Şarkılar ve sözler sahiplerine aittir. İndirdiğin içerikler için YouTube'un kullanım koşullarına ve telif haklarına uymak senin sorumluluğunda.

## Lisans

MIT
