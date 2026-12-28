"""Run with: streamlit run streamlit_app.py"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from html import escape
import json
import os
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from bandroom.database import Database
from bandroom.service import AppError, BandService, date_range, poll_slots, youtube_preview
from bandroom.timetable import heatmap_html, time_label, poll_response_progress

ROOT = Path(__file__).parent
KST = ZoneInfo('Asia/Seoul')
st.set_page_config(page_title='BACKSTAGE · 우리의 합주 공간', page_icon='🎸', layout='wide')
st.markdown('<style>' + (ROOT / 'assets/style.css').read_text(encoding='utf-8') + '</style>', unsafe_allow_html=True)


def html(value):
    return escape(str(value), quote=True)


def song_header_html(song, recommender):
    return (f'<div class="song-title">{html(song["title"])} — {html(song["artist"])}</div>'
            f'<div class="song-recommender">{html(recommender)} 추천</div>')


def render_notice_body(body, key):
    # Native Markdown preserves paragraphs and formatting without allowing raw HTML.
    with st.container(key=f'notice_body_{key}'):
        st.markdown(body, unsafe_allow_html=False)


def render_poll_summary(poll, key):
    st.markdown(f'<div class="note-title">{html(poll["title"])}</div>', unsafe_allow_html=True)
    if poll.get('description'):
        render_notice_body(poll['description'], f'poll_{key}_{poll["id"]}')


def render_song_description(body, song_id):
    with st.container(key=f'song_description_{song_id}'):
        st.markdown(body, unsafe_allow_html=False)


def member_thought_html(member, rating):
    score = f'{rating["score"]}점' if rating else '미평가'
    body = rating['reason'] if rating else '아직 평가를 남기지 않았어요.'
    body_html = html(body).replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br>')
    muted = '' if rating else ' member-thought-pending'
    return (f'<div class="member-thought"><span class="pill">{html(member["name"])} · {html(score)}</span>'
            f'<div class="member-thought-body{muted}">{body_html}</div></div>')


def secret_value(name, default=None):
    try:
        return st.secrets.get(name, default)
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return default


@st.cache_resource(show_spinner=False)
def make_database(postgres_config, local_path, schema_version):
    # schema_version is included in Streamlit's cache key so upgrades run once.
    database = Database(postgres=postgres_config, sqlite_path=local_path)
    database.initialize()
    return database


def make_service(postgres_config, local_path, setup_key):
    # Cache the stateless storage only. Service objects must pick up new methods
    # after a source update instead of keeping an instance of the previous class.
    return BandService(make_database(postgres_config, local_path, 2), setup_key)


def get_service():
    config = secret_value('database')
    url = secret_value('database_url', os.getenv('DATABASE_URL', ''))
    local = bool(secret_value('local_mode', False)) or os.getenv('BACKSTAGE_LOCAL_MODE') == '1'
    setup_key = secret_value('setup_key', os.getenv('BACKSTAGE_SETUP_KEY', ''))
    if config:
        config = {key: config[key] for key in ('host', 'port', 'dbname', 'user', 'password') if key in config}
        if not all(config.get(key) for key in ('host', 'dbname', 'user', 'password')):
            st.error('Streamlit Secrets의 [database] 항목에 host, port, dbname, user, password를 채워 주세요.')
            st.stop()
    elif url:
        config = url
    elif not local:
        intro('우리 밴드의 공간을 준비해요.', '배포 설정을 마치면 로그인 화면이 열려요.', 'FIRST SETUP')
        st.info('운영자: Streamlit의 앱 설정 → Secrets에 Supabase 연결 정보를 입력해 주세요. 멤버에게는 이 설정이 필요하지 않아요.')
        st.code('''setup_key = "CHANGE_THIS_TO_YOUR_OWN_RANDOM_KEY_AT_LEAST_24_CHARS"

[database]
host = "Supabase Connect → Session pooler의 host"
port = 5432
dbname = "postgres"
user = "postgres.프로젝트참조ID"
password = "프로젝트를 만들 때 정한 DB 비밀번호"''', language='toml')
        st.caption('프로젝트의 DEPLOY_KO.md에 처음부터 따라 할 수 있는 설명이 있어요. 설정을 저장한 뒤 앱을 재시작하세요.')
        st.link_button('Supabase 열기', 'https://supabase.com/dashboard')
        st.stop()
    if local and not config:
        st.warning('로컬 테스트 모드 · 이 컴퓨터의 data/bandroom.db에 저장해요. Streamlit Cloud 운영용으로는 Supabase를 연결해 주세요.')
    try:
        return make_service(config, None if config else str(ROOT / 'data/bandroom.db'), setup_key)
    except Exception:
        st.error('데이터베이스에 연결하지 못했어요. 운영자는 Secrets의 Session pooler 접속 정보와 Supabase 프로젝트 활성 상태를 확인해 주세요.')
        st.caption('연결 정보를 수정한 뒤 앱을 재시작하세요. 실제 비밀번호나 연결 문자열을 공개 게시물에 올리지 마세요.')
        st.stop()


def intro(title, description='', eyebrow='BAND WORKSPACE'):
    st.markdown(f'<div class="intro"><div class="overline">{html(eyebrow)}</div><h1>{html(title)}</h1><p>{html(description)}</p></div>', unsafe_allow_html=True)


def flash(message):
    st.session_state['flash'] = message
    st.rerun()


def perform(function, *args, **kwargs):
    try:
        return True, function(*args, **kwargs)
    except AppError as error:
        st.error(str(error))
    except Exception:
        st.error('저장소와 통신하지 못했어요. 잠시 후 다시 시도해 주세요.')
    return False, None


def date_text(timestamp):
    return datetime.fromtimestamp(timestamp, KST).strftime('%Y.%m.%d %H:%M')


def member_name(state, user_id):
    return next((u['name'] for u in state['users'] if u['id'] == user_id), '이전 멤버')


def active_members(state):
    return [u for u in state['users'] if u['active']]


def song_stats(state, song_id):
    ratings = [r for r in state['ratings'] if r['song_id'] == song_id]
    return (sum(r['score'] for r in ratings) / len(ratings) if ratings else None), ratings


def auth_screen(service):
    is_setup = service.setup_required()
    left, right = st.columns([1.12, 1], gap='large')
    with left:
        st.markdown('''<div class="login-hero"><div class="brand"><div class="brand-mark">b.</div>BACKSTAGE</div>
        <div class="overline">LESS PLANNING, MORE PLAYING</div><h1>우리의 다음 합주,<br><em>여기서 시작해요.</em></h1>
        <p>시간을 맞추고, 다음 곡을 고르고,<br>함께할 순간을 준비하는 밴드의 공간.</p><div class="sleeve"></div><div class="record"></div></div>''', unsafe_allow_html=True)
    with right:
        if is_setup:
            st.markdown('<div class="login-heading"><div class="overline">WELCOME, BAND LEADER</div><h2>우리 밴드 시작하기</h2><p>운영자가 최초 관리자 계정을 만드는 단계예요.</p></div>', unsafe_allow_html=True)
            with st.form('workspace_setup'):
                key = st.text_input('초기 설정 키', type='password', help='Streamlit Secrets에 넣은 setup_key예요. 밴드의 로그인 비밀번호와 달라요.')
                band = st.text_input('밴드 이름', placeholder='예: 오프비트', max_chars=40)
                a, b = st.columns(2)
                name = a.text_input('관리자 이름', max_chars=30)
                instrument = b.text_input('파트', placeholder='예: 기타', max_chars=40)
                username = st.text_input('관리자 아이디', placeholder='영문·숫자 3~32자', max_chars=32)
                password = st.text_input('관리자 비밀번호', type='password', help='10자 이상. 다른 사이트와 다른 비밀번호를 사용하세요.', max_chars=128)
                confirm = st.text_input('비밀번호 확인', type='password', max_chars=128)
                submitted = st.form_submit_button('밴드 공간 만들기', type='primary', use_container_width=True)
                if submitted:
                    if password != confirm:
                        st.error('비밀번호 확인이 일치하지 않아요.')
                    else:
                        ok, token = perform(service.create_workspace, key, band, name, username, password, instrument)
                        if ok:
                            st.session_state['auth_token'] = token
                            flash('밴드 공간을 만들었어요. 멤버 관리에서 계정을 추가해 보세요.')
        else:
            st.markdown('<div class="login-heading"><div class="overline">WELCOME BACK</div><h2>다시 만나서 반가워요.</h2><p>관리자에게 받은 계정으로 로그인해 주세요.</p></div>', unsafe_allow_html=True)
            with st.form('login'):
                username = st.text_input('아이디', placeholder='아이디를 입력해 주세요', max_chars=32)
                password = st.text_input('비밀번호', type='password', placeholder='비밀번호를 입력해 주세요', max_chars=128)
                if st.form_submit_button('로그인', type='primary', use_container_width=True):
                    ok, token = perform(service.login, username, password)
                    if ok:
                        st.session_state['auth_token'] = token
                        st.rerun()
            st.caption('계정이 없거나 비밀번호를 잊었다면 밴드 관리자에게 문의해 주세요.')
            st.caption('멤버는 Streamlit·GitHub·Supabase 계정을 만들 필요가 없어요.')
        st.markdown('<p class="subtle" style="margin-top:24px">함께 맞추는, 우리의 리듬.<br>BACKSTAGE — a little space for your band.</p>', unsafe_allow_html=True)


def password_form(service, token, forced=False):
    intro('새 비밀번호를 정해 주세요.' if forced else '비밀번호 변경',
          '임시 비밀번호는 처음 로그인할 때 변경해야 해요.' if forced else '다른 기기의 로그인도 함께 해제돼요.', 'YOUR ACCOUNT')
    with st.form('change_password'):
        current = st.text_input('현재 비밀번호', type='password', max_chars=128)
        new = st.text_input('새 비밀번호', type='password', help='10~128자로 입력해 주세요.', max_chars=128)
        confirm = st.text_input('새 비밀번호 확인', type='password', max_chars=128)
        if st.form_submit_button('비밀번호 변경', type='primary'):
            if new != confirm:
                st.error('비밀번호 확인이 일치하지 않아요.')
            else:
                ok, updated_token = perform(service.change_password, token, current, new)
                if ok:
                    st.session_state['auth_token'] = updated_token
                    st.session_state['show_password'] = False
                    flash('새 비밀번호로 변경했어요.')
    if not forced and st.button('돌아가기'):
        st.session_state['show_password'] = False
        st.rerun()


def stat(label, value, subtitle):
    st.markdown(f'<div class="stat"><div class="label">{html(label)}</div><div class="value">{html(value)}</div><div class="sub">{html(subtitle)}</div></div>', unsafe_allow_html=True)


def result_heatmap(state, poll):
    members = active_members(state)
    progress = poll_response_progress(poll, members, state['availability'])
    st.caption(f"{poll['start_date']} ~ {poll['end_date']} · 30분 단위 · 한국 시간 · 전체 응답 {progress['complete']}/{progress['total']}명 · 일부 응답 {progress['partial']}명 · 미응답 {progress['pending']}명")
    slot_rows = (poll['end_minute'] - poll['start_minute']) // 30
    components.html(heatmap_html(poll, members, state['availability']), height=min(760, max(470, slot_rows * 30 + 155)), scrolling=True)


def dashboard(state):
    intro('함께 맞추는, 우리의 리듬.', '오늘도 좋은 합주를 준비해 볼까요?', 'YOUR BAND, IN SYNC')
    st.markdown('<div class="hero"><div class="overline">OUR NEXT SESSION</div><h2>더 적게 고민하고,<br>더 많이 연주해요.</h2><p>멤버들의 시간을 모으고, 함께 연주할 곡을 골라요.<br>다음 합주의 시작은 여기서.</p><div class="sleeve"></div><div class="record"></div></div>', unsafe_allow_html=True)
    members = active_members(state)
    mine = {r['song_id'] for r in state['ratings'] if r['user_id'] == state['user']['id']}
    cols = st.columns(4)
    with cols[0]: stat('함께하는 멤버', f'{len(members)}명', '각자의 소리가 모이는 곳')
    with cols[1]: stat('합주 일정 조율', f"{len(state['polls'])}개", '30분 단위로 시간을 맞춰요')
    with cols[2]: stat('추천한 곡', f"{len(state['songs'])}곡", '우리의 다음 셋리스트')
    with cols[3]: stat('내가 평가할 곡', f"{len(state['songs']) - len(mine)}곡", '점수와 생각을 남겨 주세요')
    left, right = st.columns([1.8, 1], gap='large')
    with left:
        with st.container(border=True):
            st.subheader('이번엔 언제 만날까요?')
            upcoming = [p for p in state['polls'] if p['end_date'] >= datetime.now(KST).date().isoformat()]
            poll = next(iter(upcoming), None)
            if poll:
                render_poll_summary(poll, 'dashboard')
                result_heatmap(state, poll)
            else:
                st.info('진행 중인 일정 조율이 없어요. 관리자가 합주 일정에서 새 조율을 만들 수 있어요.')
    with right:
        with st.container(border=True):
            st.subheader('밴드의 공지')
            if not state['notices']:
                st.caption('아직 공지가 없어요.')
            for notice in state['notices'][:3]:
                if notice['pinned']:
                    st.markdown('<span class="pill">고정 공지</span>', unsafe_allow_html=True)
                st.markdown(f'<div class="note-title">{html(notice["title"])}</div>', unsafe_allow_html=True)
                if len(notice['body']) > 400:
                    with st.expander('공지 본문 보기'):
                        render_notice_body(notice['body'], f'dashboard_{notice["id"]}')
                else:
                    render_notice_body(notice['body'], f'dashboard_{notice["id"]}')
                st.caption(f"{member_name(state, notice['created_by'])} · {date_text(notice['created_at'])}")
                st.divider()
    st.subheader('함께 연주하고 싶은 곡')
    if not state['songs']:
        st.info('선곡 보드에서 첫 곡을 추천해 보세요. 추천 이유도 함께 남길 수 있어요.')
    ranked = sorted(state['songs'], key=lambda song: (song_stats(state, song['id'])[0] or 0, len(song_stats(state, song['id'])[1])), reverse=True)
    columns = st.columns(3)
    for index, song in enumerate(ranked[:3]):
        average, ratings = song_stats(state, song['id'])
        with columns[index], st.container(border=True):
            st.markdown(f'<div class="dashboard-song-title" title="{html(song["title"])}">{html(song["title"])}</div>', unsafe_allow_html=True)
            average_label = f'{average:.1f}' if average is not None else '—'
            st.markdown(f'<div class="score">★ {average_label}<small>{len(ratings)}/{len(members)}명 평가</small></div>', unsafe_allow_html=True)
            st.caption('곡의 자세한 의견과 평가는 선곡 보드에서 확인하세요.')


def schedules(service, token, state):
    intro('우리의 시간을 맞춰요.', '가능한 시간에 체크하고, 모두의 일정을 한눈에 확인해요.', 'FIND OUR TIME')
    admin = state['user']['role'] == 'admin'
    if admin:
        with st.expander('＋ 새 합주 일정 조율 만들기', expanded=not state['polls']):
            with st.form('new_poll'):
                title = st.text_input('일정 제목', placeholder='예: 1월 첫째 주 합주', max_chars=80)
                description = st.text_area('일정 설명 (선택)', placeholder='합주 장소, 준비할 곡, 전달할 내용을 적어 주세요.', max_chars=5000)
                st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · Enter 두 번으로 문단 나누기')
                a, b = st.columns(2)
                today = datetime.now(KST).date()
                first = a.date_input('시작 날짜', value=today)
                last = b.date_input('종료 날짜', value=today + timedelta(days=6))
                c, d = st.columns(2)
                begin = c.selectbox('시작 시간', list(range(0, 1440, 30)), index=36, format_func=time_label)
                end = d.selectbox('종료 시간', list(range(30, 1441, 30)), index=45, format_func=time_label)
                st.caption('최대 14일, 00:00~24:00 중 30분 간격으로 조율할 수 있어요.')
                if st.form_submit_button('일정 조율 만들기', type='primary'):
                    ok, _ = perform(service.create_poll, token, title, first.isoformat(), last.isoformat(), begin, end, description)
                    if ok: flash('새 일정 조율을 만들었어요.')
    if not state['polls']:
        st.info('아직 일정 조율이 없어요. 관리자가 첫 일정을 만들면 여기에 나타나요.')
        return
    polls = {p['id']: p for p in state['polls']}
    poll_id = st.selectbox('일정 선택', list(polls), format_func=lambda key: polls[key]['title'])
    poll = polls[poll_id]
    poll_version = poll['revision']
    scope_key = f'{poll_id}_{poll_version}'
    if admin:
        with st.expander('일정 정보 수정 · 설명 / 날짜 / 시간 범위'):
            with st.form(f'edit_poll_{scope_key}'):
                edited_title = st.text_input('일정 제목', value=poll['title'], max_chars=80)
                edited_description = st.text_area('일정 설명 (선택)', value=poll['description'], max_chars=5000)
                st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · Enter 두 번으로 문단 나누기')
                a, b = st.columns(2)
                edited_first = a.date_input('시작 날짜', value=date.fromisoformat(poll['start_date']))
                edited_last = b.date_input('종료 날짜', value=date.fromisoformat(poll['end_date']))
                c, d = st.columns(2)
                edited_begin = c.selectbox('시작 시간', list(range(0, 1440, 30)), index=poll['start_minute'] // 30, format_func=time_label)
                edited_end = d.selectbox('종료 시간', list(range(30, 1441, 30)), index=poll['end_minute'] // 30 - 1, format_func=time_label)
                st.caption('표시할 날짜·시간 범위만 바꿔요. 범위 밖으로 숨겨지는 응답도 보관되며, 다시 넓히면 복원돼요. 새로 추가된 칸은 응답 전까지 미응답으로 표시돼요.')
                if st.form_submit_button('일정 정보 저장', type='primary'):
                    ok, _ = perform(service.update_poll, token, poll_id, edited_title,
                                    edited_first.isoformat(), edited_last.isoformat(), edited_begin, edited_end,
                                    edited_description, expected_revision=poll_version)
                    if ok: flash('일정 정보를 수정했어요. 기존 멤버의 시간표는 보관돼요.')
    view, edit = st.tabs(['모두의 일정', '내 시간 입력'])
    with view:
        with st.container(border=True):
            render_poll_summary(poll, 'full')
            result_heatmap(state, poll)
        with st.expander('시간별 가능·불가능·미응답 목록을 표로 보기'):
            members = active_members(state)
            lookup = {(r['slot_date'], r['minute'], r['user_id']): r['available'] for r in state['availability'] if r['poll_id'] == poll_id}
            records = []
            for day, minute in poll_slots(poll):
                yes, no, pending = [], [], []
                for u in members:
                    value = lookup.get((day, minute, u['id']))
                    (pending if value is None else yes if value else no).append(u['name'])
                records.append({'날짜': day, '시간': time_label(minute) + '~' + time_label(minute + 30), '가능 인원': len(yes), '가능': ', '.join(yes) or '—', '불가능': ', '.join(no) or '—', '미응답': ', '.join(pending) or '—'})
            df = pd.DataFrame(records)
            st.dataframe(df, hide_index=True, use_container_width=True)
            st.download_button('시간표 CSV 내려받기', df.to_csv(index=False).encode('utf-8-sig'), file_name='band_availability.csv', mime='text/csv')
    with edit:
        with st.container(border=True):
            render_poll_summary(poll, 'input')
        st.caption('저장하면 현재 표에서 체크한 칸은 가능, 체크하지 않은 칸은 불가능으로 반영돼요. 현재 범위 밖에 보관된 응답은 바뀌지 않아요. 새로 추가된 시간은 다시 저장하기 전까지 미응답이에요.')
        days = date_range(poll['start_date'], poll['end_date'])
        minutes = list(range(poll['start_minute'], poll['end_minute'], 30))
        weekdays = ['월', '화', '수', '목', '금', '토', '일']
        labels = {day: f"{date.fromisoformat(day).strftime('%m/%d')} ({weekdays[date.fromisoformat(day).weekday()]})" for day in days}
        current = {(r['slot_date'], r['minute']) for r in state['availability'] if r['poll_id'] == poll_id and r['user_id'] == state['user']['id'] and r['available']}
        seed_key, revision_key = f'seed_{scope_key}', f'revision_{scope_key}'
        a, b, _ = st.columns([1, 1, 3])
        if a.button('모두 가능', key=f'all_{scope_key}'):
            st.session_state[seed_key] = set(poll_slots(poll))
            st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
        if b.button('모두 해제', key=f'none_{scope_key}'):
            st.session_state[seed_key] = set()
            st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
        base = st.session_state.get(seed_key, current)
        frame = pd.DataFrame({'시간': [time_label(m) + '~' + time_label(m + 30) for m in minutes], **{labels[day]: [(day, m) in base for m in minutes] for day in days}})
        with st.form(f'availability_{scope_key}'):
            edited = st.data_editor(frame, hide_index=True, num_rows='fixed', disabled=['시간'], use_container_width=True,
                height=min(680, 40 + len(minutes) * 35), key=f"editor_{scope_key}_{st.session_state.get(revision_key, 0)}",
                column_config={labels[day]: st.column_config.CheckboxColumn(labels[day], help=f'{day}에 가능한 시간을 체크하세요.', width='small') for day in days})
            if st.form_submit_button('내 시간 저장', type='primary'):
                selected = {(day, minute) for i, minute in enumerate(minutes) for day in days if bool(edited.iloc[i][labels[day]])}
                ok, _ = perform(service.save_availability, token, poll_id, selected, expected_revision=poll_version)
                if ok:
                    st.session_state.pop(seed_key, None)
                    st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1
                    flash('내 시간을 저장했어요. 모두의 일정에서 결과를 확인해 보세요.')
    if admin:
        with st.expander('이 일정 조율 삭제'):
            confirm = st.checkbox('멤버들이 입력한 시간표도 함께 삭제됨을 확인했어요.', key=f'delete_poll_check_{poll_id}')
            if st.button('일정 조율 삭제', disabled=not confirm, key=f'delete_poll_{poll_id}'):
                ok, _ = perform(service.delete_poll, token, poll_id)
                if ok: flash('일정 조율을 삭제했어요.')


def songs_page(service, token, state):
    intro('다음엔 어떤 곡을 연주할까요?', '곡을 추천하고, 하고 싶은 마음과 망설이는 이유를 나눠요.', 'BUILD OUR SETLIST')
    with st.expander('＋ 곡 추천하기', expanded=not state['songs']):
        with st.form('new_song', clear_on_submit=False):
            a, b = st.columns(2)
            title = a.text_input('곡 제목', max_chars=150)
            artist = b.text_input('아티스트', max_chars=100)
            reason = st.text_area('추천 이유', placeholder='왜 우리 밴드와 함께 연주하고 싶은가요?', max_chars=2000)
            st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · `- 목록` · Enter 두 번으로 문단 나누기')
            link = st.text_input('참고 링크 (선택)', placeholder='https://...', max_chars=1000)
            if st.form_submit_button('곡 등록', type='primary'):
                ok, _ = perform(service.create_song, token, title, artist, reason, link)
                if ok: flash('추천곡을 등록했어요. 멤버들의 생각을 기다려 봐요.')
    if not state['songs']:
        st.info('아직 추천곡이 없어요. 첫 곡을 등록해 보세요.')
        return
    a, b, c = st.columns([2, 1, 1])
    query = a.text_input('곡·아티스트 검색', placeholder='찾고 싶은 곡을 입력해 주세요', label_visibility='collapsed')
    ordering = b.selectbox('정렬', ['평균 점수순', '최근 등록순', '평가 많은 순'], label_visibility='collapsed')
    only_unrated = c.checkbox('내 미평가 곡만')
    own_ratings = {r['song_id'] for r in state['ratings'] if r['user_id'] == state['user']['id']}
    songs = [s for s in state['songs'] if query.lower().strip() in (s['title'] + ' ' + s['artist']).lower()
             and (not only_unrated or s['id'] not in own_ratings)]
    if ordering == '평균 점수순':
        songs.sort(key=lambda s: (song_stats(state, s['id'])[0] or 0, len(song_stats(state, s['id'])[1])), reverse=True)
    elif ordering == '평가 많은 순':
        songs.sort(key=lambda s: len(song_stats(state, s['id'])[1]), reverse=True)
    if not songs:
        st.info('조건에 맞는 곡이 없어요.')
    members = active_members(state)
    for song in songs:
        average, ratings = song_stats(state, song['id'])
        mine = next((r for r in ratings if r['user_id'] == state['user']['id']), None)
        with st.container(border=True):
            head, score = st.columns([4, 1])
            with head:
                st.markdown(song_header_html(song, member_name(state, song['created_by'])), unsafe_allow_html=True)
            with score:
                value = f'{average:.1f}' if average is not None else '—'
                st.markdown(f'<div class="score">★ {value}</div><div class="subtle">{len(ratings)}/{len(members)}명 평가</div>', unsafe_allow_html=True)
            render_song_description(song['reason'], song['id'])
            if song['link']:
                preview = youtube_preview(song['link'])
                if preview:
                    st.markdown(
                        f'<a href="{html(preview["url"])}" target="_blank" rel="noopener noreferrer" '
                        f'aria-label="{html(song["title"])} 유튜브에서 열기" '
                        'style="display:block;max-width:400px;margin:8px 0 10px;text-decoration:none">'
                        f'<img src="{html(preview["thumbnail"])}" '
                        f'alt="{html(song["title"])} — {html(song["artist"])} 유튜브 썸네일" '
                        'loading="lazy" referrerpolicy="no-referrer" '
                        'style="display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px">'
                        '</a>', unsafe_allow_html=True)
                    st.link_button('YouTube에서 열기', preview['url'])
                else:
                    st.link_button('참고 링크 열기', song['link'])
            with st.expander('내 평가 수정하기' if mine else '내 점수와 이유 남기기'):
                st.caption('1점: 하고 싶지 않아요 · 3점: 보통이에요 · 5점: 꼭 하고 싶어요. 평가 이유도 함께 입력해 주세요.')
                with st.form(f'rating_{song["id"]}'):
                    score_value = st.radio('내 점수', [1, 2, 3, 4, 5], index=(mine['score'] - 1) if mine else 2, horizontal=True, format_func=lambda n: f'{n}점')
                    explanation = st.text_area('하고 싶은 또는 하기 싫은 이유', value=mine['reason'] if mine else '', max_chars=2000)
                    if st.form_submit_button('평가 저장', type='primary'):
                        ok, _ = perform(service.save_rating, token, song['id'], score_value, explanation)
                        if ok: flash('내 평가를 저장했어요.')
            with st.expander(f'멤버들의 생각 · {len(ratings)}/{len(members)}명'):
                by_user = {r['user_id']: r for r in ratings}
                thoughts = ''.join(member_thought_html(member, by_user.get(member['id'])) for member in members)
                st.markdown(f'<div class="member-thought-list">{thoughts}</div>', unsafe_allow_html=True)
            if state['user']['role'] == 'admin' or state['user']['id'] == song['created_by']:
                with st.expander('곡 정보 수정'):
                    with st.form(f'edit_song_{song["id"]}'):
                        a, b = st.columns(2)
                        edited_title = a.text_input('곡 제목', value=song['title'], max_chars=150)
                        edited_artist = b.text_input('아티스트', value=song['artist'], max_chars=100)
                        edited_reason = st.text_area('추천 이유', value=song['reason'], max_chars=2000)
                        st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · `- 목록` · Enter 두 번으로 문단 나누기')
                        edited_link = st.text_input('참고 링크 (선택)', value=song['link'], placeholder='https://...', max_chars=1000)
                        st.caption('곡 정보를 수정해도 기존 멤버들의 점수와 의견은 유지돼요.')
                        if st.form_submit_button('곡 정보 저장', type='primary'):
                            update_song = getattr(service, 'update_song', None)
                            if not callable(update_song):
                                st.error('곡 수정 기능의 서버 업데이트가 반영되지 않았어요. 운영자가 bandroom/service.py를 교체하고 Streamlit 앱을 Reboot해 주세요.')
                            else:
                                ok, _ = perform(update_song, token, song['id'], edited_title, edited_artist, edited_reason, edited_link)
                                if ok: flash('곡 정보를 수정했어요.')
                with st.expander('이 곡 삭제'):
                    confirmed = st.checkbox('이 곡과 모든 평가가 삭제됨을 확인했어요.', key=f'delete_song_check_{song["id"]}')
                    if st.button('곡 삭제', key=f'delete_song_{song["id"]}', disabled=not confirmed):
                        ok, _ = perform(service.delete_song, token, song['id'])
                        if ok: flash('곡을 삭제했어요.')


def notices_page(service, token, state):
    intro('함께 알아둘 이야기.', '합주 준비와 밴드의 소식을 한곳에 모아요.', 'BAND NOTICEBOARD')
    admin = state['user']['role'] == 'admin'
    if admin:
        with st.expander('＋ 새 공지 쓰기', expanded=not state['notices']):
            with st.form('new_notice'):
                title = st.text_input('공지 제목', max_chars=150)
                body = st.text_area('공지 내용', height=180, max_chars=10000)
                st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · `- 목록` · Enter 두 번으로 문단 사이에 빈 줄')
                pinned = st.checkbox('상단에 고정')
                if st.form_submit_button('공지 등록', type='primary'):
                    ok, _ = perform(service.save_notice, token, title, body, pinned)
                    if ok: flash('공지를 등록했어요.')
    if not state['notices']:
        st.info('아직 등록된 공지가 없어요.')
        return
    query = st.text_input('공지 검색', placeholder='제목 또는 내용으로 검색')
    notices = [n for n in state['notices'] if query.strip().lower() in (n['title'] + ' ' + n['body']).lower()]
    if not notices:
        st.info('검색 결과가 없어요.')
    for notice in notices:
        with st.container(border=True):
            if notice['pinned']:
                st.markdown('<span class="pill">고정 공지</span>', unsafe_allow_html=True)
            st.markdown(f'<div class="note-title">{html(notice["title"])}</div>', unsafe_allow_html=True)
            st.caption(f"{member_name(state, notice['created_by'])} · {date_text(notice['created_at'])}" + (' · 수정됨' if notice['updated_at'] != notice['created_at'] else ''))
            render_notice_body(notice['body'], f'full_{notice["id"]}')
            if admin:
                with st.expander('공지 수정'):
                    with st.form(f'edit_notice_{notice["id"]}'):
                        updated_title = st.text_input('제목', value=notice['title'], max_chars=150)
                        updated_body = st.text_area('내용', value=notice['body'], height=160, max_chars=10000)
                        st.caption('Markdown 사용 가능: `**굵게**` · `*기울임*` · Enter 두 번으로 빈 줄')
                        updated_pin = st.checkbox('상단 고정', value=bool(notice['pinned']))
                        if st.form_submit_button('수정 저장', type='primary'):
                            ok, _ = perform(service.save_notice, token, updated_title, updated_body, updated_pin, notice['id'])
                            if ok: flash('공지를 수정했어요.')
                with st.expander('공지 삭제'):
                    confirmed = st.checkbox('이 공지를 삭제할게요.', key=f'delete_notice_check_{notice["id"]}')
                    if st.button('공지 삭제', key=f'delete_notice_{notice["id"]}', disabled=not confirmed):
                        ok, _ = perform(service.delete_notice, token, notice['id'])
                        if ok: flash('공지를 삭제했어요.')


def members_page(service, token, state):
    if state['user']['role'] != 'admin':
        st.error('관리자만 사용할 수 있어요.')
        return
    intro('함께하는 멤버들.', '계정을 발급하고, 각자의 파트와 권한을 관리해요.', 'OUR BAND MEMBERS')
    if 'new_credentials' in st.session_state:
        credentials = st.session_state['new_credentials']
        st.success(f"{credentials['name']} 님의 계정을 만들었어요. 아래 정보를 본인에게 전달하세요.")
        st.code(f"아이디: {credentials['username']}\n임시 비밀번호: {credentials['password']}\n첫 로그인 후 비밀번호를 변경해 주세요.", language=None)
        if st.button('전달했어요 · 화면에서 숨기기'):
            del st.session_state['new_credentials']
            st.rerun()
    with st.expander('＋ 새 멤버 계정 발급', expanded=not st.session_state.get('new_credentials')):
        revision = st.session_state.get('member_create_revision', 0)
        password_key = f'new_member_password_{revision}'
        if password_key not in st.session_state:
            st.session_state[password_key] = secrets.token_urlsafe(12)
        with st.form(f'new_member_{revision}'):
            a, b = st.columns(2)
            name = a.text_input('멤버 이름', max_chars=30)
            instrument = b.text_input('파트', placeholder='예: 보컬, 기타, 베이스, 드럼', max_chars=40)
            username = st.text_input('로그인 아이디', max_chars=32, help='영문·숫자·밑줄·점·하이픈 3~32자')
            password = st.text_input('임시 비밀번호', type='password', key=password_key, max_chars=128, help='무작위 비밀번호가 미리 채워져 있어요. 10자 이상으로 직접 바꿔도 돼요.')
            role = st.selectbox('권한', ['member', 'admin'], format_func=lambda r: '관리자' if r == 'admin' else '일반 멤버')
            st.caption('관리자도 일반 멤버와 똑같이 시간 입력과 곡 평가에 참여해요. 신규 계정은 처음 로그인할 때 비밀번호를 변경해야 해요.')
            if st.form_submit_button('멤버 계정 만들기', type='primary'):
                ok, _ = perform(service.create_member, token, name, username, password, instrument, role)
                if ok:
                    st.session_state['new_credentials'] = {'name': name, 'username': username.strip().lower(), 'password': password}
                    st.session_state['member_create_revision'] = revision + 1
                    st.rerun()
    records = [{'이름': u['name'], '아이디': u['username'], '파트': u['instrument'] or '—', '권한': '관리자' if u['role'] == 'admin' else '멤버', '상태': '활성' if u['active'] else '비활성', '비밀번호': '첫 변경 필요' if u['must_change'] else '설정됨'} for u in state['users']]
    st.dataframe(pd.DataFrame(records), hide_index=True, use_container_width=True)
    users = {u['id']: u for u in state['users']}
    selected_id = st.selectbox('수정할 멤버', list(users), format_func=lambda k: f"{users[k]['name']} ({users[k]['username']})")
    selected = users[selected_id]
    with st.form(f'member_edit_{selected_id}'):
        a, b = st.columns(2)
        updated_name = a.text_input('이름', value=selected['name'], max_chars=30)
        updated_instrument = b.text_input('파트', value=selected['instrument'], max_chars=40)
        updated_role = st.selectbox('권한', ['member', 'admin'], index=1 if selected['role'] == 'admin' else 0,
                                    format_func=lambda r: '관리자' if r == 'admin' else '일반 멤버', disabled=selected_id == state['user']['id'])
        active = st.checkbox('활성 계정', value=bool(selected['active']), disabled=selected_id == state['user']['id'])
        st.caption('비활성화한 멤버는 로그인할 수 없고, 가능 인원·평균 점수 집계에서도 제외돼요. 기존 기록은 보관돼요.')
        if st.form_submit_button('멤버 정보 저장', type='primary'):
            ok, _ = perform(service.update_member, token, selected_id, updated_name, updated_instrument, updated_role, active)
            if ok: flash('멤버 정보를 저장했어요.')
    if selected_id != state['user']['id']:
        with st.expander('선택한 멤버의 비밀번호 재발급'):
            with st.form(f'member_reset_{selected_id}', clear_on_submit=True):
                temporary = st.text_input('새 임시 비밀번호', type='password', max_chars=128)
                st.caption('기존 로그인은 즉시 해제되고, 다음 로그인 때 비밀번호 변경이 필요해요.')
                if st.form_submit_button('임시 비밀번호 발급'):
                    ok, _ = perform(service.reset_password, token, selected_id, temporary)
                    if ok: flash('임시 비밀번호를 발급했어요. 입력한 비밀번호를 멤버에게 전달하세요.')
    with st.expander('밴드 이름 변경'):
        with st.form('rename_workspace'):
            name = st.text_input('밴드 이름', value=state['workspace']['name'], max_chars=40)
            if st.form_submit_button('이름 저장'):
                ok, _ = perform(service.rename_workspace, token, name)
                if ok: flash('밴드 이름을 변경했어요.')
    with st.expander('운영 데이터 내보내기'):
        st.caption('계정 목록·시간표·평가·공지를 JSON으로 보관해요. 비밀번호와 로그인 세션은 포함하지 않아요. 이 파일을 앱으로 자동 복원하는 기능은 없어요.')
        if st.checkbox('내보내기 파일 준비'):
            ok, data = perform(service.export_data, token)
            if ok:
                st.download_button('운영 데이터 내려받기', json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'), file_name=f"backstage_data_{datetime.now(KST).strftime('%Y%m%d')}.json", mime='application/json')


def main():
    service = get_service()
    token = st.session_state.get('auth_token')
    if not token:
        auth_screen(service)
        return
    try:
        user = service.current_user(token)
    except AppError:
        st.session_state.clear()
        st.warning('로그인이 만료되었어요. 다시 로그인해 주세요.')
        auth_screen(service)
        return
    except Exception:
        st.error('저장소에 연결하지 못했어요. 잠시 후 새로고침해 주세요.')
        return
    if user['must_change']:
        password_form(service, token, forced=True)
        if st.button('로그아웃'):
            service.logout(token)
            st.session_state.clear()
            st.rerun()
        return
    if st.session_state.get('show_password'):
        password_form(service, token)
        return
    try:
        state = service.snapshot(token)
    except AppError as error:
        st.error(str(error))
        return
    except Exception:
        st.error('밴드 정보를 불러오지 못했어요. 잠시 후 새로고침해 주세요.')
        return
    with st.sidebar:
        st.markdown('<div class="brand"><div class="brand-mark">b.</div>BACKSTAGE</div>', unsafe_allow_html=True)
        st.markdown(f'### {html(state["workspace"]["name"])}')
        st.caption(f"BAND WORKSPACE · {len(active_members(state))} MEMBERS")
        st.divider()
        options = ['대시보드', '합주 일정', '선곡 보드', '공지']
        if user['role'] == 'admin': options.append('멤버 관리')
        page = st.radio('메뉴', options, label_visibility='collapsed', key='navigation')
        st.divider()
        st.markdown(f'**{html(user["name"])}**')
        st.caption(f"{user['instrument'] or '파트 미설정'} · {'관리자' if user['role'] == 'admin' else '멤버'}")
        if st.button('새로고침', use_container_width=True): st.rerun()
        if st.button('비밀번호 변경', use_container_width=True):
            st.session_state['show_password'] = True
            st.rerun()
        if st.button('로그아웃', use_container_width=True):
            service.logout(token)
            st.session_state.clear()
            st.rerun()
        st.caption('바뀐 일정과 평가는 새로고침하면 반영돼요. 브라우저를 새로 열면 다시 로그인할 수 있어요.')
        st.markdown('<div class="subtle" style="color:#8ca67e;margin-top:40px">LESS PLANNING.<br>MORE PLAYING.</div>', unsafe_allow_html=True)
    if 'flash' in st.session_state:
        st.success(st.session_state.pop('flash'))
    handlers = {'대시보드': lambda: dashboard(state), '합주 일정': lambda: schedules(service, token, state),
                '선곡 보드': lambda: songs_page(service, token, state), '공지': lambda: notices_page(service, token, state),
                '멤버 관리': lambda: members_page(service, token, state)}
    handlers[page]()
    st.markdown('<div class="footer"><span>BACKSTAGE © 2026 · YOUR BAND WORKSPACE</span><span>함께 맞추는, 우리의 리듬.</span></div>', unsafe_allow_html=True)


if __name__ == '__main__':
    main()
