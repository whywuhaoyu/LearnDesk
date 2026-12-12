/** 教师页面的独立保存链和会话租约；迟到响应不能覆盖后续轮次。 */
import {computed,ref} from 'vue'
import {api,native} from './api'
import type {TeacherConfig,TeacherDetail,TeacherModelStatus,TeacherPreview,TeacherRounds,TeacherRound} from './teacher-types'

async function request<T>(path:string,body?:unknown,timeout=15000):Promise<T>{
  const cancellation=new AbortController(),timer=setTimeout(()=>cancellation.abort(),timeout)
  try{return await api<T>(path,body,cancellation.signal)}
  catch(error){if(cancellation.signal.aborted)throw new Error('教师会话连接超时，已停止等待。请核对当前文字后重试；页面失联时后台会自动暂停。');throw error}
  finally{clearTimeout(timer)}
}

interface TeacherOptions {
  generation:()=>string;bankId:()=>string
  confirm:(signal:AbortSignal,text:string)=>Promise<boolean>
  notify:(text:string)=>void;saveState:(text:string)=>void
  models:()=>{speech:TeacherModelStatus;ai:TeacherModelStatus;tts:TeacherModelStatus}
  updateModels:(speech:TeacherModelStatus,ai:TeacherModelStatus,tts:TeacherModelStatus)=>void
  prepare:()=>Promise<void>
}
export function createTeacher(options:TeacherOptions){
  const detail=ref<TeacherDetail|null>(null),rounds=ref<TeacherRound[]>([]),loading=ref(false),working=ref(false),pausing=ref(false),preparing=ref(false),message=ref('')
  const round=computed(()=>detail.value?.round),current=computed(()=>detail.value?.items.find(item=>item.id===detail.value?.current_item_id))
  const active=computed(()=>round.value?.status==='active'),finished=computed(()=>['completed','finished'].includes(round.value?.status||''))
  let context='',intent=0,selectionIntent=0,responseNumber=0,acceptedNumber=0,polling=false,saveTimer:ReturnType<typeof setTimeout>|undefined
  let serial:Promise<void>=Promise.resolve(),cancellation:AbortController|undefined,actionFlight:Promise<void>|undefined,pauseFlight:Promise<void>|undefined
  let submissionKey='',submissionId=''
  type Draft={generation:string;round_id:string;item_id:string;answer_epoch:number;revision:number;text:string}
  const pending=new Map<string,Draft>()
  const requestContext=()=>options.generation()+':'+options.bankId()
  function accept(result:TeacherDetail,number:number){
    if(number<acceptedNumber||result.generation!==options.generation()||result.round.bank_id!==options.bankId())return
    if(detail.value&&result.round.id!==detail.value.round.id)return
    acceptedNumber=number
    for(const item of result.items){
      // 已保存的本地修订也不能被更早取到的轮询快照回退。
      const saved=detail.value?.items.find(value=>value.id===item.id&&value.answer_epoch===item.answer_epoch)
      if(saved&&saved.revision>item.revision){item.draft=saved.draft;item.revision=saved.revision}
      const local=pending.get(item.id)
      if(local&&local.generation===result.generation&&local.round_id===result.round.id&&local.answer_epoch===item.answer_epoch&&local.revision>=item.revision){item.draft=local.text;item.revision=local.revision}
    }
    detail.value=result
  }
  async function load(){
    const key=requestContext();loading.value=true
    if(context!==key){cancelPreparation();selectionIntent++;detail.value=null;rounds.value=[];context=key}
    try{const result=await request<TeacherRounds>('/teacher/rounds?bank_id='+encodeURIComponent(options.bankId()));if(key!==requestContext())return;rounds.value=result.rounds}
    finally{loading.value=false}
  }
  async function preview(config:TeacherConfig){return request<TeacherPreview>('/teacher/preview',config)}
  async function open(id:string){
    const token=++selectionIntent,key=requestContext()
    await pauseAndFlush()
    if(token!==selectionIntent||key!==requestContext())return
    const result=await request<TeacherDetail>('/teacher/rounds/'+encodeURIComponent(id))
    if(token!==selectionIntent||key!==requestContext())return
    detail.value=null;accept(result,++responseNumber);message.value=''
    return round.value?.id===id?id:undefined
  }
  async function create(config:TeacherConfig){
    const token=++selectionIntent,key=requestContext()
    await pauseAndFlush()
    if(token!==selectionIntent||key!==requestContext())return
    const result=await request<TeacherDetail>('/teacher/rounds',config)
    if(token!==selectionIntent||key!==requestContext())return
    detail.value=null;accept(result,++responseNumber);await load()
    if(token!==selectionIntent||key!==requestContext()||round.value?.id!==result.round.id)return
    message.value='';return result.round.id
  }
  function edit(text:string){
    const item=current.value,r=round.value
    if(!item||!r||r.status!=='paused'||working.value||pausing.value||preparing.value)return
    item.draft=text;item.revision++
    pending.set(item.id,{generation:options.generation(),round_id:r.id,item_id:item.id,answer_epoch:item.answer_epoch,revision:item.revision,text})
    options.saveState('正在保存…');clearTimeout(saveTimer);saveTimer=setTimeout(()=>void flush().catch(error=>options.notify(String(error instanceof Error?error.message:error))),350)
  }
  async function flush(){
    clearTimeout(saveTimer)
    const values=[...pending.values()].map(value=>({...value}))
    const task=serial.catch(()=>{}).then(async()=>{
      for(const value of values){
        try{
          const {round_id,...payload}=value
          await request('/teacher/rounds/'+round_id+'/draft',payload)
          const latest=pending.get(value.item_id)
          if(latest?.generation===value.generation&&latest.round_id===value.round_id&&latest.answer_epoch===value.answer_epoch&&latest.revision===value.revision)pending.delete(value.item_id)
          options.saveState(pending.size?'正在保存…':'已保存')
        }catch(error){
          options.saveState('保存失败')
          if(window.__TAURI__)await native('save_recovery',{draft:{...value,kind:'teacher'}}).catch(()=>{})
          throw error
        }
      }
    })
    serial=task;await task
  }
  function cancelPreparation(){intent++;cancellation?.abort();cancellation=undefined;preparing.value=false}
  async function call(action:string,extra:Record<string,unknown>={}){
    const id=round.value?.id;if(!id)return
    const number=++responseNumber,result=await request<TeacherDetail>('/teacher/rounds/'+id+'/'+action,{generation:options.generation(),...extra})
    if(detail.value?.round.id===id)accept(result,number)
  }
  async function pauseAndFlush(){
    cancelPreparation()
    if(pauseFlight)return pauseFlight
    pausing.value=true
    pauseFlight=(async()=>{
      await flush()
      // 已发送的开始/提交请求先收束，再暂停，避免晚到的开始请求重新打开麦克风。
      await actionFlight?.catch(()=>{})
      // 暂停由后台等待收音尾字落盘。失败直接抛出，调用方不得继续切页或退出。
      if(round.value)await call('pause')
      await flush()
    })()
    try{await pauseFlight}finally{pauseFlight=undefined;pausing.value=false}
  }
  async function ensureModels(signal:AbortSignal){
    const [speech,ai,tts]=await Promise.all([request<TeacherModelStatus>('/speech/status'),request<TeacherModelStatus>('/ai/status'),request<TeacherModelStatus>('/tts/status')])
    options.updateModels(speech,ai,tts)
    const labels={speech:'语音识别',ai:'AI 评阅',tts:'语音朗读'},models=options.models()
    const missing=(Object.keys(labels) as (keyof typeof labels)[]).filter(key=>!models[key].ready)
    if(missing.length&&!await options.confirm(signal,'需要启用'+missing.map(key=>labels[key]).join('、')+'。全部就绪后，教师将读题，并在朗读结束后自动打开麦克风。'))return false
    if(signal.aborted)return false
    await Promise.all(missing.filter(key=>!['loading','starting'].includes(models[key].phase)).map(key=>request('/'+key+'/enable',{})))
    const deadline=Date.now()+120000
    while(!signal.aborted){
      const [speech,ai,tts]=await Promise.all([request<TeacherModelStatus>('/speech/status'),request<TeacherModelStatus>('/ai/status'),request<TeacherModelStatus>('/tts/status')])
      options.updateModels(speech,ai,tts)
      if([speech,ai,tts].every(model=>model.ready))return true
      const failed=[speech,ai,tts].find(model=>['failed','stopping'].includes(model.phase))
      if(failed)throw new Error(failed.message||'模型未能就绪，请在模型管理中重试。')
      if(Date.now()>deadline)throw new Error('模型加载仍未完成。可稍后点击继续，不会自动开始收音。')
      await new Promise(resolve=>setTimeout(resolve,500))
    }
    return false
  }
  async function start(){
    if(preparing.value||working.value||pausing.value||!round.value||finished.value)return
    cancelPreparation();const token=intent,id=round.value.id,key=requestContext(),abort=new AbortController();cancellation=abort;preparing.value=true;message.value='正在准备本地模型…'
    let operation:Promise<void>|undefined
    try{
      await flush();await options.prepare()
      if(!await ensureModels(abort.signal)||abort.signal.aborted||token!==intent||id!==round.value?.id||key!==requestContext())return
      operation=call('resume');actionFlight=operation;await operation;message.value=''
    }catch(error){if(!abort.signal.aborted)throw error}
    finally{if(actionFlight===operation)actionFlight=undefined;if(token===intent){preparing.value=false;cancellation=undefined;message.value=''}}
  }
  async function action(name:string,extra:Record<string,unknown>={}){
    if(working.value||pausing.value)return
    cancelPreparation();working.value=true
    let operation:Promise<void>|undefined
    try{await flush();operation=call(name,extra);actionFlight=operation;await operation}finally{if(actionFlight===operation)actionFlight=undefined;working.value=false}
  }
  async function submit(replacesAttemptId?:string,text?:string){
    if(working.value||!current.value)return
    const item=current.value
    const value=text??item.draft,revision=Math.max(1,item.revision+(text===undefined?0:1))
    const key=JSON.stringify([options.generation(),round.value?.id,item.id,item.answer_epoch,revision,value,replacesAttemptId])
    if(key!==submissionKey){submissionKey=key;submissionId=crypto.randomUUID()}
    await action('submit',{item_id:item.id,answer_epoch:item.answer_epoch,revision,text:value,submission_id:submissionId,...(replacesAttemptId?{replaces_attempt_id:replacesAttemptId}:{})})
  }
  async function poll(){
    if(polling||!round.value||context!==requestContext())return
    polling=true;const id=round.value.id,number=++responseNumber
    try{const result=await request<TeacherDetail>('/teacher/rounds/'+id+'/poll',{generation:options.generation()},4000);if(id===round.value?.id){accept(result,number);if(!preparing.value)message.value=''}}
    catch(error){message.value=error instanceof Error?error.message:String(error)}finally{polling=false}
  }
  function reset(){cancelPreparation();selectionIntent++;detail.value=null;rounds.value=[];context='';message.value=''}
  return {detail,rounds,round,current,active,finished,loading,working,pausing,preparing,message,load,preview,open,create,edit,flush,start,action,submit,poll,pauseAndFlush,cancelPreparation,reset}
}
