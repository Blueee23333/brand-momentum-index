# Sanitized Instagram cache mirror

This folder mirrors the structure of the local `data/raw/ig_cache/` collection
journal so the full 31-account, 8,585-record snapshot is available in the
repository without redistributing third-party content.

## What is included

- `brand_name`, `cached_at`, `followers_count`, `media_count`
- `collection_complete`, `collection_skipped`, `post_count`
- Per post: `timestamp`, `like_count`, `comments_count`, `media_type`,
  `followers_count`

## What is deliberately excluded

- Caption text (brand-authored copy)
- `media_url` / `thumbnail_url` (temporary CDN links)
- Account usernames, post IDs, permalinks, pagination cursors
- Downloaded images in `data/raw/img_cache/`

## Notes

- Follower counts are collection-time snapshots, not the follower count on the
  post date.
- The raw cache and image cache remain local. Regenerate this mirror with the
  same field projection if the raw cache changes.
- See `DATA_GOVERNANCE.md` for the full handling policy.
