import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from video2doc.model import Block, parse_blocks
from video2doc.merge import merge_blocks
from video2doc.export import export_document
from video2doc.cli import parser, run
from video2doc.vision import DeepSeekVision
from video2doc.frames import crop_box, select_frames


def para(text):
    return Block("paragraph", (0, 0, 1000, 1000), text)


class CoreTests(unittest.TestCase):
    def test_parse_valid_and_bad_bbox(self):
        raw = '{"blocks":[{"kind":"heading","bbox":[0,1,999,999],"text":"报告"}]}'
        self.assertEqual(parse_blocks(raw)[0].text, "报告")
        self.assertEqual(parse_blocks('```json\n'+raw+'\n```')[0].kind, "heading")
        with self.assertRaises(ValueError):
            parse_blocks(raw.replace("999", "1001"))

    def test_overlap(self):
        a = [para("甲"), para("乙"), para("丙")]
        incoming = [para("乙"), para("丙"), para("丁")]
        self.assertEqual([b.text for b in merge_blocks(a, incoming)], ["甲", "乙", "丙", "丁"])
        self.assertEqual(merge_blocks(a, [para("乙")]), a)

    def test_export_escapes(self):
        with tempfile.TemporaryDirectory() as d:
            export_document(d, [para("<script>alert(1)</script>")], {"version":"test"})
            page = (Path(d)/"document.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>", page)
            self.assertIn("&lt;script&gt;", page)

    def test_mock_api_cache(self):
        with tempfile.TemporaryDirectory() as d:
            api = DeepSeekVision("fake", "https://example.invalid/v1", "test", d, retries=0)
            response = Mock(status_code=200)
            response.json.return_value = {"choices":[{"finish_reason":"stop","message":{"content":'{"blocks":[]}'}}],"usage":{"prompt_tokens":4,"completion_tokens":2}}
            api.session.post = Mock(return_value=response)
            self.assertEqual(api.recognize(b"fake-png"), [])
            self.assertEqual(api.recognize(b"fake-png"), [])
            self.assertEqual(api.calls, 1)
            self.assertEqual(api.cache_hits, 1)
            self.assertEqual(api.usage["prompt_tokens"], 4)


class IntegrationTests(unittest.TestCase):
    def test_video_pipeline(self):
        import cv2
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            video = d / "sample.avi"
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (320, 240))
            self.assertTrue(writer.isOpened())
            for color in (255, 0):
                image = np.full((240,320,3), color, np.uint8)
                for _ in range(20):
                    writer.write(image)
            writer.release()
            frames = list(select_frames(video))
            self.assertEqual(len(frames), 2)
            self.assertEqual(crop_box(frames[0].image, (0,0,500,500)).shape, (120,160,3))
            args = parser().parse_args(["-i", str(video), "-o", str(d/"dry"), "--dry-run"])
            self.assertEqual(run(args), 0)
            self.assertEqual(len(list((d/"dry"/"frames").glob("*.png"))), 2)
            rec = Mock(calls=2, cache_hits=0, usage={})
            rec.recognize.side_effect = [[para("第一段"), Block("image",(0,0,500,500),caption="示例")], [para("第二段"), Block("video",(500,500,1000,1000),caption="视频")]]
            args = parser().parse_args(["-i", str(video), "-o", str(d/"full"), "--allow-cloud"])
            self.assertEqual(run(args, rec), 0)
            meta = json.loads((d/"full"/"metadata.json").read_text(encoding="utf-8"))
            self.assertEqual([b["kind"] for b in meta["blocks"]], ["paragraph","image","paragraph","video"])
            self.assertEqual(len(list((d/"full"/"assets").glob("*.png"))), 2)
            self.assertIn("视频截图", (d/"full"/"document.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
