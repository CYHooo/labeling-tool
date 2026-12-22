"""CA certificates for urllib in the packaged macOS app.

Python on macOS reads only the certificate path OpenSSL was compiled with.
The build machine has it; a user's Mac does not, so there every urllib
request (update check, update download, few-shot weights) would fail
verification. requests brings certifi's file along, and that file is in the
package anyway. Windows and Linux use the system's certificates.
"""

from __future__ import annotations

import os
import sys

from labeling_tool.core.app_paths import is_frozen


def use_bundled_certificates() -> None:
    """Call before the first HTTPS request. A file the user's environment
    names (a company proxy's CA) is left alone."""
    if not (is_frozen() and sys.platform == "darwin"):
        return
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
