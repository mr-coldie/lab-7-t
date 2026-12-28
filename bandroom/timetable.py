"""An accessible, read-only 30-minute heatmap with per-slot member lists."""
from html import escape
import json

from .service import date_range, poll_slots


def time_label(minute: int) -> str:
    return f'{minute // 60:02d}:{minute % 60:02d}'


def poll_response_progress(poll: dict, members: list[dict], availability: list[dict]) -> dict:
    """Count completion only within the currently visible dates and times."""
    visible = set(poll_slots(poll))
    answered = {member['id']: set() for member in members if member['active']}
    for row in availability:
        slot = (row['slot_date'], row['minute'])
        if row['poll_id'] == poll['id'] and row['user_id'] in answered and slot in visible:
            answered[row['user_id']].add(slot)
    return {
        'complete': sum(slots == visible for slots in answered.values()),
        'partial': sum(bool(slots) and slots != visible for slots in answered.values()),
        'pending': sum(not slots for slots in answered.values()),
        'total': len(answered),
    }


def heatmap_html(poll: dict, members: list[dict], availability: list[dict]) -> str:
    rows = [r for r in availability if r['poll_id'] == poll['id']]
    lookup = {(r['slot_date'], r['minute'], r['user_id']): r['available'] for r in rows}
    days = date_range(poll['start_date'], poll['end_date'])
    payload, cells = [], ['<div class="corner">KST</div>']
    from datetime import date
    weekdays = ['월', '화', '수', '목', '금', '토', '일']
    for day in days:
        parsed = date.fromisoformat(day)
        cells.append(f'<div class="day">{weekdays[parsed.weekday()]}<strong>{parsed.month}/{parsed.day}</strong></div>')
    for minute in range(poll['start_minute'], poll['end_minute'], 30):
        cells.append(f'<div class="time">{time_label(minute)}</div>')
        for day in days:
            groups = {'yes': [], 'no': [], 'pending': []}
            for member in members:
                value = lookup.get((day, minute, member['id']))
                group = 'pending' if value is None else ('yes' if value else 'no')
                groups[group].append({'name': member['name'], 'instrument': member['instrument']})
            entry = {'day': day, 'time': f'{time_label(minute)}–{time_label(minute + 30)}', **groups}
            index = len(payload)
            payload.append(entry)
            count = len(groups['yes'])
            level = max(1, round(count / len(members) * 5)) if count and members else 0
            tooltip = f"{day} {entry['time']} / 가능: " + (', '.join(x['name'] for x in groups['yes']) or '없음')
            tooltip += ' / 불가능: ' + (', '.join(x['name'] for x in groups['no']) or '없음')
            tooltip += ' / 미응답: ' + (', '.join(x['name'] for x in groups['pending']) or '없음')
            cells.append(f'<button class="cell h{level}" data-index="{index}" title="{escape(tooltip, quote=True)}" aria-label="{escape(tooltip, quote=True)}">{count or ""}</button>')
    encoded = json.dumps(payload, ensure_ascii=True).replace('<', r'\u003c')
    return '''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;color:#2d4434;font:14px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#fff}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 215px;gap:22px}.scroll{overflow:auto;max-height:570px;scrollbar-width:thin;padding:2px}
.grid{display:grid;grid-template-columns:49px repeat(COLUMNS,minmax(45px,1fr));gap:4px;min-width:MINWIDTHpx}.corner{font-size:10px;color:#8f9b84;align-self:center}
.day{text-align:center;font-size:12px;color:#8a977f;padding:2px 0 10px;position:sticky;top:0;background:#fff;z-index:2}.day strong{display:block;margin-top:4px;color:#4e6542;font-size:14px;font-weight:600}
.time{font-size:11px;color:#8f9c83;min-height:26px;display:flex;align-items:center}.cell{min-height:26px;border:0;border-radius:4px;font-size:10px;cursor:pointer;color:#42612d;transition:box-shadow .1s}
.cell:hover,.cell.active,.cell:focus-visible{box-shadow:inset 0 0 0 2px #3b6333;outline:0}.h0{background:#f0f3eb}.h1{background:#e5efd6}.h2{background:#d2e4b5}.h3{background:#b9d38d}.h4{background:#94b76b}.h5{background:#628e47;color:white}
.side{border-left:1px solid #e8eddf;padding:4px 0 0 21px}.eyebrow{font-size:10px;color:#9ba68e;letter-spacing:1px;margin:0 0 9px}.side h3{margin:0;font-size:17px;font-weight:650;line-height:1.5}.subtitle{font-size:12px;color:#91a080;margin:6px 0 19px}
.group{margin-bottom:19px}.group-title{font-size:12px;color:#6d8358;display:flex;justify-content:space-between;margin-bottom:8px;padding-bottom:7px;border-bottom:1px solid #edf1e6}.person{font-size:13px;display:flex;gap:8px;align-items:center;padding:5px 0}.person:before{content:'';width:6px;height:6px;border-radius:50%;background:#a6bd88}.person small{margin-left:auto;font-size:11px;color:#9aa68c}.none{color:#acb59e;font-size:12px;padding:3px 0}.legend{font-size:11px;color:#8b9b7a;display:flex;gap:4px;align-items:center;margin:14px 0 5px}.legend i{width:12px;height:12px;border-radius:2px;display:block}.legend span{margin:0 5px}.hint{color:#9ba68f;font-size:11px;line-height:1.8;margin-top:12px}
@media(max-width:620px){.layout{grid-template-columns:1fr;gap:20px}.side{border-left:0;border-top:1px solid #e8eddf;padding:18px 0 0}.side-content{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.scroll{max-height:430px}.person{font-size:12px}.person small{display:none}.group-title{font-size:11px}.none{font-size:11px}}
</style></head><body><div class="layout"><div><div class="scroll"><div class="grid">GRID</div></div><div class="legend"><span>가능 인원 적음</span><i class="h0"></i><i class="h1"></i><i class="h2"></i><i class="h3"></i><i class="h4"></i><i class="h5"></i><span>많음</span></div><p class="hint">시간 칸에 마우스를 올리거나 터치하면 멤버별 가능 여부를 볼 수 있어요. 미응답은 불가능과 구분돼요.</p></div>
<aside class="side" aria-live="polite"><p class="eyebrow">SELECTED TIME</p><h3 id="day"></h3><p class="subtitle" id="time"></p><div class="side-content" id="people"></div></aside></div>
<script>const slots=PAYLOAD;
function show(index){const slot=slots[index];if(!slot)return;document.getElementById('day').textContent=slot.day;document.getElementById('time').textContent=slot.time;
const target=document.getElementById('people');target.replaceChildren();for(const [key,label] of [['yes','가능'],['no','불가능'],['pending','미응답']]){const group=document.createElement('div');group.className='group';const title=document.createElement('div');title.className='group-title';title.textContent=label+' · '+slot[key].length+'명';group.append(title);if(!slot[key].length){const none=document.createElement('div');none.className='none';none.textContent='해당 멤버 없음';group.append(none)}for(const person of slot[key]){const row=document.createElement('div');row.className='person';const name=document.createElement('span');name.textContent=person.name;const instrument=document.createElement('small');instrument.textContent=person.instrument;row.append(name,instrument);group.append(row)}target.append(group)}document.querySelector('.cell.active')?.classList.remove('active');document.querySelector('[data-index="'+index+'"]').classList.add('active')}
document.querySelectorAll('.cell').forEach(cell=>{for(const event of ['pointerenter','click','focus'])cell.addEventListener(event,()=>show(Number(cell.dataset.index)))});show(0);</script></body></html>'''.replace('COLUMNS', str(len(days))).replace('MINWIDTH', str(49 + len(days) * 49)).replace('GRID', ''.join(cells)).replace('PAYLOAD', encoded)
