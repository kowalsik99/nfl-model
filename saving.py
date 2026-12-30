"""Save and read odds pulls. A saved pull is never overwritten."""
import gzip
import json
from datetime import datetime


def new_file(folder, now: datetime):
    """A file name that is not in use yet."""
    folder.mkdir(parents=True, exist_ok=True)
    path, extra = folder / f"{now:%Y-%m-%dT%H%M%SZ}.json.gz", 1
    while path.exists():
        extra += 1
        path = folder / f"{now:%Y-%m-%dT%H%M%SZ}-{extra}.json.gz"
    return path


def write(path, content):
    temporary = path.with_suffix(".tmp")
    with gzip.open(temporary, "wt") as f:
        json.dump(content, f)
    temporary.replace(path)  # the old version stays intact until the new one is complete


def read(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)
