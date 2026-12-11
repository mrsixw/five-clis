import sys

# Defined here, not imported from fiveclis.constants: this runs before the
# package is importable, and on an interpreter too old for it.
EXIT_FAILURE = 1
#: The oldest interpreter the package supports, as (major, minor).
MIN_PYTHON = (3, 11)

if sys.version_info < MIN_PYTHON:
    print(
        f"five-clis requires Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or later. "
        f"You are running Python {sys.version_info.major}.{sys.version_info.minor}.",
        file=sys.stderr,
    )
    sys.exit(EXIT_FAILURE)
