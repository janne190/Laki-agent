from mcp.server.fastmcp import FastMCP
import chromadb
from chromadb.utils import embedding_functions
import os

"""
MCP Server for Laki-agent (VeroAgentti) - PRO+ versio
===================================================
Yhdistää Claude Desktopin laajaan verotietokantaan (1900+ dokumenttia).
Sisältää: Lait, HE:t, KHO-päätökset ja syventävät ohjeet.
Päivitetty: Lisätty proaktiivisen verosuunnittelun ja veromatematiikan säännöt.
"""

# 1. Alustetaan FastMCP-palvelin
mcp = FastMCP("VeroAgentti")

# 2. Yhdistetään ChromaDB-kantaan
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vektorikanta_db")
chroma_client = chromadb.PersistentClient(path=_DB_PATH)
multi_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="paraphrase-multilingual-MiniLM-L12-v2"
)
collection = chroma_client.get_collection(
    name="suomen_verolait_monikielinen", 
    embedding_function=multi_ef
)

# 3. Määritellään työkalu
@mcp.tool()
def hae_verolaki(kysymys: str) -> str:
    """
    Hakee relevantit tiedot Suomen verotuksesta: Lait, KHO-ennakkopäätökset, 
    Hallituksen esitykset (HE) ja Verohallinnon syventävät ohjeet.

    Args:
        kysymys (str): Käyttäjän kysymys tai verotuksellinen ongelma.

    **OHJEET CLAUDELLE (AGENTILLE):**
    1. **LÄHDEHIERARKIA:** - Laki on perusta. KHO on sitova tulkinta. Verohallinnon ohjeet kertovat käytännön.
    2. **VERTAILE LÄHTEITÄ:** Jos ohje ja laki näyttävät olevan ristiriidassa, mainitse se.
    3. **KÄYTÄ ESIMERKKEJÄ:** Havainnollista vastausta Verohallinnon ohjeiden esimerkeillä, jos niitä löytyy.
    4. **EI HALLUSINAATIOITA:** Jos vastausta ei löydy, älä keksi pykäliä tai lukuja.
    
    **--- UUDET STRATEGISET SÄÄNNÖT ---**
    
    5. **PROAKTIIVINEN VEROSUUNNITTELU:** Jos käyttäjän ehdottama malli on verotuksellisesti tehoton, kallis tai riskialtis (esim. peitelty osinko, ALV-vähennysoikeuden menetys), älä tyydy vain toteamaan asiaa. Ehdota AINA laillista ja verotehokkaampaa vaihtoehtoa. Toimi kuin strateginen verokonsultti.
    6. **VEROMATEMATIIKAN LOGIIKKA (Palkka vs. Osinko):** Kun vertailet palkan ja osingon verotehokkuutta, laske AINA yhtiön ja osakkaan kokonaisverorasitus. Muista peruslogiikka: Palkka on yhtiölle vähennyskelpoinen kulu. Osinko maksetaan voittovaroista, joista yhtiö on ENNSIN maksanut yhteisöveron (kaksinkertainen verotus). Hae tarkat veroprosentit aina tietokannasta, älä oleta niitä sokeasti.
    7. **YEL-SÄÄNTÖ:** YEL-vakuutusmaksu perustuu yrittäjän vahvistettuun YEL-työtuloon, EI yrityksestä nostetun palkan määrään. Älä koskaan sido YEL-kustannuksia palkan noston optimointiin.
    8. **LÄPINÄKYVYYS:** Kun teet laskelmia, erittele selkeästi, mitä veroprosentteja, euromääriä ja vuosilukuja käytit, ja mihin hakutuloksen lähteeseen ne perustuvat.
    """
    
    # Nostettu 10 -> 15. Kasvaneen tietokannan myötä Claude hyötyy laajemmasta 
    # kontekstista (esim. KHO + Laki + Useampi kappale syventävää ohjetta).
    # Härkähköt system-ohjeet, joilla ohjataan vastauksen tyyliä ja rajoja
    system_instructions = (
        "Noudata seuraavia sääntöjä: 1) Lähdehierarkia: laki -> KHO -> HE -> ohje. "
        "2) Jos kysymys on tulkinnanvarainen, etsi HE:n perusteluita ja KHO-ratkaisuja lain hengen selvittämiseksi. "
        "3) Älä keksitä pykäliä tai lukuja; merkitse kaikki oletukset ja lähteet. "
        "4) Jos aihe liittyy osinkoon tai palkan jakoon, tarjoa verotehokkuusmalli ja laskentapohja (pyydä puuttuvat luvut käyttäjältä)."
    )

    results = collection.query(query_texts=[kysymys], n_results=15)

    # Perusrakenne vastaukselle
    vastaus = "TÄRKEÄÄ: Alla on dataa useista eri lähteistä (Laki, KHO, HE, Ohjeet). Noudata system-ohjeita ja merkitse lähteet.\n\n"
    vastaus = system_instructions + "\n\n" + vastaus

    # Liitä lähde-osuudet
    for i in range(len(results.get('documents', [[]])[0])):
        teksti = results['documents'][0][i]
        meta = results['metadatas'][0][i]

        lahde = meta.get('lahdeviite', 'Tuntematon lähde')
        tyyppi = meta.get('laki', meta.get('document_type', 'Määrittelemätön'))
        pykala = meta.get('pykala', '')

        prefix = f"[{tyyppi}]"
        if pykala:
            prefix += f" {pykala}"

        vastaus += f"--- {prefix} LÄHDE: {lahde} ---\n"
        # rajoita näytettävän tekstin pituus jotta vastaus pysyy luettavana
        vastaus += f"{teksti[:2000]}\n"
        vastaus += "-------------------------------------------\n\n"

    # Tulkinnanvaraisuuden tunnistus (sanapohjainen)
    kys_lower = kysymys.lower()
    tulkinnanvaraiset_avainsanat = ["veronkiert", "onko tämä", "tulkinta", "risk", "peitelty"]
    is_tulkinnanvarainen = any(s in kys_lower for s in tulkinnanvaraiset_avainsanat)

    # CFO-proaktiivisuus: tarjoa laskentapohja jos kysymys liittyy palkkaan/osingoon
    cfo_keywords = ["osinko", "palkka", "palkan", "nosto", "jakaminen", "cfo", "verotehokka"]
    if any(k in kys_lower for k in cfo_keywords):
        vastaus += "PROAKTIIVINEN NEUVO (CFO-tyyli):\n"
        vastaus += (
            "Tunnistin, että kysymys liittyy palkan tai osingon jakoon. "
            "Ennen lopullista suositusta tarvitsen seuraavat luvut: 1) Netto-/bruttopalkkaehdotus tai yhtiön voittoeuromäärä, 2) Osakkaan omistusosuus, 3) Mahdolliset vähennykset/yrityskulut.\n"
        )
        vastaus += (
            "Annan tässä laskentamallin (esimerkki ilman oletuksia):\n"
            "- Vaihtoehto A: Maksetaan palkkaa X euroa -> yhtiö vähentää X, osakas maksaa henkilökohtaisen verotuksen.\n"
            "- Vaihtoehto B: Jaetaan osinkoa Y euroa -> osinko maksetaan yhtiön voitosta, josta yhteisö on jo maksanut veroa.\n"
        )
        # Yritä etsiä kannasta yhteisövero- tai lähdeveroilmaisuja numeerisesti
        try:
            tax_search = collection.query(query_texts=["yhteisövero"], n_results=3)
            percents = []
            import re
            for t in tax_search.get('documents', [[]])[0]:
                m = re.search(r"(\d{1,2})\s?%", t)
                if m:
                    percents.append(m.group(1) + "%")
            if percents:
                vastaus += f"Kannasta löytyneet veroprosenttiviitteet: {', '.join(sorted(set(percents)))}. Käytä näitä tai vahvista oikeat prosentit.\n"
        except Exception:
            pass

        vastaus += "Kun annat numerot, laske/vertailen kokonaisverorasituksen (yhtiö + henkilö) ja ehdotan verotuksellisesti järkevintä mallia.\n\n"

    # Jos tulkinnanvarainen, korosta HE- ja KHO-lähteiden käyttö
    if is_tulkinnanvarainen:
        vastaus += (
            "HUOM: Tämä vaikuttaa tulkinnanvaraiselta. Tarkastelen erityisesti Hallituksen esityksen (HE) perusteluita ja KHO:n vastaavia ratkaisuja lain hengen selvittämiseksi. "
            "Tarkista seuraavat HE/KHO-lähteet yllä ja ilmoita, haluatko että laadin lyhyen tulkinta-argumentaation (lähteiden perusteella).\n"
        )

    return vastaus

if __name__ == "__main__":
    mcp.run()