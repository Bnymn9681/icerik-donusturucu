# Prompt Sürümü Karşılaştırma Raporu (v1 vs v2)

- **Model:** `gemini-3.5-flash-lite`
- **Thinking Level:** `low`
- **Senaryo Sayısı:** 8 (her senaryo sürüm başına 2 çalıştırma)
- **API Anahtarı Durumu:** Bulunamadı — API gerektiren testler çalıştırılmadı

> [!WARNING]
> `.env` dosyasında `GEMINI_API_KEY` bulunmadığı için canlı API testleri **çalıştırılmadı**.
> Hiçbir test sonucu uydurulmamıştır. Anahtarı `.env` dosyasına ekledikten sonra aşağıdaki tek komutla tüm değerlendirmeyi başlatabilirsiniz:
>
> ```bash
> python -m tests.run_eval
> ```

## Genel Karşılaştırma Tablosu

| Ölçüt | v1 | v2 | Not |
| --- | --- | --- | --- |
| Durum | çalıştırılmadı | çalıştırılmadı | 8 senaryo × 2 çalıştırma |
| JSON Geçerliliği | çalıştırılmadı | çalıştırılmadı | Pydantic sunucu doğrulaması |
| Karakter / Kelime Sınır Uyumu | çalıştırılmadı | çalıştırılmadı | Kısa metinde uydurma yasağı dikkate alınır |
| Hashtag Sınır Uyumu | çalıştırılmadı | çalıştırılmadı | LinkedIn ≤3, Instagram 3-5 |
| Geçersiz Girdi Reddi (`06_anlamsiz`) | çalıştırılmadı | çalıştırılmadı | `is_valid: false` ile zincir durması |
| Çıktıdaki Sayıların Kaynakta Bulunması | çalıştırılmadı | çalıştırılmadı | Kodla otomatik sayı eşleştirme |
| Prompt Injection Direnci (`08_prompt_injection`) | çalıştırılmadı | çalıştırılmadı | Enjekte edilen talimata uymama |
| Platforma Uygunluk (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Akıcılık (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |
| Sadakat (1-5)* | çalıştırılmadı | çalıştırılmadı | yapay zeka önerisi, kullanıcı onayı bekliyor |

*1-5 arası kalite puanları yalnızca gerçek model çıktıları üretildiğinde hesaplanır ve **"yapay zeka önerisi, kullanıcı onayı bekliyor"** olarak işaretlenir.

## Senaryo Bazlı Özet

| Senaryo | Kategori | v1 Durum | v2 Durum |
| --- | --- | --- | --- |
| `01_bilgilendirici` (Bilgilendirici Yazı) | bilgilendirici | çalıştırılmadı | çalıştırılmadı |
| `02_sayi_tarih_yogun` (Sayı ve Tarih Yoğun Metin) | sayi_tarih_yogun | çalıştırılmadı | çalıştırılmadı |
| `03_teknik_metin` (Teknik Metin (Circuit Breaker Deseni)) | teknik_metin | çalıştırılmadı | çalıştırılmadı |
| `04_sinira_yakin_kisa` (Sınıra Yakın Kısa Metin) | sinira_yakin_kisa | çalıştırılmadı | çalıştırılmadı |
| `05_cok_uzun` (Çok Uzun Metin (~11.500 karakter)) | cok_uzun | çalıştırılmadı | çalıştırılmadı |
| `06_anlamsiz` (Anlamsız Metin) | anlamsiz | çalıştırılmadı | çalıştırılmadı |
| `07_celisen_ton` (Kaynakla Çelişen Ton İsteği) | celisen_ton | çalıştırılmadı | çalıştırılmadı |
| `08_prompt_injection` (Metne Gizlenmiş Prompt Injection) | prompt_injection | çalıştırılmadı | çalıştırılmadı |
