import requests
import json

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def etsi_kho_saadoksista(hakusana):
    print(f"\n🔍 Etsitään säädöksistä otsikolla: '{hakusana}'...")
    
    # Etsitään act/statute/list -rajapinnasta, josta löytyi aiemmatkin päätökset
    search_url = f"{BASE_API_URL}/akn/fi/act/statute/list"
    
    params = {
        "titleContains": hakusana, # Etsitään otsikosta sanaa KHO
        "format": "json",
        "limit": 10
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        print(f"✅ Löytyi {len(data)} osumaa!")
        for item in data:
            print(f"   - URI: {item.get('akn_uri')} (Status: {item.get('status')})")
    else:
        print(f"❌ Virhe: HTTP {response.status_code}")

if __name__ == "__main__":
    print("--- KHO-METSÄSTYS VAIHE 3 ---")
    # KHO:n päätökset alkavat usein lyhenteellä KHO
    etsi_kho_saadoksista("KHO")
    # Kokeillaan myös tyyppiä 'decision'
    print("\n🔍 Kokeillaan tyyppiä 'decision'...")
    search_url = f"{BASE_API_URL}/akn/fi/act/statute/list"
    params = {"typeStatute": "decision", "format": "json", "limit": 5}
    headers = {"User-Agent": "LakiAgentti/1.0"}
    res = requests.get(search_url, params=params, headers=headers)
    if res.status_code == 200:
        print(f"✅ Tyyppi 'decision' palautti {len(res.json())} dokumenttia.")