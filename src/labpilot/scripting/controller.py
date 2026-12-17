"""Control interface used to drive the LabPilot application from a script.

This module defines :class:`Controller`, the object handed to a user's
"control thread" function by
:func:`~labpilot.scripting.data_access.begin_scripting_with`. It exposes the
elements needed to automate a full experiment programmatically:

* starting and stopping the experiment (acquisition threads),
* starting and stopping data recordings,
* selecting the active view.

See also:
    :mod:`labpilot.scripting.data_access` for the entry point
    (:func:`~labpilot.scripting.data_access.begin_scripting_with`) and the
    ``get_reader``/``get_view`` accessors, and the example script
    ``src/scripting_example.py`` for a complete usage tutorial.
"""
from pathlib import Path
import threading
from typing import List, Type

from PySide6.QtWidgets import QPushButton
from labpilot.DataReceiver import LiveDataReader
import labpilot._tools.utility_classes as uc
from labpilot.GUI.mainGUI import MainWindow
from labpilot.analysis import View
import labpilot.measurement_procedure as mp
from labpilot.recording_manager import RecordingManager
from labpilot import config
import labpilot._tools.thread_safety


class Controller:

    """Scripting control interface for a running LabPilot application.

    A ``Controller`` wraps the application window and offers a small, stable
    API for user scripts: start/stop the experiment, start/stop recordings and
    change the active view. All of its methods are safe to call from the
    control thread, which runs in a background thread while the GUI stays
    responsive.

    Do not instantiate this class yourself: it is created by
    :class:`~labpilot.scripting.scripting_loop_handler.ScriptingLoopHandler`
    and passed to your ``control_thread`` function by
    :func:`~labpilot.scripting.data_access.begin_scripting_with`.

    Attributes:
        window (MainWindow): The application main window being controlled.
    """

    def __init__(
        self,
        window: MainWindow,
        stop_event: labpilot._tools.thread_safety.CallbackEvent,
    ) -> None:
        """Create a controller bound to a running application window.

        Args:
            window (MainWindow): The application main window to control.
        """
        self.window = window
        self.stop_event = stop_event
        super().__init__()

    @property
    def readers(self):
        """Readers defined in the application. Note: not all readers will necessarily be physically usable. It depends on the physical connections of the devices."""
        return self.window.mainGuiLoop.readers

    @property
    def mainLoop(self):
        """The application's main loop handler driving acquisition and recording."""
        return self.window.mainGuiLoop

    def start_experiment(
        self, readers: List[LiveDataReader | Type[LiveDataReader]] | None = None
    ):
        """Starts the readers associated with the current view

        Note:
            This method hangs until all readers have executed their `on_start()` method. This intended behavior prevents race conditions and ensures all readers have properly started before you can execute any other action

        Args:
            readers (List[LiveDataReader] | None, optional): List of readers to start. If not registered, the readers used in the selected view will be automatically started.
        """
        ## TODO: Allow to control which readers need to be run. This allow for a very thin control of which data are recorded
        if not self.window.is_experiment_running.get():
            self.window.clear_all_plots()
            self.window.start_updates(readers=readers, wait_for_start=True)
        self.can_stop()

    def start_recording(
        self, readers: List[LiveDataReader | Type[LiveDataReader]] | None = None
    ):
        """Start a data recording session.

        If the experiment is not running yet, it is started automatically (see
        :meth:`start_experiment`). If ``readers`` is given while the experiment
        is already running, the running readers are replaced: the new readers are
        activated first, and recording starts once all of them are ready.

        Args:
            readers (List[LiveDataReader | Type[LiveDataReader]] | None, optional): List of readers to record data from. These readers will be activated first and recording will start after all of them have been activated. Set to `None` to keep the currently running readers active.
        """
        activate_view = self.window.active_view

        # If this is a MeasurementProcedure, starts the procedure
        if not self.window.is_experiment_running.get():
            self.start_experiment(readers=readers)
        elif readers is not None:
            self.window.mainGuiLoop.regularize_threads(
                readers=readers, wait_for_start=True
            )

        RecordingManager.main().start_recording(self)
        self.can_stop()

    def stop_experiment(self):
        """Stops the experiment (all acquisition threads).

        Note:
            This method waits until all readers have been stopped before returning.

        Raises:
            RuntimeError: If a :class:`~labpilot.measurement_procedure.MeasurementProcedure`
                is running. Stop it first with ``<your procedure>.stop()``
                followed by ``<your procedure>.join()``.
        """
        if self.window.is_experiment_running.get():
            # Stops a potentially running Measurement Procedure
            if (
                mp.MeasurementProcedure.procedure_running
                and mp.MeasurementProcedure.running_procedure is not None
            ):
                raise RuntimeError(
                    "A measurement Procedure is running. Please, stop it first using `<your procedure>.stop()\n<your procedure>.join()`"
                )

            self.window.stop_updates()
            # Wait for all readers to stop
            for reader in self.readers:
                reader.join()

        self.can_stop()

    def stop_recording(self, foldername: str, description: str):
        """Stops the current recording and saves the data to disk.

        Args:
            foldername (str): Name of the folder. The data will be stored in the folder defined in `config.output_dir_data`/foldername
            description (str): Description for the measurement to save in the info.json file

        Raises:
            RuntimeError: If a :class:`~labpilot.measurement_procedure.MeasurementProcedure`
                is running. Stop it first with ``<your procedure>.stop()``
                followed by ``<your procedure>.join()``.
        """
        # If we have a measurement procedure, then force quit it
        if (
            mp.MeasurementProcedure.procedure_running
            and mp.MeasurementProcedure.running_procedure is not None
        ):
            raise RuntimeError(
                f"A measurement procedure is running: {mp.MeasurementProcedure.running_procedure}. You cannot stop the recording! Please, use `<your procedure>.stop()\n<your procedure>.join()`"
            )

        else:
            RecordingManager.main().end_recording(
                self,
                save_data=True,
                mainWindow=None,  # self.window,
                foldername=foldername,
                description=description,
            )

        self.can_stop()

    def set_active_view(self, view: View | Type[View]):
        """Select the view displayed by the GUI while the script runs.

        This only affects the GUI: it lets you visually monitor an automated run.
        Views can be passed either as an instance or as the class itself.

        Args:
            view (View | Type[View]): The view (or view class) to display.
        """
        self.window.active_view_name = view.name
        self.can_stop()

    def can_stop(self):
        """Indicates that the control loop can stop here if necessary"""
        if self.stop_event.is_set():
            # If anything is still running, stops everything, because it will hang the shutdown until everything has completed
            if self.window.is_experiment_running.get():
                if (
                    mp.MeasurementProcedure.procedure_running
                    and mp.MeasurementProcedure.running_procedure is not None
                ):
                    mp.MeasurementProcedure.running_procedure.stop()
                    mp.MeasurementProcedure.running_procedure.join()

                self.stop_experiment()

            raise mp.StopProcedureRequest()

    def sleep(self, timeout: float):
        """Sleeps for a given amount of time without blocking the main thread"""
        self.stop_event.wait(timeout=timeout)
