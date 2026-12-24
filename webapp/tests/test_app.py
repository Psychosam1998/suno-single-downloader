import unittest

from webapp.app import ClientError, get_clip_from_link, track_info


class SoundDropTests(unittest.TestCase):
    def test_rejects_non_suno_link_before_network(self):
        with self.assertRaises(ClientError):
            get_clip_from_link("https://example.com/not-a-suno-song")

    def test_public_clip_metadata_summary(self):
        clip = {
            "id": "87460b55-efcf-4198-bcf7-be7384e7684b",
            "title": "SoundDrop CI Test",
            "display_name": "CI Artist",
            "metadata": {"duration": 123},
            "media_urls": [
                {
                    "url": "https://cdn.example/track.m4a",
                    "content_type": "m4a-opus",
                    "delivery": "progressive",
                }
            ],
        }
        info = track_info(clip)
        self.assertEqual(info["id"], clip["id"])
        self.assertEqual(info["title"], "SoundDrop CI Test")
        self.assertEqual(info["artist"], "CI Artist")
        self.assertEqual(info["duration"], "2:03")
        self.assertEqual(info["source_format"], ".m4a")

    def test_rejects_clip_without_audio_source(self):
        with self.assertRaises(ClientError):
            track_info({"id": "abc", "title": "No audio", "media_urls": []})


if __name__ == "__main__":
    unittest.main()
