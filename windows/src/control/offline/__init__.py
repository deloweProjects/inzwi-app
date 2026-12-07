"""Offline control: device helpers that need no internet (they work online too).

Order of preference offline (see ``control.channels.OFFLINE_ORDER``): the accessibility tree
(through ``screen``/``actions`` and the ``access`` layer), the keyboard, apps and windows, and
the system helpers here.

* ``access/``: the Voice Access + NVDA hybrid (spoken commands on the accessibility tree).
* ``system``:  battery, volume keys, Wi-Fi.
* ``files``:   Documents / Downloads / Desktop, finding, listing and opening files.
* ``windows``: open window titles, closing a window (finding one by title: ``Desktop.find_window_titled``).
"""
