#!/usr/bin/env python3
"""Portable file-first wiki entry point."""
import sys

sys.dont_write_bytecode = True
from runtime import require_python

require_python()

if __name__ == '__main__':
    from cli import main
    sys.exit(main())
