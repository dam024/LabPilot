"""Unit tests for GraphSet and SimplePlot implementations.

This test suite covers the SimplePlot and MaximizationPlot classes from
src/labpilot/plots/plots.py and plots_implementation.py. It tests normal cases, 
edge cases, and "stupid" cases (e.g., all NaN/inf, empty arrays, etc.).
"""

from typing import Type
import unittest

from PySide6 import QtWidgets
import numpy as np
import tests.utils as tu

import labpilot.plots.pyqt_backend as pyqt_bd
import labpilot.plots.matplotlib_backend as mb
from labpilot.plots.plots_implementation import SimplePlot, SimpleData, MaximizationPlot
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
