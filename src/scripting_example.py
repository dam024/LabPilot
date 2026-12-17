"""
================================================================================
Tutorial: Automating a full experiment with the LabPilot scripting interface
================================================================================

This script demonstrates how to drive LabPilot programmatically ("scripting
mode") instead of clicking through the GUI. From a single Python script you can:

    1. Start the application and its experiment
    2. Configure reader/streamer parameters
    3. Start and stop data recordings (multiple times, with different parameters)
    4. Execute a measurement procedure and wait for it to finish
    5. Analyse the produced output files once everything is done

The overall structure is very simple and consists of two parts:

    * ``control_thread``     -- the automation recipe (defined below)
    * ``begin_scripting_with`` -- the entry point that boots the application
                                  and runs the recipe (at the bottom of the file)

Note that everything below assumes the project layout of this repository:
readers and views live in ``src/readers`` and ``src/views`` respectively.
================================================================================
"""

# ----------------------------------------------------------------------------------
# Step 0: imports
# ----------------------------------------------------------------------------------
# The main LabPilot package. ``getLogger`` gives us a standard Python logger that
# integrates with the LabPilot logging configuration set up later on.
import labpilot
from labpilot.scripting.controller import Controller

logger = labpilot.getLogger(__name__)

# The scripting module exposes the helper functions used to script the
# application: ``begin_scripting_with`` (the entry point) and the
# ``get_reader`` / ``get_view`` accessors used to obtain *the application's*
# instances -- not your own copies (see ``control_thread`` below).
import labpilot.scripting as scripting

# Our project-specific components. In a real project these would be your own
# streamers and views; here we use the example ones shipped with this project.
from src.readers import ExampleStreamer
from src.views import ExampleProcedure, TestView


def control_thread(controller: Controller):
    """Code that will control the data recording

    You can use this to record multiple measurements automatically!

    It differes from MeasurementProcedure, because the latest is used to take _a single measurement_. This script can control multiple of these measurements and even embed them!

    Tutorial notes
    --------------
    This function is the heart of the automation. ``begin_scripting_with``
    (called at the bottom of this file) will start the LabPilot application and
    run this function, passing it a :class:`~labpilot.scripting.controller.Controller`.

    * The ``controller`` lets you start/stop the experiment and the recordings.
    * Anything returned by this function is handed back by
      ``begin_scripting_with`` (see the ``result`` variable at the bottom),
      so you can use the return value to communicate back to the caller.
    * Because this runs in a separate thread, the main thread stays free --
      e.g. to display live feedback or to do analysis afterwards.
    """

    # ----------------------------------------------------------------------------------
    # Step 1: obtain references to the application's components
    # ----------------------------------------------------------------------------------
    # Get the objects that will get changed
    # IMPORTANT: Do not instantiate them yourself (e.g. ``ExampleStreamer()``),
    # or you won't be able to control the application! You must fetch the very
    # instances that the running application is actually using:
    #   * ``scripting.get_reader``  -> the active reader/streamer
    #   * ``scripting.get_view``    -> the active view/widget
    streamer = scripting.get_reader(ExampleStreamer)
    measurement_procedure = scripting.get_view(ExampleProcedure)
    view = scripting.get_view(TestView)

    # ----------------------------------------------------------------------------------
    # Step 2: choose what the user sees
    # ----------------------------------------------------------------------------------
    # (optional) Set the active view (for live check).
    # This only affects the GUI: it decides which view is displayed while the
    # script runs, which is handy to visually monitor an automated run.
    controller.set_active_view(view)

    # ----------------------------------------------------------------------------------
    # Step 3: configure the measurement parameters
    # ----------------------------------------------------------------------------------
    # Sets a parameter to change in the reader (in this example, this is a
    # ``Binding``, so the modification will be applied automatically, but you
    # need to make sure that this will change in your instrument).
    #
    # Depending on how the reader parameter is defined, assigning to it may be
    # applied immediately (like this ``Binding``) or only take effect later --
    # check your instrument/view implementation.
    streamer.value = 1.0

    # ----------------------------------------------------------------------------------
    # Step 4: run the experiment and record the first dataset
    # ----------------------------------------------------------------------------------
    # Start the experiment (this boots the application and initialises the
    # readers/views).
    controller.start_experiment()

    # Start recording
    # Note: if the experiment hasn't been started, it will start it automatically!
    controller.start_recording()

    # Wait for data to be completed.
    # In this simple example we just sleep for 5 seconds; for real
    # measurements you would typically wait for a condition (file complete,
    # signal acquired, ...) instead of a fixed duration.
    controller.sleep(5)

    controller.can_stop()

    # Stop the recording.
    # ``foldername`` selects the output folder and ``description`` is free text
    # metadata stored alongside the data.
    controller.stop_recording(
        foldername="test1", description="This is the first folder recorded!!"
    )

    # ----------------------------------------------------------------------------------
    # Step 5: change parameters and record a second dataset
    # ----------------------------------------------------------------------------------
    # Change the parameter
    # Remark: the thread will be blocked until the value has been applied.
    # (This is thread-safe parameter propagation: the assignment above triggers
    # the update on the application side before this line returns.)
    streamer.value = 2.0

    # Take a new recording with the new parameter value.
    controller.start_recording()
    controller.sleep(5)
    controller.can_stop()
    controller.stop_recording(
        foldername="test2", description="This is a description!!!"
    )

    # ----------------------------------------------------------------------------------
    # Step 6: execute a measurement procedure
    # ----------------------------------------------------------------------------------
    # (optional) Select active view to provide live feedback
    controller.set_active_view(measurement_procedure)

    # Execute a measurement procedure.
    # ``execute_procedure`` is non-blocking: it launches the procedure and
    # returns immediately, which is why the next line is essential.
    measurement_procedure.execute_procedure()

    # Important: Wait for it to complete!
    # ``join()`` blocks until the procedure has finished, otherwise the script
    # would continue (and potentially exit/clean up) while data is still being
    # produced.
    measurement_procedure.join()

    # You can return anything you want, this will then be returned by
    # ``scripting.begin_scripting_with`` (as its ``result`` element).
    return "Hello world!"


if __name__ == "__main__":
    # ----------------------------------------------------------------------------------
    # Entry point: boot LabPilot in scripting mode
    # ----------------------------------------------------------------------------------
    # CONFIG file. The path is relative to the current working directory
    # (here, the project path). This INI file tells LabPilot which readers,
    # views and output folders to use for the session.
    CONFIG_PATH = "src/config.ini"

    # Start scripting mode. The control_thread is optional, but you need to
    # call this method.
    # If you pass a control thread, this method will return only after the
    # control thread has returned. Then, you can analyse the results.
    # Returns a tuple ``(loop, result)`` where ``result`` is whatever
    # ``control_thread`` returned above.
    loop, result = scripting.begin_scripting_with(
        CONFIG_PATH, control_thread=control_thread, logging_level=labpilot.logging.INFO
    )

    # ----------------------------------------------------------------------------------
    # Post-processing: analyse the produced data
    # ----------------------------------------------------------------------------------
    ## Analyse your results here!
    print("Control thread has completed and returned: ", result)
    import pathlib
    from labpilot import config
    import shutil

    # For demonstration purposes we simply delete the produced data folder.
    # Replace this with your own analysis code (e.g. reading the recorded
    # files from ``config.output_dir_data``).
    p = pathlib.Path(config.output_dir_data)
    shutil.rmtree(p)
