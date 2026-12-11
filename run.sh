#!/bin/sh
# Runs one of the tools here with whichever Python 3.9+ this computer has. Windows
# has no python3 command by default, and Git Bash is what Claude Code uses there.
here=$(cd "$(dirname "$0")" && pwd)
tool=$1
shift
for py in python3 python py; do
  if "$py" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    exec "$py" "$here/$tool" "$@"
  fi
done
echo "This needs Python 3.9 or newer. Get it at https://www.python.org/downloads/" >&2
exit 1
