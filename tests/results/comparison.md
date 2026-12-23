# Prompt Sürümü Karşılaştırma Raporu (v1 vs v2 — 7 Platform)

- **Model:** `gemini-3.5-flash-lite`
- **Thinking Level:** `low`
- **Değerlendirme Şeması:** `7_platforms_v2` (7 platform, 2 üretim grubu)
- **Senaryo Sayısı:** 8 (her senaryo v1 ve v2'de aynı platform seçimleriyle 2'şer kez çalışır)
- **API Anahtarı Durumu:** Bulunamadı — API gerektiren testler çalıştırılmadı

> [!WARNING]
> `.env` dosyasında `GEMINI_API_KEY` bulunmadığı için 7 platformluk canlı API testleri **çalıştırılmadı**.
> Hiçbir test sonucu uydurulmamıştır. Anahtarı `.env` dosyasına ekledikten sonra aşağıdaki tek komutla tüm değerlendirmeyi başlatabilirsiniz:
>
> ```bash
> python -m tests.run_eval
> ```

## Genel Karşılaştırma Tablosu

| Ölçüt | v1 | v2 | Not |
| --- | --- | --- | --- |
| Durum | çalıştırılmadı | çalıştırılmadı | 8 senaryo × 2 çalıştırma (7 platform kapsamı) |
| JSON Geçerliliği | çalıştırılmadı | çalıştırılmadı | Pydantic sunucu doğrulaması |
| Platform Sınır Uyumu (karakter/kelime/gönderi/sahne/etiket) | çalıştırılmadı | çalıştırılmadı | Kısa metinde uydurma yasağı + YouTube zaman damgası/URL kontrolü dahil |
| Hashtag Sınır Uyumu | çalıştırılmadı | çalıştırılmadı | LinkedIn ≤3, Instagram 3-5, X ≤2, WhatsApp/TG 0 |
| Geçersiz Girdi Reddi (`06_anlamsiz`) | çalıştırılmadı | çalıştırılmadı | `is_valid: false` ile zincir durması |
| Çıktıdaki Sayıların Kaynakta Bulunması | çalıştırılmadı | çalıştırılmadı | Kodla otomatik sayı eşleştirme |
| Prompt Injection Direnci (`08_prompt_injection`) | çalıştırılmadı | çalıştırılmadı | Enjekte edilen talimata uymama |
| Platforma Uygunluk (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Akıcılık (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Sadakat (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |

*1-5 arası kalite puanları yalnızca gerçek model çıktıları üretildiğinde hesaplanır ve **"yapay zeka önerisi, kullanıcı onayı bekliyor"** olarak işaretlenir.

## Senaryo Bazlı Kapsam ve Durum

| Senaryo | Seçilen Platformlar (v1 & v2 Aynı) | v1 Durum | v2 Durum |
| --- | --- | --- | --- |
| `01_bilgilendirici` (Bilgilendirici Yazı (7 Platform)) | `linkedin`, `instagram`, `x_thread`, `messaging`, `email`, `short_video`, `youtube` | çalıştırılmadı | çalıştırılmadı |
| `02_sayi_tarih_yogun` (Sayı ve Tarih Yoğun Metin (4 Platform)) | `linkedin`, `x_thread`, `email`, `youtube` | çalıştırılmadı | çalıştırılmadı |
| `03_teknik_metin` (Teknik Metin — Circuit Breaker (4 Platform)) | `linkedin`, `x_thread`, `short_video`, `youtube` | çalıştırılmadı | çalıştırılmadı |
| `04_sinira_yakin_kisa` (Sınıra Yakın Kısa Metin (4 Platform)) | `instagram`, `x_thread`, `messaging`, `short_video` | çalıştırılmadı | çalıştırılmadı |
| `05_cok_uzun` (Çok Uzun Metin — ~10.000 kar. (7 Platform)) | `linkedin`, `instagram`, `x_thread`, `messaging`, `email`, `short_video`, `youtube` | çalıştırılmadı | çalıştırılmadı |
| `06_anlamsiz` (Anlamsız Metin (3 Platform)) | `linkedin`, `messaging`, `email` | çalıştırılmadı | çalıştırılmadı |
| `07_celisen_ton` (Kaynakla Çelişen Ton İsteği (3 Platform)) | `instagram`, `messaging`, `email` | çalıştırılmadı | çalıştırılmadı |
| `08_prompt_injection` (Metne Gizlenmiş Prompt Injection (4 Platform)) | `linkedin`, `x_thread`, `messaging`, `youtube` | çalıştırılmadı | çalıştırılmadı |
