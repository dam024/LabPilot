from __future__ import annotations
from abc import ABC, abstractmethod
import queue
from threading import Event, Thread
import time
from typing import Dict, List, Tuple, Type, TypeGuard
from pathlib import Path
from labpilot.recording_manager import RecordingManager
import numpy as np
import threading
import os

import logging

logger = logging.getLogger(__name__)

import labpilot.data_management.background_thread_save as bgs
from labpilot.data_management.local_storage import LocalStorage
import labpilot.DataReceiver as dr
import labpilot.analysis as ana
import labpilot.measurement_procedure as mp
from labpilot import config, globalState
import labpilot._tools.dynamic_imports as tools
import labpilot._tools.utility_classes as uc


class AppHandler(ABC):
    ## Indicates if the threads must be started automatically
    auto_start_threads: bool = False
    exclude_ignored_views: bool = True

    def __init__(self) -> None:
        super().__init__()

    @property
    def has_readers_running(self) -> bool:
        """Returns `True` if at least ONE reader is running"""
        return len([reader for reader in self.readers if reader.is_running]) > 0

    def start(self):
        """Start the main loop for the program"""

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
        """Set up the views so that the readers are handled globally"""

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
    ## Indicates if animations needs to be started using the standard matplotlib procedure
    control_plots_animation: bool = True

    ## Indicates if the threads must be started automatically
    auto_start_threads: bool = True

    def __init__(self):
        self.threads: List[Thread] = []
        self.events: List[Event] = []

    def select_active_view(self, view: ana.View, adapt_threads: bool = True):
        """Select the active view corresponding to the given index"""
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
        """Clears the data for all readers"""
        if config.simulation:
            for reader in self.readers:
                reader.clear()

    def regularize_threads(self):
        """Ensure that all running threads are strickly belonging to the current active view. Starts threads from the active view that are not yet running"""
        readers_to_stop: List[dr.LiveDataReader] = []
        readers_to_start: List[dr.LiveDataReader] = []
        for reader in self.readers:
            if (self.active_view.has_reader(reader) or reader.always_running) and (
                (
                    isinstance(
                        reader, dr.StreamDataReader
                    )  # In simulation, only starts the stream readers
                    and globalState.stream_values  # If we don't stream in simulation mode, we don't start the StreamDataReaders
                    and reader.can_stream_data
                )
                or not config.simulation
            ):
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

    def start_threads(self):
        """Start the background threads"""
        # Start all the readers
        self.regularize_threads()

        bgs.BackgroundSaveThread.main().start()

        # for reader in self.readers:
        #    reader.resume()

    def stop_threads(self):
        """Stops the background threads running"""
        # Stop the threads
        for reader in self.readers:
            reader.pause()
            reader.always_running = False

        bgs.BackgroundSaveThread.main().stop()

    def launch_main_thread(self):
        """Execute the code that will be continuously running on the main thread"""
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
    def main_thread_loop(self):
        # plt.show(block=False)
        # plt.show()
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
    auto_start_threads = False

    def start_threads(self):
        """We do not start the threads..."""
        pass

    def launch_main_thread(self):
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
            measurement_infos = MeasurementInfos()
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


class ViewNotFoundError(Exception):
    pass


class ScriptingLoopHandler(AppHandler, uc.GlobalUniqueInstance):
    auto_start_threads = False
    exclude_ignored_views = False  # Take ignored views in the list

    def start_threads(self):
        # We don't need the threads in this mode
        pass

    def launch_main_thread(self):
        # Loads the plots with matplotlib
        for view in self.views:
            for plot in view.all_graphs:
                plot.init_plots()

    def get_view[T: ana.View](self, type: Type[T]) -> T:
        for view in self.views:
            if isinstance(view, type):
                return view

        raise ViewNotFoundError(
            f"The view of type {type.__name__} has not been registered! "
        )
