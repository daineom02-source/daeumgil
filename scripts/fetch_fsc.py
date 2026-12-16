"""금융위원회 개인사업자 데이터(공공데이터포털 오픈API)에서 경기도만 받아 묶음 표로 저장한다.

- 인증키는 GitHub Secrets 의 DATA_GO_KR_KEY 에서만 읽는다. 키와 키가 들어간 주소는 절대 출력하지 않는다.
- 원자료는 한 줄이 사업자 한 명(익명)이고 값이 모두 구간(연령대 · 종업원 수 구간 등)이라,
  같은 값끼리 묶어 '건수'만 남겨도 잃는 정보가 없다. 저장소에는 이 묶음 표만 올린다.
- 실행: python scripts/fetch_fsc.py [오퍼레이션 목록] [기준년월]
  오퍼레이션 목록 예: GetSBProfileInfoService/getOtlInfo,GetSBBankingInfoService/getGrnBalInfo
"""
import csv, gzip, json, os, sys, time, urllib.parse, urllib.request
from collections import Counter

BASE = 'https://apis.data.go.kr/1160100/service/'
KEY = os.environ.get('DATA_GO_KR_KEY', '').strip()
OUT = 'data/fsc'
SIGUN = ['가평군', '고양시', '과천시', '광명시', '광주시', '구리시', '군포시', '김포시', '남양주시', '동두천시', '부천시',
         '성남시', '수원시', '시흥시', '안산시', '안성시', '안양시', '양주시', '양평군', '여주시', '연천군', '오산시',
         '용인시', '의왕시', '의정부시', '이천시', '파주시', '평택시', '포천시', '하남시', '화성시']
# 지역(bizAreaNm)으로 거를 수 없는 오퍼레이션: 전국을 받아서 경기도만 남긴다
NO_AREA = {'getCsdoStatus'}
DEFAULT_OPS = ('GetSBProfileInfoService/getOtlInfo,GetSBProfileInfoService/getCsdoStatus,'
               'GetSBBankingInfoService/getGrnBalInfo,GetSBBankingInfoService/getDpstLoanInfo,'
               'GetSBFinanceInfoService/getFnafInfo,GetSBFinanceInfoService/getDbtInfo,'
               'GetSBCreditInfoService/getEvlInfo')
ROWS = 1000
START = time.time()
DEADLINE = float(os.environ.get('FSC_MINUTES', '330')) * 60  # 이 시간이 지나면 받은 데까지 저장하고 끝낸다
DAILY_LIMIT = 9500  # 오퍼레이션마다 하루 10,000번. 여유를 둔다


def call(path, params, tries=4):
    q = dict(params, serviceKey=KEY, resultType='json')
    url = BASE + path + '?' + urllib.parse.urlencode(q, safe='%')
    for t in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read().decode('utf-8')
            d = json.loads(body)['response']
            code = d['header'].get('resultCode')
            if code != '00':
                raise RuntimeError(f"결과코드 {code}: {d['header'].get('resultMsg')}")
            b = d['body']
            items = (b.get('items') or {}).get('item') or []
            if isinstance(items, dict):
                items = [items]
            return int(b.get('totalCount') or 0), items
        except Exception as e:  # 주소(키 포함)는 출력하지 않는다
            msg = str(e).replace(KEY, '***') if KEY else str(e)
            if t == tries - 1:
                raise RuntimeError(f'{path} 호출 실패: {msg}') from None
            time.sleep(3 * (t + 1))


def fetch(path, base_params, budget):
    total, first = call(path, dict(base_params, pageNo=1, numOfRows=ROWS))
    rows, used = list(first), 1
    pages = -(-total // ROWS) if total else 1
    for p in range(2, pages + 1):
        if time.time() - START > DEADLINE:
            print(f'  ! 시간이 다 돼서 {p - 1}/{pages}쪽까지만 받음', flush=True)
            break
        if used >= budget:
            print(f'  ! 하루 호출 한도에 가까워 {p - 1}/{pages}쪽에서 멈춤 (내일 이어서 실행)')
            break
        _, items = call(path, dict(base_params, pageNo=p, numOfRows=ROWS))
        rows += items; used += 1
        if p % 50 == 0:
            print(f'    {p}/{pages}쪽 ({int(time.time() - START) // 60}분)', flush=True)
        time.sleep(0.1)
    return total, rows, used


def main():
    if not KEY:
        sys.exit('DATA_GO_KR_KEY 가 없어요. 저장소 Settings › Secrets › Actions 에 넣어 주세요.')
    ops = [o.strip().strip('/') for o in (sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else DEFAULT_OPS).split(',') if o.strip()]
    bas = sys.argv[2].strip() if len(sys.argv) > 2 else ''
    os.makedirs(OUT, exist_ok=True)
    for path in ops:
        meta = {}
        op = path.split('/')[-1]
        base = {'basYm': bas} if bas else {}
        rows, used, totals = [], 0, {}
        print(f'▶ {path} (기준년월 {bas or "전체"})')
        if op in NO_AREA:
            t, r, u = fetch(path, base, DAILY_LIMIT)
            totals['전국'] = t; used += u
            rows = [x for x in r if str(x.get('bizAreaNm', '경기도')).startswith('경기도')]
        else:
            for sg in SIGUN:
                t, r, u = fetch(path, dict(base, bizAreaNm='경기도 ' + sg), DAILY_LIMIT - used)
                # 이름이 겹치는 다른 지역(예: 광주광역시)이 섞이지 않게 한 번 더 거른다
                r = [x for x in r if str(x.get('bizAreaNm', '')).startswith('경기도 ' + sg)]
                totals[sg] = t; used += u; rows += r
                print(f'  {sg}: {t:,}건 ({int(time.time() - START) // 60}분)', flush=True)
                if time.time() - START > DEADLINE:
                    print('  ! 시간이 다 돼서 여기까지만 저장'); break
                if used >= DAILY_LIMIT:
                    print('  ! 하루 호출 한도에 가까워 여기서 멈춤'); break
        if not rows:
            print('  받은 경기도 자료가 없어요. 오퍼레이션 이름과 기준년월을 확인해 주세요.')
            continue
        cols = sorted({k for x in rows for k in x})
        cnt = Counter(tuple(str(x.get(c, '')) for c in cols) for x in rows)
        name = op + (f'_{bas}' if bas else '')
        # 금액처럼 값이 제각각인 자료는 묶어도 줄이 많아서, 10만 줄이 넘으면 압축(.csv.gz)해 저장한다 (GitHub 파일 100MB 제한)
        big = len(cnt) > 100000
        fn = os.path.join(OUT, name + ('.csv.gz' if big else '.csv'))
        opener = (lambda: gzip.open(fn, 'wt', newline='', encoding='utf-8-sig')) if big else (lambda: open(fn, 'w', newline='', encoding='utf-8-sig'))
        with opener() as f:
            w = csv.writer(f); w.writerow(cols + ['건수'])
            for k, v in sorted(cnt.items()):
                w.writerow(list(k) + [v])
        meta[name] = {'오퍼레이션': path, '기준년월_요청': bas or '전체', '받은_경기_행수': len(rows), '묶은_행수': len(cnt),
                      '열': cols, '기준년월_값': dict(Counter(str(x.get('basYm', '')) for x in rows)),
                      '시군별_totalCount': totals, '호출수': used, '받은날': time.strftime('%Y-%m-%d'),
                      '시간이_다돼_중간에_멈춤': time.time() - START > DEADLINE}
        with open(os.path.join(OUT, 'meta_' + name + '.json'), 'w', encoding='utf-8') as mf:
            json.dump(meta, mf, ensure_ascii=False, indent=1)
        print(f'  → {os.path.basename(fn)} : 경기 {len(rows):,}건 → {len(cnt):,}줄로 묶음 (호출 {used}번)')


if __name__ == '__main__':
    main()
