"""
Tehtävä 1: Hallituksen esitysten (HE) hakeminen Finlexin avoimesta datasta.
Hakee verotukseen liittyvät HE:t vuosilta 2023-2026 ja tallentaa JSON-tiedostoon.
"""
import requests
from bs4 import BeautifulSoup
import json
import time

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"
HEADERS_JSON = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
HEADERS_XML = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}

# Hakusanat, joilla löydetään verotukseen liittyvät HE:t
HAKUSANAT = [
    "tulovero",
    "arvonlisävero",
    "elinkeinovero",
    "perintövero",
    "varainsiirtovero",
    "valmistevero",
    "verotus",
    "veromenettelylaki",
    "ennakkoperintä",
    "kiinteistövero",
]


def hae_he_urit(hakusana: str, alkuvuosi: int = 2023, loppuvuosi: int = 2026) -> list[str]:
    """
    Hakee Hallituksen esitysten (HE) URI-tunnisteet Finlexin API:sta hakusanan ja aikavälin perusteella.

    Args:
        hakusana (str): Hakutermi, jota etsitään esityksen otsikosta (esim. "tulovero").
        alkuvuosi (int, optional): Haun alkuvuosi. Oletus: 2023.
        loppuvuosi (int, optional): Haun loppuvuosi. Oletus: 2026.

    Returns:
        list[str]: Lista Finlex API:n URI-tunnisteista (esim. "/akn/fi/doc/...").
                   Palauttaa tyhjän listan, jos haku epäonnistuu.
    """
    url = f"{BASE_API_URL}/akn/fi/doc/government-proposal/list"
    params = {
        "format": "json",
        "titleContains": hakusana,
        "startYear": str(alkuvuosi),
        "endYear": str(loppuvuosi),
    }
    try:
        r = requests.get(url, params=params, headers=HEADERS_JSON, timeout=20)
        if r.status_code == 200:
            return [item.get("akn_uri", "") for item in r.json() if item.get("akn_uri")]
    except requests.RequestException as e:
        print(f"  Virhe haussa '{hakusana}': {e}")
    return []


def lataa_he_sisalto(uri: str) -> dict | None:
    """
    Lataa ja jäsentää yksittäisen HE-dokumentin XML-sisällön Finlexistä.

    Hakee dokumentin tekstisisällön title- ja content-elementeistä.

    Args:
        uri (str): Dokumentin Finlex URI (esim. "/akn/fi/doc/he/2024/10").

    Returns:
        dict | None: Sanakirja, joka sisältää:
                     - 'otsikko': HE:n otsikko.
                     - 'teksti': HE:n kokoteksti.
                     - 'uri': Alkuperäinen URI.
                     Palauttaa None, jos lataus epäonnistuu.
    """
    # URI on jo täydellinen URL Finlexin API:ssa
    download_url = uri if uri.startswith("http") else f"{BASE_API_URL}{uri}"

    try:
        r = requests.get(download_url, headers=HEADERS_XML, timeout=30)
        if r.status_code != 200:
            return None
    except requests.RequestException:
        return None

    soup = BeautifulSoup(r.content, "xml")

    # Otsikko
    doc_title = soup.find("docTitle")
    otsikko = doc_title.text.strip() if doc_title else "Hallituksen esitys"

    # Muodostetaan lähdeviite HE-numerosta (URI:sta)
    # URI-muoto: .../government-proposal/VUOSI/NUMERO/fin@
    parts = uri.rstrip("/").replace("/fin@", "").split("/")
    try:
        vuosi = parts[-2]
        numero = parts[-1]
        lahdeviite = f"HE {numero}/{vuosi}"
    except (IndexError, ValueError):
        lahdeviite = otsikko

    # Kerätään tekstisisältö p-tageista
    paragraphs = [p.get_text(separator=" ", strip=True) for p in soup.find_all("p")]
    full_text = " ".join(paragraphs).strip()

    if not full_text:
        return None

    return {
        "lahdeviite": lahdeviite,
        "otsikko": otsikko,
        "teksti": full_text[:15000],
        "tyyppi": "Hallituksen esitys",
    }


def main():
    print("=" * 60)
    print("HALLITUKSEN ESITYSTEN HAKEMINEN (2023-2026)")
    print("=" * 60)

    kaikki_urit = set()

    # Vaihe 1: Kerätään kaikki uniikit URI:t eri hakusanoilla
    for hakusana in HAKUSANAT:
        print(f"Haetaan hakusanalla: '{hakusana}'...")
        urit = hae_he_urit(hakusana)
        uutta = len(urit) - len(kaikki_urit & set(urit))
        kaikki_urit.update(urit)
        print(f"  -> {len(urit)} osumaa ({uutta} uutta)")
        time.sleep(0.5)

    print(f"\nYhteensä {len(kaikki_urit)} uniikkia HE-dokumenttia löydetty.")

    # Vaihe 2: Ladataan sisällöt
    kaikki_he = []
    urit_lista = sorted(kaikki_urit, reverse=True)

    for i, uri in enumerate(urit_lista, 1):
        print(f"Ladataan ({i}/{len(urit_lista)}): {uri.split('/')[-3]}/{uri.split('/')[-2]}...")
        data = lataa_he_sisalto(uri)
        if data:
            kaikki_he.append(data)
            print(f"  -> OK: {data['lahdeviite']} ({len(data['teksti'])} merkkiä)")
        else:
            print(f"  -> Ohitettu (ei sisältöä)")
        time.sleep(1)

    # Vaihe 3: Tallennetaan JSON
    with open("hallituksen_esitykset.json", "w", encoding="utf-8") as f:
        json.dump(kaikki_he, f, ensure_ascii=False, indent=2)

    print(f"\nVALMIS! Tallennettiin {len(kaikki_he)} hallituksen esitystä -> hallituksen_esitykset.json")


if __name__ == "__main__":
    main()
