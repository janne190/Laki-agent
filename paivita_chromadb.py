"""
Tehtävä 3: ChromaDB-vektorikannan päivittäminen HE- ja KHO-datalla.
Lukee hallituksen_esitykset.json ja kho_paatokset.json ja lisää ne
olemassa olevaan ChromaDB-kokoelmaan 'suomen_verolait_monikielinen'.
"""
import json
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
from typing import Iterable, Dict


CHROMA_PATH = "./vektorikanta_db"
COLLECTION_NAME = "suomen_verolait_monikielinen"
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"

# Max merkkiä per dokumentti vektoroinnissa (liian pitkät tekstit pilkotaan)
MAX_CHUNK_SIZE = 3000


def pilko_teksti(teksti: str, max_koko: int = MAX_CHUNK_SIZE) -> list[str]:
    """
    Pilkkoo pitkän tekstin pienempiin osiin (chunks) semanttisten rajojen kohdalta.

    Pyrkii katkaisemaan tekstin lauserajojen ('. ') kohdalta. Jos lauserajaa ei löydy,
    katkaisee mekaanisesti. Tämä parantaa vektorisoinnin laatua, kun teksti
    mahtuu embedding-mallin ikkunaan.

    Args:
        teksti (str): Alkuperäinen pitkä teksti.
        max_koko (int, optional): Yhden palan maksimimerkkimäärä. Oletus MAX_CHUNK_SIZE.

    Returns:
        list[str]: Lista tekstin osista (chunks).
    """
    if len(teksti) <= max_koko:
        return [teksti]

    osat = []
    while teksti:
        if len(teksti) <= max_koko:
            osat.append(teksti)
            break
        # Etsi viimeinen lause- tai kappaleraja ennen max_koko
        katkaisu = teksti.rfind(". ", 0, max_koko)
        if katkaisu == -1 or katkaisu < max_koko // 2:
            katkaisu = max_koko
        osat.append(teksti[: katkaisu + 1].strip())
        teksti = teksti[katkaisu + 1 :].strip()

    return osat


def lataa_he_data() -> list[dict]:
    """
    Lukee Hallituksen esitykset (HE) JSON-välitiedostosta.
    
    Yrittää ladata tiedoston 'hallituksen_esitykset.json'.

    Returns:
        list[dict]: Lista HE-dokumenteista sanakirjamuodossa.
                    Palauttaa tyhjän listan, jos lataus epäonnistuu.
    """
    try:
        with open("hallituksen_esitykset.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"  HE-data: {len(data)} dokumenttia luettu")
        return data
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"  HE-data: Virhe - {e}")
        return []


def lataa_kho_data():
    """Lukee KHO-datan JSON-tiedostosta."""
    try:
        with open("kho_paatokset.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"  KHO-data: {len(data)} dokumenttia luettu")
        return data
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"  KHO-data: Virhe - {e}")
        return []


def main():
    print("=" * 60)
    print("CHROMADB-VEKTORIKANNAN PÄIVITTÄMINEN")
    print("=" * 60)

    # Vaihe 1: Luetaan JSON-data
    print("\n1. Luetaan JSON-tiedostot...")
    he_data = lataa_he_data()
    kho_data = lataa_kho_data()

    if not he_data and not kho_data:
        print("Ei dataa ladattavaksi! Aja ensin he_harvester.py ja kho_harvester.py.")
        return

    # Vaihe 2: Alustetaan ChromaDB
    print("\n2. Alustetaan ChromaDB ja ladataan embedding-malli...")
    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    embedding_fn = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)

    collection = chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_fn,
    )

    existing_count = collection.count()
    print(f"  Kannassa on tällä hetkellä {existing_count} dokumenttia.")

    # Tarkistetaan jo olemassa olevat ID:t duplikaattien estämiseksi
    existing_ids = set()
    if existing_count > 0:
        # Haetaan olemassa olevat ID:t erissä
        batch_size = 1000
        for offset in range(0, existing_count, batch_size):
            result = collection.get(
                limit=batch_size,
                offset=offset,
                include=[],
            )
            existing_ids.update(result["ids"])

    # Vaihe 3: Valmistellaan uudet dokumentit
    print("\n3. Valmistellaan uudet dokumentit vektorointia varten...")

    documents = []
    metadatas = []
    ids = []
    id_counter = existing_count + 1

    # HE-dokumentit
    for he in he_data:
        osat = pilko_teksti(he["teksti"])
        for j, osa in enumerate(osat):
            doc_id = f"he_{he['lahdeviite'].replace(' ', '_').replace('/', '_')}_{j}"
            if doc_id in existing_ids:
                continue
            documents.append(osa)
            metadatas.append({
                "laki": "Hallituksen esitys",
                "pykala": he.get("otsikko", he["lahdeviite"]),
                "lahdeviite": he["lahdeviite"],
            })
            ids.append(doc_id)

    # KHO-dokumentit
    for kho in kho_data:
        osat = pilko_teksti(kho["teksti"])
        for j, osa in enumerate(osat):
            doc_id = f"kho_{kho['lahdeviite'].replace(':', '_').replace(' ', '_')}_{j}"
            if doc_id in existing_ids:
                continue
            documents.append(osa)
            metadatas.append({
                "laki": "KHO-ennakkopäätös",
                "pykala": kho.get("otsikko", kho["lahdeviite"]),
                "lahdeviite": kho["lahdeviite"],
            })
            ids.append(doc_id)

    if not documents:
        print("  Kaikki dokumentit ovat jo kannassa. Ei lisättävää.")
        return

    print(f"  Lisätään {len(documents)} uutta dokumenttia (HE + KHO)...")

    # Vaihe 4: Lisätään ChromaDB:hen erissä (max 500 kerralla)
    batch_size = 100
    for i in range(0, len(documents), batch_size):
        batch_end = min(i + batch_size, len(documents))
        print(f"  Vektoroidaan erä {i + 1}-{batch_end}/{len(documents)}...")
        collection.add(
            documents=documents[i:batch_end],
            metadatas=metadatas[i:batch_end],
            ids=ids[i:batch_end],
        )

    final_count = collection.count()
    print(f"\n4. VALMIS! Vektorikannassa on nyt yhteensä {final_count} dokumenttia.")
    print(f"   (Lisättiin {final_count - existing_count} uutta)")

    # Vaihe 5: Testikysely
    print("\n5. Testikysely...")
    testit = [
        "Miten hallituksen esityksessä perustellaan tuloveroasteikon muutosta?",
        "KHO:n ennakkopäätös arvonlisäveron vähennysoikeudesta",
        "Peitelty osingonjako ja sen veroseuraamukset",
    ]
    for kysymys in testit:
        results = collection.query(query_texts=[kysymys], n_results=2)
        print(f"\n  Kysymys: '{kysymys}'")
        for i in range(len(results["documents"][0])):
            lahde = results["metadatas"][0][i]["lahdeviite"]
            etaisyys = results["distances"][0][i]
            teksti = results["documents"][0][i][:150]
            print(f"    -> {lahde} (etäisyys: {etaisyys:.4f})")
            print(f"       {teksti}...")


if __name__ == "__main__":
    main()


def upsert_documents(items: Iterable[Dict], chroma_path: str = CHROMA_PATH, batch_size: int = 100) -> None:
    """Upsertoi iterable-objektin dokumentit ChromaDB-kokoelmaan.

    Odotettu item-muoto: {'id': str, 'text': str, 'metadata': dict}
    """
    chroma_client = chromadb.PersistentClient(path=chroma_path)
    embedding_fn = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)

    collection = chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_fn,
    )

    ids = []
    documents = []
    metadatas = []
    for it in items:
        ids.append(it.get("id"))
        documents.append(it.get("text"))
        metadatas.append(it.get("metadata", {}))

    if not ids:
        print("Paivita: Ei dokumentteja upserttiin.")
        return

    print(f"Paivita: Upsertoidaan {len(ids)} dokumenttia ChromaDB:hen...")
    for i in range(0, len(ids), batch_size):
        i_end = min(i + batch_size, len(ids))
        batch_ids = ids[i:i_end]
        batch_docs = documents[i:i_end]
        batch_metas = metadatas[i:i_end]
        # Chromadb tarjoaa upsert-metodin; jos puuttuu, fallback plain add
        try:
            collection.upsert(
                ids=batch_ids,
                documents=batch_docs,
                metadatas=batch_metas,
            )
        except Exception:
            # Yksinkertainen fallback: poista olemassa olevat ja lisää kaikki
            try:
                collection.add(
                    ids=batch_ids,
                    documents=batch_docs,
                    metadatas=batch_metas,
                )
            except Exception as e:
                print(f"Virhe lisäämisessä erässä {i}-{i_end}: {e}")

    print("Upsert valmis.")


# Pieni CLI-demo: jos harvester_v2 löytyy, kutsu discover ja upsertoi
try:
    import harvester_v2

    def demo_upsert_from_harvester():
        print("Demo: yritetään lukea dataa harvester_v2:sta ja upsertoida se...")
        items = list(harvester_v2.discover_existing_data())
        if not items:
            # Kokeillaan myös vanhoja harvester-kutsuja
            items = list(harvester_v2.call_other_harvesters())
        upsert_documents(items)

except Exception:
    def demo_upsert_from_harvester():
        print("harvester_v2 ei ole saatavilla demo-upserttiä varten.")
