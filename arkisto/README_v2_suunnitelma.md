# Laki-agentti v2.0 - Tekninen Määrittely ja Toteutussuunnitelma

Tämä dokumentti määrittelee Laki-agentin päivityksen versiosta 1.0 versioon 2.0. Tavoitteena on muuntaa järjestelmä pelkästä lakitietopankista strategiseksi veroasiantuntijaksi (Agentic RAG).

## 1. PROJEKTIN TAVOITE

**Päätavoite:** Laajentaa VeroAgentin kyvykkyyksiä siten, että se ei ainoastaan palauta lakitekstiä, vaan kykenee:
1.  **Tunnistamaan riskejä:** Huomauttamaan oikeudellisista riskeistä (esim. peitelty osinko, veronkiertopykälä).
2.  **Optimoimaan:** Ehdottamaan verotehokkaampia vaihtoehtoja (esim. palkan ja osingon suhde, konserniavustus).
3.  **Perustelemaan:** Käyttämään Hallituksen esityksiä (HE) ja oikeuskäytäntöä (KHO/KVL) lain "hengen" tulkintaan.

---

## 2. TIETOLÄHTEIDEN LAAJENNUS (Scope)

Järjestelmän tietopohjaa laajennetaan seuraavilla spesifeillä lähteillä.

### A. Uudet Lait (Finlex Statute API)
Seuraavat lait haetaan ja indeksöidään kokonaisuudessaan tai valituin osin:
*   **Lähdeverolaki (1551/1995):** Kansainvälisen verotuksen perusta.
*   **Perintö- ja lahjaverolaki (378/1940):** Sukupolvenvaihdokset.
*   **Laki konserniavustuksesta verotuksessa (825/1986):** Tulosjärjestelyt.
*   **Kiinteistöverolaki (654/1992):** Kiinteistövarallisuus.
*   **Laki verotusmenettelystä (1558/1995):** Prosessioikeus, veronkorotukset.
*   **Arvopaperimarkkinalaki (746/2012):** Valitut luvut (esim. liputusvelvollisuus, sisäpiirintieto liittyen verotukseen).

### B. Hallituksen esitykset (HE)
*   Integratiivinen haku: Haetaan yllä olevien lakien sekä TVL, EVL ja AVL keskeisimmät perustelut.
*   Käyttötarkoitus: Lain tarkoituksen selvittäminen tulkinnanvaraisissa tilanteissa.

### C. Oikeuskäytäntö (High Court & KVL)
*   **KHO-veropäätökset (2018–2025):** Vimeisimmät linjaukset (esim. holding-yhtiörakenteet).
*   **Keskusverolautakunnan (KVL) ratkaisut:** Ennakkoratkaisut, jotka ohjaavat verosuunnittelua.

---

## 3. TEKNINEN IMPLEMENTAATIO (`harvester_v2.py`)

Uusi `harvester_v2.py` korvaa vanhat erilliset latausskriptit ja yhdistää logiikan yhteen, robustiin pipelineen.

### A. ID-generointi ja Duplikaattien Hallinta
Ratkaistaan `DuplicateIDError` käyttämällä determinististä tai uniikkia tunnistetta.
*   **Strategia:** `Lähde_Vuosi_Pykala_UUID`
    *   Esim: `Laki_1551-1995_3§_a1b2c3d4`
*   **Toteutus:** Pythonin `uuid.uuid4()` tai `hashlib.md5(content.encode()).hexdigest()` varmistamaan uniikkius, jos pykälätunniste ei riitä (esim. samassa pykälässä useita momentteja eri chunkeissa).

### B. Metadata-rakenne
Lisätään rikastettu metadata priorisointia varten:
```json
{
  "source": "Finlex" | "KHO" | "HE" | "Vero.fi",
  "document_type": "Laki" | "Paatos" | "Esityo" | "Ohje",
  "hierarkia_taso": 1, // 1=Laki (sitovin), 2=KHO/KVL, 3=HE, 4=Ohje
  "vuosi": 2024,
  "aihe": "Lähdevero",
  "pykala": "3 §"
}
```

### C. Chunking-strategia
*   **Lakiteksti:** Pidetään pykäläkohtaisena. Jos pykälä on pitkä (>4000 merkkiä), pilkotaan momenttien mukaan.
*   **HE-aineisto ja Oikeustapaukset:**
    *   Koko: ~3500 merkkiä.
    *   Overlap: 500 merkkiä (kontekstin säilyminen leikkauskohdissa).
    *   Separators: Ensisijaisesti kappaleenvaihdot (`\n\n`).

### D. Embedding-malli
*   Jatketaan `paraphrase-multilingual-MiniLM-L12-v2` -mallilla. Se on todettu riittävän tarkaksi suomen kielelle ja verotusterminologialle.

---

## 4. AGENTIN STRATEGINEN LOGIIKKA (`mcp_vero.py`)

Päivitetään FastMCP-palvelin tukemaan "asiantuntija"-tasoista päättelyä.

### A. "Lain henki" -analyysi
*   **Logiikka:** Jos käyttäjän kysymys on tulkinnanvarainen (esim. "Onko tämä veronkiertoa?"), agentti ohjeistetaan etsimään vastauksia HE-aineistosta ja KHO-ratkaisuista, ei vain lakipykälistä.
*   **Prompt-lisäys:** "Jos laki on epäselvä, tarkista Hallituksen esityksen (HE) perustelut lain tarkoituksesta."

### B. "CFO-proaktiivisuus"
*   Agentti ei ole vain passiivinen hakukone. Sen tulee ehdottaa optimointeja.
*   **Sääntö:** "Jos käyttäjä kysyy osingon nostosta, laske ja vertaa aina myös palkannoston verotusta. Jos 32% lähdevero on sovellettavissa (asiantuntijat), mainitse se."
*   **Sääntö:** "Jos kyse on tappiollisesta toiminnasta, muistuta konserniavustuksen mahdollisuudesta."

### C. Pakolliset Muistisäännöt (System Prompt)
Nämä säännöt "kovakoodataan" agentin ohjeistukseen hallusinaatioiden estämiseksi:
1.  **Kaksinkertainen verotus:** Osinko maksetaan tuloksesta, josta yhteisö on JO maksanut 20% veron.
2.  **YEL vs. TyEL:** YEL-työtulo on yrittäjän itse määrittelemä (tietyin rajoin), eikä se ole suoraan sidottu nostettuun rahapalkkaan. TyEL on sidottu palkkaan.
3.  **Arvonlisävero:** ALV ei ole yritykselle kulu (jos vähennyskelvoton toiminta), vaan läpikulkuerä.

---

## 5. TIETOKANNAN YLLÄPITO

### A. Päivityslogiikka (Upsert)
*   Luodaan skripti, joka osaa lisätä (add) uutta dataa olemassa olevaan kantaan tuhoamatta vanhaa.
*   **Tarkistus:** Ennen lisäystä tarkistetaan ID:n tai sisällön tiivisteen (hash) perusteella, onko dokumentti jo kannassa.
*   **Kokoelma:** `suomen_verolait_monikielinen`

---

## Yhteenveto
Tämä suunnitelma nostaa Laki-agentin kyvykkyyden "Junior Associate" -tasolta "Senior Tax Advisor" -tasolle tuomalla mukaan lainsäätäjän tahdon (HE) ja oikeuslaitoksen tulkinnan (KHO), sekä aktivoimalla agentin tekemään proaktiivisia ehdotuksia.
