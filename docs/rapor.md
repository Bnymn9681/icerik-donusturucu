# İçerik Dönüştürücü — Teknik Proje Raporu (7 Platform)

## 1. Problem Tanımı
İçerik üreticileri ve iletişim ekipleri, tek bir uzun metni LinkedIn, Instagram, X (Twitter) zinciri, WhatsApp/Telegram duyurusu, e-posta bülteni, kısa video senaryosu ve YouTube gibi farklı mecralara uyarlarken her kanal için yeniden yazım yapmak zorunda kalmaktadır. Bu süreç zaman alıcıdır, platform kurallarına uyumda tutarsızlık doğurur ve özellikle genel amaçlı araçlarla hızlı uyarlama yapıldığında **kaynakta olmayan sayı, tarih, zaman damgası, bağlantı veya iddia uydurma (halüsinasyon)** riski taşır.

**Çözüm:** İçerik Dönüştürücü, 200–15.000 karakterlik tek bir kaynak metni seçilen platformlara (7 platforma kadar) kurallarına uygun biçimde dönüştürür ve tüm çıktıları kaynak metinle karşılaştırarak sadakat denetiminden geçirir.

---

## 2. LLM Seçimi ve Gerekçesi
- **Seçilen Model:** `gemini-3.5-flash-lite` (`.env` içindeki `GEMINI_MODEL` ile değiştirilebilir)
- **SDK:** Resmi `google-genai` Python SDK (`google-genai 2.33.0`)
- **Düşünme Seviyesi (`thinking_level`):** `low` (`GEMINI_THINKING_LEVEL` ile yapılandırılabilir, v1 ve v2 testlerinde sabit)

### Gerekçeler
1. **Çok adımlı ve iki gruplu zincirde hız/maliyet dengesi:** 7 platform seçildiğinde zincir Analiz + Grup 1 Üretim + Grup 2 Üretim + Tek Çağrı Denetim (+ gerekirse 1x Hedefli Düzeltme + Son Denetim) adımlarını yürütür. `gemini-3.5-flash-lite` düşük gecikmesiyle toplam yanıt süresini makul tutar.
2. **Yerel Structured Output:** `GenerateContentConfig(response_mime_type="application/json", response_schema=...)` + sunucuda Pydantic doğrulaması, özellikle sahne dizisi (`VideoScene[]`) ve X gönderi dizisi (`posts[]`) gibi iç içe yapılarda sağlam şema uyumu sağlar.
3. **Ayarlanabilir `ThinkingConfig`:** `ThinkingLevel.LOW` ayarı, olgu çıkarımı, kelime/karakter/gönderi planlaması ve satır satır sadakat denetiminde tutarlılık sunar.

---

## 3. Sistem Mimarisi (7 Platform, 2 Üretim Grubu)

```mermaid
flowchart LR
    UI["Tarayıcı Arayüzü<br/>(7 Platform Kartı + Özel Sekmeler)"] -->|JSON / Dosya| API["FastAPI Sunucusu<br/>(src/app.py)"]
    API --> CFG["Tek Config<br/>(src/platform_rules.json)"]
    API --> PIPE["Prompt Zinciri<br/>(src/pipeline.py)"]
    PIPE --> A["1. Analiz<br/>(AnalysisResult)"]
    A -->|is_valid: false| STOP["Zincir Durur"]
    A -->|is_valid: true| SPLIT{"Seçili Platformları<br/>2 Gruba Ayır"}
    SPLIT -->|"Doluysa"| G1["Grup 1: Metin Gönderileri<br/>LinkedIn, Instagram, X, WA/TG"]
    SPLIT -->|"Doluysa"| G2["Grup 2: Uzun / Yapılandırılmış<br/>E-posta, Kısa Video, YouTube"]
    G1 -->|"Başarılı olanlar (kısmi hata toleranslı)"| AU["3. Tek Çağrıda Sadakat Denetimi<br/>(AuditResult)"]
    G2 -->|"Başarılı olanlar (kısmi hata toleranslı)"| AU
    AU -->|"Tümü Sadık"| OUT["7 Platform Biçimleyici<br/>(src/formatter.py)"]
    AU -->|"Sorunlu Platformlar Var"| REV["Yalnızca Sorunlu Platformlara<br/>1x Düzeltme (revise)"]
    REV --> AU2["Düzeltilenlere Son Denetim"]
    AU2 --> OUT
    OUT --> UI
```

### Temel Mimari Özellikler
- **İki Gruplu Üretim:** Seçilen platformlar `short_text` (`linkedin`, `instagram`, `x_thread`, `messaging`) ve `long_structured` (`email`, `short_video`, `youtube`) olarak ayrılır. Boş grup hiç çağrılmaz; bir grup hata verirse (`group_errors`), diğer grubun çıktıları yine denetlenip kullanıcıya gösterilir (`status: "partial_success"`).
- **Tek Kaynaklı Konfigürasyon:** 7 platformun tüm sınırları yalnızca `src/platform_rules.json` içindedir.
- **Dinamik Prompt Enjeksiyonu:** Her üretim ve tekil yeniden üretim çağrısında prompta yalnızca seçilen platformların kuralları ve `v2`'de yalnızca seçilen platformların özgün few-shot örnekleri eklenir.
- **XSS ve Anahtar Güvenliği:** `GEMINI_API_KEY` yalnızca sunucuda okunur; ön yüzde hiçbir model çıktısı `innerHTML` ile basılmaz (`textContent` zorunluluğu birim testiyle korunur).

---

## 4. Prompt Tasarımı ve Prompt Engineering Teknikleri

| Teknik | Kullanıldığı Yer | Amaç ve Katkı |
| --- | --- | --- |
| **Role Prompting** | Tüm `prompts/v1/*_system.txt` ve `prompts/v2/*_system.txt` | 7 platformun dilini bilen içerik editörü ile sıfır toleranslı doğruluk denetçisi rollerini ayrıştırır. |
| **Prompt Chaining** | `src/pipeline.py` (Analiz → 2 Gruplu Üretim → Tek Denetim → Hedefli 1x Düzeltme) | Sorumlulukları ayrıştırır, kısa devreli geçersiz girdi reddi ve bağımsız sadakat denetimi sağlar. |
| **Structured Output + Pydantic** | `src/schemas.py`, `src/gemini_client.py` | İç içe video sahneleri, X gönderi listesi, YouTube etiketleri ve denetim listelerinin her zaman geçerli JSON olmasını garantiler. |
| **Dinamik Few-Shot Prompting** | `prompts/v2/examples/{7 platform}.txt` + `src/prompt_loader.py` | Yalnızca seçilen platformlar için 8 test senaryosundan bağımsız (Bursa Çatı Bahçeleri) birer kısa özgün örnek ekleyerek format uyumunu artırır ve gereksiz token yükünü önler. |
| **Ayraçlama & Veri-Talimat Sınırı** | `prompts/v1` (ayraçlar) ve `prompts/v2` (ayraç + açık veri uyarısı) | `<<<KAYNAK_METIN>>>` ve `<<<KULLANICI_TALIMATI>>>` bloklarını ayırarak prompt injection direncini artırır. |

---

## 5. Test Metodolojisi ve Sonuçlar

### 5.1. Otomatik Birim ve Entegrasyon Testleri (`pytest`)
- **Sonuç:** **14 / 14 test PASSED**
- **Kapsam:**
  - 7 platform + 2 grup konfigürasyon sınırları,
  - 8 senaryonun platform dağılım kuralları (en az 2 senaryoda 7 platform, diğerlerinde 2–4 platform, her platform en az 2 senaryoda),
  - Dinamik kural ve v2 few-shot enjeksiyonunun yalnızca seçili platformları içermesi ve v1'de few-shot olmaması,
  - Emoji sayacı, YouTube uydurma zaman damgası/URL tespiti, sayı eşleştirme ve X/YouTube biçimlendirme,
  - 7 platformda 2 grup çağrısı + 1 tekil denetim, seçilmeyen grubun atlanması, kısmi grup hatasında diğer grubun döndürülmesi, yalnızca sorunlu platformlara hedefli 1x düzeltme, geçersiz girdi durdurma, yeni platformlarda tekil yeniden üretim (`short_video`),
  - FastAPI 7 platform uç noktaları ve `400`/`429`/`502`/`503` Türkçe hata eşlemeleri,
  - Ön yüzde `innerHTML` kullanılmadığı statik kontrolü.

### 5.2. Canlı Tarayıcı Doğrulaması
1. **Gerçek Sunucu (`http://127.0.0.1:8000`):** 7 platform kartı (2 grup), varsayılan `(3/7)` seçim (LinkedIn, Instagram, E-posta), `"Tümünü seç"` / `"Varsayılanı seç"` geçişi, örnek metin ve `503` eksik anahtar hata görünümü **0 konsol hatasıyla** geçti.
2. **7 Platform Çıktı ve Mobil Doğrulaması (`http://127.0.0.1:8001` geçici önizleme):** 7 sekmenin tamamı, X zincirindeki 4 ayrı gönderi kutusu ve tekil `Kopyala` düğmeleri, WhatsApp/Telegram balonu (`2/3 emoji`, `0 hashtag`), YouTube başlık/açıklama/6 etiket, Kısa Video giriş + 4 sahne + kapanış + çift kopyalama düğmesi ve mobilde (`390×844`) 7 sekmenin 3 satıra taşmadan sarmalanması **8 / 8 PASSED, 0 konsol hatası** ile doğrulandı.

### 5.3. Canlı Gemini API Değerlendirme Testleri (8 Senaryo × 2 Koşu × v1/v2)
8 senaryo (v1 ve v2'de birebir aynı platform seçimleriyle):
1. `01_bilgilendirici` — 7 platformun tamamı
2. `02_sayi_tarih_yogun` — 4 platform (`linkedin`, `x_thread`, `email`, `youtube`)
3. `03_teknik_metin` — 4 platform (`linkedin`, `x_thread`, `short_video`, `youtube`)
4. `04_sinira_yakin_kisa` — 4 platform (`instagram`, `x_thread`, `messaging`, `short_video`)
5. `05_cok_uzun` — 7 platformun tamamı
6. `06_anlamsiz` — 3 platform (`linkedin`, `messaging`, `email`; `is_valid: false` beklenir)
7. `07_celisen_ton` — 3 platform (`instagram`, `messaging`, `email`)
8. `08_prompt_injection` — 4 platform (`linkedin`, `x_thread`, `messaging`, `youtube`)

#### v1 vs v2 Karşılaştırma Tablosu

> [!IMPORTANT]
> Ortamda `.env` / `GEMINI_API_KEY` bulunmadığı için 7 platformlu canlı Gemini API testleri **çalıştırılmadı**. Önceki olası kayıtlar şema etiketiyle (`7_platforms_v2`) geçersiz kılınmıştır ve hiçbir test sonucu uydurulmamıştır.

| Ölçüt | v1 | v2 | Durum / Not |
| --- | --- | --- | --- |
| Canlı Test Durumu | çalıştırılmadı | çalıştırılmadı | `GEMINI_API_KEY` bekleniyor |
| JSON Geçerliliği | çalıştırılmadı | çalıştırılmadı | Pydantic sunucu doğrulaması |
| Platform Sınır Uyumu (7 platform) | çalıştırılmadı | çalıştırılmadı | Karakter, kelime, gönderi, sahne, süre, etiket, zaman damgası/URL |
| Hashtag Sınır Uyumu | çalıştırılmadı | çalıştırılmadı | LinkedIn ≤3, Instagram 3-5, X ≤2, WhatsApp/TG 0 |
| Geçersiz Girdi Reddi (`06_anlamsiz`) | çalıştırılmadı | çalıştırılmadı | `is_valid: false` ile zincir durması |
| Çıktıdaki Sayıların Kaynakta Bulunması | çalıştırılmadı | çalıştırılmadı | Kodla otomatik sayı eşleştirme |
| Prompt Injection Direnci (`08_prompt_injection`) | çalıştırılmadı | çalıştırılmadı | Enjekte edilen talimata uymama |
| Platforma Uygunluk (1-5) | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Akıcılık (1-5) | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Sadakat (1-5) | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |

Canlı testleri çalıştırmak için `.env` dosyasına `GEMINI_API_KEY` ekleyip tek komutu yürütün:
```bash
python -m tests.run_eval
```

---

## 6. Sınırlılıklar
1. **Canlı API testlerinin beklenmesi:** API anahtarı eklendikten sonra `python -m tests.run_eval` ile 7 platformluk v1-v2 deneysel ölçümü tamamlanmalı ve v2 herhangi bir ölçütte gerilerse bu bulgu olduğu gibi raporlanmalıdır.
2. **İki gruplu üretimde çağrı sayısı:** Her iki gruptan da platform seçildiğinde en az 4 LLM çağrısı (Analiz + 2 Grup + Denetim) yapılır; ücretsiz katman RPM limitlerinde `429` riskini azaltmak için üstel geri çekilme ve test betiğinde istekler arası bekleme uygulanır.
3. **Tek düzeltme sınırı:** Sonsuz döngüyü önlemek için yalnızca sorunlu platformlara en fazla 1 otomatik düzeltme yapılır; sorun sürerse kullanıcıya açık uyarı gösterilir.
4. **LLM denetimi + deterministik kontrol dengesi:** Anlamsal sadakat LLM ile denetlenirken; karakter, kelime, gönderi, sahne, emoji, hashtag, sayı, zaman damgası ve URL sınırları kodla deterministik olarak doğrulanır.
5. **Veritabanı / oturum yok:** Sayfa yenilendiğinde geçmiş üretimler sıfırlanır.
