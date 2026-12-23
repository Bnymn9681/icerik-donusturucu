# Mimari ve Tasarım Kararları (`docs/kararlar.md`)

Bu belge, proje geliştirilirken belirsiz veya açık uçlu noktalarda tercih edilen en basit ve makul kararları gerekçeleriyle birlikte kaydeder.

## 1. Tek Kaynaklı Platform Kuralları Konfigürasyonu
- **Karar:** Tüm platform kuralları, karakter/kelime/hashtag sınırları, ton tanımları ve girdi sınırları tek bir JSON dosyasında (`src/platform_rules.json`) tutuldu.
- **Gerekçe:** Hem backend doğrulaması (`src/app.py`), hem prompt şablonları (`src/config.py`), hem otomatik test metrikleri (`tests/metrics.py`) hem de ön yüz rozetleri (`/api/config` üzerinden `public/app.js`) tek bir gerçek kaynaktan (Single Source of Truth) beslenir; kuralların farklı dosyalarda birbirinden kopması engellenir.

## 2. Gemini Modeli ve `thinking_level` Seçimi
- **Karar:** Varsayılan model `gemini-3.5-flash-lite`, varsayılan düşünme seviyesi `GEMINI_THINKING_LEVEL=low` olarak belirlendi ve ikisi de `.env` üzerinden değiştirilebilir yapıldı.
- **Gerekçe:** `gemini-3.5-flash-lite` düşük gecikme ve düşük maliyet sunarken `ThinkingConfig(thinking_level=ThinkingLevel.LOW)` ile yapılandırılmış JSON çıkarma, sayı eşleştirme ve sadakat denetiminde `minimal` seviyeye kıyasla daha tutarlı akıl yürütme sağlar. v1 ve v2 karşılaştırmasında adil ölçüm için model, JSON şemaları ve `thinking_level` iki sürümde birebir sabit tutuldu.

## 3. Structured Output Şema Tasarımı
- **Karar:** Üç aşama için üç sabit Pydantic şeması (`AnalysisResult`, `GenerationResult`, `AuditResult`) tanımlandı. `GenerationResult` içinde `linkedin`, `instagram`, `email` alanları `Optional` yapıldı; seçilmeyen platformların `null` dönmesi istendi.
- **Gerekçe:** Dinamik şema üretmek yerine sabit tek bir `GenerationResult` şeması kullanmak hem v1 ile v2 arasında şema tutarlılığını garanti eder hem de tek çağrıda 1, 2 veya 3 platform üretimini sade bir kodla yönetmeyi sağlar.

## 4. Hashtag ve Uzunluk Ölçüm Standardı
- **Karar:** LinkedIn ve Instagram şemalarında `text` (gövde) ve `hashtags` (etiket dizisi) ayrı alanlar olarak istendi; `src/formatter.py` bunları birleştirip (`formatted_text`) yinelenen hashtagleri temizler. Karakter sayısı bu son yayın metni (`formatted_text`) üzerinden, E-posta kelime sayısı ise `body` alanı üzerinden ölçülür.
- **Gerekçe:** Hashtaglerin ayrı dizide istenmesi hashtag sayımını deterministik yapar ve metin içine kopyalanan tekrar etiketleri engeller.

## 5. E-posta Ön İzleme Metni Üst Sınırı
- **Karar:** Platform kurallarında konu satırı ≤60 karakter ve gövde 150-300 kelime olarak belirtilmiş; ön izleme metni için net bir üst sınır verilmemiştir. E-posta istemcilerinin mobil ve masaüstü kırpma aralıklarına uygun olarak `max_preview_chars: 110` kılavuz değeri belirlendi.

## 6. Kısa Kaynak Metinlerde Alt Sınır Değerlendirmesi
- **Karar:** `is_short_source: true` veya kısa sınır testi (`04_sinira_yakin_kisa`, 232 karakter) durumunda, "alt sınırı tutturmak için bilgi uydurma" kuralı üst önceliklidir. Bu nedenle kısa metinlerde üst sınır kontrol edilirken alt sınır ihlali "hata" sayılmaz.
- **Gerekçe:** Alt karakter sınırını zorlamak, modeli doğrudan uydurma bilgi üretmeye (halüsinasyona) teşvik eder; sadakat kuralı uzunluk alt sınırından önceliklidir.

## 7. Dosya Yükleme Akışı
- **Karar:** Ön yüzde `.txt`/`.md` dosya seçildiğinde `/api/parse-file` uç noktası dosyayı UTF-8 (gerekirse `cp1254`/`latin-1` yedekli) okuyup metin kutusuna doldurur; kullanıcı dönüştürmeden önce metni görebilir ve karakter sayacını doğrulayabilir. Ayrıca doğrudan API ile dosya göndermek isteyenler için `/api/transform-file` multipart uç noktası da eklendi.

## 8. Tek Platform Yeniden Üretim ve Denetim
- **Karar:** `/api/regenerate` isteği, ilk üretimde elde edilen `analysis` nesnesini yeniden kullanarak ekstra analiz maliyeti ve gecikmesi yaratmaz; ancak yeniden üretilen çıktıyı da sadakat denetiminden (ve gerekirse 1 düzeltmeden) geçirir.
- **Gerekçe:** Kullanıcının "daha çarpıcı yap" gibi kısa talimatları sırasında modelin yeni iddia eklemesi engellenmiş olur.

## 9. Aktif Varsayılan Prompt Sürümü
- **Karar:** Web arayüzü karmaşıklığı artırmamak için prompt sürümü seçicisi koyulmadı; sunucu varsayılan olarak `PROMPT_VERSION=v2` kullanır (`.env` üzerinden `v1` yapılabilir, API isteklerinde de isteğe bağlı `prompt_version` gönderilebilir).

## 10. API Anahtarı Olmadan Geliştirme ve Test Stratejisi
- **Karar:** Geliştirme ortamında `.env` / `GEMINI_API_KEY` bulunmadığı için:
  1. Tüm uygulama mantığı, şemalar, metrik ölçerler, prompt şablonları, hata senaryoları ve FastAPI uç noktaları sahte (mock) istemciyle `pytest` üzerinden kapsamlı biçimde test edildi.
  2. Gerçek Gemini API gerektiren 8×2 değerlendirme testleri `tests/results/comparison.md` ve `tests/results/summary.json` içinde açıkça **"çalıştırılmadı"** olarak işaretlendi; hiçbir yapay sonuç veya puan uydurulmadı.
  3. `prompts/v2` sürümü zorunlu gereksinimler (few-shot + ayraç içi verinin talimat olmadığı uyarısı) ve 8 senaryonun statik incelemesi doğrultusunda hazırlandı; canlı API anahtarı eklendiğinde `python -m tests.run_eval` ile deneysel doğrulamaya hazırdır.

## 11. Yerel Git Deposu İzolasyonu
- **Karar:** Üst klasörde başka bir git deposu bulunduğu tespit edildiği için proje klasörünün kökünde `git init` ile bağımsız bir yerel git deposu oluşturuldu; `.env` ve `.venv` `.gitignore` içine eklendi.
