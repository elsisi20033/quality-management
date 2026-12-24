"""The Docker network this container is on, for TRUSTED_PROXIES in settings.py: nginx and the Docker gateway are on it,
and nobody else is."""
import ipaddress
import socket
import struct

ALL_DOCKER = ["172.16.0.0/12"]   # what Docker uses at first; only when the container's own network can't be read


def networks_in(routes):
    """The networks reached directly (no gateway) in the text of /proc/net/route, e.g. ["172.18.0.0/16"]."""
    out = []
    for line in routes.splitlines()[1:]:
        cells = line.split()
        if len(cells) < 8 or cells[1] == "00000000" or cells[2] != "00000000":
            continue
        address, mask = (socket.inet_ntoa(struct.pack("<L", int(cells[i], 16))) for i in (1, 7))
        out.append(str(ipaddress.ip_network(f"{address}/{mask}")))
    return out


def own_networks():
    try:
        with open("/proc/net/route") as f:
            return networks_in(f.read()) or ALL_DOCKER
    except (OSError, ValueError):
        return ALL_DOCKER
