import pathlib
import tempfile
import unittest
from unittest.mock import patch
import build


class BuilderTests(unittest.TestCase):
    def test_full_ads_group_preserved_and_counted(self):
        import json
        ads = build.group('category-ads-all', ['ads.example', 'tracker.example']) + build.blob(7, b'unknown-preserved')
        upstream = b''.join(build.blob(1, g) for g in [
            build.group('private', ['local.test']),
            build.group('ru-blocked', ['blocked%d.test' % i for i in range(1000)]), ads])
        ip = b''.join(build.blob(1, build.blob(1, n)) for n in [b'PRIVATE', b'RU'])
        geoblock = '\n'.join('geo%d.test' % i for i in range(100)).encode()
        with tempfile.TemporaryDirectory() as d:
            with patch.object(build, 'fetch', side_effect=[upstream, geoblock, ip]):
                build.build(d)
            current = pathlib.Path(d) / 'current'
            cats = build.categories((current / 'geosite.dat').read_bytes())
            self.assertEqual(cats['category-ads-all'], ads)
            self.assertEqual(set(cats), {'private', 'ru-blocked', 'category-ads-all', 'geo-block', 'beemoov'})
            manifest = json.loads((current / 'manifest.json').read_text())
            self.assertEqual(manifest['counts']['category-ads-all'], 2)
            self.assertEqual(manifest['sources']['geosite'], build.BASE + 'geosite.dat')

    def test_bad_ads_retains_previous_generation(self):
        base = [build.group('private', ['local.test']), build.group('ru-blocked', ['b%d.test' % i for i in range(1000)])]
        for ads in [None, build.group('category-ads-all', []), build.blob(1, b'CATEGORY-ADS-ALL') + build.blob(2, b'\x12\xff')]:
            with self.subTest(ads=ads), tempfile.TemporaryDirectory() as d:
                root = pathlib.Path(d)
                old = root / 'release-old'
                old.mkdir()
                (old / 'geosite.dat').write_bytes(b'known-good')
                (root / 'current').symlink_to(old.name)
                upstream = b''.join(build.blob(1, g) for g in base + ([] if ads is None else [ads]))
                with patch.object(build, 'fetch', return_value=upstream):
                    with self.assertRaises((ValueError, KeyError)):
                        build.build(root)
                self.assertEqual((root / 'current').readlink(), pathlib.Path('release-old'))
                self.assertEqual((root / 'current' / 'geosite.dat').read_bytes(), b'known-good')
                self.assertEqual(list(root.glob('.build-*')), [])

    def test_suffix_group_roundtrip(self):
        data = build.blob(1, build.group('geo-block', ['example.com', 'example.org']))
        cats = build.categories(data)
        self.assertEqual(build.domains(cats['geo-block']), [(2, 'example.com'), (2, 'example.org')])

    def test_truncated_wire_rejected(self):
        for data in [b'\x0a\xff', b'\x0a\x05x', b'\x00', b'\x0d\x01']:
            with self.subTest(data=data), self.assertRaises(ValueError):
                list(build.fields(data))

    def test_previous_generation_survives_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            old = root / 'release-old'
            old.mkdir()
            (old / 'geosite.dat').write_bytes(b'previous-known-good')
            (root / 'current').symlink_to(old.name)
            with patch.object(build, 'fetch', return_value=b'broken upstream'):
                with self.assertRaises((ValueError, KeyError, StopIteration, UnicodeError)):
                    build.build(root)
            self.assertEqual((root / 'current').readlink(), pathlib.Path('release-old'))
            self.assertEqual((root / 'current' / 'geosite.dat').read_bytes(), b'previous-known-good')
            self.assertEqual(list(root.glob('.build-*')), [])


if __name__ == '__main__':
    unittest.main()
