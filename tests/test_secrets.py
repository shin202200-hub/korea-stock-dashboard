"""GitHub 에 올라가는 파일에 인증키가 섞이지 않았는지 확인합니다. 키 값은 출력하지 않습니다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "data", "__pycache__", ".pytest_cache"}
TEXT = {".py", ".md", ".txt", ".toml", ".example", ".yml", ".yaml", ".json", ".ipynb"}


def filled_settings(text: str) -> list[str]:
    """값이 채워진 설정의 이름만 돌려줍니다."""
    pairs = [line.split("=", 1) for line in text.splitlines() if "=" in line and not line.lstrip().startswith("#")]
    return [name.strip() for name, value in pairs if value.strip().strip("\"'")]


def files_with_key(root: Path) -> list[str]:
    """DART 인증키처럼 생긴 40자리 값이 든 파일 이름. .env 는 올라가지 않는 파일이라 열지 않습니다."""
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix in TEXT
             and not SKIP & set(p.relative_to(root).parts)]
    return [p.relative_to(root).as_posix() for p in files
            if re.search(r"(?<![0-9a-zA-Z])[0-9a-fA-F]{40}(?![0-9a-zA-Z])",
                         p.read_text(encoding="utf-8", errors="ignore"))]


def test_env_example_has_no_values():
    names = filled_settings((ROOT / ".env.example").read_text(encoding="utf-8-sig"))
    assert not names, f".env.example 에는 빈칸만 있어야 합니다. 값을 지우고 .env 로 옮기세요: {names}"


def test_no_api_key_in_uploaded_files():
    found = files_with_key(ROOT)
    assert not found, f"인증키로 보이는 값이 있는 파일: {found}"


def test_env_is_ignored_by_git():
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8").split()


def test_checks_catch_a_key(tmp_path):
    fake = "0a" * 20
    (tmp_path / ".env.example").write_text(f"DART_API_KEY={fake}\n", encoding="utf-8")
    assert files_with_key(tmp_path) == [".env.example"]
    assert filled_settings(f"# 설명=예시\nDART_API_KEY={fake}\nSEC_USER_AGENT=\n") == ["DART_API_KEY"]
