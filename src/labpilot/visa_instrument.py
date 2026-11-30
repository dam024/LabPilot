import logging
from typing import List
import pyvisa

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

    @SavedBinding
    def port(self) -> str:
        """Port where the OSA is"""
        return ""

    def __init__(self) -> None:
        self.rm = pyvisa.ResourceManager()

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
