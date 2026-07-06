# İstanbul 15 Dakikalık Şehir Analizi

Bu proje, İstanbul'un 39 ilçesindeki 962 mahallenin temel ihtiyaçlara (gıda, sağlık,
eğitim, toplu taşıma, yeşil alan, günlük hizmet, sosyal/kültürel) **gerçek yürüme mesafesi**
üzerinden erişilebilirliğini ölçer ve puanlar.

## Veri Kaynakları
- **Mahalle/ilçe sınırları:** OpenStreetMap (Overpass API), `admin_level=8` ve `admin_level=6`
- **POI verisi:** OpenStreetMap — market, eczane, okul, park, banka/PTT/ATM, hastane/doktor,
  kütüphane/kafe, otobüs durağı (~41.000 nokta)
- **Toplu taşıma:** Metro, Marmaray, Metrobüs hat ve durak verisi (OSM route ilişkileri)
- **Nüfus:** TÜİK ADNKS 2014 mahalle nüfus verisi (yaklaşık değer, güncel değil — ~%87 mahalle eşleşmesi)

## Yöntem

**8 kategori, ağırlıklı puanlama:**

| Kategori | Ağırlık | Süre Cap'i |
|---|---|---|
| Gıda | 0.18 | 20 dk |
| Sağlık | 0.18 | 20 dk |
| Eğitim | 0.13 | 20 dk |
| Metro/Raylı/Marmaray/Metrobüs | 0.15 | 15 dk |
| Otobüs durağı | 0.06 | 25 dk |
| Yeşil alan | 0.13 | 25 dk |
| Günlük hizmet (Banka/PTT/ATM) | 0.05 | 25 dk |
| Sosyal/kültürel | 0.12 | 25 dk |

**Puanlama formülü:**
```
kategori_puanı = max(0, 100 × (1 - süre_dk / cap))
mahalle_puanı = Σ(ağırlık × puan) / Σ(ağırlık)
```

**Hesaplama:** Her mahalle için alan bazlı grid örnekleme noktaları (0.3 km²'ye 1 nokta,
min 1 - max 6) üretildi. Her noktadan, gerçek yol/yürüme ağı üzerinden (QGIS Network
Analysis kütüphanesi, Dijkstra algoritması) her kategorideki en yakın POI'ye yürüme
süresi hesaplandı (5 km/saat yürüme hızı varsayımı). OSRM/Docker gerektirmeden,
tamamen QGIS'in kendi ağ analizi motoruyla yapıldı.

## Önemli Bulgular

1. **Mahalle sayısı vs nüfus çelişkisi:** Mahalle sayısına göre İstanbul'un %34'ü
   "30+ Dakikalık" (düşük erişilebilirlik) görünüyor, ama nüfusa göre bakıldığında bu oran
   sadece **%14.5**. Kırmızı görünen bölgeler coğrafi olarak devasa ama seyrek nüfuslu
   kırsal/banliyö alanlar (Şile, Çatalca, Arnavutköy'ün kırsal kesimleri gibi).

2. **Metro/raylı sistem şehir genelinde en zayıf kategori:** Mahallelerin %57.4'ü
   metroya 15 dakikadan uzak.

3. **Kıyı/iç kesim farkı:** Kıyı mahallelerinde ortalama erişilebilirlik puanı 64.2,
   iç kesimde 30.7 — neredeyse iki kat fark.

4. **İlçe içi kutuplaşma:** Eyüpsultan, aynı ilçe içinde hem çok iyi hem çok kötü
   hizmetli mahalleler barındırarak en kutuplaşmış ilçe çıktı.

## Teknik Notlar / Mühendislik Hikayesi

- Tüm boru hattı (yol ağı çekme → graf kurma → Dijkstra → puanlama) PyQGIS ile,
  OSRM veya Docker'a ihtiyaç duymadan sıfırdan yazıldı.
- Büyük ilçelerde (500.000+ vertex'lik graflar) QGIS'in tek iş parçacıklı yapısı
  nedeniyle zaman zaman arayüz "donması" yaşandı — bu durumlarda hesaplama QGIS'in
  kendi Python konsolundan manuel çalıştırıldı (arka planda kesintisiz devam etti,
  hiçbir veri kaybı yaşanmadı, her ilçe sonucu anında diske yazıldığı için).
- Web haritası `qgis2web` ile üretildi, ardından popup/filtre/katman/lejant/mobil
  uyum için `index.html` doğrudan düzenlendi.
- ATM ve hastane/doktor verisi ilk turda eksikti (sadece banka/eczane/klinik
  sorgulanmıştı); fark edilince tüm 39 ilçe güncellenmiş POI setiyle yeniden hesaplandı.

## Katmanlar (Web Haritası)
- Mahalle choropleth (erişilebilirlik puanı)
- İlçe sınırları ve isimleri
- Metro/Marmaray hat ve durakları, Metrobüs durakları, Otobüs durakları (kümeli)
- Uydu görüntüsü alt harita (Esri World Imagery)
- Filtreleme: İlçe, puan grubu, metro durumu
- "Nasıl Hesaplandı?" paneli: metodoloji özeti + sıralama listeleri

## Sınırlamalar
- Nüfus verisi 2014 yılına ait (TÜİK'in daha güncel mahalle bazlı açık veri
  seti bulunamadı) — hızlı büyüyen ilçelerde (Esenyurt, Başakşehir vb.) gerçek
  nüfus muhtemelen daha yüksektir.
- POI verisi OpenStreetMap'e dayanıyor; gönüllü tabanlı bir kaynak olduğu için
  bazı kırsal bölgelerde kapsama eksik olabilir.
- Yürüme süresi hesaplamaları düz yürüme hızı (5 km/saat) varsayımına dayanıyor;
  eğim, kaldırım kalitesi gibi faktörler dahil edilmedi.
