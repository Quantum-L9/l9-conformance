"""The ``local-call/v2`` in-process executor (ADR-002), shipped as package data.

``test_l9_local_call.py`` is never imported by the runner. The runner copies it beside the
bound case table of each case and pytest runs it in that case's fresh process, where it
imports only the standard library and the bound subject. Its bytes are recorded in every
receipt (``governing_coordinates.suite_executor``).
"""
