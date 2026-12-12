<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {computed,nextTick,onMounted,onUnmounted,ref,watch,type UnwrapNestedRefs} from 'vue'
import {Clock,Shuffle,Flag,ChevronLeft,ChevronRight,History,Check,RotateCcw,LayoutGrid,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {answerText,copy,date,emptyAnswer,kinds,ratings,needsReview,subjective,type Answer,type Kind,type Mastery} from '../types'
import type {Desk} from '../desk'
import type {ExamCatalog,ExamConfig,ExamItem,ExamReport,ExamRound,ExamSyncPreview} from '../exam-types'
import AssetPreview from './AssetPreview.vue'
import MasteryPicker from './MasteryPicker.vue'
import SpeechInput from './SpeechInput.vue'
import {speechAnswerLimit,type SpeechContext} from '../speech'
import '../exam.css'

const props=defineProps<{d:UnwrapNestedRefs<Desk>}>(),d=props.d
const config=ref<ExamConfig>({bank_id:d.bankId,chapter_mode:'manual',chapters:[],chapter_count:1,question_types:[],count:10,distribution:'balanced',timing:{typing_speed:40,essay_characters:2000,multiplier:1}})
const rounds=ref<ExamRound[]>([]),round=ref<ExamRound|null>(null),report=ref<ExamReport|null>(null)
const activeId=ref<string|null>(null),activeBank=ref<string|null>(null),chapterQuery=ref(''),historyOpen=ref(false),ready=ref(false)
const selected=ref<string[]>([]),filter=ref('all'),reviewedId=ref(''),syncPreview=ref<ExamSyncPreview|null>(null),recoveryText=ref('')
const clock=ref(Date.now()),offset=ref(0),saving=ref('已保存'),ending=ref(false),countTouched=ref(false)
const answerCardOpen=ref(false),cardTrigger=ref<HTMLButtonElement|null>(null)
let answerFocus:HTMLElement|null=null
type DraftPayload={generation:string;question_id:string;revision:number;answer:Answer;flagged:boolean;active_ms:number}
const pending=new Map<string,{examId:string;payload:DraftPayload;userChange:boolean}>()
const draftKey=(examId:string,questionId:string,generation=d.generation)=>JSON.stringify([generation,examId,questionId])
const localDraft=(questionId:string)=>round.value?pending.get(draftKey(round.value.id,questionId))?.payload:undefined
let serial:Promise<void>=Promise.resolve(),tickTimer:ReturnType<typeof setInterval>|undefined,saveTimer:ReturnType<typeof setTimeout>|undefined
let previousTick=performance.now(),lastHeartbeat=performance.now(),lastReportPoll=0,loadVersion=0,alive=true,createId='',autoRetryAt=0
const eligible=computed(()=>d.questions.filter(q=>!q.archived&&config.value.question_types.includes(q.question_type)))
const chapters=computed(()=>Array.from(new Set(eligible.value.map(q=>q.chapter))))
const shownChapters=computed(()=>chapters.value.filter(c=>c.includes(chapterQuery.value)))
const availableCount=computed(()=>eligible.value.filter(q=>config.value.chapter_mode==='random'||config.value.chapters.includes(q.chapter)).length)
const items=computed(()=>round.value?round.value.queue.map(id=>round.value!.items[id]).filter(Boolean):[])
const filled=(a:Answer)=>!!(a.text.trim()||a.choices.length||Object.values(a.parts||{}).some(t=>t.trim()))
const missing=(i:ExamItem)=>!filled(i.answer)||(i.question_snapshot.question_type==='case_analysis'&&i.question_snapshot.parts.some(p=>!i.answer.parts?.[p.id]?.trim()))
const completed=computed(()=>items.value.filter(i=>filled(i.answer)).length)
const current=computed(()=>round.value?.items[round.value.queue[round.value.index]])
const question=computed(()=>current.value?.question_snapshot)
const remaining=computed(()=>round.value?.deadline?Math.max(0,Math.ceil((Date.parse(round.value.deadline)-clock.value-offset.value)/1000)):0)
const editable=computed(()=>round.value?.status==='active'&&remaining.value>0&&!ending.value)
const filtered=computed(()=>items.value.filter(i=>filter.value==='all'||filter.value==='weak'&&needsReview(i.mastery)||filter.value==='missing'&&missing(i)||filter.value==='overtime'&&i.active_ms>i.suggested_seconds*1000||filter.value==='pending'&&subjective(i.question_snapshot.question_type)&&filled(i.answer)&&!i.mastery))
const reviewed=computed(()=>round.value?.items[reviewedId.value]||filtered.value[0])
const job=computed(()=>d.jobs.find(j=>j.id===reviewed.value?.evaluation_job_id))
const duration=(s:number)=>{const seconds=Math.max(0,Math.ceil(s));return (Math.floor(seconds/3600)?Math.floor(seconds/3600)+':':'')+String(Math.floor(seconds/60)%60).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0')}
const percent=(v:number|null)=>v===null?'—':v+'%'
const rating=(v:Mastery|null)=>v?ratings[v]:'待自评'
const statusName=(v:ExamRound)=>({prepared:'待开始',active:'进行中',submitted:'已交卷',abandoned:'已结束'}[v.status])
const charCount=(a:Answer)=>[...a.text+Object.values(a.parts||{}).join('')].filter(c=>/[\p{L}\p{N}]/u.test(c)).length
const objectiveFeedback=(i:ExamItem)=>{
  if(!filled(i.answer))return '未填写'
  if(i.correct)return '回答正确'
  if(i.question_snapshot.question_type!=='multiple_choice')return '回答错误'
  const right=i.question_snapshot.correct,chosen=i.answer.choices
  const missed=right.filter(v=>!chosen.includes(v)),wrong=chosen.filter(v=>!right.includes(v))
  return [missed.length?'漏选：'+missed.join('、'):'',wrong.length?'错选：'+wrong.join('、'):''].filter(Boolean).join('；')
}
function closeCard(restoreFocus=true){if(!answerCardOpen.value)return;answerCardOpen.value=false;if(restoreFocus)void nextTick(()=>{if(answerFocus?.isConnected)answerFocus.focus();else cardTrigger.value?.focus()})}
function toggleCard(){if(answerCardOpen.value)closeCard();else answerCardOpen.value=true}
function rememberAnswerFocus(event:FocusEvent){
  answerFocus=event.target as HTMLElement
  // 长题滚动时，编辑位置避开固定的计时栏和翻题栏。
  const box=answerFocus.getBoundingClientRect(),top=document.querySelector('.exam-clockbar')?.getBoundingClientRect().bottom||0,bottom=document.querySelector('.exam-footer')?.getBoundingClientRect().top||innerHeight
  if(box.top<top+12||box.bottom>bottom-12)answerFocus.scrollIntoView({block:'nearest'})
}

function apply(value:ExamRound){
  offset.value=Date.parse(value.server_time)-Date.now()
  if(value.status==='active'){
    for(const [qid,item] of Object.entries(value.items)){
      if(round.value?.id===value.id)item.active_ms=Math.max(item.active_ms,round.value.items[qid]?.active_ms||0)
    }
    for(const {examId,payload} of pending.values()){
      if(examId!==value.id||payload.generation!==d.generation)continue
      const item=value.items[payload.question_id]
      if(item&&payload.revision>item.revision){const elapsed=item.active_ms;Object.assign(item,copy(payload));item.active_ms=Math.max(elapsed,payload.active_ms)}
    }
  }
  round.value=value
  if(value.status==='submitted'&&Object.values(value.items).some(i=>i.recovery_available))d.notify('考试已封卷，存在未入卷的迟到草稿。可在复盘中查看恢复内容；正式答卷保持不变。')
}
async function load(){
  const version=++loadVersion,bank=d.bankId
  const data=await api<ExamCatalog>('/exams?bank_id='+encodeURIComponent(bank))
  if(version!==loadVersion||!alive)return
  rounds.value=data.rounds;activeId.value=data.active_id;activeBank.value=data.active_bank_id
  round.value=null;report.value=null;selected.value=[];reviewedId.value='';createId=''
  const present=Object.keys(d.availableKinds) as Kind[]
  config.value=data.config?copy(data.config):{bank_id:bank,chapter_mode:'manual',chapters:[],chapter_count:1,question_types:present,count:10,distribution:'balanced',timing:{typing_speed:40,essay_characters:2000,multiplier:1}}
  config.value.question_types=config.value.question_types.filter(k=>present.includes(k))
  if(!data.config){config.value.chapters=[...chapters.value];config.value.count=Math.max(1,Math.min(present.length===1&&present[0]==='essay'?1:10,eligible.value.length))}
  else config.value.chapters=config.value.chapters.filter(c=>chapters.value.includes(c))
  countTouched.value=!!data.config
  const saved=data.active_bank_id===bank?data.active_id:data.rounds.find(r=>r.status==='prepared')?.id
  if(saved){
    const value=await api<ExamRound>('/exams/'+saved)
    if(version!==loadVersion||bank!==d.bankId||!alive)return
    apply(value)
  }
  ready.value=true
}
async function open(id:string){await d.speech.stop();await flush();const version=loadVersion,bank=d.bankId,gen=d.generation;const value=await api<ExamRound>('/exams/'+id);if(version!==loadVersion||bank!==d.bankId||gen!==d.generation||!alive)return;apply(value);historyOpen.value=false;selected.value=[];report.value=null;if(round.value?.status==='submitted')await loadReport()}
async function resume(){if(activeBank.value&&activeBank.value!==d.bankId)await d.switchBank(activeBank.value);else if(activeId.value)await open(activeId.value)}
async function prepare(){
  if(!config.value.question_types.length||config.value.chapter_mode==='manual'&&!config.value.chapters.length)throw new Error('请至少选择一种题型和一个章节')
  createId||=crypto.randomUUID()
  apply(await api<ExamRound>('/exams',{generation:d.generation,request_id:createId,config:config.value}));createId='';report.value=null
}
async function begin(){if(!round.value)return;apply(await api<ExamRound>('/exams/'+round.value.id+'/start',{generation:d.generation}));activeId.value=round.value.id;activeBank.value=round.value.bank_id;previousTick=performance.now()}
function touch(item:ExamItem,quiet=false){
  if(!round.value)return
  item.revision++
  const key=draftKey(round.value.id,item.question_id)
  pending.set(key,{examId:round.value.id,userChange:!quiet||!!pending.get(key)?.userChange,payload:{generation:d.generation,question_id:item.question_id,revision:item.revision,answer:copy(item.answer),flagged:item.flagged,active_ms:Math.floor(item.active_ms)}})
  if(!quiet){saving.value='正在保存…';d.saveState=saving.value}
}
function schedule(){clearTimeout(saveTimer);saveTimer=setTimeout(()=>void d.safe(flush),400)}
function speechContext(part_id=''):SpeechContext{return {generation:d.generation,mode:'exam',exam_id:round.value?.id||'',question_id:question.value?.id||'',part_id,answerLimit:()=>speechAnswerLimit(part_id,current.value?.answer.parts)}}
function edit(text:string,part?:string){if(!editable.value||!current.value||!round.value?.deadline||Date.now()+offset.value>=Date.parse(round.value.deadline))return;if(part)current.value.answer.parts={...current.value.answer.parts,[part]:text};else current.value.answer.text=text;touch(current.value);schedule()}
function choose(id:string){
  if(!editable.value||!current.value||!question.value)return
  const answer=current.value.answer
  answer.choices=question.value.question_type==='multiple_choice'?(answer.choices.includes(id)?answer.choices.filter(v=>v!==id):[...answer.choices,id]):[id]
  touch(current.value);schedule()
}
function flag(){if(current.value&&editable.value){current.value.flagged=!current.value.flagged;touch(current.value);schedule()}}
function noPaste(event:Event){event.preventDefault();d.notify('考试中禁止粘贴或拖入文本，请自行输入。')}
function beforeInput(event:Event){if(['insertFromPaste','insertFromDrop','insertFromYank'].includes((event as InputEvent).inputType))noPaste(event)}
async function flush(){
  clearTimeout(saveTimer)
  const eid=round.value?.id
  if(!eid)return
  if(round.value?.status==='active'&&current.value)touch(current.value,true)
  const task=serial.catch(()=>{}).then(async()=>{
    for(const [key,{examId,payload}] of [...pending]){
      if(payload.generation!==d.generation)continue
      try{
        const result=await api<ExamRound>('/exams/'+examId+'/draft',payload)
        if(pending.get(key)?.payload.revision===payload.revision)pending.delete(key)
        if(round.value?.id===examId)apply(result)
        saving.value=[...pending.values()].some(v=>v.userChange&&v.payload.generation===d.generation)?'正在保存…':'已保存';d.saveState=saving.value
      }catch(error){
        saving.value='考试草稿保存失败';d.saveState=saving.value
        try{await native('save_recovery',{draft:{...payload,kind:'exam',exam_id:examId}});saving.value='已写入本机恢复日志';d.saveState=saving.value}catch{}
        throw error
      }
    }
  })
  serial=task;await task
}
async function jump(index:number){if(!round.value||!editable.value)return;await d.speech.stop();await flush();if(!editable.value)return;apply(await api<ExamRound>('/exams/'+round.value.id+'/position',{generation:d.generation,index}));previousTick=performance.now();closeCard(false);answerFocus=null;await nextTick();document.querySelector('.live-scroller')?.scrollTo(0,0)}
async function finish(timeout=false){
  if(!round.value||ending.value)return
  if(timeout)await d.speech.stop(true)
  else await d.speech.stop()
  if(!round.value||ending.value)return
  timeout=timeout||!remaining.value
  if(!timeout&&!await d.ask('确认交卷',`还有 ${items.value.length-completed.value} 道未填写、${items.value.filter(i=>i.flagged).length} 道待检查。交卷后不能修改答案。`,'交卷'))return
  if(round.value.status!=='active'||ending.value)return
  timeout=timeout||!remaining.value
  ending.value=true
  try{
    try{await flush()}catch(error){
      if(!timeout)throw error
      d.notify('时间已到。最后一份草稿未确认入卷，已保留当前恢复内容；报告按后台已保存答案生成。')
    }
    apply(await api<ExamRound>('/exams/'+round.value.id+'/submit',{generation:d.generation}));activeId.value=null;await loadReport()
  }finally{ending.value=false;autoRetryAt=Date.now()+5000}
}
async function end(){await d.speech.stop();if(!round.value||!await d.ask('结束当前考试','结束后保留已保存作答和用时。已开始的考试将交卷，不能继续补答。','结束并保留记录'))return;await flush();apply(await api<ExamRound>('/exams/'+round.value.id+'/end',{generation:d.generation}));activeId.value=null;if(round.value.status==='submitted')await loadReport();else round.value=null}
async function loadReport(){if(!round.value)return;const id=round.value.id,version=loadVersion,gen=d.generation;const result=await api<ExamReport>('/exams/'+id+'/report');if(alive&&version===loadVersion&&gen===d.generation&&round.value?.id===id){report.value=result;apply(result.exam)}}
async function mark(mastery:Mastery){
  if(!reviewed.value||!round.value)return
  const questionId=reviewed.value.question_id
  await api('/exams/'+round.value.id+'/rating',{generation:d.generation,question_id:questionId,mastery})
  reviewedId.value=questionId
  await loadReport()
}
async function evaluate(){if(!reviewed.value||!round.value)return;const result=await api('/exams/'+round.value.id+'/evaluate',{generation:d.generation,question_id:reviewed.value.question_id});if(result.message)d.notify(result.message);await loadReport()}
function selectFiltered(){selected.value=filtered.value.map(i=>i.question_id)}
async function previewSync(){if(!round.value||!selected.value.length)return;syncPreview.value=await api('/exams/'+round.value.id+'/sync-preview',{generation:d.generation,question_ids:selected.value})}
async function sync(){if(!round.value||!syncPreview.value)return;const result=await api('/exams/'+round.value.id+'/sync',{generation:d.generation,question_ids:syncPreview.value.entries.map(e=>e.question_id),state_token:syncPreview.value.state_token});syncPreview.value=null;await d.refreshProgress();await loadReport();d.notify(`已手动同步 ${result.synced} 道题的掌握标记，平时草稿和作答历史保留。`)}
async function makeReview(){
  if(!round.value||!selected.value.length)return
  const body={generation:d.generation,question_ids:selected.value}
  const preview=await api('/exams/'+round.value.id+'/review-preview',body)
  if(!preview.eligible_ids.length)throw new Error('所选题目已变化，没有可加入复习的题目')
  if(!await d.ask('建立书面复习',`将用 ${preview.eligible_ids.length} 道题建立随机书面复习。${preview.skipped?'跳过 '+preview.skipped+' 道版本变化的题。':''}${preview.active_review_id?'当前正在进行的复习轮次将结束，已有记录保留。':''}`,'建立复习'))return
  await api('/exams/'+round.value.id+'/review',{...body,expected_active_review_id:preview.active_review_id,end_existing:!!preview.active_review_id})
  d.notify('复习轮次已建立。可切换到“复习模式”继续。')
}
async function repeat(){if(!round.value)return;await flush();apply(await api<ExamRound>('/exams/'+round.value.id+'/repeat',{generation:d.generation,request_id:crypto.randomUUID()}));report.value=null;selected.value=[]}
async function newPaper(){await d.speech.stop();await flush();round.value=null;report.value=null;selected.value=[];await load()}
async function showHistory(){await d.speech.stop();await flush();const data=await api<ExamCatalog>('/exams?bank_id='+encodeURIComponent(d.bankId));rounds.value=data.rounds;historyOpen.value=!historyOpen.value}
async function recover(){if(!round.value||!reviewed.value)return;const local=localDraft(reviewed.value.question_id);if(local){recoveryText.value=answerText(reviewed.value.question_snapshot,local.answer);return}const result=await api('/exams/'+round.value.id+'/recovery/'+encodeURIComponent(reviewed.value.question_id));recoveryText.value=result.available?answerText(reviewed.value.question_snapshot,result.answer):'没有较新的未确认草稿。'}
async function flushExam(){await d.speech.stop();await flush()}
function onLeave(){if(round.value?.status==='active')void d.safe(flush)}
function tick(){
  clock.value=Date.now()
  const currentTick=performance.now(),delta=currentTick-previousTick;previousTick=currentTick
  if(round.value?.status==='active'){
    if(!remaining.value)void d.speech.stop(true)
    if(ending.value)return
    if(!remaining.value){if(!ending.value&&Date.now()>=autoRetryAt)void d.safe(()=>finish(true));return}
    if(current.value&&!document.hidden&&document.hasFocus()&&delta<2000)current.value.active_ms+=delta
    if(currentTick-lastHeartbeat>=15000){lastHeartbeat=currentTick;if(current.value)void d.safe(flush)}
  }else if(round.value?.status==='submitted'&&Date.now()-lastReportPoll>6000){lastReportPoll=Date.now();void d.safe(loadReport)}
}
watch(()=>d.bankRevision,()=>void d.safe(load))
watch(()=>config.value.question_types.join(','),()=>{if(ready.value){config.value.chapters=config.value.chapters.filter(c=>chapters.value.includes(c));if(!countTouched.value)config.value.count=Math.max(1,Math.min(config.value.question_types.length===1&&config.value.question_types[0]==='essay'?1:10,availableCount.value))}})
watch(config,()=>{createId=''}, {deep:true})
onMounted(()=>{d.examFlush=flushExam;void d.safe(load);tickTimer=setInterval(tick,250);window.addEventListener('blur',onLeave);document.addEventListener('visibilitychange',onLeave)})
onUnmounted(()=>{alive=false;clearInterval(tickTimer);clearTimeout(saveTimer);if(d.examFlush===flushExam)d.examFlush=async()=>{};window.removeEventListener('blur',onLeave);document.removeEventListener('visibilitychange',onLeave)})
</script>

<template>
<section class="exam-page session-page" :class="{solving:round?.status==='active'}">
  <header v-if="round?.status!=='active'" class="plan-head">
    <h1>{{round?.status==='prepared'?'确认试卷':round?.status==='submitted'?'考试复盘':'新建考试'}}</h1>
    <button @click="d.run(showHistory)"><History/>考试记录</button>
    <button v-if="round?.status==='submitted'" @click="d.run(newPaper)">新建考试</button>
  </header>
  <div v-if="historyOpen" class="exam-history"><div v-for="r in rounds" :key="r.id"><span>{{date(r.created_at)}} · {{r.queue.length}} 题 · {{statusName(r)}} · {{duration(r.total_seconds)}}</span><button :disabled="round?.status==='active'&&round.id!==r.id" @click="d.run(()=>open(r.id))">{{r.status==='active'?'继续考试':'查看'}}</button></div><p v-if="!rounds.length">暂无考试记录</p></div>
  <div v-if="!ready" class="empty-state">正在读取考试记录…</div>
  <template v-else-if="!round||round.status==='abandoned'">
    <div v-if="activeId" class="exam-notice">有一场进行中的考试，计时仍在继续。<button @click="d.run(resume)">返回考试</button></div>
    <div class="plan-body">
      <section class="plan-range"><h2>出题范围</h2><div class="exam-kinds"><label v-for="(name,kind) in d.availableKinds" :key="kind" class="inline"><input type="checkbox" v-model="config.question_types" :value="kind"/>{{name}}</label></div>
        <div class="exam-segments"><button :class="{active:config.chapter_mode==='manual'}" @click="config.chapter_mode='manual'">手动选章</button><button :class="{active:config.chapter_mode==='random'}" @click="config.chapter_mode='random'">随机选章</button></div>
        <template v-if="config.chapter_mode==='manual'"><div class="range-actions"><input aria-label="搜索考试章节" v-model="chapterQuery" placeholder="搜索章节"/><button @click="config.chapters=[...chapters]">全选</button><button @click="config.chapters=[]">清空</button></div><p class="muted small">已选 {{config.chapters.length}} / {{chapters.length}} 章 · 范围内 {{availableCount}} 题</p><div class="chapter-list"><label v-for="c in shownChapters" :key="c" class="inline" :class="{chosen:config.chapters.includes(c)}"><input type="checkbox" v-model="config.chapters" :value="c"/><span>{{c}}</span></label><p v-if="!shownChapters.length" class="muted">当前题型没有匹配章节</p></div></template>
        <template v-else><label class="exam-field">随机章节数<input type="number" aria-label="随机章节数" min="1" :max="chapters.length" v-model.number="config.chapter_count"/></label><p class="muted">从 {{chapters.length}} 个可用章节中随机选取，单场不重复选章。</p></template>
      </section>
      <section class="plan-side"><h2>题量与配时</h2><label class="exam-field">考试题数<input type="number" aria-label="考试题数" min="1" v-model.number="config.count" @input="countTouched=true"/></label><label class="exam-field">抽题方式<AppSelect v-model="config.distribution" label="抽题方式" :options="[{'value':'balanced','label':'章节均衡'},{'value':'random','label':'完全随机'}] as const" /></label><label class="exam-field">目标输入速度（字／分）<input type="number" min="1" v-model.number="config.timing.typing_speed"/></label><label class="exam-field">论文目标字数<input type="number" min="1" max="60000" v-model.number="config.timing.essay_characters"/></label><label class="exam-field">整体时间倍率<input type="number" min="0.01" max="100" step="0.1" v-model.number="config.timing.multiplier"/></label><p class="muted small">用题型和输入速度估算时长，倍率越大时间越长。</p><p class="muted small">开考后关闭软件也会继续计时。作答时无法粘贴。</p><div class="plan-start"><span>生成后确认时长</span><button class="primary" :disabled="d.busy||!!activeId||!config.question_types.length" @click="d.run(prepare)"><Shuffle/>生成试卷</button></div></section>
    </div>
  </template>
  <section v-else-if="round.status==='prepared'" class="exam-preview"><h2>本场安排</h2><div class="exam-summary"><b>{{round.queue.length}}<small>道题</small></b><b>{{round.covered_chapters.length}}<small>实际覆盖章节</small></b><b>{{duration(round.total_seconds)}}<small>整场时限</small></b></div><p v-if="round.covered_chapters.length<round.selected_chapters.length" class="exam-notice">选定 {{round.selected_chapters.length}} 章，本次实际抽中 {{round.covered_chapters.length}} 章，未覆盖章节本场不出题。</p><div class="exam-distribution"><section><h3>章节分布</h3><p v-for="(n,c) in round.chapter_counts" :key="c">{{c}}<b>{{n}} 题</b></p></section><section><h3>题型分布</h3><p v-for="(n,k) in round.type_counts" :key="k">{{kinds[k as Kind]}}<b>{{n}} 题</b></p></section></div><p class="muted">点击开始后显示题干并启动倒计时。案例保留全部小问，交卷前不显示答案和历史提示。</p><div class="actions"><button @click="round=null">调整设置</button><button @click="d.run(prepare)"><Shuffle/>重新抽卷</button><button class="primary" @click="d.run(begin)">开始考试</button></div></section>
  <template v-else-if="round.status==='active'&&current&&question">

    <div class="live-desk" @keydown.esc="closeCard()">
      <div class="live-main">
        <header class="live-bar">
          <b>第 {{round.index+1}} 题</b><span>/ 共 {{round.queue.length}} 题</span><span class="context">{{kinds[question.question_type]}}</span>
          <span class="spacer"/><span class="save-label">{{saving}}</span>
          <span class="exam-clock" :class="{amber:remaining<60}"><Clock/>{{duration(remaining)}}</span>
          <button class="show-board" ref="cardTrigger" :aria-expanded="answerCardOpen" aria-controls="exam-answer-card" aria-label="查看答题卡" @click="toggleCard"><LayoutGrid/></button>
        </header>
        <div class="live-scroller">
          <div class="exam-question-top"><span>{{question.chapter}}</span><span :class="{amber:current.active_ms>current.suggested_seconds*1000}">本题 {{duration(current.active_ms/1000)}} / 建议 {{duration(current.suggested_seconds)}}{{current.active_ms>current.suggested_seconds*1000?' · 已超建议用时':''}}</span></div>
          <h2>{{question.title}}</h2>
          <p v-if="question.material" class="preserve exam-material">{{question.material}}</p>
          <AssetPreview v-for="path in question.attachments" :key="path" :path="path"/>
          <div v-if="subjective(question.question_type)" class="exam-answer-caption"><span>我的作答</span><span>有效作答 {{charCount(current.answer)}} 字</span></div>
        <div class="exam-inputs" @focusin="rememberAnswerFocus" @paste="noPaste" @drop="noPaste" @beforeinput="beforeInput">
          <template v-if="question.question_type==='case_analysis'"><label v-for="(part,index) in question.parts" :key="part.id" class="exam-part"><h3>问题 {{index+1}}．{{part.title}}</h3><SpeechInput :d="d" :context="speechContext(part.id)" :value="current.answer.parts?.[part.id]||''" :disabled="!editable" @text="value=>edit(value,part.id)"/><textarea :readonly="d.speech.matches(speechContext(part.id))" :aria-label="'问题 '+(index+1)+' 的答案'" :disabled="!editable" :value="current.answer.parts?.[part.id]||''" placeholder="自行输入本小问答案" @input="edit(($event.target as HTMLTextAreaElement).value,part.id)"/></label></template>
          <div v-else-if="subjective(question.question_type)" class="voice-answer-field"><SpeechInput :d="d" :context="speechContext()" :value="current.answer.text" :disabled="!editable" @text="value=>edit(value)"/><textarea :readonly="d.speech.matches(speechContext())" class="exam-main-input" :class="{essay:question.question_type==='essay'}" aria-label="考试答案" :disabled="!editable" :value="current.answer.text" placeholder="自行输入答案，支持中文输入法" @input="edit(($event.target as HTMLTextAreaElement).value)"/></div>
          <div v-else class="exam-options"><label v-for="option in question.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:question.options" :key="option.id" :class="{chosen:current.answer.choices.includes(option.id)}"><input :type="question.question_type==='multiple_choice'?'checkbox':'radio'" :name="question.id" :disabled="!editable" :checked="current.answer.choices.includes(option.id)" @change="choose(option.id)"/><b v-if="question.question_type!=='true_false'">{{option.id}}.</b><span>{{option.text}}</span></label></div>
        </div>
          <p v-if="subjective(question.question_type)" class="exam-answer-hint">请独立作答，考试期间不可粘贴。</p>
        </div>

        <footer class="live-footer">
        <div class="exam-navigation"><button :disabled="round.index===0||!editable" @click="d.run(()=>jump(round!.index-1))"><ChevronLeft/>上一题</button><span>{{round.index+1}} / {{round.queue.length}}</span><button :disabled="round.index===round.queue.length-1||!editable" @click="d.run(()=>jump(round!.index+1))">下一题<ChevronRight/></button></div>

          <span class="spacer"/>
        <button class="exam-flag-button" :class="{selected:current.flagged}" :disabled="!editable" @click="flag"><Flag/>{{current.flagged?'已标记待检查':'标记待检查'}}</button>
          <button class="primary" @click="d.run(()=>finish())">交卷</button>

        </footer>
      </div>
      <aside class="live-aside" :class="{shown:answerCardOpen}" id="exam-answer-card" aria-label="本场答题卡">
        <header><b>本场考试</b><button class="exam-end" @click="d.run(end)">结束考试</button>
          <button class="show-board" aria-label="收起答题卡" @click="closeCard()"><X/></button>
        </header>
        <div class="aside-info"><span>共 {{round.queue.length}} 题</span><span>时限 {{duration(round.total_seconds)}}</span></div>
        <header class="board-title"><b>答题卡</b><span>已填写 {{completed}} / {{round.queue.length}}</span></header>
            <div class="live-grid"><button v-for="(i,index) in items" :key="i.question_id" :class="{current:index===round.index,answered:filled(i.answer),flagged:i.flagged}" :aria-label="'第 '+(index+1)+' 题 '+(i.flagged?'待检查':filled(i.answer)?'已填写':'未填写')" @click="d.run(()=>jump(index))">{{index+1}}<Flag v-if="i.flagged"/></button></div>

        <div class="aside-info"><span><Flag/>待检查 {{items.filter(i=>i.flagged).length}}</span><span>未填写 {{round.queue.length-completed}}</span></div>
      </aside>
    </div>
  </template>
  <div v-else-if="round.status==='submitted'&&report" class="exam-report">
    <div class="exam-report-heading"><div><p class="muted">{{date(round.finished_at!)}} · {{round.finish_reason==='timeout'?'时间到，自动交卷':round.finish_reason==='ended'?'提前结束':'主动交卷'}}</p></div><button @click="d.run(repeat)"><RotateCcw/>同卷再考</button></div>
    <div class="exam-report-groups">
      <section><h3>完成情况</h3><strong>{{report.total.answered}} / {{report.total.count}}</strong><small> 题已填写</small><p>未答小问 {{report.unanswered_parts}} 个 · 待检查 {{items.filter(i=>i.flagged).length}} 题</p></section>
      <section><h3>知识表现</h3><strong>{{percent(report.total.objective_accuracy)}}</strong><small> 客观题正确率</small><p>客观题 {{report.total.objective_count}} 题 · 主观题待自评 {{report.total.pending}} 题</p></section>
      <section><h3>时间表现</h3><strong>{{duration(report.elapsed_seconds)}}</strong><small> 整场用时</small><p>离开 {{duration(report.away_seconds)}} · 超时 {{report.total.overtime}} 题</p><p>作答输出速度 {{report.total.output_speed??'—'}} 字／分</p></section>
    </div>
    <p class="muted small">输出速度包含思考和修改时间，仅统计主观题。考试记录独立保存，同步前不改变平时掌握标记。</p>
    <p v-if="report.previous_same_paper" class="exam-notice">同卷上次：填写 {{report.previous_same_paper.answered}} / {{report.previous_same_paper.count}} 题，客观正确率 {{percent(report.previous_same_paper.objective_accuracy)}}，超时 {{report.previous_same_paper.overtime}} 题，输出速度 {{report.previous_same_paper.output_speed??'—'}} 字／分。本次超时 {{report.total.overtime}} 题。</p>
    <details class="exam-group-report"><summary>按章节与题型查看表现</summary><table><thead><tr><th>范围</th><th>题数／填写</th><th>客观正确率</th><th>主观自评分布</th><th>题上用时</th></tr></thead><tbody><tr v-for="(s,key) in report.by_chapter" :key="key"><td>{{key}}</td><td>{{s.count}}／{{s.answered}}</td><td>{{percent(s.objective_accuracy)}}</td><td class="assessment-distribution"><span v-for="(label,level) in ratings" :key="level" class="mastery-badge" :data-mastery="level">{{label}} {{s[level]}}</span><span class="mastery-badge">待评 {{s.pending}}</span></td><td>{{duration(s.active_seconds)}}</td></tr><tr v-for="(s,key) in report.by_type" :key="key"><td>{{kinds[key as Kind]}}</td><td>{{s.count}}／{{s.answered}}</td><td>{{percent(s.objective_accuracy)}}</td><td class="assessment-distribution"><span v-for="(label,level) in ratings" :key="level" class="mastery-badge" :data-mastery="level">{{label}} {{s[level]}}</span><span class="mastery-badge">待评 {{s.pending}}</span></td><td>{{duration(s.active_seconds)}}</td></tr></tbody></table></details>
    <div class="exam-report-toolbar"><AppSelect v-model="filter" label="复盘筛选" :options="[{'value':'all','label':'全部题目'},{'value':'weak','label':'待巩固'},{'value':'missing','label':'漏答'},{'value':'overtime','label':'超时'},{'value':'pending','label':'待自评'}] as const" @change="reviewedId=''"/><button @click="selectFiltered">选择筛选结果</button><button @click="selected=[]">清空选择</button><span>已选 {{selected.length}} 题</span><span class="spacer"/><button :disabled="!selected.length" @click="d.run(previewSync)">同步掌握标记</button><button :disabled="!selected.length" @click="d.run(makeReview)">加入复习</button></div>
    <div class="exam-review-split"><aside class="exam-review-directory" aria-label="考试复盘题目">
      <div v-for="i in filtered" :key="i.question_id" class="exam-review-item" :class="{current:reviewed?.question_id===i.question_id}">
        <input type="checkbox" v-model="selected" :value="i.question_id" :aria-label="'选择复盘题目 '+(round.queue.indexOf(i.question_id)+1)"/>
        <button type="button" class="exam-review-open" :aria-current="reviewed?.question_id===i.question_id?'true':undefined" @click="reviewedId=i.question_id">
          <span class="index-meta exam-review-meta"><span class="question-number">{{round.queue.indexOf(i.question_id)+1}}</span><span class="question-chapter" :data-tooltip="i.question_snapshot.chapter">{{i.question_snapshot.chapter}}</span><span class="mastery-badge" :data-mastery="i.mastery||undefined">{{rating(i.mastery)}}</span></span>
          <span class="exam-review-title" :data-tooltip="i.question_snapshot.title">{{i.question_snapshot.title}}</span>
          <small class="exam-review-details">{{duration(i.active_ms/1000)}}{{missing(i)?' · 漏答':''}}{{i.active_ms>i.suggested_seconds*1000?' · 超时':''}}{{i.flagged?' · 待检查':''}}</small>
        </button>
      </div><p v-if="!filtered.length" class="muted">没有符合条件的题目</p>
    </aside>
      <article v-if="reviewed" class="exam-review-answer"><h3>{{reviewed.question_snapshot.title}}</h3><p v-if="!filtered.some(i=>i.question_id===reviewed!.question_id)" class="muted small">自评已保存，本题已不在当前筛选范围内，仍可继续查看反馈。</p><p class="muted small">用时 {{duration(reviewed.active_ms/1000)}} · 建议 {{duration(reviewed.suggested_seconds)}}</p><p v-if="!subjective(reviewed.question_snapshot.question_type)" :class="['exam-objective-result',{'save-error':!reviewed.correct}]">{{objectiveFeedback(reviewed)}}</p><p v-if="reviewed.question_snapshot.material" class="preserve exam-material">{{reviewed.question_snapshot.material}}</p><h4>当时的答案</h4><p class="preserve">{{answerText(reviewed.question_snapshot,reviewed.answer)||'（未填写）'}}</p><h4>当时的参考答案</h4><template v-if="reviewed.question_snapshot.question_type==='case_analysis'"><div v-for="(part,index) in reviewed.question_snapshot.parts" :key="part.id"><b>问题 {{index+1}}．{{part.title}}</b><p class="preserve">{{part.reference}}</p></div></template><p v-else class="preserve">{{subjective(reviewed.question_snapshot.question_type)?reviewed.question_snapshot.reference:answerText(reviewed.question_snapshot,{text:'',choices:reviewed.question_snapshot.correct})}}</p><p v-if="reviewed.question_snapshot.explanation" class="preserve">{{reviewed.question_snapshot.explanation}}</p>
        <div v-if="subjective(reviewed.question_snapshot.question_type)" class="exam-rating"><MasteryPicker :value="reviewed.mastery" :disabled="d.busy" hint="保存后留在本题，继续复盘" @choose="value=>d.run(()=>mark(value))"/><button :disabled="!d.aiStatus.enabled||!d.aiStatus.ready||['running','queued'].includes(job?.status||'')||!filled(reviewed.answer)" :data-tooltip="!d.aiStatus.enabled?'请先在「设置 → 模型管理」中启用 AI 评阅':''" @click="d.run(evaluate)">{{job?.status==='failed'?'重试评阅':'本地评阅'}}</button></div><p v-if="job" class="muted small">{{job.data.message}} {{({queued:'排队中',running:'评阅中',failed:'评阅失败',paused:'已暂停',done:'已完成'} as Record<string,string>)[job.status]}}</p><p v-if="reviewed.evaluation_notice" class="exam-notice">{{reviewed.evaluation_notice}}</p><div v-if="reviewed.evaluation" class="exam-feedback"><b>{{reviewed.evaluation.summary}}</b><p v-if="reviewed.evaluation.score!=null">要点覆盖参考 {{reviewed.evaluation.score}}%，由你自行确认掌握程度。</p><p v-for="p in reviewed.evaluation.points" :key="p.index">{{p.criterion||'要点 '+(p.index+1)}}：{{p.reason||p.comment}} <q v-if="p.evidence">{{p.evidence}}</q></p></div><p v-if="reviewed.synced_at" class="muted small">已手动同步：{{rating(reviewed.synced_mastery)}} · {{date(reviewed.synced_at)}}</p><button v-if="reviewed.recovery_available||localDraft(reviewed.question_id)" @click="d.run(recover)">查看未入卷的恢复草稿</button>
      </article>
    </div>
  </div>
  <div v-else class="empty-state"><p>正在读取考试报告…</p><button @click="d.run(loadReport)">重新读取</button></div>
  <div v-if="syncPreview" class="modal-backdrop"><section class="modal"><header><h2>确认同步掌握标记</h2><button @click="syncPreview=null">取消</button></header><div class="pad exam-sync-list"><p>只更新可同步题目的掌握标记，保留普通练习草稿和历史。</p><div v-for="entry in syncPreview.entries" :key="entry.question_id"><b>{{entry.title}}</b><p>{{entry.eligible?rating(entry.current)+' → '+rating(entry.proposed):entry.reason}}</p></div></div><footer><button @click="syncPreview=null">取消</button><button class="primary" :disabled="!syncPreview.entries.some(e=>e.eligible)" @click="d.run(sync)"><Check/>确认同步</button></footer></section></div>
  <div v-if="recoveryText" class="modal-backdrop"><section class="modal"><header><h2>未入卷草稿</h2><button @click="recoveryText=''">关闭</button></header><div class="pad exam-sync-list"><p class="muted">此内容仅供恢复核对，不改变正式答卷。</p><p class="preserve">{{recoveryText}}</p></div></section></div>
</section>
</template>
