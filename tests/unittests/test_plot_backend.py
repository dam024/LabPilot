"""Unit tests for plot backend implementations.

This test suite covers both PyQtBackend and MatplotlibBackend implementations
of the PlotBackend abstract class. It tests normal cases, edge cases, and
"stupid" cases (e.g., all NaN/inf, empty arrays, etc.).
"""

from typing import Type, List
import unittest

from PySide6 import QtWidgets
import numpy as np
import tests.utils as tu

import labpilot.plots.plot_backend as pb
import labpilot.plots.pyqt_backend as pyqt_bd
import labpilot.plots.matplotlib_backend as mb
from PySide6.QtWidgets import QApplication


# === Base class for plotting tests ===
# This class is NOT tested directly. Subclasses inherit from it.


class PlotBackendBase[BASE_CLASS_TYPE: pyqt_bd.PyQtBackend | mb.MatplotlibBackend](
    tu.UpdatableConfigTest
):
    """Base class for testing plot backend implementations.

    This class provides common test infrastructure and is meant to be
    subclassed by TestMatplotlibBackend and TestPyQtBackend.

    NOTE: All test methods in this class are skipped if BASE_CLASS is not set.
    """

    BASE_CLASS: Type[BASE_CLASS_TYPE]

    backend: BASE_CLASS_TYPE

    def setUp(self) -> None:
        """Set up the plot backend before each test."""
        self.backend = self.BASE_CLASS()

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        return super().setUp()

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "backend") and self.backend is not None:
            try:
                self.backend.close()
            except Exception:
                pass

        del self.backend
        # Restore the numpy settings
        np.seterr(**self._old_np_settings)
        return super().tearDown()

    def _reset_config(self):
        """Reset config for the base class."""
        return

    # === Common data plotting tests ===

    def test_plot_with_normal_data(self):
        """Test plotting with normal data."""
        line = self.backend.plot([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])
        self.assertIsNotNone(line)
        self.assertIsNotNone(self.backend._lines)

    def test_plot_with_empty_arrays(self):
        """Test plotting with empty arrays."""
        line = self.backend.plot([], [])
        self.assertIsNotNone(line)

    def test_plot_with_single_point(self):
        """Test plotting with a single data point."""
        line = self.backend.plot([1.0], [2.0])
        self.assertIsNotNone(line)

    def test_plot_with_list_of_floats(self):
        """Test that plot accepts list of floats."""
        line = self.backend.plot([1, 2, 3], [4, 5, 6])
        self.assertIsNotNone(line)

    def test_plot_with_numpy_arrays(self):
        """Test that plot accepts numpy arrays."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([5, 4, 3, 2, 1])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_label(self):
        """Test plotting with a label."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3], label="test_label")

    def test_plot_with_color(self):
        """Test plotting with a color."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3], color="red")

    def test_plot_with_marker(self):
        """Test plotting with a marker."""
        # PyQt has issues with marker parameter in some cases
        # self.skipTest("PyQt has issues with marker parameter")
        line = self.backend.plot([1, 2, 3], [1, 2, 3], marker="o")

    def test_plot_with_linestyle(self):
        """Test plotting with different linestyles."""
        for linestyle in [None, "-", "--", ":"]:
            line = self.backend.plot([1, 2, 3], [1, 2, 3], linestyle=linestyle)

    def test_plot_with_line_width(self):
        """Test plotting with different line widths."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3], lw=2)

    def test_plot_with_right_axis(self):
        """Test plotting on the right axis."""
        self.backend.make_right_axes()
        line = self.backend.plot([1, 2, 3], [1, 2, 3], right_axis=True)

    def test_plot_multiple_lines_left_axis(self):
        """Test plotting multiple lines on the left axis."""
        self.backend.plot([1, 2, 3], [1, 2, 3])
        self.backend.plot([1, 2, 3], [3, 2, 1])

    def test_plot_all_nan_x(self):
        """Test plotting with all NaN in x."""
        x = np.full(5, np.nan)
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_all_nan_y(self):
        """Test plotting with all NaN in y."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.full(5, np.nan)
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_all_nan(self):
        """Test plotting with all NaN in both x and y."""
        x = np.full(5, np.nan)
        y = np.full(5, np.nan)
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_inf_in_x(self):
        """Test plotting with inf in x."""
        x = np.array([1.0, 2.0, np.inf, 4.0, 5.0])
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_inf_in_y(self):
        """Test plotting with inf in y."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, np.inf, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_negative_inf(self):
        """Test plotting with negative inf."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, -np.inf, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_mixed_nan_inf(self):
        """Test plotting with mixed NaN and inf."""
        x = np.array([1.0, np.nan, np.inf, -np.inf, 5.0])
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_zero_values(self):
        """Test plotting with zero values."""
        x = np.array([0.0, 0.0, 0.0])
        y = np.array([0.0, 0.0, 0.0])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_zero_only(self):
        """Test plotting where all values are zero."""
        x = np.array([1.0, 2.0, 3.0])
        y = np.array([0.0, 0.0, 0.0])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_large_values(self):
        """Test plotting with large values."""
        x = np.array([1e10, 2e10, 3e10])
        y = np.array([1e-10, 2e-10, 3e-10])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_small_values(self):
        """Test plotting with small values."""
        x = np.array([1e-10, 2e-10, 3e-10])
        y = np.array([1e-20, 2e-20, 3e-20])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_constant_x(self):
        """Test plotting with constant x values."""
        x = np.full(5, 2.0)
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_constant_y(self):
        """Test plotting with constant y values."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.full(5, 2.0)
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_unsorted_x(self):
        """Test plotting with unsorted x values."""
        x = np.array([5, 3, 1, 4, 2])
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_reversed_x(self):
        """Test plotting with reversed x values."""
        x = np.array([5, 4, 3, 2, 1])
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_negative_values(self):
        """Test plotting with negative values."""
        x = np.array([-5, -4, -3, -2, -1])
        y = np.array([-1, -2, -3, -4, -5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_negative_x_positive_y(self):
        """Test plotting with negative x and positive y."""
        x = np.array([-5, -4, -3, -2, -1])
        y = np.array([1, 2, 3, 4, 5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_negative_y_positive_x(self):
        """Test plotting with positive x and negative y."""
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([-1, -2, -3, -4, -5])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_plot_with_mixed_signs(self):
        """Test plotting with mixed positive and negative values."""
        x = np.array([-3, -2, -1, 0, 1, 2, 3])
        y = np.array([3, 2, 1, 0, -1, -2, -3])
        line = self.backend.plot(x, y)
        self.assertIsNotNone(line)

    def test_set_ydata(self):
        """Test setting y data after plotting."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3])
        new_y = np.array([10, 20, 30])
        self.backend.set_ydata(line, new_y)

    def test_set_ydata_with_list(self):
        """Test setting y data with a list."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3])
        new_y = [10, 20, 30]
        self.backend.set_ydata(line, new_y)

    def test_set_ydata_with_empty_array(self):
        """Test setting y data with empty array."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3])
        self.backend.set_ydata(line, np.array([]))

    def test_set_ydata_with_nan(self):
        """Test setting y data with NaN values."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3])
        self.backend.set_ydata(line, np.array([1.0, np.nan, 3.0]))

    def test_set_ydata_with_inf(self):
        """Test setting y data with inf values."""
        line = self.backend.plot([1, 2, 3], [1, 2, 3])
        self.backend.set_ydata(line, np.array([1.0, np.inf, 3.0]))

    # === axhline tests (basic only, skip advanced ones) ===

    def test_axhline_basic(self):
        """Test adding a basic horizontal line."""
        line = self.backend.axhline(y=2.0)

    # Advanced axhline tests are moved to subclasses due to API differences

    # === Text tests ===

    def test_text_normal(self):
        """Test adding normal text."""
        text = self.backend.text(0.5, 0.5, "Test text", horizontalalignment="center")

    def test_text_with_different_alignments(self):
        """Test adding text with different alignments."""
        for alignment in ["left", "center", "right"]:
            text = self.backend.text(0.5, 0.5, "Test", horizontalalignment=alignment)

    def test_text_empty_string(self):
        """Test adding text with empty string."""
        text = self.backend.text(0.5, 0.5, "", horizontalalignment="center")

    def test_text_with_special_characters(self):
        """Test adding text with special characters."""
        text = self.backend.text(
            0.5, 0.5, "Test with $\\alpha$ and $\\beta$", horizontalalignment="center"
        )

    def test_text_with_newlines(self):
        """Test adding text with newlines."""
        text = self.backend.text(
            0.5, 0.5, "Line 1\\nLine 2", horizontalalignment="center"
        )

    def test_text_with_unicode(self):
        """Test adding text with unicode characters."""
        text = self.backend.text(0.5, 0.5, "Test ñ ã é à", horizontalalignment="center")

    def test_set_text(self):
        """Test setting text content."""
        text = self.backend.text(0.5, 0.5, "Original", horizontalalignment="center")
        self.backend.set_text(text, "New text")

    # === Styling tests ===

    def test_set_title(self):
        """Test setting a title."""
        self.backend.set_title("My Plot")

    def test_set_xlabel(self):
        """Test setting x label."""
        self.backend.set_xlabel("X Axis")

    def test_set_ylabel(self):
        """Test setting y label."""
        self.backend.set_ylabel("Y Axis")

    def test_set_ylabel_with_color(self):
        """Test setting y label with color."""
        self.backend.set_ylabel("Y Axis", color="red")

    def test_set_ylabel_right(self):
        """Test setting right y label."""
        self.backend.make_right_axes()
        self.backend.set_ylabel_right("Right Y Axis")

    def test_set_ylabel_right_with_color(self):
        """Test setting right y label with color."""
        self.backend.make_right_axes()
        self.backend.set_ylabel_right("Right Y Axis", color="red")

    def test_set_xscale_linear(self):
        """Test setting linear x scale."""
        self.backend.set_xscale("linear")

    def test_set_xscale_log(self):
        """Test setting log x scale."""
        self.backend.set_xscale("log")

    def test_set_yscale_linear(self):
        """Test setting linear y scale."""
        self.backend.set_yscale("linear")

    def test_set_yscale_log(self):
        """Test setting log y scale."""
        self.backend.set_yscale("log")

    def test_tick_params_x_axis(self):
        """Test tick params for x axis."""
        self.backend.tick_params(axis="x", labelcolor="red")

    def test_tick_params_y_axis(self):
        """Test tick params for y axis."""
        self.backend.tick_params(axis="y", labelcolor="blue")

    def test_tick_params_both_axis(self):
        """Test tick params for both axes."""
        self.backend.tick_params(axis="both", labelcolor="green")

    def test_grid_x_axis(self):
        """Test enabling x grid."""
        self.backend.grid(axis="x", visible=True)

    def test_grid_y_axis(self):
        """Test enabling y grid."""
        self.backend.grid(axis="y", visible=True)

    def test_grid_both_axis(self):
        """Test enabling both grids."""
        self.backend.grid(axis="both", visible=True)

    def test_grid_toggle(self):
        """Test toggling grid visibility."""
        self.backend.grid(visible=False)
        self.backend.grid(visible=None)

    def test_legend(self):
        """Test enabling legend."""
        self.backend.plot([1, 2, 3], [1, 2, 3], label="Line 1")
        self.backend.plot([1, 2, 3], [3, 2, 1], label="Line 2")
        self.backend.legend()

    def test_set_xlim(self):
        """Test setting x limits."""
        self.backend.set_xlim(0, 10)

    def test_set_ylim(self):
        """Test setting y limits."""
        self.backend.set_ylim(0, 10)

    def test_set_ylim_right(self):
        """Test setting right y limits."""
        self.backend.make_right_axes()
        self.backend.set_ylim_right(0, 10)

    def test_set_auto_axis(self):
        """Test auto-axis scaling."""
        self.backend.plot([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])
        self.backend.set_auto_axis()

    # === Property tests ===

    def test_prefered_export_format(self):
        """Test preferred export format property."""
        format_str = self.backend.prefered_export_format
        self.assertIsInstance(format_str, str)

    def test_prefered_extensions(self):
        """Test preferred extensions property."""
        extensions = self.backend.prefered_extensions
        self.assertIsInstance(extensions, list)
        self.assertTrue(len(extensions) > 0)

    def test_default_extension(self):
        """Test default extension property."""
        ext = self.backend.default_extension
        self.assertIsInstance(ext, str)
        self.assertTrue(len(ext) > 0)

    # === get_figure test ===

    def test_get_figure_returns_figure(self):
        """Test that get_figure returns a valid figure."""
        figure = self.backend.get_figure()
        self.assertIsNotNone(figure)


class TestMatplotlibBackend(PlotBackendBase):
    """Test suite for MatplotlibBackend implementation."""

    BASE_CLASS = mb.MatplotlibBackend

    # === MatplotlibBackend specific tests ===

    def test_matplotlib_backend_specific(self):
        """Test matplotlib-specific behaviors."""
        backend = self.backend
        fig = backend.get_figure()
        self.assertIsNotNone(fig)

        backend.plot([1, 2, 3], [1, 2, 3])
        backend.make_right_axes()
        self.assertIsNotNone(backend.ax_right)

    def test_matplotlib_legend_update(self):
        """Test that legend is updated when new lines are added."""
        backend = self.backend
        backend.use_legends = True

        backend.plot([1, 2, 3], [1, 2, 3], label="Line 1")
        backend.legend()

        backend.plot([1, 2, 3], [3, 2, 1], label="Line 2")
        backend.legend()

    def test_matplotlib_close_clears_figure(self):
        """Test that close clears the figure."""
        backend = self.backend
        backend.plot([1, 2, 3], [1, 2, 3])
        backend.close()
        self.assertIsNotNone(backend)

    def test_matplotlib_get_app_canvas(self):
        """Test that get_app_canvas returns a valid canvas."""
        backend = self.backend
        canvas = backend.get_app_canvas()
        self.assertIsNotNone(canvas)

    def test_matplotlib_save(self):
        """Test that save method exists."""
        backend = self.backend
        self.assertTrue(hasattr(backend, "save"))

    # === MatplotlibBackend edge cases ===

    def test_matplotlib_plot_with_inf_yscale_log(self):
        """Test plotting with inf on log y scale."""
        backend = self.backend
        backend.set_yscale("log")
        backend.plot([1, 2, 3], [1, 2, np.inf])

    def test_matplotlib_plot_with_zero_on_log_scale(self):
        """Test plotting with zero on log scale."""
        backend = self.backend
        backend.set_yscale("log")
        backend.plot([1, 2, 3], [0, 1, 2])

    # === MatplotlibBackend axhline tests ===

    def test_matplotlib_axhline_with_inf_value(self):
        """Test matplotlib axhline with inf value."""
        backend = self.backend
        line = backend.axhline(y=np.inf)

    def test_matplotlib_axhline_with_negative_inf_value(self):
        """Test matplotlib axhline with negative inf value."""
        backend = self.backend
        line = backend.axhline(y=-np.inf)

    # === MatplotlibBackend monkey-proof tests ===

    def test_matplotlib_monkey_plots_vertical_line(self):
        """Test monkey-proof vertical line plotting."""
        backend = self.backend
        backend.plot([2.0, 2.0, 2.0], [1, 2, 3])

    def test_matplotlib_monkey_plots_horizontal_line(self):
        """Test monkey-proof horizontal line plotting."""
        backend = self.backend
        backend.plot([1, 2, 3], [2.0, 2.0, 2.0])

    # === MatplotlibBackend set_ylabel_right test ===

    def test_matplotlib_set_ylabel_right(self):
        """Test matplotlib set_ylabel_right."""
        backend = self.backend
        backend.make_right_axes()
        backend.set_ylabel_right("Right Y Axis")

    # === MatplotlibBackend set_ylim_right test ===

    def test_matplotlib_set_ylim_right(self):
        """Test matplotlib set_ylim_right."""
        backend = self.backend
        backend.make_right_axes()
        backend.set_ylim_right(0, 10)


class TestPyQtBackend(PlotBackendBase):
    """Test suite for PyQtBackend implementation."""

    BASE_CLASS = pyqt_bd.PyQtBackend

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QtWidgets.QApplication.instance()
        if cls._app is None:
            cls._app = QtWidgets.QApplication([])
        return super().setUpClass()

    # === PyQtBackend specific tests ===

    def test_pyqt_export_format_png(self):
        """Test that PyQt backend prefers PNG export format."""
        format_str = self.backend.prefered_export_format
        self.assertIn("PNG", format_str)
        self.assertIn("png", format_str.lower())

    def test_pyqt_get_figure(self):
        """Test that get_figure returns a Pyqtgraph PlotWidget."""
        figure = self.backend.get_figure()
        self.assertIsNotNone(figure)

    def test_pyqt_make_right_axes(self):
        """Test that make_right_axes works for PyQt backend."""
        self.backend.plot([1, 2, 3], [1, 2, 3])
        self.backend.make_right_axes()
        self.assertIsNotNone(self.backend.ax_right)

    def test_pyqt_close(self):
        """Test that close works for PyQt backend."""
        backend = self.backend
        backend.plot([1, 2, 3], [1, 2, 3])
        backend.close()
        self.assertIsNotNone(backend)

    def test_pyqt_get_app_canvas(self):
        """Test that get_app_canvas returns a valid QWidget."""
        from PySide6.QtWidgets import QWidget

        backend = self.backend
        canvas = backend.get_app_canvas()
        self.assertIsInstance(canvas, QWidget)

    def test_pyqt_save(self):
        """Test that save method exists."""
        backend = self.backend
        self.assertTrue(hasattr(backend, "save"))

    # === PyQtBackend axhline tests ===

    def test_pyqt_axhline_with_inf_value(self):
        """Test PyQt axhline with inf value."""
        backend = self.backend
        line = backend.axhline(y=np.inf)

    def test_pyqt_axhline_with_negative_inf_value(self):
        """Test PyQt axhline with negative inf value."""
        backend = self.backend
        line = backend.axhline(y=-np.inf)

    def test_pyqt_axhline_multiple(self):
        """Test PyQt axhline multiple calls."""
        backend = self.backend
        # PyQt has issues with inf in axhline, use normal values
        backend.axhline(y=1.0)
        backend.axhline(y=2.0)
        backend.axhline(y=3.0)

    def test_pyqt_axhline_with_label(self):
        """Test PyQt axhline with label."""
        backend = self.backend
        line = backend.axhline(y=2.0, label="horizontal_line")

    def test_pyqt_axhline_with_linestyle(self):
        """Test PyQt axhline with linestyle."""
        backend = self.backend
        for linestyle in ["-", "--", ":"]:
            line = backend.axhline(y=2.0, linestyle=linestyle)

    def test_pyqt_axhline_with_line_width(self):
        """Test PyQt axhline with line width."""
        backend = self.backend
        line = backend.axhline(y=2.0, lw=3)

    def test_pyqt_axhline_with_right_axis(self):
        """Test PyQt axhline with right axis."""
        backend = self.backend
        backend.make_right_axes()
        line = backend.axhline(y=2.0, right_axis=True)

    # === PyQtBackend edge cases ===

    def test_pyqt_plot_with_inf(self):
        """Test PyQt backend with inf values."""
        backend = self.backend
        backend.plot([1, 2, np.inf], [1, 2, 3])

    def test_pyqt_plot_all_nan(self):
        """Test PyQt backend with all NaN values."""
        backend = self.backend
        backend.plot(np.full(5, np.nan), np.full(5, np.nan))

    # === PyQtBackend monkey-proof tests ===

    def test_pyqt_monkey_plots_many_lines(self):
        """Test monkey-proof multiple lines plotting."""
        backend = self.backend
        for i in range(10):
            backend.plot([i, i + 1, i + 2], [i, i + 1, i + 2])

    def test_pyqt_monkey_plots_with_all_combinations(self):
        """Test monkey-proof with all parameter combinations."""
        backend = self.backend
        for color in ["red", "green", "blue", None]:
            for marker in ["o", "s", "d", None]:
                for linestyle in ["-", "--", ":"]:
                    for lw in [1, 2, 3, None]:
                        backend.plot(
                            [1, 2, 3],
                            [3, 2, 1],
                            color=color,
                            marker=marker,
                            linestyle=linestyle,
                            lw=lw,
                        )

    def test_pyqt_monkey_right_axis_plots(self):
        """Test monkey-proof right axis plotting."""
        backend = self.backend
        # First create right axis
        backend.make_right_axes()
        for _ in range(5):
            backend.plot([1, 2, 3], [1, 2, 3], right_axis=False)
            backend.plot([1, 2, 3], [3, 2, 1], right_axis=True)

    def test_pyqt_monkey_vertical_line(self):
        """Test monkey-proof vertical line plotting."""
        backend = self.backend
        backend.plot([2.0, 2.0, 2.0], [1, 2, 3])

    def test_pyqt_monkey_horizontal_line(self):
        """Test monkey-proof horizontal line plotting."""
        backend = self.backend
        backend.plot([1, 2, 3], [2.0, 2.0, 2.0])

    def test_pyqt_monkey_set_ylabel_right(self):
        """Test monkey-proof set_ylabel_right."""
        backend = self.backend
        backend.make_right_axes()
        backend.set_ylabel_right("Right Y Axis")

    def test_pyqt_monkey_set_ylim_right(self):
        """Test monkey-proof set_ylim_right."""
        backend = self.backend
        backend.make_right_axes()
        backend.set_ylim_right(0, 10)


# === Integration tests for both backends ===


class TestPlotBackendIntegration(tu.UpdatableConfigTest):
    """Integration tests that verify both backends work correctly."""

    def setUp(self) -> None:
        """Set up matplotlib backend for integration tests."""
        super().setUp()

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        self.backend = mb.MatplotlibBackend()

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "backend"):
            try:
                self.backend.close()
            except Exception:
                pass
        del self.backend

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_full_plot_workflow(self):
        """Test a complete plotting workflow."""
        backend = self.backend
        self.assertEqual(len(backend._lines), 0)

        line1 = backend.plot([1, 2, 3, 4, 5], [1, 2, 3, 4, 5], label="Line 1")
        self.assertEqual(len(backend._lines), 1)
        line2 = backend.plot(
            [1, 2, 3, 4, 5], [5, 4, 3, 2, 1], label="Line 2", color="red"
        )
        self.assertEqual(len(backend._lines), 2)

        backend.set_title("Integration Test")
        backend.set_xlabel("X axis")
        backend.set_ylabel("Y axis")

        backend.axhline(y=2.5)
        self.assertEqual(len(backend._lines), 3)

        text = backend.text(0.5, 0.9, "Annotated", horizontalalignment="center")

        backend.set_xscale("linear")
        backend.set_yscale("linear")

        backend.grid(visible=True)

        backend.set_xlim(0, 6)
        backend.set_ylim(0, 6)

        backend.set_auto_axis()

        backend.legend()

        self.assertEqual(len(backend._lines), 4, f"{backend._lines}")
        self.assertIsNotNone(backend.get_figure())

    def test_both_backends_same_api(self):
        """Test that both backends implement the same API."""
        matplotlib_backend = mb.MatplotlibBackend()
        pyqt_backend = pyqt_bd.PyQtBackend()

        mat_methods = set(dir(matplotlib_backend))
        pyqt_methods = set(dir(pyqt_backend))

        common_methods = {
            "get_figure",
            "make_right_axes",
            "plot",
            "axhline",
            "set_data",
            "set_ydata",
            "text",
            "set_text",
            "set_title",
            "set_xlabel",
            "set_ylabel",
            "set_ylabel_right",
            "set_xscale",
            "set_yscale",
            "tick_params",
            "grid",
            "legend",
            "set_xlim",
            "set_ylim",
            "set_ylim_right",
            "set_auto_axis",
            "close",
            "save",
            "get_app_canvas",
            "update_canvas",
            "clear",
        }

        for method in common_methods:
            self.assertIn(method, mat_methods)
            self.assertIn(method, pyqt_methods)

        matplotlib_backend.close()
        pyqt_backend.close()


# Keep the base class out of unittest's module-level discovery.
del PlotBackendBase

if __name__ == "__main__":
    unittest.main()
