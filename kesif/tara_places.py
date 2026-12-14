#!/usr/bin/env python3
"""Google Places API (New) ile firma keşfi — 24.11.2026.

Akış: Places Text Search (firma + web sitesi, o an kullanılır) → firmanın KENDİ sitesinden
kurumsal genel e-posta (info@, iletisim@ ...) → aday listesi.

Google Maps Platform şartı: Places içeriği (ad, telefon, adres, site) kalıcı saklanmaz.
Saklanan tek Places verisi place ID'dir (tekrar taramayı önlemek için defterde).
Aday kaydındaki firma adı, site, sosyal hesap ve e-posta firmanın kendi sitesinden okunur.

Ücret kilidi (iki katman):
  1. Google Cloud kotası: SearchTextRequest/gün (konsolda), aşılırsa 429 → betik durur.
  2. Bu defter: aylık istek sayacı AYLIK_TAVAN'ı geçemez (Enterprise SKU 1.000 ücretsiz/ay).
"""
import json, os, re, sys, warnings, logging, datetime as dt
from concurrent.futures import ThreadPoolExecutor, wait

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
warnings.filterwarnings("ignore")
logging.disable(logging.CRITICAL)
import requests
from scraper.email_extractor import EmailExtractor
from utils.filters import extract_domain_from_url, is_aggregator_website
from eposta_zenginlestir import sahiplik, temizle
import firma_adi

BURASI = os.path.dirname(os.path.abspath(__file__))
DEFTER = os.path.join(BURASI, "_places_defter.json")
CIKTI = os.path.join(BURASI, "_places_adaylar.jsonl")
IG_CIKTI = os.path.join(BURASI, "_places_instagram.jsonl")   # e-postası olmayan, Instagramı olan firmalar
ANAHTAR = json.load(open(os.environ.get("PLACES_KEY_FILE", os.path.expanduser("~/.claude/secrets/google_places_scanner.json"))))["api_key"]
# Günlük çalıştırmada bu koşunun en çok kaç istek atacağı (Cloud günlük kotası 32; --istek N)
KOSU_TAVANI = None
SORGU_SURESI = 300         # bir sorgunun site taramasına en çok 5 dk
_kosu_istek = 0
AYLIK_TAVAN = 990          # 1.000 ücretsiz Enterprise isteğin altında güvenlik payı
SAYFA_SINIRI = 3           # bir sorgu için en çok 3 sayfa (60 sonuç)

# KVKK: yalnız kurumsal alan adlı GENEL adres (kişi adı içeren adres alınmaz)
GENEL_ONEK = {"info", "iletisim", "bilgi", "contact", "randevu", "rezervasyon", "hello", "merhaba",
              "destek", "satis", "ofis", "office", "klinik", "clinic", "hasta", "hastailiskileri",
              "danisma", "kurumsal", "mail", "email", "salon", "studio", "admin"}

SEKTORLER = {
    "Güzellik Merkezi": ["güzellik merkezi", "lazer epilasyon merkezi", "cilt bakım merkezi", "kuaför güzellik salonu",
                         "tırnak salonu", "kalıcı makyaj"],
    "Kuaför": ["bayan kuaförü", "erkek kuaförü", "kuaför salonu", "berber"],
    "Diş Kliniği": ["diş kliniği", "ağız ve diş sağlığı polikliniği"],
    "Sağlık Kuruluşu": ["medikal estetik kliniği", "estetik kliniği", "plastik cerrahi", "saç ekimi merkezi",
                        "dermatoloji kliniği", "botoks dolgu", "fizik tedavi merkezi", "diyetisyen", "psikolog", "poliklinik"],
}


def defter_oku():
    if os.path.exists(DEFTER):
        return json.load(open(DEFTER))
    return {"aylik": {}, "place_ids": [], "biten_sorgu": []}


def defter_yaz(d):
    gecici = DEFTER + ".yeni"          # yarıda kesilirse defter bozulmasın
    with open(gecici, "w") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(gecici, DEFTER)


def ay():
    # Google aylık kotası ABD Pasifik saatine göre sıfırlanır
    return (dt.datetime.utcnow() - dt.timedelta(hours=8)).strftime("%Y-%m")


class KotaBitti(Exception):
    pass


def ara(d, sorgu, sayfa_token=None):
    global _kosu_istek
    if d["aylik"].get(ay(), 0) >= AYLIK_TAVAN:
        raise KotaBitti("aylık tavan")
    if KOSU_TAVANI is not None and _kosu_istek >= KOSU_TAVANI:
        raise KotaBitti(f"bu koşunun tavanı ({KOSU_TAVANI})")
    _kosu_istek += 1
    govde = {"textQuery": sorgu, "languageCode": "tr", "regionCode": "TR", "pageSize": 20}
    if sayfa_token:
        govde["pageToken"] = sayfa_token
    r = requests.post("https://places.googleapis.com/v1/places:searchText", timeout=30, json=govde,
                      headers={"X-Goog-Api-Key": ANAHTAR,
                               "X-Goog-FieldMask": "places.id,places.displayName,places.websiteUri,nextPageToken"})
    d["aylik"][ay()] = d["aylik"].get(ay(), 0) + 1
    defter_yaz(d)
    if r.status_code == 429:
        raise KotaBitti("günlük kota (429)")
    r.raise_for_status()
    return r.json()


TEL_RE = re.compile(r"(?:\+?90[\s.-]?)?\(?0?\s?([2-5]\d{2})\)?[\s.-]?(\d{3})[\s.-]?(\d{2})[\s.-]?(\d{2})")


def site_telefon(ex, site):
    """Telefonu firmanın kendi sitesinden al: önce tel: bağlantısı, yoksa sayfa metni."""
    try:
        html = ex._get_html(site if site.startswith("http") else "https://" + site) or ""
    except Exception:
        return ""
    adaylar = re.findall(r'href=["\']tel:([^"\']+)', html, re.I) + [html]
    for a in adaylar:
        m = TEL_RE.search(re.sub(r"<[^>]+>", " ", a))
        if m:
            return f"0{m.group(1)} {m.group(2)} {m.group(3)} {m.group(4)}"
    return ""


# Ankara dışı şehirler (Owner 06.12.2026: Konya, Eskişehir, Afyon). İlçe listesi Google Places'te sorgulanan merkez ilçelerdir.
SEHIR_ILCE = {
    "Konya": ["Selçuklu", "Meram", "Karatay"],
    "Eskişehir": ["Tepebaşı", "Odunpazarı"],
    "Afyonkarahisar": ["Merkez"],
}


# --genis: küçük ilçeler + merkez ilçelerde ek anahtar kelimeler (Owner 06.12.2026: ilk tarama az bulundu)
KUCUK_ILCE = {
    "Konya": ["Ereğli", "Akşehir", "Beyşehir", "Çumra", "Seydişehir", "Cihanbeyli", "Ilgın", "Karapınar", "Kulu", "Kadınhanı"],
    "Eskişehir": ["Sivrihisar", "Çifteler", "Seyitgazi", "Alpu", "İnönü", "Mahmudiye"],
    "Afyonkarahisar": ["Sandıklı", "Dinar", "Bolvadin", "Emirdağ", "Çay", "Sultandağı", "İscehisar", "Şuhut"],
}
EK_KELIME = ["güzellik salonu", "epilasyon", "bayan kuaförü", "cilt bakımı", "ipek kirpik", "bölgesel zayıflama",
             "spa masaj", "beauty center", "estetik güzellik"]


KUCUK_KELIME = {"Güzellik Merkezi": ["güzellik merkezi", "güzellik salonu", "epilasyon"],
                "Kuaför": ["bayan kuaförü", "kuaför salonu"],
                "Sağlık Kuruluşu": ["estetik kliniği", "poliklinik"]}


def site_isle(aday):
    """Firmanın kendi sitesinden kurumsal genel e-posta + ad + sosyal hesap."""
    site = aday["site"]
    site_dom = extract_domain_from_url(site)
    ex = EmailExtractor()
    try:
        bulunan = ex._collect_emails_requests(site if site.startswith("http") else "https://" + site)
        uygun = []
        for e in bulunan:
            e = temizle(e)
            if "@" not in e:
                continue
            onek = e.split("@")[0]
            if sahiplik(e, site_dom, aday["_ad"]) == "kurumsal" and onek in GENEL_ONEK:
                uygun.append(e)
        if not uygun:
            # E-postası olmayan firma: Instagram'ı varsa DM listesi için kaydedilir (Owner 14.12.2026)
            sosyal = ex.extract_social_links(site)
            if not sosyal.get("instagram"):
                return None
            return {"yalniz_instagram": True, "tarih": dt.date.today().isoformat(), "sektor": aday["sektor"],
                    "ilce": aday["ilce"], "sehir": aday.get("sehir", "Ankara"), "telefon": site_telefon(ex, site),
                    "firma": firma_adi.siteden(site, aday["_ad"]), "domain": site_dom, "site": site,
                    "instagram": sosyal["instagram"]}
        uygun.sort(key=lambda e: (e.split("@")[0] not in ("info", "iletisim", "bilgi"), e))
        baslik = firma_adi.siteden(site, aday["_ad"])  # Places adı yalnız seçim için, saklanmaz
        sosyal = ex.extract_social_links(site)
        return {"tarih": dt.date.today().isoformat(), "sektor": aday["sektor"], "ilce": aday["ilce"],
                "sehir": aday.get("sehir", "Ankara"), "telefon": site_telefon(ex, site),
                "firma": baslik, "tip": "kurumsal" if baslik else "inceleme", "eposta": uygun[0], "domain": site_dom, "site": site,
                "instagram": sosyal.get("instagram", ""), "facebook": sosyal.get("facebook", ""),
                "linkedin": sosyal.get("linkedin", "")}
    except Exception:
        return None
    finally:
        ex.close()


def main():
    # kullanım: tara_places.py [--sehir Konya,Eskişehir,Afyonkarahisar] [--sektor "Güzellik Merkezi"]
    global KOSU_TAVANI
    arg = sys.argv[1:]
    if "--istek" in arg:
        KOSU_TAVANI = int(arg[arg.index("--istek") + 1])
    sehirler = (arg[arg.index("--sehir") + 1].split(",") if "--sehir" in arg else ["Ankara"])
    sektorler = {k: v for k, v in SEKTORLER.items()
                 if "--sektor" not in arg or k == arg[arg.index("--sektor") + 1]}
    d = defter_oku()
    gorulen = set(d["place_ids"])
    sorgular = []
    kuru = "--kuru" in arg
    if not kuru and os.path.exists(os.path.join(BURASI, "_VPS_YONETIR")) and not os.environ.get("FIRMA_KESIF_SUNUCU"):
        sys.exit("Bu hat sunucuda çalışıyor; yerelde yalnız --kuru çalışır.")
    for sehir in sehirler:
        if sehir == "Ankara":
            ilceler = json.load(open(os.path.join(BURASI, "_ilceler.json")))["Ankara"]
            agirlik = json.load(open(os.path.join(BURASI, "_ilce_agirlik.json")))["Ankara"]
            ilceler = sorted(ilceler, key=lambda i: -agirlik.get(i, 0))
        else:
            ilceler = SEHIR_ILCE[sehir]
        sorgular += [(s, k, i, sehir) for i in ilceler for s, ks in sektorler.items() for k in ks]
        if "--genis" in arg and sehir != "Ankara":
            sorgular += [("Güzellik Merkezi", k, i, sehir) for i in ilceler for k in EK_KELIME]
            sorgular += [(sek, k, i, sehir) for i in KUCUK_ILCE[sehir]
                         for sek, ks in KUCUK_KELIME.items() if sek in sektorler for k in ks]
    toplam_aday = 0
    if kuru:
        kalan = [q for q in sorgular if (f"{q[1]}|{q[2]}" if q[3] == "Ankara" else f"{q[1]}|{q[2]}|{q[3]}") not in d["biten_sorgu"]]
        print(f"KURU: {len(kalan)} sorgu kaldı (en çok {3*len(kalan)} istek) | bu ay {d['aylik'].get(ay(), 0)}/{AYLIK_TAVAN}")
        return
    try:
        for sektor, kelime, ilce, sehir in sorgular:
            anahtar = f"{kelime}|{ilce}" if sehir == "Ankara" else f"{kelime}|{ilce}|{sehir}"
            if anahtar in d["biten_sorgu"]:
                continue
            token, yeni = None, []
            for _ in range(SAYFA_SINIRI):
                j = ara(d, f"{kelime} {ilce} {sehir}" if sehir != "Afyonkarahisar" else f"{kelime} Afyonkarahisar", token)
                for p in j.get("places", []):
                    pid, site = p["id"], p.get("websiteUri", "")
                    if pid in gorulen:
                        continue
                    gorulen.add(pid)
                    d["place_ids"].append(pid)
                    if site and not is_aggregator_website(site):
                        yeni.append({"site": site, "_ad": p.get("displayName", {}).get("text", ""),
                                     "sektor": sektor, "ilce": ilce, "sehir": sehir})
                token = j.get("nextPageToken")
                if not token:
                    break
            # Kesin süre sınırı (14.12.2026): bir site bağlantıyı açık tutup cevap vermezse tüm koşu
            # asılı kalıyordu. Süresi dolan site atlanır; asılı iş parçacığı beklenmez (çıkışta os._exit).
            h = ThreadPoolExecutor(max_workers=12)
            isler = [h.submit(site_isle, a) for a in yeni]
            bitti, kalan_is = wait(isler, timeout=SORGU_SURESI)
            h.shutdown(wait=False, cancel_futures=True)
            bulundu = [f.result() for f in isler if f in bitti and not f.exception() and f.result()]
            sonuc = [s for s in bulundu if not s.get("yalniz_instagram")]
            ig_yalniz = [s for s in bulundu if s.get("yalniz_instagram")]
            with open(IG_CIKTI, "a") as f:
                for s in ig_yalniz:
                    f.write(json.dumps(s, ensure_ascii=False) + "\n")
            if kalan_is:
                print(f"   {len(kalan_is)} site {SORGU_SURESI} sn içinde cevap vermedi, atlandı", flush=True)
            with open(CIKTI, "a") as f:
                for s in sonuc:
                    f.write(json.dumps(s, ensure_ascii=False) + "\n")
            toplam_aday += len(sonuc)
            d["biten_sorgu"].append(anahtar)
            defter_yaz(d)
            print(f"{ilce:15} {kelime:32} siteli {len(yeni):3} → uygun e-posta {len(sonuc):2}, yalnız instagram {len(ig_yalniz):2} | "
                  f"bu ay istek {d['aylik'][ay()]}", flush=True)
    except KotaBitti as e:
        print(f"DURDU: {e} | bu ay istek {d['aylik'].get(ay(), 0)}", flush=True)
    print(f"BİTTİ: bu koşuda {toplam_aday} aday | toplam place {len(d['place_ids'])}", flush=True)
    sys.stdout.flush()
    os._exit(0)   # asılı kalmış site iş parçacıklarını bekleme


if __name__ == "__main__":
    main()
