"""Package marker + re-exports so that `python main.py test tests.unittests.scripting`
resolves the test classes via unittest.loadTestsFromName (the runner falls back to
loadTestsFromName for dotted module paths that do not map to a directory)."""
from tests.unittests.scripting.test_controller import (
    TestController,
    TestControllerThreading,
)
