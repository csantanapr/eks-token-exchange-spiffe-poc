"""Set properties in the ZTS ConfigMap (athenz-zts-conf, key zts.properties).

usage: kubectl -n athenz get cm athenz-zts-conf -o json | python zts_properties.py KEY=VALUE ... | kubectl apply -f -

A key that is already in the file is replaced; otherwise it is appended.
"""

import json
import sys

cm = json.load(sys.stdin)
lines = cm["data"]["zts.properties"].splitlines()
for pair in sys.argv[1:]:
    key, value = pair.split("=", 1)
    new = f"{key}={value}"
    hits = [i for i, line in enumerate(lines) if line.startswith(key + "=")]
    if hits:
        lines[hits[0]] = new
        for i in reversed(hits[1:]):
            del lines[i]
    else:
        lines.append(new)
cm["data"]["zts.properties"] = "\n".join(lines) + "\n"
cm["metadata"] = {"name": cm["metadata"]["name"], "namespace": cm["metadata"]["namespace"]}
json.dump(cm, sys.stdout)
