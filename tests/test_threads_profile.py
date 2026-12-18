import unittest
from unittest.mock import patch

from src import fetch_threads_profile as profile


class ThreadsProfileTests(unittest.TestCase):
    def test_profile_collection_paginates_and_keeps_posts_replies_and_media(self):
        calls = []

        def fake_graph_get(_session, *, url, params, token, platform):
            calls.append((url, dict(params), token, platform))
            if url.endswith("/profile_lookup"):
                return {
                    "username": "jellycat",
                    "is_verified": True,
                    "reposts_count": 12,
                    "private_field": "must not be persisted",
                }
            if url.endswith("/profile_posts") and "after" not in params:
                return {
                    "data": [
                        {
                            "id": "post-1",
                            "media_type": "IMAGE",
                            "media_url": "https://cdn.example/post.jpg",
                            "has_replies": True,
                            "username": "unexpected-author-field",
                            "children": [
                                {
                                    "id": "image-1",
                                    "media_type": "IMAGE",
                                    "media_url": "https://cdn.example/slide.jpg",
                                    "username": "unexpected-child-field",
                                }
                            ],
                        }
                    ],
                    "paging": {"cursors": {"after": "next-posts"}},
                }
            if url.endswith("/profile_posts"):
                return {
                    "data": [
                        {
                            "id": "post-2",
                            "media_type": "REPOST_FACADE",
                            "reposted_post": {"id": "original-post"},
                            "has_replies": False,
                        }
                    ]
                }
            if url.endswith("/post-1/conversation"):
                return {
                    "data": [
                        {
                            "id": "reply-1",
                            "text": "A reply",
                            "media_type": "IMAGE",
                            "media_url": "https://cdn.example/reply.jpg",
                            "username": "reply-author-not-retained",
                        }
                    ]
                }
            raise AssertionError(f"Unexpected endpoint: {url}")

        with patch.object(profile, "graph_get", side_effect=fake_graph_get):
            result = profile.fetch_threads_profile(
                " @jellycat ",
                token="test-token",
                session=object(),
                max_posts=10,
            )

        self.assertEqual(result["profile"]["username"], "jellycat")
        self.assertEqual(result["profile"]["reposts_count"], 12)
        self.assertNotIn("private_field", result["profile"])
        self.assertEqual(len(result["posts"]), 2)
        self.assertFalse(result["posts_truncated"])
        self.assertEqual(
            result["posts"][0]["children"][0]["media_url"],
            "https://cdn.example/slide.jpg",
        )
        self.assertNotIn("username", result["posts"][0])
        self.assertEqual(result["posts"][0]["replies"][0]["text"], "A reply")
        self.assertNotIn("username", result["posts"][0]["replies"][0])
        self.assertEqual(result["posts"][1]["media_type"], "REPOST_FACADE")
        self.assertEqual(result["posts"][1]["reposted_post"]["id"], "original-post")
        self.assertEqual(calls[0][1], {"username": "jellycat"})
        self.assertEqual(calls[2][1]["after"], "next-posts")

    def test_profile_collection_rejects_empty_username_and_post_limit(self):
        with self.assertRaisesRegex(ValueError, "username is required"):
            profile.fetch_threads_profile(
                " @ ",
                token="test-token",
                session=object(),
            )
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            profile.fetch_threads_profile(
                "jellycat",
                token="test-token",
                session=object(),
                max_posts=0,
            )


if __name__ == "__main__":
    unittest.main()
