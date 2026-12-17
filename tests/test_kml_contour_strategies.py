import io
import os
import sys
import unittest
from unittest import mock
import warnings
import xml.etree.ElementTree as ET

os.environ.setdefault('MPLBACKEND', 'Agg')

import numpy as np
import pandas as pd
from matplotlib.path import Path

from KML import main_array


class ContourStrategyTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame(
            [(x, y, 8.0 if (x, y) == (1, 1) else 0.0)
             for y in range(3) for x in range(3)],
            columns=['x_km', 'y_km', 'value'],
        )
        self.converter = mock.patch.object(
            main_array, 'converter_UTM_DEC', side_effect=lambda x, y: (x, y)
        )
        self.converter.start()
        self.addCleanup(self.converter.stop)

    def filled_contours(self, frame, levels, kind):
        if kind == 'inter':
            return main_array.dataframe_contures_inter(frame, levels)[0]
        if kind == 'inter_limitato':
            return main_array.dataframe_contures_inter(frame, levels, include_upper=False)[0]
        if kind == 'fasce_vicino':
            return main_array.dataframe_contures_fasce_vicino(frame, levels)[0]
        if kind == 'fasce_superiori':
            return main_array.dataframe_contures_fasce_superiori(frame, levels)[0]
        raise ValueError(kind)

    def test_lower_strategy_preserves_original_contours(self):
        original, x, y = main_array.dataframe_contures(self.frame, [1.0, 3.0, 7.0])
        lower, lower_x, lower_y = main_array.dataframe_contures_inferiore(
            self.frame, [1.0, 3.0, 7.0]
        )
        self.assertEqual((lower_x, lower_y), (x, y))
        self.assertEqual([(p.level, p.poligono) for p in lower],
                         [(p.level, p.poligono) for p in original])

    def test_nearest_strategy_uses_midpoints_and_grid_perimeter(self):
        contours, x, y = main_array.dataframe_contures_vicino(
            self.frame, [1.0, 3.0, 7.0]
        )
        self.assertEqual([p.level for p in contours], [1.0, 3.0, 7.0])
        self.assertEqual((x, y), ([0, 1, 2], [0, 1, 2]))
        self.assertEqual(contours[0].poligono, [[(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]])
        for contour, expected_min_y in zip(contours[1:], [0.25, 0.625]):
            self.assertEqual(len(contour.poligono), 1)
            self.assertAlmostEqual(min(point[1] for point in contour.poligono[0]), expected_min_y)

    def test_nearest_uses_same_automatic_levels_as_original(self):
        original, _, _ = main_array.dataframe_contures(self.frame, 3)
        nearest, _, _ = main_array.dataframe_contures_vicino(self.frame, 3)
        self.assertEqual([p.level for p in nearest], [p.level for p in original])

    def test_nearest_rejects_unrepresentable_midpoint(self):
        adjacent = np.nextafter(1.0, 2.0)
        with self.assertRaisesRegex(ValueError, 'representable'):
            main_array.dataframe_contures_vicino(self.frame, [1.0, adjacent])

    def test_filled_strategies_classify_values_and_exact_thresholds(self):
        levels = [1.0, 3.0, 10.0]
        cases = {
            'inter': [(0, None), (1, 1), (2, 1), (3, 3), (10, 10), (11, 10)],
            'inter_limitato': [(0, None), (1, 1), (3, 3), (10, None), (11, None)],
            'fasce_vicino': [(0, 1), (1.9, 1), (2, 3), (6.5, 10), (11, 10)],
            'fasce_superiori': [(0, 1), (1, 1), (2, 3), (3, 3), (10, 10), (11, None)],
        }
        for kind, samples in cases.items():
            for value, expected in samples:
                with self.subTest(kind=kind, value=value):
                    frame = pd.DataFrame(
                        [(x, y, value) for y in range(5) for x in range(5)],
                        columns=['x_km', 'y_km', 'value'],
                    )
                    bands = self.filled_contours(frame, levels, kind)
                    containing = []
                    for band in bands:
                        for rings in band.poligono:
                            if (Path(rings[0]).contains_point((2, 2))
                                    and not any(Path(ring).contains_point((2, 2)) for ring in rings[1:])):
                                containing.append(float(band.level))
                    self.assertEqual(containing, [] if expected is None else [expected])

    def test_outer_only_kml_preserves_exteriors_and_disconnected_polygons(self):
        frame = pd.DataFrame(
            [(x, y, 20.0 if (x, y) in ((2, 2), (6, 2)) else 0.0)
             for y in range(5) for x in range(9)],
            columns=['x_km', 'y_km', 'value'],
        )
        levels = [1.0, 3.0, 10.0]
        for kind in ('inter', 'inter_limitato', 'fasce_vicino'):
            with self.subTest(kind=kind):
                bands = self.filled_contours(frame, levels, kind)
                self.assertTrue(any(len(rings) > 1 for band in bands for rings in band.poligono))
                result = io.StringIO()
                main_array._write_filled_contours(result, bands, levels, outer_only=True)
                root = ET.fromstring('<root>' + result.getvalue() + '</root>')
                actual = root.findall('.//MultiGeometry/Polygon')
                expected = [rings[0] for band in bands for rings in band.poligono]
                self.assertEqual(len(actual), len(expected))
                for polygon, exterior in zip(actual, expected):
                    self.assertIsNone(polygon.find('innerBoundaryIs'))
                    coordinates = polygon.find('./outerBoundaryIs/LinearRing/coordinates').text
                    self.assertEqual(
                        [tuple(map(float, point.split(',')[:2])) for point in coordinates.split()],
                        exterior,
                    )

    def test_default_filled_kml_still_preserves_holes(self):
        frame = pd.DataFrame(
            [(x, y, 20.0 if (x, y) == (2, 2) else 0.0)
             for y in range(5) for x in range(5)],
            columns=['x_km', 'y_km', 'value'],
        )
        levels = [1.0, 3.0, 10.0]
        bands = main_array.dataframe_contures_fasce_superiori(frame, levels)[0]
        result = io.StringIO()
        main_array._write_filled_contours(result, bands, levels)
        root = ET.fromstring('<root>' + result.getvalue() + '</root>')
        self.assertTrue(root.findall('.//innerBoundaryIs'))

    def test_inter_accepts_extreme_finite_levels(self):
        frame = pd.DataFrame(
            [(x, y, 0.0) for y in range(5) for x in range(5)],
            columns=['x_km', 'y_km', 'value'],
        )
        with warnings.catch_warnings():
            warnings.simplefilter('error', RuntimeWarning)
            result = io.StringIO()
            levels = [-sys.float_info.max, sys.float_info.max]
            bands = main_array.dataframe_contures_inter(frame, levels)[0]
            main_array._write_filled_contours(result, bands, levels, outer_only=True)
        root = ET.fromstring('<root>' + result.getvalue() + '</root>')
        self.assertEqual(len(root.findall('Placemark')), 1)


if __name__ == '__main__':
    unittest.main()
