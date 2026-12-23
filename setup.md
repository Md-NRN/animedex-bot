# AnimeDex World Automation — v3 integration package

## Important status
This is an integration-ready code foundation, not a verified production deployment. Test with `DRY_RUN=true` first. The workflow intentionally keeps live writes disabled and dry-run enabled until you change the workflow after validating API access and your Apps Script contract.

## Included
- Original 1200x630 thumbnail generator (`src/thumbnail.py`); it uses generated gradients/shapes and does not copy official anime artwork.
- AniList metadata/schedule discovery.
- Gemini article generation using AnimeDex World section guidance.
- Blogger post scan and exact-title duplicate protection.
- Existing draft enrichment path.
- Safe episode/status update path only for posts containing explicit `ADW:EPISODE_TRACKER_START/END` markers.
- Upcoming Admin API adapter stub.

## GitHub secrets
Add:
- `G_CLIENT_ID`
- `G_CLIENT_SECRET`
- `G_REFRESH_TOKEN`
- `GEMINI_API_KEY`
- `BLOG_ID`
- `PANEL_API_URL`
- `PANEL_ADMIN_KEY`

Optional repository variable:
- `THUMBNAIL_PUBLIC_BASE_URL`

Do not upload `.env`, OAuth token JSON, or secret values to GitHub.

## First run
1. Upload all files to repository root.
2. Keep workflow values `DRY_RUN=true`, `AUTO_UPDATE_LIVE_POSTS=false`.
3. Run Actions > AnimeDex World Automation > Run workflow.
4. Inspect logs and generated `output/thumbnails` artifacts (the workflow currently does not upload artifacts).
5. Validate Blogger API access before enabling writes.

## Enable draft creation
After the dry-run succeeds, change workflow environment `DRY_RUN` to `"false"`. New posts are still inserted as drafts.

## Enable automatic live episode/status updates
Only after reviewing the exact Blogger update behavior:
1. Set `DRY_RUN` to `"false"`.
2. Set `AUTO_UPDATE_LIVE_POSTS` to `"true"`.
3. Keep in mind only posts containing the explicit episode tracker markers are modified. Existing older posts without markers are left unchanged.
4. Add those markers manually or run a reviewed migration that inserts a tracker section. Do not blindly rewrite all live posts.

## Existing incomplete drafts
The bot scans Blogger posts and can enrich exact-title matches when it has enough metadata. It does not safely identify every draft with a vague title, nor can it infer a season from ambiguous text. Review output before allowing writes.

## Thumbnail hosting
The thumbnail is generated locally at `output/thumbnails/<anilist_id>.jpg`. For Blogger to display it, host the file at a stable public URL and set `THUMBNAIL_PUBLIC_BASE_URL` to the matching base URL. GitHub Actions does not automatically publish these images in this package. Configure GitHub Pages or a dedicated image host before expecting thumbnail URLs to work.

## Upcoming Admin API
`src/panel.py` is a generic adapter and currently sends `{action, adminKey, ...}` as JSON. Your Apps Script deployment may expect query parameters or a different key field. Confirm the deployed `doPost` contract and adjust this adapter before enabling list/update/delete operations. No upcoming sheet mutation is performed by default.

## Known limitations to resolve before production
- Exact title matching only; season-aware fuzzy matching and duplicate resolution need a confirmed title/season policy.
- AniList's nextAiringEpisode is a schedule, not proof that an episode is available on every streaming service.
- AniList FINISHED status is the completion signal; it may represent the series entry, not necessarily a particular season's final episode.
- Existing live posts are not rewritten wholesale. Only the explicit machine-owned tracker block can be updated.
- The Apps Script integration needs your actual deployed API schema to safely map IDs and fields.
- Gemini output is parsed as JSON; model formatting errors should be handled with retries/validation before production.
