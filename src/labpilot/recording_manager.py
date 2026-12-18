"""Management of the single active recording session of a LabPilot application.

This module provides :class:`RecordingManager`, a process-wide singleton
(see :class:`labpilot._tools.utility_classes.GlobalUniqueInstance`) that
tracks whether data is currently being recorded, where the recording folder
lives, and how a recording is finalized.

A typical recording lifecycle looks like:

1. A :class:`~labpilot.measurement_procedure.MeasurementProcedure` (or any
   other component acting as a "recorder") calls
   :meth:`RecordingManager.start_recording`, which creates a fresh
   :class:`~labpilot.data_management.measurement_information.RecordingInfos`
   object with a ``start`` timestamp.
2. While the recording is running, :class:`~labpilot.DataReceiver.LiveDataReader`
   instances write their raw data blocks (``output_xx.npy``) into the recording
   folder (``<output_dir_data>/recording`` by default), provided that reader
   data logging is enabled.
3. :meth:`RecordingManager.end_recording` finalizes the session: it stamps the
   ``end`` timestamp, optionally exports the GUI plots, collects the names of
   the running readers, asks the user for a folder name/description, writes the
   ``info.json`` metadata file and queues the renaming/moving of the recording
   folder to the final destination on the :class:`BackgroundSaveThread
   <labpilot.data_management.background_thread_save.BackgroundSaveThread>`.

Only ONE recording can be in progress at a time; attempting to start a second
one raises :class:`RMRecordingInProgress`.
"""

from __future__ import annotations
import datetime
import os
import traceback
from typing import TYPE_CHECKING, List, Self

from PySide6.QtWidgets import QInputDialog

import logging

from labpilot.data_management.background_thread_save import BackgroundSaveThread

logger = logging.getLogger(__name__)
from labpilot import config
from labpilot.data_management.database_manager import DB
from labpilot.data_management.datamodel import Recording
from labpilot.data_management.measurement_information import RecordingInfos
import labpilot._tools.utility_classes as uc

if TYPE_CHECKING:
    from labpilot.GUI.mainGUI import MainWindow
    from labpilot.MainLoopHandler import AppHandler


class RMRecordingInProgress(Exception):
    """Exception that indicates that a recording is already in progress

    Raised by :meth:`RecordingManager.start_recording` when a new recording is
    requested while another one is still running. Only one recording session
    can be active at a time.
    """

    pass


class RMNoRecording(Exception):
    """Exception happening when a recording is supposed to be running

    Raised by :meth:`RecordingManager.end_recording` when the component
    requesting the stop is not the one that started the current recording, or
    when no recording is in progress at all.
    """

    pass


class RecordingManager(uc.GlobalUniqueInstance):
    """Singleton manager for the currently active recording session.

    Never instantiate this class directly: always access it through
    :meth:`RecordingManager.main` (inherited from
    :class:`~labpilot._tools.utility_classes.GlobalUniqueInstance`).

    Attributes:
        stream_values: Legacy class-level flag. It is not read anywhere in the
            code base; the actual streaming behaviour (in simulation mode) is
            controlled by ``labpilot.globalState.stream_values``.
        reading_recording_subfolder: When the application is in simulation
            mode, indicates the path to the current recording folder. This is
            not used when the application is NOT in simulation mode.
        recorder: The object that started the current recording (set by
            :meth:`start_recording`, reset to ``None`` by
            :meth:`end_recording`). ``None`` when no recording is in progress.
        record_reader_data: Whether the readers should log their raw data during
            the current recording. Set from the ``record_reader_data`` argument
            of :meth:`start_recording` and checked by
            :class:`~labpilot.DataReceiver.LiveDataReader` while collecting.
        measurement_id: Identifier of the measurement associated with the
            recording. Currently always ``None`` (see the TODO in
            :meth:`end_recording`); written into the recording metadata.
    """

    _recording_subfolder: str = "recording"
    reading_recording_subfolder: str | None = None
    """When the application is in simulation mode, indicates the path to the current recording folder. This is not used when the application is NOT in simulation mode"""
    stream_values: bool = True

    def __init__(self) -> None:
        """Initialize the manager with no recording in progress.

        Instantiating a second :class:`RecordingManager` raises
        :class:`~labpilot._tools.utility_classes.GIInstantiationException`;
        use :meth:`RecordingManager.main` instead.
        """
        self.recorder = None
        self.record_reader_data = True
        self.measurement_id: int | None = None
        self.app_handler: AppHandler | None = None
        super().__init__()

    @property
    def is_recording(self) -> bool:
        """Indicates if the application is being recording"""
        return self.recorder is not None

    @property
    def recording_subfolder(self) -> str:
        """Name of the folder where to save the collected data

        This is the (temporary) sub-folder of ``config.output_dir_data`` in
        which the raw data blocks are written while a recording is running. It
        is renamed to the user-chosen folder name when the recording ends (see
        :meth:`end_recording`).
        """
        return self._recording_subfolder

    @property
    def recording_path(self) -> str:
        """Returns the path to the folder where the current recordings are

        Returns:
            str: ``<config.output_dir_data>/<recording_subfolder>``, i.e. the
                folder in which the data of the current recording is collected.
                The folder is not necessarily created here; consumers are
                responsible for creating it (e.g.
                :meth:`end_recording` or
                :attr:`MeasurementProcedure.measurement_data_folder
                <labpilot.measurement_procedure.MeasurementProcedure.measurement_data_folder>`).
        """
        path = os.path.join(config.output_dir_data, self.recording_subfolder)
        return path

    def start_recording(
        self, recorder: object, record_reader_data: bool = True
    ) -> RecordingInfos:
        """Start a new recording session.

        Creates a fresh :class:`RecordingInfos` metadata object stamped with the
        current time and registers ``recorder`` as the object owning the current
        session. Only one recording can be in progress at a time.

        Args:
            recorder: The object that starts the recording (typically a
                :class:`~labpilot.measurement_procedure.MeasurementProcedure`).
                It must be the same object passed to :meth:`end_recording`.
            record_reader_data: If ``True``, the readers are allowed to log the
                raw data they collect during this recording. If ``False``, the
                readers will NOT log their data at all.

        Returns:
            RecordingInfos: The metadata object of the new recording, ready to
                be filled (e.g. with ``description`` and ``measurement_id``).

        Raises:
            RMRecordingInProgress: If a recording is already in progress.
        """
        if self.is_recording:
            raise RMRecordingInProgress(
                f"{recorder.__class__.__name__} is already recording data. You cannot start a new recording!!!"
            )
        self.record_reader_data = record_reader_data
        self.recorder = recorder
        self._recording = RecordingInfos()
        self._recording["start"] = datetime.datetime.now()

        return self._recording

    def end_recording(
        self,
        calling: object,
        save_data: bool = True,
        mainWindow: MainWindow | None = None,
        foldername: str | None = None,
        description: str | None = None,
    ) -> RecordingInfos | None:
        """Finalize the recording session started by :meth:`start_recording`.

        Stamps the recording with its end time, exports the GUI plots (when a
        main window is given), records the names of the running readers, fills
        in the missing metadata and persists the recording.

        Behaviour details:

        - When ``save_data`` is ``False``, nothing is persisted and ``None`` is
          returned immediately.
        - When ``mainWindow`` is given, every plot canvas of the active view is
          saved into the recording folder, and the ``readers`` metadata key is
          set to the list of names of the readers that are currently running.
        - When ``foldername`` is ``None``, the user is prompted with a
          :class:`~PySide6.QtWidgets.QInputDialog` to name the folder (same for
          ``description``). If the user cancels either prompt, ``None`` is
          returned and the recording is NOT saved.
        - The metadata is written as ``info.json`` inside the recording folder
          and the folder is then moved to ``<config.output_dir_data>/<foldername>``
          asynchronously, via the :class:`BackgroundSaveThread
          <labpilot.data_management.background_thread_save.BackgroundSaveThread>`.

        Args:
            calling: The object that started the current recording. It must be
                the same object that was passed to :meth:`start_recording`.
            save_data: If ``False``, skip all persistence and return ``None``.
                Defaults to ``True``.
            mainWindow: The application's main window, used to export the plot
                figures and to list the running readers. If ``None``, no plots
                are saved and the ``readers`` metadata is an empty list.
            foldername: Final name of the recording folder. If ``None``, the
                user is prompted for it.
            description: Human-readable description of the recording. If
                ``None``, the user is prompted for it.

        Returns:
            RecordingInfos | None: The finalized metadata object, or ``None``
                when the data was not saved (``save_data=False`` or the user
                cancelled a prompt).

        Raises:
            RMNoRecording: If no recording is in progress, or if ``calling`` is
                not the object that started it.
        """
        if (
            not self.is_recording
            or self.recorder is not calling
            or self._recording is None
        ):
            raise RMNoRecording(
                f"{calling.__class__.__name__} requested to stop a recording it hasn't started!"
            )
        recording = self._recording
        self._recording = None
        self.recorder = None

        # Resets the readers recording index
        # Find the readers
        if self.app_handler is not None:
            r: List[str] = []
            for reader in self.app_handler.readers:
                # Reset the
                reader.recording_save_index = 0
                if reader.is_running:
                    r.append(reader.name)

            recording["readers"] = f"[{", ".join(r)}]"
        else:
            logger.warning("Readers were not reset!!")
            recording["readers"] = "[]"

        # Stop if we're not saving the data
        if not save_data:
            return None

        # Save the plots if the mainWindow is given
        if mainWindow:
            plots_location = self.recording_path
            for canvas in mainWindow.view_plots[mainWindow.active_view.name]:
                canvas.graph.figure.save(
                    os.path.join(
                        plots_location,
                        canvas.graph.filename,
                    )
                )

        # else:
        #    recording["readers"] = "[]"

        # Fill the missing values
        recording["end"] = datetime.datetime.now()

        if not foldername:
            foldername, ok = QInputDialog.getText(
                None, "Recording", "Name of the folder"
            )
            logger.dev_warning(
                "I need to add something here to validate the folder name!!! While it is empty or if it already exists..."
            )
            if not ok or not foldername:
                return

        if description:
            recording["description"] = description
        else:
            description, ok = QInputDialog.getText(None, "Recording", "Description:")

            # If the user did not select 'ok', ignore
            if not ok:
                return None

            recording["description"] = description

        recording.dump_parameters()

        ## TODO: Set the measurement_id!!!
        recording["measurement_id"] = self.measurement_id

        # Save the recording informations
        # with DB() as session:
        #    rec = recording.as_recording(session)
        #    session.add(rec)

        # Save the data in the json file
        try:
            os.makedirs(self.recording_path, exist_ok=True)
            # Save the recording information
            recording.save(self.recording_path)

            # Rename the folder so that it doesn't get overriden
            # os.rename(
            BackgroundSaveThread.main().addMoveAction(
                self.recording_path,
                os.path.join(
                    config.output_dir_data,
                    foldername,
                ),
            )
        except Exception as e:
            logger.error(e)
            traceback.print_exception(e)

        return recording
