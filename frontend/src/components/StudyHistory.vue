<script setup lang="ts">
import {computed,ref,watch,onMounted} from 'vue'
import {ArrowRight,BookOpen,ChevronDown,History,NotebookPen,Pause,Star} from 'lucide-vue-next'
import {api} from '../api'
import {dailyIndex,target,type DailyItem,type DailyTarget,type ShelfFilters} from '../daily'
import {captureInquiry,inquiryDay,inquiryReady} from '../inquiry'
import type {LearningMoment} from '../inquiryJournal'
import type {Bank} from '../types'
import InquiryJournal from './InquiryJournal.vue'
import RecallQueue from './RecallQueue.vue'
import DailyShelf from './DailyShelf.vue'
import {activeCourses,lessons,reviewList,notePlace,noteLocation,notePoint,attemptContext,studyTime,time,type Attempt,type DeskData,type Point,type RecordRow} from '../course'
import {answerText,date,ratings} from '../types'
const props=defineProps<{data:DeskData;start?:string;filters:ShelfFilters;state:{course:string;query:string;expanded:string;shown:number};bankId:string;banks:Bank[]}>()
const emit=defineEmits<{open:[t:Point];review:[id:string];backup:[];message:[s:string];article:[entry:DailyTarget];home:[];filter:[key:string]}>()
const filter=ref(props.start||'all'),course=ref(props.state.course),expanded=ref(''),attempts=ref<Attempt[]>([])
const batch=24
const query=ref(props.state.query),shown=ref(props.state.shown)
watch([filter,course,query],()=>{shown.value=batch;expanded.value=''})
watch(shown,value=>props.state.shown=value)
const reading=ref<DailyItem[]>([]),readError=ref(''),readingBusy=ref(false),retry=ref(0)
watch([course,query,expanded],()=>Object.assign(props.state,{course:course.value,query:query.value,expanded:expanded.value}))
watch([filter,()=>props.data.generation,inquiryReady,retry],async([v,generation,ready],_,cleanup)=>{
  reading.value=[];readError.value='';readingBusy.value=false
  if(v!=='journal'||!ready||!generation)return
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  readingBusy.value=true
  try{
    const index=await dailyIndex(true,'',controller.signal)
    if(controller.signal.aborted)return
    if(index.generation&&index.generation!==generation)throw Error()
    reading.value=index.items
  }catch{if(!controller.signal.aborted)readError.value='暂时无法读取每日阅读，本期仅列出已读取的记录。'}
  finally{if(!controller.signal.aborted)readingBusy.value=false}
},{immediate:true})
onMounted(()=>{
  const row=props.data.records.find(r=>id(r)===props.state.expanded)
  if(row)void expand(row)
})
// 桌面概览提供每项最后保留的更新时间，并非可逐次回放的学习流水。
const highlights=computed(()=>{
  const events:LearningMoment[]=[]
  const dates=(stamp?:string)=>stamp&&Number.isFinite(Date.parse(stamp))?inquiryDay(stamp):''
  for(const r of props.data.records){
    const current=lesson(r),point={course_id:r.course_id,lesson_id:r.lesson_id},last=dates(r.updated_at)
    let covered=false
    function add(kind:LearningMoment['kind'],stamp:string|undefined,key:string,detail:string,action:string,where:Point,available=!!current){
      const day=dates(stamp)
      if(!stamp||!day)return
      if(last===day)covered=true
      events.push({kind,key:JSON.stringify([r.course_id,r.lesson_id,key]),day,stamp,title:[name(r)+' / '+r.title,detail].filter(Boolean).join(' · '),
        action:available?action:current?'本节实验已调整':'课程已调整或归档',open:available?()=>emit('open',where):undefined})
    }
    for(const note of r.notes)add('note',note.updated_at,'note:'+note.id,'课堂笔记 · '+notePlace(note,current),'回看笔记',notePoint(r,note))
    if(r.lab)add('lab',r.lab.updated_at,'lab','实验记录','回看实验',{...point,tab:'lab',revisit:{}},!!current?.lab)
    for(const [key,item] of Object.entries(r.practice||{})){
      if(item.submitted)add('quiz',item.created_at,'quiz:'+key,'随堂题 · '+(item.question?.title||'已作答'),'查看原题',
        {...point,tab:'quiz',question:key,review:!!item.review,revisit:{}})
    }
    if(!covered)add('lesson',r.updated_at,'lesson','课堂记录','回看课堂',{...point,tab:'guide',revisit:{}})
  }
  for(const item of reading.value){
    const day=dates(item.updatedAt)
    if(!day)continue
    events.push({kind:'daily',key:JSON.stringify(['daily',item.channel,item.date,item.issue]),day,stamp:item.updatedAt,
      title:'第 '+item.issue+' 篇 · '+item.title,action:item.available?'回看文章':'原文暂不可用',
      open:item.available?()=>emit('article',{...target(item,'read'),preview:true}):undefined})
  }
  return events.sort((a,b)=>Date.parse(b.stamp)-Date.parse(a.stamp))
})
const dailyTab=computed(()=>['daily','profile'].includes(filter.value))
const standalone=computed(()=>dailyTab.value||['recall','journal'].includes(filter.value))
watch(filter,v=>emit('filter',v))
const tabs={recall:'今天回想',journal:'每周一页',all:'全部记录',daily:'每日阅读',profile:'认知档案',practice:'小节练习',review:'待复习',notes:'笔记',lab:'实践成果',star:'收藏'}
const visible=computed(()=>activeCourses(props.data))
const name=(r:RecordRow)=>props.data.courses.find(c=>c.id===r.course_id)?.title||'原课程'
const lesson=(r:RecordRow)=>lessons(visible.value.find(c=>c.id===r.course_id)).find(v=>v.id===r.lesson_id)
const enabled=(r:RecordRow)=>!!lesson(r)
const term=computed(()=>query.value.trim().toLowerCase())
const matches=(s?:string)=>!term.value||s?.toLowerCase().includes(term.value)
const id=(r:RecordRow)=>r.course_id+'/'+r.lesson_id
const review=computed(()=>reviewList(props.data))
const rows=computed(()=>props.data.records.filter(r=>{
  if(course.value&&r.course_id!==course.value)return false
  switch(filter.value){
    case 'lab':return !!r.lab
    case 'notes':return r.notes.some(n=>matches(n.body))||!!r.note_draft&&matches(r.note_draft)
    case 'star':return r.starred
    case 'practice':return Object.keys(r.practice||{}).length
    case 'review':return review.value.some(x=>x.record===r)
    default:return true
  }
}))
const grading=(a:Attempt)=>a.correct===true?'答对':a.correct===false?'答错':a.mastery?ratings[a.mastery]:'待自评'
async function expand(r:RecordRow){
  const match=id(r)
  if(expanded.value===match){expanded.value='';return}
  expanded.value=match;attempts.value=[]
  try{
    const data=await api<Attempt[]>('/lesson-practice/history?'+new URLSearchParams({course_id:r.course_id,lesson_id:r.lesson_id}))
    if(expanded.value===match)attempts.value=data
  }catch(e){emit('message',String(e))}
}
</script>
<template>
  <main class="ui panel history" :class="{'journal-panel':filter==='journal'}">
    <div v-if="!standalone" class="row between wrap"><h1>学习记录</h1><button class="link" @click="emit('backup')">备份与恢复<ArrowRight/></button></div>
    <div v-if="!standalone" class="row wrap tabs">
      <div class="switcher grow"><button v-for="(v,k) in tabs" :key="k" :class="{active:filter===k}" @click="filter=k">{{v}}{{k==='review'&&review.length?' '+review.length:''}}</button></div>
      <select aria-label="筛选课程" v-model="course"><option value="">全部课程</option><option v-for="c in data.courses" :value="c.id" :key="c.id">{{c.title}}</option></select>
    </div>
    <RecallQueue v-if="filter==='recall'" :data="data" :bank-id="bankId" :banks="banks" @open="p=>emit('open',p)" @article="p=>emit('article',p)" @review="id=>emit('review',id)"/>
    <InquiryJournal v-else-if="filter==='journal'" :activities="highlights" :reading-busy="readingBusy" :read-error="readError"
      @retry="retry++" @history="filter='all'"/>
    <DailyShelf v-else-if="dailyTab" :key="filter" :data="data" :filters="filters" :profile="filter==='profile'" @open="p=>emit('open',p)" @browse="filter='daily'" @profile="filter='profile'" @article="p=>emit('article',p)" @home="emit('home')"/>
    <template v-else>
    <input v-if="filter==='notes'" v-model="query" type="search" aria-label="查找课堂笔记" placeholder="搜索课堂笔记和草稿" class="note-search"/>
    <div v-if="!rows.length" class="blank">
      <History/><h3>{{filter==='review'?'暂时没有需要复习的小节题':'还没有相关记录'}}</h3>
      <p>学到哪里、能否独立作答、有没有完成实验，分别记录在这里。</p>
    </div>
    <section v-for="(r,index) in rows.slice(0,shown)" :key="id(r)">
      <h4 v-if="!index||date(r.updated_at,'date')!==date(rows[index-1].updated_at,'date')">{{date(r.updated_at,'date')}}</h4>
      <div class="row line">
        <small>{{date(r.updated_at,'compact').slice(11)}}</small>
        <button class="grow plain row" :aria-expanded="expanded===id(r)" @click="expand(r)">
          <Star v-if="r.starred" class="accent"/><span class="clip">{{name(r)}}　 / 　{{r.title}}</span><ChevronDown/>
        </button>
        <small v-if="studyTime(r)" class="numeric">{{time(studyTime(r))}}</small>
        <small>{{r.done?'已学完':'学习中'}}</small>
        <button class="link" v-if="enabled(r)" @click="emit('open',{course_id:r.course_id,lesson_id:r.lesson_id,tab:filter==='lab'?'lab':filter==='notes'?'notes':undefined})">回到课程<ArrowRight/></button>
        <small v-else>课程已调整或归档</small>
      </div>
      <div v-if="expanded===id(r)||!['all','star'].includes(filter)" class="stack detail">
        <template v-if="filter==='notes'||expanded===id(r)">
          <div v-if="r.note_draft&&(filter!=='notes'||matches(r.note_draft))" class="explanation"><small>草稿　</small>{{r.note_draft}}</div>
          <div v-for="note in r.notes.filter(n=>filter!=='notes'||matches(n.body))" :key="note.id" class="entry">
            <button class="link" :disabled="!enabled(r)" @click="emit('open',notePoint(r,note))"><NotebookPen/>{{notePlace(note,lesson(r))}}</button>
            <button class="link" @click="captureInquiry({kind:'note',title:r.title,courseId:r.course_id,lessonId:r.lesson_id,noteId:note.id,quote:note.body.slice(0,20000),...noteLocation(note)},'evidence')">作为问题证据</button>
            <small v-if="note.updated_at">{{date(note.updated_at)}}</small><p class="explanation">{{note.body}}</p>
          </div>
        </template>
        <template v-if="filter==='practice'||filter==='review'||expanded===id(r)">
          <div class="row" v-for="(a,key) in r.practice" :key="key" v-show="filter!=='review'||a.review">
            <span class="clip grow">{{a.question?.title||'随堂练习'}}</span>
            <small>{{a.submitted?grading(a):a.answer?'有草稿':'待作答'}} {{attemptContext(a)}}</small>
            <button class="link" :disabled="!enabled(r)" @click="emit('open',{course_id:r.course_id,lesson_id:r.lesson_id,tab:'quiz',question:String(key),review:!!a.review})">{{a.review?'去复习':'查看题目'}}</button>
          </div>
        </template>
        <div v-if="r.lab&&(filter==='lab'||expanded===id(r))" class="entry">
          <strong>实验{{r.lab.completed?' · 个人标记完成':' · 已记录，待自查'}}</strong>
          <p class="explanation">{{r.lab.result}}</p><small>复盘　{{r.lab.reflection||'尚未填写'}}</small>
        </div>
        <template v-if="expanded===id(r)">
          <h4 v-if="attempts.length">历次作答</h4>
          <div v-for="a in attempts" :key="a.id" class="entry stack">
            <small>{{date(a.created_at||'')}}　{{grading(a)}} {{attemptContext(a)}}</small>
            <strong>{{a.question?.title}}</strong>
            <p v-if="a.answer&&a.question" class="explanation">{{answerText(a.question,a.answer)}}</p>
          </div>
          <p v-if="!r.notes.length&&!r.lab&&!attempts.length&&!r.note_draft" class="muted">暂时只有学习位置记录。</p>
        </template>
      </div>
    </section>
    <div v-if="rows.length>shown" class="row history-more">
      <span role="status">已显示 {{shown}} / {{rows.length}} 节</span>
      <button @click="shown+=batch">查看更多记录<ChevronDown/></button>
    </div>
    </template>
  </main>
</template>
<style scoped>
.ui.panel.history.journal-panel{display:flex;flex-direction:column;overflow:hidden;padding-block:clamp(16px,3.1vh,32px) 0}
.history.journal-panel>.row{flex:none}
.history .tabs .switcher{display:flex;flex-wrap:wrap;gap:3px}
.ui.panel.history{padding-inline:max(clamp(22px,3vw,52px),calc((100% - 1170px) / 2))}
.history .history-more{justify-content:center;padding:23px 0;gap:15px;color:var(--ui-muted)}
.history .note-search{margin-top:18px;max-width:460px}
.history .detail .row{flex-wrap:wrap}
.history .detail .row .grow{min-width:140px}
.history .tabs{padding-block:16px;border-bottom:1px solid var(--ui-line)}
.history .tabs select{width:min(210px,100%)}
.history section>h4{margin:22px 0 5px}
.history .line{border-bottom:1px solid var(--ui-line);min-height:56px;gap:16px}
.history .line button.grow{justify-content:flex-start;flex-shrink:1;gap:10px}
.history .line small{flex:none}
.history .detail{padding:18px 24px;background:var(--ui-surface)}
.history .entry{padding:5px 0 8px;overflow-wrap:anywhere}
@media(max-width:1080px),(max-height:740px){
  .ui.panel.history{padding-top:14px}
  .history .tabs{padding-block:8px}
  .history .tabs .switcher{gap:2px}
  .history .tabs .switcher button{font-size:13px;padding:5px 7px}
}
</style>
