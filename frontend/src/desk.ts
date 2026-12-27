/** 练习状态、修订草稿、队列续接和安全退出。
 * @author why
 */
import {computed,reactive,ref} from 'vue'
import {api,ApiError,native} from './api'
import {protectDraft} from './studyDrafts'
import {createSpeech} from './speech'
import {createTeacher} from './teacher'
import type {TeacherModelStatus} from './teacher-types'
import {blankSession,copy,emptyProgress,kinds,ratings,needsReview,type Answer,type Attempt,type Bank,type Job,type Question,type Progress,type Session,type Mastery} from './types'

export type PendingWrite<T>={payload:T;uncertain?:T}
export const draftConflict=(error:unknown)=>error instanceof ApiError&&error.status===409&&error.message.startsWith('作答版本冲突')
export const uncertainWrite=(error:unknown)=>error instanceof ApiError&&(!error.responseComplete||(error.status??0)>=500)

// 回执丢失时先重放原请求。请求在途时新输入的内容只能接在已确认的版本之后。
export async function savePending<T extends {revision:number;expected_revision:number},R>(
  entry:PendingWrite<T>,write:(payload:T)=>Promise<R>,revision:(result:R)=>number
){
  for(;;){
    const sent=entry.uncertain??entry.payload
    let result:R
    try{result=await write(sent)}
    catch(error){entry.uncertain=uncertainWrite(error)?sent:undefined;throw error}
    entry.uncertain=undefined
    if(entry.payload===sent)return result
    const confirmed=revision(result)
    entry.payload={...entry.payload,expected_revision:confirmed,revision:confirmed+1}
  }
}

export function createDesk(){
  const page=ref('home'),reviewMode=ref(false),examMode=ref(false),teacherMode=ref(false),banks=ref<Bank[]>([]),bankId=ref(''),generation=ref(''),dataRoot=ref('')
  let examFlush:()=>Promise<void>=async()=>{}
  const examVerifying=ref(false)
  const bankRevision=ref(0)
  let reviewFlush:()=>Promise<void>=async()=>{}
  let materialsFlush:()=>Promise<void>=async()=>{}
  let readingFlush:()=>Promise<void>=async()=>{}
  const questions=ref<Question[]>([]),progress=reactive<Record<string,Progress>>({}),session=ref<Session>(blankSession(''))
  const attempts=ref<Attempt[]>([]),jobs=ref<Job[]>([]),saveState=ref('已保存'),notice=ref(''),busy=ref(false),aiStatus=ref<any>({phase:'disabled',enabled:false,ready:false})
  const ttsStatus=ref<TeacherModelStatus>({phase:'disabled',enabled:false,ready:false})
  const ai=reactive({enabled:true,auto_apply:false,model:'qwen3:4b'})
  const dialog=ref<{title:string;text:string;confirm:string;danger:boolean;input:boolean;value:string}|null>(null)
  type PendingDraft={generation:string;question_id:string;revision:number;expected_revision:number;answer:Answer;peeked:boolean}
  const unsaved=new Map<string,PendingWrite<PendingDraft>>(),recovered=new WeakSet<PendingDraft>()
  protectDraft('练习作答',()=>unsaved.size?[...unsaved.values()].flatMap(({payload:{answer}})=>
    [answer.text,...Object.values(answer.parts||{}),(answer.choices||[]).join('、')]):undefined)
  const practiceConflict=ref<{id:string;saved?:Progress}|null>(null)
  let resolveDialog:(value:string|boolean|null)=>void=()=>{}
  let timer:ReturnType<typeof setTimeout>|undefined,serial=Promise.resolve(),sessionSerial=Promise.resolve()
  let pendingId='',jobSignature='',loadNumber=0
  const ask=(title:string,text:string,confirm='确认',danger=false,input=false)=>dialog.value?Promise.resolve(null):new Promise<string|boolean|null>(resolve=>{
    dialog.value={title,text,confirm,danger,input,value:''};resolveDialog=resolve
  })
  const closeDialog=(accept:boolean)=>{const d=dialog.value;dialog.value=null;resolveDialog(accept?(d?.input?d.value:true):null)}
  const notify=(text:string)=>{notice.value=text}
  const speech=createSpeech(notify,async signal=>{
    if(dialog.value||signal.aborted)return false
    const confirmation=ask('启用语音识别？','将在本机加载语音识别模型，就绪后直接打开麦克风，开始当前答案框的背诵输入。取消不会加载模型或录音。','启用并开始')
    const ownedDialog=dialog.value
    const cancel=()=>{if(dialog.value===ownedDialog)closeDialog(false)}
    signal.addEventListener('abort',cancel,{once:true})
    try{return !!(await confirmation)}finally{signal.removeEventListener('abort',cancel)}
  })
  const teacher=createTeacher({
    generation:()=>generation.value,bankId:()=>bankId.value,notify,saveState:value=>{saveState.value=value},
    models:()=>({speech:speech.model,ai:aiStatus.value,tts:ttsStatus.value}),
    updateModels:(voice,judge,reading)=>{Object.assign(speech.model,voice);aiStatus.value=judge;ttsStatus.value=reading},
    confirm:async(signal,text)=>{
      if(signal.aborted||dialog.value)return false
      const pending=ask('准备背诵教师',text,'启用并开始'),owned=dialog.value
      const cancel=()=>{if(dialog.value===owned)closeDialog(false)}
      signal.addEventListener('abort',cancel,{once:true})
      try{return !!(await pending)}finally{signal.removeEventListener('abort',cancel)}
    },
    prepare:async()=>{
      await speech.stop();await examFlush();await reviewFlush();await flush();await saveSession()
      const exams=await api('/exams?bank_id='+encodeURIComponent(bankId.value))
      if(exams.active_id)throw new Error('当前有进行中的考试，请先完成考试，再开始背诵教师。')
    }
  })
  const safe=async(fn:()=>Promise<unknown>)=>{
    try{return await fn()}catch(e){
      // 冲突卡片会同时展示两份作答和处理选项。全局通知会在核对成功后、甚至换题后继续显示。
      if(!draftConflict(e))notify(e instanceof Error?e.message:String(e))
      return null
    }
  }
  // 用户状态变更期间锁定界面；后台自动草稿保存不会锁定输入。
  const run=async(fn:()=>Promise<unknown>)=>{if(busy.value)return null;busy.value=true;try{return await safe(fn)}finally{busy.value=false}}
  const current=computed(()=>questions.value.find(q=>q.id===session.value.queue[session.value.index]))
  const record=computed(()=>current.value?progress[current.value.id]||emptyProgress():emptyProgress())
  const latest=computed(()=>attempts.value.find(a=>a.id===record.value.last_id))
  const chapters=computed(()=>Array.from(new Set(questions.value.filter(q=>!q.archived).map(q=>q.chapter))))
  const availableKinds=computed(()=>{const present=new Set(questions.value.filter(q=>!q.archived).map(q=>q.question_type));return Object.fromEntries(Object.entries(kinds).filter(([key])=>present.has(key as Question['question_type'])))})
  const rangeQuestions=computed(()=>questions.value.filter(q=>!q.archived&&(!session.value.chapters.length||session.value.chapters.includes(q.chapter))&&(session.value.priority==='all'||q.tags.includes(session.value.priority))&&(session.value.question_type==='all'||q.question_type===session.value.question_type)))
  const stats=computed(()=>{const rows=rangeQuestions.value.map(q=>progress[q.id]||emptyProgress());const answered=rows.filter(r=>r.last_id).length;return {total:rows.length,answered,unanswered:rows.length-answered,weak:rows.filter(r=>needsReview(r.mastery)).length,pending:rows.filter(r=>r.last_id&&!r.mastery).length}})
  const activeJobs=computed(()=>jobs.value.filter(j=>['queued','running'].includes(j.status)))
  const status=(id:string)=>{const r=progress[id];if(r?.mastery)return ratings[r.mastery];return !r?.last_id?(r?.draft.text||r?.draft.choices.length||Object.values(r?.draft.parts||{}).some(v=>v.trim())?'有草稿':'未作答'):'待自评'}

  async function init(){
    const data=await api('/bootstrap')
    if(generation.value&&generation.value!==data.generation&&unsaved.size)throw new Error('数据已切换，原来的练习草稿仍留在本页，请先核对。')
    if(generation.value&&generation.value!==data.generation||bankId.value!==data.selected_bank)teacher.reset()
    banks.value=data.banks;generation.value=data.generation;dataRoot.value=data.data_root;Object.assign(ai,data.ai,{auto_apply:false})
    if(data.notice)notice.value=data.notice
    bankId.value=data.selected_bank
    try{await loadBank()}
    catch(error){
      // 题库尚未读全时不能把旧会话写进刚切换的库。
      bankId.value='';session.value=blankSession('');questions.value=[];attempts.value=[]
      throw error
    }
    await safe(()=>poll(true))
    void safe(async()=>{aiStatus.value=await api('/ai/status')})
  }
  async function refreshBankMetadata(){
    const data=await api('/bootstrap')
    if(data.generation!==generation.value)throw new Error('数据已恢复，请重新载入工作台后再整理资料。')
    banks.value=data.banks
  }
  function mergeProgress(values:Record<string,Progress>){
    for(const [id,p] of Object.entries(values)){
      if(!unsaved.has(id)&&(!progress[id]||p.revision>=progress[id].revision))progress[id]=p
    }
  }
  async function loadBank(keepSession=false){
    const bank=bankId.value,gen=generation.value,number=++loadNumber
    if(!bank){
      questions.value=[]
      for(const id of Object.keys(progress))delete progress[id]
      session.value=blankSession('')
      attempts.value=[]
      return
    }
    const [data,history]=await Promise.all([api('/banks/'+bank),api<Attempt[]>('/attempts?bank_id='+bank)])
    if(bank!==bankId.value||gen!==generation.value||number!==loadNumber)return
    questions.value=data.questions
    if(!keepSession){
      for(const id of Object.keys(progress))if(!unsaved.has(id))delete progress[id]
      session.value=data.session||blankSession(bank)
      if(!data.session)session.value.queue=questions.value.filter(q=>!q.archived).map(q=>q.id)
    }
    mergeProgress(data.progress);attempts.value=history
    // 修复旧版保存的不存在题型；有效的续练队列和当前位置保持原样。
    if(session.value.question_type!=='all'&&!Object.hasOwn(availableKinds.value,session.value.question_type)){
      session.value.question_type='all'
      const ids=new Set(questions.value.map(q=>q.id))
      if(session.value.queue.length&&session.value.queue.every(id=>ids.has(id)))await saveSession()
      else await buildQueue()
    }
    if(!keepSession)bankRevision.value++
  }
  async function saveSession(){
    if(!session.value.bank_id||session.value.bank_id!==bankId.value)return
    const payload={generation:generation.value,session:copy(session.value)}
    const task=sessionSerial.catch(()=>{}).then(async()=>{await api('/sessions',payload)})
    sessionSerial=task;await task
  }
  /**
   * 切换题库前保存阅读、笔记和练习状态，保存失败时保留当前工作区。
   * @param id 目标题库标识
   * @return 全部保存完成并切换后的异步结果
   * @author why
   * @date 2026/10/26
   */
  async function switchBank(id:string){
    await readingFlush()
    await materialsFlush()
    await teacher.pauseAndFlush();await speech.stop()
    await examFlush();await reviewFlush();await flush();await saveSession();bankId.value=id;teacher.reset();await loadBank();await saveSession();pendingId=''
  }
  function queueDraft(id:string,r:Progress){
    const entry=unsaved.get(id),base=entry?.payload.expected_revision??r.revision
    const payload={generation:generation.value,question_id:id,expected_revision:base,revision:base+1,answer:copy(r.draft),peeked:r.peeked}
    if(entry)entry.payload=payload
    else unsaved.set(id,{payload})
    pendingId=''
  }
  function edit(answer:Answer,peeked=record.value.peeked,fromSpeech=false){
    if(busy.value&&!fromSpeech)return
    const q=current.value;if(!q)return
    const r=copy(progress[q.id]||emptyProgress())
    r.draft=copy(answer);r.peeked=peeked;r.editing=true;progress[q.id]=r
    queueDraft(q.id,r)
    if(practiceConflict.value)return
    saveState.value='正在保存…'
    if(timer)clearTimeout(timer)
    timer=setTimeout(()=>void safe(flush),300)
  }
  async function flush(){
    if(timer)clearTimeout(timer)
    const task=serial.catch(()=>{}).then(async()=>{
      if(practiceConflict.value)throw new Error('请先核对练习中的两份作答，本页输入仍保留。')
      for(const [id,entry] of unsaved){
        if(generation.value!==entry.payload.generation)throw new Error('数据已切换，旧草稿无法写入当前题库。')
        try{
          const result=await savePending(entry,payload=>api<Progress>('/drafts',payload),saved=>saved.revision)
          if(generation.value!==entry.payload.generation||unsaved.get(id)!==entry)continue
          progress[id]={...progress[id],...result}
          unsaved.delete(id)
          saveState.value=unsaved.size?'正在保存…':'已保存'
        }catch(error){
          if(draftConflict(error)){await readPracticeConflict(id);throw error}
          saveState.value='保存失败'
          const payload=entry.payload
          if(uncertainWrite(error))try{
            await native('save_recovery',{draft:payload})
            // 旧请求结果不明且又有新输入时，单靠最新日志无法确定可安全接写的版本。
            if(entry.uncertain===payload){
              recovered.add(payload)
              if(entry.payload===payload)saveState.value='已写入恢复日志，等待恢复'
            }
          }catch{}
          throw error
        }
      }
    })
    serial=task;await task
  }
  async function readPracticeConflict(id:string){
    const bank=bankId.value,gen=generation.value
    practiceConflict.value={id};saveState.value='作答有冲突'
    const data=await api('/banks/'+bank)
    if(gen!==generation.value||bank!==bankId.value||practiceConflict.value?.id!==id)return
    if(!data.questions.some((q:Question)=>q.id===id))throw new Error('本题已移除，请先复制保留本页作答。')
    practiceConflict.value.saved=data.progress[id]||emptyProgress()
  }
  async function resolvePracticeConflict(keepLocal:boolean){
    const conflict=practiceConflict.value
    if(!conflict||!conflict.saved||conflict.id!==current.value?.id)return
    await speech.stop()
    const {id,saved}=conflict
    if(!await ask(keepLocal?'保存本页作答':'采用已存作答',keepLocal?'用本页内容替换已存草稿，已提交的历史记录保留。':'本页尚未保存的输入将被替换。',keepLocal?'保存本页作答':'采用已存作答',true))return
    if(practiceConflict.value!==conflict||id!==current.value?.id)return
    if(!keepLocal){
      const history=await api<Attempt[]>('/attempts?bank_id='+bankId.value)
      attempts.value=history
      progress[id]=saved;unsaved.delete(id);pendingId='';practiceConflict.value=null;saveState.value='已保存'
      return
    }
    const local=copy(progress[id])
    progress[id]={...saved,draft:local.draft,peeked:local.peeked||saved.peeked,editing:true}
    unsaved.delete(id);queueDraft(id,progress[id]);practiceConflict.value=null
    await flush()
  }
  async function jump(index:number){
    await speech.stop()
    if(index<0||index>=session.value.queue.length)return
    await flush();session.value.index=index;session.value.completed=false;pendingId='';await saveSession()
  }
  async function next(offset=1){
    await speech.stop()
    if(session.value.completed){if(offset<0)await jump(session.value.index);return}
    const target=session.value.index+offset;if(target<0)return
    await flush()
    if(target>=session.value.queue.length){session.value.completed=true;await saveSession()}else await jump(target)
  }
  async function submit(){
    await speech.stop()
    const question=current.value;if(!question||session.value.completed)return
    await flush()
    const r=copy(progress[question.id]||emptyProgress());if(!r.editing)return
    pendingId||=crypto.randomUUID()
    const revision=Math.max(r.revision,r.committed_revision+1)
    let result:Attempt
    try{result=await api<Attempt>('/attempts',{generation:generation.value,question_id:question.id,expected_revision:r.revision,revision,answer:r.draft,peeked:r.peeked,submission_id:pendingId})}
    catch(error){
      if(draftConflict(error)){queueDraft(question.id,r);await readPracticeConflict(question.id)}
      throw error
    }
    if(!session.value.round_submitted.includes(question.id))session.value.round_submitted.push(question.id)
    await saveSession();await loadBank(true);pendingId='';saveState.value='已保存'
    if(result.review_notice)notify(result.review_notice)
    await poll()
  }
  async function rateAndNext(mastery:Mastery){
    const attempt=latest.value
    if(!attempt||record.value.editing||session.value.completed)return false
    const bank=bankId.value,gen=generation.value,index=session.value.index
    await api('/attempts/'+attempt.id+'/rating',{generation:gen,mastery})
    try{
      await refreshProgress()
      if(bank!==bankId.value||gen!==generation.value||latest.value?.id!==attempt.id||index!==session.value.index)return false
      const target=copy(session.value)
      if(index+1>=target.queue.length)target.completed=true
      else target.index=index+1
      // 评分已保存；下一题的位置也确认落盘后才切换界面。
      const task=sessionSerial.catch(()=>{}).then(async()=>{await api('/sessions',{generation:gen,session:target})})
      sessionSerial=task;await task
      if(bank!==bankId.value||gen!==generation.value)return false
      session.value=target;pendingId=''
      return true
    }catch(error){throw new Error('自评已保存，暂未切换下一题。'+(error instanceof Error?error.message:'请稍后重试。'))}
  }
  async function refreshProgress(){
    const bank=bankId.value,gen=generation.value,number=loadNumber
    if(!bank)return
    const [data,history]=await Promise.all([api('/banks/'+bank),api<Attempt[]>('/attempts?bank_id='+bank)])
    if(bank!==bankId.value||gen!==generation.value||number!==loadNumber)return
    mergeProgress(data.progress);attempts.value=history
  }
  let lastIdlePoll=0
  async function poll(force=false){
    if(!force){
      if(typeof document!=='undefined'&&document.hidden)return
      const modelsActive=aiStatus.value?.phase!=='disabled'||ttsStatus.value?.phase!=='disabled'||speech.model.phase!=='disabled'
      const busyWork=activeJobs.value.length>0||modelsActive
      if(!busyWork){
        if(!['practice','imports'].includes(page.value))return
        if(Date.now()-lastIdlePoll<15000)return
      }
    }
    lastIdlePoll=Date.now()
    const gen=generation.value,[result,modelStatus,readingStatus]=await Promise.all([api<Job[]>('/jobs'),api('/ai/status'),api<TeacherModelStatus>('/tts/status'),speech.refresh().catch(()=>{})])
    if(gen!==generation.value)return
    jobs.value=result
    aiStatus.value=modelStatus;ttsStatus.value=readingStatus
    const signature=JSON.stringify(result.map(j=>[j.id,j.status,j.data.message]))
    if(signature!==jobSignature){jobSignature=signature;await refreshProgress()}
  }
  const hasDraft=(ids:string[])=>ids.some(id=>{const r=progress[id];return r?.editing&&(r.draft.text.trim()||r.draft.choices.length||Object.values(r.draft.parts||{}).some(v=>v.trim()))})
  async function repeat(ids:string[],title='再练本题'){
    await speech.stop()
    await flush()
    if(hasDraft(ids)&&!await ask(title,'范围内有尚未提交的草稿。继续将打开空白答题区，保留已提交历史。','清空草稿并重练'))return false
    await api('/repeat',{generation:generation.value,ids});await loadBank(true);pendingId='';return true
  }
  async function repeatRound(){
    if(await repeat([...session.value.queue],'重练本轮')){
      session.value.index=0;session.value.completed=false;session.value.blind=true
      session.value.round_submitted=[];session.value.prepared_ids=[...session.value.queue];await saveSession()
    }
  }
  async function buildQueue(changes:Partial<Pick<Session,'chapters'|'priority'|'range'|'question_type'|'order'>>={}){
    await speech.stop()
    await flush()
    const next={...copy(session.value),...changes}
    const rows=questions.value.filter(q=>!q.archived&&(!next.chapters.length||next.chapters.includes(q.chapter))&&(next.priority==='all'||q.tags.includes(next.priority))&&(next.question_type==='all'||q.question_type===next.question_type)).filter(q=>{
      const r=progress[q.id]||emptyProgress()
      switch(next.range){
        case 'unanswered':return !r.last_id
        case 'answered':return !!r.last_id
        case 'pending':return !!r.last_id&&!r.mastery
        case 'weak':return needsReview(r.mastery)
        case 'mastered':return r.mastery==='mastered'
        default:return true
      }
    })
    const ids=rows.map(q=>q.id)
    if(!ids.length&&(changes.range==='weak'||changes.range==='pending')){
      notify('没有符合条件的题目，已保留原练习进度。')
      return
    }
    if(next.order==='random')for(let i=ids.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[ids[i],ids[j]]=[ids[j],ids[i]]}
    next.queue=ids;next.index=0;next.completed=false
    next.prepared_ids=[];next.round_submitted=[];next.blind=false
    // 草稿及新范围的位置都保存成功后，才切换显示的队列。
    await sessionSerial.catch(()=>{})
    await api('/sessions',{generation:generation.value,session:next})
    session.value=next;pendingId=''
  }
  async function reshuffle(){
    await speech.stop()
    // 只重排当前队列，草稿与本轮提交状态保留；保存成功后才切换界面。
    await flush()
    if(session.value.queue.length<2)return
    const old=[...session.value.queue],ids=[...old]
    for(let i=ids.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[ids[i],ids[j]]=[ids[j],ids[i]]}
    if(ids.every((id,index)=>id===old[index]))ids.push(ids.shift()!)
    const next={...copy(session.value),queue:ids,index:0,completed:false,order:'random' as const}
    await sessionSerial.catch(()=>{})
    await api('/sessions',{generation:generation.value,session:next})
    session.value=next;pendingId=''
    notify('本轮顺序已重新打乱，从第一题开始；草稿和作答记录已保留。')
  }
  async function weakRound(){
    const ids=rangeQuestions.value.filter(q=>needsReview(progress[q.id]?.mastery)).map(q=>q.id)
    if(!ids.length){notify('当前范围没有待巩固题，已保留原练习进度。');return}
    if(!await repeat(ids,'盲答待巩固题'))return
    await buildQueue({range:'weak'});session.value.blind=true;await saveSession()
  }
  async function repeatChapter(chapter:string){
    const ids=questions.value.filter(q=>q.chapter===chapter&&!q.archived).map(q=>q.id)
    if(await repeat(ids,'重练 '+chapter)){
      session.value.chapters=[chapter];session.value.priority='all';session.value.range='all';session.value.question_type='all'
      await buildQueue();session.value.blind=true;await saveSession()
    }
  }
  async function peek(){
    await speech.stop()
    const q=current.value;if(!q)return
    const r=copy(record.value);r.peeked=true;progress[q.id]=r
    queueDraft(q.id,r)
    await flush()
  }
  async function clear(ids:string[],label:string){
    await speech.stop()
    await flush();if(!ids.length)return
    if(!await ask('清除记录：'+label,'将清除 '+ids.length+' 题的草稿、作答历史、评价及累计次数。题目仍保留。','继续确认',true))return
    if(!await ask('再次确认清除','确定清除“'+label+'”共 '+ids.length+' 题的记录？执行前会自动创建本机完整备份。','确认清除',true))return
    await api('/clear',{generation:generation.value,ids});await loadBank();pendingId=''
    notify('指定范围的作答记录已清除，其他记录保留。')
  }
  async function close(){
    await readingFlush()
    await materialsFlush()
    await teacher.pauseAndFlush();await speech.stop()
    try{await examFlush();await reviewFlush();await flush();await saveSession()}catch(error){
      if(saveState.value.includes('保存失败')||saveState.value==='作答有冲突'||saveState.value==='本页有未入卷草稿')throw error
      const entries=[...unsaved.values()]
      if(!practiceConflict.value&&entries.length&&entries.every(p=>recovered.has(p.payload))){
        if(!await ask('草稿已写入恢复日志','数据库暂不可用，草稿已保存到本机恢复日志。下次打开核对修订号后恢复。是否退出？','保留恢复日志并退出'))return
        try{await api('/shutdown',{})}catch{}
        await native('finish_exit');return
      }
      // 后台退出而没有新草稿时，仍允许用户明确关闭窗口。
      if(!entries.length&&!await api('/health').catch(()=>null)){
        await native('finish_exit');return
      }
      throw error
    }
    if(activeJobs.value.length&&!await ask('还有后台任务','当前有 '+activeJobs.value.length+' 个解析或评阅任务。可取消任务并退出；导入任务下次可继续。','取消任务并退出'))return
    await api('/shutdown',{});await native('finish_exit')
  }
  return {examVerifying,practiceConflict,readPracticeConflict,resolvePracticeConflict,speech,teacher,ttsStatus,page,reviewMode,examMode,teacherMode,bankRevision,banks,bankId,generation,dataRoot,questions,progress,session,attempts,jobs,saveState,notice,busy,aiStatus,ai,dialog,ask,closeDialog,notify,run,safe,current,record,latest,chapters,availableKinds,rangeQuestions,stats,activeJobs,status,init,refreshBankMetadata,loadBank,saveSession,switchBank,edit,flush,jump,next,submit,rateAndNext,refreshProgress,poll,repeat,repeatRound,buildQueue,reshuffle,weakRound,repeatChapter,peek,clear,close,get examFlush(){return examFlush},set examFlush(value:()=>Promise<void>){examFlush=value},get reviewFlush(){return reviewFlush},set reviewFlush(value:()=>Promise<void>){reviewFlush=value},get materialsFlush(){return materialsFlush},set materialsFlush(value:()=>Promise<void>){materialsFlush=value},get readingFlush(){return readingFlush},set readingFlush(value:()=>Promise<void>){readingFlush=value}}
}
export type Desk=ReturnType<typeof createDesk>
