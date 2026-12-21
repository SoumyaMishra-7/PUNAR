import unittest
from unittest.mock import patch
import httpx
from punar import voice


class VoiceTests(unittest.TestCase):
    def test_disabled_no_external_request(self):
        with patch("punar.voice.configuration", return_value=None), patch(
            "punar.voice.httpx.post"
        ) as m:
            self.assertEqual(voice.place_test_call("en"), "disabled")
            m.assert_not_called()

    def test_lost_call_response_no_retry(self):
        cfg = ("AC" + "a" * 32, "secret", "+12025550100", "+12025550101")
        with patch("punar.voice.configuration", return_value=cfg), patch(
            "punar.voice.httpx.post", side_effect=httpx.ReadTimeout("lost")
        ) as m:
            self.assertEqual(voice.place_test_call("en"), "unverified")
            self.assertEqual(m.call_count, 1)

    def test_voice_outbound_configured_number_only(self):
        cfg = ("AC" + "a" * 32, "secret", "+12025550100", "+12025550101")
        with patch("punar.voice.configuration", return_value=cfg), patch(
            "punar.voice.httpx.post", return_value=httpx.Response(201)
        ) as m:
            self.assertEqual(voice.place_test_call("hi"), "queued")
            self.assertEqual(m.call_args.kwargs["data"]["To"], cfg[-1])
            self.assertEqual(m.call_args.kwargs["data"]["Record"], "false")
