#!/usr/bin/env python3
"""Guided menu for the Nextcloud working group toolkit.

Start it with ./nextcloud-tool (Linux/macOS) or nextcloud-tool.bat (Windows),
which also install everything needed on the first start.
"""
import sys

from toolkit.menu import main

if __name__ == "__main__":
    sys.exit(main())
