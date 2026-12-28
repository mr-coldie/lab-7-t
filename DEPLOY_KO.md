# BACKSTAGE 배포 안내

기준: 2026년 12월 28일. 화면의 버튼 이름은 서비스 업데이트로 조금 달라질 수 있습니다.

완성된 코드를 본인의 GitHub 저장소에 올리고 Streamlit Community Cloud에서 실행하면 됩니다.
이 파일에는 실제 계정 비밀번호나 DB 접속 정보가 들어 있지 않습니다. 아직 운영자의 계정에 배포된 상태는 아닙니다.

## 무료로 쓸 수 있나요?

소규모 밴드용으로 Streamlit Community Cloud와 Supabase Free를 조합해 시작할 수 있습니다.
Supabase Free는 현재 프로젝트당 DB 500MB를 제공합니다. 이 앱은 시간표·평가·공지 같은 텍스트를 저장합니다.
대용량 음원·영상·첨부 파일은 저장하지 않습니다. 실제 여유 용량은 사용량에 따라 달라집니다.

무료 서비스에는 휴면과 사용량 제한이 있습니다. Streamlit은 12시간 방문이 없으면 앱을 재울 수 있습니다.
Supabase Free도 일주일 동안 DB 활동이 적으면 프로젝트를 일시 정지할 수 있습니다.
Streamlit 앱과 Supabase 프로젝트의 상태를 각각 확인하고 필요할 때 깨우거나 복원하세요.
무료 요금제를 유지하고 유료 업그레이드를 선택하지 않는 기준입니다. 커스텀 도메인은 필요하지 않습니다.

| 사람 | 필요한 계정 |
|---|---|
| 운영자 본인 | GitHub, Streamlit, Supabase |
| 밴드 멤버 | 앱 안에서 발급받은 아이디·비밀번호만 필요 |

Streamlit 앱의 접근 설정은 **Public**으로 둡니다. 이렇게 해야 멤버가 Streamlit 계정 없이 로그인 화면에 접근할 수 있습니다.
밴드 데이터는 별도의 앱 로그인 후에만 읽을 수 있습니다. GitHub 저장소는 Private로 두어도 됩니다.

## 1. Supabase 무료 프로젝트 만들기

1. <https://supabase.com/dashboard>에서 운영자 계정으로 로그인합니다.
2. **New project**를 선택하고 무료 플랜에서 프로젝트를 만듭니다. Organization을 선택하거나 먼저 만듭니다.
3. 이름은 예를 들어 `backstage-band`로 합니다.
4. Database password를 정하고 안전한 곳에 보관합니다. Supabase 로그인 비밀번호, 멤버 비밀번호와는 별개입니다.
5. 지역을 선택합니다. 한국과 가까운 지역을 고를 수 있습니다.
6. 프로젝트가 준비되면 상단의 **Connect**를 누릅니다.
7. **Session pooler**를 선택합니다. 보통 포트는 `5432`이며, 실제 화면의 값을 우선합니다.
8. 접속 파라미터 보기에서 **Host, Port, Database, User**를 확인합니다. 아래 3단계에서 복사합니다.

Direct connection이나 Transaction pooler 대신 **Session pooler**의 정보를 사용하세요.
IPv4 환경에서도 연결할 수 있어 Streamlit Cloud에 적합합니다. API의 프로젝트 URL과 anon key를 넣는 방식이 아닙니다.
테이블과 스키마는 앱이 처음 실행될 때 자동으로 만듭니다. SQL을 별도로 붙여 넣을 필요는 없습니다.

## 2. GitHub에 코드 올리기

이미 저장소를 만들었다면 그 저장소를 열고, 아직 없다면 GitHub에서 새 저장소를 만드세요.
저장소를 Private로 만들 경우 Streamlit에 해당 저장소 접근 권한을 허용해야 합니다.

1. 받은 ZIP 파일을 압축 해제합니다. ZIP 자체를 저장소에 올리지 않습니다.
2. GitHub 저장소에서 **Add file → Upload files**를 선택합니다.
3. 압축을 푼 폴더 **안의 파일과 하위 폴더**를 올립니다. 바깥 폴더 전체가 한 단계 더 들어가지 않게 하세요.
4. **Commit changes**를 눌러 저장합니다.

저장소 첫 화면에서 다음 항목을 볼 수 있으면 됩니다.

| 저장소 루트의 항목 | 필수 여부 |
|---|---|
| `streamlit_app.py` | 필수: Streamlit이 실행할 파일 |
| `requirements.txt` | 필수: 필요한 Python 패키지 |
| `bandroom/` | 필수: 폴더 안 Python 파일 4개 모두 |
| `assets/` | 필수: `style.css` 포함 |
| `.streamlit/` | 권장: `config.toml` 포함 |
| `.gitignore` | 권장: 로컬 비밀 설정을 실수로 올리지 않도록 방지 |
| `README.md`, `DEPLOY_KO.md`, `secrets.example.toml` | 안내와 설정 예시 |
| `tests/`, `admin_recover.py` | 검증·운영자용 도구 |

Mac에서 점으로 시작하는 폴더가 안 보이면 Finder에서 **Command + Shift + .**를 누릅니다.
숨김 폴더를 올리기 어렵다면 GitHub의 **Create new file**로 `.streamlit/config.toml`을 직접 만들고 내용만 복사해도 됩니다.
`.streamlit/config.toml`은 테마 설정이며 비밀번호가 들어가는 파일이 아닙니다.

**실제 비밀번호를 채운 `.streamlit/secrets.toml`은 GitHub에 올리지 않습니다.** 예시 파일만 올려도 앱은 배포할 수 있습니다.
폴더가 한 단계 더 들어갔다면 다음 단계에서 그 경로를 진입점에 넣을 수도 있지만, 위처럼 루트에 두는 편이 간단합니다.

## 3. Streamlit에서 앱 배포하기

1. <https://share.streamlit.io>에 접속합니다.
2. **Create app**을 누릅니다. 질문이 나오면 **Yup, I have an app**을 선택합니다.
3. GitHub 저장소, 브랜치, 실행 파일을 지정합니다.

| 항목 | 입력값 |
|---|---|
| Repository | 방금 코드를 올린 저장소 |
| Branch | 일반적으로 `main`. 실제 파일이 있는 브랜치 선택 |
| Main file path | `streamlit_app.py` |
| App URL | 원하는 사용 가능한 이름. 비워 두면 자동 배정 |
| Python version | **3.12** |

4. **Advanced settings → Secrets**에 아래 내용을 붙여 넣습니다.

```toml
setup_key = "CHANGE_THIS_TO_YOUR_OWN_RANDOM_KEY_AT_LEAST_24_CHARS"

[database]
host = "aws-0-REGION.pooler.supabase.com"
port = 5432
dbname = "postgres"
user = "postgres.PROJECT_REF"
password = "YOUR_DATABASE_PASSWORD"
```

5. 큰따옴표 안의 예시를 **본인의 실제 값**으로 바꿉니다.

| 설정 | 어디서 가져오나요? |
|---|---|
| `setup_key` | 본인만 아는 임의의 24자 이상 키를 새로 만듭니다. 비밀번호 관리 도구의 무작위 생성 기능을 쓰면 편합니다. |
| `host` | Supabase Connect → Session pooler의 Host. `https://` 없이 호스트 이름만 넣습니다. |
| `port` | 같은 화면의 Port. 보통 5432입니다. |
| `dbname` | 같은 화면의 Database. 보통 `postgres`입니다. |
| `user` | 같은 화면의 User. 보통 `postgres.프로젝트참조ID` 형태입니다. |
| `password` | 프로젝트 생성 때 정한 **Database password**입니다. |

`setup_key`는 **반드시 `[database]` 위**에 둡니다. 예시의 `CHANGE_` 키는 앱이 거부하므로 새 값으로 바꿔야 합니다.
따옴표나 역슬래시가 들어간 비밀번호는 TOML 문법에 맞게 작성해야 합니다. 큰따옴표가 있으면 `\"`, 역슬래시는 `\\`로 입력합니다.
Host와 User의 REGION/PROJECT_REF를 임의로 추측하지 말고 실제 Connect 화면에서 복사하세요.

6. 설정을 저장하고 **Deploy**를 누릅니다. 패키지 설치와 실행이 끝날 때까지 기다립니다.
7. 앱이 실행되면 화면에 최초 관리자 계정을 만드는 폼이 나옵니다.

이미 배포한 앱에서는 앱의 **Settings → Secrets**에서 같은 내용을 입력하고 앱을 재시작하면 됩니다.
데이터베이스 연결 정보가 없는 경우 앱은 운영 데이터 저장을 시작하지 않고 설정 안내 화면을 보여 줍니다.

## 4. 최초 관리자 만들기

1. 배포된 앱의 **우리 밴드 시작하기** 화면을 엽니다.
2. Streamlit Secrets에 넣었던 `setup_key`를 **초기 설정 키**에 입력합니다.
3. 밴드 이름, 본인 이름·파트, 사용할 관리자 아이디와 비밀번호를 입력합니다.
4. **밴드 공간 만들기**를 누릅니다.

초기 설정 키와 관리자 비밀번호는 서로 다른 용도입니다. 최초 관리자 생성은 한 번만 할 수 있습니다.
설정이 끝난 후 다른 접속자는 로그인 화면을 보며, 초기 관리자 폼을 다시 열 수 없습니다.
비밀번호는 10자 이상이며 아이디는 영문·숫자·밑줄·점·하이픈 3~32자입니다.

## 5. 멤버 계정 만들기

1. 관리자 계정으로 로그인합니다.
2. 왼쪽 **멤버 관리 → 새 멤버 계정 발급**을 엽니다.
3. 이름, 파트, 아이디를 입력합니다.
4. 자동 생성된 임시 비밀번호를 사용하거나 10자 이상으로 직접 정합니다.
5. 권한은 일반 멤버로 선택합니다. 운영을 맡을 사람만 관리자로 지정하세요.
6. **멤버 계정 만들기**를 누릅니다.
7. 화면에 나온 아이디·임시 비밀번호를 해당 멤버에게 전달합니다.

멤버는 처음 로그인할 때 자기 비밀번호로 바꾼 뒤 나머지 기능을 사용할 수 있습니다.
관리자도 멤버와 똑같이 일정 입력과 곡 평가에 참여합니다.

## 6. 외부 계정 없이 멤버에게 공유하기

1. Streamlit 앱의 **Settings → Sharing**을 엽니다.
2. **Who can view this app**을 **This app is public and searchable**로 설정합니다.
   Share 메뉴의 **Make this app public**으로 바꿀 수도 있습니다.
3. 배포된 앱의 `https://...streamlit.app` 주소를 멤버에게 전달합니다.
4. 시크릿 창에서 주소를 열어 Streamlit 자체 로그인 없이 앱의 아이디·비밀번호 화면이 나오는지 확인합니다.

앱은 공개 접근이지만 데이터는 앱 로그인을 통과해야 보입니다.
로그인 화면과 최초 설정 안내는 외부에 보일 수 있습니다. 검색 노출을 원치 않는 경우 Streamlit의 Public 설정 문구와 제공 옵션을 확인하세요.
Streamlit의 **Only specific people can view this app**으로 두면 플랫폼의 추가 인증이 생기므로 이 구성에서는 사용하지 않습니다.

## 7. 실제 사용 순서

### 합주 일정

1. 관리자가 **합주 일정 → 새 합주 일정 조율 만들기**에서 제목, 기간, 시간을 정합니다.
2. 각 멤버는 **내 시간 입력** 탭에서 가능한 30분 칸을 체크합니다.
3. **내 시간 저장**을 누릅니다. 체크하지 않은 칸은 불가능으로 저장됩니다.
4. 한 번도 저장하지 않은 멤버는 미응답으로 표시됩니다.
5. **모두의 일정**에서 칸을 가리키거나 터치하면 가능·불가능·미응답 멤버 목록이 나옵니다.
6. 결과표가 필요하면 전체 목록 표를 열거나 CSV를 내려받습니다.

### 선곡

1. 누구나 **선곡 보드 → 곡 추천하기**에서 제목·아티스트·추천 이유를 적습니다.
2. 필요하면 외부 참고 링크를 추가합니다. 앱은 음악을 자동으로 불러오거나 재생하지 않습니다.
3. 각 멤버는 **내 점수와 이유 남기기**에서 1~5점과 하고 싶은/하기 싫은 이유를 저장합니다.
4. **멤버들의 생각**에서 다른 멤버의 점수와 이유를 확인합니다.
5. 본인 평가는 수정할 수 있습니다. 평균은 평가한 활성 멤버만으로 계산합니다.

### 공지

관리자가 **공지**에서 작성·수정·삭제·고정할 수 있습니다. 일반 멤버는 읽을 수 있습니다.

### 계정

자기 비밀번호는 사이드바의 **비밀번호 변경**에서 바꿉니다.
분실한 멤버의 비밀번호는 관리자가 멤버 관리에서 임시 비밀번호로 재발급합니다.
탈퇴한 멤버는 비활성화하면 로그인과 집계에서 제외됩니다.

## 8. 배포 후 한 번 확인하기

- 관리자 계정으로 멤버 하나를 발급합니다.
- 시크릿 창에서 그 멤버로 로그인하여 임시 비밀번호를 변경합니다.
- 관리자와 멤버가 서로 다른 시간에 응답하고, 가능·불가능·미응답 목록이 구분되는지 봅니다.
- 같은 곡에 서로 다른 점수와 이유를 남긴 뒤 새로고침하여 평균과 의견이 보이는지 확인합니다.
- 멤버 화면에는 공지 작성·계정 발급 기능이 없고, 관리자는 공지를 작성할 수 있는지 확인합니다.
- 앱을 재시작한 후에도 저장한 내용이 남아 있는지 확인합니다.

## 문제가 생기면

| 증상 | 확인할 내용 |
|---|---|
| 설정 안내만 나옴 | Streamlit Secrets에 `[database]`가 들어갔는지 확인 후 재시작 |
| DB 연결 실패 | Supabase 프로젝트 활성 상태, Session pooler의 host/user/password/port 확인 |
| 비밀번호 인증 실패 | Supabase 로그인 비밀번호가 아니라 Database password를 넣었는지 확인 |
| 초기 설정 키 오류 | 예시 키를 새 값으로 바꿨는지, 24자 이상인지, `[database]` 위에 두었는지 확인 |
| 모듈을 찾을 수 없음 | `bandroom/`, `assets/`, `requirements.txt`가 실행 파일과 같은 위치에 있는지 확인 |
| 다른 사용자 변경이 안 보임 | 앱 안 사이드바의 새로고침 버튼 사용 |
| 브라우저 새로고침 후 로그아웃 | 로그인은 브라우저의 Streamlit 세션에 묶입니다. 다시 로그인하면 됩니다. |
| 앱이 자고 있음 | Streamlit의 깨우기 버튼 사용. DB도 멈췄다면 Supabase에서 별도 복원 |
| 로그인 시도 제한 | 10분 기다린 뒤 다시 시도하거나, 관리자에게 임시 비밀번호 재발급 요청 |

유일한 관리자 비밀번호를 잊었다면 `admin_recover.py`를 운영자 컴퓨터에서 사용할 수 있습니다.
Python 설치 후 `pip install -r requirements.txt`를 실행하고, 실제 연결 정보를 GitHub에 올리지 않는 `.streamlit/secrets.toml`에 저장한 다음
`python admin_recover.py`를 실행하세요. 기존 관리자 아이디와 새 비밀번호를 입력하면 기존 로그인을 해제하고 비밀번호를 바꿉니다.

Supabase Table Editor에서 데이터가 안 보이면 스키마 선택을 `public`에서 **`backstage`**로 바꿔 확인할 수 있습니다.
운영 데이터 JSON 내보내기는 멤버 관리에 있습니다. 개인정보를 포함하므로 멤버 전체에게 공개 게시하지 마세요.
자동 복원이나 DB 전체 백업을 대체하는 파일은 아닙니다.

## 제작 시 확인한 범위

핵심 서비스 기능은 SQLite 기반 자동 테스트로 검증했습니다. Python 및 일정 결과표 JavaScript 구문을 점검했습니다.
제작 환경에서는 Streamlit 패키지를 설치할 수 없어 실제 Streamlit 화면 실행을 검증하지 못했습니다.
사용자의 실제 Supabase/PostgreSQL 접속과 Streamlit 배포는 위 순서대로 수행한 뒤 확인해야 합니다.

## 공식 근거

- [Streamlit 무료 Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud)
- [배포 화면과 Secrets 입력](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
- [Secrets를 Git에 올리지 않는 방법](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- [Public/Private 앱과 멤버 공유](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)
- [로컬 파일의 지속성 한계](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)
- [Streamlit 앱 휴면](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)
- [Supabase Session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Supabase 무료 요금제](https://supabase.com/pricing)
- [Supabase Free 휴면](https://supabase.com/kb/faqs/platform/free-project-pausing)
