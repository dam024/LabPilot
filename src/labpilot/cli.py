"""Command line interface for project management.

This module implements the ``labpilot`` command line tool, which provides the
following sub-commands:

- ``labpilot init``: initialize a new LabPilot project in the current working
  directory (see :func:`project_init`). Creates a ``main.py`` entry point, a
  ``config.ini`` and copies the example source files into a ``src/`` folder.
- ``labpilot update``: upgrade the installed ``labpilot`` package to its latest
  version (see :func:`labpilot._tools.updates.update`).
- ``labpilot version``: print the currently installed version of LabPilot.
- ``labpilot aggregate``: aggregate the raw ``output_xx.npy`` files produced by
  the readers into a single ``data.npy`` per recording (see
  :mod:`labpilot._tools.aggregate`). This should be run regularly to keep the
  data folders manageable, since readers can quickly generate thousands of files.

The entry point is :func:`main`, which parses the arguments with ``argparse``
and dispatches to the corresponding implementation.
"""

import argparse
import os
from pathlib import Path
import shutil
from importlib.resources import files, as_file

import logging
from labpilot._logging import setup_logging
from labpilot._tools.updates import get_version, update
import labpilot._tools.aggregate as aggregate
from labpilot import config

# Code to place in the main.py file
CODE_MAIN_PY = """
#!/usr/bin/env python
import os


def main():
    \"\"\"Run administrative tasks.\"\"\"
    os.environ.setdefault("LABPILOT_PROJECT_DESCRIPTION", "!!DESC!!")
    try:
        import labpilot
    except ImportError as exc:
        raise ImportError(
            "Couldn't import LabPilot. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    labpilot.main()


if __name__ == "__main__":
    main()

"""
"""Template for the ``main.py`` file created by :func:`project_init`.

The ``!!DESC!!`` placeholder is replaced by the user-provided project
description, which is exposed to the application through the
``LABPILOT_PROJECT_DESCRIPTION`` environment variable.
"""


def project_init(
    path: str | Path = "",
    desc: str | None = None,
    source_files: str | None = None,
    force: bool = False,
) -> bool:
    """Initialize a project in the current working directory

    Creates the standard project layout:

    - ``main.py``: the application entry point, generated from the
      :data:`CODE_MAIN_PY` template with the project description embedded,
    - ``config.ini``: copied from the packaged example configuration,
    - ``src/``: folder containing the example Python source files shipped with
      the package (or with ``source_files``),
    - ``tests/``: empty package folder with an ``__init__.py``.

    Args:
        path: Root folder of the project. Defaults to ``""`` (the current
            working directory).
        desc: Description of the project, embedded in the generated ``main.py``
            as ``LABPILOT_PROJECT_DESCRIPTION``. If ``None``, the user is
            prompted for it interactively.
        source_files: Folder from which the example ``.py`` files are copied
            into ``src/``. If ``None``, the files packaged with LabPilot
            (``labpilot_data``) are used.
        force: If ``False`` (the default) and a ``main.py`` already exists in
            ``path``, nothing is created and ``False`` is returned. If ``True``,
            existing files are overwritten -- use with care, this can lead to
            data loss.

    Returns:
        bool: ``True`` if the project was initialized, ``False`` if the
            initialization was skipped because ``main.py`` already exists and
            ``force`` is ``False``.
    """

    def create_file(path: Path, content: str):
        """Write ``content`` to ``path``, creating/overwriting the file."""
        with open(path, "w+") as f:
            f.write(content)

    # Ask for a description if not given
    if desc is None:
        desc = input("Please, enter a description for your project:")

    # Works with Path objects
    if not isinstance(path, Path):
        path = Path(path)

    if source_files is None:
        # Data folder of the package - where are stored all the pre-written files
        resource = files("labpilot")

        with as_file(resource) as p:
            data_folder = Path(p).parent / "labpilot_data"
    else:
        data_folder = Path(source_files)

    main_path = path / "main.py"

    if not force and main_path.exists():
        return False

    # Create the main file
    main_path = path / "main.py"
    data = CODE_MAIN_PY.replace("!!DESC!!", desc)
    create_file(main_path, data)

    # Create the config file
    config_file = path / "config.ini"
    content = data_folder / "config.ini"
    create_file(config_file, content.read_text())

    code_folder = path / "src"
    code_folder.mkdir(exist_ok=True, parents=True)
    # Copy all example python files in an 'src/' folder
    for f in os.listdir(data_folder):
        p = data_folder / Path(f)
        if p.suffix == ".py":
            shutil.copyfile(p, code_folder / f)

    # Create the tests directory and set an empty __init__.py
    test_dir = path / "tests"
    test_dir.mkdir(exist_ok=True)
    create_file(test_dir / "__init__.py", "")

    return True


def main():
    """Entry point of the ``labpilot`` command line tool.

    Parses the command line (see the module docstring for the list of
    sub-commands), sets up logging at ``INFO`` level and dispatches to the
    corresponding implementation:

    - ``init``: calls :func:`project_init` (with ``--force`` when requested)
      and reports the result.
    - ``update``: upgrades the installed package via
      :func:`labpilot._tools.updates.update`; unless ``--force`` is given, the
      user is asked for confirmation first.
    - ``version``: prints the installed LabPilot version.
    - ``aggregate``: reads the given configuration file, resolves the maximum
      aggregated file size (``--max-size`` flag, falling back on the
      ``aggregation_max_file_size`` config option, itself falling back on
      ``-1`` = no limit) and aggregates the freshly recorded data
      (``config.output_dir``) and, with ``--all``, the already archived data
      (``data_analysis_folder``). When the raw ``output_xx.npy`` files are
      deleted without keeping a ZIP archive, the user is asked for confirmation.

    Exits with an error message for unknown commands.
    """
    # To create a default parser and parse things properly
    class CustomArgumentParser(argparse.ArgumentParser):
        """Argument parser that preserves the formatting of help descriptions.

        Uses :class:`argparse.RawDescriptionHelpFormatter` by default so that
        multi-line ``description``/``help`` strings keep their layout.
        """

        def __init__(self, *args, **kwargs):
            """Create the parser, defaulting to the raw-description formatter."""
            kwargs.setdefault(
                "formatter_class",
                argparse.RawDescriptionHelpFormatter,
            )
            super().__init__(*args, **kwargs)

    parser = CustomArgumentParser(
        description="LabPilot Administration tools. This command line tool interface allows you to manage your project",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Specific commands: ")

    # Init parser
    init_parser = subparsers.add_parser(
        "init", help="Initialize a project in the current working directory"
    )
    init_parser.add_argument(
        "-d",
        "--description",
        required=False,
        type=str,
        help="Description of the project",
    )

    init_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Force the initialization of the project. IMPORTANT: Use this option with care, because it will overrite files already presents and can lead to data loss",
    )

    # Update parser
    update_parser = subparsers.add_parser(
        "update", help="Automatically update `LabPilot` to its latest version"
    )
    update_parser.add_argument(
        "-f", "--force", action="store_true", help="Skip the validation step"
    )

    # Version parser
    version_parser = subparsers.add_parser(
        "version", help="Show the current version of LabPilot"
    )

    # Aggregate Parser
    aggregate_parser = subparsers.add_parser(
        "aggregate",
        help="Aggregates all the data files generated by the readers (output_xx.npy) into a single data.npy. Must be run regularly to clean the data folders!",
        description=aggregate.__doc__,
    )

    aggregate_parser.add_argument(
        "config",
        help="Path to the configuration used during the data recording. This argument is necessary to be able to identify which folders needs to be checked",
    )

    aggregate_parser.add_argument(
        "-z",
        "--no-zip",
        action="store_true",
        help="If this flag is given, the ZIP file containing the raw `output_xx.npy` files will NOT be created. Note: If you don't give the -d flag, they will be deleted anyway!!!",
    )
    aggregate_parser.add_argument(
        "-d",
        "--no-delete",
        action="store_true",
        help="If this flag is given, the raw `output_xx.npy` files will NOT be deleted",
    )
    aggregate_parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="If this flag is used, the aggregation will be performed for both the `output_directory` and the `data_analysis_folder` (see config file)",
    )
    aggregate_parser.add_argument(
        "--max-size",
        required=False,
        type=int,
        help="Maximal size in bytes for the aggregated file. The data will be split in multiple files if the total size exceeds this limit. A value of `-1` indicates no maximal size. The minimum size is the size of a single `output_xx.npy` file. If this parameter is not specify, it will take the value from the config file (Section: GENERAL, option: aggregation_max_file_size) and, if that is not specified either, fallback on the default value of -1",
    )

    # Parse the arguments
    args = parser.parse_args()

    # Setup up logging
    logger = setup_logging(level=logging.INFO)

    # Execute
    if args.command == "init":
        if args.description != "":
            ret = project_init(desc=args.description, force=args.force)
        else:
            ret = project_init(force=args.force)

        if ret:
            print("Your project has been initialized!")
        else:
            print(
                "The project has already been initialized. Consider forcing a new initialization if this is really what you want."
            )
    elif args.command == "update":
        if not args.force:
            inp = ""
            while inp.lower() not in ["n", "y"]:
                inp = input("Do you want to proceed to the update? [y/N]")

        update()

    elif args.command == "version":
        print(get_version())
    elif args.command == "aggregate":
        assert Path(
            args.config
        ).exists(), f"The config file {args.config} does not exist!"
        config.read(args.config)
        # Arguments handling
        zip_save = not args.no_zip
        delete_detail_files = not args.no_delete

        if not zip_save and delete_detail_files:
            v = ""
            while v.lower() not in ["n", "y"]:
                print(
                    "Are you really sure you want to delete the raw detail files (output_xx.npy) without creating a ZIP file? (If ZIP files exists, they will be deleted)"
                )
                v = input("Do you wish to continue? [y/N]")

            # Quit if the use desides so
            if v.lower() == "n":
                exit()

        # Find the max size
        MAX_SIZE = args.max_size or config.getint(
            "GENERAL", "aggregation_max_file_size", fallback=-1
        )

        # Freshly taken data
        if os.path.exists(config.output_dir):
            aggregate.aggregate(
                config.output_dir,
                zip_save=zip_save,
                delete_detail_outputs=delete_detail_files,
            )

        # Already saved data
        data_analysis = config.get("GENERAL", "data_analysis_folder")
        if os.path.exists(data_analysis) and args.all:
            aggregate.aggregate(
                data_analysis,
                zip_save=zip_save,
                delete_detail_outputs=delete_detail_files,
            )
    else:
        print(f"Error: Unknown command `{args.command}`")
        exit()
