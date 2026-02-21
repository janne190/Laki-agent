"""Testataan harvester_v2:n toimivuus oikealla datalla."""
from collections import Counter
from harvester_v2 import discover_existing_data, chunk_text, generate_id, process_document

def test_discover():
    items = list(discover_existing_data())
    print(f"Yhteensä {len(items)} chunkkia")
    assert len(items) > 0, "Ei chunkkeja löytynyt!"

    # Lähdejakauma
    c = Counter(it["metadata"]["source"] for it in items)
    print("Lähdejakauma:", dict(c))

    # Tarkista että kaikki lähteet löytyvät
    expected_sources = {"Finlex", "KHO", "HE", "Vero.fi"}
    found_sources = set(c.keys())
    print(f"Odotetaan: {expected_sources}")
    print(f"Löydetty:  {found_sources}")
    assert expected_sources.issubset(found_sources), f"Puuttuvat: {expected_sources - found_sources}"

    # Esimerkit jokaisesta
    for src in sorted(expected_sources):
        ex = next((it for it in items if it["metadata"]["source"] == src), None)
        assert ex is not None, f"Ei esimerkkiä lähteelle {src}"
        print(f"\n--- [{src}] ---")
        print(f"  id:    {ex['id'][:60]}")
        print(f"  meta:  {ex['metadata']}")
        print(f"  text:  {ex['text'][:120]}...")

    print("\n✅ test_discover PASSED")


def test_chunk_text():
    short = "Lyhyt teksti."
    chunks = chunk_text(short, max_chars=100)
    assert chunks == [short], f"Lyhyen tekstin pitäisi tulla yhdessä chunkissa: {chunks}"

    long = ("A" * 2000 + "\n\n" + "B" * 2000 + "\n\n" + "C" * 2000)
    chunks = chunk_text(long, max_chars=3500, overlap=500)
    assert len(chunks) >= 2, f"Pitkän tekstin pitäisi pilkkoutua: {len(chunks)} chunkkia"
    print(f"Pitkä teksti -> {len(chunks)} chunkkia, koot: {[len(c) for c in chunks]}")

    print("✅ test_chunk_text PASSED")


def test_generate_id():
    id1 = generate_id("Finlex", 1992, "1 §", "Soveltamisala aaa")
    id2 = generate_id("Finlex", 1992, "1 §", "Soveltamisala bbb")
    id3 = generate_id("Finlex", 1992, "1 §", "Soveltamisala aaa")
    assert id1 != id2, "Eri sisällön pitää tuottaa eri ID"
    assert id1 == id3, "Saman sisällön pitää tuottaa sama ID"
    print(f"ID-esimerkki: {id1}")
    print("✅ test_generate_id PASSED")


def test_process_document():
    items = process_document(
        content="Testipykälä. " * 100,
        source="Finlex",
        document_type="Laki",
        hierarkia_taso=1,
        vuosi=1992,
        aihe="Tuloverolaki",
        pykala="1 §",
    )
    assert len(items) >= 1
    assert items[0]["metadata"]["source"] == "Finlex"
    assert items[0]["metadata"]["hierarkia_taso"] == 1
    print(f"process_document -> {len(items)} chunkkia")
    print("✅ test_process_document PASSED")


if __name__ == "__main__":
    test_generate_id()
    test_chunk_text()
    test_process_document()
    test_discover()
    print("\n🎉 Kaikki testit läpäisty!")
