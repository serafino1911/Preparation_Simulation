import os
from pathlib import Path
import tempfile
import unittest

from KML.main import _prefix_kml_filename, _resolve_variable


class KmlNamingTests(unittest.TestCase):
    def resolve_in_folder(self, folder_name, configured_variable=None, content=None):
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_folder = Path(temp_dir) / folder_name
            csv_folder.mkdir()
            csv_file = csv_folder / 'input.csv'
            return _resolve_variable(
                str(csv_file),
                configured_variable,
                content or [],
            )

    def test_configured_variable_has_priority(self):
        variable = self.resolve_in_folder(
            'Folder',
            '  ConfigVar  ',
            ['1 HOUR AVERAGE VALUES AT EACH RECEPTOR\n', 'HeaderVar 1\n'],
        )

        self.assertEqual(variable, 'ConfigVar')

    def test_short_alphabetic_parent_folder_has_priority_over_header(self):
        variable = self.resolve_in_folder(
            'VOC',
            content=['1 HOUR AVERAGE VALUES AT EACH RECEPTOR\n', 'HeaderVar 1\n'],
        )

        self.assertEqual(variable, 'VOC')

    def test_folder_name_length_boundaries(self):
        cases = (
            ('AB', 'AB'),
            ('ABCDEF', 'ABCDEF'),
            ('A', None),
            ('ABCDEFG', None),
        )
        for folder_name, expected in cases:
            with self.subTest(folder_name=folder_name):
                self.assertEqual(self.resolve_in_folder(folder_name), expected)

    def test_nonqualifying_folder_falls_back_to_receptor_header(self):
        variable = self.resolve_in_folder(
            'VOC12345',
            content=[
                '1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR\n',
                '\n',
                '   VOC  1\n',
                'RECEPTOR\n',
            ],
        )

        self.assertEqual(variable, 'VOC')

    def test_missing_header_marker_leaves_variable_unset(self):
        variable = self.resolve_in_folder(
            'long-folder',
            content=['A different CSV title\n', 'HeaderVar 1\n'],
        )

        self.assertIsNone(variable)

    def test_custom_output_path_gets_prefix_without_duplication(self):
        output = os.path.join('output', 'input_123.kml')
        prefixed = os.path.join('output', 'VOC_input_123.kml')

        self.assertEqual(_prefix_kml_filename(output, 'VOC'), prefixed)
        self.assertEqual(
            _prefix_kml_filename(os.path.join('output', 'voc_input.kml'), 'VOC'),
            os.path.join('output', 'voc_input.kml'),
        )
        self.assertEqual(_prefix_kml_filename(output, None), output)


if __name__ == '__main__':
    unittest.main()
