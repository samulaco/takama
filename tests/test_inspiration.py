"""Temporary-vault inspiration boundaries, provenance, rotation and paging."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime

from tables import inspiration
from work import viewer


class InspirationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.worlds = {"w": {"folder": str(self.root / "Projects/W"), "name": "Work"},
                       "q": {"folder": str(self.root / "Projects/Q"), "name": "Other"},
                       "closed": {"folder": str(self.root / "Projects/Closed"), "closed": True}}
        self.studio = SimpleNamespace(vault=self.root, store=SimpleNamespace(tables={"worlds": self.worlds}))
        self.seat = {"id": "a", "role": "worker", "world": "w"}
        self.viewer = viewer.Viewer(self.root)
        self.unseen = patch('studio.launch.unseen_for', return_value=[])
        self.unseen.start()
        self.addCleanup(self.unseen.stop)

    def file(self, path):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('synthetic')
        return path

    def test_mix_origins_types_and_no_repeated_pages(self):
        for base in ('Areas/Design System', 'Projects/W'):
            for i in range(21):
                self.file(f'{base}/image-{i}.png')
            for ext in ('md', 'pdf', 'mp4'):
                self.file(f'{base}/reference.{ext}')
        first = inspiration.feed(self.studio, self.viewer, self.seat)
        second = inspiration.feed(self.studio, self.viewer, self.seat, 1)
        self.assertEqual(len(first['items']), 18)
        self.assertTrue(first['more'])
        self.assertEqual({x['origin'] for x in first['items']}, {'TAKAMA OS', 'Work'})
        self.assertTrue({'.png', '.md', '.pdf', '.mp4'}.issubset({Path(x['path']).suffix for x in first['items']}))
        self.assertFalse({x['path'] for x in first['items']} & {x['path'] for x in second['items']})
        self.assertEqual(first, inspiration.feed(self.studio, self.viewer, self.seat))

    def test_access_rechecks_exclude_outputs_private_unseen_links_and_closed_worlds(self):
        good = self.file('Projects/W/reference.png')
        bad = [self.file(p) for p in ('Projects/Q/other.png', 'Projects/Closed/old.png',
               'Projects/W/CODE/a.png', 'Projects/W/.hidden/a.png', 'Projects/W/TAKAMA/a.md',
               'Projects/W/WIP/Explore/Maker/a.png', 'Me/private.png', 'Projects/W/Secret/a.png')]
        (self.root / 'Projects/W/link.png').symlink_to(self.root / good)
        bad += ['Projects/W/link.png', '../outside.png', 'https://example.test/a.png', '/Projects/W/reference.png']
        with patch('studio.launch.unseen_for', return_value=['Projects/W/Secret']):
            self.assertEqual(inspiration.origin(self.studio, self.viewer, self.seat, good), 'Work')
            for p in bad:
                self.assertIsNone(inspiration.origin(self.studio, self.viewer, self.seat, p), p)
            self.assertEqual([x['path'] for x in inspiration.feed(self.studio, self.viewer, self.seat)['items']], [good])
        self.worlds['w']['closed'] = True
        self.assertIsNone(inspiration.origin(self.studio, self.viewer, self.seat, good))

    def test_design_requires_explicit_share_and_viewer_access_main_only_open_projects(self):
        design = self.file('Areas/Design System/old.md')
        other = self.file('Projects/Q/image.png')
        self.file('Projects/Closed/image.png')
        self.assertEqual(inspiration.origin(self.studio, self.viewer, self.seat, design), 'TAKAMA OS')
        data = ([], [], [])
        with patch('agents.read_scope.load', return_value=data):
            self.assertIsNone(inspiration.origin(self.studio, self.viewer, self.seat, design))
        self.assertIsNone(inspiration.origin(self.studio, None, self.seat, design))
        main = {'id': 'm', 'role': 'main', 'world': 'desk'}
        paths = {x['path'] for x in inspiration.feed(self.studio, self.viewer, main)['items']}
        self.assertEqual(paths, {design, other})

    def test_rotates_old_material_by_day_and_has_bounded_valid_pages(self):
        for i in range(80):
            self.file(f'Projects/W/old-{i}.png')
        with patch('tables.inspiration.datetime') as clock:
            clock.now.return_value = datetime(2026, 1, 1)
            first = inspiration.feed(self.studio, self.viewer, self.seat)
            clock.now.return_value = datetime(2026, 1, 2)
            second = inspiration.feed(self.studio, self.viewer, self.seat)
        self.assertNotEqual(first['items'], second['items'])
        for page in (-1, True, '1', 10000):
            self.assertEqual(inspiration.feed(self.studio, self.viewer, self.seat, page), {'items': [], 'more': False})
        with patch('tables.inspiration._walk', side_effect=AssertionError('origin must not scan inspiration sources')):
            self.assertEqual(inspiration.origin(self.studio, self.viewer, self.seat, 'Projects/W/old-0.png'), 'Work')

    def test_thousands_of_files_are_paged_without_content_reads(self):
        for i in range(1200):
            self.file(f'Projects/W/images/{i}.png')
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('no asset content reads')):
            result = inspiration.feed(self.studio, self.viewer, self.seat)
        self.assertEqual(len(result['items']), 18)
        self.assertTrue(result['more'])
