#!/usr/bin/env python3
"""Guided menu (default), local web page (--web) or desktop window (--desktop) for the Nextcloud working group toolkit.

Start it with ./nextcloud-tool, ./nextcloud-web or ./nextcloud-desktop
(Linux/macOS), or the .bat files with the same names (Windows). Those also
install everything needed on the first start.
"""
import argparse
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--web", action="store_true", help="open the web page instead of the terminal menu")
    parser.add_argument("--desktop", action="store_true", help="open the desktop window instead of the terminal menu")
    parser.add_argument("--port", type=int, default=0, help="port for the web page (default: a free one)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    args = parser.parse_args()
    if args.desktop:
        try:
            from toolkit.desktop import main as desktop_main
        except ImportError:
            from toolkit.settings import load
            from toolkit.texts import Translator
            print(Translator(load()[0].get("language"))("desk_no_tk"))
            return 1
        return desktop_main()
    if args.web:
        from toolkit.web import serve
        return serve(port=args.port, open_browser=not args.no_browser)
    from toolkit.menu import main as menu_main
    return menu_main()


if __name__ == "__main__":
    sys.exit(main())
