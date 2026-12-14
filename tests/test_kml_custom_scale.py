import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
import types
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

os.environ.setdefault('MPLBACKEND', 'Agg')

import numpy as np
import pandas as pd

from KML import main_array
from windows import farm_operations_window
from windows.kml_remote_window import KMLRemoteWindow, parse_custom_scale


ROOT = Path(__file__).resolve().parent.parent
NS = {'k': 'http://www.opengis.net/kml/2.2'}


class CustomScaleTests(unittest.TestCase):
    def test_parse_rejects_bad_scales(self):
        self.assertEqual(parse_custom_scale('0, 0.25, 2e1'), [0.0, 0.25, 20.0])
        for value in ('', '1', '1,', '1,1', '2,1', '1,nan', '1,inf', 'a,2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_custom_scale(value)

    def test_scale_value_count_and_multiline_input(self):
        values = list(range(400))
        text = ',\n'.join(str(value) for value in values)
        self.assertEqual(parse_custom_scale(text), values)
        self.assertEqual(parse_custom_scale('0\t0.25\n20'), [0.0, 0.25, 20.0])
        self.assertEqual(main_array.validate_custom_levels(values), values)
        with self.assertRaisesRegex(ValueError, '400'):
            parse_custom_scale(text + ', 400')
        with self.assertRaisesRegex(ValueError, '400'):
            main_array.validate_custom_levels(values + [400])

    def test_dialog_loads_csv_scale(self):
        window = KMLRemoteWindow.__new__(KMLRemoteWindow)
        window.window = mock.Mock()
        window.custom_scale_values = []
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / 'scale.csv'
            csv_path.write_text('0\t0.25\n20\n', encoding='utf-8')
            with mock.patch('windows.kml_remote_window.tk.Toplevel') as toplevel, \
                 mock.patch('windows.kml_remote_window.tk.Text') as text_widget, \
                 mock.patch('windows.kml_remote_window.ttk.Frame'), \
                 mock.patch('windows.kml_remote_window.ttk.Label'), \
                 mock.patch('windows.kml_remote_window.ttk.Scrollbar'), \
                 mock.patch('windows.kml_remote_window.ttk.Button') as button, \
                 mock.patch('windows.kml_remote_window.filedialog.askopenfilename',
                            return_value=str(csv_path)):
                window.open_custom_scale_dialog()
                load_csv = next(call.kwargs['command'] for call in button.call_args_list
                                if call.kwargs.get('text') == 'Carica CSV')
                load_csv()
                text_widget.return_value.delete.assert_called_once()
                self.assertEqual(
                    text_widget.return_value.insert.call_args_list[-1].args,
                    ('1.0', '0.0, 0.25, 20.0'),
                )
                toplevel.return_value.destroy.assert_not_called()

    def test_generate_contours_and_legend_with_400_levels(self):
        levels = [float(value) for value in range(400)]
        frame = pd.DataFrame([(x, y, 350) for y in range(3) for x in range(3)],
                             columns=['x_km', 'y_km', 'value'])
        result = io.StringIO()
        with mock.patch.object(main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)):
            main_array.write_custom_contours(result, frame, levels)
        root = ET.fromstring('<root>' + result.getvalue() + '</root>')
        self.assertEqual([float(item.text) for item in root.findall('.//SimpleData')], [350.0])
        with tempfile.TemporaryDirectory() as temp_dir:
            main_array.make_custom_scale((0, 0), (10, 0), str(Path(temp_dir) / 'result.kml'), levels)
            legend = ET.parse(Path(temp_dir) / 'result_scale.kml')
            self.assertEqual(len(legend.findall('.//k:Placemark[k:Point]', NS)), 400)

    def test_dialog_keeps_input_when_too_many_values(self):
        window = KMLRemoteWindow.__new__(KMLRemoteWindow)
        window.window = mock.Mock()
        window.custom_scale_values = [1.0, 2.0]
        with mock.patch('windows.kml_remote_window.tk.Toplevel') as toplevel, \
             mock.patch('windows.kml_remote_window.tk.Text') as text_widget, \
             mock.patch('windows.kml_remote_window.ttk.Frame'), \
             mock.patch('windows.kml_remote_window.ttk.Label'), \
             mock.patch('windows.kml_remote_window.ttk.Scrollbar'), \
             mock.patch('windows.kml_remote_window.ttk.Button') as button, \
             mock.patch('windows.kml_remote_window.messagebox.showerror') as error:
            window.open_custom_scale_dialog()
            save = next(call.kwargs['command'] for call in button.call_args_list
                        if call.kwargs.get('text') == 'Salva')
            text_widget.return_value.get.return_value = ', '.join(map(str, range(401)))
            save()
            error.assert_called_once()
            toplevel.return_value.destroy.assert_not_called()
            self.assertEqual(window.custom_scale_values, [1.0, 2.0])
            text_widget.return_value.get.return_value = ',\n'.join(map(str, range(400)))
            save()
            self.assertEqual(window.custom_scale_values, list(range(400)))
            toplevel.return_value.destroy.assert_called_once()

    def test_configuration_round_trip_and_old_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            interpreter = tk.Tcl()
            window = KMLRemoteWindow.__new__(KMLRemoteWindow)
            window.temp_dir = Path(temp_dir)
            window.parent = None
            values = {
                'job_name': 'job', 'remote_payload_root': 'payload', 'remote_output_dir': '',
                'levels': 400, 'variable': '', 'zone': '32', 'projin': 'utm',
                'projout': 'WGS84', 'static': False, 'use_custom_scale': True,
                'max_scale': 130.0, 'min_scale': 0.0, 'x_col': 'x_km',
                'y_col': 'y_km', 'val_col': 'value', 'scale': 1.0, 'x_shift': 0.0,
                'y_shift': 0.0, 'x_scale_factor': 1.0, 'y_scale_factor': 1.0,
            }
            for name, value in values.items():
                var_class = tk.BooleanVar if isinstance(value, bool) else (
                    tk.IntVar if isinstance(value, int) else
                    tk.DoubleVar if isinstance(value, float) else tk.StringVar)
                setattr(window, name, var_class(master=interpreter, value=value))
            window.custom_scale_values = [0.0, 0.5, 10.0]
            window.available_source_folders = []
            window.selected_source_folders = []
            window._collect_selected_source_folders = lambda: ['source']
            self.assertTrue(window.save_config(show_message=False))
            saved = json.loads((window.temp_dir / 'kml_config.json').read_text(encoding='utf-8'))
            self.assertTrue(saved['use_custom_scale'])
            self.assertEqual(saved['custom_scale_values'], [0.0, 0.5, 10.0])
            window.use_custom_scale.set(False)
            window.custom_scale_values = []
            window.load_existing_config()
            self.assertTrue(window.use_custom_scale.get())
            self.assertEqual(window.custom_scale_values, [0.0, 0.5, 10.0])
            saved.pop('use_custom_scale')
            saved.pop('custom_scale_values')
            (window.temp_dir / 'kml_config.json').write_text(json.dumps(saved), encoding='utf-8')
            window.load_existing_config()
            self.assertFalse(window.use_custom_scale.get())
            self.assertEqual(window.custom_scale_values, [])

    def test_invalid_saved_levels_fail_when_enabled(self):
        for values in (None, [], [1, 1], [1, float('nan')], [1, '2'], [False, 1]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                main_array.validate_custom_levels(values)

    def test_legend_contains_all_thresholds_and_proportional_positions(self):
        levels = [0.0, 1.0, 8.0, 10.0]
        with tempfile.TemporaryDirectory() as temp_dir:
            name = str(Path(temp_dir) / 'result.kml')
            main_array.make_custom_scale((0, 0), (10, 0), name, levels)
            root = ET.parse(Path(temp_dir) / 'result_scale.kml')
            points = root.findall('.//k:Placemark[k:Point]', NS)
            self.assertEqual([p.find('k:name', NS).text for p in points],
                             ['0.0', '1.0', '8.0', '>= 10.0'])
            xs = [float(p.find('k:Point/k:coordinates', NS).text.split(',')[0]) for p in points]
            self.assertAlmostEqual((xs[1] - xs[0]) / (xs[-1] - xs[0]), 0.1)
            self.assertAlmostEqual((xs[2] - xs[0]) / (xs[-1] - xs[0]), 0.8)
            colors = [p.find('k:Style/k:PolyStyle/k:color', NS).text
                      for p in root.findall('.//k:Placemark[k:Polygon]', NS)]
            self.assertEqual(colors, [main_array.scale_color(v, levels) for v in levels])

    def test_contours_use_thresholds_and_max_color(self):
        levels = [1.0, 3.0, 10.0]
        grid = np.array([[0, 0, 0, 0, 0], [0, 2, 4, 2, 0],
                         [0, 4, 20, 4, 0], [0, 2, 4, 2, 0], [0, 0, 0, 0, 0]])
        frame = pd.DataFrame([(x, y, grid[y, x]) for y in range(5) for x in range(5)],
                             columns=['x_km', 'y_km', 'value'])
        result = io.StringIO()
        with mock.patch.object(main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)):
            main_array.write_custom_contours(result, frame, levels)
        root = ET.fromstring('<root>' + result.getvalue() + '</root>')
        placemarks = root.findall('Placemark')
        self.assertEqual({p.find('ExtendedData/SchemaData/SimpleData').text for p in placemarks},
                         {'1.0', '3.0', '10.0'})
        for p in placemarks:
            level = float(p.find('ExtendedData/SchemaData/SimpleData').text)
            self.assertEqual(p.find('Style/PolyStyle/color').text,
                             main_array.scale_color(level, levels))
        self.assertEqual(main_array.scale_color(10.0, levels), main_array.COLOR_LIST[-1])

    def test_constant_threshold_and_values_outside_range(self):
        levels = [1.0, 3.0, 10.0]
        for value, expected in ((0, None), (1, 1), (3, 3), (10, 10), (11, 10)):
            with self.subTest(value=value):
                frame = pd.DataFrame([(x, y, value) for y in range(3) for x in range(3)],
                                     columns=['x_km', 'y_km', 'value'])
                result = io.StringIO()
                with mock.patch.object(main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)):
                    main_array.write_custom_contours(result, frame, levels)
                root = ET.fromstring('<root>' + result.getvalue() + '</root>')
                actual = [float(p.text) for p in root.findall('.//SimpleData')]
                self.assertEqual(actual, [] if expected is None else [expected])

    def test_contour_band_preserves_hole(self):
        frame = pd.DataFrame(
            [(x, y, (x - 4) ** 2 + (y - 4) ** 2) for y in range(9) for x in range(9)],
            columns=['x_km', 'y_km', 'value'],
        )
        result = io.StringIO()
        with mock.patch.object(main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)):
            main_array.write_custom_contours(result, frame, [3.0, 10.0, 20.0])
        root = ET.fromstring('<root>' + result.getvalue() + '</root>')
        first_band = [p for p in root.findall('Placemark')
                      if p.find('.//SimpleData').text == '3.0']
        self.assertEqual(len(first_band), 1)
        self.assertEqual(len(first_band[0].findall('Polygon/innerBoundaryIs')), 1)

    def test_extreme_finite_thresholds(self):
        cases = [([-1e308, 1e308], 0.0, -1e308),
                 ([0.0, sys.float_info.max], sys.float_info.max, sys.float_info.max)]
        for levels, value, expected in cases:
            with self.subTest(levels=levels):
                frame = pd.DataFrame([(x, y, value) for y in range(3) for x in range(3)],
                                     columns=['x_km', 'y_km', 'value'])
                result = io.StringIO()
                with mock.patch.object(main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)):
                    main_array.write_custom_contours(result, frame, levels)
                root = ET.fromstring('<root>' + result.getvalue() + '</root>')
                self.assertEqual([float(p.text) for p in root.findall('.//SimpleData')], [expected])

    def test_custom_converter_creates_kml_and_legend(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            csv = folder / 'input.csv'
            csv.write_text('x_km,y_km,value\n' + ''.join(
                f'{500 + x},{y},{20 if (x, y) == (2, 2) else 0}\n'
                for y in range(5) for x in range(5)), encoding='utf-8')
            output = folder / 'output.kml'
            config = [400, '', '32', 'utm', 'WGS84', False, 130, 0,
                      'x_km', 'y_km', 'value', 1, None, 0, 0, 1, 1, [1.0, 3.0, 10.0]]
            main_array.from_csv_to_kml_configurated(str(csv), config, str(output))
            root = ET.parse(output)
            self.assertTrue(root.findall('.//k:Placemark/k:Polygon', NS))
            self.assertTrue((folder / 'output_scale.kml').exists())

    def test_runner_imports_selected_module_and_passes_custom_levels(self):
        template = (ROOT / 'Working_Files' / 'scripts' / 'python' / 'run_remote_kml.py.template').read_text()
        for module_name, custom in (('main', False), ('main_array', True)):
            with self.subTest(module=module_name):
                fake_module = types.ModuleType(module_name)
                fake_module.from_csv_to_kml_configurated = object()
                script = template.replace('${TPL_KML_MODULE}', module_name).replace(
                    '${TPL_CONFIG_FILENAME_LITERAL}', '"kml_config.json"')
                namespace = {'__file__': str(ROOT / 'runner.py'), '__name__': 'test_runner'}
                old_path = sys.path[:]
                try:
                    with mock.patch.dict(sys.modules, {module_name: fake_module}), mock.patch('os.chdir'):
                        exec(compile(script, 'runner.py', 'exec'), namespace)
                finally:
                    sys.path[:] = old_path
                self.assertIs(namespace['from_csv_to_kml_configurated'], fake_module.from_csv_to_kml_configurated)
                config = {'use_custom_scale': custom, 'custom_scale_values': [1, 3, 10]}
                built = namespace['build_configuration_tuple'](config, 'VOC')
                self.assertEqual(len(built), 18 if custom else 17)
                if custom:
                    self.assertEqual(built[17], [1, 3, 10])

    def test_remote_upload_selects_matching_module(self):
        for enabled, expected in ((False, 'main.py'), (True, 'main_array.py')):
            with self.subTest(enabled=enabled):
                window = farm_operations_window.FarmOperationsWindow.__new__(
                    farm_operations_window.FarmOperationsWindow)
                window.farm_config = {'working_folder': '/work'}
                window.jump_password = mock.Mock(get=lambda: 'password')
                window.target_password = mock.Mock(get=lambda: 'password')
                window.same_credentials = mock.Mock(get=lambda: True)
                window.temp_dir = Path('.')
                window._script_template_cache = {}
                window._read_json_file_safe = mock.Mock(return_value={
                    'job_name': 'job', 'remote_payload_root': 'payload',
                    'remote_output_dir': '', 'use_custom_scale': enabled,
                    'custom_scale_values': [1, 3, 10],
                })
                window.log_message = mock.Mock()
                window._scheduler_label = mock.Mock(return_value='scheduler')
                window._build_scheduler_submission = mock.Mock(return_value='submit')
                jump, target = mock.MagicMock(), mock.MagicMock()
                stdout, stderr = mock.MagicMock(), mock.MagicMock()
                stdout.read.return_value = b'submitted'
                stdout.channel.recv_exit_status.return_value = 0
                stderr.read.return_value = b''
                target.exec_command.return_value = (None, stdout, stderr)
                sftp = target.open_sftp.return_value
                with mock.patch.object(farm_operations_window, 'paramiko', create=True) as paramiko, \
                     mock.patch.object(farm_operations_window.messagebox, 'showinfo'), \
                     mock.patch.object(farm_operations_window.messagebox, 'showerror') as error:
                    paramiko.SSHClient.side_effect = [jump, target]
                    window._launch_remote_kml_thread()
                error.assert_not_called()
                local, remote = sftp.put.call_args_list[0].args
                self.assertEqual(Path(local).name, expected)
                self.assertEqual(remote.rsplit('/', 1)[-1], expected)
                rendered = sftp.open.return_value.__enter__.return_value.write.call_args_list[0].args[0]
                self.assertIn(f'from {expected[:-3]} import from_csv_to_kml_configurated', rendered)

    def test_rendered_remote_payload_generates_custom_outputs(self):
        template = (ROOT / 'Working_Files' / 'scripts' / 'python' / 'run_remote_kml.py.template').read_text()
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            source = folder / 'source' / 'VOC'
            source.mkdir(parents=True)
            (source / 'input.csv').write_text('x_km,y_km,value\n' + ''.join(
                f'{500 + x},{y},{20 if (x, y) == (2, 2) else 0}\n'
                for y in range(5) for x in range(5)), encoding='utf-8')
            shutil.copyfile(ROOT / 'KML' / 'main_array.py', folder / 'main_array.py')
            script = template.replace('${TPL_KML_MODULE}', 'main_array').replace(
                '${TPL_CONFIG_FILENAME_LITERAL}', '"kml_config.json"')
            (folder / 'run_remote_kml.py').write_text(script, encoding='utf-8')
            config = {'working_folder': str(folder), 'source_folders': ['source'],
                      'use_custom_scale': True, 'custom_scale_values': [1, 3, 10]}
            (folder / 'kml_config.json').write_text(json.dumps(config), encoding='utf-8')
            result = subprocess.run([sys.executable, str(folder / 'run_remote_kml.py')],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(json.loads(result.stdout)['processed_count'], 1)
            self.assertTrue((source / 'VOC_input.kml').exists())
            self.assertTrue((source / 'VOC_input_scale.kml').exists())
            config['custom_scale_values'] = [1, 1]
            (folder / 'kml_config.json').write_text(json.dumps(config), encoding='utf-8')
            invalid = subprocess.run([sys.executable, str(folder / 'run_remote_kml.py')],
                                     capture_output=True, text=True, timeout=30)
            self.assertEqual(invalid.returncode, 13, invalid.stderr)
            self.assertIn('scala personalizzata non valida', invalid.stderr)


if __name__ == '__main__':
    unittest.main()
