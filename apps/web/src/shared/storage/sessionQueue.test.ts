import { describe,expect,it,vi } from "vitest";
import { ApiError,type Action,type GameView } from "../api/game";
import { reconcile,reserve,discard,type SavedGame } from "./gameStorage";
import { SessionQueue,type QueueIO } from "./sessionQueue";
const base:GameView={id:"session",language:"ru",date:"2026-12-13",revision:0,
  tokens:[{id:0,display:"██",revealed:false,whitespaceAfter:""}],titleTokenIds:[0],
  history:[],guessCount:0,hintsUsed:0,hintsLimit:3,revealedCount:0,hiddenCount:1,won:false};
const a=(id:string):Action=>({requestId:id,kind:"guess",guess:id});
function ack(v:GameView,action:Action):GameView{
  if(v.history.some(e=>e.requestId===action.requestId))return v;
  return {...v,revision:(v.revision??0)+1,guessCount:v.guessCount+1,
    history:[...v.history,{requestId:action.requestId,kind:action.kind,outcome:"miss",revealed:[],at:""}]};
}
function setup(act:QueueIO["act"],saved?:SavedGame){
  let record=saved;
  const events:string[]=[];
  const io:QueueIO={act,game:async()=>base,
    reserve:async(v,action)=>{events.push("save:"+action.requestId);return record=reserve(record,v,action);},
    confirm:async(v,completed)=>record=reconcile(record,v,completed),
    discard:async(v,ids)=>record=discard(record,v,ids)};
  const observer={status:vi.fn(),view:vi.fn(),error:vi.fn(),warning:vi.fn()};
  const queue=new SessionQueue(base,saved,io,observer);
  return {queue,events,observer,record:()=>record};
}
describe("durable FIFO sender",()=>{
  it("persists each guess before sending and uses latest revision",async()=>{
    let current=base,active=0,peak=0;
    const revisions:(number|undefined)[]=[];
    const {queue,events}=setup(async(_,action,r)=>{
      events.push("send:"+action.requestId);revisions.push(r);
      peak=Math.max(peak,++active);await Promise.resolve();active--;
      return current=ack(current,action);
    });
    expect(queue.enqueue(a("first"))).toBe(true);
    expect(queue.enqueue(a("second"))).toBe(true);
    expect(queue.enqueue(a("third"))).toBe(true);
    await vi.waitFor(()=>expect(queue.status.count).toBe(0));
    expect(peak).toBe(1);expect(revisions).toEqual([0,1,2]);
    for(const id of ["first","second","third"])expect(events.indexOf("save:"+id)).toBeLessThan(events.indexOf("send:"+id));
  });
  it("retries the same head after a lost response and keeps FIFO",async()=>{
    let current=base,first=true;const sent:string[]=[];
    const {queue}=setup(async(_,action)=>{
      sent.push(action.requestId);current=ack(current,action);
      if(first){first=false;throw Error("lost");}
      return current;
    });
    queue.enqueue(a("first"));queue.enqueue(a("second"));
    await vi.waitFor(()=>expect(queue.status.blocked?.requestId).toBe("first"));
    queue.retry();
    await vi.waitFor(()=>expect(queue.status.count).toBe(0));
    expect(sent).toEqual(["first","first","second"]);expect(current.history).toHaveLength(2);
  });
  it("requires explicit retry for restored requests",async()=>{
    const send=vi.fn(async(_:string,action:Action)=>ack(base,action));
    const {queue}=setup(send,reserve(undefined,base,a("restored")));
    expect(queue.status.blocked?.requestId).toBe("restored");
    expect(send).not.toHaveBeenCalled();queue.retry();
    await vi.waitFor(()=>expect(queue.status.count).toBe(0));
    expect(send).toHaveBeenCalledTimes(1);
  });
  it("stops a stale revision without sending following actions",async()=>{
    const send=vi.fn(async()=>{throw new ApiError(409,"revision_changed");});
    const {queue,record}=setup(send);
    queue.enqueue(a("first"));queue.enqueue(a("second"));
    await vi.waitFor(()=>expect(queue.status.stale).toBe(true));
    await vi.waitFor(()=>expect(queue.status.running).toBe(false));
    queue.retry();
    expect(send).toHaveBeenCalledTimes(1);
    expect(record()?.queue).toHaveLength(2);
    expect(await queue.discardStale()).toBe(true);
    expect(record()?.queue).toEqual([]);
  });
  it("does not send later actions after victory",async()=>{
    const send=vi.fn(async(_:string,action:Action)=>({...ack(base,action),won:true}));
    const {queue}=setup(send);
    queue.enqueue(a("first"));queue.enqueue(a("second"));
    await vi.waitFor(()=>expect(queue.status.count).toBe(0));
    expect(send).toHaveBeenCalledTimes(1);
  });
});

it("keeps a rate-limited head and does not send its successor early",async()=>{
  let current=base,limited=true;
  const send=vi.fn(async(_:string,action:Action)=>{
    if(limited)throw new ApiError(429,"rate_limit");
    return current=ack(current,action);
  });
  const {queue}=setup(send);
  queue.enqueue(a("first"));queue.enqueue(a("second"));
  await vi.waitFor(()=>expect(queue.status.blocked?.requestId).toBe("first"));
  expect(send).toHaveBeenCalledTimes(1);
  limited=false;queue.retry();
  await vi.waitFor(()=>expect(queue.status.count).toBe(0));
  expect(send.mock.calls.map(call=>call[1].requestId)).toEqual(["first","first","second"]);
});
it("continues in volatile mode when IndexedDB is unavailable",async()=>{
  let current=base;
  const save=vi.fn(async()=>{throw Error("quota");});
  const confirm=vi.fn(async()=>{throw Error("quota");});
  const io:QueueIO={reserve:save,confirm,discard:async()=>{throw Error("quota");},
    game:async()=>current,act:async(_,action)=>current=ack(current,action)};
  const observer={status:vi.fn(),view:vi.fn(),error:vi.fn(),warning:vi.fn()};
  const queue=new SessionQueue(base,undefined,io,observer);
  queue.enqueue(a("first"));queue.enqueue(a("second"));
  await vi.waitFor(()=>expect(queue.status.count).toBe(0));
  expect(current.history.map(e=>e.requestId)).toEqual(["first","second"]);
  expect(observer.warning).toHaveBeenCalledTimes(1);
  expect(save).toHaveBeenCalledTimes(1);
});


it("does not retry or silently drop a permanently exhausted queue",async()=>{
  const send=vi.fn(async()=>{throw new ApiError(409,"session_limit");});
  const {queue,record}=setup(send);
  queue.enqueue(a("first"));queue.enqueue(a("second"));
  await vi.waitFor(()=>expect(queue.status.exhausted).toBe(true));
  await vi.waitFor(()=>expect(queue.status.running).toBe(false));
  queue.retry();
  expect(queue.enqueue(a("third"))).toBe(false);
  expect(send).toHaveBeenCalledTimes(1);
  expect(record()?.queue?.map(x=>x.requestId)).toEqual(["first","second"]);
  expect(await queue.discardStale()).toBe(true);
  expect(queue.status.count).toBe(0);
  expect(queue.status.exhausted).toBe(true);
});
