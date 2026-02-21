"""
Yrityslakien ja eläkelakien harvester
=====================================
Hakee Finlexin API:sta (statute-consolidated) liiketoiminnan ja palkanlaskennan
peruslait, jäsentää XML-sisällön tekstiksi, pilkkoo ~3000 merkin chunkeihin
ja tallentaa suoraan ChromaDB-kokoelmaan 'suomen_verolait_monikielinen'.

Lait:
  - Yrittäjän eläkelaki (1272/2006)
  - Työntekijän eläkelaki (395/2006)
  - Osakeyhtiölaki (624/2006)
  - Ennakkoperintälaki (1118/1996)
  - Kirjanpitolaki (1336/1997)
  - Varainsiirtoverolaki (931/1996)
"""
import requests
from bs4 import BeautifulSoup
import time
import uuid
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

BASE_API_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"
HEADERS_JSON = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/json"}
HEADERS_XML = {"User-Agent": "LakiAgentti/1.0", "Accept": "application/xml"}

CHROMA_PATH = "./vektorikanta_db"
COLLECTION_NAME = "suomen_verolait_monikielinen"
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
KATEGORIA = "Talous- ja eläkelainsäädäntö"
MAX_CHUNK_SIZE = 3000

# Haettavat lait: nimi -> (numero, vuosi)
LAIT = {
    "Yrittäjän eläkelaki": {"number": "1272", "year": "2006"},
    "Työntekijän eläkelaki": {"number": "395", "year": "2006"},
    "Osakeyhtiölaki": {"number": "624", "year": "2006"},
    "Ennakkoperintälaki": {"number": "1118", "year": "1996"},
    "Kirjanpitolaki": {"number": "1336", "year": "1997"},
    "Varainsiirtoverolaki": {"number": "931", "year": "1996"},
}


def hae_suomenkielinen_uri(year: str, number: str) -> str | None:
    """Hakee ajantasaisen suomenkielisen URI:n Finlexin API:sta."""
    url = f"{BASE_API_URL}/akn/fi/act/statute-consolidated/list"
    params = {
        "format": "json",
        "documentNumber": number,
        "startYear": year,
        "endYear": year,
    }
    try:
        r = requests.get(url, params=params, headers=HEADERS_JSON, timeout=20)
        if r.status_code == 200:
            for item in r.json():
                uri = item.get("akn_uri", "")
                if "/fin@" in uri:
                    return uri
    except requests.RequestException as e:
        print(f"  Virhe URI-haussa: {e}")
    return None


def lataa_ja_jasenna_laki(laki_nimi: str, year: str, number: str) -> list[dict] | None:
    """
    Lataa lain XML:n Finlexistä ja jäsentää pykälät tekstiksi.
    Palauttaa listan pykälä-sanakirjoja tai None.
    """
    print(f"\nKäsitellään: {laki_nimi} ({number}/{year})")

    uri = hae_suomenkielinen_uri(year, number)
    if not uri:
        print(f"  -> Suomenkielistä XML:ää ei löytynyt.")
        return None

    download_url = f"{BASE_API_URL}{uri}" if not uri.startswith("http") else uri
    print(f"  -> Ladataan: {download_url}")

    try:
        r = requests.get(download_url, headers=HEADERS_XML, timeout=30)
        if r.status_code != 200:
            print(f"  -> Lataus epäonnistui (HTTP {r.status_code})")
            return None
    except requests.RequestException as e:
        print(f"  -> Latausvirhe: {e}")
        return None

    soup = BeautifulSoup(r.content, "xml")
    pykalat = []

    for section in soup.find_all("section"):
        num_tag = section.find("num", recursive=False)
        heading_tag = section.find("heading", recursive=False)

        pykala_num = num_tag.text.strip() if num_tag else ""
        pykala_heading = heading_tag.text.strip() if heading_tag else ""

        content_texts = []
        for paragraph in section.find_all("paragraph"):
            p_text = paragraph.get_text(separator=" ", strip=True)
            if p_text:
                content_texts.append(p_text)

        full_text = " ".join(content_texts).strip()
        if full_text:
            pykalat.append({
                "pykala": f"{pykala_num} {pykala_heading}".strip(),
                "teksti": full_text,
                "lahdeviite": f"{laki_nimi} ({number}/{year}), {pykala_num}",
            })

    print(f"  -> Jäsennettiin {len(pykalat)} pykälää.")
    return pykalat


def pilko_teksti(teksti: str, max_koko: int = MAX_CHUNK_SIZE) -> list[str]:
    """Pilkkoo pitkän tekstin ~3000 merkin osiin lauserajojen kohdalta."""
    if len(teksti) <= max_koko:
        return [teksti]

    osat = []
    while teksti:
        if len(teksti) <= max_koko:
            osat.append(teksti)
            break
        katkaisu = teksti.rfind(". ", 0, max_koko)
        if katkaisu == -1 or katkaisu < max_koko // 2:
            katkaisu = max_koko
        osat.append(teksti[:katkaisu + 1].strip())
        teksti = teksti[katkaisu + 1:].strip()

    return osat


def main():
    print("=" * 60)
    print("YRITYSLAKIEN JA ELÄKELAKIEN HARVESTER")
    print("=" * 60)

    # Vaihe 1: Haetaan ja jäsennetään lait Finlexistä
    print("\n1. Haetaan lait Finlexin API:sta...")
    kaikki_pykalat = {}  # laki_nimi -> [pykälät]

    for laki_nimi, ids in LAIT.items():
        pykalat = lataa_ja_jasenna_laki(laki_nimi, ids["year"], ids["number"])
        if pykalat:
            kaikki_pykalat[laki_nimi] = pykalat
        time.sleep(1)

    if not kaikki_pykalat:
        print("\nEi dataa ladattavaksi! Tarkista verkkoyhteytesi.")
        return

    # Vaihe 2: Alustetaan ChromaDB
    print("\n2. Alustetaan ChromaDB ja embedding-malli...")
    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    embedding_fn = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)

    collection = chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_fn,
    )

    existing_count = collection.count()
    print(f"  Kannassa on tällä hetkellä {existing_count} dokumenttia.")

    # Haetaan olemassa olevat ID:t duplikaattien estämiseksi
    existing_ids = set()
    if existing_count > 0:
        batch_size = 1000
        for offset in range(0, existing_count, batch_size):
            result = collection.get(limit=batch_size, offset=offset, include=[])
            existing_ids.update(result["ids"])

    # Vaihe 3: Valmistellaan dokumentit (pilkotaan chunkkeihin)
    print("\n3. Valmistellaan dokumentit vektorointia varten...")

    documents = []
    metadatas = []
    ids = []

    for laki_nimi, pykalat in kaikki_pykalat.items():
        laki_ids = LAIT[laki_nimi]
        laki_tunnus = f"{laki_ids['number']}_{laki_ids['year']}"

        for pykala in pykalat:
            osat = pilko_teksti(pykala["teksti"])
            for j, osa in enumerate(osat):
                doc_id = f"yrit_{laki_tunnus}_{pykala['pykala'][:20].replace(' ', '_')}_{j}_{uuid.uuid4().hex[:8]}"
                if doc_id in existing_ids:
                    continue
                documents.append(osa)
                metadatas.append({
                    "laki": laki_nimi,
                    "kategoria": KATEGORIA,
                    "pykala": pykala["pykala"],
                    "lahdeviite": pykala["lahdeviite"],
                })
                ids.append(doc_id)

    if not documents:
        print("  Kaikki dokumentit ovat jo kannassa. Ei lisättävää.")
        return

    print(f"  Lisätään {len(documents)} uutta dokumenttia...")

    # Yhteenveto laeittain
    for laki_nimi in kaikki_pykalat:
        count = sum(1 for m in metadatas if m["laki"] == laki_nimi)
        print(f"    {laki_nimi}: {count} chunkkia")

    # Vaihe 4: Lisätään ChromaDB:hen erissä
    print("\n4. Vektoroidaan ja tallennetaan ChromaDB:hen...")
    batch_size = 100
    for i in range(0, len(documents), batch_size):
        batch_end = min(i + batch_size, len(documents))
        print(f"  Erä {i + 1}-{batch_end}/{len(documents)}...")
        collection.add(
            documents=documents[i:batch_end],
            metadatas=metadatas[i:batch_end],
            ids=ids[i:batch_end],
        )

    final_count = collection.count()
    print(f"\n5. VALMIS! Kannassa on nyt {final_count} dokumenttia.")
    print(f"   (Lisättiin {final_count - existing_count} uutta)")

    # Vaihe 5: Testikysely
    print("\n6. Testikyselyt...")
    testit = [
        "YEL-vakuutusmaksu ja yrittäjän eläketurva",
        "Osakeyhtiön hallituksen vastuu ja päätöksenteko",
        "Ennakonpidätys palkasta ja sivukulut",
        "Varainsiirtovero asuntokaupassa",
    ]
    for kysymys in testit:
        results = collection.query(query_texts=[kysymys], n_results=2)
        print(f"\n  Kysymys: '{kysymys}'")
        for i in range(len(results["documents"][0])):
            lahde = results["metadatas"][0][i]["lahdeviite"]
            etaisyys = results["distances"][0][i]
            print(f"    -> {lahde} (etäisyys: {etaisyys:.4f})")
            print(f"       {results['documents'][0][i][:120]}...")


if __name__ == "__main__":
    main()
