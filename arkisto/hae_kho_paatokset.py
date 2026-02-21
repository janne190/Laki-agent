import requests
from bs4 import BeautifulSoup
import json
import time

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def hae_kho_paatokset(hakusana):
    print(f"🔍 Etsitään KHO-päätöksiä asiasanalla: '{hakusana}'...")
    search_url = f"{BASE_API_URL}/akn/fi/judgment/kho/list" # KHO-tunniste
    params = {
        "keyword": hakusana,
        "format": "json"
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    if response.status_code == 200:
        return [item.get("akn_uri") for item in response.json() if "/fin@" in item.get("akn_uri", "")]
    return []

def lataa_kho_xml(uri):
    download_url = f"{BASE_API_URL}{uri}" if not uri.startswith("http") else uri
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}
    response = requests.get(download_url, headers=headers)
    
    if response.status_code != 200:
        return None
        
    soup = BeautifulSoup(response.content, 'xml')
    
    # Etsitään päätöksen tunniste (Esim. KHO:2024:12)
    doc_number = soup.find('docNumber')
    otsikko = doc_number.text.strip() if doc_number else "KHO-päätös"
    
    # KHO-päätöksissä teksti on usein p-tageissa
    content_texts = [p.get_text(separator=" ", strip=True) for p in soup.find_all('p')]
    full_text = " ".join(content_texts).strip()
    
    return {
        "lahdeviite": otsikko,
        "teksti": full_text[:5000] # Rajataan pituutta vektorointia varten
    }

def main():
    asiasanat = ["tuloverotus", "arvonlisäverotus"]
    kaikki_kho_data = []
    
    for sana in asiasanat:
        urit = hae_kho_paatokset(sana)
        for uri in urit[:10]: # Otetaan aluksi 10 tuoreinta per asiasana
            print(f"  -> Ladataan KHO: {uri.split('/')[-1]}")
            data = lataa_kho_xml(uri)
            if data:
                kaikki_kho_data.append(data)
            time.sleep(0.5)
            
    with open("kho_paatokset.json", "w", encoding="utf-8") as f:
        json.dump(kaikki_kho_data, f, ensure_ascii=False, indent=4)
        
    print(f"\n✅ VALMIS! Tallennettiin {len(kaikki_kho_data)} KHO-päätöstä.")

if __name__ == "__main__":
    main()