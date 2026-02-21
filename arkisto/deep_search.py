import requests
import json

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def api_haku(polku, otsikko=None, avainsana=None, tyyppi=None):
    print(f"\n--- Haku polusta: {polku} ---")
    url = f"{BASE_API_URL}/{polku}/list"
    
    params = {"format": "json", "limit": 10}
    if otsikko: params["titleContains"] = otsikko
    if avainsana: params["keyword"] = [avainsana] # API odottaa taulukkoa
    if tyyppi: params["typeStatute"] = tyyppi
    
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    try:
        response = requests.get(url, params=params, headers=headers)
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Löytyi {len(data)} osumaa.")
            for item in data[:3]: # Näytetään vain 3 ensimmäistä
                print(f"   - {item.get('akn_uri')}")
            return data
        else:
            print(f"❌ Virhe {response.status_code}")
    except Exception as e:
        print(f"❌ Virhe: {e}")
    return []

def main():
    # 1. Etsitään hallituksen esityksiä (HE), jotka liittyvät veroihin
    api_haku("akn/fi/doc/government-proposal", otsikko="tuloverolaki")
    
    # 2. Etsitään KHO-päätöksiä avainsanalla (kokeillaan eri polkuja)
    # Kokeillaan säädöksiä avainsanalla 'Korkein hallinto-oikeus'
    api_haku("akn/fi/act/statute", avainsana="Korkein hallinto-oikeus")
    
    # 3. Kokeillaan josko KHO löytyisikin 'doc' -polun alta
    api_haku("akn/fi/doc/authority-regulation", avainsana="vero")

if __name__ == "__main__":
    main()