"""
Tehtävä 2: KHO:n verotusta koskevien ennakkopäätösten hakeminen.
Finlexin avoin data -API ei palauta KHO-päätöksiä, joten käytetään
Finlexin uuden verkkosivuston HTML-scrapingia.

Strategia:
1. Haetaan vuosilistaukset (2023-2026) ja poimitaan KHO-viitteet + asiasanat RSC-datasta.
2. Suodatetaan verotukseen liittyvät päätökset asiasanojen perusteella.
3. Ladataan yksittäiset päätössivut ja poimitaan tekstisisältö.
"""
import requests
from bs4 import BeautifulSoup
import json
import re
import time

FINLEX_BASE = "https://finlex.fi"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Asiasanat, joiden perusteella tunnistetaan veropäätökset
VERO_ASIASANAT = [
    "vero", "tulove", "perint", "osinko", "elinkeinotulo",
    "verotettav", "verotus", "arvonlisä", "kiinteistövero",
    "varainsiirto", "lahjavero", "luovutusvoitto", "matkakulut",
    "peitelty osingonjako", "veronkorotus", "vähennys",
    "vähennysoikeus", "ennakkoperintä", "verovapaa",
]

VUODET = [2023, 2024, 2025, 2026]


def hae_vuoden_veropaatokset(vuosi: int) -> list[str]:
    """
    Hakee yhden vuoden KHO-ennakkopäätösten linkit Finlexin verkkosivuilta.
    
    Skannaa vuosikohtaisen listaussivun ja poimii verotukseen liittyvät päätökset
    käyttämällä etukäteen määriteltyjä hakusanoja (VERO_ASIASANAT).

    Args:
        vuosi (int): Hakuvuosi (esim. 2024).

    Returns:
        list[str]: Lista verotukseen liittyvistä KHO-päätösten URL-linkeistä.
                   Linkit ovat relatiivisia (esim. "/fi/oikeuskaytanto/...").
    """
    url = f"{FINLEX_BASE}/fi/oikeuskaytanto/korkein-hallinto-oikeus/ennakkopaatokset/{vuosi}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"  Virhe vuoden {vuosi} haussa: HTTP {r.status_code}")
            return []
    except requests.RequestException as e:
        print(f"  Virhe vuoden {vuosi} haussa: {e}")
        return []

    text = r.text

    # Poimitaan kaikki KHO-viitteet ja niihin liittyvät linkit
    link_pattern = re.compile(
        r'/fi/oikeuskaytanto/korkein-hallinto-oikeus/ennakkopaatokset/(\d{4})/(\d+)'
    )
    kho_ref_pattern = re.compile(r'KHO:\d{4}:\d+')

    kaikki_linkit = list(set(link_pattern.findall(text)))

    # Käydään jokainen päätös läpi ja tarkistetaan löytyykö verotukseen liittyvä
    # asiasana sen lähikontekstista RSC-datassa
    kho_refs = kho_ref_pattern.findall(text)
    parts = re.split(r'(KHO:\d{4}:\d+)', text)

    vero_numerot = set()
    for i in range(1, len(parts) - 1, 2):
        ref = parts[i]
        konteksti = parts[i + 1][:2000].lower()
        if any(sana in konteksti for sana in VERO_ASIASANAT):
            # Poimitaan numero viitteestä
            m = re.match(r'KHO:(\d{4}):(\d+)', ref)
            if m and int(m.group(1)) == vuosi:
                vero_numerot.add(int(m.group(2)))

    tulokset = []
    for v, n in kaikki_linkit:
        if int(v) == vuosi and int(n) in vero_numerot:
            tulokset.append({
                "vuosi": int(v),
                "numero": int(n),
                "viite": f"KHO:{v}:{n}",
                "polku": f"/fi/oikeuskaytanto/korkein-hallinto-oikeus/ennakkopaatokset/{v}/{n}",
            })

    return tulokset


def lataa_paatoksen_sisalto(paatos):
    """Lataa yksittäisen KHO-päätöksen sisällön Finlexin sivulta."""
    url = f"{FINLEX_BASE}{paatos['polku']}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            return None
    except requests.RequestException:
        return None

    text = r.text

    # Poimitaan otsikko title-tagista
    soup = BeautifulSoup(r.content, "html.parser")
    title_tag = soup.find("title")
    otsikko = title_tag.text.split("|")[0].strip() if title_tag else paatos["viite"]

    # Poimitaan asiasanat (keyword chips) RSC-datasta
    # Ne esiintyvät chip-divien children-attribuuteissa
    asiasanat = []
    chip_areas = re.findall(r'keywordChips[^}]*\}(.*?)(?:styles_|$)', text[:50000], re.DOTALL)
    for area in chip_areas:
        words = re.findall(r'"children":"([^"]+)"', area[:3000])
        asiasanat.extend(words)
    # Fallback: etsi chip-muotoisia tekstejä
    if not asiasanat:
        asiasanat = re.findall(r'chip[^}]*?children":"([^"]{3,80})"', text[:50000])

    # Poimitaan päätöksen tekstisisältö
    # RSC-datassa teksti on numeroiduissa kappaleissa: (1), (2), jne.
    numbered_paras = re.findall(r'\(\d+\)\s+[A-ZÄÖÜ][^"]{20,}', text)

    # Poimitaan myös muut pitkät suomenkieliset tekstit
    long_strings = re.findall(r'"([^"]{80,})"', text)
    finnish_markers = ["mukaan", "lain", "hallinto", "verotus", "asian", "katsot",
                       "päätös", "valitus", "sovellettav", "säännö"]
    legal_texts = []
    for s in long_strings:
        s_lower = s.lower()
        if sum(1 for m in finnish_markers if m in s_lower) >= 2:
            # Siistitään RSC-enkoodaus
            clean = s.replace("\\n", " ").replace("\\t", " ")
            clean = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), clean)
            if clean not in legal_texts:
                legal_texts.append(clean)

    # Yhdistetään numeroidut kappaleet
    full_text = " ".join(numbered_paras)

    # Jos numeroidut kappaleet ovat tyhjiä/vähäisiä, käytetään legal_texts
    if len(full_text) < 200 and legal_texts:
        full_text = " ".join(legal_texts)

    if len(full_text) < 50:
        return None

    return {
        "lahdeviite": paatos["viite"],
        "otsikko": otsikko,
        "asiasanat": asiasanat[:10],
        "teksti": full_text[:15000],
        "tyyppi": "KHO-ennakkopäätös",
    }


def main():
    print("=" * 60)
    print("KHO:N VEROENNAKKOPÄÄTÖSTEN HAKEMINEN (2023-2026)")
    print("=" * 60)

    # Vaihe 1: Kerätään verotukseen liittyvät päätökset vuosilistauksilta
    kaikki_paatokset = []
    for vuosi in VUODET:
        print(f"\nHaetaan vuosi {vuosi}...")
        paatokset = hae_vuoden_veropaatokset(vuosi)
        kaikki_paatokset.extend(paatokset)
        print(f"  -> {len(paatokset)} verotukseen liittyvää päätöstä")
        time.sleep(1)

    print(f"\nYhteensä {len(kaikki_paatokset)} veropäätöstä löydetty.")

    # Vaihe 2: Ladataan päätösten sisällöt
    kaikki_data = []
    for i, paatos in enumerate(kaikki_paatokset, 1):
        print(f"Ladataan ({i}/{len(kaikki_paatokset)}): {paatos['viite']}...")
        data = lataa_paatoksen_sisalto(paatos)
        if data:
            kaikki_data.append(data)
            print(f"  -> OK ({len(data['teksti'])} merkkiä)")
        else:
            print(f"  -> Ohitettu (ei sisältöä)")
        time.sleep(1.5)

    # Vaihe 3: Tallennetaan JSON
    with open("kho_paatokset.json", "w", encoding="utf-8") as f:
        json.dump(kaikki_data, f, ensure_ascii=False, indent=2)

    print(f"\nVALMIS! Tallennettiin {len(kaikki_data)} KHO-päätöstä -> kho_paatokset.json")


if __name__ == "__main__":
    main()
