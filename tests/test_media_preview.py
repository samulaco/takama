"""Synthetic-only checks for bounded local media previews."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from work import media_preview as preview
def jpeg_size(data):
    """A JPEG's size, read from its start-of-frame marker."""
    index = 2
    while index < len(data):
        if data[index] != 255:
            raise AssertionError("Invalid JPEG")
        marker = data[index + 1]
        length = int.from_bytes(data[index + 2:index + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            return (int.from_bytes(data[index + 7:index + 9], "big"),
                    int.from_bytes(data[index + 5:index + 7], "big"))
        index += 2 + length
    raise AssertionError("Missing JPEG dimensions")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg unavailable")
class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.still = self.root / 'synthetic.png'
        subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i',
                        'color=red:s=1800x900', '-frames:v', '1', str(self.still)],
                       check=True, capture_output=True, timeout=20)

    def test_reduced_jpeg(self):
        data, metadata = preview.image_preview(self.still)
        self.assertTrue(data.startswith(b'\xff\xd8'))
        self.assertEqual(jpeg_size(data), (1024, 512))
        self.assertIn('1800x900', metadata)

    def test_a_small_copy_of_a_picture_and_of_a_movie(self):
        make = lambda name, source, *more: subprocess.run(
            [shutil.which('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', source, *more, str(self.root / name)],
            check=True, capture_output=True, timeout=20)
        make('clear.png', 'color=red@0.5:s=900x900,format=rgba', '-frames:v', '1')
        make('short.mp4', 'color=c=blue:s=1080x1920:d=0.4', '-c:v', 'mpeg4')
        self.assertEqual(jpeg_size(preview.small(self.still)), (640, 320))
        self.assertTrue(preview.small(self.root / 'clear.png').startswith(b'\x89PNG'), 'a see-through picture stays so')
        self.assertEqual(jpeg_size(preview.small(self.root / 'short.mp4')), (360, 640))
        with self.assertRaises(ValueError):
            preview.small(self.root / 'missing.png')

    def test_sheet_numbering_and_cap(self):
        data, metadata = preview.contact_sheet([self.still] * 12)
        self.assertEqual(jpeg_size(data), (960, 1072))
        self.assertIn('12. synthetic.png', metadata)
        for paths in ([], [self.still] * 13):
            with self.assertRaises(ValueError):
                preview.contact_sheet(paths)

    def test_invalid_image(self):
        with self.assertRaises(ValueError):
            preview.image_preview(self.root / 'missing')

    def test_active_image_formats_rejected(self):
        for name, content in [('unsafe.eps', b'%!PS-Adobe'),
                              ('unsafe.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>'),
                              ('unsafe.png', b'#EXTM3U\nhttps://example.invalid/image')]:
            path = self.root / name
            path.write_bytes(content)
            with self.assertRaises(ValueError):
                preview.image_preview(path)

    def test_missing_movie_dependency(self):
        with patch.object(preview.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'ffmpeg'):
                preview.video_strip(self.still)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg unavailable')
    def test_movie_strip_and_interval(self):
        movie = self.root / 'synthetic.mp4'
        subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i',
                        'color=c=blue:s=160x90:d=2', '-c:v', 'mpeg4', str(movie)],
                       check=True, capture_output=True, timeout=20)
        data, metadata = preview.video_strip(movie, start_seconds=0.2, end_seconds=1.8)
        self.assertEqual(jpeg_size(data), (960, 536))
        self.assertIn('00:00:02.000', metadata)
        self.assertIn('audio not reviewed', metadata)
        for start, end in ((-1, 1), (1, 1), (0, 3), (float('nan'), 1)):
            with self.assertRaises(ValueError):
                preview.video_strip(movie, start_seconds=start, end_seconds=end)

    @unittest.skipUnless(shutil.which('ffprobe'), 'ffprobe unavailable')
    def test_playlist_rejected(self):
        playlist = self.root / 'untrusted.m3u8'
        playlist.write_text('#EXTM3U\n#EXTINF:1,\nhttps://example.invalid/private.ts\n')
        with self.assertRaises(RuntimeError):
            preview.video_strip(playlist)


if __name__ == '__main__':
    unittest.main()
