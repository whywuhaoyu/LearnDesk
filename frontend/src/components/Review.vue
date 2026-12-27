<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {computed,nextTick,onMounted,onUnmounted,ref,watch,type UnwrapNestedRefs} from 'vue'
import {History,PanelRight,ListTree,Shuffle,ChevronLeft,ChevronRight,Search} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import type {Desk} from '../desk'
import {answerText,date,kinds,ratings,needsReview,subjective,type Answer,type Attempt,type Mastery,type ReviewItem,type ReviewRound} from '../types'
import AssetPreview from './AssetPreview.vue'
import SourcePreview from './SourcePreview.vue'
import MasteryPicker from './MasteryPicker.vue'
import SpeechInput from './SpeechInput.vue'
import {speechAnswerLimit,type SpeechContext} from '../speech'

const props=defineProps<{d:UnwrapNestedRefs<Desk>;bankPickerOpen:boolean}>(),{d}=props
const contentRef=ref<HTMLElement|null>(null),headingRef=ref<HTMLElement|null>(null),directoryRef=ref<HTMLElement|null>(null)
const rounds=ref<ReviewRound[]>([]),round=ref<ReviewRound|null>(null),chapters=ref<string[]>([])
const method=ref<'written'|'oral'>('written'),scope=ref<'all'|'answered'|'weak'>('all'),order=ref<'sequential'|'random'>('sequential')
const referenceExpandButton=ref<HTMLButtonElement|null>(null),referenceCollapseButton=ref<HTMLButtonElement|null>(null)
async function toggleReference(){await d.run(reveal);await nextTick();(expanded.value?referenceCollapseButton.value:referenceExpandButton.value)?.focus({preventScroll:true})}
const expanded=ref(false),priorOpen=ref(false),search=ref(''),showHistory=ref(false)
const showCard=ref(false)
const settingsOpen=computed(()=>showHistory.value||!round.value)
const settingsTab=ref<'new'|'history'>('new'),chapterSearch=ref(''),chapterPopover=ref(false)
const pending=new Map<string,{question_id:string;revision:number;expected_revision:number;answer:Answer;note?:string}>()
const conflict=ref<{id:string;saved?:ReviewItem;closed?:ReviewRound}>()
const pendingIds=new Map<string,string>()
let timer:ReturnType<typeof setTimeout>|undefined,serial=Promise.resolve(),loadToken=0
const questionMap=computed(()=>new Map(d.questions.map(q=>[q.id,q])))
const question=computed(()=>round.value?questionMap.value.get(round.value.queue[round.value.index]):undefined)
const item=computed(()=>question.value&&round.value?round.value.items[question.value.id]:undefined)
const attempt=computed(()=>d.attempts.find(a=>a.id===item.value?.attempt_id))
const prior=computed(()=>d.attempts.find(a=>a.id===item.value?.prior_attempt_id))
const reviewJob=computed(()=>d.jobs.find(j=>j.kind==='evaluation'&&j.data.attempt_id===attempt.value?.id))
const snapshot=computed(()=>attempt.value?.question_snapshot||question.value)
const longForm=computed(()=>['essay','case_analysis'].includes(question.value?.question_type||''))
const canEdit=computed(()=>round.value?.status==='active')
const active=computed(()=>rounds.value.find(r=>r.status==='active'))
const candidate=computed(()=>d.questions.filter(q=>!q.archived&&chapters.value.includes(q.chapter)).filter(q=>{
  const p=d.progress[q.id]
  return scope.value==='answered'?!!p?.last_id:scope.value==='weak'?needsReview(p?.mastery):true
}))
const filteredChapters=computed(()=>d.chapters.filter(ch=>ch.includes(chapterSearch.value.trim())))
function selectAllChapters(){chapters.value=[...d.chapters]}
function clearChapters(){chapters.value=[]}
function openSettings(tab:'new'|'history'='new'){settingsTab.value=tab;chapterPopover.value=false;showHistory.value=true}
function closeSettings(){showHistory.value=false;showCard.value=false}
function onPointerDown(event:PointerEvent){
  if(chapterPopover.value&&event.target instanceof Element&&!event.target.closest('.review-chapter-menu'))chapterPopover.value=false
}
function onEscape(event:KeyboardEvent){
  if(event.key!=='Escape'||document.querySelector('.confirmation'))return
  if(chapterPopover.value){chapterPopover.value=false;return}
  if(settingsOpen.value||showCard.value)closeSettings()
}
onMounted(()=>{window.addEventListener('pointerdown',onPointerDown);window.addEventListener('keydown',onEscape)})
const stats=computed(()=>{
  const items=round.value?.items||{},values=(round.value?.queue||[]).map(id=>items[id]).filter(Boolean)
  return {total:values.length,done:values.filter(v=>!!v.finished_at).length,pending:values.filter(v=>!!v.attempt_id&&!v.mastery).length,
    weak:values.filter(v=>needsReview(v.mastery)).length,remaining:values.filter(v=>!v.finished_at&&!v.attempt_id).length}
})
const directory=computed(()=>round.value?.queue.map((id,index)=>({q:questionMap.value.get(id),index,item:round.value!.items[id]})).filter(v=>v.q&&(!search.value||[v.q.title,v.q.chapter,v.q.number].join(' ').includes(search.value)))||[])
const match=computed(()=>{
  if(!attempt.value||attempt.value.question_snapshot.question_type!=='short_answer')return null
  const chars=(text:string)=>new Set(text.replace(/【.*?】/g,'').replace(/[^\u4e00-\u9fff]/g,''))
  const expected=chars(attempt.value.question_snapshot.reference),actual=chars(attempt.value.answer.text)
  return expected.size?Math.round([...expected].filter(c=>actual.has(c)).length/expected.size*100):null
})
const referenceText=computed(()=>{
  const q=snapshot.value;if(!q)return ''
  return subjective(q.question_type)?q.reference:answerText(q,{text:'',choices:q.correct})
})
const referenceLines=computed(()=>snapshot.value?.question_type==='short_answer'
  ?snapshot.value.reference.split(/\r?\n/).map((text,index)=>({text,index})).filter(p=>p.text.trim()):[])
const missedPoints=computed(()=>attempt.value?.missed_points||[])
const evaluationLabels:Record<string,string>={covered:'已覆盖',partial:'部分覆盖',missing:'遗漏',incorrect:'有误',uncertain:'待人工核对'}
function itemStatus(value:ReviewItem){
  const draft=value.draft
  const hasDraft=!!(value.note?.trim()||draft.text.trim()||draft.choices.length||Object.values(draft.parts||{}).some(v=>v.trim()))
  return value.finished_at?ratings[value.mastery!]:(value.attempt_id?'待自评':hasDraft?'有草稿':'未复习')
}
async function load(){
  const bank=d.bankId,token=++loadToken
  const result=await api<ReviewRound[]>('/reviews/'+bank)
  if(token!==loadToken||bank!==d.bankId)return
  rounds.value=result
  const old=round.value?.id
  round.value=result.find(r=>r.id===old)||result.find(r=>r.status==='active')||null
  if(!chapters.value.length)chapters.value=d.session.bank_id===bank&&d.session.chapters.length?[...d.session.chapters]:[...(result.find(r=>r.status==='active')?.chapters||d.chapters)]
  resetView()
}
function resetView(){expanded.value=false;priorOpen.value=false}
watch(()=>round.value?.index,async()=>{await nextTick();directoryRef.value?.querySelector('.current')?.scrollIntoView({block:'nearest'})})
watch(()=>d.bankId,()=>{round.value=null;chapters.value=[];settingsTab.value='new';chapterSearch.value='';chapterPopover.value=false;showHistory.value=false;showCard.value=false;void d.safe(load)},{immediate:true})
watch(()=>question.value?.id,resetView)
watch(()=>JSON.stringify(d.jobs.map(j=>[j.id,j.status])),()=>{if(!round.value)return;void d.safe(async()=>{
  const bank=d.bankId,token=loadToken
  const result=await api<ReviewRound[]>('/reviews/'+bank)
  if(token!==loadToken||bank!==d.bankId)return
  rounds.value=result
  const fresh=result.find(r=>r.id===round.value?.id)
  if(!fresh||!round.value)return
  for(const [qid,value] of Object.entries(fresh.items)){
    const local=round.value.items[qid]
    // 后台任务的刷新不能提前把未保存的输入切换成已提交状态。
    if(!local||!pending.has(qid)&&conflict.value?.id!==qid&&local.revision<=value.revision)round.value.items[qid]=value
  }
})})
async function start(ids?:string[]){
  await d.speech.stop()
  await flush()
  if(active.value&&!(await d.ask('开始新一轮复习','当前轮次尚未结束。新建后，旧轮次会保留在复习历史中，但不能继续作答。','新建复习轮次')))return
  const result=await api<ReviewRound>('/reviews',{generation:d.generation,bank_id:d.bankId,chapters:chapters.value,method:method.value,
    scope:ids?'all':scope.value,order:order.value,question_ids:ids||null})
  round.value=result;await load();round.value=rounds.value.find(r=>r.id===result.id)||result;showHistory.value=false
}
async function weakAgain(){
  if(!round.value)return
  const ids=round.value.queue.filter(id=>needsReview(round.value!.items[id]?.mastery))
  if(!ids.length){d.notify('本轮没有需要继续巩固的题目');return}
  chapters.value=[...round.value.chapters];method.value=round.value.method;scope.value='all';order.value=round.value.order
  await start(ids)
}
function speechContext(part_id=''):SpeechContext{return {generation:d.generation,mode:'review',round_id:round.value?.id||'',question_id:question.value?.id||'',part_id,answerLimit:()=>speechAnswerLimit(part_id,item.value?.draft.parts)}}
function voiceEdit(value:string,part=''){if(part)editPart(part,value);else edit({text:value,choices:[],parts:{}})}
function edit(value:Answer,note?:string){
  if(!round.value||!question.value||!item.value||!canEdit.value||item.value.attempt_id)return
  const id=question.value.id
  const base=pending.get(id)?.expected_revision??item.value.revision
  const updated={...item.value,draft:value,note:note??item.value.note,revision:item.value.revision+1}
  round.value.items[id]=updated
  pending.set(id,{question_id:id,revision:updated.revision,expected_revision:base,answer:value,note})
  pendingIds.delete(id)
  if(conflict.value)return
  d.saveState='正在保存…'
  if(timer)clearTimeout(timer)
  timer=setTimeout(()=>void d.safe(flush),300)
}
function select(id:string){
  const q=question.value,v=item.value;if(!q||!v)return
  const choices=[...v.draft.choices]
  if(q.question_type==='multiple_choice'){const index=choices.indexOf(id);index<0?choices.push(id):choices.splice(index,1)}else choices.splice(0,choices.length,id)
  edit({text:'',choices,parts:{}})
}
function editPart(id:string,value:string){edit({text:'',choices:[],parts:{...item.value?.draft.parts,[id]:value}})}
async function readConflict(id:string){
  const roundId=round.value?.id,generation=d.generation
  conflict.value={id};d.saveState='作答有冲突'
  const rows=await api<ReviewRound[]>('/reviews/'+d.bankId)
  if(generation!==d.generation||roundId!==round.value?.id||conflict.value?.id!==id)return
  const latest=rows.find(row=>row.id===roundId)
  if(!latest?.items[id])throw new Error('无法定位原复习记录，请先复制保留本页内容。')
  rounds.value=rows
  conflict.value.saved=latest.items[id]
  if(latest.status!=='active')conflict.value.closed=latest
}
async function resolveConflict(keep:boolean){
  const choice=conflict.value,local=item.value
  if(!choice?.saved||!local||!round.value||question.value?.id!==choice.id)return
  const {id,saved,closed}=choice
  if(keep&&(closed||saved.attempt_id))return
  if(closed){
    if(!await d.ask('结束旧轮次编辑','旧轮次只能查阅。请先复制需要的文字，放弃后将显示原来保存的内容。','放弃本页输入',true))return
  }else if(!await d.ask(keep?'保留本页内容':'采用已存内容',keep?'用本页输入更新刚刚核对的复习草稿。':'本页尚未保存的输入将由已存内容替换。',keep?'保存本页内容':'采用已存内容',true))return
  if(conflict.value!==choice||question.value?.id!==id)return
  await serial.catch(()=>{})
  pending.delete(id);pendingIds.delete(id);conflict.value=undefined
  serial=Promise.resolve()
  if(closed){
    round.value={...closed,index:closed.queue.indexOf(id)}
    d.saveState='历史轮次'
    resetView()
    return
  }
  round.value.items[id]=saved
  if(keep){
    edit(local.draft,round.value.method==='oral'?local.note:undefined)
    await flush()
  }else{
    d.saveState='已保存'
    if(saved.attempt_id)await d.refreshProgress()
  }
}
async function flush(){
  if(timer)clearTimeout(timer)
  const ids=[...pending.keys()]
  const roundId=round.value?.id,generation=d.generation
  if(conflict.value)throw new Error('请先核对本页和已存的复习内容。')
  if(!ids.length){await serial;return}
  if(!roundId)throw new Error('复习轮次已切换，草稿暂存于当前窗口，请返回原轮次保存')
  const task=serial.catch(()=>{}).then(async()=>{
    for(const id of ids){
      const payload=pending.get(id)
      if(!payload)continue
      if(conflict.value||round.value?.id!==roundId||generation!==d.generation)throw new Error('请先核对当前复习轮次和作答。')
      try{
        const saved=await api<ReviewItem>('/reviews/'+roundId+'/draft',{generation,...payload})
        const latest=pending.get(id)
        if(latest===payload)pending.delete(id)
        else if(latest)latest.expected_revision=saved.revision
        d.saveState=pending.size?'正在保存…':'已保存'
      }catch(error){
        if(error instanceof ApiError&&error.status===409)await readConflict(id)
        else d.saveState='保存失败：请勿退出'
        throw error
      }
    }
  })
  serial=task;await task
}
async function verifiedWrite<T>(route:string,qid:string,body:object){
  try{return await api<T>(route,body)}
  catch(error){
    if(error instanceof ApiError&&error.status===409)await readConflict(qid)
    throw error
  }
}
async function flushReview(){await d.speech.stop();await flush()}
d.reviewFlush=flushReview
onUnmounted(()=>{if(timer)clearTimeout(timer);d.reviewFlush=async()=>{};window.removeEventListener('pointerdown',onPointerDown);window.removeEventListener('keydown',onEscape)})
async function navigate(index:number){
  if(!round.value||index<0||index>round.value.queue.length)return
  await flushReview()
  if(canEdit.value){
    const roundId=round.value.id,generation=d.generation
    const saved=await api<ReviewRound>('/reviews/'+roundId+'/position',{generation,index})
    if(round.value?.id!==roundId||generation!==d.generation)return
    // 位置响应已确认完成状态，保留逐题记录，不依赖额外刷新才能进入末尾。
    round.value={...round.value,...saved,items:round.value.items}
    rounds.value=rounds.value.map(value=>value.id===roundId?round.value!:value)
  }
  if(round.value)round.value.index=index
  resetView()
}
async function reshuffle(){
  if(!round.value||!canEdit.value||round.value.queue.length<2)return
  await flushReview()
  await api('/reviews/'+round.value.id+'/shuffle',{generation:d.generation})
  await load();search.value='';chapterPopover.value=false
  d.notify('本轮顺序已重新打乱，从第一题开始；草稿、作答和自评均已保留。')
}
async function reveal(){
  await d.speech.stop()
  if(!round.value||!question.value||!item.value)return
  if(!expanded.value){
    await flush()
    if(canEdit.value&&!item.value.revealed){
      const value=await api<ReviewItem>('/reviews/'+round.value.id+'/reveal',{generation:d.generation,question_id:question.value.id})
      round.value.items[question.value.id]=value
    }else if(canEdit.value&&round.value.method==='written'&&!item.value.attempt_id&&!item.value.peeked){
      const value=await api<ReviewItem>('/reviews/'+round.value.id+'/reveal',{generation:d.generation,question_id:question.value.id})
      round.value.items[question.value.id]=value
    }
  }
  expanded.value=!expanded.value
}
async function sourceOpen(){
  await d.speech.stop()
  try{
    if(round.value?.method==='written'&&canEdit.value&&!item.value?.attempt_id&&round.value&&question.value){
      await flush()
      const updated=await api<ReviewItem>('/reviews/'+round.value.id+'/reveal',{generation:d.generation,question_id:question.value.id})
      round.value.items[question.value.id]=updated
    }
  }catch(error){d.notify(error instanceof Error?error.message:String(error));throw error}
}
async function submit(){
  await d.speech.stop()
  if(!round.value||!question.value||!item.value||item.value.attempt_id)return
  await flush()
  const qid=question.value.id
  let id=pendingIds.get(qid);if(!id){id=crypto.randomUUID();pendingIds.set(qid,id)}
  const result=await verifiedWrite<Attempt>('/reviews/'+round.value.id+'/submit',qid,{generation:d.generation,question_id:qid,
    revision:item.value.revision,expected_revision:item.value.revision,answer:item.value.draft,submission_id:id})
  pendingIds.delete(qid);await d.refreshProgress();await load();expanded.value=true
  if(result.review_notice)d.notify(result.review_notice)
  await d.poll()
}
async function evaluate(){
  const current=attempt.value
  if(!current||['queued','running'].includes(reviewJob.value?.status||''))return
  await api('/attempts/'+current.id+'/evaluate',{})
  await d.poll()
}
async function missed(index:number){
  const current=attempt.value
  if(!current)return
  const values=missedPoints.value.includes(index)?missedPoints.value.filter(v=>v!==index):[...missedPoints.value,index]
  await api('/attempts/'+current.id+'/missed',{generation:d.generation,points:values})
  await d.refreshProgress()
}
async function repeatThis(){
  if(!round.value||!question.value||!item.value?.attempt_id||!canEdit.value)return
  const roundId=round.value.id,questionId=question.value.id
  if(!await d.ask('再练本题','将本题答题区恢复空白并隐藏参考答案；本次和更早的提交、自评、漏项都保留。','再练本题'))return
  const fresh=await api<ReviewItem>('/reviews/'+roundId+'/repeat',{generation:d.generation,question_id:questionId})
  if(round.value?.id===roundId){round.value.items[questionId]=fresh;pending.delete(questionId);pendingIds.delete(questionId);resetView()}
  d.notify('本题已准备好重新盲答，原作答和漏项仍保留。')
}
async function rate(value:Mastery){
  if(!round.value||!question.value)return
  const roundId=round.value.id,questionId=question.value.id,generation=d.generation
  await flush()
  if(!item.value||round.value?.id!==roundId||question.value?.id!==questionId||generation!==d.generation)return
  const updated=await verifiedWrite<ReviewItem>('/reviews/'+roundId+'/rating',questionId,
    {generation,question_id:questionId,mastery:value,note:item.value.note||'',expected_revision:item.value.revision})
  if(round.value?.id===roundId&&d.generation===generation)round.value.items[questionId]=updated
  try{await d.refreshProgress()}catch(error){throw new Error('自评已保存，刷新未完成。'+(error instanceof Error?error.message:''))}
}
async function assess(value:Mastery){
  if(!round.value||!question.value||!canEdit.value)return
  const roundId=round.value.id,questionId=question.value.id,index=round.value.index,generation=d.generation
  const moved=await d.run(async()=>{
    await rate(value)
    if(round.value?.id!==roundId||question.value?.id!==questionId||generation!==d.generation)return false
    try{await navigate(index+1)}catch(error){throw new Error('自评已保存，暂未切换下一题。'+(error instanceof Error?error.message:''))}
    return true
  })
  if(!moved)return
  await nextTick()
  contentRef.value?.scrollTo({top:0})
  headingRef.value?.focus({preventScroll:true})
  directoryRef.value?.querySelector('.current')?.scrollIntoView({block:'nearest'})
}
async function viewRound(value:ReviewRound){await flushReview();round.value=value;showHistory.value=false;chapterPopover.value=false;resetView()}
</script>
<template>

<section class="review-page session-page" :class="{'solving':!settingsOpen&&round}">
  <template v-if="settingsOpen||!round">
    <header class="plan-head">
      <h1>{{settingsTab==='new'?'新建复习':'复习记录'}}</h1>
      <button v-if="round" @click="closeSettings">返回本轮</button>
      <button v-if="settingsTab==='new'" @click="openSettings('history')"><History/>历史轮次 <small>{{rounds.length}}</small></button>
      <button v-else @click="openSettings()">新建复习</button>
    </header>
    <template v-if="settingsTab==='new'">
      <div class="plan-body">
        <section class="plan-range">
          <div class="range-label"><h2>选择章节</h2><span>已选 {{chapters.length}} / {{d.chapters.length}} 章</span></div>
          <div class="range-actions">
            <input v-model="chapterSearch" aria-label="搜索章节" placeholder="搜索章节名称"/>
            <button @click="selectAllChapters">全选</button><button @click="clearChapters">清空</button>
          </div>
          <div class="chapter-list">
            <label v-for="ch in filteredChapters" :key="ch" :class="{chosen:chapters.includes(ch)}">
              <input type="checkbox" v-model="chapters" :value="ch"/><span>{{ch}}</span>
            </label>
            <p v-if="!filteredChapters.length" class="muted">{{d.chapters.length?'没有匹配的章节':'当前题库为空，请先添加题目。'}}</p>
          </div>
        </section>
        <section class="plan-side">
          <h2>本轮安排</h2>
          <div v-if="active" class="review-active-card"><div><strong>进行中的复习</strong><span>{{active.method==='written'?'书面盲答':'口头回忆'}} · {{active.queue.length}} 题 · 第 {{Math.min(active.index+1,active.queue.length)}} 题</span></div><button @click="d.run(()=>viewRound(active!))">继续本轮</button></div>
<div class="review-drawer-fields"><label>复习方式<AppSelect v-model="method" label="复习方式" :options="[{'value':'written','label':'书面盲答'},{'value':'oral','label':'口头回忆'}] as const" /></label><label>题目范围<AppSelect v-model="scope" label="题目范围" :options="[{'value':'all','label':'全部题目'},{'value':'answered','label':'已作答'},{'value':'weak','label':'待巩固题'}] as const" /></label><label>出题顺序<AppSelect v-model="order" label="出题顺序" :options="[{'value':'sequential','label':'按章节顺序'},{'value':'random','label':'随机顺序，可随时打乱'}] as const" /></label></div>
          <p class="plan-note">{{method==='oral'?'先试着口述，再对照答案自评。口头回忆不计入书面作答次数。':'提交后再核对参考答案。复习记录和自由练习的草稿分开保存。'}}</p>
          <footer class="plan-start"><span>本轮共 {{candidate.length}} 题</span>
            <button class="primary" :disabled="!candidate.length||d.busy" @click="d.run(()=>start())">开始复习</button>
          </footer>
        </section>
      </div>
    </template>
      <div v-else class="review-history-scroll"><div v-if="!rounds.length" class="review-history-empty">暂无复习轮次</div><button v-for="value in rounds" :key="value.id" class="review-history-entry" @click="d.run(()=>viewRound(value))"><span class="review-history-date">{{date(value.created_at)}}</span><strong>{{value.method==='written'?'书面盲答':'口头回忆'}} · {{value.queue.length}} 题</strong><span class="review-history-meta">已选 {{value.chapters.length}} 章 · {{value.order==='random'?'随机顺序':'章节顺序'}}<em>{{value.status==='active'?'进行中':value.status==='completed'?'已结束':'已另开新轮'}}</em></span></button></div>

  </template>
  <template v-else>
    <div class="live-desk">
      <div class="live-main">
        <header class="live-bar">
          <b>第 {{Math.min(round.index+1,round.queue.length)}} 题</b><span>/ 共 {{round.queue.length}} 题</span>
          <span class="context">{{round.method==='written'?'书面盲答':'口头回忆'}}</span>
          <span class="spacer"/>
          <span>{{canEdit?d.saveState:'历史轮次'}}</span>
          <button class="show-board" aria-label="查看答题卡" @click="showCard=!showCard"><PanelRight/></button>
        </header>
      <div ref="contentRef" class="review-content"><div class="review-sheet">
        <div v-if="round.index>=round.queue.length" class="empty-state"><h2 ref="headingRef" tabindex="-1">本轮已到末尾</h2><p>已完成 {{stats.done}} / {{stats.total}} 题，{{stats.pending}} 题待自评，{{stats.weak}} 题需要继续巩固。</p><div class="actions"><button class="primary" :disabled="!stats.weak||d.busy" @click="d.run(weakAgain)">只复习本轮待巩固题</button><button @click="d.run(()=>navigate(0))">回看本轮</button></div></div>
        <template v-else-if="question&&item"><div class="review-question"><div class="eyebrow">{{question.chapter}} · {{kinds[question.question_type]}} <span v-if="item.finished_at">{{ratings[item.mastery!]}}</span></div><h2 ref="headingRef" tabindex="-1" class="preserve">{{snapshot?.title}}</h2><p v-if="question.material" class="reading-material preserve">{{snapshot?.material}}</p><div v-if="question.question_type==='case_analysis'" class="case-questions"><article v-for="(part,i) in snapshot?.parts" :key="part.id"><h3>问题 {{i+1}}</h3><p class="preserve">{{part.title}}</p></article></div><SourcePreview v-if="snapshot?.source" :source="snapshot.source" :before-open="sourceOpen"/><div v-if="snapshot?.attachments.length" class="images"><AssetPreview v-for="path in snapshot.attachments" :key="path" :path="path" thumbnail/></div></div>
          <section v-if="conflict?.id===question.id" class="review-prior-hint" role="alert">
            <b v-if="conflict.closed">这一轮复习已结束或已另开新轮。本页输入还在，请先复制需要的文字。</b>
            <b v-else>这道题还有一份已存内容。本页输入已保留，请核对后选择。</b>
            <template v-if="conflict.saved">
              <p class="preserve">已存内容　{{(round.method==='oral'?conflict.saved.note:answerText(question,conflict.saved.draft))||'（空白）'}}</p>
              <div class="actions"><button :disabled="d.busy" @click="d.run(()=>resolveConflict(false))">{{conflict.closed?'放弃本页输入，查看历史':'采用已存内容'}}</button>
              <button v-if="!conflict.closed&&!conflict.saved.attempt_id" :disabled="d.busy" @click="d.run(()=>resolveConflict(true))">保存本页内容</button></div>
            </template>
            <button v-else class="link" @click="d.run(()=>readConflict(question!.id))">重新核对</button>
          </section>
          <p v-if="round.method==='written'&&!item.attempt_id&&prior?.missed_points.length" class="review-prior-hint">这题上次有漏项，先独立作答，提交后再看具体要点。</p>
          <div class="review-answer-layout" :class="{'compare-ready':round.method==='written'&&attempt&&expanded&&!longForm}">
          <div v-if="round.method==='written'" class="review-answer" :class="{submitted:!!attempt}"><div class="panel-heading">{{item.attempt_id?'本轮书面作答':'独立书面盲答'}}<span>{{item.attempt_id?'已提交':d.saveState}}</span></div>
            <template v-if="!item.attempt_id&&canEdit"><div v-if="question.question_type==='case_analysis'" class="case-inputs"><label v-for="(part,i) in question.parts" :key="part.id">问题 {{i+1}}<SpeechInput :d="d" :context="speechContext(part.id)" :value="item.draft.parts?.[part.id]||''" @text="value=>voiceEdit(value,part.id)"/><textarea :readonly="d.busy||d.speech.matches(speechContext(part.id))" :value="item.draft.parts?.[part.id]||''" @input="editPart(part.id,($event.target as HTMLTextAreaElement).value)"/></label></div>
              <div v-else-if="subjective(question.question_type)" class="voice-answer-field"><SpeechInput :d="d" :context="speechContext()" :value="item.draft.text" @text="voiceEdit"/><textarea :readonly="d.busy||d.speech.matches(speechContext())" class="answer-input" :class="{'essay-input':question.question_type==='essay'}" aria-label="本轮书面答案" :value="item.draft.text" @input="edit({text:($event.target as HTMLTextAreaElement).value,choices:[],parts:{}})" placeholder="先独立回忆。输入的内容会自动保存。"/></div>
              <div v-else class="choice-list"><label v-for="option in question.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:question.options" :key="option.id" :class="{chosen:item.draft.choices.includes(option.id)}"><input :type="question.question_type==='multiple_choice'?'checkbox':'radio'" name="review-choice" :disabled="d.busy" :checked="item.draft.choices.includes(option.id)" @change="select(option.id)"/><b v-if="question.question_type!=='true_false'">{{option.id}}.</b> {{option.text}}</label></div>
              <p v-if="item.peeked" class="muted small">本次作答前看过参考答案</p></template>
            <p v-else-if="attempt" class="preserve review-written-answer">{{answerText(attempt.question_snapshot,attempt.answer)}}</p><p v-else class="muted">本题尚未提交书面答案。</p>
            <div v-if="match!==null" class="match-line"><b>文字覆盖参考 {{match}}%</b><span class="muted small">仅比较用字，不判断语义正确性，掌握程度由你自评。</span></div>
          </div>
          <div v-else class="review-oral"><p>先口述答案，或在心里说明理由和适用场景。笔记会自动保存，核对答案后再自评。</p><label>理解笔记（选填）<textarea :value="item.note" :disabled="!canEdit||d.busy" maxlength="2000" @input="edit(item!.draft,($event.target as HTMLTextAreaElement).value)" placeholder="例如：为什么这样答？实际工作中何时会用到？" rows="3"/></label></div>
          <button v-if="!expanded" ref="referenceExpandButton" class="reference-toggle" aria-expanded="false" @click="toggleReference">{{question.question_type==='essay'?'参考范文':'参考答案与解析'}}</button>
          <div v-if="expanded" class="review-reference"><div class="panel-heading"><span>参考答案与解析</span><button ref="referenceCollapseButton" aria-expanded="true" @click="toggleReference">收起答案与解析</button></div><p v-if="attempt&&snapshot?.question_type==='short_answer'" class="muted small">勾选本次漏掉或记错的要点</p><template v-if="snapshot?.question_type==='case_analysis'"><article v-for="(part,i) in snapshot.parts" :key="part.id"><h3>问题 {{i+1}}</h3><p class="preserve">{{part.reference}}</p><p v-if="part.explanation" class="preserve muted">{{part.explanation}}</p></article></template><div v-else-if="snapshot?.question_type==='short_answer'" class="reference-points"><label v-for="line in referenceLines" :key="line.index" :class="{missed:missedPoints.includes(line.index)}"><input v-if="attempt&&!line.text.trim().startsWith('【')" type="checkbox" :checked="missedPoints.includes(line.index)" :disabled="d.busy||!canEdit" @change="d.run(()=>missed(line.index))"/><span>{{line.text}}</span><small v-if="attempt?.previous_missed_points.includes(line.index)" class="previous-missed">上次漏项</small></label></div><p v-else class="preserve">{{referenceText}}</p><p v-if="attempt&&missedPoints.length&&snapshot?.question_type==='short_answer'" class="muted small review-missed-hint">已保存 {{missedPoints.length}} 项本次漏项。若要加入待巩固题复习，请将本轮自评标为“不会”“不熟”或“基本掌握”。</p><p v-if="snapshot?.explanation" class="preserve muted">解析：{{snapshot.explanation}}</p></div>
          </div>
          <article v-if="attempt" class="compact-feedback">
            <div class="feedback-line"><strong>{{longForm?'本地写作反馈':subjective(question.question_type)?'本地要点评阅':'客观题判定'}}</strong><span class="feedback-status" :class="{'save-error':reviewJob?.status==='failed'}">{{['queued','running'].includes(reviewJob?.status||'')?'正在评阅，可继续下一题':reviewJob?.status==='failed'?'评阅失败：'+reviewJob.data.message:reviewJob?.status==='paused'?'评阅已暂停，答案已保存':attempt.evaluation?attempt.evaluation.summary:'暂未评阅，可对照答案自评'}}</span><button v-if="subjective(question.question_type)" :disabled="d.busy||!d.aiStatus.enabled||!d.aiStatus.ready||['queued','running'].includes(reviewJob?.status||'')" :data-tooltip="!d.aiStatus.enabled?'请先在「设置 → 模型管理」中启用 AI 评阅':''" @click="d.run(evaluate)">{{['queued','running'].includes(reviewJob?.status||'')?'评阅中…':reviewJob?.status==='failed'?'重试评阅':attempt.evaluation?'重新评阅':'开始本题评阅'}}</button><button v-if="canEdit" :disabled="d.busy" @click="d.run(repeatThis)">再练本题</button></div>
            <details v-if="attempt.evaluation" :key="attempt.id" class="feedback-details"><summary>查看评阅详情<span v-if="attempt.evaluation.score!=null"> · 要点覆盖参考 {{attempt.evaluation.score}}%</span></summary><p v-if="['failed','paused','queued','running'].includes(reviewJob?.status||'')">上次结果：{{attempt.evaluation.summary}}</p><div v-for="point in attempt.evaluation.points||[]" :key="point.index" class="evaluation-point"><b>{{point.criterion||((point.index+1)+'．'+evaluationLabels[point.status])}}</b><span>{{point.reason||point.comment}}</span><q v-if="point.evidence">{{point.evidence}}</q></div><p class="muted small">评阅仅供参考，由你确认本次掌握程度。</p></details>
          </article>
          <div v-if="item.attempt_id&&prior" class="review-prior"><button @click="priorOpen=!priorOpen">{{priorOpen?'隐藏':'查看'}}复习前的作答</button><p v-if="priorOpen" class="preserve">{{answerText(prior.question_snapshot,prior.answer)}}</p></div>
        </template>

        </div></div>
    <footer class="assessment-footer">
      <div class="assessment-toolbar" role="group" aria-label="复习操作">
        <div class="assessment-navigation"><button :disabled="d.busy||round.index<=0" @click="d.run(()=>navigate(round!.index-1))"><ChevronLeft/>上一题</button><span class="assessment-position">{{Math.min(round.index+1,round.queue.length)}} / {{round.queue.length}}</span><button :disabled="d.busy||round.index>=round.queue.length" @click="d.run(()=>navigate(round!.index+1))">下一题<ChevronRight/></button></div>
        <MasteryPicker v-if="item&&(round.method==='oral'&&item.revealed||round.method==='written'&&item.attempt_id)" :value="item.mastery" :disabled="!canEdit||d.busy" :hint="!canEdit?'本轮已结束':round.index+1===round.queue.length?'自评后查看本轮结果':'保存后进入下一题'" @choose="assess"/>
        <div v-else-if="item&&canEdit" class="assessment-submit"><button class="primary" :disabled="d.busy" @click="d.run(round!.method==='written'?submit:reveal)">{{round.method==='written'?'提交答案':'核对答案'}}</button><span>{{round.method==='written'?'提交后，对照答案再自评':'先独立回忆，再核对答案'}}</span></div>
        <span v-else class="assessment-end">本轮已到末尾，可回看复习记录</span>
      </div>
    </footer>

      </div>
      <aside class="live-aside" :class="{shown:showCard}" aria-label="复习答题卡">
        <header><b>本轮复习</b><button @click="d.run(async()=>{await flushReview();openSettings()})">复习设置</button>
          <button class="show-board" aria-label="收起答题卡" @click="showCard=false"><PanelRight/></button>
        </header>
      <div class="review-chapter-menu">
        <button class="review-chapter-trigger" :aria-expanded="chapterPopover" aria-label="查看本轮章节" @click="chapterPopover=!chapterPopover"><ListTree aria-hidden="true"/>{{round.chapters.length}} 个章节<span class="chapter-trigger-action">查看</span></button>
        <div v-if="chapterPopover" class="review-chapter-popover" role="dialog" aria-label="本轮所选章节"><div class="review-chapter-popover-title">本轮章节</div><div class="review-chapter-popover-list"><span v-for="ch in round.chapters" :key="ch">{{ch}}</span></div></div>
      </div>

        <div class="aside-info"><span>{{round.order==='random'?'随机顺序':'章节顺序'}}</span>
      <button v-if="canEdit" class="review-shuffle" :disabled="d.busy||round.queue.length<2" data-tooltip="重新排列本轮全部题目并从第一题开始，保留草稿、作答和自评" @click="d.run(reshuffle)"><Shuffle/>重新打乱</button>

        </div>
        <header class="board-title"><b>答题卡</b><span>已完成 {{stats.done}} / {{stats.total}}</span></header>
        <div class="search"><Search/><input v-model="search" aria-label="搜索复习题目" placeholder="搜索题号或关键词"/></div>
        <div ref="directoryRef" class="live-grid">
          <button v-for="row in directory" :key="row.q!.id" :title="row.q!.title"
            :aria-label="'第 '+(row.index+1)+' 题 '+itemStatus(row.item)"
            :class="{current:row.index===round.index,answered:row.item.finished_at,pending:row.item.attempt_id&&!row.item.mastery}"
            @click="d.run(()=>navigate(row.index));showCard=false">{{row.index+1}}</button>
        </div>
        <p v-if="!directory.length" class="empty-small">没有匹配的题目</p>
        <div class="aside-info"><span>待自评 {{stats.pending}}</span><span>待巩固 {{stats.weak}}</span></div>
      </aside>
    </div>
  </template>
</section>
</template>
