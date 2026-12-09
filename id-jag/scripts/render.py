"""Fill ${VAR} placeholders in a manifest from the environment. Fails on a missing value.

usage: python scripts/render.py <file>   (prints the result)
"""

import os
import re
import sys

text = open(sys.argv[1]).read()
missing = sorted({m for m in re.findall(r"\$\{([A-Z_]+)\}", text) if not os.environ.get(m)})
if missing:
    sys.exit(f"{sys.argv[1]}: no value for {', '.join(missing)}")
print(re.sub(r"\$\{([A-Z_]+)\}", lambda m: os.environ[m.group(1)], text), end="")
