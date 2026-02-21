"""
Verohallinnon syventävien vero-ohjeiden skräppäys.
Hakee ohjeet kolmesta kategoriasta:
  1. Yritysverotus (Elinkeinoverotus + yritysjärjestelyt)
  2. Arvonlisäverotus
  3. Henkilöasiakkaan tuloverotus
Lähde: https://www.vero.fi/syventavat-vero-ohjeet/
"""
import requests
from bs4 import BeautifulSoup
import json
import re
import time
from urllib.parse import unquote

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
SITEMAP_URL = "https://www.vero.fi/sitemap.xml"
BASE_URL = "https://www.vero.fi"

# Avainsanat kategorisointia varten (tarkistetaan otsikosta JA URL-slugista)
KATEGORIAT = {
    "Yritysverotus": {
        "url_sanat": [
            "elinkein", "osakeyhtio", "osakeyhti", "osinko", "peitelty",
            "yritysjärjest", "yritysjarjest", "sulautum", "jakautum", "osakevaihto",
            "liiketoimintasiirto", "konserniavustus", "konserniverokeskus",
            "siirtohinnoittelu", "toimintamuodon-muutos", "yhtion-purk",
            "liikkeen", "ammatinharjoitt", "avoin-yhtio", "kommandiittiyhtio",
            "yhtym", "maatila", "elinkeinotulo", "elinkeinovero",
            "yritys", "liiketoiminta", "tulolaht", "tulolahde",
            "tyohuonevahennys", "yrittaj", "paaomanpalautus",
            "osakkeen-matemaattinen", "osakkeen_matemaattinen",
            "nettovarallisuus", "verotusyhtym",
            "eva", # EVL
        ],
        "otsikko_sanat": [
            "elinkeinoverotus", "elinkeinotulo", "elinkeinoverolaki",
            "osakeyhtiö", "osinko", "peitelty osinko",
            "yritysjärjestely", "sulautuminen", "jakautuminen", "osakevaihto",
            "liiketoimintasiirto", "konserniavustus", "siirtohinnoittelu",
            "toimintamuodon muutos", "yhtiön purkautuminen",
            "liikkeen", "ammatinharjoittaja", "avoin yhtiö", "kommandiittiyhtiö",
            "yhtymä", "yritys", "tulolähde", "yrittäjä",
            "pääomanpalautus", "nettovarallisuus",
            "liikeomaisuus", "käyttöomaisuus", "vaihto-omaisuus",
            "poisto", "hankintameno",
        ],
    },
    "Arvonlisäverotus": {
        "url_sanat": [
            "arvonlisavero", "arvonlis%c3%a4vero", "arvonlisävero",
            "alv", "yhteisomyynti", "yhteisohankinta",
            "marginaaliverotus", "rakentamispalvel",
            "vahennysoi", "palautus",  # ALV-kontekstissa
            "kiinteistoinvestoin", "arvonlisaverollis",
            "arvonlisaverovelvoll", "arvonlisaveroton",
            "arvonlisaverotunnist",
        ],
        "otsikko_sanat": [
            "arvonlisävero", "arvonlisäverotus", "arvonlisäverollinen",
            "arvonlisäveroton", "arvonlisäverovelvollinen",
            "alv", "yhteisömyynti", "yhteisöhankinta",
            "marginaaliverotus", "rakentamispalvelu",
            "vähennysoikeus arvonlisäver",
        ],
    },
    "Henkilöasiakkaan tuloverotus": {
        "url_sanat": [
            "ansiotulo", "palkkatulo", "luontoisetu", "matkakulut",
            "asuntolaina", "kotitalousvahennys", "kotitalousv%c3%a4hennys",
            "tulonhankkimisvahennys", "tulonhankkimisv%c3%a4hennys",
            "tyomatkakul", "ty%c3%b6matkakul",
            "palkka", "veronalainen",
            "apuraho", "stipend", "tunnustuspalkinto",
            "luovutusvoitto", "myyntivoitto",
            "asunto-ja-kiinteisto", "asunto_ja_kiinteisto",
            "vapaaehtoinen-elakevakuutus", "ps-sopimus",
            "korkovahennys", "opintolainavahennys",
            "tyokorvau", "ty%c3%b6korvau",
            "verokortit", "veroilmoitus",
            "vuokratulo", "metsavahennys",
            "lahdevero",  # tuloverokontekstissa
            "henkilovero", "henkilöverotus",
            "elatusapu", "invalidivahennys",
            "ulkomaan-tyotulo",
        ],
        "otsikko_sanat": [
            "ansiotulo", "palkkatulo", "luontoisetu", "matkakulut",
            "asuntolaina", "kotitalousvähennys",
            "tulonhankkimisvähennys", "asunnon myynti",
            "työmatkakulu", "veronalainen tulo",
            "apuraha", "stipendi",
            "luovutusvoitto", "myyntivoitto",
            "vuokratulo", "vapaaehtoinen eläkevakuutus",
            "työkorvaus", "verovapaa",
            "henkilöverotus", "tuloverotus",
            "lähdevero", "elatusapu",
            "ulkomaan työtulo", "ulkomaantulo",
            "metsävähennys", "opintolainavähennys",
            "veronalainen etu",
        ],
    },
}

# Ohjeet jotka EI haluta (liian yleisiä / muita veroaloja)
OHITA_SANAT = [
    "autovero", "valmistevero", "jatevero", "jätevero",
    "vakuutusmaksuvero", "apteekkivero", "tonnistovero",
    "metsaverotus",  # oma kategoriansa
    "maatalousverotus",  # oma kategoriansa
    "kiinteistövero", "kiinteistovero",  # oma kategoriansa
    "perintovero", "perintövero", "lahjavero",  # oma kategoriansa
    "varainsiirtovero",  # oma kategoriansa
    "ahvenanmaa", "samegielat",
]


def hae_sitemap_urlit():
    """Hakee kaikki syventävät vero-ohjeet -linkit sitemapista."""
    print("Haetaan sitemap...")
    r = requests.get(SITEMAP_URL, headers=HEADERS, timeout=20)
    urls = re.findall(
        r"<loc>(https://www\.vero\.fi/syventavat-vero-ohjeet/ohje-hakusivu/[^<]+)</loc>",
        r.text,
    )
    # Suodatetaan pois koontisivut ja hakusivu itse
    urls = [
        u for u in urls
        if "0koontisivu" not in u
        and "koontisivu" not in u
        and u != "https://www.vero.fi/syventavat-vero-ohjeet/ohje-hakusivu/"
    ]
    print(f"  Löydettiin {len(urls)} ohje-sivua sitemapista.")
    return urls


def luokittele_url(url):
    """Palauttaa kategorian URL-slugin perusteella tai None."""
    url_lower = unquote(url).lower()

    # Tarkista ohitettavat ensin
    for sana in OHITA_SANAT:
        if sana in url_lower:
            return None

    for kategoria, avainsanat in KATEGORIAT.items():
        for sana in avainsanat["url_sanat"]:
            if sana in url_lower:
                return kategoria
    return None


def luokittele_otsikko(otsikko, url):
    """Palauttaa kategorian otsikon perusteella tai None."""
    otsikko_lower = otsikko.lower()
    url_lower = unquote(url).lower()

    # Tarkista ohitettavat ensin
    for sana in OHITA_SANAT:
        if sana in otsikko_lower or sana in url_lower:
            return None

    for kategoria, avainsanat in KATEGORIAT.items():
        for sana in avainsanat["otsikko_sanat"]:
            if sana in otsikko_lower:
                return kategoria
    return None


def lataa_ohje(url):
    """Lataa yksittäisen ohjeen sisällön."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        if r.status_code != 200:
            return None
    except requests.RequestException as e:
        print(f"    Virhe: {e}")
        return None

    # Pakotetaan UTF-8
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")

    # Otsikko
    title_tag = soup.find("title")
    otsikko = title_tag.text.replace("- vero.fi", "").strip() if title_tag else ""

    # H1 (usein muodossa "OtsikkoSyventävä vero-ohje")
    h1 = soup.find("h1")
    if h1:
        h1_text = h1.get_text(strip=True)
        h1_text = h1_text.replace("Syventävä vero-ohje", "").strip()
        if h1_text:
            otsikko = h1_text

    # Poimintaan pääsisältö (main tai article tai body)
    main = soup.find("main") or soup.find("article") or soup.body

    if not main:
        return None

    # Sisällysluettelo
    sisallys = []
    for heading in main.find_all(["h2", "h3"]):
        text = heading.get_text(strip=True)
        if text and len(text) > 2:
            level = "h2" if heading.name == "h2" else "  h3"
            sisallys.append(f"{level}: {text}")

    # Tekstisisältö
    tekstit = []
    for el in main.find_all(["h2", "h3", "p", "li"]):
        text = el.get_text(separator=" ", strip=True)
        if text and len(text) > 5:
            # Lisää otsikkotason merkintä
            if el.name in ("h2", "h3"):
                tekstit.append(f"\n## {text}\n")
            else:
                tekstit.append(text)

    full_text = "\n".join(tekstit).strip()

    # Poista "Huomio alkaa." / "Huomio päättyy" -merkinnät
    full_text = full_text.replace("Huomio alkaa.", "").replace("Huomio päättyy", "")
    full_text = re.sub(r"\n{3,}", "\n\n", full_text)

    if len(full_text) < 100:
        return None

    # Diaarinumero / päivämäärä
    diaarinumero = ""
    for p in soup.find_all("p"):
        t = p.get_text(strip=True)
        if re.match(r"VH/\d+/", t):
            diaarinumero = t
            break

    return {
        "otsikko": otsikko,
        "diaarinumero": diaarinumero,
        "sisallysluettelo": sisallys,
        "teksti": full_text[:20000],
        "url": url,
    }


def main():
    print("=" * 60)
    print("VEROHALLINNON SYVENTÄVIEN VERO-OHJEIDEN HAKEMINEN")
    print("=" * 60)

    # 1. Haetaan kaikki ohje-URLit sitemapista
    kaikki_urlit = hae_sitemap_urlit()

    # 2. Esikategorisoidaan URL-slugien perusteella
    print("\n1. Esikategorisoidaan URL-slugien perusteella...")
    kategorisoidut = {}
    ei_kategorioitu = []

    for url in kaikki_urlit:
        kat = luokittele_url(url)
        if kat:
            kategorisoidut.setdefault(kat, []).append(url)
        else:
            ei_kategorioitu.append(url)

    for kat, urls in kategorisoidut.items():
        print(f"  {kat}: {len(urls)} ohjetta (URL-perusteinen)")
    print(f"  Ei kategorioitu: {len(ei_kategorioitu)}")

    # 3. Haetaan kategorioimattomien otsikot nopeasti luokittelua varten
    print(f"\n2. Tarkistetaan {len(ei_kategorioitu)} kategorisoimattoman otsikot...")
    lisaa_loydetty = 0
    for i, url in enumerate(ei_kategorioitu):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                r.encoding = "utf-8"
                # Poimitaan vain title-tagi nopeasti
                title_match = re.search(r"<title>([^<]+)</title>", r.text)
                if title_match:
                    otsikko = title_match.group(1).replace("- vero.fi", "").strip()
                    kat = luokittele_otsikko(otsikko, url)
                    if kat:
                        kategorisoidut.setdefault(kat, []).append(url)
                        lisaa_loydetty += 1
        except requests.RequestException:
            pass
        if (i + 1) % 50 == 0:
            print(f"    Tarkistettu {i + 1}/{len(ei_kategorioitu)}...")
        time.sleep(0.3)

    print(f"  Otsikkojen perusteella löytyi {lisaa_loydetty} lisää.")
    for kat, urls in kategorisoidut.items():
        print(f"  {kat}: {len(urls)} ohjetta (yhteensä)")

    # 4. Ladataan ohjeiden sisällöt
    print("\n3. Ladataan ohjeiden sisällöt...")
    kaikki_ohjeet = []

    for kategoria, urls in sorted(kategorisoidut.items()):
        print(f"\n  --- {kategoria} ({len(urls)} ohjetta) ---")
        for i, url in enumerate(urls, 1):
            print(f"  ({i}/{len(urls)}) {url.split('/')[-2][:50]}...", end=" ")
            data = lataa_ohje(url)
            if data:
                data["kategoria"] = kategoria
                data["tyyppi"] = "Verohallinnon ohje"
                kaikki_ohjeet.append(data)
                print(f"OK ({len(data['teksti'])} merkkiä)")
            else:
                print("Ohitettu")
            time.sleep(0.5)

    # 5. Tallennetaan JSON
    print(f"\n4. Tallennetaan {len(kaikki_ohjeet)} ohjetta JSON-tiedostoon...")
    with open("vero_ohjeet.json", "w", encoding="utf-8") as f:
        json.dump(kaikki_ohjeet, f, ensure_ascii=False, indent=2)

    # Yhteenveto
    print("\n" + "=" * 60)
    print("VALMIS!")
    print("=" * 60)
    for kat in KATEGORIAT:
        count = sum(1 for o in kaikki_ohjeet if o["kategoria"] == kat)
        print(f"  {kat}: {count} ohjetta")
    print(f"  Yhteensä: {len(kaikki_ohjeet)} ohjetta -> vero_ohjeet.json")


if __name__ == "__main__":
    main()
