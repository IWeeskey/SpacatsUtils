#!/usr/bin/env python3
"""Печатает GH_TOKEN для команд, которым нужен `gh`.

    $env:GH_TOKEN = (python tools/gh_token.py)
    gh pr list

Почему так: переменная окружения не наследуется субагентам, а `gh auth login
--with-token` на рабочих машинах отклоняется — у токена из credential manager нет
scope `read:org`. Скрипт берёт токен из окружения, а если его нет — из
`git credential fill`. Секрет никуда не пишется.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from modular_common import ensure_gh_token, fail  # noqa: E402


def main() -> int:
    if not ensure_gh_token():
        return fail("нет GH_TOKEN: ни в окружении, ни в git credential manager")
    print(os.environ["GH_TOKEN"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
