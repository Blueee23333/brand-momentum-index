# FRITZ HANSEN — capped 6-week sample (reported separately)

FRITZ HANSEN has **6 observed recent weeks** of public post counts
(2026-10-11 → 2026-11-15; 24 posts in total). All 24 like counts are **hidden**,
so `weekly_visible_likes` is `NaN` for every observed week.

This sample is **not** used in the two-brand 80/20 ablation:

- 6 weeks cannot support a 128-week training window or a 32-week holdout.
- Likes are hidden, so a post/like model cannot be estimated.
- The sample is a capped recent extract, not a complete weekly census.
- The 27 brands without weekly history are not imputed from this sample.

It is retained as a descriptive case study and as evidence that the weekly IG
coverage is partial. A future authorised Meta Graph API refresh should replace it
with a complete history before modelling.
