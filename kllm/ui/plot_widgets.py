# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Interactive charts for `plot` blocks: 2D functions and points, 3D surfaces and bars.

Drawn with QPainter (QtWidgets, LGPL) instead of Qt Charts, Qt Graphs or Qt Quick 3D, whose open-source editions are
GPL only and do not fit KLLM's license. Hover shows exact values; after a click on the chart, the wheel zooms (Ctrl +
wheel works at any time, so plain scrolling keeps moving the chat); dragging pans a 2D chart or turns a 3D surface;
double-click restores the initial view.
"""
import math
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from kllm.core.mathexpr import Function, break_jumps, integral, pretty
from kllm.core.plot_spec import PlotError, PlotSpec, parse
from kllm.i18n import _
from kllm.ui.theme import create_tool_button

# Breeze accent colors, in the order lines get them
SERIES_COLORS = ["#3daee9", "#f67400", "#27ae60", "#da4453", "#9b59b6", "#fdbc4b"]
# Viridis-like ramp for surface heights
_RAMP = [(0.0, (68, 1, 84)), (0.25, (59, 82, 139)), (0.5, (33, 145, 140)), (0.75, (94, 201, 98)), (1.0, (253, 231, 37))]


def _palette(role: QPalette.ColorRole) -> QColor:
    return QApplication.palette().color(role)


def nice_ticks(low: float, high: float, count: int) -> List[float]:
    """Round tick values: 1, 2 or 5 times a power of ten."""
    raw = (high - low) / max(1, count)
    if not raw > 0 or not math.isfinite(raw):
        return []
    power = 10 ** math.floor(math.log10(raw))
    step = next((f * power for f in (1, 2, 5, 10) if f * power >= raw), raw)
    first = math.ceil(low / step) * step
    ticks, value = [], first
    while value <= high + step * 1e-9 and len(ticks) < 40:
        ticks.append(0.0 if abs(value) < step * 1e-9 else value)
        value += step
    return ticks


def format_number(value: float) -> str:
    size = abs(value)
    if size >= 1e6 or (0 < size < 1e-3):
        return f"{value:.3g}"
    digits = 0 if size >= 1000 or value == int(value) else 1 if size >= 100 else 2 if size >= 1 else 3
    text = f"{value:,.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace("-", "−")


def robust_range(values: Sequence[float]) -> Tuple[float, float]:
    """Min and max, ignoring isolated spikes near asymptotes (beyond 5–95% of the points plus half their spread)."""
    ordered = sorted(v for v in values if v is not None and math.isfinite(v))
    if not ordered:
        return (-1.0, 1.0)
    low, high = ordered[0], ordered[-1]
    if len(ordered) >= 20:
        q05, q95 = ordered[int(len(ordered) * 0.05)], ordered[math.ceil(len(ordered) * 0.95) - 1]
        spread = (q95 - q05) or 1.0
        low, high = max(low, q05 - spread * 0.5), min(high, q95 + spread * 0.5)
    if high - low < 1e-12:
        low, high = low - 1, high + 1
    return (low, high)


def ramp(t: float) -> QColor:
    t = min(1.0, max(0.0, t))
    for (a, ca), (b, cb) in zip(_RAMP, _RAMP[1:]):
        if t <= b:
            f = (t - a) / (b - a)
            return QColor(*(round(x + (y - x) * f) for x, y in zip(ca, cb)))
    return QColor(*_RAMP[-1][1])


class _Canvas(QWidget):
    """Shared behaviour: focus on click, wheel only when focused or with Ctrl, theme colors."""

    def __init__(self, spec: PlotSpec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._hover: Optional[QPointF] = None
        self._press: Optional[QPointF] = None

    def wants_wheel(self, event) -> bool:
        return self.hasFocus() or bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)

    def wheelEvent(self, event):
        if not self.wants_wheel(event):
            event.ignore()  # let the chat scroll
            return
        self.zoom(event.position(), 0.8 if event.angleDelta().y() > 0 else 1.25, event)
        event.accept()

    def zoom(self, at: QPointF, factor: float, event) -> None:
        pass

    def leaveEvent(self, _event):
        self._hover = None
        self.update()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def reset(self) -> None:
        pass

    def mouseDoubleClickEvent(self, _event):
        self.reset()
        self.update()

    def _frame(self, painter: QPainter) -> None:
        if self.hasFocus():
            pen = QPen(_palette(QPalette.ColorRole.Highlight), 1)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))

    def _tooltip(self, painter: QPainter, lines: List[Tuple[str, Optional[QColor]]], at: QPointF) -> None:
        if not lines:
            return
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() * 0.9))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = max(metrics.horizontalAdvance(text) for text, _color in lines) + 22
        height = metrics.height() * len(lines) + 10
        x = at.x() + 14 if at.x() + 14 + width < self.width() else at.x() - 14 - width
        y = min(max(4.0, at.y() - height / 2), self.height() - height - 4)
        box = QRectF(x, y, width, height)
        background = QColor(_palette(QPalette.ColorRole.ToolTipBase))
        background.setAlpha(235)
        painter.setPen(QPen(_palette(QPalette.ColorRole.Mid), 1))
        painter.setBrush(background)
        painter.drawRoundedRect(box, 3, 3)
        for index, (text, color) in enumerate(lines):
            top = y + 5 + index * metrics.height()
            if color is not None:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawEllipse(QRectF(x + 6, top + metrics.height() / 2 - 3, 6, 6))
            painter.setPen(_palette(QPalette.ColorRole.ToolTipText))
            painter.drawText(QPointF(x + 16, top + metrics.ascent()), text)


class Plot2DCanvas(_Canvas):
    """Functions of x, their derivative, the integral area and points."""

    MARGIN_LEFT, MARGIN_BOTTOM, MARGIN_TOP, MARGIN_RIGHT = 48, 22, 8, 10

    def __init__(self, spec: PlotSpec, parent=None):
        super().__init__(spec, parent)
        self.setFixedHeight(280)
        self.series: List[Tuple[str, Callable[[float], Optional[float]], QColor, bool]] = []
        for index, function in enumerate(spec.functions):
            name = f"{function.label} = {pretty(function.source)}" if function.label else f"y = {pretty(function.source)}"
            self.series.append((name, function, QColor(SERIES_COLORS[index % len(SERIES_COLORS)]), False))
        if spec.derivative and spec.functions:
            first = spec.functions[0]
            span = spec.x_range[1] - spec.x_range[0]
            self.series.append((_("derivative of {name}").format(name=pretty(first.source)),
                                self._derivative(first, span), QColor(SERIES_COLORS[1]), True))
        self.area = None
        if spec.integral and spec.functions:
            self.area = integral(spec.functions[0], *spec.integral)
        # Curves (circles, x(t) and y(t)) without functions keep equal axes, so a circle stays round
        self.equal = bool(spec.curves) and not spec.functions
        points = [p for c in spec.curves for p in c.points if p] + list(spec.points)
        self.bbox = ((min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points))
                     if points else (-1.0, -1.0, 1.0, 1.0))
        self.reset()

    @staticmethod
    def _derivative(function: Function, span: float) -> Callable[[float], Optional[float]]:
        h = max(span, 1e-9) * 1e-5

        def slope(x: float) -> Optional[float]:
            ahead, behind = function(x + h), function(x - h)
            return None if ahead is None or behind is None else (ahead - behind) / (2 * h)

        return slope

    def reset(self) -> None:
        self.x0, self.x1 = self.spec.x_range
        self.manual_y: Optional[Tuple[float, float]] = self.spec.y_range
        self._fit = self.equal and not self.spec.y_range

    def _fit_equal(self) -> None:
        """Show the whole drawing with the same scale on both axes, for the widget's current size."""
        rect = self.plot_rect()
        x0, y0, x1, y1 = self.bbox
        width, height = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
        span = max(width, height * rect.width() / rect.height()) * 1.12
        middle = (x0 + x1) / 2
        self.x0, self.x1 = middle - span / 2, middle + span / 2

    def curve_color(self, curve) -> QColor:
        return QColor(SERIES_COLORS[(len(self.spec.functions) + curve.group) % len(SERIES_COLORS)])

    # ---- geometry

    def plot_rect(self) -> QRectF:
        return QRectF(self.MARGIN_LEFT, self.MARGIN_TOP, max(10, self.width() - self.MARGIN_LEFT - self.MARGIN_RIGHT),
                      max(10, self.height() - self.MARGIN_TOP - self.MARGIN_BOTTOM))

    def samples(self) -> List[List[Tuple[float, Optional[float]]]]:
        count = max(60, int(self.plot_rect().width() / 1.5))
        step = (self.x1 - self.x0) / (count - 1)
        xs = [self.x0 + i * step for i in range(count)]
        return [break_jumps([(x, function(x)) for x in xs]) for _name, function, _color, _dashed in self.series]

    def y_range(self, curves) -> Tuple[float, float]:
        if self.manual_y:
            return self.manual_y
        if self.equal:
            rect = self.plot_rect()
            half = (self.x1 - self.x0) * rect.height() / rect.width() / 2
            middle = (self.bbox[1] + self.bbox[3]) / 2
            return (middle - half, middle + half)
        values = [y for curve in curves for _x, y in curve if y is not None]
        values += [py for px, py in self.spec.points if self.x0 <= px <= self.x1]
        if self.area is not None:
            values.append(0.0)
        low, high = robust_range(values)
        pad = (high - low) * 0.08
        return (low - pad, high + pad)

    def zoom(self, at: QPointF, factor: float, event) -> None:
        rect = self.plot_rect()
        fx = min(1.0, max(0.0, (at.x() - rect.left()) / rect.width()))
        center = self.x0 + fx * (self.x1 - self.x0)
        span = max(1e-9, (self.x1 - self.x0) * factor)
        y_before = self.y_range(None) if self.manual_y else None
        self.x0, self.x1 = center - fx * span, center - fx * span + span
        self._fit = False
        if self.manual_y and self.equal or event is not None and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # Shift + wheel also zooms the y axis
            y0, y1 = y_before or self.y_range(self.samples())
            fy = min(1.0, max(0.0, (rect.bottom() - at.y()) / rect.height()))
            middle, height = y0 + fy * (y1 - y0), (y1 - y0) * factor
            self.manual_y = (middle - fy * height, middle - fy * height + height)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            curves = self.samples()
            self._press = event.position()
            self._press_view = (self.x0, self.x1, self.y_range(curves))
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, _event):
        self._press = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mouseMoveEvent(self, event):
        self._hover = event.position()
        if self._press is not None:
            rect = self.plot_rect()
            (x0, x1, (y0, y1)) = self._press_view
            dx = (event.position().x() - self._press.x()) / rect.width() * (x1 - x0)
            dy = (event.position().y() - self._press.y()) / rect.height() * (y1 - y0)
            self.x0, self.x1 = x0 - dx, x1 - dx
            self._fit = False
            if abs(event.position().y() - self._press.y()) > 3 or self.manual_y:
                self.manual_y = (y0 + dy, y1 + dy)
        self.update()

    def enterEvent(self, _event):
        self.setCursor(Qt.CursorShape.CrossCursor)

    # ---- drawing

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._fit:
            self._fit_equal()
        rect = self.plot_rect()
        curves = self.samples()
        y0, y1 = self.y_range(curves)
        text_color = _palette(QPalette.ColorRole.Text)
        muted = _palette(QPalette.ColorRole.PlaceholderText)
        grid = QColor(text_color)
        grid.setAlpha(28)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
        painter.setFont(small)
        metrics = QFontMetrics(small)

        def px(x: float) -> float:
            return rect.left() + (x - self.x0) / (self.x1 - self.x0) * rect.width()

        def py(y: float) -> float:
            return rect.bottom() - (y - y0) / (y1 - y0) * rect.height()

        # Grid and axis labels
        for value in nice_ticks(y0, y1, 6):
            y = py(value)
            painter.setPen(QPen(muted if value == 0 else grid, 1))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            label = format_number(value)
            painter.setPen(muted)
            painter.drawText(QPointF(rect.left() - 6 - metrics.horizontalAdvance(label), y + metrics.ascent() / 2 - 1), label)
        for value in nice_ticks(self.x0, self.x1, max(2, int(rect.width() / 70))):
            x = px(value)
            painter.setPen(QPen(muted if value == 0 else grid, 1))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            label = format_number(value)
            painter.setPen(muted)
            painter.drawText(QPointF(x - metrics.horizontalAdvance(label) / 2, rect.bottom() + metrics.ascent() + 4), label)

        painter.save()
        painter.setClipRect(rect)

        # Integral area under the first function
        if self.spec.integral and curves:
            a, b = self.spec.integral
            path = QPainterPath()
            started = False
            for x, y in curves[0]:
                if a <= x <= b and y is not None:
                    if not started:
                        path.moveTo(px(x), py(0))
                        started = True
                    path.lineTo(px(x), py(y))
            if started:
                path.lineTo(path.currentPosition().x(), py(0))
                path.closeSubpath()
                fill = QColor(SERIES_COLORS[0])
                fill.setAlpha(60)
                painter.fillPath(path, fill)

        # Lines; a missing value (outside the domain) breaks the line
        for (name, _function, color, dashed), curve in zip(self.series, curves):
            pen = QPen(color, 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            if dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            path = QPainterPath()
            drawing = False
            limit = rect.height() * 4
            for x, y in curve:
                if y is None:
                    drawing = False
                    continue
                point = QPointF(px(x), max(rect.top() - limit, min(rect.bottom() + limit, py(y))))
                if drawing:
                    path.lineTo(point)
                else:
                    path.moveTo(point)
                    drawing = True
            painter.drawPath(path)

        # Parametric curves and circles, sampled once
        for curve in self.spec.curves:
            pen = QPen(self.curve_color(curve), 2)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            drawing = False
            for point in curve.points:
                if point is None:
                    drawing = False
                    continue
                target = QPointF(px(point[0]), py(point[1]))
                if drawing:
                    path.lineTo(target)
                else:
                    path.moveTo(target)
                    drawing = True
            painter.drawPath(path)

        # Points
        if self.spec.points:
            painter.setPen(QPen(_palette(QPalette.ColorRole.Base), 1))
            painter.setBrush(QColor(SERIES_COLORS[len(self.series) % len(SERIES_COLORS)]))
            for x, y in self.spec.points:
                painter.drawEllipse(QPointF(px(x), py(y)), 4, 4)
        painter.restore()

        # Hover: vertical line, markers and the exact values
        if self._hover is not None and rect.contains(self._hover) and self._press is None:
            x_value = self.x0 + (self._hover.x() - rect.left()) / rect.width() * (self.x1 - self.x0)
            painter.setPen(QPen(muted, 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(self._hover.x(), rect.top()), QPointF(self._hover.x(), rect.bottom()))
            lines: List[Tuple[str, Optional[QColor]]] = [(f"x = {format_number(x_value)}", None)]
            for name, function, color, _dashed in self.series:
                value = function(x_value)
                lines.append((f"{name.split(' = ')[0] if ' = ' in name else name}: {format_number(value) if value is not None else '—'}", color))
                if value is not None and y0 <= value <= y1:
                    painter.setPen(QPen(_palette(QPalette.ColorRole.Base), 1.5))
                    painter.setBrush(color)
                    painter.drawEllipse(QPointF(self._hover.x(), py(value)), 4, 4)
            best = None
            for curve in self.spec.curves:
                for point, param in zip(curve.points, curve.params):
                    if point:
                        distance = math.hypot(px(point[0]) - self._hover.x(), py(point[1]) - self._hover.y())
                        if distance < 10 and (best is None or distance < best[0]):
                            best = (distance, point, param, curve)
            if best:
                _distance, point, param, curve = best
                lines.append((f"t = {format_number(param)}: ({format_number(point[0])}, {format_number(point[1])})", self.curve_color(curve)))
                painter.setPen(QPen(_palette(QPalette.ColorRole.Base), 1.5))
                painter.setBrush(self.curve_color(curve))
                painter.drawEllipse(QPointF(px(point[0]), py(point[1])), 4, 4)
            if self.spec.points:
                nearest = min(self.spec.points, key=lambda p: abs(px(p[0]) - self._hover.x()))
                if abs(px(nearest[0]) - self._hover.x()) < 12:
                    lines.append((f"({format_number(nearest[0])}, {format_number(nearest[1])})", None))
            self._tooltip(painter, lines, self._hover)
        self._frame(painter)


class Plot3DCanvas(_Canvas):
    """
    A 3D scene: surfaces z = f(x, y) (colored by height), shapes and parametric surfaces (one color per object, shaded),
    curves in space and points. Drag to turn it, wheel to zoom, hover for the coordinates under the mouse.
    """

    def __init__(self, spec: PlotSpec, parent=None):
        super().__init__(spec, parent)
        self.setFixedHeight(380)
        # Meshes at full resolution, and coarse ones used while the scene turns
        self._fine = [s.make(*s.resolution) for s in spec.surfaces]
        self._coarse = [s.make(max(4, s.resolution[0] // 2), max(3, s.resolution[1] // 2)) for s in spec.surfaces]
        points = [p for grid in self._fine for row in grid for p in row if p]
        points += [p for c in spec.curves for p in c.points if p] + list(spec.points3d)
        self.empty = not points
        if self.empty:
            points = [(0.0, 0.0, 0.0)]
        heights = [p[2] for s, grid in zip(spec.surfaces, self._fine) if s.by_height for row in grid for p in row if p]
        self.z_scale = robust_range(heights) if heights else None
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        zs = [min(self.z_scale[1], max(self.z_scale[0], p[2])) for p in points] if self.z_scale and all(s.by_height for s in spec.surfaces) \
            else [p[2] for p in points]
        self.low = (min(xs), min(ys), min(zs))
        self.high = (max(xs), max(ys), max(zs))
        # Only z = f(x, y) surfaces: each axis fills the box (z is usually on another scale). Shapes, curves and points
        # keep their proportions, so a sphere stays round
        self.equal = not (spec.surfaces and all(s.by_height for s in spec.surfaces) and not spec.curves and not spec.points3d)
        spans = [max(h - lo, 1e-9) for lo, h in zip(self.low, self.high)]
        if self.equal:
            largest = max(spans)
            self.half = [span / largest for span in spans]
        else:
            self.half = [1.0, 1.0, 0.7]
        self._spans = spans
        self._items: List[tuple] = []
        self.reset()

    def reset(self) -> None:
        self.azimuth, self.elevation, self.scale = math.radians(-50), math.radians(25), 1.0

    def zoom(self, at: QPointF, factor: float, event) -> None:
        self.scale = min(5.0, max(0.3, self.scale / factor))
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position()
            self._press_angles = (self.azimuth, self.elevation)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, _event):
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def enterEvent(self, _event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseMoveEvent(self, event):
        self._hover = event.position()
        if self._press is not None:
            azimuth, elevation = self._press_angles
            self.azimuth = azimuth + (event.position().x() - self._press.x()) * 0.01
            self.elevation = max(math.radians(-89), min(math.radians(89), elevation + (event.position().y() - self._press.y()) * 0.01))
        self.update()

    def unit(self, point: Tuple[float, ...]) -> Tuple[float, float, float]:
        """Data coordinates to the box, which spans -half..half on each axis."""
        out = []
        for axis in range(3):
            value = point[axis]
            if axis == 2 and self.z_scale and not self.equal:
                value = min(self.z_scale[1], max(self.z_scale[0], value))
            out.append(((value - self.low[axis]) / self._spans[axis] * 2 - 1) * self.half[axis])
        return out[0], out[1], out[2]

    def project(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        """Box coordinates to screen: turn around z, tilt, orthographic; returns (sx, sy, depth)."""
        ca, sa = math.cos(self.azimuth), math.sin(self.azimuth)
        ce, se = math.cos(self.elevation), math.sin(self.elevation)
        rx = x * ca - y * sa
        ry = x * sa + y * ca
        sy = z * ce - ry * se
        depth = ry * ce + z * se
        size = min(self.width(), self.height()) * 0.29 * self.scale
        return self.width() / 2 + rx * size, self.height() / 2 - sy * size, depth

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self._press is None)
        muted = _palette(QPalette.ColorRole.PlaceholderText)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
        painter.setFont(small)
        metrics = QFontMetrics(small)
        hx, hy, hz = self.half

        # Box: hidden edges dashed, behind everything
        corners = [(sx * hx, sy * hy, sz * hz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        edges = [(a, b) for a in range(8) for b in range(a + 1, 8) if sum(c1 != c2 for c1, c2 in zip(corners[a], corners[b])) == 1]
        projected = [self.project(*c) for c in corners]
        far = min(range(8), key=lambda k: projected[k][2])
        near = max(range(8), key=lambda k: projected[k][2])
        faint = QColor(muted)
        faint.setAlpha(90)
        painter.setPen(QPen(faint, 1, Qt.PenStyle.DashLine))
        for a, b in edges:
            if far in (a, b):
                painter.drawLine(QPointF(*projected[a][:2]), QPointF(*projected[b][:2]))

        # Everything sorted back to front (painter's algorithm): quads, curve segments and points
        items = []
        light_dir = (0.35, -0.45, 0.82)
        meshes = self._coarse if self._press is not None else self._fine
        z_low, z_high = self.z_scale or (0.0, 1.0)
        z_span = (z_high - z_low) or 1.0
        for surface, grid in zip(self.spec.surfaces, meshes):
            base = QColor(SERIES_COLORS[surface.group % len(SERIES_COLORS)])
            for j in range(len(grid) - 1):
                for i in range(len(grid[j]) - 1):
                    quad = (grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i])
                    if any(p is None for p in quad):
                        continue
                    units = [self.unit(p) for p in quad]
                    screen = [self.project(*u) for u in units]
                    depth = sum(s[2] for s in screen) / 4
                    ax, ay, az = (units[2][k] - units[0][k] for k in range(3))
                    bx, by, bz = (units[3][k] - units[1][k] for k in range(3))
                    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
                    norm = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if norm < 1e-12:
                        continue  # degenerate quad (a sphere's pole)
                    shade = abs(nx * light_dir[0] + ny * light_dir[1] + nz * light_dir[2]) / norm * 0.6 + 0.4
                    mean = tuple(sum(p[k] for p in quad) / 4 for k in range(3))
                    color = ramp((mean[2] - z_low) / z_span) if surface.by_height else base
                    color = QColor(round(color.red() * shade), round(color.green() * shade), round(color.blue() * shade))
                    items.append((depth, "quad", screen, color, mean))
        for curve in self.spec.curves:
            color = QColor(SERIES_COLORS[curve.group % len(SERIES_COLORS)])
            screen = [self.project(*self.unit(p)) if p else None for p in curve.points]
            for k in range(len(screen) - 1):
                a, b = screen[k], screen[k + 1]
                if a and b:
                    items.append(((a[2] + b[2]) / 2 + 1e-4, "segment", (a, b), color, (curve.points[k], curve.params[k])))
        dot_color = QColor(SERIES_COLORS[len(self.spec.objects) % len(SERIES_COLORS)])
        for point in self.spec.points3d:
            s = self.project(*self.unit(point))
            items.append((s[2] + 2e-4, "point", s, dot_color, point))
        items.sort(key=lambda item: item[0])

        self._items = []
        edge = QColor(0, 0, 0, 38)
        for _depth, kind, geometry, color, value in items:
            if kind == "quad":
                polygon = QPolygonF([QPointF(s[0], s[1]) for s in geometry])
                painter.setPen(QPen(edge, 0.5) if self._press is None else Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawPolygon(polygon)
                self._items.append(("quad", polygon, value))
            elif kind == "segment":
                pen = QPen(color, 2.5)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                a, b = geometry
                painter.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
                self._items.append(("segment", QPointF(a[0], a[1]), value))
            else:
                painter.setPen(QPen(_palette(QPalette.ColorRole.Base), 1))
                painter.setBrush(color)
                painter.drawEllipse(QPointF(geometry[0], geometry[1]), 4.5, 4.5)
                self._items.append(("point", QPointF(geometry[0], geometry[1]), value))

        # Front edges of the box and axis labels
        painter.setPen(QPen(muted, 1))
        for a, b in edges:
            if far not in (a, b) and near not in (a, b):
                painter.drawLine(QPointF(*projected[a][:2]), QPointF(*projected[b][:2]))
        painter.setPen(muted)
        center = QPointF(self.width() / 2, self.height() / 2)

        def label(point: Tuple[float, float, float], text: str) -> None:
            # Pushed away from the middle of the box, so it never sits on the drawing
            sx, sy, _depth = self.project(*point)
            dx, dy = sx - center.x(), sy - center.y()
            norm = math.hypot(dx, dy) or 1.0
            painter.drawText(QPointF(sx + dx / norm * 14 - metrics.horizontalAdvance(text) / 2, sy + dy / norm * 14 + metrics.ascent() / 2), text)

        (x0, y0, z0), (x1, y1, z1) = self.low, self.high
        if self.z_scale and not self.equal:
            z0, z1 = self.z_scale
        y_edge = max((-hy, hy), key=lambda v: self.project(0, v, -hz)[2])
        x_edge = max((-hx, hx), key=lambda v: self.project(v, 0, -hz)[2])
        label((-0.8 * hx, y_edge, -hz), format_number(x0))
        label((0.8 * hx, y_edge, -hz), format_number(x1))
        label((0, y_edge * 1.25, -hz), "x")
        label((x_edge, -0.8 * hy, -hz), format_number(y0))
        label((x_edge, 0.8 * hy, -hz), format_number(y1))
        label((x_edge * 1.25, 0, -hz), "y")
        corner = min(((cx, cy) for cx in (-hx, hx) for cy in (-hy, hy)), key=lambda c: self.project(c[0], c[1], 0)[0])
        label((corner[0], corner[1], hz), format_number(z1))
        label((corner[0], corner[1], -hz), format_number(z0))
        label((corner[0] * 1.15, corner[1] * 1.15, 0), "z")

        # Height scale, when a surface is colored by height
        if self.z_scale:
            bar = QRectF(self.width() - 18, 16, 8, self.height() - 60)
            for k in range(40):
                painter.fillRect(QRectF(bar.left(), bar.bottom() - (k + 1) * bar.height() / 40, bar.width(), bar.height() / 40 + 1), ramp(k / 39))
            top, bottom = format_number(self.z_scale[1]), format_number(self.z_scale[0])
            painter.drawText(QPointF(bar.left() - 4 - metrics.horizontalAdvance(top), bar.top() + 8), top)
            painter.drawText(QPointF(bar.left() - 4 - metrics.horizontalAdvance(bottom), bar.bottom()), bottom)

        # Hover: the topmost item under the mouse
        if self._hover is not None and self._press is None:
            found = None
            for kind, geometry, value in reversed(self._items):
                if kind == "quad" and geometry.containsPoint(self._hover, Qt.FillRule.OddEvenFill):
                    found = (kind, value)
                    painter.setPen(QPen(_palette(QPalette.ColorRole.HighlightedText), 1.5))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawPolygon(geometry)
                    break
                if kind in ("segment", "point") and math.hypot(geometry.x() - self._hover.x(), geometry.y() - self._hover.y()) < 7:
                    found = (kind, value)
                    break
            if found:
                kind, value = found
                if kind == "segment":
                    (px, py, pz), param = value
                    lines = [(f"t = {format_number(param)}", None)]
                else:
                    px, py, pz = value
                    lines = []
                lines += [(f"x = {format_number(px)}", None), (f"y = {format_number(py)}", None), (f"z = {format_number(pz)}", None)]
                self._tooltip(painter, lines, self._hover)
        self._frame(painter)


class BarCanvas(_Canvas):
    """Bars with labels; hover shows the value."""

    def __init__(self, spec: PlotSpec, parent=None):
        super().__init__(spec, parent)
        self.setFixedHeight(240)

    def mouseMoveEvent(self, event):
        self._hover = event.position()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bars = self.spec.bars
        values = [v for _label, v in bars]
        low, high = min(0.0, min(values)), max(0.0, max(values))
        if high - low < 1e-12:
            high = low + 1
        high += (high - low) * 0.08
        rect = QRectF(48, 8, max(10, self.width() - 58), max(10, self.height() - 32))
        muted = _palette(QPalette.ColorRole.PlaceholderText)
        grid = QColor(_palette(QPalette.ColorRole.Text))
        grid.setAlpha(28)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
        painter.setFont(small)
        metrics = QFontMetrics(small)

        def py(value: float) -> float:
            return rect.bottom() - (value - low) / (high - low) * rect.height()

        for value in nice_ticks(low, high, 5):
            y = py(value)
            painter.setPen(QPen(muted if value == 0 else grid, 1))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            label = format_number(value)
            painter.setPen(muted)
            painter.drawText(QPointF(rect.left() - 6 - metrics.horizontalAdvance(label), y + metrics.ascent() / 2 - 1), label)
        slot = rect.width() / len(bars)
        hovered = -1
        if self._hover is not None and rect.left() <= self._hover.x() <= rect.right():
            hovered = int((self._hover.x() - rect.left()) / slot)
        for index, (label, value) in enumerate(bars):
            color = QColor(SERIES_COLORS[0])
            if index == hovered:
                color = color.lighter(120)
            top, bottom = sorted((py(value), py(0)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(rect.left() + index * slot + slot * 0.15, top, slot * 0.7, max(1.0, bottom - top)), 2, 2)
            text = metrics.elidedText(label, Qt.TextElideMode.ElideRight, int(slot - 4))
            painter.setPen(muted)
            painter.drawText(QPointF(rect.left() + index * slot + (slot - metrics.horizontalAdvance(text)) / 2, rect.bottom() + metrics.ascent() + 4), text)
        if 0 <= hovered < len(bars):
            label, value = bars[hovered]
            self._tooltip(painter, [(f"{label}: {format_number(value)}", QColor(SERIES_COLORS[0]))], self._hover)


class PlotCard(QFrame):
    """A plot block shown as a chart, with a title, legend, reset and save buttons; errors show the code instead."""

    def __init__(self, code: str, parent=None, expanded: bool = False):
        super().__init__(parent)
        self.code = code
        # In the maximized window (PlotWindow) the chart fills all the height
        self.expanded = expanded
        self._window: Optional["PlotWindow"] = None
        self.setObjectName("plotCard")
        mid = _palette(QPalette.ColorRole.Mid).name()
        self.setStyleSheet(f"QFrame#plotCard {{ border: 1px solid {mid}; border-radius: 3px; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        header = QHBoxLayout()
        header.setSpacing(4)
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        header.addWidget(self.title, 1)
        self.reset_btn = create_tool_button("zoom-original", _("Restore the initial view"), size=22, icon_size=14)
        self.save_btn = create_tool_button("document-save-as", _("Save the chart as an image"), size=22, icon_size=14)
        header.addWidget(self.reset_btn)
        header.addWidget(self.save_btn)
        self.max_btn = create_tool_button("view-fullscreen", _("Maximize the chart to interact with it"), size=22, icon_size=14)
        self.max_btn.setVisible(not expanded)
        self.max_btn.clicked.connect(self._maximize)
        header.addWidget(self.max_btn)
        layout.addLayout(header)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.legend)
        self.canvas: Optional[_Canvas] = None
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(f"color: {_palette(QPalette.ColorRole.PlaceholderText).name()}; font-size: 9pt;")
        try:
            spec = parse(code)
        except PlotError as error:
            self.title.setText(_("This chart could not be drawn"))
            self.legend.setText(f"<span>{_('Problem:')} {error}</span>")
            self.reset_btn.hide()
            self.save_btn.hide()
            self.max_btn.hide()
            code_view = QLabel(code)
            code_view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            code_view.setStyleSheet("font-family: Monospace;")
            layout.addWidget(code_view)
            return
        self.spec = spec
        canvas_class = {"3d": Plot3DCanvas, "bars": BarCanvas}.get(spec.kind, Plot2DCanvas)
        self.canvas = canvas_class(spec)
        if expanded:
            self.canvas.setMinimumHeight(240)
            self.canvas.setMaximumHeight(16777215)
            self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.canvas, 1 if expanded else 0)
        layout.addWidget(self.hint)
        self.title.setText(spec.title or self._default_title(spec))
        self.legend.setText(self._legend(spec))
        self.legend.setVisible(bool(self.legend.text()))
        self.hint.setText({
            "3d": _("Drag to turn the scene and point at it to read coordinates. Click it and use the wheel (or Ctrl + wheel) to zoom. "
                   "Double-click restores the view."),
            "bars": _("Point at a bar to see its value."),
        }.get(spec.kind, _("Point at the chart to read the values. Drag to move; click it and use the wheel (or Ctrl + wheel) "
                           "to zoom, with Shift for the vertical axis. Double-click restores the view.")))
        self.reset_btn.setVisible(spec.kind != "bars")
        self.reset_btn.clicked.connect(lambda: (self.canvas.reset(), self.canvas.update()))
        self.save_btn.clicked.connect(self._save)

    @staticmethod
    def object_name(name: str) -> str:
        """Shape names as the user reads them; other objects (parametric curves) keep their formula."""
        names = {"sphere": _("Sphere"), "cube": _("Cube"), "box": _("Box"), "cylinder": _("Cylinder"), "cone": _("Cone"),
                 "torus": _("Torus"), "helix": _("Helix"), "circle": _("Circle"), "ellipse": _("Ellipse"),
                 "parametric surface": _("Parametric surface"), "pyramid": _("Pyramid"), "prism": _("Prism"),
                 "tetrahedron": _("Tetrahedron"), "octahedron": _("Octahedron"), "icosahedron": _("Icosahedron"),
                 "dodecahedron": _("Dodecahedron"), "polyhedron": _("Polyhedron"), "mesh": _("Mesh"), "polygon": _("Polygon"),
                 "line": _("Line")}
        return names.get(name, name)

    @staticmethod
    def _default_title(spec: PlotSpec) -> str:
        if spec.kind == "bars":
            return _("Chart")
        parts = []
        if spec.functions:
            name = "z" if spec.kind == "3d" else "y"
            parts += [f"{name} = {pretty(f.source)}" for f in spec.functions[:3]]
        parts += [PlotCard.object_name(o) for o in spec.objects[:4]]
        return " · ".join(parts) if parts else _("Points")

    def _legend(self, spec: PlotSpec) -> str:
        items = []
        if isinstance(self.canvas, Plot2DCanvas):
            for name, _function, color, dashed in self.canvas.series:
                mark = "╌╌" if dashed else "━━"
                items.append(f'<span style="color:{color.name()};">{mark}</span>&nbsp;{name}')
            for curve in spec.curves:
                items.append(f'<span style="color:{self.canvas.curve_color(curve).name()};">━━</span>&nbsp;{self.object_name(curve.label)}')
            if spec.integral and spec.functions:
                area = self.canvas.area
                a, b = spec.integral
                value = format_number(area) if area is not None else _("does not exist (gap or asymptote)")
                items.append(f'<span style="color:{SERIES_COLORS[0]};">▇</span>&nbsp;'
                             + _("integral from {a} to {b}: {value}").format(a=format_number(a), b=format_number(b), value=value))
            return "&nbsp;&nbsp;&nbsp;".join(items) if len(items) > 1 or spec.integral else ""
        if isinstance(self.canvas, Plot3DCanvas) and len(spec.objects) + len(spec.functions) > 1:
            for index, name in enumerate(spec.objects):
                items.append(f'<span style="color:{SERIES_COLORS[index % len(SERIES_COLORS)]};">▇</span>&nbsp;{self.object_name(name)}')
            for function in spec.functions:
                items.append(f'<span style="color:{SERIES_COLORS[len(spec.objects) % len(SERIES_COLORS)]};">▇</span>&nbsp;'
                             f'z = {pretty(function.source)} ' + _("(colored by height)"))
        return "&nbsp;&nbsp;&nbsp;".join(items)

    def _maximize(self) -> None:
        if self._window is not None and self._window.isVisible():
            self._window.raise_()
            self._window.activateWindow()
            return
        self._window = PlotWindow(self.code, self.title.text(), self.window())
        self._window.showMaximized()

    def _save(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(self, _("Save the chart as an image"), "chart.png", "PNG (*.png)")
        if path:
            if not path.lower().endswith(".png"):
                path += ".png"
            self.canvas.grab().save(path, "PNG")


class PlotWindow(QDialog):
    """The same chart in its own maximized window, to turn, zoom and read values with room. Esc closes it."""

    def __init__(self, code: str, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or _("Chart"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        screen = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        self.resize(int(screen.width() * 0.8), int(screen.height() * 0.8))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        self.card = PlotCard(code, self, expanded=True)
        layout.addWidget(self.card)
        if self.card.canvas is not None:
            # Focused from the start, so the wheel zooms without a click first
            self.card.canvas.setFocus()
