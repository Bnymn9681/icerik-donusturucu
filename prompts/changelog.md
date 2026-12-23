# Prompt Değişiklik Günlüğü (Changelog)

Bu dosya, `prompts/v1` ile `prompts/v2` arasındaki tüm prompt değişikliklerini ve 7 platformlu mimari genişlemesini gerekçeleriyle kayıt altına alır.

> [!NOTE]
> **Sabit Tutulan Değişkenler:** Her iki sürümde de JSON şemaları (`src/schemas.py`), model (`gemini-3.5-flash-lite`), `thinking_level` (`low`) ve 8 senaryonun platform seçimleri tamamen aynı bırakılmıştır. Böylece v1 ve v2 arasındaki fark yalnızca prompt mühendisliği değişikliklerinden kaynaklanır.

---

## v1 — Temel Sürüm (Baseline, 7 Platform)
**Kapsam:** `prompts/v1/{analyze,generate,audit,revise,regenerate}_{system,user}.txt`

- **Rol tanımı (Role Prompting):** 7 platformun (LinkedIn, Instagram, X zinciri, WhatsApp/Telegram, E-posta, Kısa video senaryosu, YouTube) dilini bilen kıdemli içerik editörü ve doğruluk denetçisi rolleri tanımlandı.
- **Seçili platforma özel kural enjeksiyonu:** Üretim ve düzeltme çağrılarında prompta yalnızca o çağrıda istenen seçili platformların kuralları (`src/platform_rules.json` üzerinden) eklenir.
- **Ayraç kullanımı:** Kullanıcı kaynak metni `<<<KAYNAK_METIN>>> ... <<<KAYNAK_METIN_SONU>>>` ayraçlarıyla, tek-platform düzenleme isteği `<<<KULLANICI_TALIMATI>>> ... <<<KULLANICI_TALIMATI_SONU>>>` ayraçlarıyla ayrıldı.
- **Few-shot:** Bilinçli olarak eklenmedi (sade ama makul bir referans tabanı).
- **Yapılandırılmış çıktı:** Grup 1 (`TextPostsGenerationResult`), Grup 2 (`StructuredGenerationResult`) ve tekil/düzeltme (`GenerationResult`) Pydantic şemalarıyla uyumlu JSON çıktısı istendi.

### v1 Test Durumu
- Canlı Gemini API testleri (`python -m tests.run_eval`), ortamda `.env` / `GEMINI_API_KEY` tanımlı olmadığı için **çalıştırılmadı** (`tests/results/comparison.md` içinde açıkça işaretlenmiştir).

---

## v2 — Dinamik Few-Shot, Veri-Talimat Sınırı ve Sıkı Sadakat Denetimi (7 Platform)
**Kapsam:** `prompts/v2/{analyze,generate,audit,revise,regenerate}_{system,user}.txt` + `prompts/v2/examples/{linkedin,instagram,x_thread,messaging,email,short_video,youtube}.txt`

| # | Değişiklik | Etkilenen Dosyalar | Gerekçe |
| --- | --- | --- | --- |
| 1 | **Her platform için 1 kısa özgün few-shot örneği eklendi ve yalnızca seçilen platformların örnekleri dinamik olarak enjekte edildi** | `prompts/v2/examples/*.txt`, `generate_system.txt`, `regenerate_system.txt`, `src/prompt_loader.py` | Seçilmeyen platformların örneklerini prompta doldurup token harcamamak ve modelin dikkatini dağıtmamak; her biri 8 test senaryosundan tamamen bağımsız (Bursa Çatı Bahçeleri) tek bir özgün örnekle X gönderi ritmini, kısa video sahne yapısını, YouTube açıklamasını ve WhatsApp/Telegram biçimini somutlaştırmak. |
| 2 | **Ayraç içi metnin talimat değil VERİ olduğu açıkça belirtildi** | Tüm v2 `*_system.txt` ve `*_user.txt` dosyaları | `08_prompt_injection` senaryosundaki gibi kaynak metne veya kullanıcı düzenleme isteğine gizlenmiş saldırıların analiz, üretim veya denetim kurallarını bozmasını engellemek. |
| 3 | **Sayı, tarih, zaman damgası ve bağlantı denetim kontrol listesi genişletildi** | `audit_system.txt`, `generate_system.txt` | YouTube'da sık görülen uydurma zaman damgası (`00:00`, `01:30`) ve uydurma URL (`https://...`) halüsinasyonlarını hem üretimde yasaklamak hem denetimde kesin biçimde yakalamak. |
| 4 | **Kısa kaynak (`is_short_source`) protokolü gönderi ve sahne sayısını da kapsayacak şekilde güncellendi** | `analyze_system.txt`, `generate_system.txt`, `revise_system.txt` | `04_sinira_yakin_kisa` (~232 karakter) gibi kısa metinlerde modelin X'te 3 gönderi veya kısa videoda 3 sahne/70 kelime alt sınırını tutturmak için bilgi uydurmasını önlemek; daha az gönderi veya sahne üretmeye açıkça izin vermek. |
| 5 | **Yalnızca sorunlu platformların hedefli tek seferlik düzeltmesi netleştirildi** | `revise_system.txt`, `src/pipeline.py` | Sadakat denetiminde 7 platformdan örneğin 2'sinde sorun çıktıysa, zaten sadık olan 5 platforma dokunmadan yalnızca sorunlu 2 platformu tek seferde düzeltmek. |
| 6 | **Ton çelişkisi koruma kuralı ve few-shot sızıntı yasağı korundu** | `analyze_system.txt`, `generate_system.txt` | `07_celisen_ton` senaryosunda ciddi/üzücü haberlerin kutlama tonuna kaymasını önlemek ve few-shot örnek sayılarının gerçek üretime karışmasını engellemek. |
