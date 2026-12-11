import logging
import os
from datetime import datetime


def _load_env():
    env = {}
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    if os.path.isfile(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, _, val = line.partition('=')
                    env[key.strip()] = val.strip()
    return env


def setup_logging(name, level=None):
    env = _load_env()

    # LOG_DIR set to "-" or empty means stdout only (used in Docker)
    log_dir = os.environ.get('LOG_DIR', env.get('LOG_DIR', 'logs')).strip()
    to_file = log_dir not in ('', '-')
    if to_file:
        os.makedirs(log_dir, exist_ok=True)

    raw_level = os.environ.get('LOGLEVEL', env.get('LOGLEVEL', 'INFO')).upper()
    log_level = level or getattr(logging, raw_level, logging.INFO)

    fmt = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

    root = logging.getLogger()
    root.setLevel(log_level)

    if not root.handlers:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)

    if to_file:
        timestamp = datetime.now().strftime("%m%d%y_%H_%M")
        log_file = os.path.join(log_dir, f"{name}_{timestamp}.log")
        fh = logging.FileHandler(log_file)
        fh.setFormatter(fmt)
        root.addHandler(fh)

    return logging.getLogger(name)
