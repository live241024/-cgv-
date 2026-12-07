#!/usr/bin/env python3
"""CGV 용산아이파크몰 스크린엑스 예매 오픈 알리미 (디스코드, GitHub Actions 용).

1회 실행하고 종료합니다. 반복은 GitHub Actions 의 cron 이 담당합니다.
    python3 cgv_watch.py              # 실제 조회 + 알림
    python3 cgv_watch.py --test       # 디스코드 알림 테스트
    python3 cgv_watch.py --demo       # 가짜 데이터로 로직 테스트
환경변수(GitHub Secrets):
    DISCORD_WEBHOOK   (필수) 디스코드 웹훅 주소
    CGV_URL           (선택) config.json 의 source.url 대신 사용할 주소
    CGV_HEADERS_JSON  (선택) 추가 헤더(JSON). 쿠키/토큰은 여기에 넣으세요
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

THEATER_NAME = "CGV 용산아이파크몰"
BOOKING_URL = "https://cgv.co.kr/cnm/movieBook/cinema"
KST = dt.timezone(dt.timedelta(hours=9))
STATE_PATH = "state.json"
ALERT_AFTER_FAILURES = 6  # 5분 간격 기준 약 30분


# ---------------------------------------------------------------- 디스코드
def discord(text):
    print(f"[알림]\n{text}\n", flush=True)
    url = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not url:
        print("DISCORD_WEBHOOK 이 설정되지 않아 콘솔에만 출력했습니다.", file=sys.stderr)
        return False
    req = urllib.request.Request(
        url,
        data=json.dumps({"content": text[:1900]}).encode(),
        # 디스코드는 기본 urllib User-Agent 를 차단하므로 반드시 지정
        headers={"Content-Type": "application/json", "User-Agent": "cgv-watch/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15):
        return True


# ---------------------------------------------------------------- 조회
def dig(obj, path):
    if not path:
        return obj
    for key in path.split("."):
        obj = obj[int(key)] if isinstance(obj, list) else obj[key]
    return obj


def fetch_showtimes(cfg, date):
    """해당 날짜 상영 목록 [{movie, screen}] 반환. 주소/필드는 config.json 의 source."""
    s = cfg["source"]
    url = os.environ.get("CGV_URL", "").strip() or s["url"]
    url = url.format(theater=cfg["theater_code"], date=date.strftime("%Y%m%d"))
    headers = dict(s.get("headers", {}))
    extra = os.environ.get("CGV_HEADERS_JSON", "").strip()
    if extra:
        headers.update(json.loads(extra))
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    items = dig(data, s.get("items_path", "")) or []  # 상영이 없는 날은 data 가 null/빈 배열일 수 있음
    return [
        {
            "movie": str(dig(it, s.get("movie_path", "movieName"))),
            "screen": str(dig(it, s.get("screen_path", "screenName"))),
        }
        for it in items
    ]


def open_dates(cfg, fetch=fetch_showtimes, delay=1.0):
    """스크린엑스 상영이 있는 날짜 -> 영화 제목 목록."""
    key = cfg.get("screen_keyword", "SCREENX").lower().replace(" ", "")
    only = [m.lower() for m in cfg.get("movie_filter", [])]
    today = dt.datetime.now(KST).date()
    result = {}
    for i in range(cfg.get("horizon_days", 21)):
        d = today + dt.timedelta(days=i)
        movies = {
            sh["movie"]
            for sh in fetch(cfg, d)
            if key in sh["screen"].lower().replace(" ", "")
            and (not only or any(m in sh["movie"].lower() for m in only))
        }
        if movies:
            result[d.isoformat()] = sorted(movies)
        time.sleep(delay)
    return result


def diagnose(cfg, err):
    """실패 원인 파악용: 서버가 보낸 응답 일부와, 로그인 없는 가벼운 요청의 성공 여부를 로그에 출력."""
    def describe(e):
        if isinstance(e, urllib.error.HTTPError):
            body = e.read()[:300].decode("utf-8", "replace")
            h = e.headers
            return (f"HTTP {e.code} server={h.get('Server')} cf-mitigated={h.get('cf-mitigated')} "
                    f"content-type={h.get('Content-Type')} 본문={body!r}")
        return repr(e)

    print(f"[진단] 본 요청 실패: {describe(err)}", file=sys.stderr)
    headers = dict(cfg.get("source", {}).get("headers", {}))
    try:
        req = urllib.request.Request(
            "https://cgv.co.kr/api/v1/booking/searchLastScnDay?coCd=A420", headers=headers)
        with urllib.request.urlopen(req, timeout=15) as r:
            print(f"[진단] 로그인 없는 요청(searchLastScnDay) 성공: HTTP {r.status} {r.read()[:150]!r}",
                  file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"[진단] 로그인 없는 요청(searchLastScnDay)도 실패: {describe(e)}", file=sys.stderr)


# ---------------------------------------------------------------- 상태 비교
def load_state(path=STATE_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def save_state(state, path=STATE_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)


def diff_new(old, new):
    """[(날짜, [새 영화], 새 날짜인가)]"""
    out = []
    for d, movies in sorted(new.items()):
        fresh = [m for m in movies if m not in old.get(d, [])]
        if fresh:
            out.append((d, fresh, d not in old))
    return out


def run(cfg, fetch=fetch_showtimes, delay=1.0, path=STATE_PATH):
    state = load_state(path)
    try:
        new = open_dates(cfg, fetch, delay)
    except Exception as e:  # noqa: BLE001
        # 실패 시 날짜 기록은 건드리지 않음(오탐/누락 방지), 연속 실패 횟수만 기록
        state = state or {}
        state["_fails"] = state.get("_fails", 0) + 1
        save_state(state, path)
        print(f"조회 실패({state['_fails']}회 연속): {e}", file=sys.stderr)
        diagnose(cfg, e)
        if state["_fails"] == ALERT_AFTER_FAILURES:
            discord(f"⚠️ **알리미 점검 필요**\n{THEATER_NAME} 조회가 {ALERT_AFTER_FAILURES}회 연속 실패했습니다.\n{e}")
        return 1

    if state is None or "_init" not in state:  # 실패만 있었던 경우도 첫 성공은 "시작"으로 취급
        days = "\n".join(f"- {d}: {', '.join(m)}" for d, m in sorted(new.items())) or "- (아직 오픈된 날짜 없음)"
        discord(f"✅ **{THEATER_NAME} 스크린엑스 감시 시작**\n현재 오픈된 날짜:\n{days}")
    else:
        added = diff_new({k: v for k, v in state.items() if not k.startswith("_")}, new)
        if added:
            lines = [f"{'🆕 새 날짜' if nd else '➕ 영화 추가'} **{d}**: {', '.join(m)}" for d, m, nd in added]
            discord(f"🎬 **{THEATER_NAME} 스크린엑스 예매 오픈!**\n" + "\n".join(lines) + f"\n{BOOKING_URL}")
        else:
            print(f"변동 없음 (오픈 {len(new)}일)")
    new["_init"] = True
    save_state(new, path)  # _fails 는 초기화됨
    return 0


# ---------------------------------------------------------------- 데모
def demo():
    cfg = {"theater_code": "x", "horizon_days": 5}
    today = dt.datetime.now(KST).date()
    n = {"v": 2}

    def fake(_cfg, d):
        shows = [{"movie": "테스트무비", "screen": "2D"}]
        if (d - today).days < n["v"]:
            shows.append({"movie": "테스트무비", "screen": "SCREENX"})
        return shows

    p = "/tmp/cgv_demo_state.json"
    if os.path.exists(p):
        os.remove(p)
    for label, v in [("1회차(시작 알림)", 2), ("2회차(변동 없음)", 2), ("3회차(2일 추가)", 4)]:
        print(f"--- {label}")
        n["v"] = v
        run(cfg, fake, 0, p)

    def boom(_cfg, d):
        raise RuntimeError("403")

    print("--- 조회 실패 (상태 보존 확인)")
    run(cfg, boom, 0, p)
    print("저장된 상태:", load_state(p))
    print("--- 복구 후 (오탐 없어야 함)")
    run(cfg, fake, 0, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    if a.demo:
        return demo()
    if a.test:
        discord("🔔 CGV 알리미 테스트 메시지입니다.")
        return 0
    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)
    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())
