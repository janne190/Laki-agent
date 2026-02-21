import requests
from bs4 import BeautifulSoup
import json
import time

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def hae_paatosten_urit(alkuvuosi, loppuvuosi):
    print(f"1. Etsitään Verohallinnon päätökset vuosilta {alkuvuosi}-{loppuvuosi}...")
    
    search_url = f"{BASE_API_URL}/akn/fi/doc/authority-regulation/list"
    params = {
        "authority": "tax-administration", # Kohdistetaan haku vain Verohallintoon!
        "startYear": alkuvuosi,
        "endYear": loppuvuosi,
        "format": "json"
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    if response.status_code != 200:
        print("❌ Virhe listan haussa API:sta.")
        return []

    uris = []
    for item in response.json():
        uri = item.get("akn_uri", "")
        # Valitaan vain suomenkieliset versiot
        if "/fin@" in uri:
            uris.append(uri)
            
    print(f" -> Löytyi {len(uris)} kappaletta suomenkielisiä päätöksiä.")
    return uris

def lataa_ja_jasenna(uri):
    download_url = f"{BASE_API_URL}{uri}" if not uri.startswith("http") else uri
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}
    response = requests.get(download_url, headers=headers)
    
    if response.status_code != 200:
        return None
        
    soup = BeautifulSoup(response.content, 'xml')
    
    # Etsitään päätöksen virallinen nimi (yleensä <docTitle> tagissa)
    doc_title_tag = soup.find('docTitle')
    otsikko = doc_title_tag.text.strip() if doc_title_tag else "Verohallinnon päätös"
    
    paatos_data = {
        "laki": otsikko, # Tallennetaan nimellä "laki", jotta vektorikantamme logiikka ei hajoa
        "vuosi": uri.split("/")[-3], # Poimitaan vuosi suoraan URIsta
        "pykalat": []
    }
    
    # Määräyksissä pykälät ovat usein myös <section> tageja
    for section in soup.find_all('section'):
        heading_tag = section.find('heading', recursive=False)
        pykala_otsikko = heading_tag.text.strip() if heading_tag else "Säännös"
        
        content_texts = [p.get_text(separator=" ", strip=True) for p in section.find_all('paragraph')]
        full_text = " ".join(content_texts).strip()
        
        if full_text:
            paatos_data["pykalat"].append({
                "pykala": pykala_otsikko,
                "teksti": full_text,
                "lahdeviite": f"{otsikko}, {pykala_otsikko}"
            })
            
    return paatos_data

def main():
    # Keskitytään lähivuosiin, jotta saadaan tuoreet kilometrikorvaukset yms.
    # (Huom: Vuosi 2026 on kuluva vuosi, joten otetaan 2024-2026)
    uris = hae_paatosten_urit(2024, 2026)
    
    kaikki_paatokset = []
    print("\n2. Aloitetaan XML-dokumenttien lataaminen ja purkaminen...")
    
    for i, uri in enumerate(uris):
        print(f"Ladataan ({i+1}/{len(uris)}): {uri.split('/')[-1]}")
        data = lataa_ja_jasenna(uri)
        if data and data["pykalat"]:
            kaikki_paatokset.append(data)
        time.sleep(0.5)
        
    # Tallennetaan JSON-muotoon
    with open("verohallinnon_paatokset.json", "w", encoding="utf-8") as f:
        json.dump(kaikki_paatokset, f, ensure_ascii=False, indent=4)
        
    print(f"\n✅ VALMIS! Tallennettiin {len(kaikki_paatokset)} Verohallinnon päätöstä.")
    print("Tiedosto 'verohallinnon_paatokset.json' on nyt valmis lisättäväksi vektorikantaan.")

if __name__ == "__main__":
    main()