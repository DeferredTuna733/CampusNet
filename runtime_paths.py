"""Separate installed application files from frozen Python resources."""
from pathlib import Path
import sys
import os

APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
BUNDLE_ROOT = Path(getattr(sys, '_MEIPASS', APP_ROOT))


def powershell_environment():
    environment = os.environ.copy()
    # PowerShell 7's inherited module list can hide Windows PowerShell's
    # built-in ScheduledTasks/Utility modules. Let Windows PS initialize it.
    environment.pop('PSModulePath', None)
    return environment
