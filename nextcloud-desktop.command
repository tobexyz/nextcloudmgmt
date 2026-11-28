#!/bin/sh
# macOS: double-click this file in Finder to open the toolkit in a desktop window.
exec "$(dirname "$0")/nextcloud-tool" --desktop "$@"
