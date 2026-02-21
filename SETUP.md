# Laki-agentin käyttöönotto (SETUP)

Tämä opas neuvoo vaiheittain, kuinka Laki-agentti asennetaan ja otetaan käyttöön uudella Windows-koneella.

## 1. Esivaatimukset

Varmista, että koneelle on asennettu:
*   [Python 3.10 tai uudempi](https://www.python.org/downloads/) (Muista valita asennuksessa "Add Python to PATH").
*   [Claude Desktop -sovellus](https://claude.ai/download).

## 2. Projektin noutaminen ja virtuaaliympäristö

1.  Avaa **PowerShell** tai komentokehote.
2.  Siirry kansioon, johon haluat projektin (tai johon latasit sen):
    ```powershell
    cd C:\Polku\Et\Project\Folder
    ```
3.  Luo Python-virtuaaliympäristö (suositeltavaa riippuvuuksien eristämiseksi):
    ```powershell
    python -m venv .venv
    ```
4.  Aktivoi virtuaaliympäristö:
    ```powershell
    .\.venv\Scripts\activate
    ```
    *(Komentorivin alkuun pitäisi ilmestyä teksti `(.venv)`).*

5.  Asenna tarvittavat kirjastot:
    ```powershell
    pip install mcp chromadb requests beautifulsoup4 sentence-transformers
    ```

## 3. Tietokannan alustus ja datan lataus

Ennen kuin agentti voi vastata kysymyksiin, sen täytyy ladata lait ja päätökset ChromaDB-tietokantaan. Aja seuraavat skriptit tässä järjestyksessä:

1.  **Peruslakien lataus:** (Luo tietokannan ja lataa `lakiagentti_tietokanta.json` sisällön)
    ```powershell
    python vektorikanta.py
    ```

2.  **Uuden datan haku (Harvesterit):** (Hakee tuoreimmat tiedot verkosta)
    ```powershell
    python he_harvester.py       # Hakee hallituksen esitykset
    python kho_harvester.py      # Hakee KHO:n päätökset
    python paivita_veronumerot.py # Hakee Verohallinnon päätökset
    ```

3.  **Datan päivitys kantaan:** (Lukee haetut JSON-tiedostot ja vektorisoi ne kantaan)
    ```powershell
    python paivita_chromadb.py
    ```

## 4. Claude Desktopin konfigurointi (MCP)

Jotta Claude Desktop osaa käyttää luomaasi Python-palvelinta, sinun täytyy kertoa sille (`mcp_vero.py`) sijainti.

1.  Avaa Claude Desktopin konfiguraatiotiedosto. Se sijaitsee yleensä täällä:
    *   **Polku:** `%APPDATA%\Claude\claude_desktop_config.json`
    *   Voit avata kansion nopeasti painamalla `Win + R` ja kirjoittamalla `%APPDATA%\Claude`.
    *   Jos tiedostoa ei ole, luo uusi tekstitiedosto ja nimeä se `claude_desktop_config.json`.

2.  Muokkaa tiedostoa seuraavasti. **TÄRKEÄÄ:** Vaihda polut vastaamaan omaa asennuskansiotasi! Käytä ehdottomasti absoluuttisia polkuja ja kenoviivoja (`/`) tai tuplakenoja (`\\`).

    **Esimerkki konfiguraatiosta:**

    ```json
    {
      "mcpServers": {
        "veroagentti": {
          "command": "C:/Users/KAYTTAJA/OmaProjekti/.venv/Scripts/python.exe",
          "args": [
            "C:/Users/KAYTTAJA/OmaProjekti/mcp_vero.py"
          ]
        }
      }
    }
    ```

    *   `command`: Osoittaa virtuaaliympäristösi Python-tulkkiin (`.venv/Scripts/python.exe`). Tämä varmistaa, että kaikki asennetut kirjastot (esim. `mcp`, `chromadb`) löytyvät.
    *   `args`: Osoittaa itse palvelinskriptiin (`mcp_vero.py`).

3.  Tallenna tiedosto.

## 5. Käyttöönotto ja testaus

1.  Sulje Claude Desktop kokonaan (myös tehtäväpalkin "tray"-ikonista) ja käynnistä se uudelleen.
2.  Jos konfiguraatio on oikein, näet syötekentän vieressä pienen "pistoke"-ikonin 🔌.
3.  Napsauta ikonia nähdäksesi, onko `veroagentti` listattu vihreällä pallolla ("Connected").
4.  Kokeile kysyä jotain:
    > "Mikä on päivärahan suuruus vuonna 2025 Verohallinnon päätöksen mukaan?"

Jos saat vastauksen, joka viittaa tietokannan lähteisiin, asennus on onnistunut! 🎉
