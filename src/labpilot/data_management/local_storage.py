"""Persistent key-value storage of application settings between sessions.

This module provides :class:`LocalStorage`, a thin wrapper around a RocksDB
key-value store (``rocksdict.Rdict``) used to persist user preferences and
application state across sessions (selected view, stream settings, instrument
ports, ...).

Key design points:

- The database lives in the ``.local_storage`` folder at the root of the
  project (configurable through the ``local_storage_path`` config option).
- Only ONE process should hold write access at a time. Instances created with
  ``write_access=False`` open the database in RocksDB *secondary* mode against
  a temporary directory, which allows read-only simultaneous access from
  several instances.
- Access the storage through the :meth:`LocalStorage.main` class method, never
  by instantiating the class directly. Keys are automatically namespaced by the
  owning class (see :meth:`LocalStorage._build_key`).
"""

from typing import Any, Type
from pathlib import Path
from rocksdict import DbClosedError, Rdict, AccessType
import os
import threading
import uuid

import logging

logger = logging.getLogger(__name__)

from labpilot import config


class LocalStorage:
    """This class handles storage of data locally.

    Note:
    Data are stored in the `.local_storage` folder at the root of the project

    Attributes:
        _global: Class-level reference to the singleton instance, managed by
            :meth:`main`.
        _global_lock: Class-level lock ensuring that the singleton instance is
            created only once, even when :meth:`main` is called concurrently
            from several threads. Without it, two threads could both pass the
            `_global is None` check and open two RocksDB handles on the same
            database folder, which RocksDB rejects with a lock error.
        db: The underlying :class:`rocksdict.Rdict` database. Opened with write
            access when requested, otherwise in RocksDB secondary (read-only)
            mode.
    """

    _global = None
    _global_lock = threading.Lock()

    def __init__(self, write_access: bool):
        """NEVER instantiate this class directly! Always use the `main()` class method!

        Args:
            write_access: If ``True``, open the database with write access
                (read/write). If ``False``, open it in RocksDB *secondary* mode
                (read-only), using a temporary directory next to the database
                for the secondary instance state. If the database location does
                not exist yet, it is created with write access regardless of
                this flag.

        Exits:
            The process is terminated if the database cannot be opened, which
            typically means another instance already holds the write lock.
        """
        try:
            if write_access or not self.location.exists():
                self.db = Rdict(str(self.location))
            else:
                # self.db = Rdict(self.location, access_type=AccessType.read_only())
                tmp_db = self.location.parent / "temporary"
                tmp_db.mkdir(parents=True, exist_ok=True)
                self.db = Rdict(
                    str(self.location),
                    access_type=AccessType.secondary(str(tmp_db)),
                )
        except Exception:
            logger.error(
                f"Another instance having write access to the local storage is probably already running. Please, close it and try again"
            )
            exit()

    def __del__(self):
        """Close the underlying database on garbage collection.

        The singleton reference is reset ONLY if it still refers to this
        instance, so that a new instance can be created afterwards. An outdated
        instance that is garbage collected later must NOT discard a newer
        singleton: doing so would allow a second database handle to be opened
        while the first one is still alive (RocksDB lock error).
        ``DbClosedError`` is ignored (the database may already be closed).
        """
        try:
            if hasattr(self, "db"):
                self.db.close()
        except DbClosedError:
            pass
        finally:
            if self.__class__._global is self:
                self.__class__._global = None

    @property
    def location(self) -> Path:
        """Path of the RocksDB database folder.

        Returns:
            Path: ``<local_storage_path>/preferences``, where
                ``local_storage_path`` is read from the ``GENERAL`` section of
                the configuration (default: ``.local_storage``).
        """
        return (
            Path(config.get("GENERAL", "local_storage_path", fallback=".local_storage"))
            / "preferences"
        )

    @classmethod
    def main(cls) -> "LocalStorage":
        """Returns the main instance of the local storage.

        NEVER instantiate this class directly. Always use this method!

        The instance is created on first use with write access following
        :data:`config.request_write_local_storage` (which is only requested
        during a simulation, i.e. when reading a recording).

        Returns:
            LocalStorage: The process-wide singleton instance. This method is
                safe to call from any thread: the singleton is created at most
                once, even under concurrent access.
        """
        with cls._global_lock:
            if cls._global is None:
                cls._global = LocalStorage(
                    write_access=config.request_write_local_storage
                )  # Request Write access only if there is a simulation

            return cls._global

    def has_write_access(self) -> bool:
        key = f"__write_test_{uuid.uuid4().hex}"

        try:
            self.db[key] = True
            del self.db[key]
            return True
        except Exception:
            return False

    def _build_key(self, owner: object | Type, key: str) -> str:
        """Build the namespaced database key for an owner/key pair.

        Args:
            owner: The object (or class) owning the value. Its class name is
                used as the key namespace, so that different classes cannot
                collide on the same ``key``.
            key: The logical name of the stored value.

        Returns:
            str: The full database key, ``"<ClassName>.<key>"``.
        """
        if isinstance(owner, Type):
            return f"{owner.__name__}.{key}"
        else:
            return f"{owner.__class__.__name__}.{key}"

    def set(self, owner: object | Type, key: str, value: Any):
        """Store a value in the local storage.

        Args:
            owner: The object (or class) owning the value; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the value.
            value: The value to store. It must be serializable by RocksDB.
        """
        full_key = self._build_key(owner, key)
        self.db[full_key] = value

    def get(self, owner: object | Type, key: str) -> object:
        """Retrieve a value from the local storage.

        Args:
            owner: The object (or class) owning the value; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the value.

        Returns:
            object: The stored value.

        Raises:
            KeyError: If no value is stored for the given owner/key pair. Use
                :meth:`has_value` to check first.
        """
        full_key = self._build_key(owner, key)
        return self.db[full_key]

    def has_value(self, owner: object | Type, key: str) -> bool:
        """Indicates if the current key is saved for the given object in the local storage

        Args:
            owner: The object (or class) owning the value; used to namespace
                the key (see :meth:`_build_key`).
            key: The logical name of the value.

        Returns:
            bool: ``True`` if a value is stored for the given owner/key pair.
        """
        full_key = self._build_key(owner, key)
        return full_key in self.db
