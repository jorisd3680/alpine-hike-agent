# 🏔 Alpine Hike Agent

Een AI-agent die een Instagram-pagina over hikes in Oostenrijk en Zwitserland opbouwt, voor mensen van 20 tot 50 jaar.

**Wat hij doet**

1. Kiest een hike. Hikes met jullie **eigen foto's** krijgen voorrang, anders komt er een uit de startlijst (24 bekende hikes) en wisselt hij af tussen Oostenrijk en Zwitserland.
2. Kiest een foto: eerst jullie eigen foto's, anders een vrij bruikbare foto van Wikimedia Commons (fotograaf en licentie komen in de caption). Optioneel ook Pexels, als je een Pexels-key hebt.
3. Laat Claude een caption schrijven in het Engels en het Nederlands, met een openingszin die opvalt, een praktische tip, een vraag aan de volgers en 5 hashtags.
4. Stuurt het concept naar jou op **Telegram** met knoppen: ✅ Plaatsen · ❌ Weg · 🖼 Andere foto · ✏️ Nieuwe tekst.
5. Plaatst goedgekeurde posts op vaste tijden (standaard 8:00 en 19:00) via de **officiële Instagram API**.

Alles draait gratis op **GitHub Actions**, dus je computer mag uit staan.

**Wat hij bewust niet doet:** automatisch volgen, liken of reageren. Dat is tegen de regels van Instagram en leidt snel tot een geblokkeerd account. Groei komt van regelmatig goede posts; zie de tips onderaan.

---

## Wat je nodig hebt (± 45 minuten instellen)

| Wat | Kost | Waarvoor |
|---|---|---|
| Instagram Creator- of Business-account | gratis | posten via de API |
| Meta-ontwikkelaarsapp | gratis | toegangstoken voor Instagram |
| Telegram-bot | gratis | goedkeuren vanaf je telefoon |
| Anthropic API-key | een paar cent per post | captions schrijven |
| Pexels API-key (optioneel) | gratis | stockfoto's als aanvulling |
| GitHub-account | gratis | de agent laten draaien |

---

## Stap 1 – Instagram omzetten naar een professioneel account

In de Instagram-app: **Instellingen → Accounttype en tools → Overstappen naar professioneel account**. Kies *Creator* (of *Business*). Een Facebook-pagina is niet nodig.

## Stap 2 – Instagram-toegangstoken

1. Ga naar [developers.facebook.com](https://developers.facebook.com) → **My Apps → Create App**. Naam: `Alpine Hike Agent`, use case **"Manage messaging & content on Instagram"**, geen business portfolio.
2. Klik op het dashboard op **Customize the Manage messaging & content on Instagram use case** en kies links **API setup with Unified login**.
3. **Configure your app → Create new configuration**. Controleer dat `instagram_content_publish` erbij staat, kies **Use this configuration**, vul als Redirect URL `https://github.com/` in en klik **Save**.
4. **Generate access tokens → Add account**: nodig je hike-account uit als **Instagram Tester**.
5. Ga op **instagram.com** (in de browser, ingelogd als het hike-account) naar **Instellingen → Websitemachtigingen → Apps en websites → Testuitnodigingen** en accepteer.
6. Terug in Meta: klik **Generate token**, log in en kopieer het token (je ziet het maar één keer). Noteer ook het **Instagram account ID** uit de tabel.

> De app blijft in ontwikkelmodus; publiceren of App Review is niet nodig voor je eigen account.
> Meta verandert deze schermen geregeld. Zie je andere namen, zoek dan naar "Instagram API with Unified Login".
> Heb je een oudere app met "API setup with Instagram login"? Zet dan de variabele `IG_API_HOST` op `graph.instagram.com`.

## Stap 3 – Telegram-bot

1. Open Telegram, zoek **@BotFather**, stuur `/newbot` en volg de stappen. Je krijgt een **bot token**.
2. Stuur je nieuwe bot een bericht (bv. `hallo`).
3. Open in je browser `https://api.telegram.org/bot<JOUW_TOKEN>/getUpdates` en zoek `"chat":{"id":123456789`. Dat getal is je **chat ID**.

Alleen berichten uit deze chat worden uitgevoerd; anderen kunnen je bot dus niet besturen.

## Stap 4 – API-keys

- **Anthropic:** [console.anthropic.com](https://console.anthropic.com) → API Keys. Zet er een klein tegoed op (bv. € 5, dat is genoeg voor maanden).
- **Pexels (optioneel):** [pexels.com/api](https://www.pexels.com/api/). Pexels geeft momenteel geen nieuwe keys uit. Zonder key gebruikt de agent alleen jullie eigen foto's; zodra ze op zijn, krijg je één melding per dag op Telegram.

## Stap 5 – GitHub

1. Maak een **nieuwe publieke repository** aan (bv. `alpine-hike-agent`).
   *Waarom publiek?* Instagram moet jullie eigen foto's kunnen downloaden via een openbare link. Je keys staan als *secrets* opgeslagen en zijn **niet** zichtbaar. Publieke repo's krijgen bovendien onbeperkt gratis Actions-minuten.
2. Upload alle bestanden uit deze zip, **inclusief de verborgen map `.github`**: pak de zip uit op je computer en sleep de inhoud naar **Add file → Upload files**. Zie je `.github` niet, zet dan "verborgen bestanden tonen" aan (Mac: `Cmd+Shift+.`).
3. Ga naar **Settings → Secrets and variables → Actions → New repository secret** en voeg toe:

| Naam | Waarde |
|---|---|
| `ANTHROPIC_API_KEY` | je Anthropic-key |
| `PEXELS_API_KEY` | je Pexels-key (weglaten als je er geen hebt) |
| `TELEGRAM_BOT_TOKEN` | token van BotFather |
| `TELEGRAM_CHAT_ID` | je chat ID |
| `IG_ACCESS_TOKEN` | Instagram access token |
| `IG_USER_ID` | Instagram user ID |
| `GH_PAT` | alleen nodig bij een oude Instagram Login-app (zie hieronder) |

   **GH_PAT (meestal niet nodig):** GitHub → je profielfoto → **Settings → Developer settings → Fine-grained tokens → Generate new token**. Alleen deze repository, rechten: **Secrets: Read and write**.

4. Ga naar **Settings → Actions → General** en zet **Workflow permissions** op *Read and write permissions*.
5. Test de verbinding: tabblad **Actions → Verbinding testen → Run workflow**. Je krijgt een Telegram-bericht met de naam van je Instagram-account.
6. Zet eerst jullie eigen foto's in de repo (stap 6), anders heeft de agent zonder Pexels niets om te posten. Ga daarna naar het tabblad **Actions**, open **Instagram agent** en klik **Run workflow**. Binnen een minuut krijg je je eerste concept op Telegram (tussen 9:00 en 21:00).

## Stap 6 – Jullie eigen foto's toevoegen

Zie [`photos/LEESMIJ.md`](photos/LEESMIJ.md). Kort samengevat: maak een map per hike in `photos/`, zet er foto's in en eventueel een `info.txt` met naam, land, regio en jullie persoonlijke tips. Upload via GitHub (**Add file → Upload files**, met de map in het pad, bv. `photos/seealpsee-2024/`).

Elke foto wordt één keer gepost. Met 2 posts per dag heb je dus ± 60 foto's per maand nodig; wil je rustiger beginnen, zet dan `POST_HOURS` op `19` (1 post per dag).

Tip: kies per hike je 5 à 10 beste foto's in plaats van alles. Een GitHub-repo blijft het best onder ± 1 GB.

---

## Reels (video's)

Ongeveer één op de drie concepten wordt een **Reel**: een staande video van 1080x1920.

- **Eigen filmpjes**: zet een `.mp4` (of `.mov`) in de map van een hike, bv.
  `photos/limmernsee-muttsee/uitzicht.mp4`. De agent kort hem in tot 30 seconden en maakt
  hem staand; liggende video's krijgen een vage achtergrond. Max. 25 MB per bestand via
  de GitHub-website. Het geluid wordt standaard weggelaten (geen gesprekken of wind).
- **Diashow**: heeft een hike minstens 5 eigen foto's, dan maakt de agent er ook een
  diashow-Reel van met een rustige zoom en zachte overgangen.
- Op Telegram zie je de video zelf. **🖼 Andere foto/versie** maakt een andere versie,
  **/reel** maakt meteen een Reel.
- **Muziek**: zet een paar rechtenvrije nummers (`.mp3`) in een map `music/` in de repo,
  bv. van Pixabay Music. De agent zet er telkens één onder de Reel, met een zachte fade.
  Zonder die map worden Reels stil. Nummers uit de muziekbibliotheek van Instagram kan
  de agent niet toevoegen (dat laat de Instagram-API niet toe).
- **📲 Zelf plaatsen**: wil je een Reel met een trending nummer? Tik op die knop. Je krijgt
  de video zonder muziek en de tekst, en plaatst hem zelf in de Instagram-app.

## Dagelijks gebruik (op Telegram)

- Er staan altijd 3 concepten klaar (wachtend of ingepland). Keur je er een goed of gooi je er een weg, dan maakt de agent een nieuw concept.
- **✅ Plaatsen** zet het concept in de wachtrij voor het volgende posttijdstip.
- `/nieuw` maakt meteen een nieuw concept, `/postnu` plaatst het oudste goedgekeurde concept nu, en `/status` geeft een overzicht.
- Gaat er iets mis, dan krijg je een melding op Telegram.

## Instellingen aanpassen

Onder **Settings → Secrets and variables → Actions → Variables** (allemaal optioneel):

| Variabele | Standaard | Betekenis |
|---|---|---|
| `POST_HOURS` | `8,19` | uren waarop geplaatst wordt (Belgische tijd) |
| `GENERATE_HOURS` | `9-21` | wanneer je nieuwe concepten mag krijgen |
| `DRAFT_BUFFER` | `3` | hoeveel concepten er klaarstaan |
| `MAX_HASHTAGS` | `5` | Instagram staat er sinds eind 2025 maar 5 toe |
| `PREFER_OWN_PHOTOS` | `true` | eigen foto's eerst |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | model voor de captions |
| `IG_GRAPH_VERSION` | `v26.0` | versie van de Instagram API, verhogen als Meta een versie uitfaseert |

Hikes toevoegen of aanpassen kan in `agent/hikes.json`. **Controleer de feiten in die lijst even:** de agent gebruikt alleen wat erin staat en verzint zelf geen afstanden of hoogtes, maar wat erin staat moet wel kloppen.

## Lokaal testen (optioneel)

```bash
pip install -r requirements.txt
DRY_RUN=1 python -m agent.main new    # nep-API's, niets wordt echt verstuurd
```

---

## Tips om 20- tot 50-jarigen aan te trekken

- **Vaste regelmaat** (1 à 2 posts per dag) is belangrijker dan perfectie.
- **Eigen foto's met "wij"-verhaal** scoren beter dan stockfoto's: mensen volgen mensen.
- **Bewaarbare posts** (praktische tips, "bewaar dit voor je zomervakantie") worden het meest gedeeld en opgeslagen, en daar beloont het algoritme je voor.
- Reageer zelf op reacties in het eerste uur na een post.
- Reels groeien het snelst. Zet af en toe een korte clip van een hike online; dat kan de agent later ook leren.
- Plaats in de winter "plan je zomer"-posts. Mensen zitten dan juist hun vakantie te plannen.
