<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {BookOpen,ChevronLeft,ChevronRight,Download,Feather,FlaskConical,MessagesSquare,Newspaper,NotebookPen,SquarePen} from 'lucide-vue-next'
import {native} from '../api'
import {
  captureInquiry,guardInquiryExit,inquiryDate,inquiryDay,inquiryError,inquiryGeneration,inquiryJournalState,
  inquiryReady,inquiryUpdates,inquiryWriter,InquiryNotice,listInquiryReminders,openInquiry,
  previewInquirySource,sourcePlace,weeklyInquiries,type InquiryDetail,type InquiryReminder
} from '../inquiry'
import {changedLater,journalMarkdown,journalMoments,journalRevisionNote,periodDates,type LearningMoment,type Period} from '../inquiryJournal'
import InquiryOverlay from './InquiryOverlay.vue'

const props=defineProps<{activities:LearningMoment[];readingBusy:boolean;readError:string}>()
const emit=defineEmits<{retry:[];history:[]}>()
const initial=inquiryJournalState.value
const today=ref(inquiryDay()),dates=periodDates('week',today.value)
const period=ref<Period>(initial?.period||'week'),fromDay=ref(initial?.fromDay||dates[0]),toDay=ref(initial?.toDay||dates[1])
const view=ref<'journal'|'works'|'reminders'>(initial?.view||'journal'),limit=ref(initial?.limit||12)
const rows=shallowRef<InquiryDetail[]>([]),notes=shallowRef<InquiryReminder[]>([]),container=ref<HTMLElement>()
const loading=ref(false),error=ref(''),noteError=ref(''),query=ref(initial?.query||''),selected=ref<string[]>([...initial?.selected||[]])
const includeLearning=ref(initial?.includeLearning??false),includeNotes=ref(initial?.includeNotes??false),activityLimit=ref(initial?.activityLimit||8)
const draft=ref(''),preview=ref(false),saving=ref(false),exportError=ref(''),exportMessage=ref(''),dirty=ref(false),discard=ref(false)
const writer=inquiryWriter<InquiryReminder>('/reminders')
protectDraft('成果册编辑',()=>dirty.value?[draft.value]:undefined)
let request:AbortController|undefined,restore=initial?.scroll||0
const rangeValid=computed(()=>!!fromDay.value&&!!toDay.value&&fromDay.value<=toDay.value)
const currentPeriod=computed(()=>fromDay.value<=today.value&&toDay.value>=today.value)
const entries=computed(()=>rows.value.map(row=>({row,events:journalMoments(row,fromDay.value,toDay.value)}))
  .filter(entry=>entry.events.length).sort((a,b)=>Date.parse(b.events.at(-1)!.stamp)-Date.parse(a.events.at(-1)!.stamp)))
const keyword=computed(()=>query.value.trim().toLowerCase())
function matches(...fields:string[]){
  return !keyword.value||fields.some(text=>text.toLowerCase().includes(keyword.value))
}
const visible=computed(()=>entries.value.filter(({row,events})=>matches(row.title)||
  events.some(e=>matches(inquiryDay(e.stamp),e.label,e.text,...e.context,...e.sources.map(sourcePlace)))))
const feature=computed(()=>{
  const entry=visible.value.find(item=>item.events.some(e=>e.type==='explain')&&item.events.some(e=>e.sources.length))||visible.value[0]
  if(!entry)return
  const {row,events}=entry
  const updated=events.filter(e=>e.type==='explain'||e.type==='check').at(-1)
  const before=row.versions.filter(v=>v.kind==='explain'&&Date.parse(v.createdAt)<Date.parse(updated?.stamp||events[0].stamp)).at(-1)
  const refs=updated?.sources.length?updated.sources:events.filter(e=>e.type==='evidence').flatMap(e=>e.sources)
  const first=changedLater(row,toDay.value)?'':row.initial
  return {row,updated,before,first,refs:refs.slice(0,4)}
})
const labels={lesson:'课程活动',note:'课堂笔记',quiz:'随堂题',lab:'一次实验',daily:'每日阅读'}
const inPeriod=computed(()=>notes.value.filter(item=>{
  const day=inquiryDay(item.updatedAt)
  return day>=fromDay.value&&day<=toDay.value&&matches(day,item.next,sourcePlace(item.source),item.nextDone?'已处理':'留给下次')
}))
const activities=computed(()=>props.activities.filter(item=>item.day>=fromDay.value&&item.day<=toDay.value&&
  matches(item.day,labels[item.kind],item.title,item.action)))
const icons={lesson:BookOpen,note:NotebookPen,quiz:SquarePen,lab:FlaskConical,daily:Newspaper}
const reminder=computed(()=>inPeriod.value.find(note=>!note.nextDone))
// 同一条记录只出现一次。先从当前已展示范围选不同类型，其他记录仍按更新时间排列。
const trail=computed(()=>{
  const all=activities.value.slice(0,activityLimit.value)
  const picks:LearningMoment[]=[]
  for(const item of all){
    if(!picks.some(p=>p.kind===item.kind))picks.push(item)
    if(picks.length===(reminder.value?2:3))break
  }
  return {picks,rest:all.filter(item=>!picks.includes(item))}
})
const learning=computed(()=>activities.value.map(v=>'- '+v.day+'　'+v.title.replace(/[\r\n]+/g,' ')).join('\n'))
const hasExport=computed(()=>!(includeLearning.value&&props.readingBusy||error.value&&selected.value.length||noteError.value&&includeNotes.value)&&
  !!(selected.value.length||includeLearning.value&&activities.value.length||includeNotes.value&&inPeriod.value.length))
const outsideSelection=computed(()=>{
  const displayed=new Set(visible.value.map(entry=>entry.row.id))
  return selected.value.filter(id=>!displayed.has(id)).length
})
function updateToday(){today.value=inquiryDay()}
window.addEventListener('focus',updateToday)
function changeRange(next:Period,step=0){
  updateToday()
  period.value=next
  if(next!=='custom')[fromDay.value,toDay.value]=periodDates(next,step?fromDay.value:today.value,step)
}
async function load(){
  request?.abort()
  if(!restore)restore=container.value?.scrollTop||0
  const controller=request=new AbortController()
  rows.value=[];notes.value=[];error.value='';noteError.value='';loading.value=false
  if(!inquiryReady.value||!rangeValid.value)return
  loading.value=true
  const [data,reminders]=await Promise.allSettled([weeklyInquiries(fromDay.value,toDay.value,controller.signal),listInquiryReminders(controller.signal)])
  if(controller.signal.aborted)return
  if(data.status==='fulfilled'){
    rows.value=data.value
    const available=new Set(entries.value.map(e=>e.row.id))
    selected.value=selected.value.filter(id=>available.has(id))
  }else error.value='本期问题暂时无法读取。'+inquiryError(data.reason)
  if(reminders.status==='fulfilled')notes.value=reminders.value
  else noteError.value='留话暂时无法读取。'+inquiryError(reminders.reason)
  loading.value=false
}
watch(keyword,()=>{
  limit.value=12;activityLimit.value=8;exportMessage.value=''
  includeLearning.value=false;includeNotes.value=false
  if(container.value)container.value.scrollTop=0
})
watch([fromDay,toDay],()=>{
  limit.value=12;activityLimit.value=8;selected.value=[];query.value='';exportMessage.value=''
  includeLearning.value=false;includeNotes.value=false;restore=0
  if(container.value)container.value.scrollTop=0
})
watch([loading,()=>props.readingBusy],async()=>{
  if(!restore||loading.value||props.readingBusy||error.value)return
  await nextTick()
  if(container.value){container.value.scrollTop=restore;restore=0}
},{flush:'post'})
watch([inquiryReady,inquiryGeneration,inquiryUpdates,fromDay,toDay],load,{immediate:true})
onBeforeUnmount(()=>{
  request?.abort()
  window.removeEventListener('focus',updateToday)
  if(inquiryReady.value)inquiryJournalState.value={period:period.value,view:view.value,fromDay:fromDay.value,
    toDay:toDay.value,scroll:restore||container.value?.scrollTop||0,limit:limit.value,query:query.value,selected:[...selected.value],
    includeLearning:includeLearning.value,includeNotes:includeNotes.value,activityLimit:activityLimit.value}
})
guardInquiryExit(async()=>{
  await writer.settled()
  if(saving.value||preview.value&&dirty.value)throw new InquiryNotice('请先导出或关闭正在编辑的成果册。')
})
async function toggleNote(item?:InquiryReminder){
  if(writer.busy.value)return
  try{await writer.run(item?{source:item.source,next:item.next,nextDone:!item.nextDone,revision:item.revision}:undefined)}
  catch{/* 同一次操作只能按原回执核对 */}
}
function prepare(){
  if(!hasExport.value)return
  const chosenIds=new Set(selected.value)
  const chosen=entries.value.filter(({row})=>chosenIds.has(row.id))
  const summary=includeLearning.value&&learning.value?'## 课程与阅读\n\n'+learning.value:''
  draft.value=journalMarkdown(chosen,includeNotes.value?inPeriod.value:[],fromDay.value,toDay.value,summary)
  preview.value=true;dirty.value=false;discard.value=false;exportError.value='';exportMessage.value=''
}
function close(abandon=false){
  if(saving.value)return
  if(dirty.value&&!abandon){discard.value=true;return}
  preview.value=false;draft.value='';dirty.value=false;discard.value=false
}
async function save(){
  if(saving.value||!draft.value.trim())return
  const filename='知习学习成果册-'+fromDay.value+'-'+toDay.value+'.md'
  exportError.value='';saving.value=true
  try{
    if(window.__TAURI__){
      const saved=await native<string|null>('save_markdown_export',{filename,body:draft.value})
      if(!saved)return
      exportMessage.value='成果册已保存到你选择的位置。'
    }else{
      const url=URL.createObjectURL(new Blob([draft.value],{type:'text/markdown;charset=utf-8'}))
      const link=document.createElement('a')
      link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
      exportMessage.value='已发起 Markdown 下载，请核对浏览器保存结果。'
    }
    preview.value=false;dirty.value=false;draft.value=''
  }catch{exportError.value='未能保存成果册。编辑内容还在这里，请检查保存位置后重试。'}
  finally{saving.value=false}
}
</script>
<template>
  <section ref="container" class="ui iq iq-journal" aria-label="每周一页">
    <div class="iq-journal-body iq-column">
      <header class="iq-line iq-masthead">
        <div class="switcher" aria-label="周刊时段" role="group">
          <button :class="{active:period==='week' && currentPeriod}" @click="changeRange('week')">本周</button>
          <button :class="{active:period==='month' && currentPeriod}" @click="changeRange('month')">本月</button>
          <button :class="{active:period==='custom'}" @click="changeRange('custom')">自定义</button>
        </div>
        <div class="iq-row journal-dates">
          <template v-if="period!=='custom'">
            <button class="compact" aria-label="上一个时段" @click="changeRange(period,-1)"><ChevronLeft/></button>
            <small>{{fromDay.replaceAll('-','.')}}　—　{{toDay.replaceAll('-','.')}}</small>
            <button class="compact" aria-label="下一个时段" :disabled="toDay>=today" @click="changeRange(period,1)"><ChevronRight/></button>
          </template>
          <template v-else>
            <input v-model="fromDay" type="date" aria-label="开始日期">
            <span>至</span><input v-model="toDay" type="date" aria-label="结束日期">
          </template>
        </div>
        <div class="iq-controls">
          <input v-model="query" type="search" aria-label="检索本期内容" placeholder="检索本期内容">
          <button v-if="view!=='journal'" class="plain" @click="view='journal'"><BookOpen/>每周一页</button>
          <button v-if="view!=='reminders'" class="plain" @click="view='reminders'"><MessagesSquare/>留话</button>
          <button v-if="view!=='works'" @click="view='works'"><Feather/>整理成果册</button>
        </div>
      </header>
      <h1 v-if="view!=='journal'">{{view==='works'?'我的学习成果册':'留给下次的思路'}}</h1>
      <p v-if="!rangeValid" role="alert" class="error-text">请选择完整日期，起始日期应早于或等于结束日期。</p>
      <p v-else-if="!inquiryReady" class="iq-hint">个人回顾暂不可用。请等待资料库就绪，并在计时考试结束后查看。</p>
      <template v-else>
        <div v-if="error&&view!=='reminders'||noteError&&view!=='journal'" class="iq-row" role="alert">
          <span v-if="error&&view!=='reminders'" class="error-text">{{error}}</span>
          <span v-if="noteError&&view!=='journal'" class="error-text">{{noteError}}</span>
          <button class="link" @click="load">重新读取</button>
        </div>
        <template v-if="view==='journal'&&!loading">
          <section v-if="feature" class="iq-feature">
            <span class="iq-caption">{{period==='week' && currentPeriod?'本周主问题':'本期主问题'}}</span>
            <h2><button class="iq-inline" @click="openInquiry(feature.row.id)">{{feature.row.title}}</button></h2>
            <div v-if="feature.updated||feature.before||feature.first||feature.refs.length" class="iq-lead">
              <div class="iq-column">
                <h3>原猜想与理解变化</h3>
                <div v-if="feature.before||feature.first" class="iq-quote">
                  <small>{{feature.before?'上一次解释':'最初的想法'}}　{{inquiryDate(feature.before?.createdAt||feature.row.createdAt)}}</small>
                  <p class="iq-overflow">{{feature.before?.text||feature.first}}</p>
                </div>
                <div v-if="feature.updated" class="iq-quote">
                  <small>{{feature.updated.label}}　{{inquiryDate(feature.updated.stamp)}}</small>
                  <p class="iq-overflow">{{feature.updated.text}}</p>
                  <p v-for="line in feature.updated.context" :key="line" class="iq-subtle iq-overflow">{{line}}</p>
                </div>
                <button v-else class="iq-inline" @click="openInquiry(feature.row.id)">回到问题，写下目前的理解</button>
              </div>
              <div class="iq-column" v-if="feature.refs.length">
                <h3>{{feature.updated?.sources.length?'引用证据':'本期加入的证据'}}</h3>
                <button v-for="(source,i) in feature.refs" :key="i" class="iq-inline" @click="previewInquirySource(source,feature.row.id)">
                  {{i+1}}　{{sourcePlace(source)}}
                </button>
              </div>
            </div>
          </section>
          <section class="journal-activity" aria-label="课程与阅读">
            <div class="iq-line">
              <h3>{{period==='week' && currentPeriod?'本周':'本期'}}学习足迹</h3>
              <button class="iq-inline" @click="emit('history')">查看全部学习记录</button>
            </div>
            <div v-if="readError" class="iq-row" role="alert">
              <small>{{readError}}</small><button class="link" @click="emit('retry')">重新读取文章</button>
            </div>
            <p v-if="readingBusy" role="status" class="iq-subtle">正在读取本期阅读记录…</p>
            <p v-else-if="!activities.length&&!readError&&!reminder" class="iq-subtle">{{keyword?'本期没有匹配的课堂或阅读记录。':'这段时间还没有更新的课堂或阅读记录。'}}</p>
            <div v-if="trail.picks.length||reminder" class="journal-trail">
              <article v-for="item in trail.picks" :key="item.key" class="journal-link" :class="item.kind">
                <strong><component :is="icons[item.kind]"/>{{labels[item.kind]}}</strong>
                <button v-if="item.open" class="iq-inline" @click="item.open">{{item.title}}</button><span v-else>{{item.title}}</span>
                <small>{{item.day}} · {{item.action}}</small>
              </article>
              <article v-if="reminder" class="journal-link later">
                <strong><MessagesSquare/>下次留话</strong>
                <button class="iq-inline" @click="view='reminders'">{{reminder.next}}</button>
                <small>{{inquiryDate(reminder.updatedAt)}}</small>
              </article>
            </div>
            <small v-if="activities.length">按各项最近更新时间展示。回看时保留原续学位置。</small>
            <div v-for="item in trail.rest" :key="item.key" class="journal-link">
              <small>{{item.day}}</small>
              <button v-if="item.open" class="iq-inline" @click="item.open">{{item.title}}</button><span v-else>{{item.title}}</span>
              <small>{{item.action}}</small>
            </div>
            <button v-if="activityLimit<activities.length" class="link" @click="activityLimit+=12">查看更多课程与阅读（还有 {{activities.length-activityLimit}} 项）</button>
          </section>
        </template>
        <p v-if="loading" class="iq-subtle" role="status">正在整理这一段时间的记录…</p>
        <template v-else-if="view==='reminders'">
          <p v-if="!noteError&&!inPeriod.length" class="iq-subtle">{{keyword?'本期没有匹配的留话。':'这个时段没有新增或更新的留话。'}}</p>
          <article v-for="item in inPeriod" :key="item.id" class="iq-column iq-entry">
            <small>{{inquiryDate(item.updatedAt)}} · {{item.nextDone?'已处理':'留给下次'}}</small>
            <p class="iq-prose">{{item.next}}</p>
            <button class="iq-inline" @click="previewInquirySource(item.source)">{{sourcePlace(item.source)}}</button>
            <div class="iq-row">
              <button class="link" :disabled="writer.busy.value||writer.unknown.value" @click="captureInquiry(item.source,'note')">修改</button>
              <button :disabled="writer.busy.value||writer.unknown.value" @click="toggleNote(item)">{{item.nextDone?'重新打开':'已处理'}}</button>
            </div>
          </article>
          <div v-if="writer.error.value" class="iq-row" role="alert">
            <p class="error-text">{{writer.error.value}}</p>
            <button v-if="writer.unknown.value" @click="toggleNote()">核对本次保存</button>
            <button v-if="writer.conflict.value" @click="writer.conflict.value=false;writer.error.value='';load()">读取最新版</button>
          </div>
        </template>
        <template v-else>
          <section v-if="view==='works'" class="iq-column iq-hint">
            <p>选择希望保留的问题。{{keyword?'课程、阅读和留话只收录匹配的条目。':''}}导出前可以修改文字，原记录不会改变。</p>
            <div class="iq-row">
              <label v-if="activities.length" class="iq-option"><input type="checkbox" v-model="includeLearning">课程和阅读标题（{{activities.length}} 项）</label>
              <label v-if="inPeriod.length||includeNotes" class="iq-option"><input type="checkbox" v-model="includeNotes">本期留话（{{inPeriod.length}} 条）</label>
              <button class="link" :disabled="!visible.length" @click="selected=visible.map(e=>e.row.id)">全选当前结果</button>
              <button v-if="selected.length" class="link" @click="selected=[]">清除选择</button>
              <span class="iq-stretch"/>
              <button class="primary" :disabled="!hasExport" @click="prepare">预览与编辑{{selected.length?'（'+selected.length+' 个问题）':''}}</button>
            </div>
            <p v-if="outsideSelection&&!error" class="iq-subtle">还有 {{outsideSelection}} 个已选问题不在当前搜索结果中，预览时会一并列出。</p>
            <p v-if="readingBusy" class="iq-subtle" role="status">正在读取可选的阅读记录…</p>
            <div v-if="readError" class="iq-row" role="alert"><span>{{readError}}</span><button class="link" @click="emit('retry')">重新读取文章</button></div>
            <p v-if="exportMessage" role="status" class="iq-confirmed">{{exportMessage}}</p>
          </section>
          <h2 v-if="visible.length">我曾经是怎么想的</h2>
          <p v-else-if="!error" class="iq-subtle">{{keyword?'本期没有匹配的问题记录。':'这个时段还没有新问题、证据、解释或实践记录。'}}</p>
          <article v-for="entry in visible.slice(0,limit)" :key="entry.row.id" class="iq-column iq-entry">
            <div class="iq-row">
              <input v-if="view==='works'" type="checkbox" :value="entry.row.id" v-model="selected" :aria-label="'选择 '+entry.row.title">
              <h3 class="iq-stretch"><button class="iq-inline" @click="openInquiry(entry.row.id)">{{entry.row.title}}</button></h3>
            </div>
            <small v-if="changedLater(entry.row,toDay)">{{journalRevisionNote}}</small>
            <div class="iq-events">
              <section v-for="event in entry.events" :key="event.id" class="iq-moment">
                <div class="iq-metadata">{{inquiryDate(event.stamp)}}<br><b>{{event.label}}</b></div>
                <div class="iq-column">
                  <p v-if="event.text" class="iq-prose">{{event.text}}</p>
                  <p v-for="line in event.context" :key="line" class="iq-subtle">{{line}}</p>
                  <button v-for="(source,i) in event.sources" :key="i" class="iq-inline" @click="previewInquirySource(source,entry.row.id)">{{sourcePlace(source)}}</button>
                  <button v-if="!event.text&&!event.sources.length" class="iq-inline" @click="openInquiry(entry.row.id)">继续思考</button>
                </div>
              </section>
            </div>
          </article>
          <button v-if="visible.length>limit" class="link" @click="limit+=12">再看一些</button>
        </template>
      </template>
    </div>
    <InquiryOverlay v-if="preview" title="预览与编辑成果册" :locked="saving" wide @close="close()" @save="save">
      <p class="iq-subtle">只导出下方文字。保存为本机 Markdown 文件，不会发送给外部服务。</p>
      <textarea class="iq-export" v-model="draft" aria-label="成果册导出内容" :disabled="saving" @input="dirty=true;discard=false"/>
      <p v-if="exportError" class="error-text" role="alert">{{exportError}}</p>
      <p v-if="discard" class="iq-hint">还有编辑内容未导出。关闭后不会保留本次排版修改。</p>
      <template #actions>
        <button v-if="discard" @click="discard=false">继续编辑</button>
        <button :disabled="saving" @click="close(discard)">{{discard?'放弃本次编辑':'返回选择'}}</button>
        <button class="primary" :disabled="saving||!draft.trim()" @click="save"><Download/>{{saving?'正在保存…':'另存为 Markdown'}}</button>
      </template>
    </InquiryOverlay>
  </section>
</template>
<style scoped>
.iq-journal{display:flex;min-height:0;flex:1;overflow:auto;padding:0 0 30px;align-items:flex-start}
.iq-journal .iq-journal-body{width:min(100%,1030px);margin:0 auto;gap:26px;background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:8px;padding:clamp(18px,3.2vw,48px);container-type:inline-size}
.iq-journal .iq-masthead{border-bottom:1px solid var(--ui-line);padding:0 0 18px}
.iq-journal h1{font:600 23px/1.6 var(--iq-serif);letter-spacing:.04em}
.iq-journal .iq-masthead :is(button,input){font-size:13px;white-space:nowrap;gap:6px}
.iq-journal .iq-masthead .journal-dates{gap:3px;font-variant-numeric:tabular-nums}
.iq-journal .journal-dates small{font-size:14px}
.iq-journal .iq-masthead .compact{width:27px;background:transparent;border:0;color:var(--ui-muted)}
.iq-journal .iq-feature{padding:10px 0 28px;border-bottom:1px solid var(--ui-line)}
.iq-journal .iq-feature h2{font:600 clamp(22px,2.1vw,30px)/1.6 var(--iq-serif);margin:10px 0 0}
.iq-journal .iq-feature h2 button{color:var(--ui-ink)}
.iq-journal .iq-lead{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:30px;border-top:1px solid var(--ui-line);padding-top:24px;margin-top:24px}
.iq-journal .iq-lead>div:only-child{grid-column:1/-1}
.iq-journal .iq-lead>div+div{border-left:1px solid var(--ui-line);padding-left:28px}
.iq-journal .iq-lead>div+div button{background:var(--ui-page);border:1px solid var(--ui-line);border-radius:5px;padding:12px 15px;font-size:14px}
.iq-journal .iq-lead .iq-quote{padding-block:0}
.iq-journal .iq-lead .iq-quote:first-of-type{border-color:var(--ui-line)}
.iq-journal .iq-lead .iq-overflow{-webkit-line-clamp:3;margin-top:5px}
@container(max-width:660px){.iq-journal .iq-lead{grid-template-columns:1fr;gap:18px}.iq-journal .iq-lead>div+div{border-left:none;padding-left:0}}
.iq-journal input[type=date]{width:auto}
.iq-journal input[type=search]{width:clamp(132px,15cqw,195px);padding:6px 10px;background:transparent}
.journal-trail{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(235px,100%),1fr));gap:16px;margin:12px 0 15px}
.journal-trail .journal-link{display:flex;flex-direction:column;align-items:stretch;gap:10px;padding:18px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-control)}
.journal-trail .journal-link strong{display:flex;align-items:center;gap:8px;color:var(--brand-ink);font-size:14px}
.journal-trail .journal-link:is(.lab,.daily,.quiz) strong{color:var(--pine)}
.journal-trail .journal-link.later{background:var(--ui-page);border-style:dashed}
.journal-trail .journal-link.later strong{color:var(--copper)}
.journal-trail .journal-link .iq-inline{font-size:14px;line-height:1.8;color:var(--ui-ink);max-height:9em;overflow:auto;text-align:left;display:block;padding:0}
.journal-trail .journal-link .iq-inline:hover{color:var(--ui-accent);text-decoration:underline}
.journal-trail .journal-link small{margin-top:auto}
.journal-activity{padding-block:4px 12px;line-height:1.8}
.journal-activity>.iq-line{margin-bottom:6px}
.journal-link{display:grid;grid-template-columns:92px minmax(0,1fr) auto;align-items:baseline;gap:12px;padding:10px 0;overflow-wrap:anywhere}
.journal-link+.journal-link{border-top:1px dashed var(--ui-line)}
.journal-link small{font-variant-numeric:tabular-nums}
@container(max-width:540px){
  .journal-link{grid-template-columns:minmax(0,1fr) auto;gap:1px 8px}
  .journal-link>:nth-child(2){grid-row:2;grid-column:1/-1}
}
.iq-journal .iq-entry{border-top:1px solid var(--ui-line);padding-block:20px 8px}
.iq-journal .iq-entry h3{font:600 21px/1.6 var(--iq-serif)}
.iq-entry .iq-moment{display:grid;grid-template-columns:145px minmax(0,1fr);gap:18px;padding:13px 0}
.iq-entry .iq-moment .iq-column{gap:5px}
.iq-entry .iq-moment .iq-metadata b{font-weight:500;color:var(--iq-brass)}
.iq-entry .iq-moment+.iq-moment{border-top:1px dashed var(--ui-line)}
.iq-entry .iq-moment .iq-inline{font-size:13px}
.iq-dialog .iq-export{height:48vh;min-height:150px;line-height:1.85}
@media(max-width:820px){.iq-entry .iq-moment{grid-template-columns:1fr;gap:5px}.iq-moment br{display:none}.iq-moment b{margin-left:12px}}
@media(max-width:1050px),(max-height:740px){
  .iq-journal{padding:12px 0}
  .iq-journal .iq-journal-body{padding:15px 20px;gap:12px}
  .iq-journal .iq-masthead{padding-bottom:9px;gap:6px}
  .iq-journal h1{font-size:20px}
  .iq-journal .iq-feature{padding:9px 0 15px}
  .iq-journal .iq-feature h2{font-size:21px;margin-top:4px}
  .iq-journal .iq-lead{padding-top:12px;margin-top:12px;gap:15px}
}
</style>
