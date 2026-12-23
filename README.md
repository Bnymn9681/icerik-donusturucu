# İçerik Dönüştürücü

Uzun metinleri **LinkedIn gönderisi**, **Instagram açıklaması** ve **E-posta bülteni** formatlarına tek adımda dönüştüren, ardından üretilen içeriklerin kaynak metne sadık kalıp kalmadığını otomatik olarak denetleyen web uygulaması.

## Özellikler

- **Esnek girdi:** 200–15.000 karakter arası metin yapıştırma veya `.txt` / `.md` dosyası yükleme, tek tıkla **"Örnek metinle dene"** desteği.
- **Özelleştirme:** Tek veya çoklu platform seçimi, ton seçimi (*Profesyonel*, *Samimi*, *Eğitici*) ve isteğe bağlı hedef kitle alanı.
- **3 aşamalı Prompt Zinciri:**
  1. **Analiz:** Ana mesajı, önemli noktaları ve somut olguları (sayı, tarih, isim, iddia) çıkarır; anlamsız veya yetersiz metinlerde `is_valid: false` döndürerek zinciri durdurur.
  2. **Üretim:** Seçilen tüm platformların içeriğini tek Gemini API çağrısında, tek merkezli platform kurallarına (`src/platform_rules.json`) uygun olarak üretir.
  3. **Sadakat Denetimi:** Çıktıları kaynakla karşılaştırır, desteklenmeyen iddiaları listeler; sorun varsa üretimi en fazla **1 kez** otomatik düzeltir, sorun sürerse kullanıcıya açık uyarı gösterir.
- **Platform sekmeleri ve tekil yeniden üretim:** Her sekmede karakter/kelime/hashtag sayaçları, tek tıkla kopyalama, sadakat denetimi sonucu ve *"daha kısa olsun"* gibi kısa talimatlarla yalnızca o platformu yeniden üretme özelliği.
- **Güvenlik:** `GEMINI_API_KEY` yalnızca sunucu tarafında `.env` dosyasından okunur; tüm model çıktıları ön yüzde yalnızca düz metin (`textContent`) olarak işlenir.
- **Prompt sürümleri ve değerlendirme:** `prompts/v1` (temel) ve `prompts/v2` (few-shot + veri-talimat güvenlik sınırı) sürümlerini 8 senaryo × 2 çalıştırmayla karşılaştıran, 429 üstel geri çekilmeli ve yarıda kalınca kaldığı yerden devam eden test çalıştırıcısı.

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

### 2. v1 & v2 Karşılaştırmalı Değerlendirme Testleri (8 senaryo × 2 çalıştırma)
`.env` içinde geçerli `GEMINI_API_KEY` tanımlıysa tek komutla tüm v1 ve v2 testlerini çalıştırır, istekler arasında bekler, `429` hatalarında artan sürelerle yeniden dener ve yarıda kalırsa kaldığı yerden devam eder:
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
│   ├── v1/                   # Temel prompt sürümü (few-shot yok)
│   ├── v2/                   # Few-shot + veri-talimat güvenlik sınırlı sürüm
│   └── changelog.md          # v1 -> v2 değişiklik günlüğü ve gerekçeleri
├── src/
│   ├── app.py                # FastAPI sunucusu ve API uç noktaları
│   ├── config.py             # Ortam ayarları ve platform kuralları yükleyicisi
│   ├── platform_rules.json   # Tek merkezli platform ve ton kuralları konfigürasyonu
│   ├── schemas.py            # Gemini Structured Output ve API Pydantic modelleri
│   ├── prompt_loader.py      # v1/v2 şablon okuyucu ve güvenli değişken yerleştirici
│   ├── gemini_client.py      # google-genai SDK istemcisi, retry ve hata yönetimi
│   ├── formatter.py          # Çıktı biçimlendirme, hashtag temizleme ve sayaçlar
│   └── pipeline.py           # Analiz -> Üretim -> Denetim (+1x düzeltme) zinciri
├── public/
│   ├── index.html            # Sade, erişilebilir Türkçe arayüz
│   ├── styles.css            # Modern ve mobil uyumlu stiller
│   └── app.js                # Framework'süz istemci (yalnızca textContent)
├── tests/
│   ├── scenarios.py          # 8 standart test senaryosu
│   ├── metrics.py            # Kodla ölçülen deterministik kalite metrikleri
│   ├── run_eval.py           # Devam edebilen (resumable) v1/v2 test çalıştırıcısı
│   ├── test_app.py           # Pytest birim ve entegrasyon testleri
│   └── results/              # Ham test çıktıları ve v1-v2 karşılaştırma tablosu
└── docs/
    ├── kararlar.md           # Belirsiz noktalarda alınan tasarım kararları
    ├── rapor.md              # Teknik proje raporu ve test bulguları
    └── proje-rehberi.md      # Dosya dosya akış rehberi ve 10 soru-cevap
```
