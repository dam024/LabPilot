"""JSON metadata persistence for measurements and recordings.

This module provides the metadata containers that are written as ``info.json``
files next to the recorded data:

- :class:`Infos`: a dict-like container validated against a whitelist of
  authorized keys, serialized to/from JSON with a ``__type__`` tag so that the
  original class can be checked when loading.
- :class:`ParametrizedInfos`: extends :class:`Infos` with a namespace of
  per-object parameters (collected from the application's bindings) that can be
  applied back to the running application.
- :class:`RecordingInfos`: the concrete container used for recordings (see
  :mod:`labpilot.recording_manager`), including conversion to the SQLAlchemy
  :class:`~labpilot.data_management.datamodel.Recording` model.

Serialization of non-JSON-native values (e.g. ``datetime``) is handled by
:func:`labpilot.data_management.type_extension_support.serialize` /
:func:`~labpilot.data_management.type_extension_support.deserialize`.
"""

from typing import Any, Dict, List, Type
import json
import os

import logging

logger = logging.getLogger(__name__)

from labpilot.data_management.type_extension_support import serialize, deserialize
from labpilot.data_management.database_manager import DB
from labpilot.data_management.datamodel import Recording

from labpilot.GUI.binding import BindingSupport


class ForbidenKeyError(Exception):
    """Exception raised when setting a key that is not authorized.

    Raised by :meth:`Infos.__setitem__` when the owning class defines an
    ``__authorized_keys__`` whitelist and the requested key is not part of it.
    """

    pass


class JSONImportError(Exception):
    """Exception raised when loading metadata of an unexpected type.

    Raised by :meth:`Infos.load` when the ``__type__`` tag stored in the JSON
    file does not match the name of the loading class.
    """

    pass


class Infos:
    """Dict-like container for JSON-serialized metadata.

    The container stores its values in a private dict and enforces, optionally,
    a whitelist of authorized keys (see ``__authorized_keys__``). The JSON
    representation embeds a ``__type__`` tag (the class name) and a version,
    so that :meth:`load` can verify that the file matches the expected class.

    Attributes:
        __authorized_keys__: Class-level whitelist of keys that may be set on
            instances of this class. ``None`` (the default) means that all keys
            are allowed. Subclasses that define a whitelist get
            :class:`ForbidenKeyError` enforcement for free.
        _values: The underlying dict holding the metadata.
    """

    __authorized_keys__: List[str] | None = None

    def __init__(self) -> None:
        """Initialize an empty metadata container."""
        self._values = {}

    def load(self, path: str, filename: str = "info.json"):
        """
        Load the parameters

        Args:
            path (str): Path to the folder containing the parameters
            filename (str): Name of the file containing the parameters. Important: This is _only_ the name of the file. Use the `path` parameter to specify the path to the folder containing that file!

        Raises:
            JSONImportError: If the ``__type__`` tag stored in the file does
                not match the name of this class.
            FileNotFoundError: If the file does not exist.
        """
        # try:
        with open(os.path.join(path, filename), "r") as f:
            values = json.load(f, object_hook=deserialize)

            if values["__type__"] != self.__class__.__name__:
                raise JSONImportError(
                    f"The file you tried to load does not contain data of the expected type. Obtained type: {values['__type__']}. Expected type: {self.__class__.__name__}"
                )
            self._values = values["values"]
        # except Exception as e:
        # logger.error(f"Error when opening file {path}")
        # logger.exception(e)

    def to_dict(self) -> dict:
        """Serialize the metadata to a JSON-ready dictionary.

        Returns:
            dict: A dict with the ``__type__`` tag (class name), the format
                ``version`` and the ``values`` payload.
        """
        return {
            "__type__": self.__class__.__name__,
            "version": "1.0.0",
            "values": self._values,
        }

    def to_json(self) -> str:
        """Serialize the metadata to a JSON string.

        Returns:
            str: The JSON representation produced by :meth:`to_dict`, using
                :func:`~labpilot.data_management.type_extension_support.serialize`
                for non-JSON-native values.
        """
        return json.dumps(self.to_dict(), default=serialize)

    def save(self, path_folder: str, filename: str = "info.json"):
        """
        Saves all the informations in the given directory

        Args:
            path (str): Path to the folder containing the parameters
            filename (str): Name of the file containing the parameters. Important: This is _only_ the name of the file. Use the `path` parameter to specify the path to the folder containing that file!
        """
        path = os.path.join(path_folder, filename)

        with open(path, "w") as f:
            json.dump(self.to_dict(), f, default=serialize)

    def __getitem__(self, index: str) -> Any:
        """Retrieve a metadata value by key.

        Args:
            index: The key of the value.

        Returns:
            Any: The stored value.

        Raises:
            KeyError: If the key is not present.
        """
        return self._values[index]

    def __setitem__(self, index: str, value: Any):
        """Store a metadata value by key.

        Args:
            index: The key of the value.
            value: The value to store.

        Raises:
            ForbidenKeyError: If the class defines an ``__authorized_keys__``
                whitelist and ``index`` is not part of it.
        """
        if self.__authorized_keys__ and index not in self.__authorized_keys__:
            raise ForbidenKeyError(
                f"You are not authorized to set the key `{index}` in object of class `{self.__class__.__name__}`. Authorized keys are: {self.__authorized_keys__}"
            )
        self._values[index] = value

    def __eq__(self, value: object, /) -> bool:
        """Compare the metadata of two containers of the same class.

        Args:
            value: The object to compare with.

        Returns:
            bool: ``True`` if ``value`` is an instance of the same class and
                both containers hold equal values. ``False`` otherwise (this
                includes comparison with objects of other types).
        """
        if not isinstance(value, self.__class__):
            return False

        return self._values == value._values


class ParametrizedInfos(Infos):
    """Metadata container with a namespace of per-object parameters.

    On top of the plain :class:`Infos` values, this container keeps a
    ``parameters`` sub-dictionary holding application parameters, keyed by
    ``"<ClassName>.<key>"`` (see :meth:`_build_key`). The parameters are
    collected from the application's bindings (see
    :class:`labpilot.GUI.binding.BindingSupport`) by :meth:`dump_parameters`
    and can be restored into the running application with
    :meth:`apply_parameters`.

    Attributes:
        _values: Inherits from :class:`Infos`; the ``"parameters"`` key is
            initialized with an empty dict in ``__init__``.
    """

    def __init__(self) -> None:
        """Initialize the container and its empty ``parameters`` namespace."""
        super().__init__()
        self._values["parameters"] = {}

    def _build_key(self, owner: object | Type, key: str) -> str:
        """Build the namespaced key for an owner/key parameter pair.

        Args:
            owner: The object (or class) owning the parameter; its class name
                is used as the namespace.
            key: The logical name of the parameter.

        Returns:
            str: The full parameter key, ``"<ClassName>.<key>"``.
        """
        if isinstance(owner, Type):
            return f"{owner.__name__}.{key}"
        else:
            return f"{owner.__class__.__name__}.{key}"

    def set_parameter(self, owner: object | Type, key: str, value: Any):
        """Store an application parameter in the container.

        Args:
            owner: The object (or class) owning the parameter; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the parameter.
            value: The value to store.
        """
        full_key = self._build_key(owner, key)
        self._values["parameters"][full_key] = value

    def get_parameter(self, owner: object | Type, key: str) -> object:
        """Retrieve an application parameter from the container.

        Args:
            owner: The object (or class) owning the parameter; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the parameter.

        Returns:
            object: The stored parameter value.

        Raises:
            KeyError: If the parameter is not present. Use :meth:`has_param`
                to check first.
        """
        full_key = self._build_key(owner, key)
        return self._values["parameters"][full_key]

    def has_param(self, owner: object | Type, key: str) -> bool:
        """Check whether an application parameter is stored in the container.

        Args:
            owner: The object (or class) owning the parameter; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the parameter.

        Returns:
            bool: ``True`` if the parameter is present.
        """
        full_key = self._build_key(owner, key)
        return full_key in self._values["parameters"]

    def apply_parameters(self):
        """Apply the currently saved parameters to the application

        Iterates over every registered parametrable (see
        :attr:`labpilot.GUI.binding.BindingSupport.parametrables`) and restores
        its values from this container.
        """
        for param in BindingSupport.parametrables.values():
            param.restore_values(self)

    def dump_parameters(self):
        """Read all parameters that must be auto_saved and load them in the current object

        Iterates over every registered parametrable (see
        :attr:`labpilot.GUI.binding.BindingSupport.parametrables`) flagged for
        auto-saving and stores its current value in this container. Called by
        :meth:`labpilot.recording_manager.RecordingManager.end_recording`
        before the recording metadata is written.
        """

        for param in BindingSupport.parametrables.values():
            param.save_values(self)

    def load(self, path: str, apply_parameters: bool = False):
        """Loads the parameters and apply them if required

        Args:
            path (str): Path to the recording folder to load parameters from
            apply_parameters (bool, optional): Indicates if we need to apply the parameters to all parametrables
        """
        super().load(path)

        if apply_parameters:
            self.apply_parameters()


class RecordingInfos(ParametrizedInfos):
    """This class is a data, session-independant representation of Recording

    You can use this object outside of the database, with the only downside that the measurement won't be accessible directly...

    The set of writable keys is restricted to the ``__authorized_keys__``
    whitelist; attempting to set any other key raises
    :class:`ForbidenKeyError`.
    """

    __authorized_keys__ = [
        "id",
        "description",
        "readers",
        "start",
        "end",
        "measurement_id",
        "parameters",
    ]

    def as_recording(self, session) -> Recording | None:
        """Convert the current object into a `Recording`. If an instance alread exists in the database, this instance will be queried and updated. The mapping is performed if the 'id' property is set

        Args:
            session: The SQLAlchemy session used to query/update the
                :class:`~labpilot.data_management.datamodel.Recording` row.

        Returns:
            Recording | None: The mapped :class:`Recording` instance (not added
                to the session by this method; the caller decides whether to
                commit it).
        """
        assert self.__authorized_keys__ is not None

        if "id" in self._values:
            recording = session.query(Recording, self["id"])
        else:
            recording = Recording()

        # Set the keys accordingly
        for key in self.__authorized_keys__:
            if key in self._values:
                setattr(recording, key, self[key])

        return recording
