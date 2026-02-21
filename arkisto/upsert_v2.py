"""Upsertoi KAIKKI v2-data ChromaDB:hen harvester_v2:n kautta.

Tämä skripti:
1. Lukee kaikki JSON-tiedostot (lakiagentti_tietokanta.json, kho_paatokset.json, 
   hallituksen_esitykset.json, vero_ohjeet.json)
2. Prosessoi ne harvester_v2:n chunking + metadata -pipelinellä
3. Upsertoi kaikki ChromaDB:hen v2-tyyppisillä ID:illä ja rikastetulla metadatalla
"""
from harvester_v2 import discover_existing_data
from paivita_chromadb import upsert_documents

if __name__ == "__main__":
    print("=" * 60)
    print("V2 UPSERT: Rikastettu data -> ChromaDB")
    print("=" * 60)
    
    print("\n1. Luetaan ja prosessoidaan kaikki JSON-tiedostot...")
    items = list(discover_existing_data())
    
    # Yhteenveto
    from collections import Counter
    src_count = Counter(it["metadata"]["source"] for it in items)
    print(f"\n   Yhteensä {len(items)} chunkkia:")
    for src, cnt in src_count.most_common():
        print(f"   - {src}: {cnt}")
    
    print(f"\n2. Upsertoidaan {len(items)} chunkkia ChromaDB:hen...")
    upsert_documents(items)
    
    # Verifioi
    print("\n3. Verifioidaan...")
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
    client = chromadb.PersistentClient(path="./vektorikanta_db")
    ef = SentenceTransformerEmbeddingFunction(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    coll = client.get_collection(name="suomen_verolait_monikielinen", embedding_function=ef)
    total = coll.count()
    
    # Laske v2-tyyppisiä
    all_ids = coll.get(limit=total, include=[])["ids"]
    v2_count = sum(1 for i in all_ids if any(i.startswith(p) for p in ["Finlex_", "KHO_", "HE_", "Vero.fi_"]))
    v1_count = total - v2_count
    
    print(f"   ChromaDB yhteensä: {total} dokumenttia")
    print(f"   - v1 (vanhat):  {v1_count}")
    print(f"   - v2 (uudet):   {v2_count}")
    
    # Tarkista uudet lait
    all_data = coll.get(limit=total, include=["metadatas"])
    for laki_nimi in ["Lahdeverolaki", "Konserniavustuslaki", "Kiinteistoverolaki", "Arvopaperimarkkinalaki"]:
        found = sum(1 for m in all_data["metadatas"] if laki_nimi.lower() in str(m).lower())
        status = "✅" if found > 0 else "❌"
        print(f"   {status} {laki_nimi}: {found} dokumenttia")
    
    print("\nVALMIS!")
