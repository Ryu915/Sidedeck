import re
from pathlib import Path

from mac import QUARTZ_FUNCTIONS

SERVER = Path(__file__).parent.parent


def test_every_quartz_function_is_loaded_before_threads_start():
    files = [*SERVER.glob("*.py"), *(SERVER / "plugins").glob("*.py")]
    used = {name for file in files for name in re.findall(r"\b(?:Q|Quartz)\.(C[GF][A-Z]\w+)", file.read_text())}
    assert used == set(QUARTZ_FUNCTIONS)
