#!/usr/bin/env python3
"""Taramada Instagram hesabı bulunan firmaları tablonun "Instagram DM" sekmesine yazar (14.12.2026).

Owner 14.12.2026: "taramalarda varsa muhakkak firmaların instagram hesapları da alınsın, ben oradan manuel
DM göndereceğim". Kaynak: _places_adaylar.jsonl (e-postalı) + _places_instagram.jsonl (e-postası olmayan).

- Gönderim YAPILMAZ; mesajı Owner elle gönderir.
- Aynı hesap bir kez yazılır. Var olan satırlarda yalnız "E-posta" sütunu güncellenir;
  "DM Gönderildi" ve "Not" sütunlarına dokunulmaz.
- Rehber/site kurucu hesapları ile hastane, kamu kayıtları elenir.
- Kaynağa Owner'ın verdiği ilan firmaları da girer: Scanner sekmesinde sektörü "İlan:" ile başlayan satırlar (16.12).
- Instagram hücresi izlenen bağlantıdır (ig_baglanti.py, 16.12.2026): görünen metin instagram.com/<hesap>,
  tıklayınca render.dijimagic.com/ig/... kaydı düşer ("DM Gönderildi" + "DM Tarihi"), sonra Instagram açılır.
  Daha önce gönderilmiş hesapta Instagram açılmaz, uyarı verir. Hesap sekmede varsa ikinci kez yazılmaz.
- --kuru: hiçbir yere yazmaz.
"""
import json, os, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build
import ig_baglanti as ib
from ig_baglanti import SID, SEKME, BASLIK, GENISLIK, YASAK, kullanici

BURASI = os.path.dirname(os.path.abspath(__file__))
ADAY = os.path.join(BURASI, "_places_adaylar.jsonl")
YALNIZ_IG = os.path.join(BURASI, "_places_instagram.jsonl")
AKTARILDI = os.path.join(BURASI, "_places_aktarildi.json")
SA = os.environ.get("SHEETS_SA_FILE", os.path.expanduser("~/.claude/secrets/lead-crm-bot-key.json"))


def satirlari_oku(yol):
    if not os.path.exists(yol):
        return []
    return [json.loads(l) for l in open(yol, encoding="utf-8") if l.strip()]


def ilan_satirlari(api):
    """Scanner sekmesinde sektörü "İlan:" ile başlayan (Owner'ın verdiği) firmalar, aday kaydı biçiminde."""
    t = api.values().get(spreadsheetId=SID, range="Scanner!A2:N").execute(num_retries=5).get("values", [])
    out = []
    for r in t:
        r = r + [""] * (14 - len(r))
        if r[1].startswith("İlan:") and r[7]:
            out.append({"tarih": r[0], "sektor": r[1], "firma": r[2], "telefon": r[3], "eposta": r[4],
                        "domain": r[5], "site": r[6], "instagram": r[7], "sehir": r[12] or "Ankara", "ilce": r[13]})
    return out


def firmalar(ek=()):
    """Hesap adı → tablo satırı. Aynı hesap birden çok kayıtta geçerse listede olan kayıt önceliklidir."""
    aktarildi = {e.lower() for e in json.load(open(AKTARILDI))} if os.path.exists(AKTARILDI) else set()
    bulunan = {}
    for a in satirlari_oku(ADAY) + satirlari_oku(YALNIZ_IG) + list(ek):
        ad = kullanici(a.get("instagram"))
        if not ad or YASAK.search(a.get("domain", "").lower()):
            continue
        e = a.get("eposta", "").lower()
        durum = "Adres yok" if not e else ("Listede" if e in aktarildi else "Listede değil")
        onceki = bulunan.get(ad)
        if onceki and (onceki["durum"] == "Listede" or durum != "Listede"):
            continue
        bulunan[ad] = {"durum": durum,
                       "satir": [a.get("tarih", ""), a.get("firma") or "@" + ad, a.get("sektor", ""),
                                 a.get("ilce", ""), a.get("sehir", "Ankara"), "https://www.instagram.com/" + ad,
                                 a.get("telefon", ""), a.get("site", ""), durum, False, "", ""]}
    return bulunan


def sekme_kimligi(api):
    """Sekme yoksa başlığıyla birlikte açar. Tablonun yalnız sekme adları okunur."""
    for s in api.get(spreadsheetId=SID, fields="sheets.properties(sheetId,title)").execute(num_retries=5)["sheets"]:
        if s["properties"]["title"] == SEKME:
            return s["properties"]["sheetId"]
    r = api.batchUpdate(spreadsheetId=SID, body={"requests": [{"addSheet": {"properties": {
        "title": SEKME, "gridProperties": {"frozenRowCount": 1, "columnCount": len(BASLIK)}}}}]}).execute(num_retries=5)
    kimlik = r["replies"][0]["addSheet"]["properties"]["sheetId"]
    istek = [{"repeatCell": {"range": {"sheetId": kimlik, "startRowIndex": 0, "endRowIndex": 1},
                             "cell": {"userEnteredFormat": {"textFormat": {"bold": True},
                                      "backgroundColor": {"red": 0.91, "green": 0.93, "blue": 0.96}}},
                             "fields": "userEnteredFormat(textFormat,backgroundColor)"}}]
    for i, g in enumerate(GENISLIK):
        istek.append({"updateDimensionProperties": {
            "range": {"sheetId": kimlik, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": g}, "fields": "pixelSize"}})
    api.batchUpdate(spreadsheetId=SID, body={"requests": istek}).execute(num_retries=5)
    api.values().update(spreadsheetId=SID, range=f"'{SEKME}'!A1", valueInputOption="RAW",
                        body={"values": [BASLIK]}).execute(num_retries=5)
    return kimlik


def sutunlari_tamamla(api, kimlik):
    """Eski sekmeye (11 sütun) "DM Tarihi" sütununu ekler; varsa dokunmaz."""
    p = api.get(spreadsheetId=SID, fields="sheets.properties(sheetId,gridProperties)").execute(num_retries=5)["sheets"]
    sutun = next(s["properties"]["gridProperties"]["columnCount"] for s in p if s["properties"]["sheetId"] == kimlik)
    istek = []
    if sutun < len(BASLIK):
        istek.append({"appendDimension": {"sheetId": kimlik, "dimension": "COLUMNS", "length": len(BASLIK) - sutun}})
    bas = (api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!A1:L1").execute(num_retries=5).get("values") or [[]])[0]
    if len(bas) < len(BASLIK) or bas[len(BASLIK) - 1] != BASLIK[-1]:
        n = len(BASLIK) - 1
        istek += [{"repeatCell": {"range": {"sheetId": kimlik, "startRowIndex": 0, "endRowIndex": 1,
                                            "startColumnIndex": n, "endColumnIndex": n + 1},
                                  "cell": {"userEnteredFormat": {"textFormat": {"bold": True},
                                           "backgroundColor": {"red": 0.91, "green": 0.93, "blue": 0.96}}},
                                  "fields": "userEnteredFormat(textFormat,backgroundColor)"}},
                  {"updateDimensionProperties": {"range": {"sheetId": kimlik, "dimension": "COLUMNS",
                                                           "startIndex": n, "endIndex": n + 1},
                                                 "properties": {"pixelSize": GENISLIK[n]}, "fields": "pixelSize"}}]
    if istek:
        api.batchUpdate(spreadsheetId=SID, body={"requests": istek}).execute(num_retries=5)
    if len(bas) < len(BASLIK) or bas[len(BASLIK) - 1] != BASLIK[-1]:
        api.values().update(spreadsheetId=SID, range=f"'{SEKME}'!L1", valueInputOption="RAW",
                            body={"values": [[BASLIK[-1]]]}).execute(num_retries=5)


def main():
    kuru = "--kuru" in sys.argv
    if not kuru and os.path.exists(os.path.join(BURASI, "_VPS_YONETIR")) and not os.environ.get("FIRMA_KESIF_SUNUCU"):
        sys.exit("Bu hat sunucuda çalışıyor; yerelde yalnız --kuru çalışır.")
    c = service_account.Credentials.from_service_account_file(SA, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    api = build("sheets", "v4", credentials=c, cache_discovery=False).spreadsheets()
    bulunan = firmalar(ilan_satirlari(api))
    say = {}
    for f in bulunan.values():
        say[f["durum"]] = say.get(f["durum"], 0) + 1
    print(f"Instagram hesabı olan firma: {len(bulunan)} | e-posta durumu: {say}")
    if kuru:
        return

    kimlik = sekme_kimligi(api)
    sutunlari_tamamla(api, kimlik)
    mevcut = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!A2:K").execute(num_retries=5).get("values", [])

    var_olan, guncel = set(), []
    for i, r in enumerate(mevcut, start=2):
        ad = kullanici(r[5]) if len(r) > 5 else ""
        if not ad:
            continue
        var_olan.add(ad)
        yeni_durum = bulunan.get(ad, {}).get("durum")
        if yeni_durum and (len(r) < 9 or r[8] != yeni_durum):
            guncel.append({"range": f"'{SEKME}'!I{i}", "values": [[yeni_durum]]})
    if guncel:
        api.values().batchUpdate(spreadsheetId=SID, body={"valueInputOption": "RAW", "data": guncel}).execute(num_retries=5)

    yeni = [f["satir"] for ad, f in bulunan.items() if ad not in var_olan]
    if yeni:
        api.values().append(spreadsheetId=SID, range=f"'{SEKME}'!A1:L1", valueInputOption="RAW",
                            insertDataOption="INSERT_ROWS", body={"values": yeni}).execute(num_retries=5)
    geri = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!F2:F").execute(num_retries=5).get("values", [])
    tabloda = {kullanici(r[0]) for r in geri if r}
    if geri:
        sutun = {"sheetId": kimlik, "startRowIndex": 1, "endRowIndex": len(geri) + 1,
                 "startColumnIndex": 9, "endColumnIndex": 10}
        api.batchUpdate(spreadsheetId=SID, body={"requests": [
            {"setDataValidation": {"range": sutun, "rule": {"condition": {"type": "BOOLEAN"}}}},
            {"repeatCell": {"range": {"sheetId": kimlik, "startRowIndex": 1, "endRowIndex": len(geri) + 1},
                            "cell": {"userEnteredFormat": {"textFormat": {"bold": False},
                                     "backgroundColor": {"red": 1, "green": 1, "blue": 1}}},
                            "fields": "userEnteredFormat(textFormat.bold,backgroundColor)"}}]}).execute(num_retries=5)
    eksik = [ad for ad in bulunan if ad not in tabloda]
    cevrilen, izlenmeyen = ib.baglantilari_izle(api)
    print(f"yeni satır {len(yeni)} | güncellenen {len(guncel)} | tablodan geri okunan {len(tabloda)} hesap "
          f"| eksik {len(eksik)} | izlenen bağlantıya çevrilen {cevrilen}, izlenmeyen {len(izlenmeyen)} | sekme gid={kimlik}")
    if eksik:
        sys.exit(f"tabloya yazılamayan hesap var: {len(eksik)}")
    if izlenmeyen:
        sys.exit(f"izlenen bağlantıya çevrilemeyen hesap var: {len(izlenmeyen)}")


if __name__ == "__main__":
    main()
