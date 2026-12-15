import os
import queue
import time
import unittest
import shutil
from typing import Any, Callable, Dict, List, Tuple
from pathlib import Path
import threading
from functools import wraps
import colorama

import labpilot
import logging

from labpilot.data_management.background_thread_save import BackgroundSaveThread
from labpilot.data_management.database_manager import DB

logger = logging.getLogger(labpilot.__name__ + "." + __name__)

import labpilot._tools.thread_safety as thread_safety

from labpilot import config
from labpilot.GUI.binding import BindingSupport
from labpilot.data_management.local_storage import LocalStorage
from labpilot.recording_manager import RecordingManager


RUN_TWICE_ATTRIBUTE = "__run_in_main_and_background_thead__"

_BACKGROUND_EXECUTION = "_background_test_execution"


class UpdatableConfigTest(unittest.TestCase):
    """Test case for managing and resetting updatable configuration settings.

    This test class provides utilities for testing configuration-dependent behavior
    by allowing temporary configuration changes and automatic cleanup after tests.
    """

    def setUp(self) -> None:
        """Initialize test configuration state before each test method.

        Sets up an empty config history and ensures simulation mode is disabled.

        Returns:
            None
        """
        # Register the cleanups. They are executed AFTER the tearDown(). These methods will ensure proper reset of global states of the application
        self.addCleanup(self._reset_config)
        self.addCleanup(self._reset_bindings)
        self.addCleanup(self._reset_recording_manager)
        self.addCleanup(self._reset_background_save_thread)

        # Create local storage path
        path = Path(config.get("GENERAL", "local_storage_path"))
        path.mkdir(parents=True, exist_ok=True)

        # print(self.__class__.__name__)
        self.assertEqual(
            len(logger.handlers),
            0,
            f"All log handlers must be deleted for this!!! {logger.handlers}",
        )
        self.config: List[Tuple[str, str, str]] = []
        self.assertFalse(config.simulation)
        self.assertFalse(config.use_gui)
        return super().setUp()

    def config_set(self, section: str, option: str, value: str) -> None:
        """Records and applies a configuration change for testing purposes.

        Stores the original value of the configuration option before changing it,
        allowing for proper rollback in tearDown.

        Args:
            section: Configuration section name (e.g., "GENERAL")
            option: Configuration option name within the section
            value: New value to set for the option
        """
        val = config.get(section, option)
        self.config.append((section, option, val))
        config.set(section, option, value)

    def _reset_config(self):
        """Resets the configuration that may have been modified for the test purposes"""
        # Reset the config
        for section, option, value in self.config:
            config.set(section, option, value)

    def _reset_recording_manager(self):
        """Reset the Recording Manager state"""
        RecordingManager._main = None

    def _reset_background_save_thread(self):
        """Reset the Background Save Thread state"""
        BackgroundSaveThread._main = None

    def tearDown(self) -> None:
        """Clean up configuration and resources after each test method.

        Restores configuration to original state, clears bindings, and removes
        temporary data directories created during testing.

        Returns:
            None
        """
        # Stops the background thread if it is running
        if BackgroundSaveThread.main().is_running:
            BackgroundSaveThread.main().stop()
            BackgroundSaveThread.main().save_queue = queue.Queue()
            BackgroundSaveThread.main().join(timeout=5.0)
            self.assertFalse(
                BackgroundSaveThread.main().is_running,
                f"The Background thread is still running. Have you stopped all threads? ",
            )

        # Execute code that was supposed to be executed on the main thread
        # self.assertFalse(self.has_thread_jobs())
        self.main_thread_execute()

        # Clean the output directory
        data_path = Path(config.output_dir)
        if data_path.exists():
            shutil.rmtree(data_path)

        # Delete local storage
        path = config.get("GENERAL", "local_storage_path")
        if path is not None and Path(path).exists():
            # Close the database
            db = LocalStorage.main()
            db.__del__()
            del db
            shutil.rmtree(Path(path))

        # Assertion
        self.assertFalse(config.simulation)
        self.assertFalse(config.use_gui)

        return super().tearDown()

    def _reset_bindings(self) -> None:
        """Resets all the `BindingSupport` instances.

        In the normal phase of the program, the Bindings live always and should never be reset.
        For the tests, since they need to be independent, this method resets the variables to prevent
        contamination between tests.

        Returns:
            None
        """
        # Reset the Bindings...
        for bindingInstance in BindingSupport.parametrables.values():
            if bindingInstance.__binding_instantiated__:
                bindingInstance.__binding_instantiated__ = False
                for _, binding in bindingInstance._bindings.items():
                    if hasattr(binding, "_variable"):
                        del binding._variable

            # Clean up any remaining state
            if bindingInstance.__main_instance__ is not None:
                bindingInstance.__main_instance__ = None
            self.assertIsNone(bindingInstance.__main_instance__)

        BindingSupport.parametrables.clear()

    ## Mark: Thread management functions specific for tests
    @classmethod
    def main_thread_execute(cls):
        """Executes all the methods that were called from the main thread to be executed on the main thread"""
        assert isinstance(
            thread_safety._executor, thread_safety.TestThreadExecutor
        ), f"Obtained class: {thread_safety._executor}"

        thread_safety._executor.main_thread_execute()

    def has_thread_jobs(self) -> bool:
        """Returns a boolean indicating if one or multiple methods need to be executed on the main thread"""
        assert isinstance(thread_safety._executor, thread_safety.TestThreadExecutor)

        return thread_safety._executor.has_main_thread_func()

    def run(self, result=None):
        """Support for the `@thread_safety_test` decorator: it will execute the test method both in the background thread and in the main thread"""
        test_method = getattr(self, self._testMethodName)
        test_method = getattr(test_method, "__func__", test_method)

        # Preserve standard unittest behavior for other tests.
        if not getattr(test_method, RUN_TWICE_ATTRIBUTE, False):
            return super().run(result)

        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("Tests must be started from the main thread.")

        if result is None:
            result = self.defaultTestResult()

        # First execution: complete lifecycle on the main thread.
        super().run(result)

        # Second execution: a fresh TestCase instance.
        second_case = type(self)(self._testMethodName)
        setattr(second_case, _BACKGROUND_EXECUTION, True)

        # The complete lifecycle still runs on the main thread.
        unittest.TestCase.run(second_case, result)

        return result

    def shortDescription(self):
        """Add a colored marker for method executed in the background thread with the `@thread_safety_test` decorator"""
        description = super().shortDescription()

        if getattr(self, _BACKGROUND_EXECUTION, False):
            marker = f"{colorama.Fore.RED}[BACKGROUND THREAD]{colorama.Fore.RESET}"
            return f"{marker} {description}" if description else marker

        return description


def thread_safety_test(timeout: float | None = None):
    def decorator(test_method):
        """Decorator to make the test be executed twice"""

        @wraps(test_method)
        def wrapper(self: UpdatableConfigTest, *args, **kwargs):
            # First execution: call the method normally.
            if not getattr(self, _BACKGROUND_EXECUTION, False):
                return test_method(self, *args, **kwargs)

            # Second execution: call only the test method in a worker thread.
            outcome = {}

            done = threading.Event()

            def target():
                try:
                    outcome["result"] = test_method(self, *args, **kwargs)
                except BaseException as exc:
                    outcome["exception"] = (exc, exc.__traceback__)
                finally:
                    done.set()

            thread = threading.Thread(
                target=target,
                name=f"{test_method.__name__}-background",
            )
            start_time = time.perf_counter()
            thread.start()
            while thread.is_alive() and (
                timeout is None or time.perf_counter() <= start_time + timeout
            ):
                self.main_thread_execute()
                time.sleep(
                    0.01
                )  # Wait 10ms to simulate slow main thread (and avoid immediate execution, so that we have true asynchronous behavior!)

            self.assertTrue(done.is_set(), "Worker thread did not finish in time")
            thread.join(timeout=timeout)
            self.assertFalse(
                thread.is_alive(), "Worker thread is still alive after join timeout"
            )

            if "exception" in outcome:
                exc, traceback = outcome["exception"]
                raise exc.with_traceback(traceback)

            return outcome.get("result")

        setattr(wrapper, RUN_TWICE_ATTRIBUTE, True)
        return wrapper

    return decorator


def simulation(func):
    """Decorator to mark test functions for simulation mode execution.

    Wraps a test function to temporarily enable simulation mode during execution,
    then restores the original state afterwards.

    Args:
        func: The test function to wrap

    Returns:
        Callable: The wrapped function with simulation mode handling
    """

    def wrapper(*args, **kwargs):
        # Set simulation
        config.simulation = True
        # Execute the test
        try:
            func(*args, **kwargs)
        finally:
            # Set back the simulation
            config.simulation = False  # val

    return wrapper


def use_gui(func):
    """Decorator to mark test functions for GUI mode execution. It will adapt the configuration for this purpose

    Wraps a test function to temporarily enable GUI mode during execution,
    then restores the original state afterwards.

    Args:
        func: The test function to wrap

    Returns:
        Callable: The wrapped function with gui mode handling
    """

    def wrapper(*args, **kwargs):
        # Set GUI
        config.use_gui = True
        # Execute the test
        try:
            func(*args, **kwargs)
        finally:
            # Set back the GUI
            config.use_gui = False

    return wrapper
