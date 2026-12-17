from typing import Any, Callable, Type
import threading

import logging

logger = logging.getLogger(__name__)

import labpilot.analysis as ana
import labpilot.GUI.mainGUI as mainGUI
import labpilot._tools.utility_classes as uc
from labpilot.scripting.controller import Controller
from labpilot import config, measurement_procedure


import labpilot.utils as utils


class ObjectNotFoundError(Exception):
    """Exception raised when a requested object type is not registered.

    Raised by :meth:`ScriptingLoopHandler.get_view` when no view of the
    requested type could be found among the discovered views.
    """

    pass


class ScriptingLoopHandler(mainGUI.MainGUILoop, uc.GlobalUniqueInstance):
    """Main-loop handler used in scripting (headless) mode.

    Unlike :class:`MainLoop`, this handler does not start the acquisition
    threads and it keeps the views marked as ignored in the discovered list
    (``exclude_ignored_views = False``), so that user scripts can access every
    view through :meth:`get_view`.

    Attributes:
        auto_start_threads: Always ``False``: threads are not needed in this mode.
        exclude_ignored_views: Always ``False``: ignored views are taken into
            account so that scripts can reach them.
    """

    run_main_thread = False

    auto_start_threads = False
    exclude_ignored_views = False  # Take ignored views in the list
    control_thread: Callable[[Controller], Any] | None = None
    """Code that will control the application while in scripting mode"""
    control_thread_thread: threading.Thread | None = None
    """Thread where the control code is executed"""

    def launch_main_thread(self):
        """Initialize the plots of every view with the matplotlib backend.

        In scripting mode there is no Qt event loop, so each view's graphs are
        initialized (and thus plotted) directly through the matplotlib backend.
        """
        if self.control_thread is None:
            # Loads the plots with matplotlib
            for view in self.views:
                for plot in view.all_graphs:
                    plot.init_plots()
        else:
            # Start the main thread. The control thread is handled by :method:main_thread_loop:
            super().launch_main_thread()

    def main_thread_loop(self):
        """Run the scripting session.

        Delegates to :meth:`MainLoopHandler.main_thread_loop` to start the
        application, then spawns a background thread running the user's
        ``control_thread`` function (wrapped in a :class:`Controller`), and
        finally enters the Qt event loop. When the Qt loop exits (the control
        thread calls ``app.quit()``), the control thread is joined before
        returning, so the caller can safely use the recorded data afterwards.
        """
        # Start the application
        super().main_thread_loop()

        assert (
            self.control_thread is not None
        ), "Unknown error happened. The control thread must exist at this stage!"
        assert self.app is not None, "The app must exist at this stage..."

        # Creates the control thread
        self.control_thread_thread = threading.Thread(
            target=self._execute_control_thread
        )
        """Thread for the Control Thread"""
        # Set the synchronous thread
        config._synchronous_thread = self.control_thread_thread

        # Start the control thread
        self.control_thread_thread.start()

        # Start the Qt GUI loop
        self.app.exec()

        # Remove the synchronous thread once it's done
        self.control_thread_thread.join()
        config._synchronous_thread = None

    def on_close(self):
        logger.info("On close...")
        self.control_thread_stop_event.set()

    def _execute_control_thread(self):
        """Run the user's control code and quit the application when done.

        Calls ``control_thread(Controller(self.window))`` on a background
        thread. Exceptions raised by the user code are logged (and the stored
        result stays ``None``); the application is quit either way.
        """
        assert self.control_thread is not None
        assert self.app is not None
        self.control_thread_stop_event = threading.Event()

        # Requests the thread to quit if the user closes the app
        self.window.on_close_signal.connect(self.on_close)

        # Start the control thread
        try:
            self._last_control_thread_result = self.control_thread(
                Controller(self.window, self.control_thread_stop_event)
            )
        except measurement_procedure.StopProcedureRequest:
            logger.info("Script stopped by the user")
        except Exception as e:
            logger.error(e, exc_info=True)
            self._last_control_thread_result = None

        # Quit the application
        self.app.quit()

    def get_view[T: ana.View](self, type: Type[T]) -> T:
        """Return the first registered view of the requested type.

        Args:
            type: The :class:`~labpilot.analysis.View` subclass to look for.

        Returns:
            T: The first view instance whose class matches ``type``.

        Raises:
            ObjectNotFoundError: If no view of the requested type is registered.
        """
        for view in self.views:
            if isinstance(view, type):
                return view

        raise ObjectNotFoundError(
            f"The view of type {type.__name__} has not been registered! "
        )

    def get_value(self):
        """Return the value returned by the user's control thread.

        Returns:
            The value stored from the ``control_thread`` call (``None`` if the
            control code raised an exception or was not provided).
        """
        return self._last_control_thread_result
