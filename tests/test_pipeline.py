import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main
import producer
import state
import topics


def make_clip(path, size="640x360", seconds=8):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc2=size={size}:rate=30:duration={seconds}", "-pix_fmt", "yuv420p",
                    str(path)], check=True)


def make_music(path, seconds=40):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=220:duration={seconds}", "-f", "mp3", str(path)], check=True)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "state.json")
        p = mock.patch.object(state, "STATE_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_full_cycle_has_no_repeat(self):
        seen = []
        for _ in range(100):
            i = state.pick(100)
            state.mark_done(i)
            seen.append(i)
        self.assertEqual(sorted(seen), list(range(100)))
        self.assertNotIn(state.pick(100), seen[-15:])

    def test_killed_run_does_not_block_the_next_one(self):
        state.save({"pool": [7, 1, 2]})
        self.assertEqual(state.pick(10), 7)      # killed here, nothing recorded
        self.assertEqual(state.pick(10), 1)
        self.assertEqual(state.load()["pool"], [1, 2, 7])

    def test_failed_topic_goes_last_and_upload_error_keeps_it_first(self):
        state.save({"pool": [7, 1, 2]})
        state.mark_failed(state.pick(10))
        self.assertEqual(state.load()["pool"], [1, 2, 7])
        state.pick(10)
        state.release()
        self.assertEqual(state.pick(10), 1)

    def test_published_recently(self):
        self.assertFalse(state.published_recently())
        state.save({"pool": [1]})
        state.mark_done(state.pick(10))
        self.assertTrue(state.published_recently())

    def test_committed_state_is_valid(self):
        real = json.loads((Path(state.__file__).parent / "state.json").read_text())
        pool = real["pool"]
        self.assertEqual(len(pool), len(set(pool)))
        self.assertTrue(all(0 <= i < len(topics.TOPICS) for i in pool))


class Response:
    def __init__(self, code, body=b"data", headers=None):
        self.status_code, self.body, self.headers = code, body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise producer.requests.HTTPError(str(self.status_code), response=self)

    def iter_content(self, n):
        yield self.body


class FetchTests(unittest.TestCase):
    def test_429_is_retried(self):
        dest = os.path.join(tempfile.mkdtemp(), "f")
        with mock.patch.object(producer.requests, "get",
                               side_effect=[Response(429, headers={"Retry-After": "7"}), Response(200)]), \
                mock.patch.object(producer.time, "sleep") as sleep:
            producer.fetch("https://x/y", dest)
        sleep.assert_called_once_with(7)
        self.assertEqual(Path(dest).read_bytes(), b"data")

    def test_404_is_not_retried(self):
        with mock.patch.object(producer.requests, "get", return_value=Response(404)) as get:
            with self.assertRaises(producer.requests.HTTPError):
                producer.fetch("https://x/y", os.devnull)
        self.assertEqual(get.call_count, 1)


class TopicTests(unittest.TestCase):
    def test_all_topics_are_loaded(self):
        # 84 topics once sat inside MUSIC_FALLBACK_URLS and were never used
        self.assertEqual([t["id"] for t in topics.TOPICS], list(range(len(topics.TOPICS))))
        self.assertGreaterEqual(len(topics.TOPICS), 100)
        self.assertTrue(all(isinstance(u, str) for u in topics.MUSIC_FALLBACK_URLS))
        for t in topics.TOPICS:
            self.assertLessEqual(len(t["title"]), 100)
            self.assertFalse(any(0x80 <= ord(c) < 0xA0 for c in str(t.values())), t["name"])


class ProduceTests(unittest.TestCase):
    def test_hanging_ffmpeg_is_stopped(self):
        t = time.monotonic()
        with self.assertRaises(RuntimeError):
            producer._run_ffmpeg(["sleep", "30"], timeout=1)
        self.assertLess(time.monotonic() - t, 5)

    def test_pixabay_blocked_uses_pexels(self):
        def fetch(url, dest, **kw):
            if "pixabay-video" in url:
                raise RuntimeError("429 Too Many Requests")
            make_music(dest) if "audio" in url else make_clip(dest, "1280x720", 5)
        clip = lambda s, i: {"id": i, "url": f"https://{s}-video/{i}", "duration": 60, "source": s}
        with mock.patch.object(producer, "WORK_DIR", tempfile.mkdtemp()), \
                mock.patch.object(producer, "LOOP_DURATION", 65), \
                mock.patch.object(producer, "create_loop_video",
                                  lambda a, b, d, f=producer.create_loop_video: f(a, b, 65)), \
                mock.patch.object(producer, "fetch", fetch), \
                mock.patch.object(producer, "search_pixabay_video",
                                  lambda q, min_duration: [clip("pixabay", i) for i in range(4)]), \
                mock.patch.object(producer, "search_pexels_video",
                                  lambda q, min_duration: [clip("pexels", 9)]):
            main_path, short_path, meta = producer.produce(topics.TOPICS[50])
            self.assertAlmostEqual(producer.get_duration(main_path), 65, delta=1)
            self.assertAlmostEqual(producer.get_duration(short_path), 59, delta=1)


class MainTests(StateTests):
    def run_main(self, produce, upload):
        reports = []
        with mock.patch.object(main, "get_youtube_service"), \
                mock.patch.object(main, "produce", produce), \
                mock.patch.object(main, "upload_video", upload), \
                mock.patch.object(main, "get_channel_stats", return_value=None), \
                mock.patch.object(main, "send_telegram_report", lambda r, *a: reports.append(r)):
            return main.main(), reports[0]

    META = {"main": {}, "short": {}}

    def test_bad_topic_is_replaced_same_day(self):
        state.save({"pool": [3, 4, 5]})
        produce = mock.Mock(side_effect=[RuntimeError("no clip"), ("m", "s", self.META)])
        code, rep = self.run_main(produce, mock.Mock(return_value=("id", "ch")))
        self.assertEqual((code, rep["topic"]), (0, topics.TOPICS[4]["name"]))
        self.assertEqual(state.load()["pool"], [5, 3])

    def test_short_failure_does_not_repeat_main(self):
        state.save({"pool": [3, 4]})
        upload = mock.Mock(side_effect=[("id", "ch"), RuntimeError("quota")])
        code, rep = self.run_main(mock.Mock(return_value=("m", "s", self.META)), upload)
        self.assertEqual(code, 0)
        self.assertEqual(state.load()["pool"], [4])

    def test_main_upload_failure_keeps_topic(self):
        state.save({"pool": [3, 4]})
        code, rep = self.run_main(mock.Mock(return_value=("m", "s", self.META)),
                                  mock.Mock(side_effect=RuntimeError("quota")))
        self.assertEqual((code, state.load()["pool"]), (1, [3, 4]))


if __name__ == "__main__":
    unittest.main()
