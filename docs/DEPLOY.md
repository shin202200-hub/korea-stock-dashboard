# DEPLOY: 인터넷에 올리는 방법

GitHub에 코드를 올리고 [Streamlit Community Cloud](https://share.streamlit.io)가 그 코드를 실행한다. 둘 다 무료다.
명령은 모두 **터미널(Git Bash)**에서 프로젝트 폴더에 들어간 뒤 실행한다.

## 올라가는 것과 빠지는 것

| 올라감 | 빠짐 (`.gitignore`) |
|---|---|
| 코드, 문서, 테스트 | `.env`(인증키) |
| `data/public/stocks.db` (실제 순위 + 가상 시세) | `data/database` (실제 시세와 뉴스) |
| SEIBro 상위 20개 원본 | `data/processed`, 나머지 `data/raw` |

GitHub 웹 화면에 폴더를 끌어다 놓는 방법은 쓰지 않는다. `.gitignore`가 적용되지 않아 `.env`까지 올라갈 수 있다.

## 1. 공개용 화면 미리 보기

```bash
PUBLIC_MODE=1 streamlit run main.py
```
모든 화면 위에 "공개용 시연 화면입니다"가 나오고 '자료 갱신' 메뉴가 없으면 정상이다.

## 2. GitHub에 빈 저장소 만들기

[github.com/new](https://github.com/new)에서 이름을 `korea-stock-dashboard`로, 공개 범위를 **Public**으로 고른다.
README, .gitignore, license는 추가하지 않는다.

## 3. 코드 올리기

**올리기 전 검사.** 인증키는 `.env`에만 적는다. `.env.example`은 GitHub에 올라가는 견본이라 `=` 뒤가 비어 있어야 한다.

```bash
python -m pytest tests/test_secrets.py
```
`4 passed`가 나와야 다음으로 넘어간다. `failed`가 나오면 표시된 파일에서 키를 지우고 다시 검사한다.

`사용자이름`은 본인의 GitHub 이름으로 바꾼다. 커밋에 적은 이메일은 누구나 볼 수 있으므로
[이메일 설정](https://github.com/settings/emails)에 나오는 `noreply` 주소를 쓴다.

```bash
git init -b main
git config user.name "사용자이름"
git config user.email "noreply로 끝나는 주소"
git add .
git status --short
```
`git status` 목록에 `.env.example`은 있어도 되지만 `.env`나 `data/database`가 **없어야** 한다. 있으면 멈춘다.

```bash
git commit -m "한국 투자자 보유주식 TOP 10 대시보드"
git remote add origin https://github.com/사용자이름/korea-stock-dashboard.git
git push -u origin main
```
로그인 창이 뜨면 브라우저로 로그인한다.

## 4. Streamlit Community Cloud에 배포

1. [share.streamlit.io](https://share.streamlit.io)에 GitHub 계정으로 로그인하고 **Create app**을 누른다.
2. 저장소는 방금 만든 것, 브랜치는 `main`, 파일은 `main.py`로 고르고 원하는 주소를 적는다.
3. **Advanced settings**에서 Python 버전을 3.14로 고른다. 없으면 목록에서 가장 높은 버전을 고른다.
4. Secrets는 비워 둔다. 공개용은 인증키를 쓰지 않는다.
5. **Deploy**를 누르고, 나온 주소를 로그인하지 않은 창에서 열어 확인한다.

## 인증키를 실수로 올렸을 때

파일에서 지워도 이미 본 사람이 쓸 수 있고 이전 기록에 남을 수 있다. [Open DART](https://opendart.fss.or.kr)에서
키를 새로 발급받고, 새 키는 `.env`에만 적는다.

## 순위를 새로 바꿔 올릴 때

내 대시보드의 '자료 갱신'을 마친 뒤 실행한다. 올리면 웹 주소에도 자동으로 반영된다.

```bash
python -m src.pipeline publish
python -m pytest tests/test_secrets.py
git add data/public/stocks.db
git commit -m "순위 갱신"
git push
```
