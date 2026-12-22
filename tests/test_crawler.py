import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from crawler import (
    Track,
    clean_title,
    crawl_folder,
    extract_folder_id,
    format_tracks,
    parse_folder_html,
    sanitize_filename,
)


SAMPLE_ROOT_HTML = """
<c-wiz class="pmHCK">
  <div class="WYuW0e" data-id="file-1"></div>
  <div class="Q5txwe">[OST] Dream3.mp3</div>
  <div class="a-c"></div>
</c-wiz>
<c-wiz class="pmHCK">
  <div class="WYuW0e" data-id="sub-1"></div>
  <div class="Q5txwe">Sub Folder</div>
</c-wiz>
<c-wiz class="pmHCK">
  <div class="WYuW0e" data-id="meta-1"></div>
  <div class="Q5txwe">MyAlbum.txt</div>
  <div class="a-c"></div>
</c-wiz>
"""

SAMPLE_SUB_HTML = """
<c-wiz class="pmHCK">
  <div class="WYuW0e" data-id="file-2"></div>
  <div class="Q5txwe">It's a Test.MP3</div>
  <div class="a-c"></div>
</c-wiz>
"""


class CrawlerTest(unittest.TestCase):
    def test_extract_folder_id(self):
        self.assertEqual(
            extract_folder_id("https://drive.google.com/drive/u/0/folders/1AbC_def-123"),
            "1AbC_def-123",
        )
        self.assertEqual(
            extract_folder_id("https://drive.google.com/open?id=xyz_987"),
            "xyz_987",
        )
        self.assertEqual(extract_folder_id("plain_id-42"), "plain_id-42")
        with self.assertRaises(ValueError):
            extract_folder_id("https://example.com/not-drive")

    def test_clean_title_does_not_truncate_mp3_chars(self):
        self.assertEqual(clean_title("[Tag] Dream3.mp3"), "Dream3")
        self.assertEqual(clean_title("Pump.MP3"), "Pump")
        self.assertEqual(clean_title("[Tag] Pump.mp3", strip_brackets=False), "[Tag] Pump")

    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename('a/b:c*?"<>|'), "a_b_c_")
        self.assertEqual(sanitize_filename("..."), "output")

    def test_parse_folder_html(self):
        subfolders, files, txt_title = parse_folder_html(SAMPLE_ROOT_HTML)
        self.assertEqual(subfolders, [("sub-1", "Sub Folder")])
        self.assertEqual(files, [("file-1", "Dream3")])
        self.assertEqual(txt_title, "MyAlbum.txt")

    def test_format_tracks_escapes_quotes_and_supports_formats(self):
        tracks = [Track(title="It's \"OK\"", file_id="f1", url="https://docs.google.com/uc?id=f1", folder="root")]
        js_out = format_tracks(tracks, "js")
        self.assertIn("It's \\\"OK\\\"", js_out)

        json_out = format_tracks(tracks, "json")
        self.assertIn('"file_id": "f1"', json_out)

        m3u_out = format_tracks(tracks, "m3u")
        self.assertTrue(m3u_out.startswith("#EXTM3U\n"))

    def test_recursive_crawl_writes_multiple_files_safely(self):
        def fake_get(url, headers=None, timeout=None):
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.text = SAMPLE_SUB_HTML if "sub-1" in url else SAMPLE_ROOT_HTML
            return resp

        session = MagicMock()
        session.get.side_effect = fake_get

        with tempfile.TemporaryDirectory() as tmpdir:
            written = crawl_folder(
                "root-1",
                output_dir=Path(tmpdir),
                recursive=True,
                fmt="json",
                session=session,
            )
            self.assertEqual(len(written), 2)
            names = sorted(p.name for p in written)
            self.assertEqual(names, ["MyAlbum.json", "Sub Folder.json"])


if __name__ == "__main__":
    unittest.main()
