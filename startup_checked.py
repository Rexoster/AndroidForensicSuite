"""Visible, supervised startup and local diagnostics. No automatic external tool execution."""
import datetime
import os
from pathlib import Path
import runpy
import sys
import tempfile
import traceback
from contextlib import redirect_stderr, redirect_stdout

TARGETS = {'setup': 'setup_gui.py', 'app': 'app.py', 'update': 'update_ui.py', 'diagnostic': 'diagnostico.py', 'selftest': 'local_selftest.py', 'tests': 'startup_checked.py'}

class Tee:
    def __init__(self, console, log):
        self.console, self.log = console, log
    def write(self, text):
        self.console.write(text)
        self.log.write(text)
        self.flush()
        return len(text)
    def flush(self):
        self.console.flush()
        self.log.flush()
    def __getattr__(self, name):
        return getattr(self.console, name)


def execute(mode, root=None):
    if mode not in TARGETS:
        raise ValueError('Modo de inicio no permitido.')
    root = Path(root or Path(__file__).resolve().parent).resolve()
    target = root / TARGETS[mode]
    if not target.is_file():
        raise FileNotFoundError('Falta el archivo: ' + str(target))
    if sys.version_info < (3, 10):
        raise RuntimeError('Se requiere Python 3.10 o superior.')
    # Check standard Tk before running the selected entry point.
    import tkinter
    old_argv, old_path = sys.argv, sys.path[:]
    try:
        sys.argv = [str(target)]
        sys.path.insert(0, str(root))
        try:
            if mode=='tests':
                import unittest
                suite=unittest.defaultTestLoader.discover(str(root/'tests'))
                return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
            runpy.run_path(str(target), run_name='__main__')
        except SystemExit as exc:
            if exc.code in (None, 0):
                return 0
            print('El programa devolvio un codigo de salida:', exc.code, file=sys.stderr)
            return exc.code if isinstance(exc.code, int) else 1
        return 0
    finally:
        sys.argv, sys.path[:] = old_argv, old_path


def main(mode, root=None, log_dir=None):
    try:
        directory = Path(log_dir or (Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'AFS-Logs'))
        directory.mkdir(parents=True, exist_ok=True)
        log = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, prefix='arranque-', suffix='.txt', delete=False)
    except OSError:
        print('No se pudo crear el registro de inicio.', file=sys.stderr)
        traceback.print_exc()
        return 1
    with log, redirect_stdout(Tee(sys.stdout, log)), redirect_stderr(Tee(sys.stderr, log)):
        print('Registro de arranque:', log.name)
        print('Hora:', datetime.datetime.now().isoformat(timespec='seconds'))
        print('Python:', sys.version.split()[0], sys.executable)
        print('Modo:', mode)
        try:
            result = execute(mode, root)
        except Exception:
            traceback.print_exc()
            result = 1
        print('Resultado:', result)
        return result

if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else ''))
