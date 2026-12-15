import copy
import abc
from typing import Any, Type, List
import numpy as np


import logging

logger = logging.getLogger(__name__)

import labpilot._logging as log


def resample(arr: np.ndarray, every: int):
    """Given an array, resample the data every `every` data point.

    Data are averaged to create a new datapoint.
    """
    end_nb = arr.shape[-1] // every
    stop = end_nb * every  # % every

    s: List[slice | int] = [slice(None)] * len(arr.shape)
    s[-1] = slice(None, stop)

    new_shape = (*arr.shape[:-1], end_nb, every)

    r = arr[tuple(s)].reshape(new_shape)
    m = np.mean(r, axis=-1)

    if stop < arr.shape[-1]:
        s[-1] = slice(stop, None)
        s_m = s.copy()
        s_m[-1] = -1

        # m[*s_m] = (np.sum(arr[*s], axis=-1) + every * m[*s_m]) / (
        #    arr.shape[-1] - stop + every
        # )
        m[tuple(s_m)] = (np.sum(arr[tuple(s)], axis=-1) + every * m[tuple(s_m)]) / (
            arr.shape[-1] - stop + every
        )

    return m


def get_numpy_array_size(arr: np.ndarray) -> int:
    """Returns the size of the array in bytes"""
    return arr.dtype.itemsize * int(np.prod(arr.shape))


class AbstractProperties(abc.ABC):
    """This class provides a mecanism to ensure that some properties are declared in subclasses.

    Subclasses must call the methods of this class to ensure that the desired properties are defined in subclasses
    """

    __dict__: dict

    def _check_for_property(self, name: str, type: Type | None = None):
        """Check that the current instance possesses a given property

        Args:
            name (str): Name of the property to check
            type (Type): Type of the property
        """
        if not hasattr(self, name):
            raise AttributeError(
                f"You must define the property `{name}` in class {self.__class__.__name__}. If you have defined it in the __init__(), you must do it BEFORE calling super().__init__()"
            )

        if type is not None and not isinstance(getattr(self, name), type):
            raise TypeError(
                f"The type of the property `{name}` must be `{type}` in class {self.__class__.__name__}. Obtained type: {getattr(self, name)}"
            )

    def _set_if_not_defined(self, name: str, value):
        """Set the value for a property if it is not already defined

        Args:
            name (str): Name of the property
            value (Any): Value to assign if the property is not already defined
        """
        if not hasattr(self, name):
            setattr(self, name, value)

    def _make_attribute_instance(self, attr: str, default: Any):
        """Make the given attribute local to the class


        Args:
            attr (str): Name of the attribute
            default (Any): Value to reset the class attribute to


        It is possible to define the class attributes:
            ```python
            class MyClass(AbstractProperties):
                graphs: List[AnObject] = []
            ```

            When we do this, the array `graphs` is shared among all instances of `MyClass`.

        One solution is the following:
            ```python
            class MyClass(AbstractProperties):

                def __init__(self) -> None:
                    self.graphs: List[AnObject] = []
            ```
            However, if subclasses must modify the `graphs` array, this should normally be done BEFORE the `__init__`, so the modifications can could be removed.

            This method provides a way to make the `graphs` array (and any objects saved as reference in memory) being declared as class attribute, while keeping them local to each instance.

        """

        if attr in type(self).__dict__ and attr not in vars(self):
            setattr(self, attr, copy.copy(getattr(type(self), attr)))
            setattr(type(self), attr, default)
