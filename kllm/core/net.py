# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Connections that survive networks with IPv6 announced but not routed (Happy Eyeballs, RFC 8305).

Many networks hand out an IPv6 address and route that do not actually work. The system prefers IPv6, so Python tries
the dead IPv6 addresses one after the other until each times out before reaching IPv4, and an online model seems to
hang. Like curl, this tries every address family at once and keeps the first connection. The patch goes into urllib3,
which requests uses; any failure applying it keeps the default behavior.
"""
import queue
import socket
import threading


def install() -> None:
    try:
        import urllib3.util.connection as u3c
    except Exception:
        return
    if getattr(u3c, "_kllm_happy_eyeballs", False):
        return

    original = u3c.create_connection

    def create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
                          source_address=None, socket_options=None):
        host, port = address
        host = host.strip("[]")
        try:
            infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        except socket.gaierror:
            return original(address, timeout, source_address, socket_options)
        # One family only (or an IP already): nothing to race, the default path
        if len({info[0] for info in infos}) < 2:
            return original(address, timeout, source_address, socket_options)

        results: "queue.Queue" = queue.Queue()
        stop = threading.Event()

        def attempt(family, sockaddr):
            sock = None
            try:
                sock = socket.socket(family, socket.SOCK_STREAM)
                if socket_options:
                    for opt in socket_options:
                        sock.setsockopt(*opt)
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                if stop.is_set():
                    sock.close()
                    return
                results.put(("ok", sock))
            except Exception as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except Exception:
                        pass
                results.put(("err", exc))

        for info in infos:
            threading.Thread(target=attempt, args=(info[0], info[4]), daemon=True).start()

        last_error = None
        for _unused in range(len(infos)):
            kind, value = results.get()
            if kind == "ok":
                stop.set()
                return value
            last_error = value
        stop.set()
        raise last_error if last_error is not None else OSError("connection failed")

    try:
        u3c.create_connection = create_connection
        u3c._kllm_happy_eyeballs = True
    except Exception:
        pass
