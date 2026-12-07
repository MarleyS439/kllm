# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""Formulas and interactive charts in answers."""
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kllm.core import math_render  # noqa: E402
from kllm.core.markdown_render import render_markdown_html, split_plot_blocks  # noqa: E402
from kllm.core.mathexpr import ExprError, Function, integral, sample  # noqa: E402
from kllm.core.plot_spec import PlotError, parse  # noqa: E402

APP = QApplication.instance() or QApplication([])


class ExpressionTest(unittest.TestCase):
    def test_written_like_people_write(self):
        cases = {"x² - 2x": "x**2-2*x", "f(x) = 2sen x": "2*sin(x)", "z = sin(x)*cos(y)": "sin(x)*cos(y)",
                 "xy": "x*y", "√(x+2)": "sqrt(x+2)", "3(x+1)(x-1)": "3*(x+1)*(x-1)", "e^-(x^2+y^2)": "e**-(x**2+y**2)"}
        for text, source in cases.items():
            self.assertEqual(Function(text).source, source, text)
        self.assertEqual(Function("x^2 + y^2")(3, 4), 25.0)

    def test_only_math_gets_through(self):
        for text in ("__import__('os')", "import os", "open(x)", "x.real", "lambda: 1", "[x]", "sin(x, 2)", "z"):
            with self.assertRaises(ExprError, msg=text):
                Function(text)
        self.assertIsNone(Function("9^9^9")(1))

    def test_gaps_asymptotes_and_integral(self):
        self.assertIsNone(Function("log(x)")(-1))
        self.assertEqual(sum(y is None for _, y in sample(Function("tan(x)"), -3, 3, 241)), 2)
        self.assertAlmostEqual(integral(Function("x^2 - 2x"), 0, 2), -4 / 3, places=6)
        self.assertIsNone(integral(Function("tan(x)"), 0, 3))


class PlotSpecTest(unittest.TestCase):
    def test_kinds(self):
        two = parse("title: Parábola\ny = x^2 - 2x\ny = 2x - 4\nx: -2..4\nintegral: 0..2\nderivative")
        self.assertEqual((two.kind, two.title, two.x_range, two.integral, two.derivative), ("2d", "Parábola", (-2, 4), (0, 2), True))
        three = parse("z = sin(x)*cos(y)\nx: -pi..pi\ny = -3..3")
        self.assertEqual(three.kind, "3d")
        self.assertAlmostEqual(three.x_range[1], math.pi)
        self.assertEqual(parse("bars: Jan=120, Fev=80").bars, [("Jan", 120.0), ("Fev", 80.0)])
        self.assertEqual(parse("points: (1, 2), (3, 4)").points, [(1.0, 2.0), (3.0, 4.0)])
        self.assertAlmostEqual(parse("y = sin(x)").x_range[1], 2 * math.pi)

    def test_what_small_models_write(self):
        spec = parse("title: Função \\( f(x) = x^2 \\)\ny2: x^2 - 2x\nderivada: 2x - 2\ng(x) = 3\nTítulo: Área\nx: 0 até 2")
        self.assertEqual([(f.label, f.source) for f in spec.functions], [("y2", "x**2-2*x"), ("derivada", "2*x-2"), ("", "3")])
        self.assertEqual((spec.title, spec.x_range, spec.derivative), ("Área", (0, 2), False))

    def test_shapes_curves_and_parametric_surfaces(self):
        shapes = parse("esfera: r=2, centro=(1, 0, 0)\ncube: size=1\ntorus: R=2, r=0.5\ncylinder: r=1, h=3\ncone(1)\nhelix: r=1, turns=3")
        self.assertEqual((shapes.kind, shapes.objects), ("3d", ["sphere", "cube", "torus", "cylinder", "cone", "helix"]))
        sphere = shapes.surfaces[0].make(5, 5)
        self.assertAlmostEqual(sphere[2][2][0], -1.0)  # u = pi, v = pi/2: center x 1 minus radius 2
        curve = parse("x = cos(t)\ny = sin(t)\nz = t/5\nt: 0..6pi")
        self.assertEqual((curve.kind, curve.curves[0].dims), ("3d", 3))
        self.assertAlmostEqual(curve.curves[0].points[-1][2], 6 * math.pi / 5)
        flat = parse("x = sin(3t)\ny = sin(2t)\ncircle: r=2")
        self.assertEqual((flat.kind, len(flat.curves)), ("2d", 2))
        surface = parse("x = cos(u)*sin(v)\ny = sin(u)*sin(v)\nz = cos(v)\nu: 0..2pi\nv: 0..pi")
        self.assertEqual((surface.kind, surface.objects), ("3d", ["parametric surface"]))
        self.assertEqual(parse("points3d: (1, 2, 3), (0, 0, 0)").points3d, [(1.0, 2.0, 3.0), (0.0, 0.0, 0.0)])
        # Ranges written as expressions and with a step
        self.assertAlmostEqual(parse("y = sin(x)\nx: -2*pi..2*pi :0.1").x_range[0], -2 * math.pi)
        with self.assertRaises(PlotError):
            parse("x = cos(t)")  # a curve needs y too
        # What small models add: settings KLLM does not need, and shapes without a position
        self.assertEqual(parse("helix: r=1\ncenter=(0, 0, 0)\ncolor: red").objects, ["helix"])
        lined = parse("cube: size=1\ncone: r=1, h=1")
        middles = [sum(p[0] for row in s.make(5, 5) for p in row) / 25 for s in (lined.surfaces[0], lined.surfaces[-1])]
        self.assertLess(middles[0], middles[1] - 1)

    def test_problems(self):
        for code in ("import os", "", "x: 1..1", "bars: a=b"):
            with self.assertRaises(PlotError, msg=code):
                parse(code)


class MathTest(unittest.TestCase):
    def test_unicode_fallback(self):
        self.assertEqual(math_render.to_unicode(r"\frac{a}{b - 3} \cdot \sqrt{90} \approx 9"), "a/(b − 3) · √90 ≈ 9")
        self.assertEqual(math_render.to_unicode(r"x^2 + y_1"), "x² + y₁")
        self.assertEqual(math_render.to_unicode(r"\int_0^{1} x\,dx"), "∫₀¹ x dx")

    def test_markdown_draws_formulas_and_leaves_the_rest(self):
        html = render_markdown_html(r"Área \( \pi r^2 \), custa $10 ou $20 e `\(x\)` fica.  \[ \frac{1}{3} \]", dark=False)
        self.assertIn("$10 ou $20", html)
        self.assertIn(r"\(x\)</code>", html)
        expected = 2 if math_render.matplotlib_available() else 0
        self.assertEqual(html.count(f'src="{math_render.SCHEME}:'), expected)
        if not expected:
            self.assertIn("π r²", html)

    def test_unknown_latex_becomes_text(self):
        html = math_render.formula_html(r"\begin{pmatrix} 1 & 2 \end{pmatrix}", True, True)
        self.assertIn("1 2", html)


class SplitTest(unittest.TestCase):
    def test_closed_plot_blocks_are_cut_out(self):
        text = "Antes\n\n```plot\ny = x\n```\n\nDepois\n\n```python\nprint(1)\n```"
        self.assertEqual([k for k, _ in split_plot_blocks(text)], ["text", "plot", "text"])
        # Still streaming: stays in the text as code
        self.assertEqual([k for k, _ in split_plot_blocks("Antes\n```plot\ny = x")], ["text"])


class WidgetTest(unittest.TestCase):
    def card(self, text):
        from kllm.core.models import ChatMessage
        from kllm.ui.chat_view import MessageCard

        card = MessageCard(ChatMessage(role="assistant", content=text))
        card.resize(700, 900)
        card.show()
        QTest.qWait(10)
        return card

    def test_answer_with_charts(self):
        from kllm.ui.plot_widgets import BarCanvas, Plot2DCanvas, Plot3DCanvas, PlotCard

        card = self.card("Texto\n\n```plot\ny = x^2\n```\n\n```plot\nz = x*y\n```\n\n```plot\nbars: a=1, b=2\n```\n\nFim")
        self.assertEqual([k for k, _, _ in card._segments], ["text", "plot", "plot", "plot", "text"])
        self.assertEqual([type(c.canvas) for c in card.findChildren(PlotCard)], [Plot2DCanvas, Plot3DCanvas, BarCanvas])
        broken = PlotCard("y = import os")
        self.assertIsNone(broken.canvas)

    def test_streaming_keeps_the_chart(self):
        from kllm.ui.plot_widgets import PlotCard

        card = self.card("Veja:\n\n```plot\ny = x^2\n```\n\nO míni")
        chart = card.findChildren(PlotCard)[0]
        card.set_content("Veja:\n\n```plot\ny = x^2\n```\n\nO mínimo é em x = 0.")
        self.assertIs(card.findChildren(PlotCard)[0], chart)
        card.set_content("Sem gráfico agora.")
        QTest.qWait(10)
        self.assertEqual([k for k, _, _ in card._segments], ["text"])

    def test_zoom_pan_and_turn(self):
        from kllm.ui.plot_widgets import Plot2DCanvas, Plot3DCanvas

        two = Plot2DCanvas(parse("y = x^2\nx: -10..10"))
        two.resize(600, 280)
        two.zoom(QPointF(two.plot_rect().center()), 0.5, None)
        self.assertAlmostEqual(two.x1 - two.x0, 10, places=6)
        two.reset()
        self.assertEqual((two.x0, two.x1), (-10, 10))
        three = Plot3DCanvas(parse("z = x*y"))
        three.resize(600, 360)
        three.show()
        before = three.azimuth
        QTest.mousePress(three, Qt.MouseButton.LeftButton, pos=QPoint(300, 180))
        QTest.mouseMove(three, QPoint(360, 180))
        QTest.mouseRelease(three, Qt.MouseButton.LeftButton, pos=QPoint(360, 180))
        self.assertNotEqual(three.azimuth, before)
        three.grab()  # paints without errors
        scene = Plot3DCanvas(parse("sphere: r=1\ncube: size=1, center=(3, 0, 0)\nhelix: r=1\npoints3d: (0, 0, 2)"))
        scene.resize(600, 380)
        self.assertTrue(scene.equal)
        scene.grab()
        self.assertTrue(any(kind == "segment" for kind, _g, _v in scene._items))
        circle = Plot2DCanvas(parse("circle: r=1"))
        circle.resize(600, 280)
        circle.grab()
        y0, y1 = circle.y_range(None)
        rect = circle.plot_rect()
        # Same scale on both axes: a circle stays round
        self.assertAlmostEqual((circle.x1 - circle.x0) / rect.width(), (y1 - y0) / rect.height(), places=6)


if __name__ == "__main__":
    unittest.main()
