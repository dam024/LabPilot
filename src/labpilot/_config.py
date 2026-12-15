import configparser
import logging
import os
import threading


class GeneralConfig(configparser.ConfigParser):
    simulation: bool = False
    use_gui: bool = False
    _output_dir_data: str | None = None
    request_write_local_storage: bool = False
    """Indicates if the local storage must request read and write access (True) or only read (False)"""
    _silence_binding_save_warning: bool = False
    """Sets this value to `True` when you intentionally intented to silence the warning associated with Binding saving"""
    _synchronous_thread: threading.Thread | None = None
    """In this thread, all the `threadSafe` code will be executed synchronously in the main thread"""

    @property
    def output_dir(self):
        """Output directory containing all the outputs"""

        return self.get("GENERAL", "output_directory")

    @property
    def output_dir_data(self):
        """Path to the directory where to store the data"""
        if self._output_dir_data is not None:
            return self._output_dir_data
        return os.path.join(self.output_dir, "data")

    @output_dir_data.setter
    def output_dir_data(self, value: str):
        if not self.simulation:
            raise RuntimeError(
                "You cannot assign `output_dir_data` while taking measurement!"
            )

        self._output_dir_data = value

    @property
    def output_dir_plots(self) -> str:
        """Path to the directory where the plots will be stored"""
        return self.get("GENERAL", "plots_output_dir")

    @property
    def analyse_data(self) -> str:
        """Path to the directory where the data are archived"""
        return self.get("GENERAL", "data_analysis_folder")

    @property
    def database_url(self) -> str:
        """Returns the URL that will allow connexion to the database"""
        return self.get("DATABASE", "database_url")

    @property
    def experiment_name(self):
        return self.get("GENERAL", "experiment_folder")

    @property
    def log_level(self):
        # return logging.INFO
        return self.get("GENERAL", "log_level", fallback="INFO")

    @property
    def show_errors(self) -> bool:
        if not self.use_gui:
            return False
        return self.get("GENERAL", "error_alert") == "true"

    def is_scripting_thread(self) -> bool:
        """Returns 'True' if the current thread is the scripting thread"""
        return threading.current_thread() is self._synchronous_thread


class GlobalState:
    stream_values: bool = False


generalConfig = GeneralConfig()
globalState = GlobalState()
