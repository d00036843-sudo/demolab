"""Настройки, которые меняются без правки кода.

Ссылки на донаты задаются переменными окружения или прямо здесь.
"""

import os

BOOSTY_URL = os.environ.get("DEMOLAB_BOOSTY", "")
DONATION_ALERTS_URL = os.environ.get("DEMOLAB_DONATIONALERTS", "")
GITHUB_URL = "https://github.com/d00036843-sudo/demolab"
