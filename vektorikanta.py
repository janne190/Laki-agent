import json
import chromadb
from chromadb.utils import embedding_functions

"""
ChromaDB Initialization and Loading
===================================

This script initializes the local ChromaDB vector database for the Laki-agent.
It loads static law data from 'lakiagentti_tietokanta.json' and populates the database.

Features:
- Initializes ChromaDB client.
- Uses multilingual embedding model ('paraphrase-multilingual-MiniLM-L12-v2').
- Checks for existing data to prevent duplicates.
"""

def main():
    """
    Main function to initialize and populate the ChromaDB vector database.

    Loads the law data from a JSON file, initializes the embedding model,
    creates a collection, and adds documents if the collection is empty.
    """
    print("1. Ladataan lakidata JSON-tiedostosta...")
    with open("lakiagentti_tietokanta.json", "r", encoding="utf-8") as f:
        laki_data = json.load(f)

    print("2. Alustetaan ChromaDB ja ladataan MONIKIELINEN malli (tässä menee hetki)...")
    chroma_client = chromadb.PersistentClient(path="./vektorikanta_db")

    # TÄMÄ ON KORJAUS: Pakotetaan tekoäly ymmärtämään yli 50 kieltä (myös suomea)
    multi_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="paraphrase-multilingual-MiniLM-L12-v2"
    )

    # Luodaan uusi kokoelma tälle monikieliselle datalle
    collection = chroma_client.get_or_create_collection(
        name="suomen_verolait_monikielinen", 
        embedding_function=multi_ef
    )

    documents = []
    metadatas = []
    ids = []

    doc_id_counter = 1

    for laki in laki_data:
        laki_nimi = laki["laki"]
        for pykala in laki["pykalat"]:
            documents.append(pykala["teksti"])
            metadatas.append({
                "laki": laki_nimi,
                "pykala": pykala["pykala"],
                "lahdeviite": pykala["lahdeviite"]
            })
            ids.append(f"doc_{doc_id_counter}")
            doc_id_counter += 1

    # Varmistetaan, ettei tallenneta samoja datoja vahingossa kahteen kertaan, jos ajat koodin useasti
    existing_count = collection.count()
    if existing_count == 0:
        print(f" -> Vektorisoidaan {len(documents)} pykälää suomeksi...")
        collection.add(
            documents=documents,
            metadatas=metadatas,
            ids=ids
        )
        print("✅ Data tallennettu!")
    else:
        print(f"✅ Data oli jo valmiina kannassa ({existing_count} pykälää).")

    # --- TESTATAAN UUDELLEEN ---
    testi_kysymys = "Miten matkakulut ja asunnon välinen matka vähennetään?"
    print(f"\n🔍 Testikysymys: '{testi_kysymys}'")

    results = collection.query(
        query_texts=[testi_kysymys],
        n_results=3
    )

    print("\n--- PARHAAT OSUMAT LAKIKIRJASTA ---")
    for i in range(len(results['documents'][0])):
        teksti = results['documents'][0][i]
        lahde = results['metadatas'][0][i]['lahdeviite']
        etaisyys = results['distances'][0][i] 
        
        print(f"\n📍 Lähde: {lahde} (Etäisyys: {etaisyys:.4f})")
        print(f"Ote: {teksti[:250]}...")

if __name__ == "__main__":
    main()