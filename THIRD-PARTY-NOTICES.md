# Third-party notices

KLLM is proprietary software (see [LICENSE](LICENSE)). It uses, at run time, the third-party components
below, which are **not** included in this repository: they are installed from your Linux distribution
or from PyPI, and remain under their own licenses. The KLLM license does not change the rights those
licenses grant for those components.

| Component | License | Source and license text |
| --- | --- | --- |
| Python 3 | PSF-2.0 | <https://docs.python.org/3/license.html> |
| PySide6 and shiboken6 (Qt for Python) | LGPL-3.0-only | <https://doc.qt.io/qtforpython-6/licenses.html> |
| Qt 6 (through PySide6) | LGPL-3.0-only | <https://www.qt.io/licensing/open-source-lgpl-obligations> |
| requests | Apache-2.0 | <https://github.com/psf/requests> |
| Pygments | BSD-2-Clause | <https://github.com/pygments/pygments> |
| matplotlib (optional, draws formulas) | Matplotlib License (PSF-based, BSD-compatible) | <https://matplotlib.org/stable/project/license.html> |

Charts are drawn with Qt Widgets (QPainter), part of the LGPL Qt above. Qt Charts, Qt Graphs and Qt Quick 3D are
not used: their open-source editions are GPL only.

**Your rights under the LGPL.** The components above under the GNU Lesser General Public License
are used as shared libraries, unmodified. You may replace them with other compatible versions,
including versions you have modified, and the KLLM license does not forbid the reverse engineering
needed to debug such modifications. The full license texts come with each component in your
distribution (usually under `/usr/share/licenses/`) and are also available at
<https://www.gnu.org/licenses/lgpl-3.0.html>.
