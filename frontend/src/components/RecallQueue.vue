<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowRight,RotateCcw,Shuffle} from 'lucide-vue-next'
import {activeCourses,entry,lessons,notePlace,notePoint,type DeskData,type Point} from '../course'
import {dailyIndex,target,type DailyItem,type DailyTarget} from '../daily'
import {inquiryDay,inquiryReady,inquiryUpdates,listInquiries,openInquiry,recallBanks,recallSelection as group,sourceKinds,
  type InquirySummary,type RecallBank} from '../inquiry'
import {protectDraft} from '../studyDrafts'
import RecallCard,{type RecallChoice as Choice} from './RecallCard.vue'
import type {Bank} from '../types'

const props=defineProps<{data:DeskData;banks:Bank[];bankId:string}>()
const emit=defineEmits<{open:[point:Point];article:[target:DailyTarget];review:[bankId:string]}>()
const scope=ref(group.value?.scope||''),loading=ref(false),failures=ref<string[]>([])
const days=shallowRef<DailyItem[]>([]),questions=shallowRef<InquirySummary[]>([]),banks=shallowRef<RecallBank[]>([])
const today=ref(inquiryDay()),size=ref(8)
const allowed=computed(()=>!!props.data.generation&&inquiryReady.value&&!props.data.exam)
const page=ref<HTMLElement>(),pending=ref<'reset'|'another'>()
const drafts=computed(()=>Object.values(group.value?.drafts||{}).filter(text=>text.trim()))
protectDraft('今天回想',()=>drafts.value.length?drafts.value:undefined)
let request:AbortController|undefined
let suggest=true

async function refresh(){
  request?.abort()
  const controller=request=new AbortController(),generation=props.data.generation
  days.value=[];questions.value=[];banks.value=[];failures.value=[];loading.value=false
  if(!allowed.value)return
  loading.value=true
  // 每种来源单独读取。题库仅取统计摘要，不为回想预先取题解，不创建轮次。
  const [daily,items,summary]=await Promise.allSettled([
    dailyIndex(true,'',controller.signal),listInquiries({view:'all',limit:200},controller.signal),recallBanks(controller.signal)
  ])
  if(controller.signal.aborted||generation!==props.data.generation||!allowed.value)return
  today.value=inquiryDay()
  if(daily.status==='fulfilled'&&(!daily.value.generation||daily.value.generation===generation)){
    days.value=daily.value.items;today.value=daily.value.today||today.value
  }else failures.value.push('每日阅读')
  if(items.status==='fulfilled')questions.value=items.value.items
  else failures.value.push('个人问题')
  if(summary.status==='fulfilled')banks.value=summary.value
  else failures.value.push('题库复习')
  if(group.value&&group.value.day!==today.value&&!drafts.value.length){group.value=undefined;suggest=true}
  if(!group.value&&scope.value&&!categories.value.includes(scope.value))scope.value=''
  loading.value=false
  if(!group.value&&suggest&&ordered.value.length)start(3)
  else if(group.value?.cursor)void showCurrent()
}
watch([allowed,()=>props.data.generation,inquiryUpdates],refresh,{immediate:true})
function checkDay(){
  if(inquiryDay()!==today.value&&!loading.value)void refresh()
}
window.addEventListener('focus',checkDay)
onBeforeUnmount(()=>{request?.abort();window.removeEventListener('focus',checkDay)})

const choices=computed<Choice[]>(()=>{
  if(!allowed.value)return []
  const choices:Choice[]=[]
  for(const item of days.value){
    if(!item.available)continue
    const key=JSON.stringify(['daily',item.channel,item.date,item.issue,item.version,item.contentVersion])
    const due=item.recall&&item.review?.due&&item.review.due<=today.value
    const marked=item.reflection==='deeper'||item.reflection==='unsure'
    if(!due&&!marked&&!item.favorite&&!item.clipCount&&!item.noted&&!item.read)continue
    const category=due?'每日回忆':marked?'再想一想':item.favorite?'个人标记':'已读与摘录'
    const reason=due?'按上次安排再想一次':marked?(item.reflection==='deeper'?'想深入了解':'还有疑问'):
      item.favorite?'收藏的文章':item.clipCount?item.clipCount+' 条摘录':item.noted?'有随手记':'已经读完'
    choices.push({key,category,daily:item,title:item.title,reason:'每日阅读 · 第 '+item.issue+' 篇 · '+reason,
      action:due?'回忆文章':'回看原文',open:()=>emit('article',due?target(item,'recall'):{...target(item,'read'),preview:true})})
  }
  const names=new Map(props.banks.map(bank=>[bank.id,bank.title]))
  for(const bank of [...banks.value].sort((a,b)=>Number(b.bankId===props.bankId)-Number(a.bankId===props.bankId))){
    const title=names.get(bank.bankId)
    if(!title)continue
    if(bank.roundId){
      choices.push({key:'round:'+bank.roundId,category:'未完成轮次',title,
        reason:'本轮 '+bank.roundTotal+' 题，还有 '+bank.roundRemaining+' 题未完成'+(bank.weak?' · 题库另有待巩固标记':''),
        action:'继续原轮次',open:()=>emit('review',bank.bankId)})
    }else if(bank.weak>0){
      choices.push({key:'bank:'+bank.bankId,category:'错题复习',title,
        reason:bank.weak+' 道已作答的题待巩固。到复习页选择范围后再开始。',action:'选择复习范围',open:()=>emit('review',bank.bankId)})
    }
  }
  const courses=new Map(activeCourses(props.data).map(course=>[course.id,course]))
  for(const row of props.data.records){
    const course=courses.get(row.course_id),lesson=lessons(course).find(l=>l.id===row.lesson_id)
    if(!course||!lesson)continue
    const point=entry(course,lesson),source=course.title+' · '+lesson.title
    const key=JSON.stringify([course.id,lesson.id])+':'
    for(const [question,attempt] of Object.entries(row.practice||{})){
      if(!attempt.review&&!attempt.submitted)continue
      const snapshot=attempt.question||lesson.questions?.find(q=>q.id===question)
      const identity=JSON.stringify([question,attempt.id,snapshot?.version])
      choices.push({key:key+'quiz:'+identity,category:'随堂题',attempt,title:snapshot?.title||lesson.title,reason:source,
        action:attempt.submitted?'对照原回答':'回到随堂题',open:()=>emit('open',{...point,tab:'quiz',question,review:!!attempt.review,revisit:{}})})
    }
    for(const note of row.notes){
      if(!note.resource_id&&!note.handout_id)continue
      choices.push({key:key+'note:'+note.id,category:'课堂片段',title:lesson.title,note:note.body,
        reason:course.title+' · 笔记位置 '+notePlace(note,lesson),action:'回看片段',open:()=>emit('open',notePoint(point,note))})
    }
    for(const resource of lesson.resources){
      const handoutKey=row.resource_keys[resource.id],page=row.bookmarks?.[handoutKey]
      if(!page||!handoutKey||resource.kind!=='pdf')continue
      choices.push({key:key+'mark:'+handoutKey+':'+page,category:'个人标记',title:resource.title,reason:source+' · 书签第 '+page+' 页',
        action:'回看书签',open:()=>emit('open',{...point,revisit:{handoutId:resource.id,handoutKey,page}})})
    }
    if(row.starred)choices.push({key:key+'star',category:'个人标记',title:lesson.title,reason:course.title+' · 收藏的小节',
      action:'回看课程',open:()=>emit('open',{...point,revisit:{}})})
  }
  for(const question of questions.value){
    if(question.paused||question.archived)continue
    const prior=!!(question.current.trim()||question.initial.trim())
    const source=question.source
    const origin=source&&[source.courseTitle||sourceKinds[source.kind],source.issue&&'第 '+source.issue+' 篇',
      source.page&&'第 '+source.page+' 页'].filter(Boolean).join(' · ')
    choices.push({key:'question:'+question.id,category:'我的问题',inquiry:question,title:question.title,
      reason:['我的问题',origin,question.pinned?'已置顶':''].filter(Boolean).join(' · '),
      action:prior?'凭记忆回答':'写下初步解释',open:()=>openInquiry(question.id,'recall')})
  }
  return choices
})
const categories=computed(()=>Array.from(new Set(choices.value.map(item=>item.category))))
// 先排出一题、一个问题和一篇文章。缺少某类时由其他真实记录补充。
const ordered=computed(()=>{
  const available=scope.value?choices.value.filter(item=>item.category===scope.value):choices.value
  const first=[
    available.find(c=>c.attempt?.review&&c.attempt.submitted)||available.find(c=>c.attempt?.submitted)||available.find(c=>c.attempt),
    available.find(c=>c.inquiry&&(c.inquiry.current.trim()||c.inquiry.initial.trim()))||available.find(c=>c.inquiry),
    available.find(c=>c.daily&&c.category==='每日回忆')||available.find(c=>c.daily?.clipCount)||available.find(c=>c.daily)
  ]
  const list=first.filter((item):item is Choice=>!!item)
  const buckets=categories.value.map(category=>available.filter(item=>item.category===category&&!first.includes(item)))
  for(let i=0;buckets.some(items=>items.length>i);i++)for(const items of buckets)if(items[i])list.push(items[i])
  return list
})
const cards=computed(()=>group.value?.keys.map(key=>({key,choice:choices.value.find(item=>item.key===key)}))||[])
async function showCurrent(){
  await nextTick()
  const active=page.value?.querySelector<HTMLElement>('[aria-current="step"],.recall-summary')
  if(!active)return
  active.focus({preventScroll:true})
  active.scrollIntoView({block:'nearest'})
}
function start(count:number,first?:Choice){
  const all=ordered.value
  if(!all.length||loading.value)return
  const last=group.value?.keys.at(-1)
  let index=first?all.indexOf(first):last?all.findIndex(choice=>choice.key===last)+1:0
  if(index<0)index=0
  const keys=[...all.slice(index),...all.slice(0,index)].slice(0,count).map(choice=>choice.key)
  group.value={day:today.value,keys,cursor:0,reviewed:[],scope:scope.value,drafts:{}}
  if(!suggest)void showCurrent()
  suggest=false
}
function draft(key:string,value:string){
  if(!group.value||!allowed.value)return
  group.value.drafts??={}
  const entries=group.value.drafts
  if(value)entries[key]=value
  else delete entries[key]
}
function advance(remembered:boolean){
  const state=group.value
  if(!state||state.cursor>=state.keys.length)return
  const key=state.keys[state.cursor]
  state.reviewed=state.reviewed.filter(id=>id!==key)
  if(remembered)state.reviewed.push(key)
  state.cursor++
  void showCurrent()
}
function previous(){
  if(!group.value||!group.value.cursor)return
  group.value.cursor--
  void showCurrent()
}
function changeGroup(action:'reset'|'another',confirmed=false){
  if(!confirmed&&drafts.value.length){
    pending.value=action
    void nextTick(()=>page.value?.querySelector<HTMLElement>('.recall-discard')?.focus())
    return
  }
  pending.value=undefined
  if(action==='another'&&group.value&&ordered.value.length){start(group.value.keys.length);return}
  group.value=undefined
  suggest=false
  if(!categories.value.includes(scope.value))scope.value=''
  void nextTick(()=>page.value?.querySelector('select')?.focus())
}
watch(scope,()=>{size.value=8})
</script>

<template>
  <section ref="page" class="ui iq recall" aria-label="今天回想">
    <p v-if="!allowed" class="iq-hint">正式考试期间回想入口暂时关闭。交卷后可以继续。</p>
    <template v-else>
      <header class="iq-line">
        <div><h1>今天 · 回想 <span lang="en">Recall Mode</span></h1><p>先尝试独立回忆，再展开对照旧理解</p></div>
        <button v-if="group" class="plain" :disabled="loading" @click="changeGroup('reset')"><RotateCcw/>重新选一组</button>
        <select v-else v-model="scope" aria-label="回想来源">
          <option value="">所有来源</option><option v-for="category in categories" :key="category">{{category}}</option>
        </select>
      </header>
      <div v-if="pending" tabindex="-1" class="iq-row iq-hint recall-discard" role="alert">
        <span>换组会清除这一组临时写下的回忆。</span>
        <button @click="pending=undefined;showCurrent()">保留文字</button>
        <button @click="pending&&changeGroup(pending,true)">清除并换组</button>
      </div>
      <p v-else-if="group&&group.day!==today" class="iq-hint">上一组还留有临时文字。可以继续回想，或重新选择今天的一组。</p>
      <div v-if="failures.length" class="iq-row" role="alert">
        <span>{{failures.join('、')}}暂时无法读取，其他来源仍可使用。</span><button class="link" @click="refresh">重试</button>
      </div>
      <p v-if="loading" role="status">正在读取学习记录…</p>
      <template v-else-if="group">
        <div class="recall-paper" v-if="group.cursor<group.keys.length">
          <RecallCard v-for="({key,choice},index) in cards" :key="key" :choice="choice" :index="index" :count="cards.length"
            :generation="data.generation" :active="index===group.cursor" :reviewed="group.reviewed.includes(key)"
            :draft="group.drafts?.[key]||''" @draft="text=>draft(key,text)" @previous="previous" @advance="advance" @article="item=>emit('article',item)"/>
        </div>
        <article v-else class="recall-paper recall-summary" tabindex="-1">
          <span class="iq-caption">本组结束</span>
          <h3>自己回想了 {{group.reviewed.length}} 项</h3>
          <p v-if="group.keys.length>group.reviewed.length">其余 {{group.keys.length-group.reviewed.length}} 项暂时跳过，之后可以再想。</p>
          <div class="iq-row"><button @click="changeGroup('reset')">回到候选列表</button>
            <button v-if="drafts.length" @click="group.cursor=0;showCurrent()">回看写下的文字</button>
            <button v-if="ordered.length" class="primary" @click="changeGroup('another')"><Shuffle/>再来一组</button></div>
        </article>
      </template>
      <template v-else-if="ordered.length">
        <div class="iq-row recall-actions">
          <button class="primary" @click="start(1)">回想一个</button>
          <button :disabled="ordered.length<3" @click="start(3)">回想三个</button>
          <button @click="start(5)">完成一小组 <small>{{Math.min(5,ordered.length)}} 项</small></button>
        </div>
        <div class="recall-options">
          <button v-for="choice in ordered.slice(0,size)" class="plain" :key="choice.key" @click="start(1,choice)">
            <span class="iq-caption">{{choice.category}}</span>
            <span><b>{{choice.title}}</b><small>{{choice.reason}}</small></span>
            <ArrowRight/>
          </button>
        </div>
        <button v-if="size<ordered.length" class="link" @click="size+=12">查看更多</button>
      </template>
      <p v-else class="iq-hint">{{scope?'这个来源还没有适合回想的内容。':'目前没有可回想的记录。可以先读一篇文章、标记一段课堂内容，或记下自己的问题。'}}</p>
      <small v-if="group||ordered.length">这里的回忆只在本窗口临时保留，换组或关闭窗口后清除。跳过、回看和“我想过了”不计分，也不会更改复习安排。正式作答由原页面记录。</small>
    </template>
  </section>
</template>
<style scoped>
.recall{display:flex;flex-direction:column;gap:24px;max-width:824px;margin:0 auto;padding:3px 0 45px;container-type:inline-size}
.recall header{margin-bottom:8px}
.recall header h1{font:600 27px/1.45 var(--font-ui);letter-spacing:.01em}
.recall header h1 span{font:400 13px/1.5 var(--font-ui);color:var(--iq-brass);white-space:nowrap;margin-left:5px}
.recall header p,.recall .recall-summary p{color:var(--ui-muted);margin-top:8px;line-height:1.8}
.recall header button{color:var(--ui-muted);font-size:13px}
.recall header select{width:auto}
.recall .recall-actions button{padding:8px 18px}
.recall .recall-actions small{font-weight:400}
.recall .recall-options,.recall .recall-summary{background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:8px}
.recall .recall-paper{display:grid;grid-template-columns:minmax(0,1fr);gap:24px}
.recall .recall-summary{padding:clamp(20px,4vw,40px);gap:15px}
.recall .recall-summary h3{font:600 24px/1.6 var(--iq-serif)}
.recall .recall-discard:focus,.recall .recall-summary:focus{outline:2px solid var(--ui-accent);outline-offset:3px}
.recall .recall-options button.plain{padding:19px 23px;display:grid;grid-template-columns:105px minmax(0,1fr) auto;text-align:left;white-space:normal;width:100%;gap:16px;line-height:1.65;border:0;border-radius:0}
.recall .recall-options button+button{border-top:1px solid var(--ui-line)}
.recall .recall-options b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-weight:600}
.recall .recall-options small{display:block;margin-top:4px}
.recall>small{color:var(--ui-muted);line-height:1.8}
@container(max-width:590px){
  .recall header h1{font-size:23px}
  .recall header{margin-bottom:0}
  .recall .recall-paper{gap:16px}
  .recall .recall-options button.plain{grid-template-columns:minmax(0,1fr) auto;gap:4px 13px;padding:16px}
  .recall .recall-options .iq-caption{grid-column:1/-1}
}
</style>
