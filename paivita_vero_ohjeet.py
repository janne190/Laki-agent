"""
Verohallinnon syventävien vero-ohjeiden lisääminen ChromaDB-kantaan.
Lukee vero_ohjeet.json ja lisää ohjeet olemassa olevaan kokoelmaan
'suomen_verolait_monikielinen' metadata-tunnisteella 'laki': 'Verohallinnon ohje'.
"""
import json
import re
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

CHROMA_PATH = "./vektorikanta_db"
COLLECTION_NAME = "suomen_verolait_monikielinen"
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
MAX_CHUNK_SIZE = 3000


def pilko_teksti(teksti, max_koko=MAX_CHUNK_SIZE):
    """Pilkkoo pitkän tekstin pienempiin osiin lauserajojen kohdalta."""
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
        osat.append(teksti[: katkaisu + 1].strip())
        teksti = teksti[katkaisu + 1 :].strip()

    return osat


def tee_id(otsikko, chunk_idx):
    """Luo uniikki dokumentti-ID otsikon perusteella."""
    slug = re.sub(r"[^a-zA-Z0-9äöåÄÖÅ]+", "_", otsikko)[:60].strip("_").lower()
    return f"vohje_{slug}_{chunk_idx}"


def main():
    print("=" * 60)
    print("VERO-OHJEIDEN LISÄÄMINEN CHROMADB-KANTAAN")
    print("=" * 60)

    # 1. Luetaan JSON
    print("\n1. Luetaan vero_ohjeet.json...")
    with open("vero_ohjeet.json", "r", encoding="utf-8") as f:
        ohjeet = json.load(f)
    print(f"   {len(ohjeet)} ohjetta luettu.")

    # 2. Alustetaan ChromaDB
    print("\n2. Alustetaan ChromaDB ja embedding-malli...")
    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    embedding_fn = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)

    collection = chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_fn,
    )

    existing_count = collection.count()
    print(f"   Kannassa on tällä hetkellä {existing_count} dokumenttia.")

    # Haetaan olemassa olevat ID:t duplikaattien estämiseksi
    existing_ids = set()
    if existing_count > 0:
        batch_size = 1000
        for offset in range(0, existing_count, batch_size):
            result = collection.get(limit=batch_size, offset=offset, include=[])
            existing_ids.update(result["ids"])

    # 3. Valmistellaan dokumentit
    print("\n3. Valmistellaan dokumentit vektorointia varten...")

    documents = []
    metadatas = []
    ids = []

    for ohje in ohjeet:
        osat = pilko_teksti(ohje["teksti"])
        for j, osa in enumerate(osat):
            doc_id = tee_id(ohje["otsikko"], j)
            if doc_id in existing_ids:
                continue
            documents.append(osa)
            metadatas.append({
                "laki": "Verohallinnon ohje",
                "pykala": ohje["otsikko"],
                "lahdeviite": ohje["otsikko"],
                "kategoria": ohje["kategoria"],
                "diaarinumero": ohje.get("diaarinumero", ""),
            })
            ids.append(doc_id)

    if not documents:
        print("   Kaikki dokumentit ovat jo kannassa. Ei lisättävää.")
        return

    print(f"   Lisätään {len(documents)} uutta dokumenttichunkia ({len(ohjeet)} ohjetta)...")

    # Kategoriakohtainen yhteenveto
    from collections import Counter
    kat_counter = Counter(m["kategoria"] for m in metadatas)
    for kat, cnt in kat_counter.most_common():
        print(f"     {kat}: {cnt} chunkia")

    # 4. Lisätään ChromaDB:hen erissä
    batch_size = 100
    for i in range(0, len(documents), batch_size):
        batch_end = min(i + batch_size, len(documents))
        print(f"   Vektoroidaan erä {i + 1}-{batch_end}/{len(documents)}...")
        collection.add(
            documents=documents[i:batch_end],
            metadatas=metadatas[i:batch_end],
            ids=ids[i:batch_end],
        )

    final_count = collection.count()
    print(f"\n4. VALMIS! Vektorikannassa on nyt yhteensä {final_count} dokumenttia.")
    print(f"   (Lisättiin {final_count - existing_count} uutta)")

    # 5. Testikysely
    print("\n5. Testikyselyt...")
    testit = [
        "Miten arvonlisäveron vähennysoikeus määräytyy?",
        "Osakeyhtiön osinkojen verotus",
        "Kotitalousvähennys remonttikustannuksista",
        "Peitelty osingonjako ja veroseuraamukset",
        "Rakentamispalvelun käännetty arvonlisävero",
    ]
    for kysymys in testit:
        results = collection.query(query_texts=[kysymys], n_results=2)
        print(f"\n   Kysymys: '{kysymys}'")
        for i in range(len(results["documents"][0])):
            lahde = results["metadatas"][0][i].get("lahdeviite", "?")
            laki = results["metadatas"][0][i].get("laki", "?")
            etaisyys = results["distances"][0][i]
            print(f"     -> [{laki}] {lahde[:60]} (etäisyys: {etaisyys:.4f})")


if __name__ == "__main__":
    main()
