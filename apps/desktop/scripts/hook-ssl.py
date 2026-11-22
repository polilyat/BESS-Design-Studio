import ssl
from pathlib import Path


# The Codex-bundled Python loads its rejected-CA list beside the frozen ssl module.
rejected_cas = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
datas = [(str(rejected_cas), ".")] if rejected_cas.is_file() else []
