"""Testataan upsert-pipeline ja mcp_vero.py:n hae_verolaki-funktio."""
import sys


def test_upsert_pipeline():
    """Testaa paivita_chromadb.upsert_documents pienellä erällä."""
    from harvester_v2 import process_document
    from paivita_chromadb import upsert_documents

    # Luodaan 3 testidokumenttia
    test_items = process_document(
        content="Testi: Yhteisövero on 20 prosenttia. Tämä on testitekstiä verokannan testausta varten.",
        source="Testi",
        document_type="Laki",
        hierarkia_taso=1,
        vuosi=2025,
        aihe="Testi",
        pykala="99 § testi",
    )
    print(f"Luotiin {len(test_items)} testi-itemiä")

    # Upsertoidaan
    upsert_documents(test_items)

    # Tarkistetaan että ne löytyvät kannasta
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

    client = chromadb.PersistentClient(path="./vektorikanta_db")
    ef = SentenceTransformerEmbeddingFunction(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    coll = client.get_collection(name="suomen_verolait_monikielinen", embedding_function=ef)

    # Hae testi-id:llä
    for item in test_items:
        result = coll.get(ids=[item["id"]])
        assert len(result["ids"]) == 1, f"Testidokumenttia {item['id']} ei löytynyt kannasta!"
        print(f"  OK: {item['id']} löytyy kannasta")

    # Siivoa testidokumentit pois
    coll.delete(ids=[it["id"] for it in test_items])
    print("  Testidokumentit siivottu.")
    print("✅ test_upsert_pipeline PASSED")


def test_hae_verolaki():
    """Testaa mcp_vero.py:n hae_verolaki-funktion toimivuus."""
    # Importoidaan suoraan funktio (ei tarvita MCP-palvelinta)
    sys.path.insert(0, ".")
    from mcp_vero import hae_verolaki

    # Peruskysy
    tulos = hae_verolaki("Miten matkakulut vähennetään verotuksessa?")
    assert isinstance(tulos, str), "Tulos ei ole merkkijono"
    assert len(tulos) > 100, "Tulos on liian lyhyt"
    assert "LÄHDE:" in tulos, "Tulosessa pitäisi olla lähdeviitteitä"
    print(f"Peruskysely: {len(tulos)} merkkiä, löytyi lähteitä")

    # CFO-proaktiivisuus (osinko-kysymys)
    tulos2 = hae_verolaki("Miten osinko ja palkka kannattaa jakaa?")
    assert "PROAKTIIVINEN NEUVO" in tulos2, "CFO-neuvo puuttuu osinko-kysymyksestä"
    print(f"CFO-kysely: {len(tulos2)} merkkiä, PROAKTIIVINEN NEUVO löytyy")

    # Tulkinnanvaraisuus (veronkierto)
    tulos3 = hae_verolaki("Onko tämä järjestely veronkiertoa?")
    assert "tulkinnanvarai" in tulos3.lower(), "Tulkinnanvaraisuushuomautus puuttuu"
    print(f"Tulkintakysely: {len(tulos3)} merkkiä, tulkinnanvaraisuushuomautus löytyy")

    print("✅ test_hae_verolaki PASSED")


if __name__ == "__main__":
    test_upsert_pipeline()
    test_hae_verolaki()
    print("\n🎉 Kaikki pipeline-testit läpäisty!")
