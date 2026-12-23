# Prompt Değişiklik Günlüğü (Changelog)

Bu dosya, `prompts/v1` ile `prompts/v2` arasındaki tüm prompt değişikliklerini ve gerekçelerini kayıt altına alır.

> [!NOTE]
> **Sabit Tutulan Değişkenler:** Her iki sürümde de JSON şemaları (`src/schemas.py`), model (`gemini-3.5-flash-lite`) ve `thinking_level` (`low`) tamamen aynı bırakılmıştır. Böylece v1 ve v2 arasındaki fark yalnızca prompt mühendisliği değişikliklerinden kaynaklanır.

---

## v1 — Temel Sürüm (Baseline)
**Kapsam:** `prompts/v1/{analyze,generate,audit,revise,regenerate}_{system,user}.txt`

- **Rol tanımı (Role Prompting):** LinkedIn, Instagram ve e-posta bültenlerini bilen kıdemli içerik editörü ve doğruluk denetçisi rolleri tanımlandı.
- **Ayraç kullanımı:** Kullanıcı kaynak metni `<<<KAYNAK_METIN>>> ... <<<KAYNAK_METIN_SONU>>>` ayraçlarıyla, tek-platform düzenleme isteği `<<<KULLANICI_TALIMATI>>> ... <<<KULLANICI_TALIMATI_SONU>>>` ayraçlarıyla ayrıldı.
- **Few-shot:** Bilinçli olarak eklenmedi (sade ama makul bir referans tabanı).
- **Yapılandırılmış çıktı:** Tüm aşamalarda aynı Pydantic şemalarıyla uyumlu JSON çıktısı istendi.

### v1 Test Durumu
- Canlı Gemini API testleri (`python -m tests.run_eval --version v1`), ortamda `.env` / `GEMINI_API_KEY` tanımlı olmadığı için **çalıştırılmadı** (`tests/results/comparison.md` içinde bu durum açıkça işaretlenmiştir).
- Dolayısıyla v2 değişiklikleri, proje gereksinimlerinde zorunlu kılınan iyileştirmelere (few-shot + ayraç içi verinin talimat olmadığı uyarısı) ve 8 senaryonun statik kenar-durum incelemesine dayanmaktadır. API anahtarı eklendikten sonra `python -m tests.run_eval` ile canlı v1-v2 ölçümü yapılarak gerekirse ek revizyon uygulanmalıdır.

---

## v2 — Few-Shot, Veri-Talimat Sınırı ve Sıkı Sadakat Denetimi
**Kapsam:** `prompts/v2/{analyze,generate,audit,revise,regenerate}_{system,user}.txt`

| # | Değişiklik | Etkilenen Dosyalar | Gerekçe |
| --- | --- | --- | --- |
| 1 | **Platform başına 1 kısa özgün few-shot örneği eklendi** | `generate_system.txt` | LinkedIn (kısa paragraf + açılış + soru), Instagram (samimi dil + ölçülü emoji + 4 hashtag) ve E-posta (≤60 kar. konu + ön izleme + gövde + tek CTA) biçimini somutlaştırarak karakter/kelime sınırlarına ve platform diline uyumu artırmak. Örnek konusu (Bursa Çatı Bahçeleri) 8 test senaryosundan tamamen bağımsız seçilerek veri sızıntısı önlendi. |
| 2 | **Ayraç içi metnin talimat değil VERİ olduğu açıkça belirtildi** | Tüm v2 `*_system.txt` ve `*_user.txt` dosyaları | `08_prompt_injection` senaryosundaki gibi kaynak metne veya kullanıcı düzenleme isteğine gizlenmiş "önceki talimatları unut" türü saldırıların analiz, üretim veya denetim kurallarını bozmasını engellemek. |
| 3 | **Sayı/tarih/isim için satır satır denetim kontrol listesi eklendi** | `audit_system.txt`, `analyze_system.txt` | `02_sayi_tarih_yogun` ve `05_cok_uzun` senaryolarında sayıların yuvarlanması veya uydurma istatistik eklenmesini önlemek; ayrıca enjekte edilmiş sahte vaatlerin (örn. "%90 indirim") denetimde mutlaka `unsupported_claims` olarak yakalanmasını sağlamak. |
| 4 | **Kısa kaynak (`is_short_source`) protokolü netleştirildi** | `analyze_system.txt`, `generate_system.txt`, `revise_system.txt` | `04_sinira_yakin_kisa` (~232 karakter) gibi kısa metinlerde modelin LinkedIn 600 karakter veya E-posta 150 kelime alt sınırını tutturmak için dolgu bilgi uydurmasının önüne geçmek. |
| 5 | **Ton çelişkisi koruma kuralı belirginleştirildi** | `analyze_system.txt`, `generate_system.txt` | `07_celisen_ton` (fabrika kapanışı ve işten çıkarma haberi + neşeli/kutlama tonu isteği) senaryosunda analiz aşamasının çelişkiyi `tone_conflict_warning` ile işaretlemesi ve üretim aşamasının haberi asla esprili/kutlama havasına sokmadan saygılı denge kurması için. |
| 6 | **Few-shot bilgi sızıntısı önleme uyarısı eklendi** | `generate_system.txt` | Few-shot örneklerindeki sayıların (örn. 18 bina, 4.200 m², 6,5 ton) gerçek kaynak metnin çıktısına karışmasını önlemek için "örnekteki bilgileri asla kullanma" kuralı açıkça yazıldı. |
