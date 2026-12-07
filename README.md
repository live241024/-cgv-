# CGV 용산아이파크몰 스크린엑스 예매 오픈 알리미 (디스코드)

새 상영 날짜가 열리면 디스코드로 알려줍니다. PC를 켜둘 필요 없이 GitHub Actions(무료)가 5분마다 대신 실행합니다.

## 설정 (한 번만, 약 10분)

1. **디스코드 웹훅 만들기**: 알림 받을 채널 설정 → 연동 → 웹후크 → 새 웹후크 → URL 복사
2. **GitHub 저장소 만들기**: 이 폴더 전체를 새 저장소에 올리기. **Public 권장** (Public은 Actions 무료 무제한, Private은 월 2,000분 한도라 5분 간격이면 부족). 웹훅/쿠키는 코드에 안 넣고 Secrets에 저장하므로 공개돼도 안전합니다.
3. **Secrets 등록**: 저장소 Settings → Secrets and variables → Actions
   - `DISCORD_WEBHOOK`: 1번의 URL (필수)
   - `CGV_URL`, `CGV_HEADERS_JSON`: 조회 주소에 토큰/쿠키가 필요할 때만 (아래 4번)
4. **조회 주소 찾기** (CGV는 공식 API가 없어 직접 확인 필요)
   - PC 크롬에서 CGV 예매 화면(cgv.co.kr/cnm/movieBook/cinema) → 용산아이파크몰 선택
   - F12 → Network → Fetch/XHR 에서 상영시간표 요청 찾기
   - `config.json` 의 `source.url` 에 넣고 극장코드/날짜 부분을 `{theater}`, `{date}`(YYYYMMDD)로 바꾸기. 용산 극장 코드는 `theater_code` 에 입력
   - 응답 JSON 의 상영 목록 경로(`items_path`), 영화명/상영관명 필드명(`movie_path`, `screen_path`) 맞추기
   - 헤더에 쿠키/토큰이 필요하면 `CGV_HEADERS_JSON` 에 `{"Cookie":"...","Referer":"..."}` 형식으로 저장
5. **실행 확인**: Actions 탭 → cgv-screenx-watch → Run workflow. 디스코드에 "감시 시작" 메시지가 오면 성공. 이후 새 날짜가 열릴 때마다 알림이 갑니다.

원하는 영화만 받으려면 `config.json` 의 `movie_filter` 에 제목 일부를 넣으세요 (예: `["스파이더맨"]`).

## 참고
- GitHub cron은 최소 5분이고, 혼잡 시 몇 분 늦게 실행될 수 있습니다. 오픈 직후 1초를 다투는 용도엔 부족할 수 있습니다.
- 조회가 6번 연속(약 30분) 실패하면 디스코드로 점검 알림이 옵니다 (CGV 주소 변경, 차단 등).
- 저장소에 60일간 활동이 없으면 GitHub이 예약 실행을 멈출 수 있습니다. 새 날짜가 열릴 때마다 `state.json` 이 커밋되므로 보통은 유지되지만, 멈추면 Actions 탭에서 다시 활성화하세요.
- 로컬 테스트: `python3 cgv_watch.py --demo` (가짜 데이터), `DISCORD_WEBHOOK=... python3 cgv_watch.py --test` (알림 테스트)
