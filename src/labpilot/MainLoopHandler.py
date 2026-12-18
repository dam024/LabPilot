"""Application main-loop handlers.

This module defines the handlers that wire a LabPilot project together and
drive its execution. All handlers derive from :class:`AppHandler`, which
implements the common bootstrap sequence:

1. discover every :class:`~labpilot.analysis.View` subclass defined in the
   user's extra-code module (see
   :func:`labpilot._tools.dynamic_imports.get_all_views`),
2. restore the previously active view from the local storage,
3. instantiate the readers required by the views and assign them,
4. start the background threads and run the main loop.

Concrete handlers:

- :class:`MainLoop`: the standard live-acquisition loop (GUI or headless).
- :class:`PlotsGUIMainLoop`: placeholder for a matplotlib-driven GUI loop
  (currently not implemented).
- :class:`PlotGeneration`: batch regeneration of the plots of archived
  measurements, without any acquisition.
- :class:`ScriptingLoopHandler`: headless handler used in scripting mode,
  which also exposes the views to the user script via :meth:`get_view`.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
import queue
from threading import Event, Thread
import time
from typing import Callable, Dict, List, Tuple, Type, TypeGuard
from pathlib import Path
from labpilot.recording_manager import RecordingManager
import numpy as np
import threading
import os

import logging

logger = logging.getLogger(__name__)

import labpilot.data_management.background_thread_save as bgs
from labpilot.data_management.local_storage import LocalStorage
from labpilot.data_management.measurement_information import RecordingInfos
import labpilot.DataReceiver as dr
import labpilot.analysis as ana
import labpilot.measurement_procedure as mp
from labpilot import config, globalState
import labpilot._tools.dynamic_imports as tools


class AppHandler(ABC):
    """Abstract base class for the application main-loop handlers.

    Subclasses must implement :meth:`start_threads` and
    :meth:`launch_main_thread`; :meth:`start` implements the common bootstrap
    sequence (view discovery, active-view restoration, reader wiring) and
    delegates the thread/main-loop specifics to those abstract methods.

    Attributes:
        auto_start_threads: Indicates if the background threads must be started
            automatically by :meth:`start`. Subclasses that do not need the
            acquisition threads (e.g. :class:`PlotGeneration`) set this to
            ``False``.
        exclude_ignored_views: If ``True`` (the default), views marked as
            ignored (``ignore == True``, see
            :class:`labpilot._tools.dynamic_imports.IgnorableClass`) are
            filtered out during view discovery.
        views: List of :class:`~labpilot.analysis.View` instances discovered
            by :meth:`start`.
        active_view: The view currently driving the application.
        readers: List of :class:`~labpilot.DataReceiver.LiveDataReader`
            instances required by the views, assigned by :meth:`view_setup`.
    """

    ## Indicates if the threads must be started automatically
    auto_start_threads: bool = False
    exclude_ignored_views: bool = True

    def __init__(self) -> None:
        """Initialize the handler. Subclasses may override, calling ``super().__init__()``."""
        super().__init__()

        # Ensures initialization of a single Loop Handler
        if RecordingManager.main().app_handler is None:
            RecordingManager.main().app_handler = self
        else:
            raise RuntimeError(
                f"You can instantiate only ONE subclass of `AppHandler`. Existing: '{RecordingManager.main().app_handler.__class__.__name__}'. You are trying to create: '{self.__class__.__name__}'"
            )

    @property
    def has_readers_running(self) -> bool:
        """Returns `True` if at least ONE reader is running"""
        return len([reader for reader in self.readers if reader.is_running]) > 0

    def start(self):
        """Start the main loop for the program

        Performs the full bootstrap sequence:

        1. discovers all :class:`~labpilot.analysis.View` subclasses defined in
           the user's extra-code module (``config.get("GENERAL",
           "extra_code")``), excluding the module that defines the base classes
           and (optionally) the views marked as ignored,
        2. restores the previously active view from the local storage if one was
           saved and still exists, otherwise falls back to the first discovered
           view,
        3. wires the readers through :meth:`view_setup`,
        4. starts the background threads if ``auto_start_threads`` is set,
        5. launches the main loop via :meth:`launch_main_thread` (which blocks
           until the application shuts down).
        """

        # Get all views. By default, takes abstract classes to cause an error in case of something not correctly defined. Excludes the module where all the base classes are defined.

        self.views = tools.get_all_views(
            module_location=config.get("GENERAL", "extra_code"),
            cls_type=ana.View,
            excluded_modules=["labpilot.DataReceiver"],
            exclude_ignored=self.exclude_ignored_views,
        )
        # self.views = list(filter(lambda reader: (not reader.ignore), self.views))
        # Recover active view
        localStorage = LocalStorage.main()
        if localStorage.has_value(self, "active_view"):
            view_name: str = localStorage.get(self, "active_view")
            view = list(filter(lambda view: (view.name == view_name), self.views))
            if len(view) > 0:
                self.active_view = view[0]
            else:
                self.active_view = self.views[0]
        else:
            self.active_view = self.views[0]

        # Add the readers
        self.view_setup()

        if self.auto_start_threads:
            self.start_threads()

        # Launch the main loop
        self.launch_main_thread()

    def view_setup(self):
        """Set up the views so that the readers are handled globally

        Collects the reader dependencies of all the discovered views (and
        verifies that reader names are unique), instantiates one instance of
        each required reader and assigns the shared reader list to every view
        via :meth:`~labpilot.analysis.View.set_readers`.
        """

        # Get the readers dependencies. Additionnally, check that all readers have a unique name
        readers_types = ana.View.get_all_readers_dependencies(self.views)

        # Instantiate
        self.readers = [reader() for reader in readers_types]

        # Assigne readers
        for view in self.views:
            view.set_readers(self.readers)

    @abstractmethod
    def start_threads(self):
        """Start the background threads"""
        pass

    @abstractmethod
    def launch_main_thread(self):
        """Execute the code that will be running on the main thread"""


class MainLoop(AppHandler):
    """Standard live-acquisition main loop.

    Attributes:
        control_plots_animation: Indicates if animations need to be started using
            the standard matplotlib procedure.
        auto_start_threads: Indicates if the background threads must be started
            automatically. Defaults to ``True`` for this handler.
        threads: List of background threads. Reserved for subclasses; currently
            unused by this class.
        events: List of threading events. Reserved for subclasses; currently
            unused by this class.
    """

    ## Indicates if animations needs to be started using the standard matplotlib procedure
    control_plots_animation: bool = True

    ## Indicates if the threads must be started automatically
    auto_start_threads: bool = True

    def __init__(self):
        """Initialize the loop handler with empty thread/event registries (reserved for subclasses)."""
        super().__init__()
        self.threads: List[Thread] = []
        self.events: List[Event] = []

    def select_active_view(self, view: ana.View, adapt_threads: bool = True):
        """Select the active view corresponding to the given view

        Args:
            view: The :class:`~labpilot.analysis.View` to make active.
            adapt_threads: If ``True``, the running reader threads are adjusted
                to the new view via :meth:`regularize_threads`.
        """
        self.active_view = view

        self.reload_readers_data()

        if adapt_threads:
            self.regularize_threads()

    def reload_readers_data(self):
        """Loads the data from the active view.

        Note: The data for unused readers are not cleared! So if a reader already has data, they won't be loaded!
        """

        if (
            config.simulation
            and RecordingManager.reading_recording_subfolder is not None
        ):
            self.active_view.load_plot_data()
            self.active_view.refresh_plots()

    def clear_readers_data(self):
        """Clears the data for all readers

        Note:
            This is a no-op unless the application runs in simulation mode.
        """
        if config.simulation:
            for reader in self.readers:
                reader.clear()

    def regularize_threads(
        self,
        readers: List[dr.LiveDataReader | Type[dr.LiveDataReader]] | None = None,
        wait_for_start: bool = False,
    ):
        """Ensure that all running threads are strickly belonging to the current active view. Starts threads from the active view that are not yet running

        A reader is kept running (or started) when it belongs to the active
        view (or has ``always_running`` set) and, in simulation mode, when it
        is a :class:`~labpilot.DataReceiver.StreamDataReader`, streaming is
        enabled globally (``globalState.stream_values``) and the reader can
        stream data. Readers that no longer qualify are paused.

        Note:
            In simulation mode, non-streamable readers are never started; a
            warning is logged in that case.

        Args:
            readers (List[dr.LiveDataReader | Type[dr.LiveDataReader]] | None, optional): Indicates which readers must be started. This is a strong condition that overcome all others if this parameter is not None
            wait_for_start (bool, optional): If `True`, the current thread will be blocked until the readers have all started
        """
        readers_to_stop: List[dr.LiveDataReader] = []
        readers_to_start: List[dr.LiveDataReader] = []
        for reader in self.readers:
            is_in_reader_list = readers is not None and any(
                element.__class__ is reader.__class__
                if not isinstance(element, type)
                else type(reader) is element
                for element in readers
            )
            # print(readers, reader, is_in_reader_list)
            if (
                readers is None
                and (self.active_view.has_reader(reader) or reader.always_running)
                and (
                    (
                        isinstance(
                            reader, dr.StreamDataReader
                        )  # In simulation, only starts the stream readers
                        and globalState.stream_values  # If we don't stream in simulation mode, we don't start the StreamDataReaders
                        and reader.can_stream_data
                    )
                    or not config.simulation
                )
            ) or is_in_reader_list:
                if not reader.is_running:
                    readers_to_start.append(reader)

            else:
                if config.simulation and not reader.can_stream_data:
                    logger.warning(
                        "Some readers cannot be streamed. Therefore, you should disable the stream feature"
                    )
                if reader.is_running:
                    readers_to_stop.append(reader)

        for reader in readers_to_stop:
            reader.pause()

        for reader in readers_to_start:
            reader.resume()

        if wait_for_start:
            for reader in readers_to_start:
                if reader.status != dr.ReaderStatus.ERROR:
                    logger.debug(
                        f"Waiting on '{reader.__module__}.{reader.__class__}' to start..."
                    )
                    reader.has_started_event.wait()
                    logger.debug(f"'{reader.__module__}.{reader.__class__}' started!")

            for reader in readers_to_stop:
                logger.debug(
                    f"Waiting on '{reader.__module__}.{reader.__class__}' to stop..."
                )
                reader.join()
                logger.debug(f"'{reader.__module__}.{reader.__class__}' stopped!")

    def start_threads(
        self,
        readers: List[dr.LiveDataReader | Type[dr.LiveDataReader]] | None = None,
        wait_for_start: bool = False,
    ):
        """Start the background threads

        Aligns the running readers with the active view (see
        :meth:`regularize_threads`) and starts the global background save
        thread (:class:`labpilot.data_management.background_thread_save.BackgroundSaveThread`).
        """
        # Start all the readers
        self.regularize_threads(readers=readers, wait_for_start=wait_for_start)

        bgs.BackgroundSaveThread.main().start()

        # for reader in self.readers:
        #    reader.resume()

    def stop_threads(self):
        """Stops the background threads running

        Pauses all the readers (and clears their ``always_running`` flag) and
        stops the global background save thread.
        """
        # Stop the threads
        for reader in self.readers:
            reader.pause()
            reader.always_running = False

        bgs.BackgroundSaveThread.main().stop()

    def launch_main_thread(self):
        """Execute the code that will be continuously running on the main thread

        Runs :meth:`main_thread_loop` and, when it returns (or raises), performs
        the full application shutdown in a ``finally`` block:

        1. stops any running measurement procedure and waits for its thread pool,
        2. stops the reader/save threads,
        3. joins the readers' collector threads,
        4. closes the shared PyVISA resource manager,
        5. waits for the background save thread to flush pending writes.
        """
        try:
            self.main_thread_loop()
        finally:
            logger.info("Shuting down...")

            # Quite the measurement procedures
            if mp.MeasurementProcedure.procedure_running:
                running = mp.MeasurementProcedure.running_procedure

                if (
                    running is not None
                    and mp.MeasurementProcedure.running_threadpool is not None
                ):
                    running.stop()
                    mp.MeasurementProcedure.running_threadpool.shutdown(wait=True)
                else:
                    raise RuntimeError(
                        "Running procedure is `None`. This should never happen!"
                    )

            self.stop_threads()

            # Join the threads
            for reader in self.readers:
                if hasattr(reader, "collector") and reader.collector is not None:
                    reader.collector.join()

            logger.info("Shutdown complete")

            # Shutdown the pyvisa ResourceManager
            try:
                import labpilot.visa_instrument

                labpilot.visa_instrument.VisaInstrument._get_main_rm().close()
            except:
                pass

            # Shutdown global background thread
            if bgs.BackgroundSaveThread.main().is_running:
                logger.info("Completing data saving...")

                bgs.BackgroundSaveThread.main().stop()
                bgs.BackgroundSaveThread.main().join()

                logger.info("Data saving completed!")

    @abstractmethod
    def main_thread_loop(self):
        """Code that will execute on the main thread.

        This method is responsible for defining what will happen after everything has been initialized.

        Note:
            When this methods returns, the program will stop. Therefore, it is the responsibility of this method to run the infinite loop
        """


class PlotsGUIMainLoop(MainLoop):
    """Placeholder main loop for a matplotlib-driven GUI.

    Not implemented: the actual plot display must be handled by the plot
    backend (see ``labpilot.plots.matplotlib_backend`` /
    ``labpilot.plots.pyqt_backend``).
    """

    def main_thread_loop(self):
        """Not implemented: raises :class:`NotImplementedError`.

        The actual plot display must be handled by the plot backend.
        """
        raise NotImplementedError(
            "Needs to show the plots. This must be handled by the plot backend"
        )
        i = 0
        while True:
            # Read parameters change
            print("Main thread...")
            time.sleep(1)
            # Apply parameters change
            if i >= 5:
                break
            i += 1

            # Update user interface

            # Restart


class PlotGeneration(AppHandler):
    """Handler for batch regeneration of the plots of archived measurements.

    Instead of acquiring live data, this handler walks through the archived
    measurement folders of an experiment and regenerates all the plots of every
    analysis, saving them to the plots output directory.

    Attributes:
        auto_start_threads: Always ``False`` for this handler: no acquisition
            threads are needed.
    """

    auto_start_threads = False

    def start_threads(self):
        """We do not start the threads...

        No-op: plot generation does not require the acquisition threads.
        """
        pass

    def launch_main_thread(self):
        """Regenerate the plots of all the archived measurements of the experiment.

        For every measurement folder found under
        ``<config.data_analysis_folder>/<config.experiment_name>``:

        1. load the recording metadata (:class:`RecordingInfos`),
        2. load each reader's archived data from the folder,
        3. refresh every analysis exactly once (analyses shared between views
           are detected by class name),
        4. save all the generated plots (plus any extra plots produced by
           :meth:`~labpilot.analysis.DataAnalysis.plot_generation`) into
           ``<config.output_dir_plots>/<experiment_name>/<measurement_folder>``.

        Note:
            All the views' parametrables are set up first so that every binding
            is initialized before the data is loaded.
        """
        # Setup the parametrables to guarantee all the bindings were initialized
        for view in self.views:
            for param in view.get_parametrables():
                param._setup(window=None)

        experiment_folder = os.path.join(
            config.get("GENERAL", "data_analysis_folder"), config.experiment_name
        )

        for measurements_folder in os.listdir(experiment_folder):
            if not os.path.isdir(os.path.join(experiment_folder, measurements_folder)):
                continue
            # measurements_folder = "29-04-2026_LIGENTEC_OFDR_CHIP_ALIGNED"
            output_folder = os.path.join(
                config.output_dir_plots, config.experiment_name, measurements_folder
            )
            os.makedirs(output_folder, exist_ok=True)

            path = os.path.join(
                experiment_folder,
                measurements_folder,
            )
            measurement_infos = RecordingInfos()
            measurement_infos.load(path)

            # For each reader, load all the data
            for reader in self.readers:
                reader.load_data(path)

            # Generates all the plots for all analysis
            done_analysis: Dict[str, bool] = {}
            for view in self.views:
                for analysis in view.analysis:
                    if analysis.__class__.__name__ in done_analysis:
                        continue
                    else:
                        done_analysis[analysis.__class__.__name__] = True
                    for plot in analysis.graphs:
                        plot.show = True
                        plot.init_plots()

                    analysis.refresh_plots()
                    extra_plots = analysis.plot_generation(measurement_infos)

                    for plot in analysis.graphs + extra_plots:
                        plot.save(output_folder)

        return super().launch_main_thread()
