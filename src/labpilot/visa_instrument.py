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
    """Base class for instrument that communicate using pyvisa.

    Inherite from this class if you need to access to port management etc.
    """

    name: str
    __resource_manager: pyvisa.ResourceManager | None = None
    lock: threading.RLock = (
        threading.RLock()
    )  # Use a reentrant lock to allow a thread to re-acquire the lock without creating a deadlock and indefinitely blocking the thread

    @SavedBinding
    def port(self) -> str:
        """Port where the OSA is"""
        return ""

    @classmethod
    def _get_main_rm(cls) -> pyvisa.ResourceManager:
        if VisaInstrument.__resource_manager is None:
            VisaInstrument.__resource_manager = pyvisa.ResourceManager()

        return VisaInstrument.__resource_manager

    def __init__(self) -> None:
        self.rm = self._get_main_rm()

    def connect_scpi(
        self, port: str, read_termination="\n", write_termination="\n"
    ) -> pyvisa.resources.MessageBasedResource:
        """
        Connects to an SCPI instrument using exclusive access to the instrument and prevent that the instrument is being opened by another service/class/application
        """
        instrument = self.rm.open_resource(
            port,
            access_mode=AccessModes.exclusive_lock,
            read_termination=read_termination,
            write_termination=write_termination,
        )
        return cast(pyvisa.resources.MessageBasedResource, instrument)

    def disconnect(self, resource: pyvisa.Resource):
        # Closes the resource manager if all the resources have been closed -> I would need to re-create a new resource manager. So it's better to close it once at the end of the my application (done in MainLoopHandler)
        # if len(self.rm.list_opened_resources()) > 0:
        #    self.rm.close()
        try:
            resource.clear()
        finally:
            resource.close()

    def update_ports(self):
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
