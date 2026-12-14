"""Common SCPI instrument functionality for TCP/IP-based instrument communication.

This module provides a base class `SCPIInstrument` that handles the common
interaction with SCPI-compatible instruments over TCP/IP socket connections.

The class is designed to be inherited by specific instrument readers (like
`OscilloscopeReader` and `TemperatureHumidityReader`) and provides the
following functionality:

- TCP/IP connection management through the shared PyVISA resource manager
  (the resource is opened as ``TCPIP::<ip>::INSTR`` with an exclusive lock)
- SCPI command sending and response receiving
- Timeout handling
- Command newline termination
- Resource cleanup on disconnection

Transport is handled by PyVISA: this class inherits from
:class:`labpilot.visa_instrument.VisaInstrument` and uses its
``connect_scpi`` helper to open the underlying message-based resource, which is
stored on the instance as ``self.sds``.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
import socket
import time
from typing import TYPE_CHECKING, Any, Optional

import logging

from labpilot.visa_instrument import VisaInstrument

logger = logging.getLogger(__name__)

from labpilot import config


class SCPIInstrument(VisaInstrument, ABC):
    """
    Base class for instruments that communicate via SCPI over TCP/IP.

    This class handles the common functionality for interacting with
    SCPI-compatible instruments connected via Ethernet (TCP/IP). It provides:

    - Connection management (connect/disconnect) through the shared PyVISA
      resource manager inherited from :class:`labpilot.visa_instrument.VisaInstrument`
    - SCPI command sending with proper newline termination
    - Response reading (for queries like "?")
    - Timeout handling
    - Resource cleanup

    Attributes:
        name: Friendly name of the instrument, used to refer to it during
            execution of the program (logs, GUI labels, metadata).
        IP: The IP address of the instrument.
        TIMEOUT: Declared command timeout in milliseconds. Note: ``connect()``
            currently hard-codes a 5-second timeout on the underlying VISA
            resource and does not read this attribute.
        sds: The underlying PyVISA message-based resource (the open
            connection). ``None`` when the instrument is not connected; it is
            assigned by :meth:`connect` and cleared by :meth:`disconnect`.
    """

    IP: str
    TIMEOUT: int = 30000  # Default timeout: 30 seconds

    def __init__(self, name: str, ip: str) -> None:
        """
        Initialize the SCPI instrument.

        Args:
            name: Friendly Name of the instrument. This is a name for refering to it during execution of the program
            ip: The IP address of the instrument.
        """
        self.name = name
        self.IP = ip

        # Initialize Resource Manager
        super().__init__()

    @property
    def is_connected(self) -> bool:
        """
        Check if the instrument socket is connected.

        Returns:
            bool: True if connected, False otherwise.
        """
        return self.sds is not None

    def connect(self) -> bool:
        """
        Establish connection to the instrument.

        Opens the instrument as the VISA resource ``TCPIP::<IP>::INSTR`` with
        exclusive access (see
        :meth:`labpilot.visa_instrument.VisaInstrument.connect_scpi`), then
        configures the resource timeout and chunk size.

        Returns:
            bool: True if connection was successful. On failure the error is
                logged, ``self.sds`` is left as ``None`` and ``False`` is
                returned (the exception is not propagated).
        """
        try:
            self.sds = self.connect_scpi(f"TCPIP::{self.IP}::INSTR")
            self.sds.timeout = 5000  # 5s
            self.sds.chunk_size = 20 * 1024 * 1024
            logger.debug(f"Connected to instrument at {self.IP}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to instrument at {self.IP}: {e}")
            self.sds = None
            return False

    def disconnect(self) -> None:
        """
        Close the connection to the instrument and clean up resources.

        Closes the underlying VISA resource if it exists and resets
        ``self.sds`` to ``None``. The shared PyVISA resource manager is
        deliberately left open (it is closed once at application shutdown by
        ``labpilot.MainLoopHandler``).
        """
        if self.sds:
            try:
                super().disconnect()
                self.sds = None
                logger.info(f"{self.name} disconnected")
            except Exception as e:
                logger.warning(f"Error closing socket: {e}")

    def send_command(self, command: str) -> str:
        """
        Send an SCPI command to the instrument and optionally read the response.

        SCPI commands are sent as newline-terminated strings. Commands that are
        expected to return data are detected heuristically: any command
        containing ``"?"`` or ending with ``"DAT2"`` is treated as a query and
        its response is read and returned; all other commands are treated as
        fire-and-forget.

        If the instrument is not connected, the command is silently ignored and
        an empty string is returned.

        Args:
            command: The SCPI command to send (without newline).

        Returns:
            str: The response from the instrument (stripped), or empty string if no
                response was expected or if connection failed.

        Raises:
            socket.timeout: If the command or response times out.
            ConnectionError: If the connection is lost during communication.
                The instrument is disconnected in that case.
        """
        if self.sds is None or not self.is_connected:
            return ""

        try:
            # Send the command with newline termination (SCPI protocol)
            self.sds.write(command)

            # Check if this is a query or a command expecting a response
            needs_response = "?" in command or command.endswith("DAT2")

            if needs_response:
                # Read the response
                raw_bytes = self.sds.read_raw().strip()

                logger.debug(f"SCPI command: {command}. Response: {raw_bytes.decode()}")
                return raw_bytes.decode()
            else:
                # Command with no response
                logger.debug(f"SCPI command: {command}. No response expected.")
                return ""
        except socket.timeout:
            logger.error(f"Command timed out: {command}")
            raise
        except ConnectionError as e:
            logger.error(f"Connection lost while sending command: {command}")
            self.disconnect()
            raise
        except Exception as e:
            logger.error(f"Error sending command {command}: {e}")
            raise

    @abstractmethod
    def setup(self) -> None:
        """
        Execute a few initial configuration commands.

        Subclasses should override this method to implement their own
        initialization sequence. By default, this does nothing.
        """
        # Default implementation: do nothing
        # Subclasses should override this for instrument-specific setup
        pass


# Type aliases for convenience
class SCPIInstrumentSocketMixin:
    """
    Mixin class for SCPI instruments that use socket connections.

    This is a marker class to indicate that a class uses socket-based
    communication with SCPI commands.
    """

    pass
