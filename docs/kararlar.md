# Mimari ve Tasarım Kararları (`docs/kararlar.md`)

Bu belge, proje geliştirilirken ve 3 platformdan 7 platforma genişletilirken belirsiz veya açık uçlu noktalarda tercih edilen en basit ve makul kararları gerekçeleriyle kaydeder.

## 1. Tek Kaynaklı 7 Platform ve 2 Grup Konfigürasyonu
- **Karar:** Tüm 7 platformun sınırları, kuralları, grup eşleşmeleri (`short_text` ve `long_structured`), varsayılan seçimleri (`linkedin`, `instagram`, `email`), ton tanımları ve girdi sınırları tek bir JSON dosyasında (`src/platform_rules.json`) tutuldu.
- **Gerekçe:** Backend doğrulaması (`src/app.py`), dinamik prompt kural enjeksiyonu (`src/config.py`), otomatik test metrikleri (`tests/metrics.py`) ve ön yüz rozetleri (`/api/config` üzerinden `public/app.js`) tek gerçek kaynaktan (Single Source of Truth) beslenir.

## 2. İki Gruplu Üretim Şemaları ve Kısmi Başarı Durumu
- **Karar:** Grup 1 (`short_text`: `linkedin`, `instagram`, `x_thread`, `messaging`) için `TextPostsGenerationResult`, Grup 2 (`long_structured`: `email`, `short_video`, `youtube`) için `StructuredGenerationResult`, hedefli düzeltme ve tekil yeniden üretim için ise 7 alanlı `GenerationResult` tanımlandı. Bir grup hata verip diğeri başarılı olursa `TransformResponse.status = "partial_success"` döner ve `group_errors` listesi hatayı taşırken başarılı grubun çıktıları normal şekilde denetlenip kullanıcıya gösterilir.
- **Gerekçe:** 7 karmaşık platformu tek JSON şemasında üretmek yerine 2 uyumlu gruba bölmek çıktı token baskısını ve şema karmaşıklığını azaltır; seçim olmayan grup hiç çağrılmaz; kısmi hatalarda kullanıcının tüm çıktıyı kaybetmesi önlenir.

## 3. Seçili Platforma Özel Dinamik Few-Shot Enjeksiyonu
- **Karar:** `v2` few-shot örnekleri tek bir dev metin yerine `prompts/v2/examples/<platform_id>.txt` altında 7 ayrı dosyada tutuldu. `PromptLoader.load_few_shot_examples(platforms)` yalnızca o çağrıda seçilen platformların örneklerini prompta ekler; `v1` için boş metin döndürür.
- **Gerekçe:** Seçilmeyen platformların örneklerini modele göndermemek hem token tüketimini düşürür hem de modelin ilgisiz platform formatlarına kaymasını engeller. Tüm 7 örnek aynı özgün konuda (Bursa Çatı Bahçeleri — 8 test senaryosundan tamamen bağımsız) yazılmıştır.

## 4. Tek Çağrıda Sadakat Denetimi ve Yalnızca Sorunlu Platformlara Hedefli 1x Düzeltme
- **Karar:** Tüm başarılı çıktılar tek `AuditResult` çağrısında denetlenir. Yalnızca `is_faithful: false` veya `unsupported_claims` içeren sorunlu platformlar tespit edilir, `revise()` çağrısı yalnızca o alt küme için **1 kez** çalıştırılır ve son denetim yalnızca düzeltilen o platformlar üzerinde yapılıp sadık platformların denetim sonuçlarıyla birleştirilir.
- **Gerekçe:** Zaten kaynağa sadık çıkmış platformları gereksiz yere yeniden üretip bozma riskini ve gereksiz token maliyetini ortadan kaldırır.

## 5. Yeni Platformların Metrik Ölçüm Kuralları
- **X (Twitter) Zinciri (`x_thread`):** Her gönderi ayrı ayrı `≤270` karakter kontrolüne tabi tutulur; hashtag sayısı tüm zincirdeki toplam hashtag üzerinden (`≤2`) ölçülür. Sayı sadakati kontrolünde otomatik eklenen `1/4` gibi sıra numaraları değil, gönderilerin ham metni kontrol edilir.
- **Kısa Video Senaryosu (`short_video`):** Konuşma kelime sayısı (`70-110`), `hook` + tüm sahnelerin `spoken_text` alanları + `cta` birleşimi üzerinden ölçülür. Ön yüzde hem tam senaryoyu hem de yalnızca konuşma metnini tek tıkla kopyalama düğmesi sunulur.
- **YouTube (`youtube`):** Etiketler `#` öneki temizlenerek normalize edilir (`5-10` adet). Kod tabanlı `check_youtube_fabricated_artifacts` kontrolü, kaynakta geçmeyen zaman damgalarını (`00:00`, `01:30`) ve internet bağlantılarını (`http://`, `https://`, `www.`) otomatik yakalar.
- **WhatsApp / Telegram (`messaging`):** Unicode emoji kümeleri ZWJ dizileri tek emoji sayılacak biçimde (`≤3`) ölçülür; hashtag sayısı kesinlikle `0` olmalıdır.

## 6. Kısa Kaynak Metinlerde Alt Sınır İstisnası
- **Karar:** `is_short_source: true` veya kısa sınır senaryosu (`04_sinira_yakin_kisa`, 232 karakter) durumunda alt karakter, kelime, gönderi (X) ve sahne/süre (kısa video) sınırlarını tutturmak için bilgi uydurmak yasaktır. Üst sınırlar her zaman sıkı kontrol edilirken alt sınır ihlali kısa kaynakta hata sayılmaz.

## 7. Mobilde Taşmayan Sekmeler ve "Tümünü Seç" Geçişi
- **Karar:** Sonuç sekmeleri `.tabs` üzerinde `flex-wrap: wrap` ve kompakt hap (pill) tasarımıyla sarmalanır; 7 sekme mobilde (`390px`) yatay taşma veya kaydırma çubuğu olmadan düzenli satırlara bölünür. **"Tümünü seç"** düğmesi 7 platformu tek tıkla seçer; tümü seçiliyken **"Varsayılanı seç"** haline geçerek tek tıkla varsayılan 3 platforma (`linkedin`, `instagram`, `email`) dönülmesini sağlar.

## 8. Gemini Modeli, `thinking_level` ve Değerlendirme Geçersiz Kılma
- **Karar:** Varsayılan model `gemini-3.5-flash-lite`, `thinking_level=low` olarak korunmuştur. `tests/run_eval.py` içinde `EVAL_SUITE_SCHEMA = "7_platforms_v2"` etiketi tanımlanarak önceki 3 platformluk olası ham kayıtların otomatik olarak geçersiz sayılması sağlanmıştır.

## 9. API Anahtarı Olmadan Geliştirme ve Test Stratejisi
- **Karar:** Ortamda `.env` / `GEMINI_API_KEY` henüz tanımlı olmadığı için:
  1. Tüm 7 platform, 2 gruplu üretim, kısmi hata toleransı, hedefli 1x düzeltme, dinamik kural/few-shot enjeksiyonu ve FastAPI uç noktaları `pytest` ile (`14/14`) doğrulandı.
  2. Gerçek tarayıcıda hem gerçek sunucu `503` akışı hem de 7 platformluk çıktı görünümleri + mobil sekme sarmalaması doğrulandı.
  3. Canlı Gemini API gerektiren 8×2 değerlendirme testleri `tests/results/comparison.md` ve `tests/results/summary.json` içinde **"çalıştırılmadı"** olarak bırakıldı; hiçbir sonuç veya puan uydurulmadı.
