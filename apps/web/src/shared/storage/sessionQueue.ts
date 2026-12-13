import { ApiError, mergeAction, type Action, type GameView } from "../api/game";
import { discard, eventConfirmed, MAX_QUEUE, QueueCapacityError, reconcile, reserve, type SavedGame } from "./gameStorage";

export type QueueStatus={count:number;running:boolean;blocked:Action|null;stale:boolean;exhausted:boolean};
export type QueueIO={
  act:(id:string,action:Action,revision?:number)=>Promise<Parameters<typeof mergeAction>[1]>;
  game:(id:string)=>Promise<GameView>;
  reserve:(view:GameView,action:Action)=>Promise<SavedGame>;
  confirm:(view:GameView,completed?:string)=>Promise<SavedGame>;
  discard:(view:GameView,ids:string[])=>Promise<SavedGame>;
};
type Observer={
  status:(status:QueueStatus)=>void;
  view:(view:GameView,action?:Action)=>void;
  error:(error:unknown,action?:Action)=>void;
  warning:()=>void;
};
const retryable=(e:unknown)=>!(e instanceof ApiError)||e.status>=500||e.status===429;

// One sender per mounted session. Storage transactions arbitrate a shared
// FIFO across tabs; simultaneous sends of the same head are idempotent.
export class SessionQueue {
  private record:SavedGame;
  private tail:Promise<void>=Promise.resolve();
  private staged=0;
  private running=false;
  private stopped=false;
  private blocked:Action|null=null;
  private stale=false;
  private exhausted=false;
  private volatile=false;

  constructor(view:GameView,saved:SavedGame|undefined,private io:QueueIO,private observer:Observer){
    this.record=reconcile(saved,view);
    // Recovery is explicit, rather than automatically sending requests on
    // opening a page. An in-flight action might already have committed.
    this.blocked=this.record.pending;
  }
  get status():QueueStatus{
    return {count:(this.record.queue?.length??0)+this.staged,running:this.running,blocked:this.blocked,stale:this.stale,exhausted:this.exhausted};
  }
  get view(){return this.record.view;}
  private emit(){if(!this.stopped)this.observer.status(this.status);}
  dispose(){this.stopped=true;}
  private serialized<T>(work:()=>Promise<T>):Promise<T>{
    const next=this.tail.then(work);
    this.tail=next.then(()=>{},()=>{});
    return next;
  }
  private async storage(work:()=>Promise<SavedGame>,fallback:()=>SavedGame){
    if(this.volatile)return fallback();
    try{return await work();}
    catch(error){
      if(error instanceof QueueCapacityError)throw error;
      // Do not repeatedly switch between an old durable and new volatile
      // queue. The original IDs remain recoverable after a reload.
      this.volatile=true;
      if(!this.stopped)this.observer.warning();
      return fallback();
    }
  }
  private adopt(record:SavedGame,action?:Action){
    if(record.id!==this.record.id)throw Error("Wrong session");
    this.record=record;
    if(!this.stopped)this.observer.view(record.view,action);
  }
  enqueue(action:Action):boolean{
    if(this.stopped||this.stale||this.exhausted||this.blocked||this.view.won||this.status.count>=MAX_QUEUE)return false;
    this.staged++;this.emit();
    void this.serialized(async()=>{
      try{
        const result=await this.storage(()=>this.io.reserve(this.view,action),()=>reserve(this.record,this.view,action));
        this.adopt(result);
      }catch(error){if(!this.stopped)this.observer.error(error,action);}
      finally{this.staged--;this.emit();}
    }).then(()=>this.drain());
    return true;
  }
  retry(){
    if(!this.blocked||this.stale||this.exhausted||this.stopped)return;
    this.blocked=null;this.emit();void this.drain();
  }
  async discardStale():Promise<boolean>{
    if((!this.stale&&!this.exhausted)||this.running||this.staged||this.stopped)return false;
    return this.serialized(async()=>{
      const ids=this.record.queue!.map(a=>a.requestId);
      this.adopt(await this.storage(()=>this.io.discard(this.view,ids),()=>discard(this.record,this.view,ids)));
      this.blocked=null;this.emit();return true;
    });
  }
  private confirm(view:GameView,completed?:string){
    return this.serialized(async()=>{
      if(view.id!==this.record.id)throw Error("Wrong session");
      const record=await this.storage(()=>this.io.confirm(view,completed),()=>reconcile(this.record,view,completed));
      this.record=record;
      return record;
    });
  }
  private async drain(){
    if(this.running||this.blocked||this.stopped||this.stale||this.exhausted)return;
    this.running=true;this.emit();
    try{
      while(!this.stopped&&!this.blocked&&!this.stale&&!this.exhausted){
        // Re-read durable head before every send. This also accounts for
        // another tab's committed response and for locally staged writes.
        await this.confirm(this.view);
        this.adopt(this.record);
        if(this.stopped)return;
        const action=this.record.pending;
        if(!action||this.view.won)break;
        const base=this.view;
        try{
          const response=await this.io.act(base.id,action,base.revision);
          let next:GameView;
          try{next=mergeAction(base,response);}
          catch{next=await this.io.game(base.id);}
          if(next.id!==base.id||(!eventConfirmed(next,action)&&!next.won))throw Error("Unconfirmed action response");
          await this.confirm(next,action.requestId);
          this.adopt(this.record,action);
        }catch(error){
          if(this.stopped)return;
          if(error instanceof ApiError&&error.code==="revision_changed"){
            this.stale=true;this.blocked=action;this.observer.error(error);break;
          }
          if(error instanceof ApiError&&error.code==="session_limit"){
            this.exhausted=true;this.blocked=action;this.observer.error(error);break;
          }
          if(retryable(error)){
            this.blocked=action;this.observer.error(error);break;
          }
          let next=this.view;
          if(error instanceof ApiError&&(error.code==="conflict"||error.code==="game_finished")){
            try{
              next=await this.io.game(base.id);
              if(next.id!==base.id)throw Error("Wrong session");
            }catch(refreshError){this.blocked=action;this.observer.error(refreshError);break;}
          }
          await this.confirm(next,action.requestId);
          this.adopt(this.record,action);
          if(!eventConfirmed(this.view,action)&&!this.view.won)this.observer.error(error,action);
        }
        this.emit();
      }
    }catch(error){
      if(!this.stopped){this.blocked=this.record.pending;this.observer.error(error);}
    }finally{
      this.running=false;this.emit();
      // Enqueues that completed as the previous drain was exiting must
      // not be left stranded. No automatic retry of a blocked head.
      if(!this.stopped&&!this.blocked&&!this.stale&&!this.exhausted&&(this.record.pending||this.staged))void this.drain();
    }
  }
}
