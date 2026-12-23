# İçerik Dönüştürücü

Uzun metinleri **7 farklı platforma** (**LinkedIn gönderisi**, **Instagram açıklaması**, **X (Twitter) zinciri**, **WhatsApp/Telegram duyurusu**, **E-posta bülteni**, **Kısa video senaryosu** ve **YouTube**) dönüştüren, ardından tüm üretilen içeriklerin kaynak metne sadık kalıp kalmadığını tek çağrıda denetleyen web uygulaması.

## Özellikler

- **Esnek girdi:** 200–15.000 karakter arası metin yapıştırma veya `.txt` / `.md` dosyası yükleme, tek tıkla **"Örnek metinle dene"** desteği.
- **7 Platform ve Akıllı Seçim:**
  - **Metin Gönderileri (Grup 1):** LinkedIn, Instagram, X (Twitter) Zinciri, WhatsApp/Telegram Duyurusu
  - **Uzun ve Yapılandırılmış İçerikler (Grup 2):** E-posta Bülteni, Kısa Video Senaryosu (Reels/TikTok/Shorts), YouTube
  - Varsayılan olarak LinkedIn, Instagram ve E-posta seçili gelir; **"Tümünü seç"** düğmesiyle 7 platform tek tıkla seçilebilir.
- **İki Gruplu Üretim + Kısmi Hata Dayanıklılığı:**
  1. **Analiz:** Ana mesajı, önemli noktaları ve somut olguları (sayı, tarih, isim, iddia) çıkarır; anlamsız veya yetersiz metinlerde `is_valid: false` döndürerek zinciri durdurur.
  2. **Gruplu Üretim:** Seçilen platformlar iki gruba ayrılır; her dolu grup için tek çağrı yapılır, seçim olmayan grup hiç çağrılmaz. Bir grup hata verirse diğer grubun sonuçları yine kullanıcıya gösterilir.
  3. **Tek Çağrıda Sadakat Denetimi ve Hedefli Düzeltme:** Tüm üretilen çıktılar tek çağrıda kaynak metinle karşılaştırılır. Sorun bulunursa **yalnızca sorunlu platformlar** bir kez yeniden üretilir; sorun sürerse kullanıcıya açık uyarı gösterilir.
- **Dinamik Prompt Enjeksiyonu:** Her çağrıda prompta yalnızca o çağrıda seçilen platformların kuralları (`src/platform_rules.json`) ve `v2`'de yalnızca seçilen platformların kısa özgün few-shot örnekleri (`prompts/v2/examples/*.txt`) eklenir.
- **Platforma Özel Arayüz ve Kopyalama:** Mobilde taşmadan sarmalanan sekmeler, X zincirinde her gönderi için ayrı kart ve ayrı kopyalama düğmesi, kısa videoda giriş + sahne sahne (konuşma, ekran yazısı, görsel önerisi) + kapanış görünümü, YouTube başlık/açıklama/etiket görünümü ve tekil platform yeniden üretim.
- **Güvenlik:** `GEMINI_API_KEY` yalnızca sunucuda `.env` dosyasından okunur; tüm model çıktıları ön yüzde yalnızca düz metin (`textContent`) olarak işlenir.

## Kurulum

### Ön Koşullar
- Python 3.10 veya üzeri
- Google AI Studio'dan alınmış bir `GEMINI_API_KEY`

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
Ardından `.env` dosyasını açıp `GEMINI_API_KEY` değerini kendi anahtarınızla güncelleyin.

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```
Ardından `.env` dosyasını açıp `GEMINI_API_KEY` değerini kendi anahtarınızla güncelleyin.

### Ortam Değişkenleri (`.env`)
| Değişken | Varsayılan | Açıklama |
| --- | --- | --- |
| `GEMINI_API_KEY` | *(zorunlu)* | Sunucu tarafında kullanılan Gemini API anahtarı |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Kullanılacak Gemini model adı |
| `GEMINI_THINKING_LEVEL` | `low` | `minimal`, `low`, `medium`, `high` |
| `PROMPT_VERSION` | `v2` | Web uygulamasının varsayılan prompt sürümü (`v1` / `v2`) |

## Uygulamayı Çalıştırma

Sanal ortam aktifken:
```bash
uvicorn src.app:app --reload --host 127.0.0.1 --port 8000
```
Tarayıcıda `http://127.0.0.1:8000` adresini açın.

## Test Komutları

### 1. Birim ve Entegrasyon Testleri (API anahtarı gerektirmez)
```bash
pytest -v
```

### 2. v1 & v2 Karşılaştırmalı Değerlendirme Testleri (8 senaryo × 2 çalıştırma, 7 platform)
`.env` içinde geçerli `GEMINI_API_KEY` tanımlıysa tek komutla 8 senaryonun tamamını v1 ve v2'de aynı platform seçimleriyle 2'şer kez çalıştırır, istekler arasında bekler, `429` hatalarında artan sürelerle yeniden dener ve yarıda kalırsa kaldığı yerden devam eder:
```bash
python -m tests.run_eval
```
İsteğe bağlı parametreler:
```bash
python -m tests.run_eval --version v1        # Yalnızca v1 çalıştır
python -m tests.run_eval --version v2        # Yalnızca v2 çalıştır
python -m tests.run_eval --delay 4.0         # Çağrılar arası bekleme süresi (sn)
python -m tests.run_eval --reset             # Önceki ham sonuçları sıfırla
```
Sonuçlar `tests/results/raw_runs.jsonl`, `tests/results/summary.json` ve `tests/results/comparison.md` dosyalarına kaydedilir.

## Klasör Yapısı

```text
.
├── .env.example              # Örnek ortam değişkenleri şablonu (.env git'e girmez)
├── .gitignore                # .env, .venv ve önbellek hariç tutmaları
├── README.md                 # Kurulum ve kullanım kılavuzu
├── requirements.txt          # Python bağımlılıkları
├── prompts/
│   ├── v1/                   # Temel 7 platform prompt sürümü (few-shot yok)
│   ├── v2/                   # Dinamik few-shot + veri-talimat güvenlik sınırlı sürüm
│   │   └── examples/         # 7 platform için ayrı kısa özgün örnek dosyaları
│   └── changelog.md          # v1 -> v2 değişiklik günlüğü ve gerekçeleri
├── src/
│   ├── app.py                # FastAPI sunucusu ve API uç noktaları
│   ├── config.py             # Ortam ayarları, grup yönlendirme ve platform kuralları yükleyicisi
│   ├── platform_rules.json   # Tek merkezli 7 platform, 2 grup ve ton kuralları konfigürasyonu
│   ├── schemas.py            # 7 platformluk Gemini Structured Output ve API Pydantic modelleri
│   ├── prompt_loader.py      # v1/v2 şablon okuyucu ve seçili platforma özel few-shot enjektörü
│   ├── gemini_client.py      # google-genai SDK istemcisi, retry ve hata yönetimi
│   ├── formatter.py          # 7 platform biçimlendirme, emoji/hashtag/kelime/karakter sayaçları
│   └── pipeline.py           # Analiz -> 2 Gruplu Üretim -> Tek Denetim -> Hedefli 1x Düzeltme
├── public/
│   ├── index.html            # 7 platformlu sade Türkçe arayüz
│   ├── styles.css            # Modern ve mobil uyumlu stiller (sarmalanan sekmeler)
│   └── app.js                # Framework'süz istemci (yalnızca textContent)
├── tests/
│   ├── scenarios.py          # 7 platformu kapsayan 8 standart değerlendirme senaryosu
│   ├── metrics.py            # 7 platform için kodla ölçülen deterministik kalite metrikleri
│   ├── run_eval.py           # Devam edebilen (resumable) v1/v2 test çalıştırıcısı
│   ├── test_app.py           # Pytest birim ve entegrasyon testleri (14 test)
│   └── results/              # Ham test çıktıları ve v1-v2 karşılaştırma tablosu
└── docs/
    ├── kararlar.md           # Belirsiz noktalarda alınan tasarım kararları
    ├── rapor.md              # Teknik proje raporu ve test bulguları
    └── proje-rehberi.md      # Dosya dosya akış rehberi ve 10 soru-cevap
```
