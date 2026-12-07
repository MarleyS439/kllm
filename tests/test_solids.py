# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""Solids in charts: pyramids, prisms, polyhedra and any object built from points; the maximized chart window."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kllm.core import solids  # noqa: E402
from kllm.core.plot_spec import VISUALS_PROMPT, PlotError, parse  # noqa: E402

APP = QApplication.instance() or QApplication([])


class SolidsTest(unittest.TestCase):
    def test_regular_polyhedra(self):
        for name, faces, corners in (("tetrahedron", 4, 3), ("octahedron", 8, 3), ("icosahedron", 20, 3), ("dodecahedron", 12, 5)):
            with self.subTest(name=name):
                _points, found = solids.solid(name, 1.0)
                self.assertEqual(len(found), faces)
                self.assertEqual({len(f) for f in found}, {corners})

    def test_pyramids_and_prisms_with_any_base(self):
        self.assertEqual(len(solids.solid("pyramid", 1.0, 6)[1]), 7)
        self.assertEqual(len(solids.solid("prism", 1.0, 3)[1]), 5)

    def test_hull_of_points(self):
        points = solids.parse_points("(0,0,0) (2,0,0) (0,2,0) (0,0,2) (2,2,0)", float)
        self.assertEqual(len(solids.hull_faces(points)), 5)
        with self.assertRaises(solids.SolidError):
            solids.hull_faces(solids.parse_points("(0,0,0) (1,0,0) (0,1,0) (1,1,0)", float))


class SceneTest(unittest.TestCase):
    def test_pyramid_and_portuguese_names(self):
        self.assertEqual(parse("pyramid: h=3").objects, ["pyramid"])
        self.assertEqual(len(parse("piramide: n=6, r=1, h=2").surfaces), 10)  # 6 sides + hexagon base in 4 triangles
        self.assertEqual(parse("dodecaedro").objects, ["dodecahedron"])

    def test_several_shapes_on_one_line(self):
        self.assertEqual(parse("sphere: r=2, cone: r=1, h=2").objects, ["sphere", "cone"])

    def test_any_object_from_points(self):
        self.assertEqual(parse("polyhedron: (0,0,0) (2,0,0) (0,2,0) (0,0,2)").kind, "3d")
        mesh = parse("mesh: (0,0,0) (1,0,0) (1,1,0) (0,1,0) (0.5,0.5,1) | 0 1 4, 1 2 4, 2 3 4, 3 0 4, 0 1 2 3")
        self.assertEqual(len(mesh.surfaces), 6)
        self.assertEqual(parse("polygon: (0,0) (2,0) (1,1.5)").kind, "2d")
        self.assertEqual(parse("line: (0,0,0) (1,2,3) (2,0,1)").kind, "3d")

    def test_problems_say_what_to_fix(self):
        with self.assertRaisesRegex(PlotError, "no vertex 5"):
            parse("mesh: (0,0,0) (1,0,0) (0,1,0) | 0 1 5")
        with self.assertRaisesRegex(PlotError, "faces"):
            parse("mesh: (0,0,0) (1,0,0) (0,1,0)")

    def test_the_model_is_told_it_can_build_anything(self):
        for word in ("pyramid", "polyhedron:", "mesh:", "polygon:"):
            self.assertIn(word, VISUALS_PROMPT)


class MaximizeTest(unittest.TestCase):
    def test_the_chart_opens_maximized_and_fills_the_window(self):
        from kllm.ui.plot_widgets import PlotCard, PlotWindow

        card = PlotCard("pyramid: n=5\nsphere: r=1")
        card.show()
        self.assertTrue(card.max_btn.isVisibleTo(card))
        card.max_btn.click()
        QTest.qWait(50)
        window = card._window
        self.assertIsInstance(window, PlotWindow)
        self.assertTrue(window.isMaximized())
        self.assertFalse(window.card.max_btn.isVisibleTo(window.card))
        window.resize(900, 700)
        QTest.qWait(50)
        self.assertGreater(window.card.canvas.height(), 380)  # the card's canvas is 380 high; here it grows
        window.close()
        card.close()

    def test_broken_chart_has_no_maximize(self):
        from kllm.ui.plot_widgets import PlotCard

        card = PlotCard("y = sin(")
        self.assertFalse(card.max_btn.isVisibleTo(card))


if __name__ == "__main__":
    unittest.main()
