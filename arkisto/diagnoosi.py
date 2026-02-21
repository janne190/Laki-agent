import requests
import json

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def etsi_saadoskokoelmasta(hakusana):
    print(f"\nEtsitään säädöksistä otsikolla: '{hakusana}'...")
    
    # Etsitään 'statute' (alkuperäiset säädökset) rajapinnasta, 
    # koska nämä annetaan yleensä joka vuosi uusina päätöksinä
    search_url = f"{BASE_API_URL}/akn/fi/act/statute/list"
    
    params = {
        "titleContains": hakusana,
        "format": "json"
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        print(f"=> Löytyi {len(data)} osumaa!")
        
        # Tulostetaan 5 tuoreinta/ensimmäistä URI-osoitetta
        for i in range(min(5, len(data))):
            uri = data[i].get("akn_uri", "")
            # Finlexin URIt ovat usein muotoa .../vuosi/numero/...
            print(f"   - {uri}")
    else:
        print(f"❌ Virhe API-kutsussa: HTTP {response.status_code}")

if __name__ == "__main__":
    print("--- FINLEX API - METSÄSTYS: VAIHE 2 ---")
    # Kokeillaan kahta tärkeintä avainsanaa
    etsi_saadoskokoelmasta("matkakustannusten")
    etsi_saadoskokoelmasta("luontoisetujen")