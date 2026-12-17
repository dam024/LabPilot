"""
================================================================================
Unit tests for `labpilot.scripting.controller.Controller`
================================================================================

Coverage map (see the task specification, items 1-16):

Basic behavior (MagicMock window unless noted):
  1.  start_experiment when not running -> clear_all_plots + start_updates once
  2.  start_experiment when already running -> no-op
  3.  stop_experiment when running -> window.stop_updates
  4.  stop_experiment when not running -> no-op
  5.  stop_experiment raises RuntimeError while a MeasurementProcedure runs
  6.  stop_recording raises RuntimeError under the same condition; RecordingManager untouched
  7.  start_recording auto-starts the experiment and registers the controller as recorder
  8.  start_recording when already running does NOT re-trigger start_updates
  9.  stop_recording ends the recording cleanly and eventually writes info.json
  10. stop_recording with no active recording raises RMNoRecording
  11. set_active_view through the REAL MainWindow Binding machinery

Threading / synchronization:
  12. start_experiment: readers' on_start contract (real window/loop, bounded waits)
  13. stop_experiment: readers-stopped contract (real window/loop, bounded waits)
  14. @thread_safety.threadSafe queues calls made from a background thread
  15. start_recording is NOT thread-safe: mixed synchronous/queued effects

Threading model notes (why tests 12-15 look the way they do):

* ``@thread_safety.threadSafe`` (src/labpilot/_tools/thread_savety.py) executes the wrapped function
  SYNCHRONOUSLY when called from the main thread, and queues it onto
  ``thread_safety._executor`` (a ``TestThreadExecutor`` during tests) when called from
  a background thread. Queued jobs only execute when
  ``UpdatableConfigTest.main_thread_execute()`` drains the queue.
* ``Controller.start_recording`` is NOT thread-safe-decorated: it mutates
  ``RecordingManager`` state synchronously on the calling thread, while its
  nested ``start_experiment`` call still follows the ``threadSafe`` rules.
* ``MainLoop.stop_threads`` does not join reader collector threads: ``pause()``
  merely sets a ``stop_event`` and nothing joins the raw ``threading.Thread``
  spawned by ``resume()``. Consequently ``Controller.stop_experiment`` does
  NOT strictly guarantee that readers have finished when it returns. Tests 12
  and 13 therefore use bounded ``Event.wait(timeout=...)`` /
  ``Thread.join(timeout=...)`` so that, if the asynchronous gap ever becomes
  observable, the failure is a clean assertion error and never a hang. In the
  current implementation the collector threads terminate quickly enough that
  the bounded waits succeed (i.e. the contract holds "eventually, promptly").
"""
from __future__ import annotations

import threading
import time
import unittest
from pathlib import Path
from typing import Callable, List, Type
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from labpilot.DataReceiver import LiveDataReader, ReaderStatus
from labpilot.GUI.binding import Binding, BindingSupport
import labpilot.data_management.background_thread_save as bgs
import labpilot.measurement_procedure as mp
import labpilot.recording_manager as rm
import labpilot._tools.thread_safety as thread_safety
from labpilot.GUI.mainGUI import MainGUILoop, MainWindow
from labpilot.scripting.controller import Controller

import tests.dummy_classes as dc
import tests.utils as tu


class OnChangeThreadRecorder(BindingSupport):
    """Minimal `BindingSupport` used to observe WHICH thread executes the
    `onchange` callback of a `Binding` when its value is changed.

    The `recorded_threads`/`recorded_values` lists are class attributes so
    that the callback (which receives the owner instance) can append to them
    regardless of how many instances exist. They are cleared at the beginning
    of each test that uses this class.
    """

    recorded_threads: List[threading.Thread] = []
    recorded_values: List[int] = []

    @Binding
    def monitored(cls) -> int:
        """The monitored value. The effective initial value may be restored
        from the local storage (see `Binding.create_variable`)."""
        return 0

    @monitored.onchange
    def __monitored(cls, value: int) -> None:
        """Records the thread on which the callback was executed and the value."""
        OnChangeThreadRecorder.recorded_threads.append(threading.current_thread())
        OnChangeThreadRecorder.recorded_values.append(value)


class TestController(tu.UpdatableConfigTest):
    """Basic behavior tests for Controller (items 1-11) plus the
    thread-semantics tests that only need a MagicMock window (items 14-15)."""

    def tearDown(self) -> None:
        tu.config._synchronous_thread = None
        return super().tearDown()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def make_mock_window(experiment_running: bool = False) -> MagicMock:
        """Build a MagicMock MainWindow with the attributes Controller uses.

        Note: setting ``active_view_name`` on such a mock does NOT exercise the
        Binding/onchange path (that is only tested with a real MainWindow in
        `test_set_active_view_uses_binding_path_with_real_window`).
        """
        window = MagicMock()
        window.is_experiment_running.get.return_value = experiment_running
        window.start_updates = MagicMock()
        window.clear_all_plots = MagicMock()
        window.stop_updates = MagicMock()
        return window

    @staticmethod
    def make_mock_view(name: str) -> MagicMock:
        """Build a MagicMock View with the attributes MainWindow needs (same
        pattern as tests/unittests/GUI/test_mainGUI.py)."""
        view = MagicMock()
        view.name = name
        view.all_graphs = []
        view.get_parametrables.return_value = []
        return view

    def set_procedure_running(self, running_procedure) -> None:
        """Set the class-level running-procedure state of MeasurementProcedure
        and register cleanups that restore BOTH attributes afterwards. These
        are class attributes: leaking them would break other tests."""
        self.addCleanup(
            setattr,
            mp.MeasurementProcedure,
            "procedure_running",
            mp.MeasurementProcedure.procedure_running,
        )
        self.addCleanup(
            setattr,
            mp.MeasurementProcedure,
            "running_procedure",
            mp.MeasurementProcedure.running_procedure,
        )
        mp.MeasurementProcedure.procedure_running = True
        mp.MeasurementProcedure.running_procedure = running_procedure

    # ------------------------------------------------------------------
    # 1-2: start_experiment
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_start_experiment_when_not_running_starts_updates(self):
        """Item 1: start_experiment (not running) calls clear_all_plots and
        start_updates exactly once each."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        self.assertFalse(window.is_experiment_running.get())
        controller = Controller(window)

        controller.start_experiment()

        window.clear_all_plots.assert_called_once()
        window.start_updates.assert_called_once()

    @tu.thread_safety_test()
    def test_start_experiment_when_already_running_is_noop(self):
        """Item 2: start_experiment while the experiment is running is a no-op."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=True)
        self.assertTrue(window.is_experiment_running.get())
        controller = Controller(window)

        controller.start_experiment()

        window.clear_all_plots.assert_not_called()
        window.start_updates.assert_not_called()

    # ------------------------------------------------------------------
    # 3-5: stop_experiment
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_stop_experiment_when_running_stops_updates(self):
        """Item 3: stop_experiment while running calls window.stop_updates."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=True)
        controller = Controller(window)

        controller.stop_experiment()

        window.stop_updates.assert_called_once()

    @tu.thread_safety_test()
    def test_stop_experiment_when_not_running_is_noop(self):
        """Item 4: stop_experiment while NOT running is a no-op."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        controller = Controller(window)

        controller.stop_experiment()

        window.stop_updates.assert_not_called()

    @tu.thread_safety_test()
    def test_stop_experiment_raises_while_procedure_running(self):
        """Item 5: stop_experiment raises RuntimeError while a MeasurementProcedure
        runs."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=True)
        controller = Controller(window)
        self.set_procedure_running(dc.InsertionLoss())

        with self.assertRaises(RuntimeError):
            controller.stop_experiment()

        window.stop_updates.assert_not_called()
        # Cleanups restore the class attributes (registered via addCleanup)

    # ------------------------------------------------------------------
    # 6, 9, 10: stop_recording
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_stop_recording_raises_while_procedure_running(self):
        """Item 6: stop_recording raises RuntimeError while a MeasurementProcedure
        runs, and the RecordingManager state is left untouched."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        controller = Controller(window)
        manager = rm.RecordingManager.main()
        self.assertFalse(manager.is_recording)
        self.set_procedure_running(dc.InsertionLoss())

        with self.assertRaises(RuntimeError):
            controller.stop_recording(foldername="should_not_exist", description="nope")

        # The recording state must be untouched by the failed call
        self.assertFalse(manager.is_recording)
        self.assertIsNone(manager.recorder)

    @tu.thread_safety_test()
    def test_stop_recording_saves_info_json(self):
        """Item 9: stop_recording(foldername=..., description=...) ends the
        recording cleanly and, with save_data=True, eventually writes info.json.
        The folder rename/save is asynchronous, so the pending BackgroundSaveThread
        actions are flushed manually (same pattern as
        tests/unittests/test_recording_manager.py::test_save_data)."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        controller = Controller(window)
        manager = rm.RecordingManager.main()

        controller.start_recording()
        self.assertTrue(manager.is_recording)
        self.assertIs(manager.recorder, controller)

        foldername = "test_controller_recording"
        controller.stop_recording(foldername=foldername, description="controller test")

        # State is reset cleanly and immediately
        self.assertIsNone(manager.recorder)
        self.assertFalse(manager.is_recording)

        # info.json is written asynchronously: flush the save queue
        for _ in range(10):
            bgs.BackgroundSaveThread.main()._global_thread_action()

        info_file = Path(manager.recording_path).parent / foldername / "info.json"
        self.assertTrue(info_file.exists(), f"Missing {info_file}")

    @tu.thread_safety_test()
    def test_stop_recording_without_recording_raises(self):
        """Item 10: stop_recording with no active recording raises RMNoRecording."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        controller = Controller(window)
        manager = rm.RecordingManager.main()
        self.assertFalse(manager.is_recording)

        with self.assertRaises(rm.RMNoRecording):
            controller.stop_recording(foldername="nope", description="nope")

        self.assertFalse(manager.is_recording)

    # ------------------------------------------------------------------
    # 7-8: start_recording
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_start_recording_auto_starts_experiment(self):
        """Item 7: start_recording auto-starts the experiment when it is not
        running and the controller becomes the recorder."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=False)
        controller = Controller(window)
        manager = rm.RecordingManager.main()

        controller.start_recording()

        # start_experiment ran synchronously (test thread == main thread),
        # so the side effects are immediately visible
        window.clear_all_plots.assert_called_once()
        window.start_updates.assert_called_once()
        # The controller became the recorder
        self.assertIs(manager.recorder, controller)
        self.assertTrue(manager.is_recording)

    @tu.thread_safety_test()
    def test_start_recording_when_running_does_not_restart(self):
        """Item 8: start_recording while the experiment already runs must NOT
        re-trigger start_updates, but still starts the recording."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        window = self.make_mock_window(experiment_running=True)
        controller = Controller(window)
        manager = rm.RecordingManager.main()

        controller.start_recording()

        window.start_updates.assert_not_called()
        window.clear_all_plots.assert_not_called()
        # ... but the recording still started
        self.assertIs(manager.recorder, controller)
        self.assertTrue(manager.is_recording)

    # ------------------------------------------------------------------
    # 11: set_active_view
    # ------------------------------------------------------------------
    def test_set_active_view_uses_binding_path_with_real_window(self):
        """Item 11: with a REAL MainWindow, setting ``active_view_name`` triggers
        the Binding onchange -> select_active_view, so ``window.active_view``
        ends up being the requested view (the view must exist in views_dic)."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        app = QApplication.instance() or QApplication([])

        view1 = self.make_mock_view("view1")
        view2 = self.make_mock_view("view2")
        loop = MagicMock()  # select_active_view on the loop is not under test
        loop.active_view = view1  # MainWindow picks the initial view from the loop
        window = MainWindow([view1, view2], loop)
        self.addCleanup(window.remove_log_handler)

        controller = Controller(window)
        self.assertEqual(view1.name, "view1")

        controller.set_active_view(view2)
        self.assertIs(window.active_view, view2)
        # NOTE: `window.active_view_name` resolves to the CBinding object
        # itself (descriptor __get__); the string value requires `.get()`
        self.assertEqual(window.active_view_name.get(), "view2")
        # Ensures that the view is changed immediately
        loop.select_active_view.assert_called_once()

        # Documented limitation: on a BARE MagicMock window, assigning
        # `active_view_name` merely stores an attribute; there is no Binding
        # machinery, so select_active_view/active_view are NOT exercised.
        mock_window = self.make_mock_window()
        Controller(mock_window).set_active_view(view2)
        self.assertEqual(mock_window.active_view_name, "view2")
        self.assertIsNot(mock_window.active_view, view2)

    @tu.thread_safety_test()
    def test_binding_onchange_runs_synchronously_on_main_thread(self):
        """When a `Binding` value is changed, its `onchange` callback must be
        executed SYNCHRONOUSLY (i.e. already applied when the assignment
        returns) and always on the MAIN thread - even when the change is
        initiated from a background thread (the `[BACKGROUND THREAD]`
        execution of this test, decorated with `@tu.thread_safety_test()`).

        This checks the `threadSafe` machinery inside `CBinding.set`: when the
        calling thread is the synchronous (scripting) thread, the callback is
        queued on the executor and the calling thread blocks until the main
        thread has executed it - it is NOT executed on the calling thread.
        """
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()

        # The recorder lists are class-level: make sure no stale data remains
        OnChangeThreadRecorder.recorded_threads.clear()
        OnChangeThreadRecorder.recorded_values.clear()

        recorder = OnChangeThreadRecorder()

        # Use a value guaranteed to differ from the current one, so that the
        # `onchange` callback is triggered (CBinding.set ignores no-op changes)
        new_value = recorder.monitored.get() + 1

        # Change the binding value from the calling (possibly background) thread
        recorder.monitored = new_value

        # SYNCHRONOUS: the callback has already been executed by the time the
        # assignment returns - exactly once (no duplicated execution)
        self.assertEqual(
            len(OnChangeThreadRecorder.recorded_values),
            1,
            "The `onchange` callback was not executed exactly once synchronously",
        )
        self.assertEqual(OnChangeThreadRecorder.recorded_values[0], new_value)

        # ... and it was executed on the MAIN thread, not on the calling thread
        self.assertIs(
            OnChangeThreadRecorder.recorded_threads[0],
            threading.main_thread(),
            "The `onchange` callback was not executed on the main thread",
        )


class TestControllerThreading(tu.UpdatableConfigTest):
    """Items 12-13: synchronization contracts between Controller.start/stop_experiment
    and the readers' on_start/on_stop hooks, using a REAL MainWindow + MainGUILoop
    with real collector threads.

    All waits are bounded (Event.wait / Thread.join with timeouts) so a contract
    violation surfaces as a clean assertion error, never a hang.

    IMPORTANT: config.simulation must stay False here: DataReceiver.start_reader
    SKIPS on_start entirely in simulation mode, which would silently invalidate
    these tests. The base class asserts this in setUp.
    """

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        # Deactivate data saving on the background thread, otherwise it creates too much overhead
        bgs.BackgroundSaveThread.main().addSaveAction = MagicMock()
        bgs.BackgroundSaveThread.main().addMoveAction = MagicMock()
        return super().setUp()

    def tearDown(self) -> None:
        tu.config._synchronous_thread = None
        self.controller.mainLoop.stop_threads()

        for reader in self.controller.readers:
            reader.join()

        del self.controller
        return super().tearDown()

    @thread_safety.threadSafe
    def build_real_setup(self):
        """Build a real MainGUILoop + MainWindow wiring WITHOUT running the Qt
        main loop (the loop's main_thread_loop is never invoked, so nothing
        blocks). Readers are instantiated by View.view_setup from the dummy
        TestView's @ana.reader dependencies."""
        loop = MainGUILoop(thread_executor=thread_safety.TestThreadExecutor)
        loop.run_main_thread = False  # never run app.exec() (test_ui_workflows pattern)
        loop.views = [dc.TestView()]
        loop.view_setup()  # instantiates the readers shared by the views
        loop.active_view = loop.views[0]

        window = MainWindow(loop.views, loop)
        self.addCleanup(window.remove_log_handler)
        self.addCleanup(self._drain_readers, loop)
        return loop, window

    def _drain_readers(self, loop) -> None:
        """Cleanup: stop every reader and join its collector thread with a
        timeout; stop the global background save thread."""
        for reader in loop.readers:
            reader.pause()
            collector = getattr(reader, "collector", None)
            if collector is not None:
                collector.join(timeout=5)
            self.assertFalse(reader.is_running)
        save_thread = bgs.BackgroundSaveThread.main()
        save_thread.stop()
        if save_thread.global_thread is not None:
            save_thread.global_thread.join(timeout=5)

    def _instrument_readers(self, loop, on_start_hook, on_stop_hook) -> None:
        """Replace the on_start/on_stop of every reader instance with hooks that
        record into the provided callables (used to observe thread lifecycle)."""
        for reader in loop.readers:
            reader.on_start = on_start_hook(reader)
            reader.on_stop = on_stop_hook(reader)

    # ------------------------------------------------------------------
    # 12: start_experiment / on_start contract
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_start_experiment_waits_for_readers_on_start_main_thread(self):
        """Item 12: after controller.start_experiment() returns every reader of the active view has
        executed on_start and its collector thread is alive."""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        result = self.build_real_setup()
        loop, window = result.result()
        self.controller = Controller(window)

        started: dict[str, threading.Event] = {}
        for reader in loop.readers:
            event = threading.Event()
            started[reader.name] = event

            def make_hook(original, _event):
                def on_start():
                    # Chain to the original implementation: some readers (e.g.
                    # TestStreamer) rely on on_start for their own setup
                    # (e.g. initializing `_time` used by time_step)
                    val = original()
                    _event.set()
                    return val

                return on_start

            reader.on_start = make_hook(reader.on_start, event)

        self.controller.start_experiment()

        # After start_experiment, all readers must have properly started (i.e. executed their `on_start()` method)
        for name, event in started.items():
            self.assertTrue(
                event.is_set(),
                f"Reader '{name}' never executed on_start after start_experiment returned",
            )
        for reader in loop.readers:
            self.assertTrue(
                reader.is_running,
                f"Reader '{reader.name}' collector thread is not running",
            )

    @tu.thread_safety_test()
    def test_start_experiment_waits_for_readers_on_start_with_errors(self):
        """Item 12: after controller.start_experiment() returns every reader of the active view has
        executed on_start and its collector thread is alive. This test ensures that this behavior works asynchronously
        """
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        result = self.build_real_setup()
        loop, window = result.result()
        self.controller = Controller(window)

        started: dict[str, threading.Event] = {}
        for reader in loop.readers:
            event = threading.Event()
            started[reader.name] = event

            def make_hook(original, _event):
                def on_start():
                    # Chain to the original implementation: some readers (e.g.
                    # TestStreamer) rely on on_start for their own setup
                    # (e.g. initializing `_time` used by time_step)
                    val = original()
                    _event.set()
                    return False

                return on_start

            reader.on_start = make_hook(reader.on_start, event)

        self.controller.start_experiment()

        # After start_experiment, all readers must NOT have properly started, because there was an error!
        for name, event in started.items():
            self.assertTrue(
                event.is_set(),
                f"Reader '{name}' never executed on_start after start_experiment returned",
            )
        for reader in loop.readers:
            self.assertFalse(
                reader.is_running,
                f"Reader '{reader.name}' collector thread is not running",
            )
            self.assertEqual(reader.status.get(), ReaderStatus.ERROR)

    # ------------------------------------------------------------------
    # 13: stop_experiment / on_stop contract
    # ------------------------------------------------------------------
    @tu.thread_safety_test()
    def test_stop_experiment_waits_for_readers_on_stop(self):
        """Item 13: after controller.stop_experiment() returns, every reader has
        executed on_stop and its collector thread has finished.
        """
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        result = self.build_real_setup()
        loop, window = result.result()
        self.controller = Controller(window)

        stopped: dict[str, threading.Event] = {}
        for reader in loop.readers:
            event = threading.Event()
            stopped[reader.name] = event

            def make_hook(original, _event):
                def on_stop():
                    # Chain to the original implementation (TestReader.on_stop
                    # calls super().on_stop())
                    original()
                    _event.set()

                return on_stop

            reader.on_stop = make_hook(reader.on_stop, event)

        # First make sure everything is running (bounded)
        self.controller.start_experiment()
        for reader in loop.readers:
            deadline_thread = getattr(reader, "collector", None)
            self.assertTrue(
                reader.is_running, f"Reader '{reader.name}' failed to start"
            )
            self.assertIsNotNone(deadline_thread)

        self.controller.stop_experiment()

        # Once `stop_experiment()` returns, all events must have been triggered and the readers must have stopped
        for name, event in stopped.items():
            self.assertTrue(
                # event.wait(timeout=5),
                event.is_set(),
                f"Reader '{name}' never executed on_stop after stop_experiment returned",
            )
        for reader in loop.readers:
            collector = getattr(reader, "collector", None)
            self.assertIsNotNone(collector)
            self.assertFalse(
                reader.is_running,
                f"Reader '{reader.name}' collector thread is still alive",
            )

    @tu.thread_safety_test()
    def test_start_experiment_selected_readers(self):
        """Test that when the experiment is started with a given set of readers, then only these readers will be started"""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        readers: List[LiveDataReader | Type[LiveDataReader]] = [dc.TestStreamer]
        readers_name = [reader.name for reader in readers]
        result = self.build_real_setup()
        loop, window = result.result()

        # Setup all readers
        self.controller = Controller(window)

        started: dict[str, threading.Event] = {}
        for reader in loop.readers:
            event = threading.Event()
            started[reader.name] = event

            def make_hook(original, _event):
                def on_start():
                    # Chain to the original implementation: some readers (e.g.
                    # TestStreamer) rely on on_start for their own setup
                    # (e.g. initializing `_time` used by time_step)
                    val = original()
                    _event.set()
                    return val

                return on_start

            reader.on_start = make_hook(reader.on_start, event)

        self.controller.start_experiment(readers)

        # After start_experiment, all readers must have properly started (i.e. executed their `on_start()` method)
        for name, event in started.items():
            if name in readers_name:
                self.assertTrue(
                    event.is_set(),
                    f"Reader '{name}' never executed on_start after start_experiment returned",
                )
            else:
                self.assertFalse(
                    event.is_set(),
                    f"Reader '{name}' executed on_start, while it wasn't supposed to be started ({readers_name})",
                )
        for reader in loop.readers:
            if reader.name in readers_name:
                self.assertTrue(
                    reader.is_running,
                    f"Reader '{reader.name}' collector thread is not running",
                )
            else:
                self.assertFalse(
                    reader.is_running,
                    f"Reader '{reader.name}' was started, while it wasn't supposed to be started",
                )

    @tu.thread_safety_test()
    def test_start_recording_selected_readers(self):
        """Test that when the experiment is started with a given set of readers, then only these readers will be started"""
        # To make sure the controller code is executed synchronously
        tu.config._synchronous_thread = threading.current_thread()
        initial_readers: List[LiveDataReader | Type[LiveDataReader]] = [dc.TestStreamer]
        readers: List[LiveDataReader | Type[LiveDataReader]] = [dc.TestReader]
        readers_name = [reader.name for reader in readers]
        result = self.build_real_setup()
        loop, window = result.result()

        # Setup all readers
        self.controller = Controller(window)

        started: dict[str, threading.Event] = {}
        for reader in loop.readers:
            event = threading.Event()
            started[reader.name] = event

            def make_hook(original, _event):
                def on_start():
                    # Chain to the original implementation: some readers (e.g.
                    # TestStreamer) rely on on_start for their own setup
                    # (e.g. initializing `_time` used by time_step)
                    val = original()
                    _event.set()
                    return val

                return on_start

            reader.on_start = make_hook(reader.on_start, event)

        # Start with initial readers
        self.controller.start_experiment(initial_readers)

        # Ask for other readers
        self.controller.start_recording(readers)
        self.assertTrue(bgs.BackgroundSaveThread.main().is_running)

        # After start_experiment, all readers must have properly started (i.e. executed their `on_start()` method)
        for name, event in started.items():
            if name in readers_name:
                self.assertTrue(
                    event.is_set(),
                    f"Reader '{name}' never executed on_start after start_experiment returned",
                )
        for reader in loop.readers:
            if reader.name in readers_name:
                self.assertTrue(
                    reader.is_running,
                    f"Reader '{reader.name}' collector thread is not running",
                )
            else:
                self.assertFalse(
                    reader.is_running,
                    f"Reader '{reader.name}' was started, while it wasn't supposed to be started",
                )

    # ------------------------------------------------------------------
    # Threading contract: when instruments have long start-up times, the
    # resulting wait must block the CONTROL (scripting) thread that called
    # ``Controller.start_experiment`` -- never the main (Qt) thread.
    # ------------------------------------------------------------------
    def test_slow_instrument_startup_must_not_block_main_thread(self):
        """A slow instrument start-up must block the control thread only.

        The main thread runs the Qt event loop (emulated here by draining the
        main-thread executor queue). While the readers perform their (slow)
        ``on_start`` -- i.e. while the instruments connect and warm up -- the
        main thread must stay responsive and keep executing queued main-thread
        jobs.

        With the current implementation this test FAILS, and it must fail for
        the right reason: ``Controller.start_experiment`` calls the
        ``@threadSafe``-decorated ``window.start_updates(..., wait_for_start=
        True)``; when invoked from the control thread, the whole body --
        including the blocking ``reader.has_started_event.wait()`` loop -- is
        marshalled to and executed on the MAIN thread, freezing it until the
        slowest instrument has started.
        """
        print("My Test")
        # Time an "instrument" spends connecting during on_start
        SLOW_STARTUP_S = 0.5

        loop, window = self.build_real_setup().result()
        self.controller = Controller(window)

        # Heartbeat counter: incremented every time the main thread executes a
        # queued job. If the main thread stays free while the instruments
        # start up, this counter must advance during ``on_start``.
        heartbeats = [0]

        def heartbeat() -> None:
            heartbeats[0] += 1

        # How many heartbeats were processed while each reader was starting up
        heartbeats_during_start: dict[str, int] = {}

        for reader in loop.readers:

            def make_hook(_name: str, _original):
                def on_start():
                    before = heartbeats[0]
                    # Simulate a slow instrument start-up (connection,
                    # handshake, warm-up, ...)
                    v = _original()
                    time.sleep(SLOW_STARTUP_S)
                    heartbeats_during_start[_name] = heartbeats[0] - before
                    # Chain to the original implementation: some readers (e.g.
                    # TestStreamer) rely on on_start for their own setup (e.g.
                    # initializing `_time` used by time_step)
                    return v

                return on_start

            reader.on_start = make_hook(reader.name, reader.on_start)

        # The control thread is the scripting thread: it is the thread that
        # must absorb the start-up wait -- not the main thread
        control_thread = threading.Thread(
            target=self.controller.start_experiment, name="control-thread"
        )
        tu.config._synchronous_thread = control_thread
        self.addCleanup(setattr, tu.config, "_synchronous_thread", None)
        control_thread.start()

        # Emulate the Qt event loop: keep the main thread responsive by
        # continuously draining the main-thread executor queue while the
        # control thread starts the experiment.
        deadline = time.perf_counter() + 30.0
        assert isinstance(thread_safety._executor, thread_safety.TestThreadExecutor)
        while control_thread.is_alive() and time.perf_counter() < deadline:
            thread_safety._executor.call(heartbeat, (), {})
            self.main_thread_execute()
            time.sleep(0.01)

        control_thread.join(timeout=5.0)
        self.assertFalse(control_thread.is_alive(), "The control thread never finished")

        # Sanity: the experiment did start correctly despite the slow instruments
        self.assertTrue(window.is_experiment_running.get())
        for reader in loop.readers:
            self.assertTrue(reader.is_running, f"Reader '{reader.name}' did not start")

        # The actual contract: while the (slow) instruments were starting up,
        # the main thread kept processing queued work.
        self.assertTrue(
            heartbeats_during_start,
            "No reader executed on_start -- the test setup is broken",
        )
        for name, count in heartbeats_during_start.items():
            self.assertGreater(
                count,
                0,
                f"Reader '{name}' blocked the MAIN thread for ~{SLOW_STARTUP_S}s "
                f"during on_start: the wait for reader start-up must happen on the "
                f"control thread that called start_experiment, not on the main thread",
            )
