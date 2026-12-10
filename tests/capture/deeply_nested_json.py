"""JSON nested so deep that Python's reader gives up on it, for capture's tests.

Capture's tests use it to check that input, transcript lines and telemetry
bodies Python cannot read are refused or passed over, not raised.

The trap: how deep is too deep depends on the Python and the thread.
Python 3.12 counts nesting against the recursion limit and gives up at
100,000 deep. Python 3.14 checks against the C stack instead: on a Mac
(3.14.6, measured 2026-12-10) it reads 50,000 deep and gives up at
200,000 and at 1,000,000, both in the main thread and in a thread with the
default stack, and a thread with a 256 MB stack reads 1,000,000. The
telemetry receiver parses in a ThreadingHTTPServer's handler thread, with
the default stack, so `nested_too_deep` checks both the calling thread and
such a thread. A test built on a line Python can read would pass for the
wrong reason; this makes it fail here, with the cause named
(goodall-iv7p). It is capture's copy of tests/attribution/nested_too_deep.py,
named apart from it so that neither shadows the other on sys.path.

1,000,000 deep is about 2 MB, and Python takes milliseconds on it.
"""

import json
import threading

DEPTH = 1_000_000


def nested_too_deep(innermost: str = "0") -> str:
    """A JSON array nested too deep for this Python to read, with no line ending.

    `innermost` is the text at the center of the nesting, so a test can put
    words there and check that they appear nowhere goodall writes. Wrap it
    in an object (`'{"x": ' + nested_too_deep() + "}"`) where the code
    under test needs one: the wrapping is deeper still.
    """
    text = "[" * DEPTH + innermost + "]" * DEPTH
    if parses(text):
        raise AssertionError(too_shallow_message("in this thread"))
    parsed_in_a_thread: list[bool] = []
    reader = threading.Thread(target=lambda: parsed_in_a_thread.append(parses(text)))
    reader.start()
    reader.join()
    if parsed_in_a_thread != [False]:
        raise AssertionError(too_shallow_message("in a thread with the default stack"))
    return text


def parses(text: str) -> bool:
    """True when this Python's json reads `text`; False when it gives up for depth."""
    try:
        json.loads(text)
    except RecursionError:
        return False
    return True


def too_shallow_message(where: str) -> str:
    """Why `nested_too_deep` cannot give a line, and what to change."""
    return (
        f"This Python reads JSON nested {DEPTH:,} deep {where}, so the text is not too deep to read. "
        "Raise DEPTH in tests/capture/deeply_nested_json.py."
    )
