"""Gedeelde voorzieningen voor de testsuite.

Eén ding gebeurt hier meteen: de browser gaat dicht. Tests horen nooit een echte
tab te openen. Een test die `server.main(["--window"])` startte zonder
`open_in_browser` te mocken, opende bij elke suite-run http://127.0.0.1:1234 in
de browser van de ontwikkelaar — ook als er niets op die poort luisterde.

Mocken in de test zelf blijft de bedoeling (zo blijft de aanroep controleerbaar);
dit is het vangnet voor wat er tussendoor glipt, inclusief de Timer van 0,6 s
waarmee `open_in_browser` de browser opent.
"""

import webbrowser
from unittest import mock

_browser_guard = mock.patch.object(webbrowser, "open", return_value=True)
_browser_guard.start()
