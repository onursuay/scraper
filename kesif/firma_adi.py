#!/usr/bin/env python3
"""Firma adını firmanın KENDİ sitesinden güvenilir biçimde çıkarır (24.11.2026).

Sorun (195 kayıtta 66 bozuk ad): <title> çoğu zaman slogan ("Ankara Diyetisyen"),
bozuk kodlama ("DiÅ\x9f") ya da boştu (alan adı yazılıyordu).

Sıra: schema.org Organization/LocalBusiness adı → og:site_name → <title> parçaları →
logo alt metni. Adaylar arasından alan adı köküyle (ve varsa Places'ten anlık gelen
adla — o ad SAKLANMAZ, yalnız seçim için kullanılır) en çok örtüşen seçilir.
Güvenilir ad bulunamazsa "" döner; çağıran kişiyi gönderime ALMAZ, inceleme listesine koyar.
"""
import json, re, unicodedata
import requests
from bs4 import BeautifulSoup

_TR = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iisSgGuUoOcC")
JENERIK = {"ankara", "cankaya", "yenimahalle", "kecioren", "etimesgut", "mamak", "sincan", "golbasi",
           "guzellik", "merkezi", "merkez", "salonu", "salon", "klinik", "klinigi", "dis", "agiz", "sagligi",
           "poliklinigi", "poliklinik", "fizik", "tedavi", "rehabilitasyon", "diyetisyen", "psikolog",
           "uzmani", "uzman", "estetik", "medikal", "lazer", "epilasyon", "cilt", "bakim", "protez", "tirnak",
           "nail", "art", "beauty", "center", "clinic", "dental", "ve", "and", "the", "ozel", "dr", "doktor"}
SLOGAN = re.compile(r"(randevu|oluşturun|hemen|en iyi|uzmanı,|fiyat|kampanya|anasayfa|ana sayfa|hoş ?geldiniz|home|welcome)", re.I)


def onar(s: str) -> str:
    """UTF-8'in Latin-1 sanılmasıyla bozulan metni düzelt (DiÅ\x9f → Diş)."""
    if not s:
        return s
    if re.search(r"[ÃÅÄ][\x80-\xbf\u0080-ÿ]", s):
        try:
            return s.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            try:
                return s.encode("cp1252").decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                return s
    return s


def _sade(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", s or "").translate(_TR).lower())


def _kok(domain: str) -> str:
    d = re.sub(r"^www\.", "", (domain or "").lower()).split(".")[0]
    return _sade(d)


def _temizle(s: str) -> str:
    s = onar(re.sub(r"\s+", " ", s or "").strip())
    s = unicodedata.normalize("NFC", s).replace("̇", "")          # "Kli̇ni̇ği̇" → "Kliniği"
    s = re.sub(r"\s*[-–—|·:»/]\s*(Ana ?Sayfa|Anasayfa|Home|Hoş ?Geldiniz).*$", "", s, flags=re.I)
    s = re.sub(r"\b(logo|logosu)\b", "", s, flags=re.I)                 # "Elips Dental Logo"
    s = re.sub(r"(\+?90)?\s*\(?0?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}", "", s)  # telefon
    s = re.sub(r"\s+", " ", s)
    # "Ad | slogan", "Ad - Ankara Diş Kliniği": ilk parça ayırt ediciyse yalnız o kalır
    parcalar = [p.strip() for p in re.split(r"\s+[|\-–—·]\s+|\s*\|\s*", s) if p.strip()]
    if len(parcalar) > 1:
        ilk = parcalar[0]
        if [w for w in (_sade(x) for x in re.split(r"\W+", ilk)) if len(w) >= 3 and w not in JENERIK]:
            s = ilk
    return s.strip(" -–—|·:»/")


BASKA_IL = re.compile(r"\b(İstanbul|Istanbul|İzmir|Izmir|Antalya|Bursa|Konya|Adana|Beylikdüzü|Kadıköy|Eskişehir|Kayseri|Mersin)\b", re.I)


def _adaylar(html: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                if "@graph" in o:
                    stack.extend(o["@graph"] if isinstance(o["@graph"], list) else [o["@graph"]])
                t = o.get("@type")
                t = " ".join(t) if isinstance(t, list) else str(t or "")
                if re.search(r"Organization|LocalBusiness|Dentist|MedicalClinic|BeautySalon|HealthAndBeauty|Physician|Store", t) and o.get("name"):
                    out.append(("jsonld", str(o["name"])))
    for prop in ("og:site_name", "application-name"):
        m = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if m and m.get("content"):
            out.append(("og", m["content"]))
    if soup.title and soup.title.string:
        t = soup.title.string
        for parca in re.split(r"\s+[|\-–—·:»]\s+|\s*\|\s*", t):
            out.append(("title", parca))
    for img in soup.find_all("img", alt=True)[:30]:
        if "logo" in " ".join(img.get("class", [])).lower() + (img.get("src") or "").lower() + img["alt"].lower():
            out.append(("logo", img["alt"]))
    return [(k, _temizle(v)) for k, v in out if v and v.strip()]


def puan(ad: str, kok: str, places_adi: str = "") -> float:
    s = _sade(ad)
    if not s or len(ad) < 2 or len(ad) > 60:
        return -1
    if re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", ad.strip()):   # dosya/slug adı
        return -1
    if BASKA_IL.search(ad):                                    # başka ilin firması → gönderilmez
        return -1
    p = 0.0
    kelimeler = [_sade(w) for w in re.split(r"\W+", ad) if w]
    ayirt = [w for w in kelimeler if len(w) >= 3 and w not in JENERIK]
    if not ayirt:
        return -1                      # yalnız jenerik kelime → slogan ("Ankara Diyetisyen")
    if any(w in kok or (len(kok) >= 4 and kok in w) for w in ayirt):
        p += 3                         # alan adı köküyle örtüşen ayırt edici kelime
    if places_adi:
        pa = {_sade(w) for w in re.split(r"\W+", places_adi) if len(w) >= 3}
        p += 2 * len(pa & set(ayirt))
    if SLOGAN.search(ad):
        p -= 3
    if ad.isupper() and len(ad) > 4:
        p -= 0.5
    p -= max(0, len(ad) - 40) / 20
    return p


def firma_adi(html: str, domain: str, places_adi: str = "") -> str:
    kok = _kok(domain)
    oncelik = {"jsonld": 1.0, "og": 0.8, "logo": 0.5, "title": 0.3}
    en_iyi, en_puan = "", 0.9
    for kaynak, ad in _adaylar(html):
        pu = puan(ad, kok, places_adi)
        if pu < 0:
            continue
        pu += oncelik[kaynak]
        if pu > en_puan:
            en_iyi, en_puan = ad, pu
    if en_iyi.isupper() and len(en_iyi) > 4:
        en_iyi = " ".join(w.capitalize() if len(w) > 3 else w for w in en_iyi.split()).replace("̇", "")
    return en_iyi


def siteden(url: str, places_adi: str = "", timeout: int = 15) -> str:
    from urllib.parse import urlparse
    hedef = url if url.startswith("http") else "https://" + url
    bas = {"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/124 Safari/537.36",
           "Accept-Language": "tr-TR,tr;q=0.9"}
    try:
        try:
            r = requests.get(hedef, timeout=timeout, headers=bas)
        except requests.exceptions.SSLError:
            # Küçük işletme sitelerinde süresi geçmiş sertifika yaygın; yalnız herkese açık HTML
            # okunur, kimlik bilgisi gönderilmez → doğrulamasız tek deneme.
            r = requests.get(hedef, timeout=timeout, headers=bas, verify=False)
        if r.status_code != 200:
            return ""
        r.encoding = r.apparent_encoding if (not r.encoding or r.encoding.lower() == "iso-8859-1") else r.encoding
        return firma_adi(r.text, urlparse(r.url).netloc, places_adi)
    except Exception:
        return ""
