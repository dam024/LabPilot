from typing import Any, Callable, Dict, Tuple
import traceback
import queue
import inspect
import functools
import threading
import abc
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMainWindow

from concurrent.futures import ThreadPoolExecutor

import labpilot._logging as log
from labpilot import config


class CallbackEvent(threading.Event):
    """Defines an event that supports callbacks"""

    def __init__(self, callback: Callable | None = None) -> None:
        super().__init__()
        self.callback = callback

    def set(self) -> None:
        super().set()
        print("Event set!!!")
        if self.callback is not None:
            self.callback()


class ThreadExecutorResult[R]:
    def __init__(
        self, func: Callable[..., R], args: Tuple[Any, ...], kwargs: Dict[str, Any]
    ) -> None:
        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.completed = threading.Event()

    def _execute(self):
        """Executes the current task"""
        try:
            self.rslt = self.func(*self.args, **self.kwargs)
        finally:
            self.completed.set()

    def result(self, timeout: float | None = None) -> R:
        """Waits and return the result of the task. Raises an"""
        if self.completed.wait(timeout=timeout):
            return self.rslt
        else:
            raise TimeoutError(
                "Obtaining the result before timeout failed. The task took longer than expected!"
            )


class ThreadExecutor(abc.ABC):
    def __init__(self, *args, **kwargs) -> None:
        self.queue: queue.Queue[ThreadExecutorResult] = queue.Queue()

    def call[
        R
    ](
        self, func: Callable[..., R], args: Tuple[Any, ...], kwargs: Dict[str, Any]
    ) -> ThreadExecutorResult[R]:
        """Add the given function to the queue to be executed on the main thread.

        Note:
            Safe to call from ANY thread

        Args:
            func (TYPE): Function to call
            *args: Positional arguments of the function
            **kwargs: Named arguments of the function
        """
        rslt = ThreadExecutorResult(func, args, kwargs)
        self.queue.put_nowait(rslt)
        return rslt

    @abc.abstractmethod
    def main_thread_execute(self):
        """Executes all the methods that are in the queue and must be executed from the  main thread.

        Note:
            You must execute this method from a main thread!
        """

    def has_main_thread_func(self) -> bool:
        """Returns a boolean indicating if some functions needs to be executed from the main thread"""
        return not self.queue.empty()


class TestThreadExecutor(ThreadExecutor):
    """Test thread executor designed to run for tests. Do not use in production code!!!"""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

    def main_thread_execute(self):
        """Executes all the methods that are in the queue and must be executed from the  main thread.

        Note:
            You must execute this method from a main thread!
        """
        assert (
            threading.current_thread().name == threading.main_thread().name
        ), f"You must call this method from the main thread only!"

        while not self.queue.empty():
            result = self.queue.get_nowait()

            # func(*args, **kwargs)
            result._execute()


class MainThreadExecutor(ThreadExecutor):
    """Dispatch function calls to the main thread

    This object is responsible to execute a function on the main thread when it is called from a background thread
    """

    def __init__(self, root: QMainWindow, interval=10):
        self.root = root
        self.interval = interval
        self.timer = QTimer(root)
        self.timer.timeout.connect(self.main_thread_execute)
        self.timer.start(self.interval)
        # self._poll()
        super().__init__()

    def main_thread_execute(self):
        while not self.queue.empty():
            rslt = self.queue.get_nowait()
            try:
                rslt._execute()
            except Exception as e:
                traceback.print_exc()
                print("Error in main-thread task:", e)
        # self.root.after(self.interval, self._poll)


_executor: MainThreadExecutor | None = None


# def application_root() -> tkinter.Tk:
#    return _root


def threadSafe[**P, R](func: Callable[P, R]) -> Callable[P, ThreadExecutorResult[R]]:
    """Creates a function wrapper that automatically executes code in the main thread if necessary. Therefore, all the code called in the function will be thread safe!"""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> ThreadExecutorResult[R]:
        if threading.current_thread() is threading.main_thread():
            executor_result = ThreadExecutorResult(func, args, kwargs)
            executor_result._execute()
        else:
            if _executor is not None:
                executor_result = _executor.call(func, args, kwargs)
                if config.is_scripting_thread():
                    # executor_result._execute()
                    executor_result.result()
            else:
                # Note: this must stay a `print`, because it would cause an infinite loop with the logger.info(...) and others
                print(
                    f"{log.ColoredFormatter.COLORS['WARNING']}Executing {func.__name__} on the current thread, because you did not set a global `MainThreadExecutor`!!{log.ColoredFormatter.RESET}"
                )

                executor_result = ThreadExecutorResult(func, args, kwargs)
                executor_result._execute()

        return executor_result

    return wrapper


def concurrently(func: Callable):
    """Apply this method decorator to execute the current method concurrently

    Note:
        The method will be executed on a background thread!
        If you call this method from a background thread, it will be executed on a new thread

    Args:
        func (Callable): Function/method to execute concurrently

    Returns:
        ThreadPoolExecutor: The thread pool executor that will run the given method

    Example:
    ```python

    @concurrently
    def background_function(any_parameter):
        ...

    from concurrent.futures import ThreadPoolExecutor

    @concurrently
    def background_function2(any_parameter, threadPool: ThreadPoolExecutor):
        # You can set the special `threadPool` parameter to access the current thread executor!
        ...

    # You can access the threadPool to get the return value of the function if necessary. See https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.ThreadPoolExecutor
    thread_ppol = background_function(any_parameter = 'Hello World!')



    ```
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        def execute(*args, **kwargs):
            func(*args, **kwargs)

        pool = ThreadPoolExecutor(max_workers=1)

        kwargs["threadPool"] = pool

        # Check the signature
        sig = inspect.signature(func)
        try:
            sig.bind(*args, **kwargs)
        except TypeError:
            # If we get a type error, it means that the functionn does not take `threadPool` argument
            del kwargs["threadPool"]
        future = pool.submit(execute, *args, **kwargs)

        return pool

    return wrapper
