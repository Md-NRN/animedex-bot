# AnimeDex World Bot: Full Step-by-Step Guide

Shomoy lagbe: prothom bar ~30-40 minute. Tarpor ar kichu korte hobe na.
Lagbe: PC (Windows/Mac/Linux), Python 3.10+, ekta Google account (je account e blog ta), ekta GitHub account.

---

## Bot ki kore, ki kore na

| Auto (bot) | Manual (tumi) |
|---|---|
| Overview, release info, cast table, streaming links, FAQ er data-based answer | Story, Character description, Animation, Review, Final Thoughts (🟨 "WRITE HERE" box) |
| Thumbnail, Blogger labels (Ongoing / Upcoming / Anime / Movies + genre) | Custom Permalink + Search Description (SEO box theke Blogger settings e copy) |
| Episode table + status update, Upcoming -> Ongoing label change | Publish button |

Publish korar age: lekha bhore, **"WRITE HERE" box gulo ar SEO Details box delete koro**.

---

## PART 1: Python ready kora (PC te)

1. Terminal/CMD khule likho: `python --version` (3.10 ba tar upore hote hobe). Na thakle python.org theke install koro. Windows e install er shomoy **"Add Python to PATH" tick dao.**
2. Zip ta extract koro. Folder er naam `anime_blog_bot`.

## PART 2: GitHub repo toiri

1. github.com e login koro. Upore **+ → New repository.**
2. Repository name: `animedex-bot`. **Public** select koro (Actions free thakbe, ar thumbnail gulo Blogger e dekhabe).
3. **Create repository.**
4. Repo page e **"uploading an existing file"** link e click koro.
5. `anime_blog_bot` folder er **bhitorer shob file ar folder** drag kore dao (`main.py`, `get_token.py`, `requirements.txt`, `state.json`, `SETUP.md`, `.gitignore`, `thumbs` folder, `.github` folder).
   - ⚠️ `.github` hidden folder. Windows e File Explorer → View → Show → Hidden items on koro.
   - Browser upload e folder drop korle onekshomoy hidden folder jay na. Tokhon: repo te **Add file → Create new file** → naam e likho `.github/workflows/anime-bot.yml` (slash dile folder hoye jay) → `anime-bot.yml` er content paste koro → Commit.
6. **Commit changes.**
7. Check: repo te `.github/workflows/anime-bot.yml` file ta dekha jachhe ki na.

## PART 3: Google Cloud te Blogger API chalu kora

1. console.cloud.google.com e jao (blog er Google account diye login).
2. Upore project dropdown → **New Project** → Name: `animedex-bot` → **Create.** Tarpor oi project select koro.
3. Left menu → **APIs & Services → Library.** Search: `Blogger API v3` → **Enable.**
4. **APIs & Services → OAuth consent screen** (ba "Google Auth Platform"):
   - User type: **External** → Create.
   - App name: `AnimeDex Bot`. User support email ar developer email: tomar email. Save.
   - Scopes step: kichu add korte hobe na, next.
   - Test users: tomar nijer Gmail add koro. Save.
5. ⚠️ **SOBCHEYE JORURI:** Consent screen e **Publishing status: "Testing"** thakle token **7 din e expire** hoy ar bot bondho hoye jabe. **"Publish app" / "In production"** e change koro. "Unverified app" warning asbe, tumi nijer account er jonno, seta ignore korte paro.
6. **APIs & Services → Credentials → Create Credentials → OAuth client ID.**
   - Application type: **Desktop app**. Name: `animedex-desktop`. Create.
   - **Download JSON** → file er naam bodlay `client_secret.json` koro.
7. `client_secret.json` ta `get_token.py` er pashe rakho (PC er folder e). GitHub e upload korba **na**.

## PART 4: Refresh token neoa (ekbar)

1. Terminal e `anime_blog_bot` folder e jao: `cd path/to/anime_blog_bot`
2. `pip install google-auth-oauthlib`
3. `python get_token.py`
4. Browser khulbe → blog er owner account diye login → "Google hasn't verified this app" asle **Advanced → Go to AnimeDex Bot (unsafe)** → Blogger access **Allow**.
5. Terminal e 3 ta line print hobe: `G_CLIENT_ID`, `G_CLIENT_SECRET`, `G_REFRESH_TOKEN`. **Copy kore ekhane rakho** (notepad e), kauke dio na. Amake-o dio na.

## PART 5: GitHub Secrets

1. Repo → **Settings → Secrets and variables → Actions → New repository secret.**
2. Ei 3 ta add koro (Name exactly eta, Secret = Part 4 er value):
   - `G_CLIENT_ID`
   - `G_CLIENT_SECRET`
   - `G_REFRESH_TOKEN`
3. (Optional) `BLOG_ID`: Blogger dashboard URL e `blogID=123456...` thake. Na dile bot nijei blog URL theke ber kore nibe.
4. Repo → **Settings → Actions → General → Workflow permissions → "Read and write permissions"** → Save.

## PART 6: Je anime er post tumi age nijer haate likhechho, oigulo skip koro

Na korle bot oi anime er **duplicate draft** banabe.

1. anilist.co te anime ta search koro. URL: `anilist.co/anime/`**`151807`**`/...`. Oi number ta AniList ID.
2. Repo → `state.json` → pencil (edit) icon. Likho:
```json
{
  "151807": { "skip": true },
  "12345": { "skip": true }
}
```
3. Commit changes.

## PART 7: Prothom run

1. Repo → **Actions** tab. (Prothombar "I understand my workflows, enable them" click korte hote pare.)
2. Left e **AnimeDex World Bot → Run workflow → Run workflow.**
3. 1-3 minute por sobuj ✅ asle hoyeche. Lal ❌ hole oi run e click kore log dekho ar amake error ta pathao.
4. Blogger → **Posts → filter: Drafts.** Max 5 ta draft pabe.

## PART 8: Draft theke publish (protibar)

1. Draft kholo. Upore thumbnail, tarpor tomar format er shob section.
2. 🟨 **"WRITE HERE"** box gulo tomar lekha diye replace koro (ba amake anime er nam bole lekha chaiye nao).
3. Nichey **🔎 SEO Details** box theke copy koro:
   - **Post settings (right sidebar) → Permalink → Custom Permalink** = SEO box er `Custom Permalink`
   - **Search description → Yes** = SEO box er `Search Description`
4. SEO Details box ta **delete** koro.
5. Image upload korte chaile gallery section e nijer image dao.
6. **Publish.**

## PART 9: Auto update kivabe kaj korbe

Bot proti 6 ghontay:
- Tracked anime gulo check kore. Notun episode release hole post er **schedule table ar status** auto update kore (published post e live).
- Anime **Upcoming → Airing** hole post er label **Upcoming theke Ongoing** e bodle dey (tomar menu er `Upcoming`/`Ongoing` label page o tai auto thik hoye jay).
- Anime shesh hole shesh bar update diye oi post track kora bondho kore.
- Notun popular anime paile (max 5/run) notun draft baniye rakhe.

⚠️ Blogger **HTML view** e `id="adx-schedule"` ar `id="adx-status"` wala duita element delete korba na. Baki shob tumi edit korte paro, bot oigulo chhoy na.

## Settings bodlano

`main.py` er upore:
- `MIN_POPULARITY`: kom number = beshi (kom-known) anime. Beshi number = shudhu boro anime.
- `MAX_NEW_PER_RUN`: ekbar e koto draft (workflow file e-o ache).
- Cron `0 */6 * * *` (workflow file): koto ghonta por por run.

## Shomoshsha hole

| Shomoshsha | Karon / Solution |
|---|---|
| Run ❌, `invalid_grant` | Token expire. Consent screen "In production" kora hoyni. Part 3 step 5 kore Part 4 abar koro |
| Run ❌, `403` / `accessNotConfigured` | Blogger API Enable kora hoyni (Part 3 step 3) |
| Run ❌, `push` error | Part 5 step 4 (write permission) |
| Kono draft hoy na | `MIN_POPULARITY` onek beshi, ba sob already `state.json` e ache |
| Thumbnail Blogger e dekhay na | Repo **public** na, ba thumbs folder e file nai |
| Schedule off hoye gese | 60 din repo te kono activity na thakle GitHub schedule off kore. Actions → Run workflow manually chalao |

## PART 10: Upcoming Anime panel sync

Bot tomar admin panel er Google Apps Script API diye:
- **Add:** popular upcoming/announced anime list e na thakle add kore (max 10 ta/run).
- **Remove:** list er je entry te AniList URL ache, oi anime airing/finished hole delete kore.
- **Link:** blog post publish hole "AnimeDex Post URL" auto bhore dey.

Je entry te AniList URL nai, bot oigulo **kokhono chhoy na**. Tumi hate delete kora anime bot abar add kore na.

GitHub Secrets e duita add koro:
- `PANEL_API_URL` = tomar panel code er `API_URL` (script.google.com/macros/s/.../exec)
- `PANEL_ADMIN_KEY` = admin panel login e ja password/key dao

Secrets na dile panel step skip hoy, baki bot thik cholbe. Prothom bar e `DRY_RUN` e dekhe nite paro (Part 11).

## PART 11: Local test (optional, safe)

`DRY_RUN=1 python main.py` (Windows PowerShell: `$env:DRY_RUN="1"; python main.py`) Blogger ba panel e kichu likhbe na. Draft HTML `preview/` folder e save hobe, panel er add/remove shudhu print hobe.

## PART 12: Free AI diye text auto-fill (Gemini)

Bot Introduction, Story, Character paragraph, Animation, Worth Watching ar Final Thoughts auto likhe dey. Shob free, kintu **ekdom bhul-hin noy, tai tumi review kore publish korba.**

1. aistudio.google.com/apikey e jao (Google account diye login). **Create API key** click koro, key copy koro.
2. GitHub repo → Settings → Secrets and variables → Actions → New repository secret: Name `GEMINI_API_KEY`, Secret = oi key.
3. Repo te notun `writer.py` upload koro, ar `main.py` ar `.github/workflows/anime-bot.yml` replace koro.
4. Key na thakle, ba free limit shesh hole, draft e ager moto yellow "WRITE HERE" box thake. Bot bhenge jay na.

Bot model er naam nijei khuje nay (Google model er naam onek bodlay). Chaile fixed korte `GEMINI_MODEL` secret/env dao.

Je section gulo ami ichchha kore auto kori ni: Fan Reaction, AnimeDex Review, OP/ED songs, Gallery, Dub/Sub, Achievements. Karon AniList e oi data nai, ar AI ke likhte dile bhul bahana ba nokol fan comment toiri korbe.

## Age toiri hoye jaoa draft e AI text boshate chaile

1. Blogger e oi draft gulo delete koro.
2. `state.json` er file `{}` koro (ar je gulo `skip` koreccho oigulo rekhe dao).
3. Actions → Run workflow.

## PART 13: Duplicate bondho, details bhora, post + URL auto (notun)

**Duplicate kivabe bondho hoy**
- "Season 2", "2nd Season", "Second Season", "S2" bot ekই jinish dhore. Season 1 ar Season 2 kokhono mishay na.
- Add korar age bot panel er shob row (title, Japanese title, alternative title, MAL/AniList link) milay.
- Blog er shob post (published + draft) o milay. Jei anime er post age theke ache, notun draft banay na, oi post ta-ke-i use kore.
- Tomar nijer haate dewa row (AniList link nai) bot AniList e khuje link bosay (`anilistUrl`, `malUrl`), tai oigulo airing hole auto remove hoy. Bonde ager bot er banano duplicate row thakle **bot nijer copy ta delete kore, tomar row rekhe dey.** Eta bondho korte secret `PANEL_LINK_MANUAL` = `0`.

**Details kivabe bhore**
- Episodes, Duration, Age Rating, Banner, Studio, Genres, Trailer: AniList → na thakle Jikan (MyAnimeList) theke.
- Banner na thakle trailer er thumbnail, tao na thakle poster.
- Je field e tumi kichu likhe diyecho oita bot kokhono bodlay na, shudhu **faka** field bhore. Proti 2 din e notun info ashle bhore.
- Kono data kothao na thakle field faka thake. Bot kichu banay na.

**Post + URL**
- Panel e je anime row ache (AniList link shoho), tar jonno ekta post thakbe: age theke thakle seta, na thakle notun draft.
- Draft er URL tokhon nai. Tumi publish korle proti 6 ghontar run e "AnimeDex Post URL" auto bhore jay.

**Airing suru hole**
- Panel row: Upcoming list theke delete hoy.
- Post: status line, episode table ar label (`Upcoming` → `Ongoing`) auto bodlay. Lekha (AI text) ta static, tai status related kotha tate likha hoy na.
- Tomar nijer lekha post e `adx-status`/`adx-schedule` marker nai, tai oigulo auto update hoy na (shudhu panel e URL link hoy).

## PART 14: Tomar nijer haate dewa row/post, finish hole ki hoy, draft

**Panel row (tumi nijer haate add korle-o)**
- AniList e khuje link bosay, tarpor proti 2 din e check kore: release date, season, episodes, duration bodlale row update kore (log e `'old' -> 'new'` dekhay).
- AniList e shudhu mash/year thakle ar tomar row te purno tarikh thakle, tomar tarikh **rekhe dey**.
- Kono row bot ke chhute na dite chaile: `panel_state.json` e `"locked": ["ROW_ID"]` (row id panel er table e anime er nichey chhoto lekha).
- Airing shuru hole row delete hoy.

**Post (tumi nijer haate likhle-o)**
- Bot post ta chine nile (title match kore) prothom bar ekta "📡 Live Status" box prothom heading er age boshay. **Tomar lekha kichu chhuy na.** Tarpor oi box status, episode table ar label auto update kore.
- Nijer purono "Episode Release Schedule" table thakle seta tumi nijer haate muchte paro, box ta rekhe.
- Bonde korte: `ADOPT_MANUAL_POSTS` = `0`. Ekta post bad dite `state.json` e oi anime er entry te `"noadopt": true`.

**Anime shesh hole**
- Status: `Completed (finished airing <date>)`.
- Label: `Ongoing` ba `Upcoming` soriye `Completed` boshe (nam bodlate `FINISHED_LABEL`, ba `""` dile shudhu Ongoing soray).
- Tarpor bot oi post track kora bondho kore. Panel e age-i row soriye gese (airing er shuru te).

**Draft**
- Tumi delete korba na. Draft e status, episode, date, label shob auto update hoy. Je anime ta chao na shudhu oi draft ta Blogger e delete koro, bot ar banabe na.
