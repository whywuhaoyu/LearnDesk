/** 本机语音会话：累计文本仅写回启动时绑定的答案。 */
import {reactive} from 'vue'
import {api} from './api'

interface SpeechAnswerLimit {max:number;message:string}
export interface SpeechContext {generation:string;mode:'practice'|'review'|'exam';question_id:string;round_id?:string;exam_id?:string;part_id?:string;answerLimit?:()=>SpeechAnswerLimit}
interface SpeechResult {session_id:string;status:'recording'|'stopping'|'stopped'|'failed';text:string;revision:number;message?:string}
export interface SpeechModelStatus {phase:string;ready:boolean;enabled:boolean;model?:string;message?:string;session_id?:string}
export const speechKey=(context:SpeechContext)=>JSON.stringify([context.generation,context.mode,context.round_id||'',context.exam_id||'',context.question_id,context.part_id||''])
// 与后端 Answer 的 Python len 校验一致，按 Unicode 字符计数，换行也占容量。
export function speechAnswerLimit(partId='',parts:Record<string,string>={}):SpeechAnswerLimit{
  if(!partId)return {max:60000,message:'答案最多 60000 字（含换行）。'}
  const otherLength=Object.entries(parts).reduce((total,[id,text])=>total+(id===partId?0:Array.from(text).length),0)
  const totalRemaining=60000-otherLength
  return totalRemaining<20000?{max:Math.max(0,totalRemaining),message:'案例全部小问合计最多 60000 字（含换行）。'}:{max:20000,message:'案例每个小问最多 20000 字（含换行）。'}
}
const bounded=<T>(work:Promise<T>,message:string,timeout=5000)=>new Promise<T>((resolve,reject)=>{
  const timer=setTimeout(()=>reject(new Error(message)),timeout)
  work.then(value=>{clearTimeout(timer);resolve(value)},error=>{clearTimeout(timer);reject(error)})
})

export function createSpeech(notify:(message:string)=>void,confirmEnable:(signal:AbortSignal)=>Promise<boolean>){
  const model=reactive<SpeechModelStatus>({phase:'disabled',ready:false,enabled:false})
  const state=reactive({key:'',sessionId:'',status:'idle',seconds:0,message:'',modelChanging:false})
  let epoch=0,timer:ReturnType<typeof setTimeout>|undefined,startPromise:Promise<SpeechResult>|undefined,stopPromise:Promise<void>|undefined
  let preparation:AbortController|undefined
  let target:{base:string;baseLength:number;last:string;limit:()=>SpeechAnswerLimit;write:(text:string)=>void;valid:()=>boolean;revision:number;started:number}|undefined
  function clear(){clearTimeout(timer);preparation?.abort();preparation=undefined;state.key='';state.sessionId='';state.status='idle';target=undefined;startPromise=undefined}
  function matches(context:SpeechContext){return !!state.key&&state.key===speechKey(context)}
  function accept(result:SpeechResult,token:number){
    if(token!==epoch||!target||result.session_id!==state.sessionId||!target.valid())return
    if(result.revision<target.revision)return
    target.revision=result.revision
    const characters=Array.from(result.text||''),separator=target.base&&!/\s$/.test(target.base)?'\n':''
    const limit=target.limit(),available=Math.max(0,limit.max-target.baseLength-separator.length)
    const text=characters.slice(0,available).join('')
    const answer=target.base+(text?separator+text:'')
    if(answer!==target.last){target.last=answer;target.write(answer)}
    state.seconds=Math.floor((Date.now()-target.started)/1000)
    if(result.message)state.message=result.message
    if(!available||characters.length>=available){
      // 不等待当前 stop：立即作废会话，保留可保存内容，避免停止尾帧再次回写或互相等待。
      void stop(true)
      state.message=limit.message+'已保留可容纳的文字并停止录音，请精简后继续。'
      notify(state.message)
    }
  }
  function schedule(token:number){timer=setTimeout(()=>void poll(token),500)}
  async function poll(token:number){
    if(token!==epoch||!state.sessionId||state.status!=='recording')return
    if(!target?.valid()){await stop(true);return}
    const id=state.sessionId
    try{
      const result=await bounded(api<SpeechResult>('/speech/poll',{session_id:id}),'语音连接超时，已保留收到的文字。')
      if(token!==epoch||state.status!=='recording')return
      accept(result,token)
      if(token!==epoch)return
      if(result.status==='stopped'||result.status==='failed'){
        const message=result.message||(result.status==='failed'?'语音识别失败，已保留收到的文字。':'录音已结束。')
        epoch++;clear();state.message=message;notify(message);return
      }
      schedule(token)
    }catch(error){
      if(token!==epoch||state.status!=='recording')return
      const message=error instanceof Error?error.message:'语音识别中断，已保留收到的文字。'
      epoch++;clear();state.message=message;notify(message)
      void api('/speech/stop',{session_id:id}).catch(()=>{})
    }
  }
  async function start(context:SpeechContext,base:string,write:(text:string)=>void,valid:()=>boolean){
    if(state.key)return
    if(state.modelChanging||model.phase==='stopping'){notify('语音识别正在切换状态，请完成后再开始背诵。');return}
    const {answerLimit,...requestContext}=context
    const limit=answerLimit||(()=>speechAnswerLimit(context.part_id)),baseLength=Array.from(base).length
    const capacity=limit(),separatorLength=base&&!/\s$/.test(base)?1:0
    if(baseLength+separatorLength>=capacity.max){notify(capacity.message+'当前答案已无可追加空间，请精简后再背诵。');return}
    const token=++epoch
    const cancellation=new AbortController()
    preparation=cancellation
    state.key=speechKey(context);state.status=model.enabled?'loading':'confirming';state.seconds=0
    state.message=model.enabled?'正在准备语音识别…':'等待确认启用语音识别。'
    target={base,baseLength,last:base,limit,write,valid,revision:-1,started:0}
    try{
      if(!model.enabled){
        const confirmed=await confirmEnable(cancellation.signal)
        if(token!==epoch)return
        if(!confirmed){epoch++;clear();state.message='已取消，本次未加载模型或开始录音。';return}
      }
      if(!valid()){await stop(true);return}
      if(state.modelChanging||model.phase==='stopping')throw new Error('语音识别正在停用或切换，本次背诵未开始。')
      const loadingDeadline=Date.now()+30000
      state.status='loading';state.message='正在加载语音模型，就绪后开始本次背诵；可以取消等待。'
      if(!model.enabled){
        const loaded=await bounded(api<SpeechModelStatus>('/speech/enable',{}),'启用语音识别请求超时，本次未开始录音。')
        if(token!==epoch)return
        Object.assign(model,loaded)
      }
      while(!model.ready){
        if(token!==epoch)return
        if(!valid()){await stop(true);return}
        if(model.phase==='failed')throw new Error(model.message||'语音模型加载失败，本次未开始录音。')
        if(!model.enabled||model.phase==='stopping')throw new Error(model.message||'语音识别已停用，本次未开始录音。')
        const remaining=loadingDeadline-Date.now()
        if(remaining<=0)throw new Error('等待语音模型超过 30 秒，本次未开始录音。可在模型管理中查看状态后重新开始。')
        const loaded=await bounded(api<SpeechModelStatus>('/speech/status'),'读取语音模型状态超时，本次未开始录音。',Math.min(5000,remaining))
        if(token!==epoch)return
        Object.assign(model,loaded)
        if(!model.ready)await new Promise(resolve=>setTimeout(resolve,Math.min(500,Math.max(0,loadingDeadline-Date.now()))))
      }
      if(token!==epoch)return
      if(!valid()){await stop(true);return}
      if(Date.now()>=loadingDeadline)throw new Error('等待语音模型超过 30 秒，本次未开始录音。请确认模型就绪后重新开始。')
      if(state.modelChanging||model.phase==='stopping'||!model.enabled)throw new Error('语音识别正在停用或切换，本次背诵未开始。')
      const readyCapacity=limit()
      if(baseLength+separatorLength>=readyCapacity.max)throw new Error(readyCapacity.message+'当前答案已无可追加空间，请精简后再背诵。')
      preparation=undefined
      state.status='starting';state.message='正在打开麦克风…'
      if(target)target.started=Date.now()
      const request=api<SpeechResult>('/speech/start',{...requestContext,round_id:context.round_id||'',exam_id:context.exam_id||'',part_id:context.part_id||''})
      startPromise=request
      // 开始请求超时后若才返回会话，只关闭该会话，绝不回写迟到文字。
      void request.then(result=>{if(token!==epoch)void api('/speech/stop',{session_id:result.session_id}).catch(()=>{})}).catch(()=>{})
      const result=await bounded(request,'打开麦克风超时，请检查设备后重试。')
      if(token!==epoch)return
      state.sessionId=result.session_id
      if(state.status==='stopping')return
      if(!valid()){await stop(true);return}
      accept(result,token)
      if(token!==epoch)return
      if(result.status==='failed'||result.status==='stopped')throw new Error(result.message||'麦克风未能开始录音。')
      state.status='recording';state.message='正在识别，停止后可修改文字。';schedule(token)
    }catch(error){
      if(token!==epoch)return
      epoch++;clear();state.message=error instanceof Error?error.message:String(error);notify(state.message)
    }
  }
  async function stop(discardTail=false):Promise<void>{
    if(['confirming','loading'].includes(state.status)){
      epoch++;clear();state.message='已取消本次录音等待；已启用的模型可在模型管理中停用。';return
    }
    if(discardTail){
      const id=state.sessionId,request=startPromise
      epoch++;clear();stopPromise=undefined
      if(id)void api('/speech/stop',{session_id:id}).catch(()=>{})
      else if(request)void request.then(result=>api('/speech/stop',{session_id:result.session_id})).catch(()=>{})
      return
    }
    if(stopPromise)return stopPromise
    if(!state.key)return
    const token=epoch,request=startPromise,id=state.sessionId
    clearTimeout(timer);state.status='stopping'
    let task!:Promise<void>
    task=(async()=>{
      try{
        const result=await bounded((async()=>{
          const sessionId=id||(await request)?.session_id
          if(!sessionId)return
          let result=await api<SpeechResult>('/speech/stop',{session_id:sessionId})
          while(token===epoch&&result.status!=='stopped'&&result.status!=='failed'){
            state.sessionId=sessionId;accept(result,token)
            if(token!==epoch)return
            await new Promise(resolve=>setTimeout(resolve,100))
            if(token!==epoch)return
            result=await api<SpeechResult>('/speech/poll',{session_id:sessionId})
          }
          return result
        })(),'停止语音超时，已保留收到的文字；末尾可能未识别完整。')
        if(token!==epoch)return
        if(result){state.sessionId=result.session_id;accept(result,token);if(token===epoch&&result.status==='failed'&&result.message)notify(result.message)}
      }catch(error){if(token===epoch)notify(error instanceof Error?error.message:String(error))}
      finally{if(token===epoch){epoch++;clear()}if(stopPromise===task)stopPromise=undefined}
    })()
    stopPromise=task
    return task
  }
  async function refresh(){Object.assign(model,await api<SpeechModelStatus>('/speech/status'))}
  return {model,state,matches,start,stop,refresh}
}
