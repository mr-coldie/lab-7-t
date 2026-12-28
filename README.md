# BACKSTAGE · 밴드 운영과 합주를 위한 공간

Streamlit + GitHub + PostgreSQL(Supabase)로 운영하는 소규모 밴드용 앱입니다.
관리자에게 받은 아이디·비밀번호로 로그인합니다. 멤버에게는 Streamlit, GitHub, Supabase 계정이 필요하지 않습니다.

**처음 배포한다면 [DEPLOY_KO.md](DEPLOY_KO.md)를 순서대로 따라 하세요.**

## 구현된 기능

| 기능 | 동작 |
|---|---|
| 자체 로그인 | 초기 설정 키로 최초 관리자 생성. 관리자가 멤버 아이디·임시 비밀번호 발급. 최초 로그인 시 변경 필수 |
| 일정 조율 | 관리자가 최대 14일의 기간과 시간 범위를 생성. 30분 단위 체크박스 시간표 |
| 일정 결과 | 칸을 가리키거나 터치하면 가능·불가능·미응답 멤버 목록. 전체 목록 표와 CSV 제공 |
| 선곡 보드 | 곡·아티스트·추천 이유·선택 링크 등록. 모두가 1~5점과 이유를 작성하고 본인 평가 수정 |
| 공지 | 관리자가 작성·수정·삭제·상단 고정. 모든 멤버가 열람 |
| 멤버 관리 | 이름·파트·권한·활성 상태 변경, 임시 비밀번호 재발급 |
| 데이터 보관 | 운영에서는 외부 PostgreSQL에 저장. 관리자용 개인정보 포함 JSON 내보내기 제공 |

평균 점수는 실제 평가한 활성 멤버만으로 계산합니다. 미평가자는 0점으로 넣지 않습니다.
관리자도 일정과 평가에 참여합니다. 비활성 멤버는 집계에서 제외하고 기록은 보관합니다.

## 파일

| 경로 | 역할 |
|---|---|
| `streamlit_app.py` | Streamlit 진입점과 화면 |
| `bandroom/service.py` | 로그인, 권한 검사, 데이터 검증과 저장 |
| `bandroom/database.py` | PostgreSQL / 로컬 SQLite 저장소 |
| `bandroom/timetable.py` | 터치·마우스로 조회하는 일정 결과표 |
| `assets/style.css` | 반응형 화면 스타일 |
| `.streamlit/config.toml` | 테마와 Streamlit 보안 기본 설정 |
| `secrets.example.toml` | 접속 설정 예시. 실제 값은 Secrets에 입력 |
| `admin_recover.py` | 유일한 관리자 비밀번호 분실 시 운영자 컴퓨터에서 복구 |
| `tests/test_service.py` | 권한, 일정, 평가, 로그인, 저장 검증 |

## 로컬에서 실행

Python 3.12를 사용하세요.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows에서는 가상환경 활성화를 `.venv\Scripts\activate`로 바꿉니다.

`.streamlit/secrets.toml`을 다음처럼 만드세요. 초기 설정 키는 본인만 아는 임의의 24자 이상 문자열로 바꾸세요.
`CHANGE_` 또는 `replace`로 시작하는 예시 키는 사용할 수 없습니다.

```toml
local_mode = true
setup_key = "CHANGE_THIS_TO_YOUR_OWN_RANDOM_KEY_AT_LEAST_24_CHARS"
```

```bash
streamlit run streamlit_app.py
```

로컬에서는 `data/bandroom.db`에 저장됩니다. 이 파일은 GitHub에 올리지 마세요.
실제 운영은 `local_mode` 대신 Supabase 연결 정보를 넣습니다. 로컬 DB를 Supabase로 자동 이전하는 기능은 없습니다.

## 검증

핵심 서비스 테스트는 외부 패키지 없이 실행됩니다.

```bash
python -m unittest discover -s tests -v
```

제작 환경에서는 Streamlit 패키지 설치 경로가 제공되지 않아 실제 Streamlit 화면 실행을 검증하지 못했습니다.
서비스 기능은 SQLite를 사용해 검증했고, Python 구문과 일정표 JavaScript 구문을 점검했습니다.
실제 Supabase 계정의 접속 정보는 포함되지 않으며, PostgreSQL 연결과 배포 화면은 운영자의 환경에서 확인해야 합니다.

## 동작상의 범위

- 밴드 하나를 위한 앱입니다.
- 데이터는 페이지 이동이나 사이드바의 새로고침 버튼으로 다시 읽습니다. 자동 실시간 동기화는 아닙니다.
- 로그인 토큰은 브라우저의 Streamlit 세션 안에만 둡니다. 브라우저 새로고침·연결 재생성·앱 재시작 후에는 다시 로그인해야 할 수 있습니다.
- 저장 버튼을 누르기 전의 시간표 편집 내용은 페이지 이동 시 사라질 수 있습니다.
- 파일·녹음 업로드와 자동 음악 재생은 포함하지 않습니다.
- JSON 내보내기는 읽고 보관하기 위한 파일입니다. 앱 내 자동 복원이나 계정 비밀번호 복원 기능은 없습니다.
- 코드에서 비밀번호를 평문으로 저장하지 않으며, 세션도 해시로 저장합니다. 권한은 화면뿐 아니라 서비스의 각 작업에서 검사합니다.
- Supabase에서는 `backstage`라는 별도 스키마를 사용하고 `PUBLIC`, `anon`, `authenticated`의 접근을 차단합니다. 이 스키마를 Data API에 노출하지 마세요.

## 공식 문서

- [Streamlit 배포](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
- [Streamlit Secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- [공개 앱 공유](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)
- [로컬 파일 저장소의 지속성 한계](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)
- [Supabase PostgreSQL 연결](https://supabase.com/docs/guides/database/connecting-to-postgres)

