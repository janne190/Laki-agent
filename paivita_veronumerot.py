import requests
from bs4 import BeautifulSoup
import chromadb
from chromadb.utils import embedding_functions
import time

"""
Verohallinnon päätösten harvester
=================================

Tämä skripti hakee Verohallinnon antamat päätökset ja ohjeet Finlexistä.

Toiminallisuudet:
1. Hakee päätökset hakusanoilla ja vuosiluvuilla.
2. Jäsentää XML-muotoisen sisällön ja erottelee pykälät.
3. Vektorisoi ja tallentaa päätökset suoraan ChromaDB-tietokantaan.

Käyttö:
- Aja itsenäisesti terminaalissa: 'python paivita_veronumerot.py'
"""

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"

def hae_tuoreet_paatokset(hakusana: str, vuodesta: int) -> list[str]:
    """
    Hakee Finlexin API:sta säädösten URIt hakusanan ja alkuvuoden perusteella.

    Args:
        hakusana (str): Säädöksen nimeen kohdistuva haku (esim. "Verohallinnon päätös").
        vuodesta (int): Alkuvuosi, josta eteenpäin haetaan.

    Returns:
        list[str]: Lista löytyneistä suomenkielisistä säädösten URI-osoitteista.
    """
    print(f"🔍 Etsitään säädöksiä sanalla '{hakusana}' (alkaen vuodesta {vuodesta})...")
    search_url = f"{BASE_API_URL}/akn/fi/act/statute/list"
    params = {
        "titleContains": hakusana,
        "startYear": vuodesta,
        "format": "json"
    }
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
    
    response = requests.get(search_url, params=params, headers=headers)
    uris = []
    if response.status_code == 200:
        for item in response.json():
            uri = item.get("akn_uri", "")
            if "/fin@" in uri: # Pakotetaan suomen kieli
                uris.append(uri)
    return uris

def parse_xml(uri: str) -> list[dict]:
    """
    Lataa ja jäsentää säädöksen XML-sisällön pykälätasolla.

    Erottelee säädöksestä yksittäiset pykälät, niiden numerot ja otsikot.
    
    Args:
        uri (str): Säädöksen Finlex URI.

    Returns:
        list[dict]: Lista sanakirjoja, joissa avaimet 'pykala', 'otsikko' ja 'teksti'.
                    Palauttaa tyhjän listan virhetilanteessa.
    """
    download_url = f"{BASE_API_URL}{uri}" if not uri.startswith("http") else uri
    headers = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}
    response = requests.get(download_url, headers=headers)
    
    if response.status_code != 200: 
        return []
        
    soup = BeautifulSoup(response.content, 'xml')
    
    # Etsitään päätöksen virallinen nimi (Esim. "Verohallinnon päätös verovapaista matkakustannusten korvauksista vuonna 2025")
    doc_title = soup.find('docTitle')
    otsikko = doc_title.text.strip() if doc_title else f"Verohallinnon päätös ({uri.split('/')[-3]}/{uri.split('/')[-4]})"
    
    pykalat = []
    # Alkuperäissäädöksissä pykälät voivat olla <section> tai <article> -tageissa
    for section in soup.find_all(['section', 'article']):
        num_tag = section.find('num', recursive=False)
        heading_tag = section.find('heading', recursive=False)
        
        p_num = num_tag.text.strip() if num_tag else ""
        p_head = heading_tag.text.strip() if heading_tag else ""
        
        content_texts = [p.get_text(separator=" ", strip=True) for p in section.find_all('paragraph')]
        full_text = " ".join(content_texts).strip()
        
        if full_text:
            pykalat.append({
                "lahdeviite": f"{otsikko}, {p_num} {p_head}".strip(),
                "teksti": full_text
            })
    return pykalat

def main():
    avainsanat = ["matkakustannusten", "luontoisetujen"]
    kaikki_pykalat = []
    
    # 1. Ladataan ja jäsennetään data
    for sana in avainsanat:
        urit = hae_tuoreet_paatokset(sana, 2024) # Haetaan 2024 ja uudemmat (koskee verovuosia 2024-2025+)
        for uri in urit:
            print(f"  -> Ladataan sisältö: {uri.split('/')[-3]}/{uri.split('/')[-4]}")
            pykalat = parse_xml(uri)
            kaikki_pykalat.extend(pykalat)
            time.sleep(0.5)
            
    if not kaikki_pykalat:
        print("❌ Ei löytynyt tallennettavaa dataa.")
        return

    # 2. Syötetään data suoraan olemassa olevaan tekoälyn muistiin!
    print(f"\n🚀 Muutetaan {len(kaikki_pykalat)} uutta numero-pykälää vektoreiksi...")
    
    chroma_client = chromadb.PersistentClient(path="./vektorikanta_db")
    multi_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="paraphrase-multilingual-MiniLM-L12-v2"
    )
    collection = chroma_client.get_collection(
        name="suomen_verolait_monikielinen", 
        embedding_function=multi_ef
    )
    
    # Katsotaan, montako dokumenttia kannassa on valmiiksi, jotta annetaan uusille uniikit ID:t
    existing_count = collection.count()
    
    documents = []
    metadatas = []
    ids = []
    
    for i, p in enumerate(kaikki_pykalat):
        documents.append(p["teksti"])
        metadatas.append({
            "laki": "Verohallinnon päätös",
            "pykala": p["lahdeviite"].split(",")[-1].strip(),
            "lahdeviite": p["lahdeviite"]
        })
        ids.append(f"paatos_{existing_count + i + 1}")
        
    collection.add(documents=documents, metadatas=metadatas, ids=ids)
    print(f"✅ BUM! Data lisätty. Vektorikannassa on nyt yhteensä {collection.count()} dokumenttia.")

if __name__ == "__main__":
    main()