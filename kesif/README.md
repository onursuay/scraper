# Keşif Motoru — firma bulma → Scanner tablosu → DijiMagic Email Marketing

Güncel: **24.11.2026.** Keşif artık **Google Places API (New)** ile yapılıyor (Owner kararı).
Apify katmanı (`apify_maps.py`, `maps_apify.py`, `tara_ankara.py`, `facebook_*`) kullanılmıyor;
dosyalar tarihçe olarak duruyor.

## Akış

| # | Betik | Ne yapar |
|---|---|---|
| 1 | `tara_places.py` | Places Text Search (ilçe × sektör kelimesi, sorgu başına en çok 3 sayfa) → firmanın **kendi sitesinden** kurumsal genel e-posta, telefon, firma adı ve sosyal hesaplar → `_places_adaylar.jsonl` |
| 2 | `firma_adi.py` | Firma adını sitenin schema.org / og:site_name / title / logo alt metninden seçer; bozuk kodlamayı onarır (`onar`, "Ä°nce" → "İnce"). Güvenilir ad yoksa `""` döner, kayıt `inceleme` olur ve gönderime alınmaz |
| 3 | `dogrula_adaylar.py` | Henüz aktarılmamış adayların adresini **MillionVerifier** ile doğrular: `ok` → gecerli, `invalid/disposable` → gecersiz, `catch_all` → belirsiz (yeniden sorulmaz), `unknown` → en çok 3 gün, günde bir yeniden. Kredi bakiyesi kadar sorar, bakiyeyi `_mv_kredi.json`'a yazar |
| 4 | `aktar_dijimagic.py` | Yeni adayları Iron Mountain tablosunun **Scanner** sekmesine (gid 987142293) yazar, DijiMagic Email Marketing kişilerine ekler ve ilk maili kuyruğa planlar. `--kuru` hiçbir yere yazmaz |

## Otomatik çalışma (14.12.2026'dan beri)

Hat sunucuda cron ile kendiliğinden çalışır; yerelde çalıştırılmaz (`_VPS_YONETIR` işareti, betikler yerelde reddeder).

- **Hafta içi 11:15 TR:** `gunluk.py` → tarama (20.12.2026'dan beri günde en çok 60 istek: Ankara 30, kalanı Konya, Eskişehir,
  Afyonkarahisar; bir taraf bitince hakkı ötekine geçer. Önceden 30 istek, yalnız Ankara) →
  MillionVerifier doğrulaması → yalnız `gecerli` adresler Scanner tablosuna ve DijiMagic kuyruğuna. Gönderimi DijiMagic yapar.
- **Instagram DM listesi (14.12):** Instagram hesabı bulunan her firma (e-postası olmayanlar dahil) aynı tablonun
  **"Instagram DM"** sekmesine yazılır (`instagram_listesi.py`, günlük koşunun son adımı). Mesajı Owner **elle** gönderir;
  "DM Gönderildi" ve "Not" sütunlarına betik dokunmaz. E-postasız firmalar `_places_instagram.jsonl`'de tutulur.
- **Hafta içi 17:00 TR:** `gunluk.py --nobet` → o günkü koşu başlamadı ya da bitmediyse uyarır.
- **Uyarı:** adım hatası, MillionVerifier kredisi 100'ün altı ya da bitti, geri dönme freni devrede, koşu hiç olmadı →
  info@dijimagic.com'dan Owner'a e-posta (alıcı sunucudaki gizli ayarda). Aynı sorun 3 günde bir hatırlatılır, düzelince "düzeldi" gelir.
- **Kesin süre sınırları:** bir sorgunun site taraması en çok 5 dk (asılı site atlanır), tarama adımı 3 sa, doğrulama 2 sa.
- **Neden MillionVerifier:** sunucudan SMTP ile sormak işe yaramadı (Türk barındırıcılar port 25'i kesiyor). 14.12'de
  daha önce geri dönen 30 adresin hiçbiri `ok` çıkmadı; ulaşan 30 adresin 8'i `ok`. Bedeli: bulunan firmaların ~dörtte biri listeye girer.
- **Kredi:** ücretsiz 500 kredi bir kerelik; ilk koşu (30 istek, 93 adres) 51 kredi harcadı, ayda ~1.100 kredi gerekir. Ücretli paket (10.000 kredi 39 $, süresiz) Owner onayıyla alınır.

## Instagram DM: tıklama = gönderildi, mükerrer engeli (16.12.2026)

Owner: *"Instagram linkine tıkladığım zaman o firmaya mesaj gönderildi anlamına gelecek… mükerrer olarak manuel
Instagram DM'den mesaj gönderemeyeceğim."*

- **Tek doğru kaynak:** Iron Mountain tablosunun **"Instagram DM"** sekmesi (gid 1128660900). Bir hesap sekmede yalnız bir kez bulunur.
- **Bağlantı:** "Instagram" hücresinde görünen metin `https://www.instagram.com/<hesap>`, hedefi imzalı izleme adresi
  `https://render.dijimagic.com/ig/<hesap>.<imza>` (`ig_baglanti.py`, ayraç `;` çünkü tablo Türkçe yerel ayarda).
- **Tıklayınca** (`ig_tiklama.py`, sunucuda `ig-tiklama.service`, 127.0.0.1:5061, Caddy `render.dijimagic.com/ig/*`):
  "DM Gönderildi" (J) işaretlenir, "DM Tarihi" (L) yazılır, ikisi geri okunur, sonra Instagram açılır.
  Kayıt yalnız sayfadaki betiğin POST'uyla düşer (bağlantı önizleyen botlar kayıt düşürmez). Kayıt yapılamazsa Instagram açılmaz.
- **Daha önce tıklanmışsa** Instagram açılmaz, "Bu firmaya daha önce DM gönderildi (tarih)" uyarısı çıkar.
  Yeniden göndermek gerekirse Owner J kutusunu elle kaldırır; bağlantı yeniden açılır.
- **Owner firma verdiğinde:** `python3 kesif/ig_ekle.py <girdi.txt> --kuru` → sekmeyle karşılaştırır:
  `DAHA ÖNCE GÖNDERİLDİ` / `ZATEN LİSTEDE` olanlar eklenmez; yeniler `--kuru` olmadan izlenen bağlantıyla eklenir ve geri okunur.
  Girdi: `Firma ; Instagram ; Sektör ; İlçe ; Şehir ; Web ; Telefon ; E-posta durumu` (ilk iki alan zorunlu).
- **Günlük koşu** (`instagram_listesi.py`): tarama adaylarına ek olarak Scanner'daki `İlan:` satırlarını da alır, yeni satırları
  izlenen bağlantıya çevirir; çevrilemeyen kalırsa adım hata verir (uyarı e-postası).
- **İmza anahtarı** koda yazılmaz (depo herkese açık): yerelde `~/.claude/secrets/ig_tiklama.json`, sunucuda
  `/opt/firma-kesif/secrets/ig_tiklama.json` (`IG_TIKLAMA_FILE`, `calistir.sh`'te tanımlı). Anahtar değişirse tüm bağlantılar
  bir sonraki koşuda yeniden imzalanır. Tıklama günlüğü: `/opt/firma-kesif/ig_tiklama.jsonl`.
- **Tuzaklar:** `scanner.onursuay.com` bu sunucuya çözülmüyor (31.207.83.53), izleme adresi orada çalışmaz.
  Hizmet hesabı Sheets'te dakikada 60 okuma sınırını başka otomasyonlarla paylaşıyor; bütün çağrılar `execute(num_retries=5)`.

## Kurallar

- **Ücret kilidi iki katman:** Google Cloud kotası `SearchTextRequest/gün` (aşılınca 429 → betik durur) +
  🔴 **20.12.2026 konsoldan geri okundu:** proje kimliği `dijimagic`, kota **70/gün** (142'den indirildi; notlardaki 32 artık
  geçerli değildi). Kotanın **varsayılanı 75.000/gün**: elle konan sınır kaldırılırsa günlük kilit fiilen yok olur.
  Projedeki ikinci anahtar (`API key 1`) yalnız Drive + Picker'a kısıtlı, Places kullanmaz; Places'i yalnız `Scanner Places` anahtarı kullanır.
  Konsolda düzenleme köprü Chrome'un gizli sekmesinde yapıldı: `Emulation.setFocusEmulationEnabled` + `Animation.setPlaybackRate`
  verilmezse Angular pencere animasyonu bitmez, "Essential Contacts" perdesi tıklamaları yutar.
  defterdeki aylık sayaç `AYLIK_TAVAN = 990` (Enterprise SKU ayda 1.000 istek ücretsiz).
  Aylık sayaç ABD Pasifik saatine göre sıfırlanır, günlük kota TR 11:00'de.
- **Google Maps şartı:** Places içeriği saklanmaz; defterde yalnız place ID tutulur. Ad, telefon,
  e-posta ve sosyal hesap firmanın kendi sitesinden okunur.
- **KVKK süzgeci:** yalnız kurumsal alan adlı **genel** adres (`info@`, `iletisim@`, `randevu@`…);
  kişi adı taşıyan ya da ücretsiz sağlayıcı adresi alınmaz. Hastane zincirleri, kamu ve rehber siteleri elenir.
- **Tekrar yok:** tablo E sütunu, DijiMagic kişileri, gönderilmişler ve aynı alan adı denetlenir.
- **Gönderim planı (spam'e düşmemek için):** günlük **toplam** tavan (ilk mail + takipler) ısınma rampasıyla
  25 → 40 (02.12) → 60 (09.12) → 80 (16.12) → 100 (23.12); yalnız hafta içi, 10:00-16:00 arasına eşit aralıkla.
  Takip mailleri öngörülerek yük haritasına eklenir; yeni ilk mail yalnız o günün boş kapasitesine konur.
- **Otomasyonlar kapalıyken** yeni kişi tabloya yazılır ama **kuyruğa alınmaz**.

## Güncel durum (25.11.2026 16:30, veritabanından geri okundu)

| Kalem | Değer |
|---|---|
| Kasım ayı Places isteği | 140 / 990 |
| DijiMagic kişi listesi | 305 |
| **Gönderim** | ✅ **AÇIK** (25.11 yeni metinlerle yeniden başladı; iki otomasyon açık) |
| Kuyruk | 286 bekleyen (son 09.12) · 34 gönderildi · zamanı geçmiş bekleyen 0 |
| Takip | açılma 3 · tıklama 0 · geri dönen 4 |

- Gönderim zamanlayıcısı **10 dakikada bir** çalışır (25.11'e kadar saatlikti); mail planlı saatten en çok 10 dk sonra gider.
- DijiMagic kişi listesi Mail Tarihi'ne göre **takvim sırasıyla** (eskiden yeniye) sıralanır.
- Telefon her kaynakta "0532 000 00 00" biçimine çevrilir (DijiMagic tarafında; `aktar_dijimagic.py` hâlâ ham yazar, veri şu an uyumlu).
- Elle/CSV/CRM eklenen kişi otomatik seriye girmez (Owner kararı); seriye almak DijiMagic'te "Seriye al" ile.
- Mailde tek bağlantı (dijimagic.com) + abonelikten çık; ek bağlantı eklenmez, açılma takibi açık (Owner 25.11: "şu haliyle kalsın").
- 24.11 durdurma yedeği (`_gonderim_durdurma_yedegi_2026-11-24.json`) tarihçedir, kuyruk 25.11'de yeniden planlandı.

## Açık işler

- MillionVerifier hesabının e-posta doğrulaması tamamlanmadı (kod gelmedi). API çalışıyor; yalnız panelden dosya indirme kilitli.

- Places taraması her gün TR 11:00'den sonra 30.11'e kadar, ardından `aktar_dijimagic.py`.
- **1 Aralık:** Cloud konsolunda `SearchTextRequest` günlük kotası yeniden **32**'ye alınır.
- `site_telefon` bazı sitelerde yanlış numara seçiyor (dentoran → 0244, drtolgakodaz → 0214).
- İlan veren firma listesi Owner'dan bekleniyor (`ilan_firmalari.py`).

## Kullanım

```bash
# 14.12.2026'dan beri sunucuda otomatik; yerelde yalnız --kuru çalışır
python3 kesif/tara_places.py                 # keşif (günlük kota bitince kendisi durur)
python3 kesif/aktar_dijimagic.py --kuru      # planı göster, hiçbir yere yazma
python3 kesif/aktar_dijimagic.py             # tabloya yaz + DijiMagic'e aktar + kuyruğa planla
```

## İlan veren firmalar (25.11.2026, Owner fikri)

Owner iş ilanı sitelerinden (Kariyer.net, İşin Olsun vb.) **elle** firma adı + pozisyon grubu toplar;
`ilan_firmalari.py` adı firmanın kendi sitesine ve kurumsal genel e-postaya çevirip **yalnız Scanner tablosuna** yazar.
Sektör sütunu `İlan: <Grup>` (Sosyal Medya / Web / Reklam). DijiMagic'e **aktarmaz, kuyruğa almaz**: seri ve metin Owner kararıdır.
İlan sitelerinden otomatik veri çekilmez (Kariyer.net bot korumalı, LinkedIn/Armut kullanım koşulları yasak).

```bash
# ilan_firmalari_girdi.txt: her satır  Firma adı ; Grup ; Şehir(isteğe bağlı)
python3 kesif/ilan_firmalari.py kesif/ilan_firmalari_girdi.txt --kuru   # tabloya yazmaz
python3 kesif/ilan_firmalari.py kesif/ilan_firmalari_girdi.txt          # Scanner'a yazar + geri okur
```

Güvenlikler: Places'ta bulunan firma adı girdiyle ≥%60 örtüşmezse yanlış firma sayılır (yazılmaz); her firma 1 Places isteği
(aylık sayaç tara_places ile ortak); tekrar denetimi tablo + DijiMagic kişileri + alan adı. Rapor durumları: EKLENDİ, ZATEN VAR, SİTE YOK, E-POSTA YOK.
Python 3.9 için `psycopg2-binary` kullanıcı düzeyinde kuruldu (25.11).
