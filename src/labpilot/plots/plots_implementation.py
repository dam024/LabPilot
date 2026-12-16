from __future__ import annotations
from typing import Callable, Iterable, List, Literal, Tuple

from PySide6.QtWidgets import QWidget
import numpy as np

from labpilot.analysis import View
import labpilot.plots.plot_backend as pb
from labpilot.plots.plots import GraphSet, GraphSetData, UsePlotBackend
import labpilot.GUI.parameters as params
import labpilot.GUI.objects as gui_obj


class SimpleData(GraphSetData):
    """Processed data container used by `SimplePlot`.

    Holds the two arrays that a `SimplePlot` displays: the independent
    variable (x) and the dependent one (y).
    """

    def __init__(self, x: np.ndarray, y: np.ndarray):
        """
        Args:
            x: Independent variable of the plot (x values)
            y: Dependent variable of the plot (y values)
        """
        self.x = x
        self.y = y


class SimplePlot(GraphSet):
    """Plots a single curve (x and y arrays) on a plot.

    The figure creation and the data update are handled internally: a line and a
    text box (showing the average and the last value) are created by
    `prepare_plot` and updated by `update_plot_data`. Subclasses can adapt the
    behavior by overriding these methods (see `MaximizationPlot`).
    """

    def __init__(
        self,
        name: str,
        title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Tuple[float, float] | None = None,
        ylim: Tuple[float, float] | None = None,
        xscale: Literal["log", "linear"] = "linear",
        yscale: Literal["log", "linear"] = "linear",
        update_axis: bool = False,
        **kwargs,
    ) -> None:
        """
        Args:
            name: Identifier of the plot. It is also used to generate the output filename
            title: Title displayed on the plot
            xlabel: Label of the x axis
            ylabel: Label of the y axis
            xlim: Optional fixed limits (min, max) of the x axis
            ylim: Optional fixed limits (min, max) of the y axis
            xscale: Scale of the x axis ("linear" or "log")
            yscale: Scale of the y axis ("linear" or "log")
            update_axis: If True, the axis limits are adapted automatically when new data arrive
            **kwargs: Extra keyword arguments forwarded to `GraphSet` (e.g., the axis update policies)
        """
        self.title = title
        self.xlabel = xlabel
        self.ylabel = ylabel
        self.xlim = xlim
        self.ylim = ylim
        self.xscale: Literal["log", "linear"] = xscale
        self.yscale: Literal["log", "linear"] = yscale
        self.update_axis = update_axis
        super().__init__(name=name, **kwargs)

    def pre_process_data(self, raw_data: np.ndarray) -> SimpleData:
        """Splits a 2D raw array into its x and y components.

        Args:
            raw_data: Raw data obtained from the measurement device. If it contains
                at least two rows, the first one is used as the x values and the
                second one as the y values.

        Returns:
            Processed data. Empty arrays are returned if `raw_data` does not contain
            at least two rows.
        """
        if len(raw_data.shape) > 1 and raw_data.shape[0] > 1:
            return SimpleData(x=raw_data[0, :], y=raw_data[1, :])
        else:
            return SimpleData(x=np.array([]), y=np.array([]))

    def prepare_plot(self, figure: pb.PlotBackend):
        """Creates the plot elements and applies the initial axis configuration.

        Args:
            figure: The plot backend that will host the plot
        """
        # Generate fig

        figure.set_title(self.title)
        figure.set_xlabel(self.xlabel)
        figure.set_ylabel(self.ylabel)
        figure.set_xscale(self.xscale)
        figure.set_yscale(self.yscale)

        self.line = figure.plot([], [])

        if self.xlim is not None:
            figure.set_xlim(*self.xlim)
        if self.ylim is not None:
            figure.set_ylim(*self.ylim)

        self.text_box = figure.text(
            0.98, 0.5, f"avg: \ncur: ", horizontalalignment="left"
        )

    def set_data(self, x: np.ndarray, y: np.ndarray):
        """Updates the plot with new data.

        Note:
            The data are only taken into account if the plot is shown
            (`show == True`); otherwise this call is a no-op.

        Args:
            x: Independent variable of the plot
            y: Dependent variable of the plot
        """
        z = np.vstack((x, y))

        self.update_data(z)

    def update_plot_data(
        self, processed_data: SimpleData
    ) -> Iterable[pb.Line | pb.Text]:
        """Updates the line and the text box with the processed data.

        Args:
            processed_data: Data ready to be plotted

        Returns:
            The plot elements that were updated
        """
        self.line.set_data(processed_data.x, processed_data.y)
        if len(processed_data.y) > 0:
            self.text_box.set_text(
                f"avg: {np.nanmean(processed_data.y) or 0.0:.2f}\ncur: {processed_data.y[-1] or 0.0:.2f}"
            )

        if self.update_axis:
            self.update_axis_limits(self.figure, processed_data.x, processed_data.y)

        return (self.line, self.text_box)


class GeneralData:
    """Processed data container used by `GeneralPlot`.

    Wraps a raw data array so that the user-provided update callback receives a
    consistent object instead of a raw array.
    """

    def __init__(self, data: np.ndarray) -> None:
        """
        Args:
            data: Raw data handled by the plot callbacks
        """
        self.data = data


class GeneralPlot(GraphSet):
    """Callback-based plot.

    Figure creation and data update are delegated to user-provided callbacks:
    `prepare_plot` configures the figure when `init_plots` is called, and
    `update_data`/`set_data` forward the data to the update callback. Use this
    class when the plot structure cannot be expressed with `SimplePlot`.
    """

    def __init__(
        self,
        name: str,
        # ax: List[Axes],
        prepare_plot: Callable[[pb.PlotBackend], None],
        udpate_data: Callable[[GeneralData], Iterable[pb.Line | pb.Text]],
        **kwargs,
    ) -> None:
        """
        Args:
            name: Identifier of the plot. It is also used to generate the output filename
            prepare_plot: Callback that creates the plot elements on the figure.
                It is called by `init_plots` with the plot backend as argument
            udpate_data: Callback that updates the plot with new data. It is called
                with the processed data and must return the updated plot elements
            **kwargs: Extra keyword arguments forwarded to `GraphSet`
        """
        self._prepare_plot = prepare_plot
        self._update_data = udpate_data
        super().__init__(name=name, **kwargs)

    @classmethod
    def create_figure(cls) -> pb.PlotBackend:
        """Creates a new, empty plot backend instance.

        Returns:
            The plot backend to be used by the plot
        """
        return UsePlotBackend()

    def pre_process_data(self, raw_data: np.ndarray) -> GeneralData:
        """Wraps the raw data without any transformation.

        Args:
            raw_data: Raw data obtained from the measurement device

        Returns:
            Processed data wrapping the raw array
        """
        return GeneralData(raw_data)

    def prepare_plot(self, figure: pb.PlotBackend):
        """Delegates the figure preparation to the user callback.

        Args:
            figure: The plot backend that will host the plot
        """
        self._prepare_plot(figure)

    def update_plot_data(
        self, processed_data: GeneralData
    ) -> Iterable[pb.Line | pb.Text]:
        """Forwards the processed data to the user callback and autoscales the axis.

        Args:
            processed_data: Data ready to be plotted

        Returns:
            The plot elements returned by the update callback

        Note:
            This method guarantees that the data are updated only if the plot has been initialized to prevent exception because some variables may not have been initialized
        """
        if not self.initialized:
            return ()
        it = self._update_data(processed_data)

        self.figure.set_auto_axis()

        return it

    def set_data(self, data: np.ndarray):
        """Updates the plot with new raw data.

        Args:
            data: Raw data to be displayed
        """
        d = GeneralData(data)
        self.update_plot_data(d)


class ProcessedGeneralPlot[T](GraphSet):
    """Callback-based plot for already-processed data.

    Same pattern as `GeneralPlot`, but the data delivered to `set_data` are
    expected to be pre-processed by the user (generic type `T`): the generic
    preprocessing step is not available, `pre_process_data` raises.
    """

    def __init__(
        self,
        name: str,
        # ax: List[Axes],
        prepare_plot: Callable[[pb.PlotBackend], None],
        udpate_data: Callable[[T], Iterable[pb.Line | pb.Text]],
        **kwargs,
    ) -> None:
        """
        Args:
            name: Identifier of the plot. It is also used to generate the output filename
            prepare_plot: Callback that creates the plot elements on the figure.
                It is called by `init_plots` with the plot backend as argument
            udpate_data: Callback that updates the plot with new data. It is called
                with the processed data and must return the updated plot elements
            **kwargs: Extra keyword arguments forwarded to `GraphSet`
        """
        self._prepare_plot = prepare_plot
        self._update_data = udpate_data
        super().__init__(name=name, **kwargs)

    @classmethod
    def create_figure(cls) -> pb.PlotBackend:
        """Creates a new, empty plot backend instance.

        Returns:
            The plot backend to be used by the plot
        """
        return UsePlotBackend()

    def pre_process_data(self, raw_data: np.ndarray) -> T:
        """Not supported for this plot type.

        `ProcessedGeneralPlot` only accepts already-processed data, which must be
        provided through `set_data`/`update_data`. The generic preprocessing step
        is therefore not available.

        Raises:
            NotImplementedError: Always
        """
        raise NotImplementedError("You should not call this method!")
        return GeneralData(raw_data)

    def prepare_plot(self, figure: pb.PlotBackend):
        """Delegates the figure preparation to the user callback.

        Args:
            figure: The plot backend that will host the plot
        """
        self._prepare_plot(figure)

    def update_plot_data(self, processed_data: T) -> Iterable[pb.Line | pb.Text]:
        """Forwards the processed data to the user callback and autoscales the axis.

        Args:
            processed_data: Data ready to be plotted

        Returns:
            The plot elements returned by the update callback

        Note:
            This method guarantees that the data are updated only if the plot has been initialized to prevent exception because some variables may not have been initialized
        """
        if not self.initialized:
            return ()
        it = self._update_data(processed_data)

        self.figure.set_auto_axis()

        return it

    def set_data(self, data: T):
        """Updates the plot with already-processed data.

        Args:
            data: Pre-processed data, forwarded as-is to the update callback
        """
        self.update_plot_data(data)


class MaximizationPlot(SimplePlot, params.GUIParametrable):
    """`SimplePlot` that tracks and displays the maximum value of the plotted signal.

    A horizontal line marks the running maximum of the y values. The maximum is
    never decreased when new data arrive; use `reset_max_value` to restart the
    tracking.
    """

    def __init__(
        self,
        name: str,
        title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Tuple[float, float] | None = None,
        ylim: Tuple[float, float] | None = None,
        xscale: Literal["log", "linear"] = "linear",
        yscale: Literal["log", "linear"] = "linear",
        update_axis: bool = False,
        **kwargs,
    ) -> None:
        """
        Args:
            name: Identifier of the plot. It is also used to generate the output filename
            title: Title displayed on the plot
            xlabel: Label of the x axis
            ylabel: Label of the y axis
            xlim: Optional fixed limits (min, max) of the x axis
            ylim: Optional fixed limits (min, max) of the y axis
            xscale: Scale of the x axis ("linear" or "log")
            yscale: Scale of the y axis ("linear" or "log")
            update_axis: If True, the axis limits are adapted automatically when new data arrive
            **kwargs: Extra keyword arguments forwarded to `SimplePlot`/`GraphSet`
        """
        self.reset_max_value()
        super().__init__(
            name,
            title,
            xlabel,
            ylabel,
            xlim,
            ylim,
            xscale,
            yscale,
            update_axis,
            **kwargs,
        )
        params.GUIParametrable.__init__(self)

    def prepare_plot(self, figure: pb.PlotBackend):
        """Creates the `SimplePlot` elements and the maximum-value line.

        Args:
            figure: The plot backend that will host the plot
        """
        out = super().prepare_plot(figure)

        # Creates a horizontal line to show the maximum value
        self.h_line = figure.axhline(y=self.max_value, color="r", linestyle="--", lw=1)

        return out

    def update_plot_data(
        self, processed_data: SimpleData
    ) -> Iterable[pb.Line | pb.Text]:
        """Updates the maximum-value line and the curve.

        Args:
            processed_data: Data ready to be plotted

        Returns:
            The plot elements that were updated
        """
        # Update the data from the horizontal line
        self.h_line.set_ydata([self.max_value, self.max_value])
        return super().update_plot_data(processed_data)

    def update_axis_limits(
        self, ax: pb.PlotBackend, x_data: np.ndarray, y_data: np.ndarray
    ):
        """Updates the axis limits, including the tracked maximum value.

        Args:
            ax: The plot backend whose axis must be updated
            x_data: x values being plotted
            y_data: y values being plotted
        """
        # Includes horizontal line into the y data, to update axis accordingly
        min_value = min(np.nanmin(y_data), self.max_value)
        max_value = max(np.nanmax(y_data), self.max_value)
        factor = 0.1
        match self.y_limits_update_policy:
            case self.AxisUpdatePolicy.STRICT_BOUNDS:
                max_bound = self.max_value + (min_value - max_value) * factor
            case self.AxisUpdatePolicy.CENTERED_AROUND_ZERO:
                max_bound = (
                    max(abs(self.max_value), abs(min_value))
                    + 2 * abs(max_value) * factor
                )
            case self.AxisUpdatePolicy.FROM_ZERO:
                max_bound = (
                    max(abs(self.max_value), abs(min_value))
                    + 2 * abs(max_value) * factor
                )
            case _:
                raise NotImplementedError(
                    f"Unimplemented AxisUpdatePolicy `{self.AxisUpdatePolicy.__class__.__name__}.{self.x_limits_update_policy.name}`"
                )

        return super().update_axis_limits(
            ax,
            x_data,
            np.append(y_data, [max_bound]),
        )

    def set_data(self, x: np.ndarray, y: np.ndarray):
        """Tracks the maximum of `y` and updates the plot.

        Note:
            The data are only taken into account if the plot is shown
            (`show == True`); the tracked maximum value is still updated.

        Args:
            x: Independent variable of the plot
            y: Dependent variable of the plot
        """
        # Update maximum value when new data come

        if len(y) > 0 and not np.all(np.isnan(y)):
            m = np.nanmax(y)
            self.max_value = max(m, self.max_value)
        return super().set_data(x, y)

    ## Parameters
    def get_parameters(
        self, frame: QWidget, view: View | None
    ) -> List[params.GUIParameter]:
        """GUI parameters: a button that resets the tracked maximum value.

        Args:
            frame: The parent widget that will host the parameter
            view: The active view, if available

        Returns:
            The list of GUI parameters of this plot
        """
        l: List[params.GUIParameter] = []

        l.append(
            params.GUIParameter(
                widget=gui_obj.ButtonWidget(
                    frame, text="Reset maximum value", action=self.reset_max_value
                )
            )
        )

        return l

    def reset_max_value(self):
        """Resets the tracked maximum value to -inf."""
        self.max_value = -np.inf
