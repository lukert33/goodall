"""A JSON line nested so deep that Python's reader gives up on it, for tests.

The attribution tests use it to check that a transcript line Python cannot
read is reported, not raised, and that reading goes on past it.

The trap: how deep is too deep depends on the Python. Python 3.12 counts
nesting against the recursion limit, and raises RecursionError at 100,000
deep. Python 3.14 checks against the C stack instead, so the depth at which
it gives up depends on the machine and the thread: on a Mac's main thread it
reads 100,000 deep and gives up at 150,000, and in a thread with a very
large stack it reads even 1,000,000 deep. No depth is too deep by
construction, so `line_nested_too_deep` checks that this Python really
cannot read the line it returns. A test built on a line Python can read
would pass for the wrong reason, or fail with a confusing reason; this
makes it fail here, with the cause named (goodall-dhq7).

1,000,000 deep is about 2 MB a line, and Python takes milliseconds on it.
"""

import json

DEPTH = 1_000_000


def line_nested_too_deep(innermost: str = "0") -> str:
    """A JSON line, ending in a newline, nested too deep for this Python to read.

    `innermost` is the text at the center of the nesting, so a test can put
    words there and check that they appear nowhere in what goodall reports.
    """
    line = "[" * DEPTH + innermost + "]" * DEPTH
    try:
        json.loads(line)
    except RecursionError:
        return line + "\n"
    raise AssertionError(
        f"This Python reads JSON nested {DEPTH:,} deep, so the line is not too deep to read. "
        "Raise DEPTH in tests/attribution/nested_too_deep.py."
    )
