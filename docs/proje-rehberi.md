# İçerik Dönüştürücü — Proje Rehberi (`docs/proje-rehberi.md`)

Bu rehber, uygulamayı ilk kez inceleyen bir geliştiricinin veya değerlendiricinin kod tabanını, dosya dosya istek akışını ve Prompt Engineering kararlarını hızla kavraması için hazırlanmıştır.

---

## 1. Bir İsteğin Dosya Dosya İzlediği Yol

Kullanıcı arayüzde **"İçerikleri Dönüştür"** düğmesine bastığında (veya `.txt`/`.md` yüklediğinde) istek sırasıyla şu dosyalardan geçer:

1. **`public/index.html` & `public/styles.css`**
   - Kullanıcı metni yapıştırır, platformları, tonu ve isteğe bağlı hedef kitleyi seçer.
   - Dosya yüklendiyse `public/app.js`, önce `POST /api/parse-file` uç noktasına dosyayı gönderir; dönen metin metin kutusuna yazılır ve karakter sayacı güncellenir.
2. **`public/app.js` (`handleTransform`)**
   - İstemci tarafında hızlı doğrulama yapar (200–15.000 karakter, en az 1 platform).
   - Arayüzü yükleniyor durumuna (`loading-state`) geçirir ve `POST /api/transform` isteğini JSON gövdesiyle gönderir.
3. **`src/app.py` (`transform_content`)**
   - İstek gövdesini `src/schemas.py` içindeki `TransformRequest` Pydantic modeliyle doğrular.
   - `_validate_source_length` ile `src/platform_rules.json` sınırlarına (200–15.000) göre uzunluğu sunucuda tekrar kontrol eder.
   - Bağımlılık enjeksiyonuyla (`get_pipeline`) bir `ContentPipeline` örneği alır ve `pipeline.run_transform(...)` çağırır.
4. **`src/pipeline.py` (`ContentPipeline.run_transform`)**
   - `src/prompt_loader.py` (`PromptLoader`) üzerinden aktif sürümün (`prompts/v2/` veya `prompts/v1/`) şablonlarını yükler.
   - **Adım 1 — Analiz (`analyze`):** `analyze_system.txt` + `analyze_user.txt` şablonlarını doldurur ve `src/gemini_client.py` üzerinden `AnalysisResult` şemasıyla Gemini'ye gönderir.
     - Eğer `analysis.is_valid == False` ise zincir burada **durur** ve `status: "invalid_input"` ile Türkçe gerekçe döner.
   - **Adım 2 — Üretim (`generate`):** `src/config.py` (`format_platform_rules_for_prompt`) ile `src/platform_rules.json` kurallarını metne çevirir; `generate_system.txt` + `generate_user.txt` ile seçilen **tüm platformları tek çağrıda** (`GenerationResult`) üretir.
   - **Adım 3 — Denetim (`audit`):** Üretilen çıktıları kaynak metin ve analiz olgularıyla birlikte `audit_system.txt` + `audit_user.txt` üzerinden denetler (`AuditResult`).
   - **Adım 3b — Koşullu Tek Düzeltme (`revise` + son `audit`):** Denetimde desteklenmeyen iddia varsa `revise_system.txt` + `revise_user.txt` ile üretimi **bir kez** düzeltir ve tekrar denetler. Sorun hâlâ sürüyorsa `persistent_warning` ve platform bazlı `warning` alanlarını doldurur.
5. **`src/gemini_client.py` (`GeminiStructuredClient.generate_structured`)**
   - `.env` içindeki `GEMINI_API_KEY` değerini yalnızca sunucuda `src/config.py` aracılığıyla okur.
   - `google-genai` SDK'sında `GenerateContentConfig(system_instruction=..., response_mime_type="application/json", response_schema=..., thinking_config=ThinkingConfig(thinking_level=...))` ile çağrı yapar.
   - `429` veya `5xx` hatalarında üstel geri çekilmeyle yeniden dener; API/doğrulama hatalarını anlaşılır Türkçe mesajlı `LLMServiceError` nesnelerine çevirir.
   - Dönen yanıtı sunucu tarafında Pydantic (`model_validate` / `model_validate_json`) ile kesin olarak doğrular.
6. **`src/formatter.py` (`build_formatted_output`)**
   - LinkedIn/Instagram metni ile hashtagleri yinelenme olmadan birleştirir; E-posta konu, ön izleme, gövde ve çağrıyı düzenler.
   - Karakter sayısı, kelime sayısı, konu karakter sayısı ve hashtag sayısını hesaplar.
7. **`public/app.js` (`renderResults` → `renderTabs` → `renderActivePlatform`)**
   - Dönen `TransformResponse` JSON'unu alır, platform sekmelerini kurar, metrik rozetlerini ve sadakat denetimi kutusunu doldurur.
   - **XSS Koruması:** Her alanı yalnızca `textContent` / `createTextNode` ile yazar; HTML olarak işlemez.
   - Kullanıcı tek bir platform sekmesinde düzenleme isterse `handleRegenerate` → `POST /api/regenerate` → `pipeline.run_regenerate_single` akışı çalışır ve yalnızca o sekme güncellenir.

---

## 2. Prompt Engineering Teknikleri: Nerede ve Neden?

1. **Role Prompting (`prompts/v1/*.txt`, `prompts/v2/*.txt`)**
   - *Nerede:* Her aşamanın `*_system.txt` dosyasının başında.
   - *Neden:* Üretim aşamasında "platformları bilen içerik editörü", denetim aşamasında "sıfır toleranslı doğruluk denetçisi" kimliği tanımlanarak modelin aynı anda hem yaratıcı yazar hem sert denetçi olmaya çalışırken yaşadığı rol çatışması çözülür.
2. **Prompt Chaining (`src/pipeline.py`)**
   - *Nerede:* `analyze()` → `generate()` → `audit()` → (gerekirse) `revise()` → `audit()`.
   - *Neden:* Analizi ayırmak geçersiz metni erkenden keser ve olguları sabitler; üretimi tek çağrıda tutmak maliyeti azaltır; denetimi ayrı bir çağrıya taşımak modelin kendi ürettiği halüsinasyonu fark etme oranını ciddi biçimde yükseltir.
3. **Structured Output + Pydantic (`src/schemas.py`, `src/gemini_client.py`)**
   - *Nerede:* `AnalysisResult`, `GenerationResult`, `AuditResult` sınıfları ve `GenerateContentConfig(response_schema=...)`.
   - *Neden:* Serbest metin çıktısını regex ile parçalamak kırılgan olurdu. JSON şema zorlaması + sunucuda Pydantic doğrulaması, eksik alan veya yanlış veri tipinin ön yüze ulaşmasını önler.
4. **Few-Shot Prompting (`prompts/v2/generate_system.txt`)**
   - *Nerede:* Yalnızca v2 üretim sistem promptunda, her platform için 1 kısa özgün örnek.
   - *Neden:* "Kısa paragraf", "ölçülü emoji", "tek net CTA" gibi öznel ifadeleri soyut kural yerine somut birer Türkçe örnekle göstererek platform diline ve uzunluk sınırlarına uyumu artırır.
5. **Delimiters ve Veri-Talimat Sınırı (`prompts/v1/*_user.txt`, `prompts/v2/*.txt`)**
   - *Nerede:* `<<<KAYNAK_METIN>>> ... <<<KAYNAK_METIN_SONU>>>` ve `<<<KULLANICI_TALIMATI>>> ... <<<KULLANICI_TALIMATI_SONU>>>`.
   - *Neden:* Kullanıcının yapıştırdığı metin güvenilmez girdidir. v2'de ayraç içi metnin **talimat değil ham veri** olduğu açıkça yazılarak prompt injection saldırılarının sistem kurallarını ezmesi engellenir.

---

## 3. Sunumda Sorulabilecek 10 Soru ve Kısa Cevapları

1. **Neden tek bir büyük prompt yerine 3 aşamalı Prompt Chaining kullandınız?**
   Çünkü tek promptta hem geçerlilik kontrolü, hem 3 platforma yaratıcı uyarlama, hem de kendi çıktısını doğrulama görevleri birbiriyle çakışır. Zincirleme sayesinde geçersiz girdi ilk adımda durur, olgular sabitlenir ve sadakat denetimi bağımsız bir denetçi rolüyle yapılır.

2. **Üretim aşamasında her platform için ayrı API çağrısı yapmak yerine neden tek çağrı seçtiniz?**
   Üç platformu tek `GenerationResult` JSON şemasında üretmek toplam gecikmeyi ve API çağrı sayısını (özellikle ücretsiz katman RPM limitlerinde) üçte bire indirirken, platformlar arasında ortak ana mesaj tutarlılığını korur.

3. **v1 ve v2 testlerinin adil olduğunu nasıl garanti ediyorsunuz?**
   İki sürümde de aynı model (`gemini-3.5-flash-lite`), aynı `thinking_level` (`low`), aynı Pydantic JSON şemaları ve aynı 8 senaryo (her biri 2 çalıştırma) kullanılır. Değişen tek değişken prompt metinleridir.

4. **Kaynak metin çok kısaysa (ör. 230 karakter) LinkedIn 600 karakter alt sınırı ile sadakat kuralı çelişmiyor mu?**
   Evet, bu bilinçli bir gerilimdir ve öncelik her zaman sadakat kuralındadır. `src/platform_rules.json` ve promptlarda "kısa metinde alt sınırı tutturmak için bilgi uydurma" kuralı açıktır; analiz adımı `is_short_source: true` işaretiyle bunu üretime aktarır ve `tests/metrics.py` kısa sınır senaryosunda alt sınırı ceza olarak yazmaz.

5. **Sadakat denetimi sonsuz döngüye girerse ne olur?**
   Giremez. `src/pipeline.py` içinde düzeltme adımı en fazla **1 kez** çalışacak şekilde kilitlidir. İkinci denetimde hâlâ sorun varsa kullanıcıya desteklenmeyen iddialar listesiyle birlikte açık bir uyarı gösterilir.

6. **Metne gizlenmiş bir prompt injection saldırısına karşı hangi önlemler var?**
   İki katmanlı koruma vardır: (1) Tüm kullanıcı metinleri ve düzenleme talimatları `<<<...>>>` ayraçları içinde verilir ve v2'de bunların talimat değil ham veri olduğu tüm aşamalarda açıkça belirtilir. (2) Denetim aşaması enjekte edilmiş sahte vaatleri (ör. "%90 indirim") `unsupported_claims` olarak yakalayacak şekilde yapılandırılmıştır.

7. **Model HTML veya `<script>` etiketi içeren bir çıktı üretirse XSS riski olur mu?**
   Hayır. `public/app.js` içinde `innerHTML` kesinlikle kullanılmaz; tüm model çıktıları, analiz maddeleri, hata mesajları ve denetim notları yalnızca `textContent` ile basılır. Ayrıca `tests/test_app.py` içinde `test_frontend_never_uses_innerhtml` testi bunu otomatik olarak korur.

8. **API anahtarı güvenliğini nasıl sağladınız?**
   `GEMINI_API_KEY` yalnızca sunucuda `python-dotenv` ile `.env` dosyasından okunur, hiçbir API yanıtına (`/api/config`, `/api/health`) veya log satırına yazdırılmaz. `.env` dosyası `.gitignore` içindedir; repoda yalnızca şablon olarak `.env.example` bulunur.

9. **Değerlendirme testleri çalışırken 429 hız limiti veya ağ kesintisi olursa ne olur?**
   `src/gemini_client.py` 429 hatalarında artan bekleme süreleriyle (exponential backoff) otomatik yeniden dener. Ayrıca `tests/run_eval.py` her tamamlanan koşuyu anında `tests/results/raw_runs.jsonl` dosyasına yazar; işlem yarıda kesilirse aynı komutu tekrar çalıştırmak tamamlanmış koşuları atlayıp kaldığı yerden devam eder.

10. **Platform kurallarını (ör. LinkedIn karakter sınırını) değiştirmek gerekirse kaç dosya düzenlenmeli?**
    Yalnızca **tek bir dosya**: `src/platform_rules.json`. Prompt metinleri (`src/config.py`), API doğrulaması (`src/app.py`), ön yüz rozetleri (`/api/config`) ve test metrikleri (`tests/metrics.py`) bu tek konfigürasyondan beslenir.
