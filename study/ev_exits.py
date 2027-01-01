"""Sam's question of 1 Jan 2027: should the two EV bots cash out at 1.205x and sell at half? Both rules on their own finished bets that were held, minute by minute.
A stop follows the bot's own live record. A cashout uses the highest price a buyer offered in each full minute after the bet.
Run: uv run --no-sync python study/ev_exits.py"""
import csv,json,time,math,random,collections,pathlib,requests,datetime as dt
D=pathlib.Path(__file__).parents[1]/"data"; C=D/"ev_exit_candles.json"; K="https://api.elections.kalshi.com/trade-api/v2"
B={n:[r for r in csv.DictReader(open(D/f"{f}_trades.csv")) if r["result"] in("won","lost")] for n,f in(("ev","ev"),("wide","ev_wide"))}
T=sorted({r["ticker"] for x in B.values() for r in x}); have=json.loads(C.read_text()) if C.exists() else {}
iso=lambda s:dt.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
import zoneinfo
close=lambda t:dt.datetime.strptime(t.split("-")[1].title(),"%y%b%d%H%M").replace(tzinfo=zoneinfo.ZoneInfo("America/New_York")).timestamp()
s=requests.Session()
for t in T:
    if t in have: continue
    c=int(close(t))
    for k in range(5):
        r=s.get(f"{K}/series/KXBTC15M/markets/{t}/candlesticks",params=dict(start_ts=c-960,end_ts=c+60,period_interval=1),timeout=15)
        if r.status_code==200: have[t]=r.json()["candlesticks"]; break
        time.sleep(1+k)
    else: print("missing",t,r.status_code,r.text[:100])
    time.sleep(.12)
C.write_text(json.dumps(have)); print(len(T),"markets",len(have),"with candles"); print(json.dumps(next(iter(have.values()))[3])[:500])
fee=lambda p:.07*p*(1-p)
def g(x,k):
    v=x.get(k+"_dollars",x.get(k)); return None if v is None else float(v)
def path(r):
    "per later full minute: (low, high) of what a buyer pays for this side"
    t0=iso(r["entered"]); out=[]
    for c in have.get(r["ticker"],[]):
        if c["end_period_ts"]-60<t0: continue       # only minutes that began after the bet
        b,a=c["yes_bid"],c["yes_ask"]; x=(g(b,"low"),g(b,"high")) if r["side"]=="up" else (1-g(a,"high"),1-g(a,"low"))
        out.append(x)
    return out
def run(r,cash=1.205,stop=.5,cap=.99,after=True):
    c,n=float(r["cost"]),float(r["contracts"]); P=path(r)
    hit=bool(stop and r["stop_price"]); when=next((i for i,(lo,hi) in enumerate(P) if 0<lo<=stop*c),0) if hit else None      # whether and at what price: the bot's own live record. The candles only say which minute
    for i,(lo,hi) in enumerate(P):
        if hit and i==when: p=float(r["stop_price"]); return n*(p-fee(p)-c),"stop"
        if cash:
            p=next((q/100 for q in range(1,100) if (q/100-(fee(q/100) if after else 0))>=cash*c-1e-9),None); p=min(p or cap,cap)
            if p and hi>=p: return n*(p-fee(p)-c),"cash"
    if hit: p=float(r["stop_price"]); return n*(p-fee(p)-c),"stop"
    return float(r["pnl"]),"held"
def boot(x,y,rows,N=4000):
    d=collections.defaultdict(float)
    for a,b,r in zip(x,y,rows): d[r["ticker"]]+=a-b
    v=list(d.values()); random.seed(1); z=sorted(sum(random.choices(v,k=len(v))) for _ in range(N)); return z[int(.025*N)],z[int(.975*N)]
for name,rows in B.items():
    rows=[r for r in rows if have.get(r["ticker"])]; hold=[float(r["pnl"]) for r in rows]; n=sum(float(r["contracts"]) for r in rows)
    rec=sum(float(r["stop_pnl"]) for r in rows); print(f"\n{name}: {len(rows)} bets, hold {sum(hold):+.2f}, recorded stop {rec:+.2f}")
    for lab,kw in (("stop only",dict(cash=None)),("cash 1.205 only",dict(stop=None)),("cash 1.205 + stop",{}),("same, no 99c fallback",dict(cap=None) ),("cash 1.1 + stop",dict(cash=1.1)),("cash 1.3 + stop",dict(cash=1.3)),("cash 1.5 + stop",dict(cash=1.5)),("cash 2 + stop",dict(cash=2))):
        if kw.get("cap",1) is None: kw=dict(cap=2.)
        z=[run(r,**kw) for r in rows]; x=[a for a,_ in z]; k=collections.Counter(b for _,b in z); lo,hi=boot(x,hold,rows)
        print(f"  {lab:24s} {sum(x):+8.2f}  {100*sum(x)/n:+.2f}c/contract  vs hold {sum(x)-sum(hold):+7.2f} ({lo:+.0f} to {hi:+.0f})  won {sum(a>0 for a in x)/len(x):.0%} {dict(k)}")

print("\nby day, cash 1.205 + stop against hold and stop only")
for name,rows in B.items():
    d=collections.defaultdict(lambda:[0,0,0,0])
    for r in rows:
        q=d[r["entered"][:10]]; q[0]+=1; q[1]+=run(r)[0]; q[2]+=float(r["pnl"]); q[3]+=float(r["stop_pnl"])
    print(name,{k:[round(x,1) for x in v] for k,v in d.items()})
    x=[run(r)[0] for r in rows]; y=[float(r["stop_pnl"]) for r in rows]; print("  both vs stop only",round(sum(x)-sum(y),2),[round(v) for v in boot(x,y,rows)])
    w=[run(r) for r in rows]; c=[(a,r) for (a,k),r in zip(w,rows) if k=="cash"]; print("  cashed",len(c),"of those held would have won",sum(r["result"]=="won" for _,r in c),"avg cash gain",round(sum(a for a,_ in c)/len(c),2)); s2=[a for a,k in w if k=="stop"]; print("  avg stop loss",round(sum(s2)/len(s2),2))
