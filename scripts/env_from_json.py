"""Print `export KEY=value` lines for a JSON file of terraform outputs or plain values."""

import json
import shlex
import sys

for key, value in json.load(open(sys.argv[1])).items():
    if isinstance(value, dict) and "value" in value:
        value = value["value"]
    print(f"export {key.upper()}={shlex.quote(str(value))}")
