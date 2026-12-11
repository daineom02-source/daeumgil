"""기업마당(중소벤처기업부) 지원사업 공고를 가져와 폐업 · 재기 관련 공고만 docs/data/notices.json 으로 저장해요.

GitHub Actions(.github/workflows/notices.yml)가 하루 한 번 실행해요.
인증키는 저장소 Settings → Secrets and variables → Actions 의 BIZINFO_KEY 에만 넣어요(파일에 쓰지 않아요).
가져오기에 실패하면 예전 파일을 그대로 두어서 앱은 계속 동작해요.
"""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
OUT = os.path.join(os.path.dirname(__file__), '..', 'docs', 'data', 'notices.json')
API = 'https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do'

# 제목에 이 단어가 있으면 폐업 · 재기 관련 공고로 봐요
KEEP = ['폐업', '재기', '희망리턴', '사업정리', '재창업', '점포철거', '철거', '원상복구', '새출발', '전직장려', '재도전', '채무조정']
# 특정 사건 피해자만 받는 좁은 공고는 빼요 (예: '○○ 피해 소상공인')
NARROW = re.compile(r'피해')
# 다른 시·도 공고는 빼요 (경기도와 전국 공고만)
OTHER = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '강원', '충북', '충남', '충청', '전북', '전남', '전라', '경북', '경남', '경상', '제주']


def pick(d, *names):
    for n in names:
        v = d.get(n)
        if v not in (None, ''):
            return str(v).strip()
    return ''


def items_of(obj):
    """응답 안에서 공고 목록(딕셔너리 리스트)을 찾아요. 응답 모양이 조금 달라도 동작하게."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict):
        for k in ('jsonArray', 'items', 'item', 'data', 'list', 'channel'):
            if k in obj:
                r = items_of(obj[k])
                if r:
                    return r
        for v in obj.values():
            r = items_of(v)
            if r:
                return r
    return []


def clean(x, n):
    """HTML 태그 · 공백을 정리하고 n자로 줄여요."""
    x = re.sub(r'<br\s*/?>|</p>|</li>', '\n', x or '', flags=re.I)
    x = re.sub(r'<[^>]+>', '', x)
    x = re.sub(r'&nbsp;|&#160;', ' ', x).replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
    x = re.sub(r'[ \t]+', ' ', x)
    x = re.sub(r'\s*\n\s*', '\n', x).strip()
    return x if len(x) <= n else x[:n].rstrip() + '…'


def dates(s):
    """'20261201 ~ 20261231' · '2026-12-01 ~ 2026-12-31' 같은 접수기간에서 시작 · 끝 날짜를 꺼내요."""
    ds = re.findall(r'(20\d{2})[.\-/]?(\d{2})[.\-/]?(\d{2})', s or '')
    ds = ['%s-%s-%s' % d for d in ds]
    return (ds[0] if ds else ''), (ds[-1] if ds else '')


def main():
    key = os.environ.get('BIZINFO_KEY', '').strip()
    if not key:
        print('::warning::BIZINFO_KEY 시크릿이 없어서 공고를 가져오지 않았어요. 예전 파일을 그대로 둬요.')
        return 0
    q = urllib.parse.urlencode({'crtfcKey': key, 'dataType': 'json', 'searchCnt': '500', 'pageUnit': '500', 'pageIndex': '1'})
    try:
        req = urllib.request.Request(API + '?' + q, headers={'User-Agent': 'daeumgil-notices/1.0'})
        raw = urllib.request.urlopen(req, timeout=60).read().decode('utf-8', 'replace')
        data = json.loads(raw)
    except Exception as e:  # 키는 로그에 남기지 않아요
        print('::warning::기업마당 응답을 읽지 못했어요: %s. 예전 파일을 그대로 둬요.' % type(e).__name__)
        return 0
    rows = items_of(data)
    print('받은 공고 %d건' % len(rows))
    if rows:
        print('첫 공고의 항목 이름:', sorted(rows[0].keys()))  # 응답 모양이 바뀌면 여기서 확인
    today = datetime.now(KST).strftime('%Y-%m-%d')
    out, seen = [], set()
    for r in rows:
        t = pick(r, 'pblancNm', 'title', 'bizPbancNm')
        org = pick(r, 'jrsdInsttNm', 'excInsttNm', 'author', 'pbancNtrpNm')
        url = pick(r, 'pblancUrl', 'link', 'detailPgUrl')
        who = clean(pick(r, 'trgetNm'), 120)
        summ = clean(pick(r, 'bsnsSumryCn', 'description'), 500)
        how = clean(pick(r, 'reqstMthPapersCn'), 300)
        ask = clean(pick(r, 'refrncNm'), 150)
        apply = pick(r, 'rceptEngnHmpgUrl')
        field = pick(r, 'pldirSportRealmLclasCodeNm', 'lcategory')
        per = pick(r, 'reqstBeginEndDe', 'reqstDt', 'rceptPd')
        if not t or not any(k in t for k in KEEP):
            continue
        if NARROW.search(t) or NARROW.search(who):
            continue
        if any(o in (t + ' ' + org) for o in OTHER) and '경기' not in (t + ' ' + org):
            continue
        s, e = dates(per)
        if e and e < today:  # 이미 마감된 공고는 빼요
            continue
        if url.startswith('/'):
            url = 'https://www.bizinfo.go.kr' + url
        if not url.startswith('https://'):
            continue
        if t in seen:
            continue
        seen.add(t)
        it = {'t': t, 'org': org, 'start': s, 'end': e, 'url': url}
        if who: it['who'] = who
        if summ: it['sum'] = summ
        if how: it['how'] = how
        if ask: it['ask'] = ask
        if field: it['field'] = field
        if apply.startswith('https://') or apply.startswith('http://'):
            it['apply'] = apply.replace('http://', 'https://', 1)
        out.append(it)
    out.sort(key=lambda x: x['end'] or '9999')
    doc = {'updated': datetime.now(KST).strftime('%Y-%m-%d %H:%M'), 'source': '기업마당 지원사업 공고 API', 'items': out[:20]}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('폐업 · 재기 관련 공고 %d건을 저장했어요.' % len(doc['items']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
