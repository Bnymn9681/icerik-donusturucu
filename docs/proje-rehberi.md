# İçerik Dönüştürücü — Proje Rehberi (`docs/proje-rehberi.md`)

Bu rehber, 7 platformlu İçerik Dönüştürücü uygulamasının dosya dosya istek akışını, her Prompt Engineering tekniğinin yerini/gerekçesini ve sunumda sorulabilecek 10 sorunun kısa yanıtlarını özetler.

---

## 1. Bir İsteğin Dosya Dosya İzlediği Yol

Kullanıcı arayüzde kaynak metni girip 7 platform arasından seçim yaparak **"İçerikleri Dönüştür"** düğmesine bastığında istek sırasıyla şu dosyalardan geçer:

1. **`public/index.html` & `public/styles.css`**
   - İki grup altında 7 seçilebilir platform kartı sunulur (varsayılan olarak LinkedIn, Instagram ve E-posta seçilidir; **"Tümünü seç"** düğmesiyle 7'si tek tıkla seçilebilir).
   - Dosya yüklendiyse `public/app.js` önce `POST /api/parse-file` uç noktasıyla `.txt`/`.md` metnini editöre alır.
2. **`public/app.js` (`handleTransform`)**
   - İstemci tarafında 200–15.000 karakter ve en az 1 platform kontrolü yapar, yükleniyor durumuna geçer ve `POST /api/transform` isteğini gönderir.
3. **`src/app.py` (`transform_content`)**
   - `src/schemas.py` içindeki `TransformRequest` ile 7 platformdan gelen seçimleri doğrular, `_validate_source_length` ile uzunluk sınırını tekrar denetler ve `ContentPipeline.run_transform` çağırır.
4. **`src/pipeline.py` (`ContentPipeline.run_transform`)**
   - `src/prompt_loader.py` (`PromptLoader`) ile aktif sürümün (`v2` veya `v1`) şablonlarını yükler.
   - **Adım 1 — Analiz (`analyze`):** `AnalysisResult` şemasıyla ana mesaj, önemli noktalar, olgular, ton çelişkisi ve kısa kaynak durumunu çıkarır. `is_valid: false` ise zincir burada durur.
   - **Adım 2 — İki Gruplu Üretim (`generate_group`):** `src/config.py` içindeki `split_platforms_by_group` seçili platformları `short_text` (`TextPostsGenerationResult`) ve `long_structured` (`StructuredGenerationResult`) gruplarına ayırır.
     - Seçimi olmayan grup hiç çağrılmaz.
     - Her dolu grup için prompta yalnızca o gruptaki seçili platformların kuralları (`format_platform_rules_for_prompt`) ve `v2`'de yalnızca o platformların özgün örnekleri (`load_few_shot_examples`) eklenir.
     - Bir grup hata verirse hata `group_errors` listesine kaydedilir; diğer grup başarılı olduysa akış kesilmeden devam eder (`status: "partial_success"`).
   - **Adım 3 — Tek Çağrıda Sadakat Denetimi (`audit`):** Başarılı olan tüm platform çıktıları tek `AuditResult` çağrısında kaynak metin ve analiz olgularıyla karşılaştırılır.
   - **Adım 3b — Yalnızca Sorunlu Platformlara 1x Düzeltme (`revise` + son `audit`):** Denetimde sorun çıkan bir alt küme varsa yalnızca o platformlar 1 kez yeniden üretilir ve yalnızca düzeltilen platformlar son denetimden geçirilir. Sadık platformlara dokunulmaz.
5. **`src/gemini_client.py` (`GeminiStructuredClient.generate_structured`)**
   - `GEMINI_API_KEY` değerini yalnızca sunucuda `.env` dosyasından okur; `google-genai` SDK'sı ile `response_mime_type="application/json"`, `response_schema=...` ve `ThinkingConfig(thinking_level=...)` çağrısını yapar, 429'da üstel geri çekilmeyle tekrar dener ve yanıtı sunucuda Pydantic ile doğrular.
6. **`src/formatter.py` (`build_formatted_output`)**
   - Her platformun kendi yapısına göre düz metin ve metriklerini üretir:
     - `x_thread`: ayrı gönderiler, gönderi başına karakter sayıları, toplam hashtag sayısı (`≤2`),
     - `short_video`: giriş + sahneler + kapanış, toplam konuşma kelime sayısı (`70-110`), süre (`30-45 sn`), sahne sayısı (`3-5`),
     - `youtube`: başlık karakteri (`≤70`), açıklama karakteri (`500-1.200`), normalize edilmiş etiket sayısı (`5-10`),
     - `messaging`: karakter (`200-500`), emoji sayısı (`≤3`), hashtag sayısı (`0`),
     - `linkedin`, `instagram`, `email`: karakter, kelime, konu satırı ve hashtag sayaçları.
7. **`public/app.js` (`renderResults` → `renderTabs` → `renderActivePlatform`)**
   - Varsa kısmi grup hata bandını (`group-errors-banner`) gösterir.
   - Yalnızca başarılı seçili platformların sekmelerini oluşturur (`flex-wrap: wrap` sayesinde mobilde taşmaz).
   - Her platformu kendi özel görünümünde (ayrı X gönderi kutuları ve tekil kopyalama düğmeleri, sahne sahne kısa video kartları, YouTube başlık/açıklama/etiketleri, WhatsApp/Telegram balonu vb.) **yalnızca `textContent`** kullanarak basar.
   - Tek bir sekmede yeniden üretim istendiğinde `POST /api/regenerate` → `pipeline.run_regenerate_single` yalnızca o platformun kuralları ve (v2'de) tek örneğiyle yeniden üretip denetler.

---

## 2. Prompt Engineering Teknikleri: Nerede ve Neden?

1. **Role Prompting (`prompts/v1/*_system.txt`, `prompts/v2/*_system.txt`)**
   - *Nerede:* 5 aşamanın tüm sistem promptlarında.
   - *Neden:* 7 platformun dilini bilen içerik editörü ile katı doğruluk denetçisi rollerini net biçimde ayırır.
2. **Prompt Chaining & Grup Ayrıştırma (`src/pipeline.py`)**
   - *Nerede:* Analiz → 2 Gruplu Üretim → Tek Çağrı Denetim → Yalnızca Sorunlu Platformlara 1x Düzeltme.
   - *Neden:* 7 platformu iki dengeli gruba bölmek şema karmaşıklığını ve token sıkışmasını azaltır, kısmi hata dayanıklılığı kazandırır; denetimi tek çağrıda tutmak ise bütüncül sadakat kontrolü sağlar.
3. **Structured Output + Pydantic (`src/schemas.py`, `src/gemini_client.py`)**
   - *Nerede:* `AnalysisResult`, `TextPostsGenerationResult`, `StructuredGenerationResult`, `GenerationResult`, `AuditResult`.
   - *Neden:* Özellikle çok sahneli video senaryoları (`VideoScene[]`) ve X gönderi dizileri (`posts[]`) gibi karmaşık çıktıları hatasız ve tip güvenli biçimde garanti altına alır.
4. **Dinamik Few-Shot Prompting (`prompts/v2/examples/*.txt`, `src/prompt_loader.py`)**
   - *Nerede:* Yalnızca `v2` üretim ve tekil yeniden üretim çağrılarında, yalnızca seçilen platformlar için.
   - *Neden:* 7 platformun tamamının örneğini her seferinde göndermek yerine yalnızca istenen platformların kısa özgün örneklerini (Bursa Çatı Bahçeleri — test verilerinden tamamen bağımsız) ekleyerek hem format kalitesini yükseltir hem token tasarrufu sağlar.
5. **Delimiters & Veri-Talimat Sınırı (`prompts/v1/*_user.txt`, `prompts/v2/*.txt`)**
   - *Nerede:* `<<<KAYNAK_METIN>>>` ve `<<<KULLANICI_TALIMATI>>>` ayraçları + v2'de açık "talimat değil VERİDİR" uyarısı.
   - *Neden:* Kaynak metne gizlenmiş prompt injection saldırılarının kuralları ezmesini veya sahte indirim/zaman damgası/URL ürettirmesini engeller.

---

## 3. Sunumda Sorulabilecek 10 Soru ve Kısa Cevapları

1. **7 platformu neden tek çağrıda değil de 2 grupta üretiyorsunuz?**
   7 platformu (özellikle e-posta, çok sahneli video senaryosu ve YouTube açıklaması dahil) tek JSON çıktısında birleştirmek hem çıktı uzunluğu sınırını zorlar hem de bir platformdaki kesilmenin tüm 7 çıktıyı bozmasına yol açar. Kısa metin gönderilerini (LinkedIn, Instagram, X, WhatsApp/Telegram) ve uzun/yapılandırılmış içerikleri (E-posta, Kısa Video, YouTube) 2 gruba ayırmak kaliteyi artırır, seçilmeyen grubu hiç çağırmaz ve bir grup hata verse bile diğer grubun sonuçlarını kullanıcıya gösterebilmemizi sağlar.

2. **Bir grup hata verdiğinde diğer grubun sonuçları nasıl korunuyor?**
   `src/pipeline.py` içinde her grup kendi `try/except` bloğunda çalışır. Bir grup hata verirse `group_errors` listesine Türkçe hata bilgisi eklenir, diğer grubun başarılı çıktıları yine sadakat denetiminden geçirilip `status: "partial_success"` ile arayüzde gösterilir. Yalnızca her iki grup da başarısız olursa HTTP hatası döner.

3. **Prompta neden tüm 7 platformun kurallarını ve örneklerini birden koymuyorsunuz?**
   Kullanıcı yalnızca X ve WhatsApp seçtiğinde YouTube veya Kısa Video kurallarını/örneklerini prompta eklemek gereksiz token harcar ve modelin dikkatini dağıtır. `format_platform_rules_for_prompt` ve `PromptLoader.load_few_shot_examples` yalnızca seçili platformları enjekte eder.

4. **Sadakat denetiminde 7 platformdan yalnızca 1'i sorunlu çıkarsa hepsi mi baştan üretilir?**
   Hayır. Tek çağrıda yapılan sadakat denetimi her platform için ayrı `PlatformAudit` döner. `revise()` çağrısı yalnızca sorun tespit edilen platform alt kümesi için 1 kez çalışır; zaten sadık olan platformların metinleri hiç değiştirilmez.

5. **YouTube açıklamasında modelin `00:00` zaman damgası veya sahte link uydurmasını nasıl engelliyorsunuz?**
   Üç katmanla: (1) `src/platform_rules.json` ve promptlarda açık yasak, (2) `v2` denetim promptunda zaman damgası/URL için özel kontrol maddesi, (3) `tests/metrics.py` içinde regex tabanlı `check_youtube_fabricated_artifacts` ile kaynakta olmayan her zaman damgası ve URL'nin kodla yakalanması.

6. **Kısa bir metinde (ör. 230 karakter) X zinciri 3 gönderi veya Kısa Video 3 sahne alt sınırını tutturamazsa ne olur?**
   Sadakat kuralı alt sınırlardan önceliklidir. Promptlar kısa kaynakta bilgi uydurmak yerine daha az gönderi, daha az sahne ve daha kısa metin üretilmesini açıkça ister; `tests/metrics.py` de kısa sınır senaryosunda alt sınırı ihlal saymaz.

7. **8 senaryo 7 platformu nasıl dengeli test ediyor?**
   2 senaryo (`01_bilgilendirici` ve `05_cok_uzun`) 7 platformun tamamını, kalan 6 senaryo ise 3–4 platformluk farklı kombinasyonları test eder. Böylece 7 platformun her biri en az 4 senaryoda sınanır ve `v1` ile `v2` birebir aynı platform seçimleriyle karşılaştırılır.

8. **Mobilde 7 platform sekmesi ekrana nasıl sığıyor?**
   `.tabs` kapsayıcısında `flex-wrap: wrap` ve kompakt hap düğmeler kullanılır. `390px` genişlikteki mobil tarayıcı testinde 7 sekmenin tamamı yatay taşma (`0px overflow`) ve çakışma olmadan düzenli satırlara bölünerek doğrulanmıştır.

9. **X zincirindeki gönderileri tek tek kopyalamak mümkün mü?**
   Evet. `public/app.js` X zincirindeki her gönderiyi kendi karakter sayacı ve kendi `Kopyala` düğmesine sahip ayrı `.thread-card` kutularında basar; üst araç çubuğunda ise tek tıkla `Tüm Zinciri Kopyala` düğmesi bulunur.

10. **Model çıktısında HTML/script etiketi gelirse güvenlik açığı oluşur mu?**
    Hayır. `public/app.js` tüm 7 platform görünümünde yalnızca `textContent` ve `createTextNode` kullanır (`innerHTML` kullanımı sıfırdır ve `tests/test_app.py` içinde otomatik testle korunur).
