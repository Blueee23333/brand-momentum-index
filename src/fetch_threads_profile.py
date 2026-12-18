#!/usr/bin/env python3
"""Fetch an authorized public Threads profile, posts, media, and conversations."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

if __package__:
    from .fetch_brand_social import load_dotenv
    from .fetch_public_ugc import (
        PLATFORM_ENDPOINTS,
        UGCRequestError,
        graph_get,
    )
else:
    from fetch_brand_social import load_dotenv
    from fetch_public_ugc import PLATFORM_ENDPOINTS, UGCRequestError, graph_get

DEFAULT_OUTPUT = Path("data/raw/threads_profile/jellycat.json")
POST_FIELDS = (
    "id,media_type,timestamp,text,permalink,media_url,thumbnail_url,children,"
    "has_replies,is_reply,is_quote_post,quoted_post,reposted_post,alt_text,"
    "link_attachment_url,gif_url,topic_tag"
)
REPLY_FIELDS = (
    "id,text,timestamp,media_type,media_url,thumbnail_url,children,"
    "has_replies,root_post,replied_to,is_reply,hide_status,quoted_post,"
    "reposted_post,alt_text,link_attachment_url,gif_url,topic_tag"
)
CHILD_FIELDS = ("id", "media_type", "media_url", "thumbnail_url", "alt_text")
PROFILE_FIELDS = (
    "username",
    "is_verified",
    "follower_count",
    "likes_count",
    "replies_count",
    "reposts_count",
    "views_count",
)


def _select_media_fields(
    item: dict[str, Any], fields: tuple[str, ...]
) -> dict[str, Any]:
    selected = {field: item[field] for field in fields if field in item}
    children = selected.get("children")
    if isinstance(children, list):
        selected["children"] = [
            {field: child[field] for field in CHILD_FIELDS if field in child}
            for child in children
            if isinstance(child, dict)
        ]
    return selected


def _fetch_edge(
    session: requests.Session,
    *,
    url: str,
    params: dict[str, Any],
    token: str,
    max_items: int | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    items: list[dict[str, Any]] = []
    seen_cursors: set[str] = set()
    has_more = False
    while True:
        payload = graph_get(
            session,
            url=url,
            params=params,
            token=token,
            platform="Threads",
        )
        data = payload.get("data", [])
        if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
            raise UGCRequestError("Threads profile endpoint returned invalid data.")
        items.extend(data)

        paging = payload.get("paging", {})
        cursors = paging.get("cursors", {}) if isinstance(paging, dict) else {}
        cursor = cursors.get("after") if isinstance(cursors, dict) else None
        has_more = bool(cursor)
        if max_items is not None and len(items) >= max_items:
            return items[:max_items], has_more
        if not cursor:
            return items, False
        cursor = str(cursor)
        if cursor in seen_cursors:
            raise UGCRequestError("Threads profile pagination returned a repeated cursor.")
        seen_cursors.add(cursor)
        params["after"] = cursor


def fetch_threads_profile(
    username: str,
    *,
    token: str,
    session: requests.Session,
    max_posts: int = 100,
) -> dict[str, Any]:
    username = username.strip().removeprefix("@")
    if not username:
        raise ValueError("A Threads username is required.")
    if max_posts < 1:
        raise ValueError("max_posts must be greater than zero.")

    base = PLATFORM_ENDPOINTS["threads"]
    profile = graph_get(
        session,
        url=f"{base}/profile_lookup",
        params={"username": username},
        token=token,
        platform="Threads",
    )
    profile_posts, posts_truncated = _fetch_edge(
        session,
        url=f"{base}/profile_posts",
        params={
            "username": username,
            "fields": POST_FIELDS,
            "limit": min(100, max_posts),
        },
        token=token,
        max_items=max_posts,
    )

    profile_posts = [
        _select_media_fields(post, tuple(POST_FIELDS.split(",")))
        for post in profile_posts
    ]
    for post in profile_posts:
        if not post.get("id"):
            raise UGCRequestError("Threads profile post is missing its media ID.")
        post["replies"] = []
        if post.get("has_replies") and not post.get("is_reply"):
            replies, _ = _fetch_edge(
                session,
                url=f"{base}/{post['id']}/conversation",
                params={"fields": REPLY_FIELDS, "limit": 100},
                token=token,
            )
            post["replies"] = [
                _select_media_fields(reply, tuple(REPLY_FIELDS.split(",")))
                for reply in replies
            ]

    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "source": "threads_profile_discovery",
        "profile": {field: profile[field] for field in PROFILE_FIELDS if field in profile},
        "posts": profile_posts,
        "posts_truncated": posts_truncated,
        "post_limit": max_posts,
    }


def write_result(result: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(result, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        os.replace(temporary_path, output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", default="jellycat")
    parser.add_argument("--max-posts", type=int, default=100)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    load_dotenv()
    token = os.getenv("THREADS_ACCESS_TOKEN")
    if not token:
        parser.error("THREADS_ACCESS_TOKEN is not configured.")

    try:
        with requests.Session() as session:
            result = fetch_threads_profile(
                args.username,
                token=token,
                session=session,
                max_posts=args.max_posts,
            )
        write_result(result, args.output)
    except UGCRequestError as exc:
        parser.exit(
            1,
            f"Threads profile collection failed: {exc}"
            + (f" (HTTP {exc.status_code})" if exc.status_code else "")
            + (f" (API error {exc.error_code})" if exc.error_code else "")
            + "\n",
        )

    print(
        f"Collected {len(result['posts'])} posts for "
        f"@{result['profile'].get('username', args.username)}; "
        f"saved to {args.output}."
    )


if __name__ == "__main__":
    main()
