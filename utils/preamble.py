import sys

# Defined here, not imported from fiveclis.constants: this runs before the
# package is importable, and on an interpreter too old for it.
EXIT_FAILURE = 1

if sys.version_info < (3, 11):
    print(
        f"five-clis requires Python 3.11 or later. "
        f"You are running Python {sys.version_info.major}.{sys.version_info.minor}.",
        file=sys.stderr,
    )
    sys.exit(EXIT_FAILURE)
