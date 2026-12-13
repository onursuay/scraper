#!/usr/bin/env python3
"""Aday adreslerini MillionVerifier ile doğrular, sonucu adayın kendi kaydına yazar (14.12.2026).

Neden: 13.12.2026'ya kadar adresler doğrulanmadan listeye giriyordu; 363 firmanın 65'inden e-posta
geri döndü. Sunucudan SMTP ile sormak işe yaramadı (Türk barındırıcılar port 25'i kesiyor). 14.12'de
aynı 60 adresle denendi: geri dönen 30 adresin hiçbiri MillionVerifier'da "ok" çıkmadı.

Kural (aktar_dijimagic.py yalnız dogrulama == "gecerli" olanı alır):
- ok                     → gecerli
- invalid / disposable   → gecersiz
- catch_all              → belirsiz (yeniden sorulmaz; kutu her adrese "var" der, güvenilmez)
- unknown / hata dışı    → belirsiz, en çok 3 kez, günde bir yeniden sorulur
Başka yöntemle (eski SMTP denemesi) yazılmış sonuç geçersiz sayılır ve yeniden sorulur.

Kredi: koşudan önce bakiye okunur; bakiye kadar adres sorulur. Bakiye _mv_kredi.json'a yazılır,
gunluk.py azalınca uyarı gönderir. Anahtar MV_KEY_FILE (varsayılan ~/.claude/secrets/millionverifier.json).
--en-cok N: bir koşuda en çok N adres (varsayılan 200).
"""
import json, os, sys, time, urllib.request, urllib.parse, datetime as dt

BURASI = os.path.dirname(os.path.abspath(__file__))
ADAY = os.path.join(BURASI, "_places_adaylar.jsonl")
AKTARILDI = os.path.join(BURASI, "_places_aktarildi.json")
KREDI = os.path.join(BURASI, "_mv_kredi.json")
ANAHTAR = os.environ.get("MV_KEY_FILE", os.path.expanduser("~/.claude/secrets/millionverifier.json"))
API = "https://api.millionverifier.com/api/v3/"
YONTEM = "millionverifier"
DENEME_SINIRI = 3


class MVHata(Exception):
    pass


def istek(yol, **p):
    p["api"] = json.load(open(ANAHTAR))["api_key"]
    for deneme in range(3):
        try:
            with urllib.request.urlopen(API + yol + "?" + urllib.parse.urlencode(p), timeout=60) as r:
                return json.loads(r.read())
        except Exception as e:
            if deneme == 2:
                raise MVHata(f"MillionVerifier'a ulaşılamadı: {type(e).__name__}") from None
            time.sleep(5 * (deneme + 1))


def kredi():
    d = istek("credits")
    if "credits" not in d:
        raise MVHata(f"kredi okunamadı: {str(d.get('error', d))[:120]}")
    return int(d["credits"])


def sinifla(r):
    sonuc = r.get("result")
    if sonuc == "ok":
        return "gecerli"
    if sonuc in ("invalid", "disposable"):
        return "gecersiz"
    return "belirsiz"


def yeniden_sorulur(a, bugun):
    if a.get("dogrulama_yontem") != YONTEM:
        return True
    if a.get("dogrulama") in ("gecerli", "gecersiz"):
        return False
    if a.get("dogrulama_neden") == "catch_all":
        return False
    return a.get("dogrulama_deneme", 0) < DENEME_SINIRI and a.get("dogrulama_tarihi") != bugun


def kaydet(satirlar):
    gecici = ADAY + ".yeni"
    with open(gecici, "w", encoding="utf-8") as f:
        for a in satirlar:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
    os.replace(gecici, ADAY)


def main():
    arg = sys.argv[1:]
    en_cok = int(arg[arg.index("--en-cok") + 1]) if "--en-cok" in arg else 200
    bugun = dt.date.today().isoformat()
    aktarildi = {e.lower() for e in json.load(open(AKTARILDI))} if os.path.exists(AKTARILDI) else set()
    satirlar = [json.loads(l) for l in open(ADAY, encoding="utf-8")]
    sorulacak = []
    for a in satirlar:
        e = a["eposta"].lower()
        if e not in aktarildi and yeniden_sorulur(a, bugun) and e not in sorulacak:
            sorulacak.append(e)

    bakiye = kredi()
    tum_bekleyen = len(sorulacak)
    print(f"bekleyen adres: {tum_bekleyen} | kredi: {bakiye}", flush=True)
    sorulacak = sorulacak[:min(en_cok, bakiye)]
    sonuc, hata = {}, None
    for e in sorulacak:
        try:
            r = istek("", email=e, timeout=20)
        except MVHata as x:
            hata = str(x)
            break
        if r.get("error"):
            hata = f"MillionVerifier hatası: {str(r['error'])[:120]}"
            break
        sonuc[e] = (sinifla(r), r.get("result") or "", r.get("subresult") or "")
        time.sleep(0.2)

    if sonuc:
        for a in satirlar:
            e = a["eposta"].lower()
            if e in sonuc:
                if a.get("dogrulama_yontem") != YONTEM:
                    a["dogrulama_deneme"] = 0
                sinif, neden, alt = sonuc[e]
                a.update(dogrulama=sinif, dogrulama_neden=neden, dogrulama_alt=alt,
                         dogrulama_tarihi=bugun, dogrulama_yontem=YONTEM,
                         dogrulama_deneme=a.get("dogrulama_deneme", 0) + 1)
        kaydet(satirlar)
        geri = [json.loads(l) for l in open(ADAY, encoding="utf-8")]
        yazilan = len({a["eposta"].lower() for a in geri if a["eposta"].lower() in sonuc
                       and a.get("dogrulama_tarihi") == bugun and a.get("dogrulama_yontem") == YONTEM})
        say = {}
        for s, n, _ in sonuc.values():
            say[n] = say.get(n, 0) + 1
        print(f"sonuç: {say} | dosyadan geri okunan kayıt: {yazilan}/{len(sonuc)}", flush=True)
        if yazilan != len(sonuc):
            hata = hata or f"yazılan sonuç geri okunamadı ({yazilan}/{len(sonuc)})"

    kalan = kredi() if not hata else None
    json.dump({"tarih": dt.datetime.now().isoformat(timespec="seconds"), "kredi": kalan,
               "sorulan": len(sonuc), "bekleyen": tum_bekleyen - len(sonuc)},
              open(KREDI, "w"), ensure_ascii=False)
    print(f"kalan kredi: {kalan}", flush=True)
    if hata:
        sys.exit(hata)


if __name__ == "__main__":
    main()
