"""Operator-only recovery for an existing admin account. Never deployed as a page."""
from getpass import getpass
from pathlib import Path
import secrets
import tomllib

from bandroom.database import Database
from bandroom.service import hash_password, valid_password, valid_username


def main():
    path = Path(__file__).parent / '.streamlit' / 'secrets.toml'
    if not path.exists():
        raise SystemExit('운영자 컴퓨터의 .streamlit/secrets.toml에 실제 연결 정보를 넣어 주세요. 이 파일은 GitHub에 올리지 마세요.')
    config = tomllib.loads(path.read_text(encoding='utf-8'))
    if config.get('database'):
        db = Database(postgres={k: v for k, v in config['database'].items() if k in ('host', 'port', 'dbname', 'user', 'password')})
    elif config.get('database_url'):
        db = Database(postgres=config['database_url'])
    elif config.get('local_mode'):
        db = Database(sqlite_path=Path(__file__).parent / 'data/bandroom.db')
    else:
        raise SystemExit('데이터베이스 연결 정보가 없어요.')
    login = valid_username(input('복구할 기존 관리자 아이디: '))
    password = valid_password(getpass('새 비밀번호 (10자 이상): '))
    if password != getpass('새 비밀번호 확인: '):
        raise SystemExit('비밀번호 확인이 일치하지 않아요.')
    with db.transaction(write=True) as tx:
        user = tx.one("SELECT id FROM users WHERE username=? AND role='admin'", (login,))
        if not user:
            raise SystemExit('해당 관리자 계정을 찾지 못했어요. 일반 멤버를 관리자로 승격하는 도구가 아니에요.')
        salt = secrets.token_hex(16)
        tx.execute('UPDATE users SET password_hash=?,salt=?,active=1,must_change=0 WHERE id=?', (hash_password(password, salt), salt, user['id']))
        tx.execute('DELETE FROM sessions WHERE user_id=?', (user['id'],))
        tx.execute('DELETE FROM login_attempts WHERE attempt_key=?', (login,))
    print('관리자 비밀번호를 변경하고 기존 로그인을 해제했어요.')


if __name__ == '__main__':
    main()
