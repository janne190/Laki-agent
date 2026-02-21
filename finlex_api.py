import requests
from bs4 import BeautifulSoup
import json
import time

"""
Finlex API Client
=================

Tämä moduuli tarjoaa toiminnallisuuden Suomen lainsäädännön hakemiseen Finlexin avoimesta datasta (Open Data API).

Toiminnallisuudet:
------------------
1. Hakee ajantasaiset säädökset (konsolidoidut lait).
2. Tunnistaa ja lataa suomenkieliset XML-versiot laeista.
3. Tukee "Big Five" -verolakien automaattista tunnistusta.

Riippuvuudet:
-------------
- requests
- beautifulsoup4
"""

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

# "Big Five" -verolait (voit myöhemmin laajentaa tätä automaattisella haravoinnilla)
TAX_LAWS = {
    # Alkuperäiset "Big Five"
    "Tuloverolaki": {"year": "1992", "number": "1535"},
    "Elinkeinoverolaki": {"year": "1968", "number": "360"},
    "Arvonlisaverolaki": {"year": "1993", "number": "1501"},
    "Verotusmenettelylaki": {"year": "1995", "number": "1558"},
    "Perintoverolaki": {"year": "1940", "number": "378"},
    # v2-suunnitelman mukaiset lisäykset
    "Lahdeverolaki": {"year": "1995", "number": "1551"},
    "Konserniavustuslaki": {"year": "1986", "number": "825"},
    "Kiinteistoverolaki": {"year": "1992", "number": "654"},
    "Arvopaperimarkkinalaki": {"year": "2012", "number": "746"},
    # v3-lisäykset (kirjanpitosäännöt ja arvostamislaki)
    "Kirjanpitolaki": {"year": "1997", "number": "1336"},
    "Kirjanpitoasetus": {"year": "1997", "number": "1339"},
    "Varojen_arvostamislaki": {"year": "2005", "number": "1142"},
}

def get_finnish_uri(year: str, number: str) -> str | None:
    """
    Hakee oikean, ajantasaisen ja suomenkielisen URI-osoitteen Finlexin API:sta.

    Args:
        year (str): Säädöksen vuosiluku (esim. "1992").
        number (str): Säädöksen numero (esim. "1535").

    Returns:
        str | None: Finlex API:n URI-osoite (alkaa /akn/fi/...) tai None, jos ei löydy.
    """
    search_url = f"{BASE_API_URL}/akn/fi/act/statute-consolidated/list"
    params = {
        "format": "json",
        "documentNumber": number,
        "startYear": year,
        "endYear": year
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    if response.status_code == 200:
        for item in response.json():
            uri = item.get("akn_uri", "")
            if "/fin@" in uri: # Pakotetaan suomen kieli
                return uri
    return None

def fetch_and_parse_law(law_name: str, year: str, number: str) -> None:
    """
    Hakee ja käsittelee yksittäisen lain Finlexistä.

    Args:
        law_name (str): Lain nimi tulostusta varten (esim. "Tuloverolaki").
        year (str): Lain antovuosi.
        number (str): Lain säädösnumero.

    Returns:
        None: Tulostaa tilatietoja konsoliin, mutta ei palauta arvoa (tässä versiossa).
    """
    print(f"\nKäsitellään: {law_name} ({number}/{year})")
    
    # 1. Haetaan tarkka URI
    uri = get_finnish_uri(year, number)
    if not uri:
        print(f"  -> ❌ Suomenkielistä, ajantasaista XML:ää ei löytynyt API:sta.")
        return None

    download_url = f"{BASE_API_URL}{uri}" if not uri.startswith("http") else uri
    print(f"  -> ✅ Ladataan osoitteesta: {download_url}")
    
    # 2. Ladataan sisältö
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}
    response = requests.get(download_url, headers=headers)
    
    if response.status_code != 200:
        print(f"  -> ❌ Lataus epäonnistui (HTTP {response.status_code})")
        return None

    # 3. Jäsennetään XML (käytetään oikeita tageja: section ja paragraph)
    soup = BeautifulSoup(response.content, 'xml')
    
    law_data = {
        "laki": law_name,
        "vuosi": year,
        "numero": number,
        "pykalat": []
    }

    # Etsitään kaikki <section> -tagit (jotka vastaavat pykäliä)
    for section in soup.find_all('section'):
        # Pykälän numero (esim. <num>1 §</num>)
        num_tag = section.find('num', recursive=False)
        # Pykälän otsikko (esim. <heading>Soveltamisala</heading>)
        heading_tag = section.find('heading', recursive=False)
        
        pykala_num = num_tag.text.strip() if num_tag else ""
        pykala_heading = heading_tag.text.strip() if heading_tag else ""
        
        # Ohita sisäkkäiset sectionit (alikohdat) — käsitellään vain ylätason
        if section.find_parent('section'):
            continue
        
        # Kerätään pykälän sisältö: subsection, paragraph ja content/p -tagit
        content_texts = []
        # Haetaan kaikki <subsection>-, <paragraph>- ja <content>-elementit
        for child in section.find_all(['subsection', 'paragraph', 'content']):
            # Vain suorat p-tagit tästä elementistä
            for p_tag in child.find_all('p', recursive=False):
                p_text = p_tag.get_text(separator=" ", strip=True)
                if p_text and p_text not in content_texts:
                    content_texts.append(p_text)
                
        full_text = " ".join(content_texts).strip()
        
        # Vain pykälät, joissa on todellista sisältöä, tallennetaan tekoälylle
        if full_text:
            law_data["pykalat"].append({
                "pykala": f"{pykala_num} {pykala_heading}".strip(),
                "teksti": full_text,
                "lahdeviite": f"{law_name} ({number}/{year}), {pykala_num}"
            })

    print(f"  -> 🎯 Onnistui! Jäsennettiin {len(law_data['pykalat'])} aktiivista pykälää.")
    return law_data

def main():
    all_parsed_data = []
    
    print("--- Käynnistetään Master Harvester ---")
    for name, ids in TAX_LAWS.items():
        parsed_law = fetch_and_parse_law(name, ids["year"], ids["number"])
        if parsed_law and parsed_law["pykalat"]:
            all_parsed_data.append(parsed_law)
        time.sleep(1) # Kohtelias viive

    # Tallennetaan koko tulos yhtenäiseen JSON-tiedostoon
    with open("lakiagentti_tietokanta.json", "w", encoding="utf-8") as f:
        json.dump(all_parsed_data, f, ensure_ascii=False, indent=4)
        
    print(f"\n✅ VALMIS! Tietokanta tallennettu: 'lakiagentti_tietokanta.json'")
    print(f"Yhteensä ladattiin dataa {len(all_parsed_data)} laista.")

if __name__ == "__main__":
    main()