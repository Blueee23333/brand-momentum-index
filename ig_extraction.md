# Instagram data extraction: reuse guide

This project's official-account dataset was collected with **Meta's Instagram
API with Facebook Login, using Business Discovery**. The current cleaned panel
contains 12,100 posts across all 30 roster brands. The clean export excludes
post IDs, account usernames, permalinks, comments, commenter data, and
pagination cursors. Browser scraping was not the source of these records.

The local credential is read from the ignored `.env` file as
`INSTAGRAM_ACCESS_TOKEN` (or `META_ACCESS_TOKEN`). A targeted CORSI DESIGN
Business Discovery refresh succeeded on 2026-11-27. Tokens can expire, so
check the result of each refresh and rotate credentials only through local
secret handling. Never send a token through chat, browser output, commands, or
logs. Instagram Public Content Access was added to the Meta app for testing on
2026-11-27; one CORSI hashtag smoke test returned one sampled post. This is
test-mode access, not production approval. Threads still has no configured
authorized token.

## 1. Set up the connection

| Setting | What to use |
| --- | --- |
| API host | `https://graph.facebook.com` over HTTPS |
| API version | The collector defaults to `v27.0`. Set `--graph-version` to a version supported by your Meta app and verify it before collecting. |
| Authentication | A **Facebook User access token** issued for your Meta app. The collector reads `META_ACCESS_TOKEN` and sends it as `Authorization: Bearer <token>`. |
| Permissions | `instagram_basic`, `instagram_manage_insights`, and `pages_read_engagement` for Business Discovery; add `pages_show_list` if listing your Pages. App roles, app review/access level, and Page access depend on your setup. |
| `--ig-user-id` | The numeric API ID of **your own authorized Instagram professional account**, linked to a Facebook Page you can access. This is not the target brand's ID, your Facebook Page ID, or your Instagram handle. |
| Target accounts | Public Instagram Business or Creator accounts, identified by bare usernames such as `aesop`. Business Discovery does not provide access to private or personal accounts. |

1. Link your Instagram Business or Creator account to a Facebook Page you can
   access. In the Meta Developer dashboard, configure your app for **Instagram
   API with Facebook Login**, not Instagram Login; the tokens and permissions
   are different.
2. In [Graph API Explorer](https://developers.facebook.com/tools/explorer/),
   select your app and a supported Graph API version. Generate a Facebook User
   token with the permissions above.
3. In Explorer, run `GET /me/accounts?fields=id,name` to find your Page's API
   ID. Then run `GET /<PAGE_API_ID>?fields=instagram_business_account{id,username}`.
   Use the returned `instagram_business_account.id` as `--ig-user-id`. If
   `/me/accounts` is empty and you already know the API Page ID, query that Page
   directly to check access. Do not assume the ID in a public Page URL is the
   API ID. If the Instagram account field is missing, verify the Page link and
   account access before continuing.
4. For a local run, inject the token as `META_ACCESS_TOKEN` through your secret
   manager or enter it at a hidden terminal prompt. Do not include its value
   in commands, source code, chat, logs, or this guide.

   ```bash
   # Bash or Zsh: run interactively and paste the token only at the prompt.
   printf 'Meta access token: '
   read -rs META_ACCESS_TOKEN
   printf '\n'
   export META_ACCESS_TOKEN
   ```

The existing `--receive-browser-token` flag is an optional local handoff, not
an OAuth login flow. It replaces the environment variable: the collector prints
a one-time `http://127.0.0.1:<port>/authorize/<random>` URL. An authorized
same-origin browser client can POST `{"token":"<authorized user token>"}` to
that URL; the server closes after receipt or a ten-minute wait. For a new
project, prefer secret-manager injection unless you already have a local client
for the handoff.

For this repository, refresh one verified brand without refetching every
account and while retaining all other cached brands:

```bash
.venv-forecast311/bin/python src/fetch_brand_social.py \
  --brand "CORSI DESIGN" --refresh
```

The clean panel is rebuilt from the complete current-roster cache after the
selected account succeeds. Failed requests preserve the previous cache and
clean panel. Use `--rebuild-from-cache` to regenerate the derived panel without
any API calls.

On the current macOS user account, a weekly `launchd` job runs this CORSI-only
refresh. It updates the official-account cache and clean post panel; it does
not collect public UGC or automatically regenerate multimodal features,
momentum indices, or forecasts. The job requires a valid local token and logs
to `~/Library/Logs/brand-momentum/`.

## 2. Run the collector in another project

Copy [meta_api.py](src/collector/meta_api.py),
[ig_scraper.py](src/collector/ig_scraper.py), [common.py](src/common.py), and
[requirements-core.txt](requirements-core.txt), preserving their paths. The API
collector imports `Store` and `download_image` from the scraper module, but
does not use Instaloader sessions or cookies. Copy
[brands.json](config/brands.json) or create your own. The collector uses `fcntl`
locking, so run it on macOS, Linux, or WSL. Use Python 3.11 or 3.12; no vision
models are needed for collection.

Example `config/brands.json` (use unique names and directory-safe slugs):

```json
[
  {"name": "Aesop", "slug": "aesop", "instagram": "aesop"}
]
```

From the new project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-core.txt

# Use your real numeric Instagram API ID in place of the example.
IG_USER_ID=123456789012345
python -m src.collector.meta_api \
  --ig-user-id "$IG_USER_ID" \
  --config config/brands.json \
  --brand aesop \
  --data-dir data/instagram-api-smoke \
  --posts-per-brand 2
```

Check that `posts_metadata.parquet` has two rows and that each row's image paths
exist. For a full run, use `--posts-per-brand 100 --data-dir data/instagram-api`.
Repeat `--brand` to select specific accounts, or omit it to try every account in
the config. Verify each new handle before a full run. After collecting locally,
run `unset META_ACCESS_TOKEN` when you no longer need the token in that shell.

## 3. Request format for a different implementation

Send `GET /<GRAPH_VERSION>/<IG_USER_ID>` with a bearer token and the following
query parameter as a single URL-encoded `fields` value. Use an HTTP client's
query-parameter encoder rather than assembling the URL manually.

```text
business_discovery.username(<HANDLE>){username,website,followers_count,media_count,media.limit(25){id,caption,timestamp,media_type,media_url,thumbnail_url,permalink,like_count,comments_count,children.limit(3){id,media_type,media_url,thumbnail_url}}}
```

Read posts from `business_discovery.media.data`. For the next page, use the
raw `business_discovery.media.paging.cursors.after` value in
`media.limit(25).after(<CURSOR>){...}` (no quotes around the cursor). Stop at
the target, an empty page, or a missing cursor; stop with an error on a repeated
cursor. The collector uses a 60-second request timeout, waits 4-9 seconds before
new page requests and new post downloads, and retries transient Graph API
failures up to three times with exponential backoff and jitter. It does not
retry permission failures or switch to synthetic data.

Download only the HTTPS media URLs provided by the API. For images use
`media_url`; for videos use `thumbnail_url`; for carousels process up to the
first three returned children. The Graph API bearer token is **not** sent to
media hosts. Missing required URLs stop the run. Missing likes, comments, or
follower counts are not treated as zero. Follower counts reflect collection
time, not the date a post was published.

## 4. Outputs and resuming

| Output in `--data-dir` | What it contains |
| --- | --- |
| `posts_metadata.parquet` | One row per post: `post_id`, `brand`, `timestamp` (UTC), `likes_count`, `comments_count`, `caption_text`, `is_carousel`, `is_video`, `image_paths_list`, `follower_count`, `source`, `source_url` (permalink), `owner_username`, `is_mock`, and `collection_time`. |
| `images/<brand-slug>/<post-id>-<zero-based-slide>.jpg` | Downloaded images or video thumbnails. The current collector writes absolute paths in `image_paths_list`; if you move the dataset, remap these paths for the consumer. |
| `profile-<brand-slug>.json` | Profile fields such as username, website, follower count, and media count. |
| `scraper_state.json` | The authoritative journal: saved records, pending media, and pagination state. Parquet is regenerated from it on restart. |

- If Meta returns code `190`, subcode `463`, generate a fresh token with the
  same permissions. Restart with the **same data directory** to resume from
  the saved page and skip committed posts.
- Keep one collector per data directory. Use a fresh directory for a new
  snapshot, a changed account roster, or a different collection method.
  Re-running against a completed directory does not fetch new posts.
- Keep tokens, session files, cookie data, and raw collection journals out of
  version control. Pending responses can contain temporary media URLs. Collect
  and reuse data only as permitted by Meta's terms and applicable permissions.

## Public UGC is a separate permission-gated source

`src/fetch_public_ugc.py` uses only Meta's documented Instagram hashtag and
Threads keyword-search APIs. Instagram hashtag search requires App Review for
Instagram Public Content Access and `instagram_basic`, and is limited to 30
unique hashtags per rolling seven days. Threads public search requires approved
`threads_keyword_search`; without approval, results may be limited to the
authenticated user's own posts. The Instagram feature is currently ready for
testing in this app; submit and pass App Review before relying on broad
production access. The configured `THREADS_ACCESS_TOKEN` passes basic `/me`
authentication, and the eight-query Threads pilot completed with HTTP 200 but
zero observed posts; all eight aggregates are `sampled_no_results`. This
confirms the endpoint accepted the token, but does not confirm public
third-party search. A follow-up Jellycat search using explicit `TOP`/`KEYWORD`
and `TOP`/`TAG` modes also returned HTTP 200 with zero results. Meta limits
unapproved apps to the authenticated user's own posts. Keep
`THREADS_KEYWORD_SEARCH_APPROVED` unset until public-search access is approved
and verified. The collector stores sampled brand-week aggregates only and does
not fall back to browser-session scraping or cookies.

### Official Threads profile collection

`src/fetch_threads_profile.py` uses Meta's documented `profile_lookup`,
`profile_posts`, and per-post `conversation` endpoints. It saves a bounded,
detailed profile export separately from the aggregate UGC panel, including
post media and repost references, paginating replies, and omitting reply-author
usernames. Generated exports are local-only under `data/raw/threads_profile/`.
Public profile lookup requires `threads_profile_discovery`; public posts also
require approved `threads_basic` access. Reading replies requires
`threads_read_replies`, and Meta scopes reply retrieval to users' own posts, so
full replies for a third-party brand account may require that account to
authorize the app. Standard profile-discovery access is limited to select Meta
accounts, not arbitrary brands.

Test a bounded sample of Jellycat's latest 100 posts after granting the needed
permissions and generating a token with those permissions:

```bash
.venv-forecast311/bin/python -m src.fetch_threads_profile \
  --username jellycat --max-posts 100
```

The current configured token was tested against
`GET /profile_lookup?username=jellycat` and returned HTTP 400, API error 10.
No profile data was returned or saved. This is an access/permission blocker,
not evidence that the account has no posts. Request the required permissions
and access in Meta's app dashboard, then generate a token with those
permissions before retrying. Per-post repost, like, and reply insights require
access to the profile's own insights; profile-level counters are not a
substitute for those per-post metrics.
