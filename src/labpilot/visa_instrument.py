"""Base functionality for instruments that communicate through PyVISA.

This module provides the :class:`VisaInstrument` base class, which centralises
the PyVISA machinery shared by all instruments of a LabPilot project:

- **Shared resource manager**: A single :class:`pyvisa.ResourceManager` is created
  lazily and shared by every instrument (see :meth:`VisaInstrument._get_main_rm`).
  It is deliberately kept alive for the whole application lifetime and closed once
  at shutdown (see ``labpilot.MainLoopHandler``). Sharing one manager avoids the
  overhead of opening/closing it per resource and improves stability.
- **Exclusive access**: Instrument resources are opened with an exclusive VISA
  lock so that no other application can grab the hardware while LabPilot is
  running (see :meth:`VisaInstrument.connect_scpi`).
- **GUI helpers**: Ready-made widgets to select the instrument port and to refresh
  the list of available VISA resources
  (:meth:`VisaInstrument.setup_parameters`, :meth:`VisaInstrument.update_ports`).

Typical usage
-------------
Inherit from this class (directly, or through
:class:`labpilot.scpi_instrument.SCPIInstrument`) in your instrument-specific
implementation, then use ``self.rm`` or :meth:`VisaInstrument.connect_scpi` to
open and talk to the hardware. Use ``self.lock`` to serialise concurrent access
to the instrument from several threads.
"""

import logging
from typing import List, cast
import pyvisa
from pyvisa.constants import AccessModes
import threading

logger = logging.getLogger(__name__)

from PySide6.QtWidgets import QWidget
import labpilot.GUI.objects as gui_obj
from labpilot.GUI.binding import SavedBinding
from labpilot.GUI.parameters import GUIParameter


class VisaInstrument:
    """Base class for instruments that communicate using PyVISA.

    Inherit from this class if you need access to port management, the shared
    PyVISA resource manager, or the standard SCPI connection helpers.

    Attributes:
        name: Friendly name used to refer to the instrument during execution.
            Subclasses should set it (e.g. in ``__init__``) so that it can be
            used in logs, GUI labels and saved metadata.
        lock: Reentrant lock (``threading.RLock``) that subclasses should use to
            serialise access to the instrument. A reentrant lock allows the same
            thread to re-acquire it without deadlocking, which is important
            because instrument calls can recursively trigger other locked code.
        rm: The shared :class:`pyvisa.ResourceManager` instance, assigned in
            ``__init__`` from :meth:`_get_main_rm`.
    """

    name: str
    __resource_manager: pyvisa.ResourceManager | None = None
    lock: threading.RLock = (
        threading.RLock()
    )  # Use a reentrant lock to allow a thread to re-acquire the lock without creating a deadlock and indefinitely blocking the thread

    @SavedBinding
    def port(self) -> str:
        """VISA port/resource string where the instrument is connected.

        Returns:
            str: The port of the instrument. The default implementation returns
                an empty string; subclasses may override it to provide a real
                default port.

        Note:
            This is a :class:`~labpilot.GUI.binding.SavedBinding`: its value is
            persisted across sessions in the local storage (and can be bound to
            a GUI widget), but it is NOT written to the recording's ``info.json``.
        """
        return ""

    @classmethod
    def _get_main_rm(cls) -> pyvisa.ResourceManager:
        """Return the process-wide shared PyVISA resource manager.

        The manager is created on first use and shared by every instrument, so
        that all resources are enumerated and opened through the same VISA
        session. It is closed once at application shutdown (see
        ``labpilot.MainLoopHandler.MainLoop.launch_main_thread``).

        Returns:
            pyvisa.ResourceManager: The shared resource manager instance.
        """
        if VisaInstrument.__resource_manager is None:
            VisaInstrument.__resource_manager = pyvisa.ResourceManager()

        return VisaInstrument.__resource_manager

    def __init__(self) -> None:
        """Attach the shared resource manager to this instrument as ``self.rm``.

        Subclasses that override ``__init__`` should call ``super().__init__()``
        before using ``self.rm``.
        """
        self.rm = self._get_main_rm()

    def connect_scpi(
        self, port: str, read_termination="\n", write_termination="\n"
    ) -> pyvisa.resources.MessageBasedResource:
        """Open a connection to an SCPI instrument.

        The resource is opened with ``AccessModes.exclusive_lock``, which prevents
        the instrument from being opened by another service/class/application
        while this connection is alive.

        Args:
            port: The VISA resource string of the instrument (e.g.
                ``"TCPIP::192.168.0.10::INSTR"`` or a serial/USB resource).
            read_termination: Terminator appended when reading from the
                instrument. Defaults to ``"\\n"``.
            write_termination: Terminator appended when writing to the
                instrument. Defaults to ``"\\n"``.

        Returns:
            pyvisa.resources.MessageBasedResource: The opened message-based
                instrument resource, ready to ``write``/``query`` SCPI commands.
        """
        instrument = self.rm.open_resource(
            port,
            access_mode=AccessModes.exclusive_lock,
            read_termination=read_termination,
            write_termination=write_termination,
        )
        self.resource = cast(pyvisa.resources.MessageBasedResource, instrument)
        return self.resource

    def disconnect(self, resource: pyvisa.Resource):
        """Close a VISA resource opened with :meth:`connect_scpi`.

        The resource is cleared (flushing any pending operation) and then closed.
        The shared resource manager is deliberately left open: closing it here
        would force its re-creation on the next connection, so it is closed once
        at the end of the application instead (see
        ``labpilot.MainLoopHandler.MainLoop.launch_main_thread``).

        Args:
            resource: The :class:`pyvisa.Resource` to close.
        """
        # Closes the resource manager if all the resources have been closed -> I would need to re-create a new resource manager. So it's better to close it once at the end of the my application (done in MainLoopHandler)
        # if len(self.rm.list_opened_resources()) > 0:
        #    self.rm.close()
        try:
            resource.clear()
        finally:
            resource.close()

    def update_ports(self):
        """Refresh the list of available VISA resources in the GUI.

        Re-enumerates the resources through the shared resource manager and
        updates the ``port_combobox`` widget (if one was created by
        :meth:`setup_parameters`), keeping the currently selected port if it is
        still available. Safe to call before the GUI exists: the combobox update
        is skipped when no ``port_combobox`` attribute is present.
        """
        logger.debug("Refreshing ports")
        values = list(self.rm.list_resources())
        current_value = (
            self.port.get()
        )  # It cannot know it in the beginning, because the combo is empty...

        if hasattr(self, "port_combobox"):
            self.port_combobox.update_values(values)
            self.port_combobox.setCurrentValue(current_value, default=0)

    def setup_parameters(
        self,
        frame: QWidget,
        parameters: List[GUIParameter],
        show_combobox: bool = True,
        show_refresh_button: bool = True,
    ):
        """Add the port-selection GUI widgets to a parameter list.

        This is a convenience helper for instrument classes that need to let the
        user pick a VISA port in the GUI. It appends the corresponding
        :class:`~labpilot.GUI.parameters.GUIParameter` entries to ``parameters``
        so that they are picked up by the standard parameter layout.

        Args:
            frame: The parent Qt widget in which the controls are created.
            parameters: The list of GUI parameters to append to (modified
                in place).
            show_combobox: If ``True``, add a combobox bound to the instrument's
                :attr:`port` binding, listing the available VISA resources.
                Defaults to ``True``.
            show_refresh_button: If ``True``, add a button that re-enumerates the
                VISA resources via :meth:`update_ports`. Defaults to ``True``.
        """
        if show_combobox:
            # Serial Port
            self.port_combobox = gui_obj.Combobox(
                frame,
                label="Serial Port:",
                current_value=self.port,
                values=[""],
            )
            port_parameter = GUIParameter(widget=self.port_combobox)
            self.update_ports()

            parameters.append(port_parameter)

        if show_refresh_button:
            parameters.append(
                GUIParameter(
                    widget=gui_obj.ButtonWidget(
                        frame, text="Refresh Ports", action=self.update_ports
                    )
                )
            )
