"""All application permissions live here, independently of the Streamlit UI."""
from __future__ import annotations

from datetime import date, timedelta
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import parse_qs, unquote, urlparse
from uuid import uuid4

from .database import Database

PASSWORD_ITERATIONS = 600_000
SESSION_SECONDS = 7 * 24 * 60 * 60


class AppError(Exception):
    pass


def require(condition: bool, message: str):
    if not condition:
        raise AppError(message)


def clean(value: str, label: str, minimum: int = 1, maximum: int = 200) -> str:
    require(isinstance(value, str), f'{label}을(를) 입력해 주세요.')
    value = value.strip()
    require(minimum <= len(value) <= maximum, f'{label}은(는) {minimum}~{maximum}자로 입력해 주세요.')
    return value


def valid_username(value: str) -> str:
    value = clean(value, '아이디', 3, 32).lower()
    require(bool(re.fullmatch(r'[a-z0-9_.-]+', value)), '아이디는 영문·숫자·밑줄·점·하이픈만 사용할 수 있어요.')
    return value


def valid_password(value: str) -> str:
    require(isinstance(value, str) and 10 <= len(value) <= 128, '비밀번호는 10~128자로 입력해 주세요.')
    return value


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), PASSWORD_ITERATIONS).hex()


def public_user(user: dict) -> dict:
    return {k: user[k] for k in ('id', 'username', 'name', 'instrument', 'role', 'must_change', 'active', 'created_at')}


def reference_link(value: str) -> str:
    value = clean(value, '참고 링크', 0, 1000)
    if value:
        try:
            parsed = urlparse(value)
            valid = parsed.scheme in ('http', 'https') and bool(parsed.hostname)
        except ValueError:
            valid = False
        require(valid, '참고 링크는 http 또는 https 주소를 입력해 주세요.')
    return value


def youtube_preview(link: str) -> dict | None:
    """Derive a still thumbnail and external link without retrieving video/audio."""
    if not isinstance(link, str):
        return None
    try:
        parsed = urlparse(link)
        host = (parsed.hostname or '').lower().rstrip('.')
        if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password:
            return None
        if parsed.port not in (None, 80 if parsed.scheme == 'http' else 443):
            return None
        parts = [unquote(part) for part in parsed.path.strip('/').split('/') if part]
        video_id = None
        if host in ('youtu.be', 'www.youtu.be') and len(parts) == 1:
            video_id = parts[0]
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
            if parts == ['watch']:
                video_id = parse_qs(parsed.query).get('v', [None])[0]
            elif len(parts) == 2 and parts[0] in ('shorts', 'live', 'embed'):
                video_id = parts[1]
        elif host in ('youtube-nocookie.com', 'www.youtube-nocookie.com') and len(parts) == 2 and parts[0] == 'embed':
            video_id = parts[1]
        if not isinstance(video_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            return None
    except (ValueError, TypeError):
        return None
    return {
        'video_id': video_id,
        'thumbnail': f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg',
        'url': link.strip(),
    }


def date_range(start: str, end: str) -> list[str]:
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError):
        raise AppError('올바른 날짜를 선택해 주세요.') from None
    require(first.isoformat() == start and last.isoformat() == end, '올바른 날짜를 선택해 주세요.')
    require(0 <= (last - first).days < 14, '일정 기간은 시작일부터 최대 14일까지 선택해 주세요.')
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def poll_slots(poll: dict) -> list[tuple[str, int]]:
    return [(day, minute) for day in date_range(poll['start_date'], poll['end_date'])
            for minute in range(poll['start_minute'], poll['end_minute'], 30)]


class BandService:
    def __init__(self, database: Database, setup_key: str = ''):
        self.db = database
        self.setup_key = setup_key

    def setup_required(self) -> bool:
        with self.db.transaction() as tx:
            return tx.one("SELECT id FROM workspace WHERE id='main'") is None

    def _throttle(self, tx, key: str):
        row = tx.one('SELECT * FROM login_attempts WHERE attempt_key=?', (key,))
        require(not row or row['blocked_until'] <= int(time.time()), '시도가 너무 많아요. 10분 후 다시 시도해 주세요.')
        return row

    def _failed_attempt(self, tx, key: str, previous: dict | None):
        now = int(time.time())
        count = previous['failures'] + 1 if previous and previous['last_attempt'] > now - 600 else 1
        tx.execute('''INSERT INTO login_attempts(attempt_key,failures,last_attempt,blocked_until)
            VALUES(?,?,?,?) ON CONFLICT(attempt_key) DO UPDATE SET failures=excluded.failures,
            last_attempt=excluded.last_attempt, blocked_until=excluded.blocked_until''',
            (key, count, now, now + 600 if count >= 8 else 0))

    def create_workspace(self, setup_key: str, band: str, name: str, username: str, password: str, instrument: str = '') -> str:
        require(len(self.setup_key) >= 24 and not self.setup_key.lower().startswith(('change_', 'replace', '여기에')),
                '운영자가 Streamlit Secrets에 24자 이상의 초기 설정 키(setup_key)를 지정해야 해요.')
        # Commit throttling separately so a failed setup does not roll back its counter.
        with self.db.transaction(write=True) as tx:
            previous = self._throttle(tx, '__setup__')
            correct = isinstance(setup_key, str) and hmac.compare_digest(setup_key.encode(), self.setup_key.encode())
            if not correct:
                self._failed_attempt(tx, '__setup__', previous)
        require(correct, '초기 설정 키가 일치하지 않아요.')
        band, name = clean(band, '밴드 이름', 1, 40), clean(name, '이름', 1, 30)
        username, password = valid_username(username), valid_password(password)
        instrument = clean(instrument, '파트', 0, 40)
        user_id, salt, now = str(uuid4()), secrets.token_hex(16), int(time.time())
        hashed = hash_password(password, salt)
        try:
            with self.db.transaction(write=True) as tx:
                require(tx.one("SELECT id FROM workspace WHERE id='main'") is None, '이미 설정이 끝났어요. 로그인해 주세요.')
                tx.execute("INSERT INTO workspace(id,name,created_at) VALUES('main',?,?)", (band, now))
                tx.execute('''INSERT INTO users(id,username,name,instrument,role,password_hash,salt,must_change,active,created_at)
                    VALUES(?,?,?,?,?,?,?,0,1,?)''', (user_id, username, name, instrument, 'admin', hashed, salt, now))
                tx.execute("DELETE FROM login_attempts WHERE attempt_key='__setup__'")
                return self._new_session(tx, user_id)
        except Exception as error:
            if isinstance(error, AppError):
                raise
            if not self.setup_required():
                raise AppError('이미 설정이 끝났어요. 로그인해 주세요.') from None
            raise

    def _new_session(self, tx, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        tx.execute('DELETE FROM sessions WHERE expires_at<=?', (int(time.time()),))
        tx.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)',
                   (hashlib.sha256(token.encode()).hexdigest(), user_id, int(time.time()) + SESSION_SECONDS))
        return token

    def login(self, username: str, password: str) -> str:
        username = valid_username(username)
        require(isinstance(password, str) and len(password) <= 128, '아이디 또는 비밀번호를 확인해 주세요.')
        with self.db.transaction(write=True) as tx:
            previous = self._throttle(tx, username)
            user = tx.one('SELECT * FROM users WHERE username=?', (username,))
            salt = user['salt'] if user else '00' * 16
            hashed = hash_password(password, salt)
            ok = user and user['active'] and hmac.compare_digest(hashed, user['password_hash'])
            if not ok:
                self._failed_attempt(tx, username, previous)
                token = None
            else:
                tx.execute('DELETE FROM login_attempts WHERE attempt_key=? OR last_attempt<?', (username, int(time.time()) - 86400))
                token = self._new_session(tx, user['id'])
        require(token is not None, '아이디 또는 비밀번호를 확인해 주세요.')
        return token

    def _actor(self, tx, token: str, *, admin: bool = False, allow_temporary: bool = False) -> dict:
        require(isinstance(token, str) and 20 <= len(token) <= 256, '다시 로그인해 주세요.')
        user = tx.one('''SELECT u.* FROM sessions s JOIN users u ON s.user_id=u.id
            WHERE s.token_hash=? AND s.expires_at>? AND u.active=1''',
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time())))
        require(user is not None, '로그인이 만료되었어요. 다시 로그인해 주세요.')
        require(allow_temporary or not user['must_change'], '먼저 임시 비밀번호를 변경해 주세요.')
        require(not admin or user['role'] == 'admin', '관리자만 사용할 수 있는 기능이에요.')
        return user

    def current_user(self, token: str) -> dict:
        with self.db.transaction() as tx:
            return public_user(self._actor(tx, token, allow_temporary=True))

    def logout(self, token: str):
        with self.db.transaction(write=True) as tx:
            tx.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))

    def change_password(self, token: str, current_password: str, new_password: str) -> str:
        new_password = valid_password(new_password)
        require(isinstance(current_password, str) and len(current_password) <= 128, '현재 비밀번호를 입력해 주세요.')
        require(current_password != new_password, '현재 비밀번호와 다른 비밀번호를 입력해 주세요.')
        with self.db.transaction(write=True) as tx:
            user = self._actor(tx, token, allow_temporary=True)
            require(hmac.compare_digest(hash_password(current_password, user['salt']), user['password_hash']), '현재 비밀번호가 일치하지 않아요.')
            salt = secrets.token_hex(16)
            tx.execute('UPDATE users SET password_hash=?,salt=?,must_change=0 WHERE id=?',
                       (hash_password(new_password, salt), salt, user['id']))
            tx.execute('DELETE FROM sessions WHERE user_id=?', (user['id'],))
            return self._new_session(tx, user['id'])

    def snapshot(self, token: str) -> dict:
        with self.db.transaction() as tx:
            user = self._actor(tx, token)
            members = tx.all('SELECT * FROM users ORDER BY created_at,id')
            return {
                'user': public_user(user),
                'workspace': tx.one("SELECT name FROM workspace WHERE id='main'"),
                'users': [public_user(u) for u in members if user['role'] == 'admin' or u['active']],
                'polls': tx.all('SELECT * FROM polls ORDER BY created_at DESC,id'),
                'availability': tx.all('SELECT a.* FROM availability a JOIN users u ON a.user_id=u.id WHERE u.active=1'),
                'responses': tx.all('SELECT r.* FROM responses r JOIN users u ON r.user_id=u.id WHERE u.active=1'),
                'songs': tx.all('SELECT * FROM songs ORDER BY created_at DESC,id'),
                'ratings': tx.all('SELECT r.* FROM ratings r JOIN users u ON r.user_id=u.id WHERE u.active=1'),
                'notices': tx.all('SELECT * FROM notices ORDER BY pinned DESC,created_at DESC,id'),
            }

    def create_member(self, token: str, name: str, username: str, password: str, instrument: str = '', role: str = 'member') -> str:
        username, password = valid_username(username), valid_password(password)
        name, instrument = clean(name, '이름', 1, 30), clean(instrument, '파트', 0, 40)
        require(role in ('admin', 'member'), '올바른 권한을 선택해 주세요.')
        salt, uid = secrets.token_hex(16), str(uuid4())
        hashed = hash_password(password, salt)
        with self.db.transaction(write=True) as tx:
            self._actor(tx, token, admin=True)
            tx.lock_workspace()
            require(tx.one('SELECT id FROM users WHERE username=?', (username,)) is None, '이미 사용 중인 아이디예요.')
            tx.execute('''INSERT INTO users(id,username,name,instrument,role,password_hash,salt,must_change,active,created_at)
                VALUES(?,?,?,?,?,?,?,1,1,?)''', (uid, username, name, instrument, role, hashed, salt, int(time.time())))
        return uid

    def update_member(self, token: str, user_id: str, name: str, instrument: str, role: str, active: bool):
        name, instrument = clean(name, '이름', 1, 30), clean(instrument, '파트', 0, 40)
        require(role in ('admin', 'member') and isinstance(active, bool), '올바른 멤버 설정이 아니에요.')
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token, admin=True)
            tx.lock_workspace()
            target = tx.one('SELECT * FROM users WHERE id=?', (user_id,))
            require(target is not None, '멤버를 찾을 수 없어요.')
            require(user_id != actor['id'] or (active and role == 'admin'), '내 관리자 권한과 활성 상태는 유지해야 해요.')
            count = tx.one("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND active=1")['n']
            require(not (target['role'] == 'admin' and target['active'] and (not active or role != 'admin') and count <= 1), '활성 관리자가 한 명 이상 필요해요.')
            tx.execute('UPDATE users SET name=?,instrument=?,role=?,active=? WHERE id=?', (name, instrument, role, int(active), user_id))
            if not active:
                tx.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))

    def reset_password(self, token: str, user_id: str, password: str):
        password = valid_password(password)
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token, admin=True)
            require(user_id != actor['id'], '내 비밀번호는 비밀번호 변경 메뉴에서 바꿔 주세요.')
            require(tx.one('SELECT id FROM users WHERE id=?', (user_id,)) is not None, '멤버를 찾을 수 없어요.')
            salt = secrets.token_hex(16)
            tx.execute('UPDATE users SET password_hash=?,salt=?,must_change=1 WHERE id=?', (hash_password(password, salt), salt, user_id))
            tx.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
            tx.execute('DELETE FROM login_attempts WHERE attempt_key=(SELECT username FROM users WHERE id=?)', (user_id,))

    def rename_workspace(self, token: str, name: str):
        name = clean(name, '밴드 이름', 1, 40)
        with self.db.transaction(write=True) as tx:
            self._actor(tx, token, admin=True)
            tx.execute("UPDATE workspace SET name=? WHERE id='main'", (name,))

    def create_poll(self, token: str, title: str, start_date: str, end_date: str, start_minute: int, end_minute: int, description: str = '') -> str:
        date_range(start_date, end_date)
        require(type(start_minute) is int and type(end_minute) is int and 0 <= start_minute < end_minute <= 1440
                and start_minute % 30 == end_minute % 30 == 0, '시작·종료 시간은 30분 단위로 선택해 주세요.')
        title, poll_id = clean(title, '일정 제목', 1, 80), str(uuid4())
        description = clean(description, '일정 설명', 0, 5000)
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token, admin=True)
            tx.execute('INSERT INTO polls(id,title,start_date,end_date,start_minute,end_minute,description,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                       (poll_id, title, start_date, end_date, start_minute, end_minute, description, actor['id'], int(time.time())))
        return poll_id

    def update_poll(self, token: str, poll_id: str, title: str, start_date: str, end_date: str,
                    start_minute: int, end_minute: int, description: str = '', expected_revision: int | None = None):
        date_range(start_date, end_date)
        require(type(start_minute) is int and type(end_minute) is int and 0 <= start_minute < end_minute <= 1440
                and start_minute % 30 == end_minute % 30 == 0, '시작·종료 시간은 30분 단위로 선택해 주세요.')
        title, description = clean(title, '일정 제목', 1, 80), clean(description, '일정 설명', 0, 5000)
        with self.db.transaction(write=True) as tx:
            self._actor(tx, token, admin=True)
            poll = tx.one('SELECT * FROM polls WHERE id=?' + (' FOR UPDATE' if tx.postgres else ''), (poll_id,))
            require(poll is not None, '일정 조율을 찾을 수 없어요.')
            require(expected_revision is None or expected_revision == poll['revision'],
                    '다른 관리자가 일정을 변경했어요. 새로고침 후 다시 수정해 주세요.')
            # Only change the visible window. Never delete or rewrite availability.
            tx.execute('''UPDATE polls SET title=?,description=?,start_date=?,end_date=?,start_minute=?,end_minute=?,
                revision=revision+1 WHERE id=?''', (title, description, start_date, end_date, start_minute, end_minute, poll_id))

    def delete_poll(self, token: str, poll_id: str):
        with self.db.transaction(write=True) as tx:
            self._actor(tx, token, admin=True)
            tx.execute('DELETE FROM polls WHERE id=?', (poll_id,))

    def save_availability(self, token: str, poll_id: str, selected: set[tuple[str, int]], expected_revision: int | None = None):
        require(isinstance(selected, (set, list, tuple)), '올바른 시간표가 아니에요.')
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token)
            poll = tx.one('SELECT * FROM polls WHERE id=?' + (' FOR UPDATE' if tx.postgres else ''), (poll_id,))
            require(poll is not None, '일정 조율을 찾을 수 없어요.')
            require(expected_revision is None or expected_revision == poll['revision'],
                    '일정 범위나 설명이 변경됐어요. 새로고침 후 새 시간표에서 다시 저장해 주세요.')
            allowed = set(poll_slots(poll))
            require(len(selected) <= len(allowed) and all(isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str) and type(s[1]) is int for s in selected), '올바른 시간표가 아니에요.')
            selected = set(selected)
            require(selected <= allowed, '일정 범위를 벗어난 시간이 있어요.')
            # Update submitted cells only; retain every response outside the current
            # date/time window so it can reappear after a future expansion.
            tx.many('''INSERT INTO availability(poll_id,user_id,slot_date,minute,available) VALUES(?,?,?,?,?)
                ON CONFLICT(poll_id,user_id,slot_date,minute) DO UPDATE SET available=excluded.available''',
                    [(poll_id, actor['id'], day, minute, int((day, minute) in selected)) for day, minute in sorted(allowed)])
            tx.execute('''INSERT INTO responses(poll_id,user_id,updated_at) VALUES(?,?,?)
                ON CONFLICT(poll_id,user_id) DO UPDATE SET updated_at=excluded.updated_at''', (poll_id, actor['id'], int(time.time())))

    def create_song(self, token: str, title: str, artist: str, reason: str, link: str = '') -> str:
        title, artist = clean(title, '곡 제목', 1, 150), clean(artist, '아티스트', 1, 100)
        reason, link = clean(reason, '추천 이유', 1, 2000), reference_link(link)
        song_id = str(uuid4())
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token)
            tx.execute('INSERT INTO songs(id,title,artist,reason,link,created_by,created_at) VALUES(?,?,?,?,?,?,?)',
                       (song_id, title, artist, reason, link, actor['id'], int(time.time())))
        return song_id

    def update_song(self, token: str, song_id: str, title: str, artist: str, reason: str, link: str = ''):
        title, artist = clean(title, '곡 제목', 1, 150), clean(artist, '아티스트', 1, 100)
        reason, link = clean(reason, '추천 이유', 1, 2000), reference_link(link)
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token)
            song = tx.one('SELECT * FROM songs WHERE id=?', (song_id,))
            require(song is not None, '곡을 찾을 수 없어요.')
            require(actor['role'] == 'admin' or actor['id'] == song['created_by'], '곡을 등록한 멤버와 관리자만 수정할 수 있어요.')
            tx.execute('UPDATE songs SET title=?,artist=?,reason=?,link=? WHERE id=?',
                       (title, artist, reason, link, song_id))

    def save_rating(self, token: str, song_id: str, score: int, reason: str):
        require(type(score) is int and 1 <= score <= 5, '점수는 1~5점으로 선택해 주세요.')
        reason = clean(reason, '평가 이유', 1, 2000)
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token)
            require(tx.one('SELECT id FROM songs WHERE id=?', (song_id,)) is not None, '곡을 찾을 수 없어요.')
            tx.execute('''INSERT INTO ratings(song_id,user_id,score,reason,updated_at) VALUES(?,?,?,?,?)
                ON CONFLICT(song_id,user_id) DO UPDATE SET score=excluded.score,reason=excluded.reason,updated_at=excluded.updated_at''',
                (song_id, actor['id'], score, reason, int(time.time())))

    def delete_song(self, token: str, song_id: str):
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token)
            song = tx.one('SELECT * FROM songs WHERE id=?', (song_id,))
            require(song is not None, '곡을 찾을 수 없어요.')
            require(actor['role'] == 'admin' or actor['id'] == song['created_by'], '내가 등록한 곡만 삭제할 수 있어요.')
            tx.execute('DELETE FROM songs WHERE id=?', (song_id,))

    def save_notice(self, token: str, title: str, body: str, pinned: bool = False, notice_id: str | None = None) -> str:
        title, body = clean(title, '공지 제목', 1, 150), clean(body, '공지 내용', 1, 10000)
        with self.db.transaction(write=True) as tx:
            actor = self._actor(tx, token, admin=True)
            now = int(time.time())
            if notice_id:
                require(tx.one('SELECT id FROM notices WHERE id=?', (notice_id,)) is not None, '공지를 찾을 수 없어요.')
                tx.execute('UPDATE notices SET title=?,body=?,pinned=?,updated_at=? WHERE id=?', (title, body, int(bool(pinned)), now, notice_id))
            else:
                notice_id = str(uuid4())
                tx.execute('INSERT INTO notices(id,title,body,pinned,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                           (notice_id, title, body, int(bool(pinned)), actor['id'], now, now))
        return notice_id

    def delete_notice(self, token: str, notice_id: str):
        with self.db.transaction(write=True) as tx:
            self._actor(tx, token, admin=True)
            tx.execute('DELETE FROM notices WHERE id=?', (notice_id,))

    def export_data(self, token: str) -> dict:
        """Readable data export; passwords, setup keys and sessions never leave the server."""
        data = self.snapshot(token)
        require(data['user']['role'] == 'admin', '관리자만 내보낼 수 있어요.')
        data.pop('user')
        data['exported_at'] = int(time.time())
        data['note'] = '데이터 보관용 내보내기입니다. 비밀번호·로그인 세션은 없으며 자동 복원 기능은 포함하지 않습니다.'
        return data
