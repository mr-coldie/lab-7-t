from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest

from bandroom.database import Database
from bandroom.service import AppError, BandService, date_range, poll_slots
from bandroom.timetable import heatmap_html

SETUP_KEY = 'test-only-bootstrap-key-not-for-deployment-847923'
ADMIN_PASSWORD = 'Admin-test-password-123'
MEMBER_PASSWORD = 'Member-test-password-123'
NEW_PASSWORD = 'Changed-test-password-456'


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'band.db'
        self.db = Database(sqlite_path=self.path)
        self.db.initialize()
        self.service = BandService(self.db, SETUP_KEY)
        self.admin = self.service.create_workspace(SETUP_KEY, '테스트 밴드', '관리자', 'leader', ADMIN_PASSWORD, '기타')

    def tearDown(self):
        self.directory.cleanup()

    def member(self, username='member'):
        user_id = self.service.create_member(self.admin, '멤버', username, MEMBER_PASSWORD, '베이스')
        token = self.service.login(username, MEMBER_PASSWORD)
        return user_id, self.service.change_password(token, MEMBER_PASSWORD, NEW_PASSWORD)

    def poll(self):
        return self.service.create_poll(self.admin, '합주 날짜', '2026-12-28', '2026-12-29', 1080, 1170)

    def test_setup_is_one_time_and_requires_secret(self):
        with self.assertRaises(AppError):
            self.service.create_workspace('wrong', '외부 밴드', '외부', 'outsider', ADMIN_PASSWORD)
        with self.assertRaises(AppError):
            self.service.create_workspace(SETUP_KEY, '외부 밴드', '외부', 'outsider', ADMIN_PASSWORD)
        with self.db.transaction() as tx:
            self.assertEqual(tx.one('SELECT COUNT(*) AS n FROM users')['n'], 1)

    def test_passwords_are_salted_and_sessions_are_hashed(self):
        with self.db.transaction() as tx:
            user = tx.one('SELECT * FROM users')
            stored = tx.one('SELECT * FROM sessions')
        self.assertNotEqual(user['password_hash'], ADMIN_PASSWORD)
        self.assertEqual(len(user['salt']), 32)
        self.assertEqual(stored['token_hash'], hashlib.sha256(self.admin.encode()).hexdigest())
        self.assertNotEqual(stored['token_hash'], self.admin)
        snapshot = self.service.snapshot(self.admin)
        self.assertNotIn('password_hash', json.dumps(snapshot))
        self.assertNotIn('token_hash', json.dumps(snapshot))

    def test_usernames_are_case_insensitive_and_unique(self):
        self.service.create_member(self.admin, '멤버', 'Alice', MEMBER_PASSWORD)
        self.assertEqual(self.service.current_user(self.service.login('ALICE', MEMBER_PASSWORD))['username'], 'alice')
        with self.assertRaises(AppError):
            self.service.create_member(self.admin, '다른 사람', 'alice', MEMBER_PASSWORD)

    def test_temporary_password_blocks_data_and_writes(self):
        self.service.create_member(self.admin, '멤버', 'temporary', MEMBER_PASSWORD)
        token = self.service.login('temporary', MEMBER_PASSWORD)
        self.assertTrue(self.service.current_user(token)['must_change'])
        with self.assertRaises(AppError): self.service.snapshot(token)
        with self.assertRaises(AppError): self.service.create_song(token, '곡', '가수', '추천')
        token = self.service.change_password(token, MEMBER_PASSWORD, NEW_PASSWORD)
        self.assertFalse(self.service.current_user(token)['must_change'])
        self.assertTrue(self.service.snapshot(token)['users'])

    def test_member_permissions_are_enforced_in_service(self):
        uid, member = self.member()
        blocked = [
            lambda: self.service.create_member(member, '외부', 'other', MEMBER_PASSWORD),
            lambda: self.service.create_poll(member, '일정', '2026-12-28', '2026-12-29', 1080, 1170),
            lambda: self.service.save_notice(member, '제목', '내용'),
            lambda: self.service.rename_workspace(member, '새 이름'),
            lambda: self.service.reset_password(member, uid, MEMBER_PASSWORD),
            lambda: self.service.update_member(member, uid, '변경', '드럼', 'admin', True),
            lambda: self.service.export_data(member),
        ]
        for function in blocked:
            with self.assertRaises(AppError): function()

    def test_availability_saves_full_grid_and_distinguishes_pending(self):
        uid, member = self.member()
        pid = self.poll()
        original = self.service.snapshot(self.admin)
        self.assertEqual(original['availability'], [])
        self.assertEqual(original['responses'], [])
        selected = {('2026-12-28', 1080), ('2026-12-29', 1110)}
        self.service.save_availability(member, pid, selected)
        snapshot = self.service.snapshot(self.admin)
        self.assertEqual(len(snapshot['availability']), 6)
        self.assertEqual(sum(r['available'] for r in snapshot['availability']), 2)
        self.assertEqual(snapshot['responses'][0]['user_id'], uid)
        self.assertFalse(any(r['user_id'] == snapshot['user']['id'] for r in snapshot['availability']))
        self.service.save_availability(member, pid, set())
        snapshot = self.service.snapshot(self.admin)
        self.assertEqual(len(snapshot['availability']), 6)
        self.assertEqual(sum(r['available'] for r in snapshot['availability']), 0)
        self.assertEqual(len(snapshot['responses']), 1)

    def test_availability_only_updates_current_user_and_rejects_out_of_range(self):
        uid, member = self.member()
        pid = self.poll()
        self.service.save_availability(self.admin, pid, {('2026-12-28', 1080)})
        self.service.save_availability(member, pid, {('2026-12-29', 1110)})
        with self.assertRaises(AppError): self.service.save_availability(member, pid, {('2026-12-28', 1081)})
        with self.assertRaises(AppError): self.service.save_availability(member, pid, {('2026-12-30', 1080)})
        self.assertEqual(len(self.service.snapshot(self.admin)['availability']), 12)

    def test_poll_validation_and_delete_cascade(self):
        for first, last, start, end in [('2026-02-30', '2026-03-01', 0, 30), ('2026-12-28', '2027-01-15', 0, 30), ('2026-12-28', '2026-12-29', 0, 31), ('2026-12-28', '2026-12-29', 60, 30)]:
            with self.assertRaises(AppError): self.service.create_poll(self.admin, '제목', first, last, start, end)
        pid = self.poll()
        self.service.save_availability(self.admin, pid, set())
        self.service.delete_poll(self.admin, pid)
        snapshot = self.service.snapshot(self.admin)
        self.assertEqual(snapshot['polls'], [])
        self.assertEqual(snapshot['availability'], [])
        self.assertEqual(snapshot['responses'], [])

    def test_ratings_require_reasons_and_upsert_one_per_member(self):
        _, member = self.member()
        sid = self.service.create_song(member, '추천곡', '아티스트', '같이 하고 싶어요.')
        for score, reason in [(0, '이유'), (6, '이유'), (3.5, '이유'), (True, '이유'), (4, '  ')]:
            with self.assertRaises(AppError): self.service.save_rating(member, sid, score, reason)
        self.service.save_rating(member, sid, 5, '좋은 곡이에요.')
        self.service.save_rating(member, sid, 2, '연습 시간이 부족해요.')
        self.service.save_rating(self.admin, sid, 4, '좋아요.')
        ratings = self.service.snapshot(self.admin)['ratings']
        self.assertEqual(len(ratings), 2)
        self.assertEqual(sum(r['score'] for r in ratings) / 2, 3)
        self.assertEqual(next(r for r in ratings if r['score'] == 2)['reason'], '연습 시간이 부족해요.')

    def test_song_delete_permissions_and_cascade(self):
        _, member = self.member()
        sid = self.service.create_song(self.admin, '관리자 곡', '가수', '추천')
        self.service.save_rating(member, sid, 3, '보통')
        with self.assertRaises(AppError): self.service.delete_song(member, sid)
        self.service.delete_song(self.admin, sid)
        self.assertEqual(self.service.snapshot(self.admin)['ratings'], [])
        own = self.service.create_song(member, '멤버 곡', '가수', '추천')
        self.service.delete_song(member, own)
        self.assertEqual(self.service.snapshot(self.admin)['songs'], [])

    def test_notice_create_update_and_delete(self):
        nid = self.service.save_notice(self.admin, '합주 공지', '내용', True)
        self.service.save_notice(self.admin, '수정된 공지', '새 내용', False, nid)
        notice = self.service.snapshot(self.admin)['notices'][0]
        self.assertEqual(notice['id'], nid)
        self.assertEqual(notice['body'], '새 내용')
        self.assertFalse(notice['pinned'])
        self.service.delete_notice(self.admin, nid)
        self.assertEqual(self.service.snapshot(self.admin)['notices'], [])

    def test_reset_password_revokes_sessions_and_requires_change(self):
        uid, member = self.member()
        self.service.reset_password(self.admin, uid, 'Reset-test-password-789')
        with self.assertRaises(AppError): self.service.current_user(member)
        with self.assertRaises(AppError): self.service.login('member', NEW_PASSWORD)
        token = self.service.login('member', 'Reset-test-password-789')
        self.assertTrue(self.service.current_user(token)['must_change'])

    def test_deactivation_revokes_login_and_excludes_from_counts(self):
        uid, member = self.member()
        pid = self.poll()
        sid = self.service.create_song(self.admin, '추천곡', '가수', '추천')
        self.service.save_availability(member, pid, set())
        self.service.save_rating(member, sid, 5, '좋아요.')
        self.service.update_member(self.admin, uid, '멤버', '베이스', 'member', False)
        with self.assertRaises(AppError): self.service.current_user(member)
        with self.assertRaises(AppError): self.service.login('member', NEW_PASSWORD)
        data = self.service.snapshot(self.admin)
        self.assertEqual(data['ratings'], [])
        self.assertEqual(data['responses'], [])
        self.assertEqual(data['availability'], [])
        self.assertFalse(next(u for u in data['users'] if u['id'] == uid)['active'])

    def test_last_admin_cannot_remove_own_access(self):
        uid = self.service.current_user(self.admin)['id']
        for role, active in [('member', True), ('admin', False)]:
            with self.assertRaises(AppError): self.service.update_member(self.admin, uid, '관리자', '기타', role, active)

    def test_login_rate_limit_is_persistent(self):
        for _ in range(8):
            with self.assertRaises(AppError): self.service.login('leader', 'invalid')
        restarted = BandService(Database(sqlite_path=self.path), SETUP_KEY)
        with self.assertRaisesRegex(AppError, '10분'): restarted.login('leader', ADMIN_PASSWORD)

    def test_logout_and_expired_session(self):
        token = self.service.login('leader', ADMIN_PASSWORD)
        self.service.logout(token)
        with self.assertRaises(AppError): self.service.current_user(token)
        with self.db.transaction(write=True) as tx:
            tx.execute('UPDATE sessions SET expires_at=?', (int(time.time()) - 1,))
        with self.assertRaises(AppError): self.service.snapshot(self.admin)

    def test_password_change_revokes_other_sessions(self):
        second = self.service.login('leader', ADMIN_PASSWORD)
        fresh = self.service.change_password(self.admin, ADMIN_PASSWORD, NEW_PASSWORD)
        self.assertEqual(self.service.current_user(fresh)['username'], 'leader')
        with self.assertRaises(AppError): self.service.current_user(self.admin)
        with self.assertRaises(AppError): self.service.current_user(second)
        with self.assertRaises(AppError): self.service.login('leader', ADMIN_PASSWORD)

    def test_concurrent_admin_changes_keep_an_active_admin(self):
        uid = self.service.create_member(self.admin, '두 번째 관리자', 'admin2', MEMBER_PASSWORD, role='admin')
        second = self.service.change_password(self.service.login('admin2', MEMBER_PASSWORD), MEMBER_PASSWORD, NEW_PASSWORD)
        first_id = self.service.current_user(self.admin)['id']
        def demote(arguments):
            actor, target = arguments
            try:
                self.service.update_member(actor, target, '멤버', '기타', 'member', True)
                return True
            except AppError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(demote, [(self.admin, uid), (second, first_id)]))
        with self.db.transaction() as tx:
            self.assertGreaterEqual(tx.one("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND active=1")['n'], 1)

    def test_data_survives_service_restart_and_export_omits_secrets(self):
        sid = self.service.create_song(self.admin, '보관할 곡', '가수', '추천')
        restarted = BandService(Database(sqlite_path=self.path), SETUP_KEY)
        self.assertEqual(restarted.snapshot(self.admin)['songs'][0]['id'], sid)
        exported = json.dumps(restarted.export_data(self.admin))
        for secret in [ADMIN_PASSWORD, self.admin, SETUP_KEY, 'password_hash', 'salt', 'token_hash']:
            self.assertNotIn(secret, exported)

    def test_link_and_sql_injection_handling(self):
        for link in ['javascript:alert(1)', 'data:text/html,test', 'not-a-url']:
            with self.assertRaises(AppError): self.service.create_song(self.admin, '곡', '가수', '추천', link)
        malicious = "'); DROP TABLE users; --"
        self.service.create_song(self.admin, malicious, '가수', '<script>alert(1)</script>')
        data = self.service.snapshot(self.admin)
        self.assertEqual(data['songs'][0]['title'], malicious)
        self.assertEqual(len(data['users']), 1)

    def test_concurrent_first_admin_creation_is_atomic(self):
        other = Database(sqlite_path=Path(self.directory.name) / 'fresh.db')
        other.initialize()
        service = BandService(other, SETUP_KEY)
        def create(number):
            try:
                service.create_workspace(SETUP_KEY, '밴드', '관리자', f'admin{number}', ADMIN_PASSWORD)
                return True
            except AppError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, [1, 2]))
        self.assertEqual(sum(results), 1)
        with other.transaction() as tx:
            self.assertEqual(tx.one('SELECT COUNT(*) AS n FROM users')['n'], 1)


class TimetableTests(unittest.TestCase):
    def test_heatmap_escapes_untrusted_names_and_has_each_slot(self):
        poll = {'id': 'poll', 'start_date': '2026-12-28', 'end_date': '2026-12-29', 'start_minute': 1080, 'end_minute': 1140}
        payload = '</script><img src=x onerror=alert(1)>'
        members = [{'id': 'u1', 'name': payload, 'instrument': '기타'}, {'id': 'u2', 'name': '멤버', 'instrument': '드럼'}]
        rows = [{'poll_id': 'poll', 'user_id': 'u1', 'slot_date': '2026-12-28', 'minute': 1080, 'available': 1}]
        markup = heatmap_html(poll, members, rows)
        self.assertNotIn(payload, markup)
        self.assertIn('&lt;/script&gt;', markup)
        self.assertIn('\\u003c/script', markup)
        self.assertEqual(markup.count('class="cell h'), 4)
        self.assertIn('미응답', markup)
        self.assertIn('pointerenter', markup)

    def test_date_range_and_midnight_boundary(self):
        self.assertEqual(date_range('2026-12-31', '2027-01-01'), ['2026-12-31', '2027-01-01'])
        self.assertEqual(poll_slots({'start_date': '2026-12-28', 'end_date': '2026-12-28', 'start_minute': 1410, 'end_minute': 1440}), [('2026-12-28', 1410)])


if __name__ == '__main__':
    unittest.main()
