import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from saving import new_file, read, write


def test_two_pulls_at_the_same_moment_are_both_kept(tmp_path):
    now = datetime(2026, 12, 30, 1, 42, 5, tzinfo=timezone.utc)
    first = new_file(tmp_path, now)
    write(first, {"game": "Thursday"})
    second = new_file(tmp_path, now)
    write(second, {"game": "Monday"})
    assert first != second
    assert read(first) == {"game": "Thursday"} and read(second) == {"game": "Monday"}
