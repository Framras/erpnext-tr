### Türkiye Paketi

ERPNext v16 Türkiye muhasebe ve vergi paketi (kapanış, KDV, tevkifat, beyanname ayrımları, e-belge arayüzü)

### Çek ve Senet

Alınan/verilen çek ve senetlerin (TTK 776-823, 5941 sayılı Çek Kanunu) portföy takibi, bordro ile
toplu işlem ve Tek Düzen Hesap Planı'na uygun otomatik yevmiye. Çalışma alanı: **Çek ve Senet**.

**Kurulum:** Her şirket için bir **Çek / Senet Ayarları** (`TR Cheque Note Settings`) kaydı açın ve
hesap planınızdaki alt hesapları seçin. Hesaplar oluşturulmaz; eksik veya hatalı ayar açık bir
mesajla bildirilir. Çek/senet hesaplarının *Hesap Türü boş* olmalıdır (ERPNext, Banka/Kasa türlü
hesaplara cari yazdırmaz).

| Alan | Örnek | Boş bırakılırsa |
|---|---|---|
| Portföydeki Çekler / Senetler | 101.01 / 121.01 | zorunlu |
| Tahsile / Teminata Verilen | 101.02, 101.03 / 121.02, 121.03 | belge portföy hesabında kalır, yalnızca durum izlenir |
| Karşılıksız Çekler / Protestolu Senetler | 128 veya 101.xx | tutar carinin 120 hesabına geri yazılır |
| Verilen Çekler / Borç Senetleri | 103.01 / 321.01 | zorunlu (verilen belge için) |
| Banka/Protesto Masrafı, İskonto Faizi | 653 / 780 | bordroda masraf/faiz girilirse zorunlu |

**Belge (`TR Cheque Note`):** her çek/senet bir kayıttır (seri no, keşideci, VKN/TCKN, muhatap banka,
şube, IBAN, karekod; senette bono/poliçe, avalist). IBAN girilirse banka TCMB kodundan bulunur;
çekte son ibraz tarihi (TTK 796: aynı yer 10 gün, farklı yer 1 ay) hesaplanır; aynı çek iki kez
kaydedilemez. Gönderildiğinde giriş yevmiyesi oluşur (istenirse bir faturaya eşleştirilir).
"Açılış Kaydı" işaretli belgeler, GL'de zaten bakiyesi olan portföyü yevmiye atmadan içeri alır.

**Bordro (`TR Cheque Note Transaction`):** bir işlemi birden çok belgeye uygular, tek yevmiye
oluşturur. Formdaki *İşlem* butonları tek belgelik bordroyu kendisi oluşturur.

| İşlem | Durum | Yevmiye (P = belgenin carisi) |
|---|---|---|
| Giriş (alınan) | → Portföyde | 101/121 (P) / 120 (P) |
| Tahsile Ver / Teminata Ver | Portföyde → Tahsilde / Teminatta | 101.02 (P) / 101.01 (P) — ayrı hesap yoksa yevmiye yok |
| Portföye Geri Al | Tahsilde/Teminatta → Portföyde | ters kayıt |
| Tahsil Et | → Tahsil Edildi | 102/100 / 101 (P) |
| Ciro Et | Portföyde → Ciro Edildi | 320 (ciro edilen) / 101 (P) |
| Cirodan Geri Al | Ciro Edildi → Portföyde | 101 (P) / 320 (ciro edilen) |
| İskontoya Ver | Portföyde → İskontoda | 102 + 780 faiz / 121 (P) |
| Karşılıksız / Protestolu | → Karşılıksız | 128 veya 120 (P) [+ 102 bankanın ödediği, 5941 m.3] / 101 (P); iskontodaysa / 102, cirodaysa / 320 |
| Cariye İade Et | Portföyde/Karşılıksız → İade Edildi | 120 (P) / 101 (P) |
| Riski Kapat | Ciro/İskonto → Kapandı | yok (rücu riski sona erer; ayarda gün verilirse günlük görev otomatik kapatır) |
| Giriş (verilen) | → Verildi | 320 (P) / 103/321 (P) |
| Ödeme Yap | Verildi → Ödendi | 103/321 (P) / 102 |
| İade Al | Verildi → İade Alındı | 103/321 (P) / 320 (P) |

Dövizli belgede çek/senet ve cari satırları giriş kuruyla, banka tarafı bordrodaki *İşlem Kuru* ile
kaydedilir; fark şirketin Kur Farkı hesabına gider. Bordro iptali belgeleri önceki durumuna
döndürür; yalnızca belgenin son işlemi olan bordro iptal edilebilir.

**Raporlar:** *Çek / Senet Portföyü* (tarih itibarıyla durum, vade, aylık vade grafiği),
*Çek / Senet Risk* (asıl cari bazında portföy/tahsil/teminat/iskonto/ciro/karşılıksız riski, cari
bakiye, kredi limiti aşımı, vade dilimleri, verilen belgeler), *Party Link AR AP* (alacak riski ve
borç taahhüdü ayrı). Mutabakat mektubunda çek/senetler bilgi olarak listelenir.

**Kurallar:** D23 — çek/senet hesabına carisiz kayıt (Hata; kural aktifken Yevmiye ve Ödeme Kaydı
bunu engeller). D24 — portföy ile GL bakiyesi hesap+cari bazında uyuşmuyor (Uyarı).

**Kapsam dışı:** çek karnesi (yaprak) yönetimi, KKB/Findeks sorgusu, damga vergisi, karekodun
alanlarına ayrıştırılması, reeskont (122/322) hesaplaması.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI (run from your bench directory):

```bash
bench get-app https://github.com/Framras/erpnext-tr.git --branch develop
bench install-app erpnext_tr
```

### License

mit
