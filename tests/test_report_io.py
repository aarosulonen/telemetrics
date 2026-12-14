from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from telemetrics.report_io import atomic_text_output


class AtomicOutputTests(unittest.TestCase):
    def test_success_replaces_previous_report_after_close(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'report.txt'
            path.write_text('old', encoding='utf-8')
            with atomic_text_output(path) as stream:
                stream.write('new 🐄')
                self.assertEqual(path.read_text(encoding='utf-8'), 'old')
            self.assertEqual(path.read_text(encoding='utf-8'), 'new 🐄')
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_interruption_does_not_publish_partial_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'nested' / 'report.txt'
            with self.assertRaises(KeyboardInterrupt):
                with atomic_text_output(path) as stream:
                    stream.write('partial')
                    raise KeyboardInterrupt
            self.assertEqual(list(path.parent.iterdir()), [])

    def test_replace_failure_preserves_previous_report_and_cleans_temp(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'report.txt'
            path.write_text('old', encoding='utf-8')
            with patch('telemetrics.report_io.os.replace', side_effect=PermissionError('locked')):
                with self.assertRaises(PermissionError):
                    with atomic_text_output(path) as stream:
                        stream.write('new')
            self.assertEqual(path.read_text(encoding='utf-8'), 'old')
            self.assertEqual(list(path.parent.iterdir()), [path])
