"""Unit tests for the GraphSet implementations.

This test suite covers the GraphSet subclasses from src/labpilot/plots/
(SimplePlot, MaximizationPlot, GeneralPlot and ProcessedGeneralPlot). It tests
normal cases, edge cases, and "stupid" cases (e.g., all NaN/inf, empty arrays,
etc.), as well as the behavior of `set_data` on plots that were never
initialized (hidden plots of a `DataAnalysis`).
"""

from typing import Type
import unittest

from PySide6 import QtWidgets
import numpy as np
import tests.utils as tu

import labpilot.plots.pyqt_backend as pyqt_bd
import labpilot.plots.matplotlib_backend as mb
from labpilot.plots.plots_implementation import (
    SimplePlot,
    SimpleData,
    MaximizationPlot,
    GeneralPlot,
    GeneralData,
    ProcessedGeneralPlot,
)
from PySide6.QtWidgets import QApplication


# === SimplePlot tests with MatplotlibBackend ===
class TestSimplePlotMatplotlibBackend(tu.UpdatableConfigTest):
    """Test suite for SimplePlot with MatplotlibBackend. The tests are general shit to make sure everything runs without crashing. It doesn't test whether things are correct, it mostly test that everything runs without crashing or throwing warnings"""

    axis_policy: SimplePlot.AxisUpdatePolicy = SimplePlot.AxisUpdatePolicy.STRICT_BOUNDS

    def setUp(self) -> None:
        """Set up matplotlib backend for tests."""
        super().setUp()
        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        # Create a new plot instance with matplotlib backend
        self.plot_backend = mb.MatplotlibBackend()
        self.plot = SimplePlot(
            "Test",
            update_axis=True,
            x_limits_update_policy=self.axis_policy,
            y_limits_update_policy=self.axis_policy,
        )

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "plot"):
            try:
                self.plot.close()
            except Exception:
                pass
        del self.plot
        if hasattr(self, "plot_backend"):
            del self.plot_backend

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_simple_plot_basic(self):
        """Test that SimplePlot can be initialized with matplotlib backend."""
        self.plot.init_plots()
        self.assertIsNotNone(self.plot.figure)
        self.assertIsNotNone(self.plot.line)
        self.assertIsNotNone(self.plot.text_box)

    def test_pre_process_data_2d_array(self):
        """Test pre_process_data with 2D array."""
        data = np.array([[1, 2, 3, 4, 5], [10, 20, 30, 40, 50]])
        processed = SimplePlot.pre_process_data(SimplePlot("Test"), data)
        self.assertEqual(len(processed.x), 5)
        self.assertEqual(len(processed.y), 5)

    def test_update_plot_data_normal_data(self):
        """Test update_plot_data with normal data."""
        self.plot.init_plots()
        data = np.array([1, 2, 3, 4, 5])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)
        self.assertIsNotNone(self.plot.text_box)

    def test_update_plot_data_all_nan_y(self):
        """Test plotting with all NaN in y."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.full(5, np.nan)
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_all_nan_x(self):
        """Test plotting with all NaN in x."""
        self.plot.init_plots()
        x = np.full(5, np.nan)
        y = np.array([1, 2, 3, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_all_nan(self):
        """Test plotting with all NaN in both x and y."""
        self.plot.init_plots()
        x = np.full(5, np.nan)
        y = np.full(5, np.nan)
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_inf_in_y(self):
        """Test plotting with inf in y."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, np.inf, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_negative_inf(self):
        """Test plotting with negative inf."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, -np.inf, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_mixed_nan_inf(self):
        """Test plotting with mixed NaN and inf."""
        self.plot.init_plots()
        x = np.array([1.0, np.nan, np.inf, -np.inf, 5.0])
        y = np.array([1, 2, 3, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_zero_values(self):
        """Test plotting with zero values."""
        self.plot.init_plots()
        x = np.array([0.0, 0.0, 0.0])
        y = np.array([0.0, 0.0, 0.0])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_empty_data(self):
        """Test plotting with empty data."""
        self.plot.init_plots()
        data = np.array([])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_empty_simpledata(self):
        """Test update_plot_data with empty SimpleData."""
        self.plot.init_plots()
        processed = SimpleData(x=np.array([]), y=np.array([]))
        self.plot.update_plot_data(processed)

    def test_update_plot_data_with_single_point(self):
        """Test plotting with a single data point."""
        self.plot.init_plots()
        data = np.array([[1.0], [2.0]])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_negative_values(self):
        """Test plotting with negative values."""
        self.plot.init_plots()
        x = np.array([-1, -2, -3, -4, -5])
        y = np.array([-1, -2, -3, -4, -5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_large_values(self):
        """Test plotting with large values."""
        self.plot.init_plots()
        x = np.array([1e10, 2e10, 3e10])
        y = np.array([1e-10, 2e-10, 3e-10])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_text_box_updates_with_data(self):
        """Test that text box updates with data."""
        self.plot.init_plots()
        processed = SimpleData(
            x=np.array([1, 2, 3, 4, 5]), y=np.array([10, 20, 30, 40, 50])
        )
        self.plot.update_plot_data(processed)
        if hasattr(self.plot_backend, "texts") and len(self.plot_backend.texts) > 0:
            text_obj = self.plot_backend.texts[0]
            self.assertIsNotNone(text_obj)
        else:
            self.assertIsNotNone(self.plot.text_box)

    def test_filename(self):
        """Test that filename property works."""
        self.plot.init_plots()
        self.assertEqual(self.plot.filename, "Test.pdf")


# === SimplePlot tests with PyQtBackend ===
class TestSimplePlotPyQtBackend(tu.UpdatableConfigTest):
    """Test suite for SimplePlot with PyQtBackend. The tests are general shit to make sure everything runs without crashing. It doesn't test whether things are correct, it mostly test that everything runs without crashing or throwing warnings"""

    axis_policy: SimplePlot.AxisUpdatePolicy = SimplePlot.AxisUpdatePolicy.STRICT_BOUNDS

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QtWidgets.QApplication.instance()
        if cls._app is None:
            cls._app = QtWidgets.QApplication([])
        return super().setUpClass()

    def setUp(self) -> None:
        """Set up PyQt backend for tests."""

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        self.plot_backend = pyqt_bd.PyQtBackend()

        super().setUp()
        self.plot = SimplePlot(
            "Test",
            update_axis=True,
            x_limits_update_policy=self.axis_policy,
            y_limits_update_policy=self.axis_policy,
        )

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "plot"):
            try:
                self.plot.close()
            except Exception:
                pass
        del self.plot
        if hasattr(self, "plot_backend"):
            try:
                self.plot_backend.close()
            except Exception:
                pass
        del self.plot_backend

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_simple_plot_basic(self):
        """Test that SimplePlot can be initialized with PyQt backend."""
        self.plot.init_plots()
        self.assertIsNotNone(self.plot.figure)
        self.assertIsNotNone(self.plot.line)
        self.assertIsNotNone(self.plot.text_box)

    def test_pre_process_data_2d_array(self):
        """Test pre_process_data with 2D array."""
        data = np.array([[1, 2, 3, 4, 5], [10, 20, 30, 40, 50]])
        processed = SimplePlot.pre_process_data(SimplePlot("Test"), data)
        self.assertEqual(len(processed.x), 5)
        self.assertEqual(len(processed.y), 5)

    def test_update_plot_data_normal_data(self):
        """Test update_plot_data with normal data."""
        self.plot.init_plots()
        data = np.array([1, 2, 3, 4, 5])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)
        self.assertIsNotNone(self.plot.text_box)

    def test_update_plot_data_all_nan_y(self):
        """Test plotting with all NaN in y."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.full(5, np.nan)
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_all_nan_x(self):
        """Test plotting with all NaN in x."""
        self.plot.init_plots()
        x = np.full(5, np.nan)
        y = np.array([1, 2, 3, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_all_nan(self):
        """Test plotting with all NaN in both x and y."""
        self.plot.init_plots()
        x = np.full(5, np.nan)
        y = np.full(5, np.nan)
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_inf_in_y(self):
        """Test plotting with inf in y."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, np.inf, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_negative_inf(self):
        """Test plotting with negative inf."""
        self.plot.init_plots()
        x = np.array([1, 2, 3, 4, 5])
        y = np.array([1, 2, -np.inf, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_mixed_nan_inf(self):
        """Test plotting with mixed NaN and inf."""
        self.plot.init_plots()
        x = np.array([1.0, np.nan, np.inf, -np.inf, 5.0])
        y = np.array([1, 2, 3, 4, 5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_zero_values(self):
        """Test plotting with zero values."""
        self.plot.init_plots()
        x = np.array([0.0, 0.0, 0.0])
        y = np.array([0.0, 0.0, 0.0])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_empty_data(self):
        """Test plotting with empty data."""
        self.plot.init_plots()
        data = np.array([])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_empty_simpledata(self):
        """Test update_plot_data with empty SimpleData."""
        self.plot.init_plots()
        processed = SimpleData(x=np.array([]), y=np.array([]))
        self.plot.update_plot_data(processed)

    def test_update_plot_data_with_single_point(self):
        """Test plotting with a single data point."""
        self.plot.init_plots()
        data = np.array([[1.0], [2.0]])
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_negative_values(self):
        """Test plotting with negative values."""
        self.plot.init_plots()
        x = np.array([-1, -2, -3, -4, -5])
        y = np.array([-1, -2, -3, -4, -5])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_update_plot_data_with_large_values(self):
        """Test plotting with large values."""
        self.plot.init_plots()
        x = np.array([1e10, 2e10, 3e10])
        y = np.array([1e-10, 2e-10, 3e-10])
        data = np.vstack((x, y))
        self.plot.update_data(data)
        self.assertIsNotNone(self.plot.line)

    def test_text_box_updates_with_data(self):
        """Test that text box updates with data."""
        self.plot.init_plots()
        processed = SimpleData(
            x=np.array([1, 2, 3, 4, 5]), y=np.array([10, 20, 30, 40, 50])
        )
        self.plot.update_plot_data(processed)
        self.assertIsNotNone(self.plot.text_box)

    def test_filename(self):
        """Test that filename property works."""
        self.plot.init_plots()
        if isinstance(self.plot.figure, mb.MatplotlibBackend):
            self.assertEqual(self.plot.filename, "Test.pdf")
        else:
            self.assertEqual(self.plot.filename, "Test.png")

    def test_pyqt_get_figure(self):
        """Test that get_figure returns a valid figure."""
        from pyqtgraph.widgets.PlotWidget import PlotWidget

        figure = self.plot_backend.get_figure()
        self.assertIsInstance(figure, PlotWidget)


# === MaximizationPlot tests (common to both backends) ===
class TestSimplePlotMaximizationPlot(tu.UpdatableConfigTest):
    """Test suite for MaximizationPlot implementation. The tests are general shit to make sure everything runs without crashing. It doesn't test whether things are correct, it mostly test that everything runs without crashing or throwing warnings"""

    axis_policy: SimplePlot.AxisUpdatePolicy = SimplePlot.AxisUpdatePolicy.STRICT_BOUNDS

    def setUp(self) -> None:
        """Set up maximization plot before each test."""
        super().setUp()

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        self.plot = MaximizationPlot(
            "TestMaxPlot",
            update_axis=True,
            x_limits_update_policy=self.axis_policy,
            y_limits_update_policy=self.axis_policy,
        )
        self.plot.init_plots()

    def tearDown(self) -> None:
        """Clean up after each test."""
        try:
            if hasattr(self, "plot"):
                self.plot.close()
        except Exception:
            pass
        del self.plot

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_maximization_plot_init(self):
        """Test MaximizationPlot initialization."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertEqual(self.plot.name, "TestMaxPlot")
        self.assertIsNotNone(self.plot.figure)
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_has_max_value(self):
        """Test that maximization plot has max_value attribute."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertTrue(hasattr(self.plot, "max_value"))
        self.assertTrue(np.isneginf(self.plot.max_value))

    def test_maximization_plot_preprocess_data(self):
        """Test MaximizationPlot pre_process_data."""
        data = np.array([1, 2, 3, 4, 5])
        processed = SimplePlot.pre_process_data(SimplePlot("Test"), data)
        self.assertEqual(len(processed.x), 0)

    def test_maximization_plot_with_normal_data(self):
        """Test MaximizationPlot with normal data."""
        data = np.array([[1, 2, 3, 4, 5], [10, 20, 30, 40, 50]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_processed_data(self):
        """Test MaximizationPlot with processed data."""
        processed = SimpleData(x=np.array([1, 2, 3, 4, 5]), y=np.array([5, 4, 3, 2, 1]))
        self.plot.max_value = 5  # Otherwise it can't work...
        self.plot.update_plot_data(processed)
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_max_value_increases(self):
        """Test that max_value increases with new data."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertTrue(np.isneginf(self.plot.max_value))

        data = np.array([[1, 2, 3, 4, 5], [10, 20, 30, 40, 50]])
        self.plot.set_data(data[0], data[1])
        self.assertGreater(self.plot.max_value, -np.inf)
        self.assertEqual(self.plot.max_value, 50.0)

    def test_maximization_plot_set_data_updates_max(self):
        """Test that set_data updates max_value."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()

        self.plot.reset_max_value()
        self.assertTrue(np.isneginf(self.plot.max_value))

        self.plot.set_data(np.array([1, 2, 3]), np.array([10, 20, 30]))
        self.assertGreater(self.plot.max_value, -np.inf)
        self.assertEqual(self.plot.max_value, 30.0)

    def test_maximization_plot_reset_max_value(self):
        """Test reset_max_value method."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()

        self.plot.set_data(np.array([1, 2, 3]), np.array([10, 20, 30]))
        original_max = self.plot.max_value

        self.plot.reset_max_value()
        self.assertTrue(np.isneginf(self.plot.max_value))

    def test_maximization_plot_with_high_max_value(self):
        """Test MaximizationPlot with high max value."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        data = np.array([[1, 2, 3, 4, 5], [1000, 2000, 3000, 4000, 5000]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_negative_values(self):
        """Test MaximizationPlot with negative values."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        data = np.array([[-10, -20, -30, -40, -50], [1, 2, 3, 4, 5]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_all_nan(self):
        """Test MaximizationPlot with all NaN values."""
        data = np.array([[np.nan, np.nan, np.nan], [np.nan, np.nan, np.nan]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_all_inf(self):
        """Test MaximizationPlot with all INF values."""
        data = np.array([[np.inf, np.inf, np.inf], [np.inf, np.inf, np.inf]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_mixed_values(self):
        """Test MaximizationPlot with mixed values."""
        data = np.array([[1, 2, 3, np.inf, np.nan], [10, 20, 30, -np.inf, 40]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_single_point(self):
        """Test MaximizationPlot with single point."""
        data = np.array([[1.0], [2.0]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_with_empty_data(self):
        """Test MaximizationPlot with empty data."""
        data = np.array([[], []])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_axis_update_with_normal_data(self):
        """Test axis update with normal data."""
        self.plot = MaximizationPlot("TestMaxPlot", update_axis=True)
        self.plot.init_plots()
        data = np.array([[1, 2, 3, 4, 5], [1, 2, 3, 4, 5]])
        self.plot.set_data(data[0], data[1])
        self.assertIsNotNone(self.plot.line)

    def test_maximization_plot_copy(self):
        """Test that copy works for MaximizationPlot."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        copied = self.plot.copy(name="Copied")
        self.assertIsInstance(copied, MaximizationPlot)
        self.assertEqual(copied.name, "Copied")

    def test_maximization_plot_copy_preserves_max_value(self):
        """Test that copy preserves max_value."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.plot.set_data(np.array([1, 2, 3]), np.array([10, 20, 30]))
        original_max = self.plot.max_value
        copied = self.plot.copy(name="Copied")
        self.assertTrue(np.isclose(copied.max_value, original_max))

    def test_maximization_plot_save_exists(self):
        """Test that save method exists for MaximizationPlot."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertTrue(hasattr(self.plot, "save"))

    def test_maximization_plot_close_exists(self):
        """Test that close method exists for MaximizationPlot."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertTrue(hasattr(self.plot, "close"))

    def test_maximization_plot_clear_exists(self):
        """Test that clear method exists for MaximizationPlot."""
        self.plot = MaximizationPlot("TestMaxPlot")
        self.plot.init_plots()
        self.assertTrue(hasattr(self.plot, "clear"))


# === GeneralPlot tests (callback based plot) ===
class TestGeneralPlot(tu.UpdatableConfigTest):
    """Test suite for the callback based `GeneralPlot`.

    `GeneralPlot` delegates the figure creation and the data update to user
    provided callbacks. These tests make sure the callbacks are invoked at the
    right time and that the `show` flag is respected.
    """

    def setUp(self) -> None:
        """Set up a GeneralPlot with spy callbacks before each test."""
        super().setUp()

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        self.prepare_calls: list = []
        self.update_calls: list = []

        # The callbacks are passed positionally: the constructor signature is
        # (name, prepare_plot, udpate_data) -- note the legacy misspelling of
        # the second callback's parameter name
        self.plot = GeneralPlot(
            "GeneralTest",
            self._on_prepare_plot,
            self._on_update_data,
        )

    def _on_prepare_plot(self, figure):
        """Record the calls to the user prepare callback."""
        self.prepare_calls.append(figure)

    def _on_update_data(self, processed_data):
        """Record the calls to the user update callback."""
        self.update_calls.append(processed_data)
        return ()

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "plot"):
            try:
                self.plot.close()
            except Exception:
                pass
        del self.plot

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_init_plots_calls_prepare_callback(self):
        """`init_plots` must call the prepare callback with the figure backend."""
        self.plot.init_plots()
        self.assertEqual(len(self.prepare_calls), 1)
        self.assertIs(self.prepare_calls[0], self.plot.figure)

    def test_set_data_after_init_calls_update_callback(self):
        """Once initialized, `set_data` must forward the data to the update callback."""
        self.plot.init_plots()
        data = np.array([1.0, 2.0, 3.0])
        self.plot.set_data(data)
        self.assertEqual(len(self.update_calls), 1)
        processed = self.update_calls[0]
        self.assertIsInstance(processed, GeneralData)
        self.assertTrue(np.array_equal(processed.data, data))

    def test_update_data_respects_show_flag(self):
        """`update_data` must do nothing when the plot is hidden (show == False)."""
        # Hidden plot: the pipeline must not run
        self.plot.update_data(np.array([1.0, 2.0, 3.0]))
        self.assertEqual(self.update_calls, [])
        self.assertFalse(hasattr(self.plot, "figure"))

        # Visible plot: the pipeline must run
        self.plot.show = True
        self.plot.init_plots()
        self.plot.update_data(np.array([1.0, 2.0, 3.0]))
        self.assertEqual(len(self.update_calls), 1)

    def test_pre_process_data_returns_general_data(self):
        """`pre_process_data` must wrap the raw data without transformation."""
        raw = np.array([1.0, 2.0, 3.0])
        processed = self.plot.pre_process_data(raw)
        self.assertIsInstance(processed, GeneralData)
        self.assertTrue(np.array_equal(processed.data, raw))

    def test_copy(self):
        """`copy` must produce an initialized plot that shares the callbacks."""
        self.plot.init_plots()
        copied = self.plot.copy(name="Copied")
        self.assertIsInstance(copied, GeneralPlot)
        self.assertEqual(copied.name, "Copied")
        self.assertIsNotNone(copied.figure)
        self.assertEqual(len(self.prepare_calls), 2)
        copied.close()


# === ProcessedGeneralPlot tests (callback based plot for processed data) ===
class TestProcessedGeneralPlot(tu.UpdatableConfigTest):
    """Test suite for the callback based `ProcessedGeneralPlot`.

    `ProcessedGeneralPlot` works like `GeneralPlot`, but the data provided to
    `set_data` are already processed (generic type `T`): `pre_process_data`
    always raises. These tests make sure the callbacks are invoked at the right
    time and that the `show` flag is respected.
    """

    def setUp(self) -> None:
        """Set up a ProcessedGeneralPlot with spy callbacks before each test."""
        super().setUp()

        # Set the warnings as errors
        self._old_np_settings = np.seterr(all="raise")

        self.prepare_calls: list = []
        self.update_calls: list = []

        # The callbacks are passed positionally: the constructor signature is
        # (name, prepare_plot, udpate_data) -- note the legacy misspelling of
        # the second callback's parameter name
        self.plot = ProcessedGeneralPlot(
            "ProcessedGeneralTest",
            self._on_prepare_plot,
            self._on_update_data,
        )

    def _on_prepare_plot(self, figure):
        """Record the calls to the user prepare callback."""
        self.prepare_calls.append(figure)

    def _on_update_data(self, processed_data):
        """Record the calls to the user update callback."""
        self.update_calls.append(processed_data)
        return ()

    def tearDown(self) -> None:
        """Clean up after each test."""
        if hasattr(self, "plot"):
            try:
                self.plot.close()
            except Exception:
                pass
        del self.plot

        # Restore the numpy settings
        np.seterr(**self._old_np_settings)

        return super().tearDown()

    def test_init_plots_calls_prepare_callback(self):
        """`init_plots` must call the prepare callback with the figure backend."""
        self.plot.init_plots()
        self.assertEqual(len(self.prepare_calls), 1)
        self.assertIs(self.prepare_calls[0], self.plot.figure)

    def test_set_data_routes_to_update_callback(self):
        """`set_data` must forward the processed data as-is to the update callback."""
        self.plot.init_plots()
        payload = SimpleData(x=np.array([1.0]), y=np.array([2.0]))
        self.plot.set_data(payload)
        self.assertEqual(len(self.update_calls), 1)
        # ProcessedGeneralPlot must not wrap the data: it is forwarded as-is
        self.assertIs(self.update_calls[0], payload)

    def test_update_data_respects_show_flag(self):
        """Hidden plot: `update_data` is a no-op. Visible plot: `pre_process_data` refuses to run."""
        # Hidden plot: the pipeline must not run
        self.plot.update_data(np.array([1.0, 2.0]))
        self.assertEqual(self.update_calls, [])
        self.assertFalse(hasattr(self.plot, "figure"))

        # Visible plot: the generic preprocessing step is not supported and
        # raises, so the update callback is never called
        self.plot.show = True
        self.plot.init_plots()
        with self.assertRaises(NotImplementedError):
            self.plot.update_data(np.array([1.0, 2.0]))
        self.assertEqual(self.update_calls, [])

    def test_pre_process_data_raises(self):
        """`pre_process_data` is not supported for this plot type."""
        with self.assertRaises(NotImplementedError):
            self.plot.pre_process_data(np.array([1.0, 2.0]))

    def test_copy(self):
        """`copy` must produce an initialized plot that shares the callbacks."""
        self.plot.init_plots()
        copied = self.plot.copy(name="Copied")
        self.assertIsInstance(copied, ProcessedGeneralPlot)
        self.assertEqual(copied.name, "Copied")
        self.assertIsNotNone(copied.figure)
        self.assertEqual(len(self.prepare_calls), 2)
        copied.close()


# === set_data on uninitialized plots (hidden plots of a DataAnalysis) ===
class TestSetDataOnUninitializedPlot(tu.UpdatableConfigTest):
    """Test suite for `set_data` on a plot that was never initialized.

    When a plot belongs to a `DataAnalysis` but is hidden (``show == False``),
    it is not displayed in the interface and is therefore never initialized:
    ``init_plots()`` is never called. In this state, calling ``set_data`` must
    be safe: it must not raise and it must not trigger the plot preparation
    code (the ``_prepare_plot`` callback for the callback based plots, the
    ``prepare_plot`` method for the others).

    KNOWN ISSUE: the `GeneralPlot` and `ProcessedGeneralPlot` tests of this
    class currently fail. Their ``set_data`` bypasses the ``show`` guard of
    ``GraphSet.update_data`` and calls ``update_plot_data`` directly, which
    raises ``AttributeError: '...' object has no attribute 'figure'``.
    """

    def test_simple_plot_set_data_on_uninitialized_plot(self):
        """`SimplePlot.set_data` must not prepare a plot that was never initialized."""
        prepare_calls: list = []
        plot = SimplePlot("Uninitialized")
        plot.show = False

        # Spy on the plot preparation code
        plot.prepare_plot = lambda *args, **kwargs: prepare_calls.append(args)

        # Sanity check: the plot has never been initialized
        self.assertFalse(hasattr(plot, "figure"))

        # Must not raise...
        plot.set_data(np.array([1.0, 2.0, 3.0]), np.array([10.0, 20.0, 30.0]))

        # ...and must not trigger the plot preparation
        self.assertEqual(
            prepare_calls,
            [],
            "`prepare_plot` must not be called on an uninitialized plot",
        )

    def test_maximization_plot_set_data_on_uninitialized_plot(self):
        """`MaximizationPlot.set_data` must not prepare a plot that was never initialized."""
        prepare_calls: list = []
        plot = MaximizationPlot("Uninitialized")
        plot.show = False

        # Spy on the plot preparation code
        plot.prepare_plot = lambda *args, **kwargs: prepare_calls.append(args)

        # Sanity check: the plot has never been initialized
        self.assertFalse(hasattr(plot, "figure"))

        # Must not raise...
        plot.set_data(np.array([1.0, 2.0, 3.0]), np.array([10.0, 20.0, 30.0]))

        # ...and must not trigger the plot preparation
        self.assertEqual(
            prepare_calls,
            [],
            "`prepare_plot` must not be called on an uninitialized plot",
        )

    def test_general_plot_set_data_on_uninitialized_plot(self):
        """`GeneralPlot.set_data` must not call `_prepare_plot` on an uninitialized plot."""
        prepare_calls: list = []
        plot = GeneralPlot(
            "Uninitialized",
            lambda *args, **kwargs: prepare_calls.append(args),
            lambda processed_data: (),
        )
        plot.show = False

        # Sanity check: the plot has never been initialized
        self.assertFalse(hasattr(plot, "figure"))

        # Must not raise...
        plot.set_data(np.array([1.0, 2.0, 3.0]))

        # ...and must not trigger the plot preparation
        self.assertEqual(
            prepare_calls,
            [],
            "`_prepare_plot` must not be called on an uninitialized plot",
        )

    def test_processed_general_plot_set_data_on_uninitialized_plot(self):
        """`ProcessedGeneralPlot.set_data` must not call `_prepare_plot` on an uninitialized plot."""
        prepare_calls: list = []
        plot = ProcessedGeneralPlot(
            "Uninitialized",
            lambda *args, **kwargs: prepare_calls.append(args),
            lambda processed_data: (),
        )
        plot.show = False

        # Sanity check: the plot has never been initialized
        self.assertFalse(hasattr(plot, "figure"))

        # Must not raise...
        plot.set_data(np.array([1.0, 2.0, 3.0]))

        # ...and must not trigger the plot preparation
        self.assertEqual(
            prepare_calls,
            [],
            "`_prepare_plot` must not be called on an uninitialized plot",
        )


# Generates the tests
def create_test_class(name: str, axis_policy: SimplePlot.AxisUpdatePolicy):
    l = [
        TestSimplePlotMatplotlibBackend,
        TestSimplePlotPyQtBackend,
        TestSimplePlotMaximizationPlot,
    ]
    for t in l:
        globals()[f"{t.__name__}_{name}"] = type(
            f"{t.__name__}_{name}",
            (t,),
            {"axis_policy": axis_policy, "__module__": __name__},
        )


for v in SimplePlot.AxisUpdatePolicy:
    if v != SimplePlot.AxisUpdatePolicy.STRICT_BOUNDS:
        create_test_class(v.name, v)


if __name__ == "__main__":
    unittest.main()
