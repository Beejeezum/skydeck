"""Read one private, revisioned Skybox preference; no writes or network."""
import json
import os
from pathlib import Path
import re
import stat


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('Duplicate preference fields')
    return value


def read_tv_preferences(state_dir):
    path = Path(state_dir) / 'tv-preferences.json'
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:
                return None
            raw = stream.read(1025)
        if len(raw) > 1024:
            return None
        value = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(value, dict) or set(value) != {'target', 'revision', 'minimumElevation'}:
            return None
        if value['target'] != 'skybox' or not isinstance(value['revision'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', value['revision']):
            return None
        angle = value['minimumElevation']
        if type(angle) is not int or not 0 <= angle <= 80 or angle % 5:
            return None
        return {'target': 'skybox', 'revision': value['revision'], 'minimumElevation': angle}
    except (OSError, ValueError, TypeError):
        return None
