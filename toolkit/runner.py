"""Run the existing scripts with the settings from the settings file."""
import subprocess
import sys

from . import settings as st


def run_script(script, args, values):
    """Run a script from the repository root, showing its output live. Returns the exit code."""
    cmd = [sys.executable, str(st.ROOT / script), *[str(a) for a in args]]
    try:
        return subprocess.run(cmd, cwd=st.ROOT, env=st.script_env(values)).returncode
    except KeyboardInterrupt:
        return 130
