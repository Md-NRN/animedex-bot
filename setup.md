# AnimeDex World Automation — v3 integration package

## Important status
Local configuration defaults to `DRY_RUN=true`; the scheduled GitHub Actions workflow uses `DRY_RUN=false`, creates Blogger drafts, refreshes eligible drafts, syncs upcoming anime, and updates live anime labels/status.

## Included
- 1200x630 thumbnail generator (`src/thumbnail.py`) using the AniList cover image on the left and the title, season/studio, and AnimeDex World branding on the right. Cloudinary hosts the finished thumbnail.
- AniList metadata/schedule discovery.
- Gemini article generation using AnimeDex World section guidance, with the longer season-aware overview and editorial review format.
- Verified AniList audience score/review counts and optional TMDB rating/review counts. Crunchyroll's public page may be linked, but no public review feed is available to this automation.
- Blogger post scan and normalized title/alias duplicate protection.
- Existing incomplete draft enrichment path, using the same fixed section template and branded thumbnail.
- Episode/status and label updates for posts containing explicit `ADW:EPISODE_TRACKER_START/END` markers. New drafts are given these markers automatically.
- Upcoming Anime sync from a dedicated AniList not-yet-released query.

## GitHub secrets
Add:
- `G_CLIENT_ID`
- `G_CLIENT_SECRET`
- `G_REFRESH_TOKEN`
- `GEMINI_API_KEY`
- `TMDB_API_KEY` (optional; required for TMDB ratings and review counts)
- `BLOG_ID`
- `PANEL_API_URL`
- `PANEL_ADMIN_KEY`

Do not upload `.env`, OAuth token JSON, or secret values to GitHub.

## First run
1. Upload all files to repository root.
2. For a preview, temporarily set workflow `DRY_RUN=true`; the workflow's live setting updates only posts with episode markers.
3. Run Actions > AnimeDex World Automation > Run workflow.
4. Inspect logs and generated `output/thumbnails` artifacts (the workflow currently does not upload artifacts).
5. Validate Blogger API access before enabling writes.

## Enable draft creation
After the dry-run succeeds, change workflow environment `DRY_RUN` to `"false"`. New posts are still inserted as drafts.

## Automatic live episode/status updates
The scheduled GitHub Actions workflow enables live updates. It refreshes labels whenever AniList status or metadata changes, even when the article has no episode tracker. Episode-table updates are limited to the explicit `ADW:EPISODE_TRACKER_START/END` block, and article body outside that block is not rewritten. Preview updates by temporarily setting `DRY_RUN` to `"true"`.

## Existing incomplete drafts
The scheduled workflow enriches exact-title matched drafts that are short or contain obvious missing-information placeholders. It does not identify every draft with a vague title or infer a season from ambiguous text. Drafts remain drafts and are not published by the bot.

## Thumbnail hosting
The bot downloads the anime cover image from AniList, creates a branded 1200x630 thumbnail locally at `output/thumbnails/<anilist_id>.jpg`, then uploads it to Cloudinary using `CLOUDINARY_CLOUD_NAME` and `CLOUDINARY_UPLOAD_PRESET`. No Google image-search credentials are used. A branded overlay does not change the source image's license; check that each image is appropriate to reuse.

## Upcoming Admin API
`src/panel.py` sends `{action, adminKey, ...}` as JSON and reads the active list via the deployed Apps Script. Confirm the deployment's `doPost` contract if sync logs show an API error. The sync adds AniList `NOT_YET_RELEASED` anime (including cover URLs), fills unavailable announcement fields with `TBA`, and refreshes saved panel rows by AniList ID so new release dates, seasons, studios, episode counts, and other metadata flow through automatically. Existing rows are refreshed before new rows are added. Optional image/link fields remain blank until a valid URL is available.

## Ratings and reviews
Article overviews use AniList season relations, staff, character/voice-actor credits, genres, source, release data, and available streaming links. The editorial numeric scores are subjective AnimeDex World assessments, not platform ratings. The article shows AniList's score and review counts when available; TMDB data requires the optional `TMDB_API_KEY` repository secret. Crunchyroll has no supported public review feed in this bot, so its score/review entry remains TBA while an official Crunchyroll link may be included. External review text is not copied into posts.

## Known limitations to resolve before production
- Exact title matching only; season-aware fuzzy matching and duplicate resolution need a confirmed title/season policy.
- AniList's nextAiringEpisode is a schedule, not proof that an episode is available on every streaming service.
- AniList FINISHED status is the completion signal; it may represent the series entry, not necessarily a particular season's final episode.
- Existing live posts are not rewritten wholesale. Only the explicit machine-owned tracker block can be updated.
- The Apps Script integration needs your actual deployed API schema to safely map IDs and fields.
- Gemini output is parsed as JSON; model formatting errors should be handled with retries/validation before production.
