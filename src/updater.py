"""대시보드의 갱신 버튼이 수집 명령을 뒤에서 실행하도록 돕습니다.

터미널에서 `python -m src.pipeline all` 을 실행하는 것과 같습니다. 별도 프로그램으로 돌리므로
수집하는 동안 다른 화면을 봐도 멈추지 않습니다.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

from config import settings


class Updater:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.log_path = settings.PROCESSED_DIR / "update.log"
        self._unseen = False

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, *args: str) -> bool:
        """수집을 시작합니다. 이미 진행 중이면 새로 시작하지 않고 False 를 돌려줍니다."""
        if self.running:
            return False
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("wb") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "src.pipeline", *args], cwd=settings.ROOT, stdout=log,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                env={**os.environ, "PYTHONUTF8": "1", "STOCK_DB_PATH": str(settings.DB_PATH)},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))   # Windows 에서 검은 창 숨김
        self._unseen = True
        return True

    def take_finished(self) -> bool:
        """수집이 끝난 뒤 한 번만 True. 화면에 남아 있는 예전 자료를 비울 때 씁니다."""
        if self._unseen and not self.running:
            self._unseen = False
            return True
        return False

    def _log(self) -> str:
        return self.log_path.read_text(encoding="utf-8", errors="replace") if self.log_path.exists() else ""

    def progress(self) -> tuple[int, str]:
        """(진행률 %, 지금 하는 일)"""
        steps = re.findall(r"^INFO \[(\d+)%\] (.*)$", self._log(), re.M)
        return (int(steps[-1][0]), steps[-1][1].strip()) if steps else (0, "수집을 준비하는 중")

    def result(self) -> tuple[bool, list[str]] | None:
        """이 대시보드에서 실행한 마지막 수집의 (성공 여부, 오류 목록). 실행한 적이 없으면 None."""
        if self.process is None or self.running:
            return None
        errors = re.findall(r"^ERROR (.*)$", self._log(), re.M)
        if self.process.returncode and not errors:
            errors = self._log().strip().splitlines()[-1:]
        return self.process.returncode == 0, errors


updater = Updater()     # 창을 여러 개 열어도 수집은 한 번에 하나만 돌도록 함께 씁니다.
