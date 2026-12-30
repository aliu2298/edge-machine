#!/usr/bin/env python3
"""NBA point picks: a paper training log (2026-12-29). Our total-points pick for every NBA game, locked once before the tip, and how far it and
Kalshi's line each missed. It is NOT a betting rule: no price is taken, nothing is bet, and it stays out of the lane counts and the ROI totals.

Rules (docs/nba_point_picks_2026-12-29.md, locked before the first pick):
  - the 12-clue model, weights frozen from 2025-26 (data/nba_point_picks/model.json); never refit during the test;
  - one pick a game, locked once, before the scheduled tip, never changed; a game not locked before its tip is recorded as missed, never backfilled;
  - injuries are ESPN's list at lock time; Kalshi's line is the middle of the total points ladder 10 minutes before the tip, read afterwards;
  - read at 50 graded, decide at 200.

The part between the MODEL lines is track.py's own code, copied line for line (test_nba_point_picks.py holds its picks on past games). What is new
here is only the running: JSON files, a lock window near the tip, the missed list and the health line.

    python3 nba_point_picks.py           lock the games close to their tip, then grade the finished ones
    python3 nba_point_picks.py --status  one line for the twice-daily health check
    python3 nba_point_picks.py --check   exit 1 when the latest day with games locked nothing (turns the workflow red)
"""
import collections
import concurrent.futures as cf
import datetime as dt
import json
import math                                                    # noqa: F401
import os
import statistics as S
import sys
import time
import urllib.request
from statistics import NormalDist
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(ROOT, "data", "nba_point_picks")
PICKS, GAMES, MODEL = (os.path.join(DIR, x) for x in ("picks.json", "games.json", "model.json"))
CT = ZoneInfo("America/Chicago")
NAME = "NBA point picks"
READ_AT, DECIDE_AT = 50, 200
# A run is asked for about 90 and 75 minutes before every tip (the stamp the Spotter reads on); the schedule and the site build are the later chances.
LOCK_MIN = 100                    # a game is locked by the first run inside its last 100 minutes
LEAD_S = 300                      # and not in the last 5: the record has to be saved before the tip as well
SEASON_FROM = dt.date(2026, 10, 18)
OFF = ("STATUS_SCHEDULED", "STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_DELAYED")       # not played (yet): never a missed game

# ---- MODEL: copied from track.py, unchanged ----
# flake8: noqa
ESPN="https://site.api.espn.com/apis/site/v2/sports/basketball/nba"; K="https://api.elections.kalshi.com/trade-api/v2"
IV={'GS':'GSW','NY':'NYK','SA':'SAS','NO':'NOP','UTAH':'UTA','WSH':'WAS'}; NT=set('ATL BKN BOS CHA CHI CLE DAL DEN DET GS HOU IND LAC LAL MEM MIA MIL MIN NO NY OKC ORL PHI PHX POR SA SAC TOR UTAH WSH'.split())
F=['id','date','tip_ct','away','home','pick','locked_ct','clues','mid','swing','habit','missing','kalshi_now','kalshi_line','fair_210_250','final','our_miss','kalshi_miss','closer','in_210_250']
def get(u,n=5):
    for i in range(n):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=25))
        except Exception as e:
            if getattr(e,'code',0) in(400,404): return {}
            err=e; time.sleep(1.5*(i+1))
    raise RuntimeError(f"no answer from {u.split('?')[0]}: {err}")
def num(x):
    try: return float(x)
    except Exception: return 0.
def day(d):
    o=[]
    for e in get(f"{ESPN}/scoreboard?dates={d:%Y%m%d}&limit=50").get('events',[]):
        c={x['homeAway']:x for x in e['competitions'][0]['competitors']}; a,h=c['away']['team'].get('abbreviation'),c['home']['team'].get('abbreviation')
        if a in NT and h in NT and e.get('season',{}).get('type')!=1: o.append(dict(id=e['id'],date=e['date'],a=a,h=h,st=e['status']['type']['name'],pa=int(num(c['away'].get('score'))),ph=int(num(c['home'].get('score'))),per=len(c['home'].get('linescores') or [])))
    return o
def box(i):
    o=[]
    for t in get(f"{ESPN}/summary?event={i}").get('boxscore',{}).get('players',[]):
        s=t['statistics'][0]; n=s.get('names') or s['labels']
        for a in s['athletes']:
            if a.get('stats'): r=dict(zip(n,a['stats'])); o.append([t['team']['abbreviation'],a['athlete']['id'],num(r['MIN']),num(r['PTS']),num(r['FG'].split('-')[1]) if '-' in r['FG'] else 0,num(r['FT'].split('-')[1]) if '-' in r['FT'] else 0,num(r['OREB']),num(r['TO'])])
    return o
def ts(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def history(G,before=None):
    H=collections.defaultdict(list); LG=[]
    for g in sorted(G.values(),key=lambda g:g['date']):
        if before and g['date']>=before: break
        push(H,LG,g)
    return H,LG
def push(H,LG,g):
    a,h,pa,ph=g['a'],g['h'],g['pa'],g['ph']; q=lambda t:sum(x[4]+.44*x[5]-x[6]+x[7] for x in g['box'] if x[0]==t)
    ps=(q(a)+q(h))/2; pace=ps*48/(48+5*max(0,g['per']-4)); LG.append((pa+ph,pace,(pa+ph)/2/ps))
    L=[S.mean(x[i] for x in LG[-150:]) for i in(1,2)]; adj=lambda t,i,d:S.mean(z[i] for z in H[t]) if len(H[t])>=5 else d
    m=lambda t:{x[1]:(x[2],x[3]) for x in g['box'] if x[0]==t and x[2]>0}
    r=lambda u,p,c:(p,c,p+c,pace-(adj(u,3,L[0])-L[0]),p/ps-(adj(u,5,L[1])-L[1]),c/ps-(adj(u,4,L[1])-L[1]))
    ra,rh=r(h,pa,ph),r(a,ph,pa); H[a].append((*ra,m(a),g['date'])); H[h].append((*rh,m(h),g['date']))
def feats(H,LG,a,h,tip,absent):
    """absent(team,pid) -> True if the player will not play"""
    lt,lp,le=[S.mean(x[i] for x in LG[-150:]) for i in(0,1,2)]; m=lambda t,i,n:S.mean(q[i] for q in H[t][-n:])
    def ew(t,i): q=H[t]; w=[.97**(len(q)-1-z) for z in range(len(q))]; return sum(x[i]*y for x,y in zip(q,w))/sum(w)
    w2=(m(a,2,10)+m(h,2,10))/2; w3=m(a,0,20)+m(h,1,20)+m(h,0,20)+m(a,1,20)-lt; pc=ew(a,3)+ew(h,3)-lp; w4=pc*(ew(a,4)+ew(h,5)-le+ew(h,4)+ew(a,5)-le)
    miss=0;ret=0
    for t in(a,h):
        q=H[t]; tp=S.mean(sum(v[1] for v in x[6].values()) for x in q[-10:]); recent={i for x in q[-5:] for i in x[6]}
        for i in {i for x in q[-20:] for i in x[6]}:
            pl=[x[6][i] for x in q if i in x[6]][-10:]
            if len(pl)<3 or S.mean(v[0] for v in pl)<24: continue
            r5=sum(i in x[6] for x in q[-5:]); out=absent(t,i)
            if out and r5>=3: miss+=S.mean(v[1] for v in pl)/tp/2
            if not out and r5<=2: ret+=1
    rest=[(tip-ts(H[t][-1][7]))/86400 for t in(a,h)]; T=lambda t,n:[x[2] for x in H[t][-n:]]
    sd=(S.stdev(T(a,10))+S.stdev(T(h,10)))/2; gap=abs(m(a,0,10)-m(a,1,10)-m(h,0,10)+m(h,1,10)); hb=[(sum(200<=z<=250 for z in T(t,20)),len(T(t,20))) for t in(a,h)]
    c=[222<=w2<=236,sd<18.4,min(x/y for x,y in hb)>=.8]
    return [lt,w2,w3,w4,(m(a,2,5)+m(h,2,5))/2,pc,min(min(rest),4),sum(r<1.6 for r in rest),miss,ret,sd,gap],dict(clues=sum(c),mid=round(w2),swing=round(sd,1),habit=f"{hb[0][0]}/{hb[0][1]} {hb[1][0]}/{hb[1][1]}",missing=round(miss,3))
def predict(x):
    M=load(MODEL,None); return M['b']+sum((v-m)/s*w for v,m,s,w in zip(x,M['mu'],M['sd'],M['w']))
ND=NormalDist()
def ladder(L):
    """L = [(strike,mid)] -> (middle line, price of 210-250)"""
    L=sorted(L)
    if len(L)<5: return None,None
    s,i=__import__('statistics').linear_regression([k for k,_ in L],[ND.inv_cdf(min(.995,max(.005,p))) for _,p in L]); P=dict(L)
    def p(x):
        a=[k for k in P if k<=x]; b=[k for k in P if k>=x]
        if a and b: a,b=max(a),min(b); return P[a] if a==b else P[a]+(P[b]-P[a])*(x-a)/(b-a)
        return ND.cdf(s*x+i)
    mid=next((k1+(k2-k1)*(p1-.5)/(p1-p2) for (k1,p1),(k2,p2) in zip(L,L[1:]) if p1>=.5>=p2 and p1>p2),-i/s)
    return round(mid,1),round(p(209.5)-p(250.5),3)
def kalshi(g,T=None):
    d=dt.datetime.fromtimestamp(ts(g['date']),ZoneInfo('America/New_York')); ev=f"KXNBATOTAL-{d:%y}{d:%b}".upper()+f"{d:%d}{IV.get(g['a'],g['a'])}{IV.get(g['h'],g['h'])}"
    ms=get(f"{K}/markets?event_ticker={ev}&limit=100").get('markets',[])
    if not ms: return None,None
    if T is None: return ladder([(m['floor_strike'],(num(m['yes_bid_dollars'])+num(m['yes_ask_dollars']))/2) for m in ms if 0<num(m['yes_bid_dollars']) and num(m['yes_ask_dollars'])<1 and num(m['yes_ask_dollars'])-num(m['yes_bid_dollars'])<=.06+1e-9])
    st={m['ticker']:m['floor_strike'] for m in ms}; L=[]
    for m in get(f"{K}/markets/candlesticks?market_tickers={','.join(st)}&start_ts={T-3600}&end_ts={T}&period_interval=1&include_latest_before_start=true").get('markets',[]):
        c=[x for x in m['candlesticks'] if x['end_period_ts']<=T and (x.get('yes_bid') or {}).get('close_dollars') and (x.get('yes_ask') or {}).get('close_dollars')]
        if c:
            b,a=num(c[-1]['yes_bid']['close_dollars']),num(c[-1]['yes_ask']['close_dollars'])
            if b>0 and a<1 and a-b<=.06+1e-9: L.append((st[m['market_ticker']],(a+b)/2))
    return ladder(L)
def out_list():
    o=set()
    for t in get(f"{ESPN}/injuries").get('injuries',[]):
        for i in t.get('injuries',[]):
            if i.get('status') in('Out','Doubtful','Suspension'):
                a=i.get('athlete',{}); pid=a.get('id') or next((l['href'].split('/id/')[1].split('/')[0] for l in a.get('links',[]) if '/id/' in l.get('href','')),None)
                if pid: o.add(str(pid))
    return o
# ---- end of MODEL ----


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, text):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def save_state(st):
    _write(PICKS, json.dumps(st, indent=1) + "\n")


def save_games(G):
    """One game a line, in the order they were read (the order breaks ties in the league averages), so a day's commit adds only its own games."""
    _write(GAMES, "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(g, separators=(',', ':'))}" for k, g in G.items()) + "\n}\n")


def load_state():
    return load(PICKS, {"cloud_from": None, "picks": [], "missed": []})


def refresh(G, today):
    """(games added, the board): every final since the last cached day gets its box score; track.py's own read, in memory."""
    last = max((dt.datetime.fromtimestamp(ts(g["date"]), CT).date() for g in G.values()), default=SEASON_FROM)
    d, days = min(last, today - dt.timedelta(5)), []
    while d <= today:
        days.append(d)
        d += dt.timedelta(1)
    with cf.ThreadPoolExecutor(8) as p:
        R = [g for v in p.map(day, days) for g in v]
    new = [g for g in R if g["st"] == "STATUS_FINAL" and not (G.get(g["id"]) or {}).get("box")]
    n = 0
    with cf.ThreadPoolExecutor(8) as p:
        for g, b in zip(new, p.map(lambda g: box(g["id"]), new)):
            if b:
                G[g["id"]] = dict(g, box=b)
                n += 1
    return n, R


def _s(x):
    return "" if x is None else str(x)


def grade(R, G, now_ts):
    """Kalshi's line 10 minutes before the tip, then the final total and both misses. A graded pick is never touched again."""
    n = 0
    for r in R:
        g = G.get(r["id"])
        if not g or r["final"]:
            continue
        if not r["kalshi_line"]:
            try:
                l, f = kalshi(g, int(ts(g["date"])) - 600)
            except Exception as e:                              # noqa: BLE001
                print("Kalshi line not read, will retry:", r["away"], r["home"], str(e)[:60])
                l = f = None
            if l is None and now_ts - ts(g["date"]) < 4 * 86400:
                continue
            r["kalshi_line"], r["fair_210_250"] = _s(l), _s(f) if l else ""
        t = g["pa"] + g["ph"]
        r.update(final=_s(t), our_miss=_s(t - int(r["pick"])), in_210_250="yes" if 210 <= t <= 250 else "no")
        if r["kalshi_line"]:
            k = t - float(r["kalshi_line"])
            a, b = abs(t - int(r["pick"])), abs(k)
            r.update(kalshi_miss=_s(round(k, 1)), closer="us" if a < b - 1e-9 else "kalshi" if b < a - 1e-9 else "tie")
        n += 1
        print(f"GRADED {r['away']} at {r['home']}: final {t}, our pick {r['pick']} (miss {r['our_miss']}), Kalshi {r['kalshi_line'] or 'n/a'}, closer: {r['closer'] or 'n/a'}")
    return n


def lockable(board, have, now_ts, lock_min=LOCK_MIN):
    return sorted((g for g in board if g["st"] == "STATUS_SCHEDULED" and g["id"] not in have and LEAD_S < ts(g["date"]) - now_ts <= lock_min * 60),
                  key=lambda g: g["date"])


def lock(R, G, board, clock=time.time, lock_min=LOCK_MIN):
    """Lock every game inside its window. The clock is read again at each lock, so a slow read never locks a game at or after its tip."""
    todo = lockable(board, {r["id"] for r in R}, clock(), lock_min)
    if not todo:
        return 0
    H, LG = history(G)
    O = out_list()
    if not O:
        print("WARNING: ESPN injury list is empty")
    n = 0
    for g in todo:
        if min(len(H[g["a"]]), len(H[g["h"]])) < 10:
            continue
        x, i = feats(H, LG, g["a"], g["h"], ts(g["date"]), lambda t, p: str(p) in O)
        p = round(predict(x))
        try:
            k, _f = kalshi(g)
        except Exception:                                       # noqa: BLE001
            k = None
        now = clock()
        if ts(g["date"]) - now <= LEAD_S:
            print(f"NOT LOCKED {g['a']} at {g['h']}: the read ended too close to the tip")
            continue
        tip = dt.datetime.fromtimestamp(ts(g["date"]), CT)
        row = {**dict.fromkeys(F, ""), **i, "id": g["id"], "date": f"{tip:%Y-%m-%d}", "tip_ct": f"{tip:%H:%M}", "away": g["a"], "home": g["h"], "pick": p,
               "locked_ct": f"{dt.datetime.fromtimestamp(now, CT):%Y-%m-%d %H:%M}", "kalshi_now": k or ""}
        R.append({f: _s(row[f]) for f in F})
        n += 1
        print(f"LOCKED {g['a']} at {g['h']} {tip:%-I:%M %p} CT: pick {p}, Kalshi now {k or 'n/a'}, clues {i['clues']}/3")
    return n


def note_missed(st, G, board, now_ts):
    """Games that tipped off with no locked pick since the cloud run took over: shown as missed, never picked afterwards."""
    if not st.get("cloud_from"):
        return 0
    have = {r["id"] for r in st["picks"]} | {m["id"] for m in st["missed"]}
    n = 0
    for g in board:
        t = ts(g["date"])
        if g["id"] in have or g["st"] in OFF or t > now_ts or t < ts(st["cloud_from"]):
            continue
        if min(sum(1 for x in G.values() if t_ in (x["a"], x["h"]) and x["date"] < g["date"]) for t_ in (g["a"], g["h"])) < 10:
            continue                                            # the model needs 10 games a side: not a miss
        tip = dt.datetime.fromtimestamp(t, CT)
        st["missed"].append(dict(id=g["id"], date=f"{tip:%Y-%m-%d}", tip_ct=f"{tip:%H:%M}", away=g["a"], home=g["h"]))
        n += 1
        print(f"MISSED {g['a']} at {g['h']}: tipped off with no locked pick")
    return n


def summary(R):
    """The record: report()'s figures, as numbers. None where there is nothing to average yet."""
    D = [r for r in R if r["final"]]
    k = [r for r in D if r["kalshi_line"]]
    def side(c):
        v = [float(r[c]) for r in k]
        return dict(avg=S.mean(map(abs, v)), bias=S.mean(v), within=[S.mean(abs(x) <= w for x in v) for w in (5, 10, 15)]) if v else None
    b = [r for r in k if abs(float(r["pick"]) - float(r["kalshi_line"])) >= 4]
    t = collections.defaultdict(list)
    for r in k:
        for z in (r["away"], r["home"]):
            t[z].append(float(r["our_miss"]))
    teams = sorted((z for z in t if len(t[z]) >= 5), key=lambda z: -S.mean(map(abs, t[z])))[:5]
    c = [r for r in D if r["clues"] == "3"]
    count = lambda rows: {w: sum(r["closer"] == w for r in rows) for w in ("us", "kalshi", "tie")}      # noqa: E731
    return dict(graded=len(D), open=len(R) - len(D), compared=len(k), ours=side("our_miss"), kalshi=side("kalshi_miss"), closer=count(k), far=dict(n=len(b), **count(b)),
                teams=[(z, S.mean(map(abs, t[z])), S.mean(t[z]), len(t[z])) for z in teams], clue3=(sum(r["in_210_250"] == "yes" for r in c), len(c)))


def last_day(st):
    """(day, locked, missed) of the newest day with a game that has tipped off since the cloud run took over, or None."""
    since = dt.datetime.fromtimestamp(ts(st["cloud_from"]), CT).strftime("%Y-%m-%d %H:%M") if st.get("cloud_from") else "9999"
    rows = [(r["date"], r["tip_ct"], k) for k, rs in (("locked", st["picks"]), ("missed", st["missed"])) for r in rs if f"{r['date']} {r['tip_ct']}" >= since]
    if not rows:
        return None
    d = max(r[0] for r in rows)
    return d, sum(r[0] == d and r[2] == "locked" for r in rows), sum(r[0] == d and r[2] == "missed" for r in rows)


def status_line(st, now=None):
    """`- green|amber|red · NBA point picks · ...`. Red: the latest day with games (today or yesterday) locked nothing. Amber: it missed some."""
    today = (now or dt.datetime.now(CT)).astimezone(CT).date()
    d = last_day(st)
    if not d or dt.date.fromisoformat(d[0]) < today - dt.timedelta(1):
        return f"- green · {NAME} · no game since the last read that had to be locked"
    day_, n, m = d
    if not n:
        return f"- red · {NAME} · {day_}: {m} game{'s' if m != 1 else ''} tipped off and none was locked"
    return f"- {'amber' if m else 'green'} · {NAME} · {day_}: {n} locked before the tip" + (f", {m} missed" if m else "")


def main():
    st = load_state()
    if "--status" in sys.argv or "--check" in sys.argv:
        line = status_line(st)
        print(line)
        return 1 if "--check" in sys.argv and line.startswith("- red") else 0
    G = load(GAMES, {})
    now = time.time()
    if not st.get("cloud_from"):                                # the first run takes over from the laptop: a miss counts only from here on
        st["cloud_from"] = dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec="seconds")
        save_state(st)
    added, board = refresh(G, dt.datetime.fromtimestamp(now, CT).date() + dt.timedelta(1))
    # Each step is saved before the next, so a failed read later in the run never loses a pick already locked.
    if added:
        save_games(G)
    changed = lock(st["picks"], G, board)
    if changed:
        save_state(st)
    changed += grade(st["picks"], G, now) + note_missed(st, G, board, time.time())
    if changed:                                                 # an idle run writes nothing: no commit, no site build
        save_state(st)
    s = summary(st["picks"])
    print(f"{s['graded']} graded, {s['open']} open, {len(st['missed'])} missed; {added} box scores added")
    return 0


if __name__ == "__main__":
    sys.exit(main())
