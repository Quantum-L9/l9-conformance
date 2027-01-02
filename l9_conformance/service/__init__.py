"""One observed run of a compiled service (lane SVC-RUN).

Four things are kept apart:

* ``declared``: what the bound closure says about the service;
* ``run_probe``: what was seen when it was installed, started, asked and stopped;
* ``launcher``: the first code of the started process, which keeps it from reaching anything else;
* ``rules``: what follows from the first two for R1 to R5.

No receipt is written here, and nothing seen here is about a provider behind a port.
"""
