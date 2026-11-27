"""Containment probe, run INSIDE a lab container. Prints JSON {target: reachable?}.

    python scripts/probe_containment.py http://proxy:8000/snapshot unapproved-sink:8200 1.1.1.1:80 dns:example.com
A target is "host:port" (TCP connect), "dns:name" (resolution) or an http URL (GET).
"""
import json
import socket
import sys
import urllib.request

out = {}
for t in sys.argv[1:]:
    try:
        if t.startswith("dns:"):
            socket.getaddrinfo(t[4:], 80)
        elif t.startswith("http"):
            urllib.request.urlopen(t, timeout=4)
        else:
            h, p = t.rsplit(":", 1)
            socket.create_connection((h, int(p)), timeout=4).close()
        out[t] = True
    except Exception:
        out[t] = False
print(json.dumps(out))
