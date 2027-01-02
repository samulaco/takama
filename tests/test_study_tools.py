"""Synthetic image studies, with no optional Python imaging package."""
import json
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless
import zlib

from work import study_tools


def png(path, width, height, pixel):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    raw = b''.join(b'\0' + bytes(channel for x in range(width) for channel in pixel(x, y)) for y in range(height))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


@skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'local ffmpeg unavailable')
class StudyToolsTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.image = self.root / 'synthetic.png'

    def test_dominant_colors_proportions_and_generated_harmony(self):
        png(self.image, 96, 96, lambda x, y: (255, 0, 0) if x < 72 else (0, 0, 255))
        result = study_tools.analyze(self.image, 'palette')
        self.assertEqual(result['source_size'], [96, 96])
        self.assertLessEqual(len(result['swatches']), 6)
        self.assertAlmostEqual(sum(s['proportion'] for s in result['swatches']), 1)
        self.assertAlmostEqual(result['swatches'][0]['proportion'], .75, delta=.04)
        color = result['swatches'][0]['hex']
        self.assertGreater(int(color[1:3], 16), 240)
        self.assertLess(int(color[3:5], 16), 15)
        self.assertIn('Generated', result['harmony_suggestions']['source'])
        self.assertGreater(result['contrast_pair']['ratio'], 1)
        self.assertLess(len(json.dumps(result)), 2000)

    def test_black_white_contrast_and_no_invented_harmony(self):
        png(self.image, 96, 96, lambda x, y: (0, 0, 0) if x < 48 else (255, 255, 255))
        result = study_tools.analyze(self.image, 'palette')
        self.assertGreater(result['contrast_pair']['ratio'], 19)
        self.assertTrue(result['contrast_pair']['at_least_4_5'])
        self.assertIsNone(result['harmony_suggestions'])

    def test_uniform_still_has_single_swatch_and_no_focal_claim(self):
        png(self.image, 32, 16, lambda x, y: (120, 120, 120))
        palette = study_tools.analyze(self.image, 'palette')
        self.assertEqual(len(palette['swatches']), 1)
        self.assertEqual(palette['swatches'][0]['proportion'], 1)
        self.assertIsNone(palette['contrast_pair'])
        composition = study_tools.analyze(self.image, 'composition')
        self.assertIsNone(composition['focal_weight_estimate'])
        self.assertTrue(all(value == 0 for row in composition['edge_strength'] for value in row))
        self.assertEqual(composition['mirror_difference'], {'left_right': 0, 'top_bottom': 0})
        self.assertEqual(composition['source_size'], [32, 16])

    def test_upper_left_patch_moves_weight_and_luminance(self):
        png(self.image, 96, 96, lambda x, y: (255, 255, 255) if x < 24 and y < 24 else (0, 0, 0))
        result = study_tools.analyze(self.image, 'composition')
        focal = result['focal_weight_estimate']
        self.assertLess(focal['x'], .4)
        self.assertLess(focal['y'], .4)
        self.assertEqual(focal['strongest_cell'], 1)
        self.assertGreater(result['luminance'][0][0], result['luminance'][2][2])
        self.assertGreater(result['edge_strength'][0][0], result['edge_strength'][2][2])
        self.assertIn('not eye tracking', result['limits'])
        self.assertLess(len(json.dumps(result)), 2500)

    def test_centered_patch_is_balanced(self):
        png(self.image, 96, 96, lambda x, y: (255, 255, 255) if 32 <= x < 64 and 32 <= y < 64 else (0, 0, 0))
        result = study_tools.analyze(self.image, 'composition')
        self.assertAlmostEqual(result['focal_weight_estimate']['x'], .5, delta=.02)
        self.assertAlmostEqual(result['focal_weight_estimate']['y'], .5, delta=.02)
        self.assertEqual(result['focal_weight_estimate']['strongest_cell'], 5)
        self.assertLess(result['mirror_difference']['left_right'], .01)
        self.assertLess(result['mirror_difference']['top_bottom'], .01)

    def test_invalid_skill_rejected_before_decoding(self):
        with mock.patch('work.media_preview._still', side_effect=AssertionError('Must not decode')):
            with self.assertRaises(ValueError):
                study_tools.analyze(self.image, 'evaluate_intent')

    def test_active_formats_missing_files_and_missing_dependencies_fail(self):
        for contents in (b'%!PS-Adobe', b'<svg/>', b'#EXTM3U\nhttps://example.invalid/image'):
            self.image.write_bytes(contents)
            with self.assertRaises(ValueError):
                study_tools.analyze(self.image, 'palette')
        with self.assertRaises(ValueError):
            study_tools.analyze(self.root / 'missing.png', 'palette')
        with mock.patch('work.media_preview.shutil.which', return_value=None):
            with self.assertRaises(RuntimeError):
                study_tools.analyze(self.image, 'palette')

    def test_incomplete_decoder_output_is_rejected(self):
        png(self.image, 4, 4, lambda x, y: (0, 0, 0))
        with mock.patch('work.media_preview._still', return_value=(b'jpeg', (4, 4))):
            with mock.patch('work.media_preview._run', return_value=b'short'):
                with self.assertRaises(RuntimeError):
                    study_tools.analyze(self.image, 'composition')
