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
