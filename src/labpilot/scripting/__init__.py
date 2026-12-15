"""Scripting interface: drive the LabPilot application from your own scripts.

Importing this package gives you the main scripting entry points
(re-exported from :mod:`labpilot.scripting.data_access`):

* ``begin_scripting_with(config_path, control_thread=...)`` -- boot the
  application and run your automation recipe
* ``get_reader(Type)`` / ``get_view(Type)`` -- fetch the live instances used
  by the running application
* ``list_recording_folders`` / ``list_experiment_folders`` / ``read_data`` --
  locate and load previously recorded data

See ``src/scripting_example.py`` for a complete tutorial and the README
("Scripting / Automating Experiments") for documentation.
"""
from labpilot.scripting.data_access import *