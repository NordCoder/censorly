"""Small parallel HTTP acceptance test against the isolated release candidate.

Synthetic fixtures only. Secure cookies are explicitly carried over loopback
HTTP in this test, not in the real browser or public deployment.
"""
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
import json
import math
import sys
import time
from urllib.request import Request, urlopen
from uuid import uuid4

base=sys.argv[1]
origin="https://game.example.org"

def request(path, data=None, cookie=None):
    headers={"Origin":origin}
    if cookie:
        headers["Cookie"]=cookie
    if data is not None:
        headers["Content-Type"]="application/json"
    req=Request(base+"/api/v1/"+path,
                data=json.dumps(data).encode() if data is not None else None,headers=headers)
    start=time.perf_counter()
    with urlopen(req,timeout=20) as res:
        result=json.load(res)
        assert res.headers.get("Cache-Control")=="no-store"
        elapsed=(time.perf_counter()-start)*1000
        return result,res.headers,elapsed

def play(index):
    view,headers,ms=request("sessions",{"language":"ru"})
    assert not view["won"] and view["guessCount"]==0 and "source" not in view
    assert "answerIndex" not in view and "lemma" not in view["tokens"][0]
    cookies=SimpleCookie(headers["Set-Cookie"])
    c=cookies["censorly_session"]
    assert c["secure"] and c["httponly"] and c["samesite"].lower()=="strict"
    cookie="censorly_session="+c.value
    session=view["id"]
    path="sessions/"+session+"/guesses"
    samples=[ms]
    for i in range(10):
        view,_,ms=request(path,{"requestId":uuid4().hex,"guess":f"test-miss-{index}-{i}"},cookie)
        samples.append(ms)
        assert view["guessCount"]==i+1 and not view["won"] and "source" not in view
    action={"requestId":uuid4().hex,"guess":"город"}
    view,_,ms=request(path,action,cookie)
    samples.append(ms)
    assert view["guessCount"]==11 and not view["won"]
    retry,_,ms=request(path,action,cookie)
    samples.append(ms)
    assert retry["guessCount"]==11 and retry["history"]==view["history"]
    view,_,ms=request(path,{"requestId":uuid4().hex,"guess":"транспорт"},cookie)
    samples.append(ms)
    assert view["won"] and view["guessCount"]==12 and view["source"]["article"]=="Городской транспорт"
    return session,samples

start=time.perf_counter()
with ThreadPoolExecutor(max_workers=8) as pool:
    results=list(pool.map(play,range(8)))
assert len({session for session,_ in results})==8
samples=sorted(ms for _,times in results for ms in times)
print(json.dumps({"sessions":len(results),"requests":len(samples),
                  "elapsed_seconds":round(time.perf_counter()-start,3),
                  "p50_ms":round(samples[math.ceil(.5*len(samples))-1],2),
                  "p95_ms":round(samples[math.ceil(.95*len(samples))-1],2),
                  "max_ms":round(samples[-1],2)},indent=2))
