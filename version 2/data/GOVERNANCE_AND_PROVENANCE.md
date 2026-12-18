# Governance and Provenance Note — Version 2

## Scope and lawful basis

Version 2 covers **30 existing Lane Crawford Home & Lifestyle brands**, including
the two compulsory brands **JELLYCAT** and **STANLEY**. No net-new brands were
discovered. The project uses only:

- public, brand-level **Google Trends** weekly search-interest values;
- public, brand-level **Instagram aggregate** profile metadata (followers, total
  posts, likes visibility) and weekly aggregate post/like counts where a public
  cached extract exists; and
- public brand-account handles.

No personal data, usernames, comments, commenter identities, captions, media
files, post URLs, or login-walled content are stored. No cookies, tokens, or
browser sessions are stored. The Instagram snapshot was collected from public
brand-owned pages; the login prompt was not bypassed.

## What version 2 adds to the Trends-only pipeline

1. A governed **merged brand-week panel** that aligns the 160-week Google Trends
   calendar with `ig_weekly_summary.csv` on `(brand_name, week_start)` and attaches
   the `ig_account_snapshot.csv` profile metadata.
2. A **two-brand weekly subset ablation** (JELLYCAT and STANLEY) comparing
   Google Trends only against Google Trends + weekly IG post/like features under
   the same chronological 80/20 split.
3. A separate, clearly labelled note for **FRITZ HANSEN**'s capped 6-week recent
   sample (24 posts, all likes hidden). It is not modelled and not imputed into
   the other 27 brands.

## Missing-data policy (strict)

- **No missing value is replaced with `0`.**
- `weekly_post_count` and `weekly_visible_likes` are `NaN` for the 27 brands with
  no public post records, for hidden/unknown likes, and for the partial final
  week.
- `0` appears only for **confirmed zero-post weeks** in a complete history
  (STANLEY: 2026-01-25 and 2026-02-22, with zero visible likes).
- `weekly_shares_note` is `not_publicly_available` for all 4,800 rows.
- The single account snapshot is **scale context only**. It is never expanded
  into a 160-week feature or used as a historical growth rate.
- The 27 brands without weekly history remain in the 30-brand Google Trends
  model and ranking. They are excluded from the IG ablation, not zero-filled.

## Provenance chain

| Artifact | Source | Treatment |
|---|---|---|
| `data/raw/google_trends_3yr_raw.csv` | Public Google Trends weekly export, global geography, 160 weeks. | Copied read-only from the validated project input. Self-normalised 0–100 per brand. |
| `data/raw/brands_30.csv` | 30-brand Lane Crawford Home & Lifestyle scope (JELLYCAT, STANLEY + 28 sampled). | Copied read-only. |
| `data/raw/ig_account_snapshot.csv` | Public brand-owned Instagram profile snapshot, captured 2026-12-05. | Copied read-only. Rounded public counts; no PII. |
| `data/raw/ig_weekly_summary.csv` | 30 × 160 weekly aggregate post/like table built from the cached public extract. | Copied read-only. NaN preserved. |
| `data/raw/ig_extraction_audit.csv` | Per-brand extraction and coverage audit. | Copied read-only. Used for `weekly_history_status`. |
| `data/raw/sampling_audit.csv` | Portfolio sampling audit for the 30-brand scope. | Copied read-only. Provenance only. |

The version 2 pipeline writes **only** inside `version 2/`. All source files
outside `version 2/` are treated as read-only inputs.

## Coverage summary

| Class | Brands | Weekly post rows | Weekly like rows | Use in version 2 |
|---|---:|---:|---:|---|
| Complete 3-year public history | 2 (JELLYCAT, STANLEY) | 318 | 318 | 80/20 subset ablation |
| Capped recent public sample | 1 (FRITZ HANSEN) | 6 | 0 | Descriptive note only; not modelled |
| No public post records | 27 | 0 | 0 | `NaN`; excluded from ablation, retained in Trends model |

## Known limitations

- Instagram does not expose weekly share counts publicly.
- Logged-out profiles do not render a historical post grid, so weekly post/like
  history is unavailable for 27 brands.
- Follower and total-post counts are rounded display values, not exact.
- The snapshot is one point in time; no historical follower trend exists.
- A full 30-brand weekly social panel requires an authorised Meta Graph API
  Business Discovery workflow or a licensed social-listening provider.
- `MEPRA` and `JURA` remain `pending_check` handles and should be re-verified
  before a future refresh.

## Compliance check performed by the build

`data_quality_report.json` records the automated checks: 4,800 rows, 30 brands,
160 weeks, all 27 no-history brands fully `NaN` on weekly post/like fields, no
zero-filling, 30 partial-week rows, and all 4,800 share notes marked
`not_publicly_available`.
