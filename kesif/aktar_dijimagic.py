#!/usr/bin/env python3
"""Places taraması → Scanner tablosu → DijiMagic Email Marketing (kuyruk planlı). 24.11.2026.

Owner: "Her tarama sonrasında DijiMagic Email Marketing alanına aktarılıp makul zamanlamalarda
paylaşım planı oluşturulmalı" + "Mailler spama düşmeyecek şekilde sen gerekli planı kurgula".

KURALLAR
- Yalnız kurumsal alan adlı GENEL adres (tara_places süzgeci) ve adı güvenle bulunmuş firma
  (tip == kurumsal). "inceleme" satırı tabloya yazılır ama kuyruğa ALINMAZ.
- Tekrar yok: tablo E sütunu + DijiMagic kişileri + gönderilmişler + aynı alan adı.
- GÜNLÜK TOPLAM TAVAN (ilk mail + takip mailleri birlikte), ısınma rampasıyla:
  RAMPA tablosu; gün içinde 10:00-16:00 arasına eşit aralıkla yayılır; yalnız hafta içi.
  Takip mailleri (+7 gün) planlayıcı tarafından ÖNGÖRÜLÜR: bekleyen her adım, serinin kalan
  adımlarını +7, +14... günlere yük olarak ekler. Yeni ilk mail yalnız o günün boş kapasitesine konur.
- --kuru: hiçbir yere yazmaz, planı gösterir.
"""
import json, os, re, sys, datetime as dt, collections
import psycopg2
from google.oauth2 import service_account
from googleapiclient.discovery import build

BURASI = os.path.dirname(os.path.abspath(__file__))
ADAY = os.path.join(BURASI, "_places_adaylar.jsonl")
AKTARILDI = os.path.join(BURASI, "_places_aktarildi.json")
SID = "11vSrTS4d7Z4x_6z-v5WOFahlkklqPKBvYlB40oeANgM"
SA = os.environ.get("SHEETS_SA_FILE", os.path.expanduser("~/.claude/secrets/lead-crm-bot-key.json"))
ENV = os.environ.get("DIJIMAGIC_ENV", "/Users/onursuay/Desktop/Agency Wizard/DijiMagic/.env.local")
UID = "64499538-5555-43ec-9ee3-ee932ac6332a"
BK = "meta:701791105365538"
TANITIM = "0465feb3-4696-4e61-977d-3354e0fb1872"
SAGLIK = "505297b3-cd4e-4915-a657-71a17b89a500"
SAGLIK_SEKTOR = {"Diş Kliniği", "Sağlık Kuruluşu", "Hastane"}
HIZMET = {"Güzellik Merkezi": "güzellik ve bakım", "Kuaför": "kuaförlük ve bakım", "Diş Kliniği": "ağız ve diş sağlığı", "Sağlık Kuruluşu": "sağlık"}
TR = dt.timezone(dt.timedelta(hours=3))

# Isınma rampası: (başlangıç tarihi dahil) → günlük TOPLAM gönderim tavanı (ilk + takip)
RAMPA = [(dt.date(2026, 11, 25), 25), (dt.date(2026, 12, 2), 40), (dt.date(2026, 12, 9), 60),
         (dt.date(2026, 12, 16), 80), (dt.date(2026, 12, 23), 100)]
SAAT_BAS, SAAT_BIT = 10, 16
ILK_GUN = dt.date(2026, 11, 26)  # Owner metin PDF'ini gönderimden önce okuyabilsin (24.11)

# Adres doğrulama kapısı (Owner 13.12.2026): 363 firmanın 65'inden e-posta geri döndü çünkü adresler
# doğrulanmadan aktarılıyordu. Bu tarihten sonra listeye YALNIZ SMTP doğrulaması "gecerli" olan adres girer
# (dogrula_adaylar.py adaya "dogrulama" alanını yazar). Belirsiz (catch-all, bağlantı yok) ve geçersiz girmez.
KAPI_TARIHI = dt.datetime(2026, 12, 14, tzinfo=dt.timezone(dt.timedelta(hours=3)))
# Geri dönme freni (EPOSTA_PAZARLAMA_STANDARDI: >%2 dur). Kapıdan sonraki son 7 günün gönderimleri
# en az FREN_ASGARI adetse ve geri dönme oranı FREN_ORANI'nı aşıyorsa yeni kişi EKLENMEZ.
FREN_ORANI, FREN_ASGARI = 0.02, 20


def tavan(gun: dt.date) -> int:
    t = 0
    for bas, deger in RAMPA:
        if gun >= bas:
            t = deger
    return t


def baglan():
    if os.environ.get("SUPABASE_DB_URL"):
        return psycopg2.connect(os.environ["SUPABASE_DB_URL"])
    url = re.search(r"^SUPABASE_DB_URL=(.*)$", open(ENV).read(), re.M).group(1).strip().strip("\"'")
    return psycopg2.connect(url)


def sheets():
    c = service_account.Credentials.from_service_account_file(SA, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return build("sheets", "v4", credentials=c, cache_discovery=False).spreadsheets().values()


def yuk_haritasi(k):
    """Günlere düşen öngörülen gönderim yükü: bekleyen adımlar + onların kalan takipleri."""
    k.execute("select automation_id::text, step_order, delay_days from email_automation_steps where automation_id in (%s,%s)",
              (TANITIM, SAGLIK))
    adim = collections.defaultdict(dict)
    for a, o, d in k.fetchall():
        adim[a][o] = d
    k.execute("""select q.automation_id::text, s.step_order, (q.scheduled_at at time zone 'Europe/Istanbul')::date
                 from email_drip_queue q join email_automation_steps s on s.id=q.step_id
                 where q.user_id=%s and q.status='pending'""", (UID,))
    yuk = collections.Counter()
    for a, o, gun in k.fetchall():
        yuk[gun] += 1
        g = gun
        for sonraki in range(o + 1, max(adim[a]) + 1):
            g = g + dt.timedelta(days=adim[a][sonraki])
            yuk[g] += 1
    return yuk, adim


def plan_gunu(yuk, adim, oto, bugun):
    """Bu kişinin ilk maili + tüm takipleri tavanı aşmayacak ilk hafta içi günü bul."""
    g = max(bugun, ILK_GUN - dt.timedelta(days=1))
    for _ in range(400):
        g += dt.timedelta(days=1)
        if g.weekday() >= 5 or tavan(g) == 0:
            continue
        gunler, t = [g], g
        for o in range(1, max(adim[oto]) + 1):
            t = t + dt.timedelta(days=adim[oto][o])
            gunler.append(t)
        if all(yuk[x] + 1 <= tavan(x) for x in gunler):
            for x in gunler:
                yuk[x] += 1
            return g
    return None


def main():
    kuru = "--kuru" in sys.argv
    if not kuru and os.path.exists(os.path.join(BURASI, "_VPS_YONETIR")) and not os.environ.get("FIRMA_KESIF_SUNUCU"):
        sys.exit("Bu hat sunucuda çalışıyor; yerelde yalnız --kuru çalışır.")
    aktarildi = set(json.load(open(AKTARILDI))) if os.path.exists(AKTARILDI) else set()
    adaylar = [json.loads(l) for l in open(ADAY)] if os.path.exists(ADAY) else []
    v = sheets()
    tablo = v.get(spreadsheetId=SID, range="Scanner!E2:E5000").execute().get("values", [])
    tablo_eposta = {r[0].strip().lower() for r in tablo if r}
    c = baglan(); k = c.cursor()
    k.execute("select lower(email) from email_contacts where user_id=%s", (UID,))
    db = {r[0] for r in k.fetchall()}
    k.execute("select lower(email) from email_sends where user_id=%s", (UID,))
    db |= {r[0] for r in k.fetchall()}
    gorulen_dom = {e.split("@")[1] for e in tablo_eposta | db if "@" in e}
    YASAK = re.compile(r"hastane|medipol|acibadem|medicana|memorial|macfit|doktorsitesi|kolayrandevu|clinicspots|gov\.tr|edu\.tr|bel\.tr")

    # Tabloda olup DijiMagic'e hiç aktarılmamış satırlar da (24.11'deki ilk parti) aday sayılır;
    # onlar tabloya YENİDEN yazılmaz, yalnız kuyruğa girer.
    db_dom = {e.split("@")[1] for e in db if "@" in e}
    yeni = []
    dogrulanmamis = 0
    for a in adaylar:
        e, d = a["eposta"].lower(), a["domain"].lower()
        if a.get("dogrulama") != "gecerli":
            dogrulanmamis += 1
            continue
        if e in aktarildi or e in db or d in db_dom or YASAK.search(d):
            continue
        if e not in tablo_eposta and d in gorulen_dom:
            continue
        a["_tabloda"] = e in tablo_eposta
        gorulen_dom.add(d); db_dom.add(d)
        yeni.append(a)

    print(f"doğrulama kapısı: {dogrulanmamis} aday 'gecerli' olmadığı için alınmadı")
    # Geri dönme freni
    bas = max(KAPI_TARIHI, dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7))
    k.execute("select count(*), count(*) filter (where status='bounced') from email_sends where user_id=%s and sent_at>=%s",
              (UID, bas))
    n, gd = k.fetchone()
    fren = n >= FREN_ASGARI and gd / n > FREN_ORANI
    print(f"geri dönme freni: {gd}/{n} gönderim geri döndü (eşik %{FREN_ORANI*100:.0f}, en az {FREN_ASGARI}) → "
          f"{'DURDU: yeni kişi eklenmez' if fren else 'açık'}")
    if fren:
        yeni = []

    yuk, adim = yuk_haritasi(k)
    # Owner 24.11.2026 "mail gönderimini durdur, metinler değişmeli": otomasyonlar kapalıyken
    # yeni kişi tabloya yazılır ama KUYRUĞA ALINMAZ.
    k.execute("select bool_and(enabled) from email_automations where id in (%s,%s)", (TANITIM, SAGLIK))
    gonderim_acik = bool(k.fetchone()[0])
    if not gonderim_acik:
        print("Otomasyonlar KAPALI: kişiler tabloya yazılır, kuyruğa alınmaz.")
    bugun = dt.datetime.now(TR).date()
    satirlar, kuyruk = [], []
    for a in yeni:
        tip = a.get("tip") or ("kurumsal" if a.get("firma") else "inceleme")
        satir = [a["tarih"], a["sektor"], a["firma"], a.get("telefon", ""), a["eposta"].lower(), a["domain"].lower(),
                         a["site"], a.get("instagram", ""), a.get("facebook", ""), a.get("linkedin", ""), tip, "",
                         a.get("sehir", "Ankara"), a.get("ilce", "")]
        if not a.get("_tabloda"):
            satirlar.append(satir)
        if tip != "kurumsal" or not gonderim_acik:
            continue
        oto = SAGLIK if a["sektor"] in SAGLIK_SEKTOR else TANITIM
        gun = plan_gunu(yuk, adim, oto, bugun)
        if gun:
            kuyruk.append((a, oto, gun))

    # Gün içi saat dağıtımı: aynı güne düşenler 10:00-16:00 arasına eşit aralıkla
    gune_gore = collections.defaultdict(list)
    for item in kuyruk:
        gune_gore[item[2]].append(item)
    planli = []
    for gun, liste in sorted(gune_gore.items()):
        adim_dk = max(5, int((SAAT_BIT - SAAT_BAS) * 60 / max(1, len(liste))))
        for i, (a, oto, _) in enumerate(liste):
            t = dt.datetime.combine(gun, dt.time(SAAT_BAS), TR) + dt.timedelta(minutes=i * adim_dk)
            planli.append((a, oto, t))

    print(f"aday {len(adaylar)} | yeni {len(yeni)} | tabloya {len(satirlar)} | kuyruğa {len(planli)} "
          f"| incelemede {sum(1 for a in yeni if (a.get('tip') or 'kurumsal') != 'kurumsal')}")
    for gun, liste in sorted(gune_gore.items())[:12]:
        print(f"  {gun:%d.%m %a}: yeni ilk mail {len(liste):3} | öngörülen toplam {yuk[gun]:3} / tavan {tavan(gun)}")
    if kuru or not (satirlar or planli):
        return

    if satirlar:
        v.append(spreadsheetId=SID, range="Scanner!A1:N1", valueInputOption="RAW", insertDataOption="INSERT_ROWS",
             body={"values": satirlar}).execute()
    k.execute("select id, automation_id::text from email_automation_steps where automation_id in (%s,%s) and step_order=0",
              (TANITIM, SAGLIK))
    adim0 = {a: i for i, a in k.fetchall()}
    for a, oto, t in planli:
        custom = {"firma": a["firma"], "ilce": a.get("ilce", ""), "sehir": a.get("sehir", "Ankara"),
                  "sektor": a["sektor"], "hizmet": HIZMET.get(a["sektor"], "")}
        k.execute("""insert into email_contacts (user_id,email,source,custom,business_key,phone)
                     values (%s,%s,'sheets',%s,%s,%s) on conflict do nothing returning id""",
                  (UID, a["eposta"].lower(), json.dumps(custom, ensure_ascii=False), BK, a.get("telefon") or None))
        r = k.fetchone()
        if not r:
            continue
        k.execute("""insert into email_drip_queue (automation_id,step_id,user_id,contact_id,email,scheduled_at,status)
                     values (%s,%s,%s,%s,%s,%s,'pending')""", (oto, adim0[oto], UID, r[0], a["eposta"].lower(), t))
    c.commit()
    aktarildi |= {a["eposta"].lower() for a in yeni}
    json.dump(sorted(aktarildi), open(AKTARILDI, "w"))
    k.execute("select count(*) from email_drip_queue where user_id=%s and status='pending' and lower(email)=any(%s)",
              (UID, [a["eposta"].lower() for a, _, _ in planli]))
    print("GERİ OKUNAN kuyruk:", k.fetchone()[0], "/", len(planli))


if __name__ == "__main__":
    main()
