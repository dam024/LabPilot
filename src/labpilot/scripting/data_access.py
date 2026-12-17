"""Public scripting API for driving LabPilot from your own scripts.

This module is re-exported by the :mod:`labpilot.scripting` package, so the
main entry points can simply be imported as::

    import labpilot.scripting as scripting

Main entry points:
    * :func:`begin_scripting_with` -- boots the application and runs your
      "control thread" function (see ``src/scripting_example.py`` for a
      complete tutorial).
    * :func:`get_reader` / :func:`get_view` -- fetch the live instances used
      by the running application (never instantiate readers/views yourself if
      you want to control them).
    * :func:`list_recording_folders` / :func:`list_experiment_folders` /
      :func:`read_data` -- locate and load previously recorded data.
"""
import os
from pathlib import Path
from typing import Callable, List, Tuple, Type, cast, overload
import json
import tqdm
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import numpy as np

import sys

# Fix the paths
sys.path.insert(0, str(os.getcwd()))

import logging

logger = logging.getLogger(__name__)

from labpilot._logging import setup_logging

from labpilot.analysis import View
from labpilot import config
from labpilot.data_management.measurement_information import RecordingInfos
from labpilot.scripting.scripting_loop_handler import (
    ObjectNotFoundError,
    ScriptingLoopHandler,
)
from labpilot.scripting.controller import Controller
import labpilot.DataReceiver as dr


def list_recording_folders(base_path: str | Path) -> List[Path]:
    """Returns the list of all folders containing recording data. The search is performed recursively

    Args:
        base_path (str): Path from where to start the search

    Returns:
        List[Path]: Paths of the folders that look like recordings (they
        contain an ``info.json`` file of type ``RecordingInfos`` and at least
        one subfolder).
    """
    recording_folders: List[Path] = []
    rec_folders = [Path(base_path)]
    while len(rec_folders) > 0:
        # Pop
        current_folder = rec_folders.pop()

        # Check if it has an info.json file AND contains subfolders
        sub_dirs = os.walk(current_folder).__next__()
        info_file = current_folder / "info.json"
        if info_file.exists() and len(sub_dirs[1]) > 0:
            # load the json to see if it has the correct key
            with open(info_file, "r") as f:
                data = json.load(f)
                if "__type__" in data and data["__type__"] == RecordingInfos.__name__:
                    recording_folders.append(current_folder)
                    continue

        # If we reach here, it means this is NOT a recording folder. Therefore, we add all sub directories
        rec_folders += [Path(os.path.join(sub_dirs[0], d)) for d in sub_dirs[1]]

    return recording_folders


def list_experiment_folders(base_path: str | Path) -> List[Path]:
    """Given a basepath, returns all recording folders present in this base path

    Note:
        The search is recursive. Therefore, it will return all recording folders without accounting for the different measurements/experiments
    """
    experiment_folders: List[Path] = []
    rec_folders = [base_path]
    while len(rec_folders) > 0:
        # Pop
        current_folder = rec_folders.pop()

        # Check if it has an info.json
        sub_dirs = os.walk(current_folder).__next__()
        if (
            os.path.exists(os.path.join(current_folder, "info.json"))
            and len(sub_dirs[1]) > 0
        ):
            # This is an experiment folder!
            exp_path = os.path.dirname(current_folder)
            if exp_path not in experiment_folders:
                experiment_folders.append(Path(exp_path))
        else:
            # List sub dirs
            for d in sub_dirs[1]:
                if d == "Simulation_checks":
                    continue
                rec_folders.insert(0, os.path.join(sub_dirs[0], d))

    return experiment_folders


def read_data(
    path_template: str,
    zip_save: bool = False,
    delete_detail_outputs: bool = True,
    max_size: int = -1,
) -> np.ndarray:
    """From a recording, aggregate all data from all outputs to create a single file with everything

    Args:
        path_template (str): Path to one of the "output_%1.npy" files of a reader folder (only the directory matters; any ``output_*.npy`` path works)
        zip_save (bool, optional): If `True`, all "output_*.npy" files are compressed into a single ``originals.zip`` archive. If `False`, an existing ``originals.zip`` is deleted
        delete_detail_outputs (bool, optional): If `True`, all detail output files (``output_*.npy``) are deleted after the aggregation if it was successful
        max_size (int, optional): Maximum size in bytes for the aggregation file. The data will be split in multiple files if it can't be stored in a single file. `-1` indicates that no limit is planned


    Returns:
        np.ndarray: The aggregated data of the reader folder (same columns as
        the raw ``output_*.npy`` files). On first call the data is aggregated
        and saved as ``data.npy`` next to the original files, so subsequent
        calls are fast.
    """
    direct_file = os.path.join(os.path.dirname(path_template), "data.npy")
    zip_file = os.path.join(os.path.dirname(path_template), "originals.zip")

    data = dr.LiveDataReader.read_reader_data(
        os.path.dirname(path_template), max_size=max_size
    )

    # List all files with the format output_%1.py
    all_files = list(Path(os.path.dirname(path_template)).glob("output_*.npy"))

    # Find all output_*.npy files
    if zip_save and not os.path.exists(zip_file):
        # Zip all output_%1.npy files into a single zip file and deletes them

        # Create ZIP archive
        with ZipFile(zip_file, "w", compression=ZIP_DEFLATED) as zipf:
            for file in tqdm.tqdm(all_files, desc="ZIP creation"):
                zipf.write(file, arcname=file.name)
    elif not zip_save and os.path.exists(zip_file):
        # If we don't save as ZIP, but the ZIP file exists, removes it
        os.remove(zip_file)
        logger.warning(f"Removed ZIP file: {zip_file}")

    if len(all_files) > 0 and delete_detail_outputs:
        # Delete original files
        for file in tqdm.tqdm(all_files, desc="detail files suppression"):
            file.unlink()

    return data


@overload
def begin_scripting_with[
    R
](
    config_path: str | Path,
    control_thread: Callable[[Controller], R],
    logging_level: int = logging.FATAL,
) -> Tuple[ScriptingLoopHandler, R | None]:
    ...


@overload
def begin_scripting_with(
    config_path: str | Path,
    control_thread: None = None,
    logging_level: int = logging.FATAL,
) -> Tuple[ScriptingLoopHandler, None]:
    ...


def begin_scripting_with[
    R
](
    config_path: str | Path,
    control_thread: Callable[[Controller], R] | None = None,
    logging_level: int = logging.FATAL,
) -> Tuple[ScriptingLoopHandler, R | None]:
    """Boot the LabPilot application in scripting mode and run the control code.

    This is the main entry point for scripting: it loads the configuration,
    sets up the logging, creates the :class:`~labpilot.scripting.scripting_loop_handler.ScriptingLoopHandler`
    and starts it. The application runs until your ``control_thread`` function
    returns.

    Two modes are available, depending on ``control_thread``:

    * ``control_thread`` given: the application starts with the GUI enabled
      (``config.simulation = False``, ``config.use_gui = True``) and this
      function blocks until the control thread has returned. The second element
      of the returned tuple is whatever ``control_thread`` returned.
    * ``control_thread`` omitted: the application runs headless in simulation
      mode (``config.simulation = True``, ``config.use_gui = False``) and no
      blocking happens beyond starting the loop (the returned value is ``None``).

    Args:
        config_path (str | Path): Path to the project's ``config.ini`` file.
        control_thread (Callable[[Controller], R] | None, optional): Function
            receiving a :class:`~labpilot.scripting.controller.Controller` and
            containing the automation recipe. See
            ``src/scripting_example.py``.
        logging_level (int, optional): Logging level used for the session
            (e.g. ``logging.INFO``).

    Returns:
        Tuple[ScriptingLoopHandler, R | None]: The loop handler and the value
        returned by ``control_thread`` (``None`` when no control thread was
        provided OR when an error occured).
    """
    # Load the configuration
    config.read(config_path)
    if control_thread is None:
        config.simulation = True
        config.use_gui = False
    else:
        config.simulation = False
        config.use_gui = True

    config._silence_binding_save_warning = True

    # Setup the logging
    logger = setup_logging(level=logging_level)

    # Begin the loop
    loop = ScriptingLoopHandler.main()
    if control_thread is not None:
        loop.control_thread = control_thread

    loop.start()

    if control_thread is not None:
        value = cast(R | None, loop.get_value())
        return loop, value

    return loop, None


def get_view[T: View](type: Type[T]) -> T:
    """Return the view instance used by the running application.

    IMPORTANT: always use this (or
    :meth:`ScriptingLoopHandler.get_view`) to obtain views you want to control
    -- instantiating a view yourself gives you an object that is *not* connected
    to the running application.

    Args:
        type (Type[T]): The :class:`~labpilot.analysis.View` subclass to look for.

    Returns:
        T: The first registered view instance of that type.

    Raises:
        ObjectNotFoundError: If no view of the requested type is registered.
    """
    return ScriptingLoopHandler.main().get_view(type)


def get_reader[T: dr.LiveDataReader](type: Type[T]) -> T:
    """Return the reader instance used by the running application.

    IMPORTANT: always use this to obtain readers you want to control --
    instantiating a reader yourself gives you an object that is *not* the one
    the application is acquiring from.

    Args:
        type (Type[T]): The :class:`~labpilot.DataReceiver.LiveDataReader`
            subclass to look for.

    Returns:
        T: The first registered reader instance of that type.

    Raises:
        ObjectNotFoundError: If no reader of the requested type is registered.
    """
    for reader in ScriptingLoopHandler.main().readers:
        if isinstance(reader, type):
            return reader

    raise ObjectNotFoundError(
        f"The reader of type {type.__name__} has not been registered!"
    )
