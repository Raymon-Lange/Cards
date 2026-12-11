import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest


@pytest.fixture(scope='module')
def server_process():
    """Start Server.py as a subprocess for the duration of a test module."""
    yield from run_server()


def run_server(extra_env=None):
    """Run Server.py as a subprocess until the generator is closed; yields the process.

    Readiness is detected from the server log instead of probing the TCP port:
    a probe connection would itself be paired as a player and skew the
    player ids the tests expect.
    """
    temp_dir = tempfile.mkdtemp(prefix='cards_test_')
    log_path = os.path.join(temp_dir, 'server_test.log')

    env = os.environ.copy()
    env['LOG_PATH'] = log_path
    env['LOG_DIR'] = temp_dir          # agent/bot log files
    env['SDL_VIDEODRIVER'] = env.get('SDL_VIDEODRIVER', 'dummy')
    env.pop('SERVE_WEB', None)
    env['BOT_DELAY'] = '0.02'          # keep bot games fast in tests
    env['RECONNECT_GRACE'] = '1'       # seconds a dropped browser seat is held
    for key in ('FLIGHTSTATS_URL', 'FLIGHTSTATS_KEY', 'APP_VERSION'):
        env.pop(key, None)             # play stats stay off unless a test turns them on
    env.update(extra_env or {})

    server_script = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'Server.py'))
    stderr_file = open(os.path.join(temp_dir, 'stderr.txt'), 'w')
    process = subprocess.Popen([sys.executable, '-u', server_script], cwd=os.path.dirname(server_script),
                               env=env, stdout=subprocess.DEVNULL, stderr=stderr_file)

    deadline = time.time() + 10
    started = False
    while time.time() < deadline and process.poll() is None:
        if os.path.exists(log_path):
            with open(log_path) as f:
                if 'Server Started' in f.read():
                    started = True
                    break
        time.sleep(0.05)

    if not started:
        process.kill()
        stderr_file.close()
        log = open(log_path).read() if os.path.exists(log_path) else ''
        err = open(os.path.join(temp_dir, 'stderr.txt')).read()
        shutil.rmtree(temp_dir)
        raise RuntimeError(f"Server failed to start.\nlog:\n{log}\nstderr:\n{err}")

    try:
        yield process
    finally:
        try:
            process.terminate()
            process.wait(timeout=2)
        except Exception:
            process.kill()
        stderr_file.close()
        shutil.rmtree(temp_dir)
