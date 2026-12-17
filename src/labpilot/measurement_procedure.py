"""Automatic measurement procedures.

This module provides :class:`MeasurementProcedure`, the base class for classes
that drive a full, automated measurement cycle: they control the experimental
setup, collect data from one or more readers, expose live progress through the
LabPilot plots and finally persist the result to disk.

Design overview:

- A procedure is both a :class:`~labpilot.analysis.DataAnalysis` and a
  :class:`~labpilot.analysis.View`: it owns its readers, its plots and its
  parameters, and it appears in the analysis chain so that companion analyses
  can process its data.
- Subclasses MUST implement :meth:`MeasurementProcedure.execute`, which
  contains the actual measurement logic and reports progress with
  :meth:`MeasurementProcedure.log_data`.
- Only ONE procedure can run at a time. The running state is tracked at class
  level (:attr:`MeasurementProcedure.procedure_running`,
  :attr:`MeasurementProcedure.running_procedure`,
  :attr:`MeasurementProcedure.running_threadpool`), so starting a second
  procedure while one is running is refused.
- :meth:`MeasurementProcedure.execute_procedure` runs ``execute()`` on a
  background thread (via the :func:`~labpilot.utils.concurrently` decorator)
  and handles the full lifecycle around it: starting the recording session,
  clearing readers/plots, saving the collected data and ending the recording.
- :meth:`MeasurementProcedure.stop` requests an early stop; the stop is
  signalled to the running ``execute()`` implementation through the
  :class:`StopProcedureRequest` exception raised by
  :meth:`MeasurementProcedure.log_data`.
"""

from abc import abstractmethod
from concurrent.futures import ThreadPoolExecutor
import datetime
from pathlib import Path
import re
import threading
import traceback
from typing import TYPE_CHECKING, List
import numpy as np
import os
from PySide6.QtWidgets import QWidget


import logging

logger = logging.getLogger(__name__)

from labpilot.GUI.binding import Status
from labpilot import config
import labpilot.DataReceiver as dr
import labpilot.analysis as ana
from labpilot.GUI.parameters import GUIParameter, GUIParametrable
import labpilot.GUI.objects as gui_obj
from labpilot.recording_manager import RecordingManager
from labpilot._tools.thread_safety import concurrently, CallbackEvent

if TYPE_CHECKING:
    import labpilot.GUI.mainGUI as mainGUI


class StopProcedureRequest(Exception):
    """Exception raised to request the early stop of a running procedure.

    It is raised by :meth:`MeasurementProcedure.log_data` once
    :meth:`MeasurementProcedure.stop` has been called, and propagates inside
    the user-implemented ``execute()`` method, which should catch it to perform
    its own cleanup (see the example in
    :meth:`MeasurementProcedure.execute`).
    """

    pass


class MeasurementProcedure(ana.DataAnalysis, ana.View):
    """This class represents a procedure that will take automatic measurements and generate a set of plots out of it

    A procedure is both responsible to collect its data from readers, analyse them and generate a set of plots

    Attributes:
        dirname: Name of the directory where to save the data, if there is one.
            An empty string will save in the same directory as the rest. It is
            exposed to the GUI as the ``foldername`` binding and is sanitized
            by :meth:`find_free_foldername` before each run.
        procedure_running: Class-level flag indicating whether ANY procedure is
            currently running. Set by :meth:`execute_procedure` and cleared
            when the procedure finishes (see :meth:`_treat_procedure`).
        running_procedure: Class-level reference to the currently running
            procedure instance, or ``None``.
        running_threadpool: Class-level reference to the :class:`ThreadPoolExecutor`
            running the current procedure, or ``None``. See :meth:`join`.
        record_all_readers: If `True`, all readers will log all the data they
            collect. If `False`, the readers WON'T log their data at all.
        data_lock: Lock guarding concurrent access to ``_current_data``
            (written by :meth:`log_data`, read by :meth:`get_procedure_data`).
        _current_data: The data collected so far during the current/last run,
            as an ``np.ndarray`` (see :meth:`log_data`).
        execute_stop_event: Threading event used to request an early stop
            (see :meth:`stop` and :meth:`log_data`).
    """

    # Name of the directory where to save the data, if there is one. An empty string will save in the same directory as the rest
    dirname: str
    procedure_running: bool = False
    running_procedure: "MeasurementProcedure | None" = None
    running_threadpool: ThreadPoolExecutor | None = None
    record_all_readers: bool = True
    """If `True`, all readers will log all the data they collect. If `False`, the readers WON'T log their data at all"""

    @Status
    def foldername(self) -> str:
        """Name of the folder where to save the data at the end of a measurement procedure"""
        return self.dirname

    @Status
    def description(self) -> str:
        """Description to write in the info.json at the end of the procedure"""
        return f"Measurement procedure: {self.name}"

    def __init__(self) -> None:
        """Initialize the procedure and verify that a ``dirname`` is defined.

        Raises:
            TypeError: If the ``dirname`` property is not defined as a ``str``
                on the subclass (checked via ``_check_for_property``).
        """
        self._check_for_property("dirname", str)
        self.data_lock = threading.Lock()
        self._current_data = None
        self.execute_stop_event = CallbackEvent()
        super().__init__()

    @property
    def measurement_data_folder(self) -> str:
        """Returns the path to the file where the measurement is saved

        In simulation mode, if a recording is being read
        (:attr:`RecordingManager.reading_recording_subfolder
        <labpilot.recording_manager.RecordingManager.reading_recording_subfolder>`),
        the folder of the read recording is used; otherwise the folder is
        ``<config.output_dir_data>/<recording_subfolder>``. The folder is
        created if it does not exist.

        Returns:
            str: Path to the folder containing the measurement data file.
        """
        recording_manager = RecordingManager.main()
        if (
            config.simulation
            and recording_manager.reading_recording_subfolder is not None
        ):
            folder = recording_manager.reading_recording_subfolder
        else:
            # folder = os.path.join(config.output_dir_data, self.dirname)
            folder = RecordingManager.main().recording_path
        os.makedirs(folder, exist_ok=True)

        return folder

    @property
    def measurement_data_file(self):
        """Path of the ``measurements.npy`` file where the procedure data is saved.

        Returns:
            str: ``<measurement_data_folder>/measurements.npy``.
        """
        path = os.path.join(self.measurement_data_folder, "measurements.npy")

        return path

    def set_readers(self, readers: List[dr.LiveDataReader]):
        """Bind the application readers to this procedure.

        This method needs to be overriden, because it has an hybrid behavior between DataAnalysis and View. Otherwise, it will use the one from DataAnalysis, which is wrong in general...

        Note:
            It explicitly delegates to :meth:`~labpilot.analysis.View.set_readers`
            instead of the :class:`~labpilot.analysis.DataAnalysis` one, since
            the procedure is a view-like owner of its readers.
        """
        ana.View.set_readers(self, readers)

    def load_components(self):
        """Load the procedure's components and register it in its own analysis chain.

        Ensures that ``self`` is present in ``self.analysis`` (inserted at the
        front), so that the procedure's own plots are refreshed like those of
        any other analysis.
        """
        super().load_components()
        # Ensures that `self` is in `self.analysis`
        if self not in self.analysis:
            self.analysis.insert(0, self)

    def load_plot_data(self):
        """Load previously saved measurement data into the procedure.

        If a ``measurements.npy`` file exists in :attr:`measurement_data_folder`
        (e.g. when replaying a recording in simulation mode), it is loaded into
        ``_current_data`` so that the plots can display it.
        """
        super().load_plot_data()

        # Load the data saved by the measurement procedure
        measurement_file = self.measurement_data_file
        if os.path.exists(measurement_file):
            # Load the data
            data = np.load(measurement_file)

            self._current_data = data

    # @abstractmethod
    def refresh_plots(self):
        """Refresh this procedure's plots and all the plots of its companion analyses.

        All the analyses attached to this view that are NOT this procedure
        itself are refreshed first, then this procedure's own plots are
        refreshed through :meth:`~labpilot.analysis.DataAnalysis.refresh_plots`.
        """
        # Refresh all plots from all analysis that are NOT this current class!
        for analysis in self.analysis:
            if analysis is not self:
                analysis.refresh_plots()
        return super().refresh_plots()

    def get_analysis(self) -> List[ana.DataAnalysis]:
        """Return the list of analyses attached to this view, including this procedure.

        Returns:
            List[DataAnalysis]: The analyses of the view plus ``self`` appended
                at the end.
        """
        l = super().get_analysis()
        l.append(self)
        return l

    def get_parameters(
        self, frame: QWidget, view: ana.View | None
    ) -> List[GUIParameter]:
        """Build the GUI parameters for this procedure.

        In simulation mode there are no parameters (an empty list is returned);
        otherwise the parameters of the underlying
        :class:`~labpilot.analysis.DataAnalysis` and :class:`~labpilot.analysis.View`
        bases are combined with procedure-specific controls:

        - an entry for the output folder name,
        - an entry for the description,
        - a button (labelled with the procedure ``title``) that triggers
          :meth:`execute_procedure`.

        As a side effect, :meth:`find_free_foldername` is called so that the
        folder-name entry never collides with an existing folder.

        Args:
            frame: Parent Qt widget for the generated controls.
            view: The view this procedure belongs to (used by the bases).

        Returns:
            List[GUIParameter]: The GUI parameters of the procedure.
        """
        # Don't have any parameter in simulation mode!
        if config.simulation:
            return []

        self.find_free_foldername()

        parameters = ana.DataAnalysis.get_parameters(self, frame, view)
        parameters += ana.View.get_parameters(self, frame, view)

        parameters.append(
            GUIParameter(
                widget=gui_obj.Entry(frame, label="Folder name:", text=self.foldername)
            )
        )
        parameters.append(
            GUIParameter(
                widget=gui_obj.Entry(frame, label="Description:", text=self.description)
            )
        )
        parameters.append(
            GUIParameter(
                widget=gui_obj.ButtonWidget(
                    frame,
                    text=self.title,
                    action=self.execute_procedure,
                )
            )
        )

        return parameters

    def get_parametrables_deprecated(self) -> List[GUIParametrable]:
        """Deprecated: collect the parametrable objects belonging to this procedure.

        Returns this procedure itself, its readers and its visible graphs as a
        list of :class:`~labpilot.GUI.parameters.GUIParametrable` objects.

        Returns:
            List[GUIParametrable]: The parametrables of the procedure.
        """
        parametrables = super().get_parametrables()

        if self not in parametrables:
            # Add its readers and plots
            parametrables.insert(0, self)
            parametrables += self.readers
            parametrables += [
                graph
                for graph in self.graphs
                if graph.show and isinstance(graph, GUIParametrable)
            ]

        return parametrables

    def execute_procedure(self):
        """Reinitialize all the plots and execute the procedure

        This is the entry point that launches the measurement, typically wired
        to a GUI button (see :meth:`get_parameters`). It:

        1. refuses to run if another procedure is already running,
        2. makes sure the experiment (updates) is running,
        3. starts a recording session via
           :meth:`RecordingManager.start_recording`,
        4. clears the data of all the procedure's readers and plots,
        5. runs :meth:`_treat_procedure` on a background thread.

        Note:
            Only one procedure can run at a time, globally (the running state
            is tracked at class level).
        """
        if MeasurementProcedure.procedure_running:
            logger.error(
                f"A measurement is already in progress. You cannot run a second one at the same time!"
            )
            return

        # Makes sure the experiment is running
        if self.window is not None and not self.window.is_experiment_running.get():
            self.window.clear_all_plots()
            self.window.start_updates(wait_for_start=True)

        # Update all the recording informations
        RecordingManager.main().start_recording(self, self.record_all_readers)
        MeasurementProcedure.procedure_running = True
        MeasurementProcedure.running_procedure = self
        self.execute_stop_event.clear()

        # Clear all the data from the dependent readers
        for reader in self.readers:
            reader.clear()

        # Clear all the plots data
        for plot in self.graphs:
            plot.clear()

        pool = self._treat_procedure()
        MeasurementProcedure.running_threadpool = pool

    @classmethod
    def join(cls):
        """Waits for the currently running procedure to be completed

        Note:
            Since only one procedure can run at a time, this may not correspond to the currently running one!
        """
        if MeasurementProcedure.running_threadpool is not None:
            MeasurementProcedure.running_threadpool.shutdown(wait=True)

    @concurrently
    def _treat_procedure(self, **kwargs):
        """Code that actually executes the procedure

        Runs on a background thread (see :func:`labpilot.utils.concurrently`).
        It executes :meth:`execute`, saves the returned data (unless the
        procedure was stopped), and always ends the recording session via
        :meth:`RecordingManager.end_recording`, finally resetting the
        class-level running state.

        Note:
            This method is decorated with :func:`labpilot.utils.concurrently`,
            so calling it returns the :class:`ThreadPoolExecutor` that runs it.
        """
        save_data = False
        try:
            data = self.execute()

            self.log_data(data)
            # Save the data
            if not self.execute_stop_event.is_set():
                self.save(data)
                save_data = True
        except StopProcedureRequest:
            pass
        except Exception as e:
            logger.error(e)
            traceback.print_exception(e)

        logger.info(f"Measurement Procedure '{self.name}'' Completed!")

        try:
            self.find_free_foldername()
            RecordingManager.main().end_recording(
                self,
                save_data=save_data,
                mainWindow=self.window,
                foldername=self.foldername.get(),
                description=self.description.get(),
            )
            self.find_free_foldername(current_not_free=save_data)
        except Exception as e:
            logger.error(e)
            traceback.print_exception(e)

        MeasurementProcedure.procedure_running = False
        MeasurementProcedure.running_procedure = None
        MeasurementProcedure.running_threadpool = None

    def find_free_foldername(self, current_not_free: bool = False):
        """Find a free foldername if the one given is not free

        A folder name is considered as "free" if there is no folder with that name in the data folder

        Args:
            current_not_free (bool, optional): Set to `True` for the current value of `self.foldername` to be considered as not free
        """
        data_folder = Path(config.output_dir_data)
        i = 1
        name = self.foldername.get()
        current_value = data_folder / name
        while (data_folder / name).exists() or (
            current_not_free and str(current_value) == str(data_folder / name)
        ):
            # Removes the "_xx" pattern from the end of the string
            result = re.sub(r"_\d+$", "", name)

            name = result + f"_{i}"
            i += 1

        self.foldername = name

    def stop(self):
        """Stops the current procedure if it is running

        If you call this method, no data will be saved!

        Note:
            This only sets the stop event; the running ``execute()``
            implementation observes it through the :class:`StopProcedureRequest`
            exception raised by :meth:`log_data`.
        """
        self.execute_stop_event.set()

    def save(self, data: np.ndarray):
        """Saves the data collected during the procedure

        Args:
            data (np.ndarray): The full data array to persist. It is saved as
                is to :attr:`measurement_data_file` (``measurements.npy``).
        """
        path = self.measurement_data_file
        np.save(path, data)

    def log_data(self, data: np.ndarray, progress: int | None = None):
        """Call this method when new data are collected during the procedure. You can pass the entire data set. They will then be available when the plots will be refreshed

        Args:
            data (np.ndarray): Data to log
            progress (int | None): Progress. The maximum progress is the size of `data`. If not given, data will be plotted until the end

        Raises:
            StopProcedureRequest: If :meth:`stop` has been called for this
                procedure (the stop event is set). The exception propagates
                inside the running ``execute()`` implementation, which should
                catch it to perform its own cleanup.
        """
        if self.execute_stop_event.is_set():
            raise StopProcedureRequest(
                f"The procedure `{self.name}` was requested to stop!"
            )
        with self.data_lock:
            if progress is not None:
                self._current_data = data[:, : progress + 1].copy()
            else:
                self._current_data = data.copy()

    def get_procedure_data(self) -> np.ndarray | None:
        """Returns the logged data for the procedure

        Returns:
            np.ndarray | None: A copy of the data logged so far through
                :meth:`log_data`, or ``None`` if no data has been logged yet.
        """
        if self._current_data is not None:
            return self._current_data.copy()
        else:
            return None

    @abstractmethod
    def execute(self) -> np.ndarray:
        """This method implements the core of the procedure.

        You must subclass this method to execute the procedure. It will then be responsible to:
                - Control the setup to make it reach a desired state
                - Wait until that state has been reached
                - Detect that the state has been reached
                - Take the desired measurements
                - Log the current data

        These results will be automatically saved and treated by other methods.

        Note:
                - The plots of the `View` will be updated normally. However, all the data will be reinitialized when starting the procedure. Therefore, data collected by all `LiveDataReader` will be reinitialized
                - This code will be run concurrently on the main thread!

        Returns:
            (np.ndarray) The full data collected by the procedure. They will be saved as is.

        Important:
                - YOU MUST CALL `self.log_data()` TO BE ABLE TO HAVE LIVE UPDATE

            ```python
            def execute(self):
                # initialization
                parameters = ...
                try:
                    for i in range(parameters):
                        # Adjust the setup parameters and wait for stabilization
                        ...

                        # Collect the data
                        data = ...

                        # log the data
                        self.log_data(data)
                except StopProcedureRequest:
                    # The measurement was stopped.
                    # Execute cleaning specific to early stopping
                    ...
                finally:
                    # Cleaning that needs to be executed in all cases
                    ...

                return data
            ```
        """
