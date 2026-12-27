<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {captureInquiry,openInquiry,openInquiryClues,type InquirySummary} from '../inquiry'
import {ArrowRight,Clock3,Shuffle} from 'lucide-vue-next'
import {continueLesson,entry,firstLesson,lessons,notePoint,position,studyTime,time,type Course,type DeskData,type Point,type ResumeMaterial} from '../course'
import {dailyAction,remainingMinutes,target,type DailyItem,type DailyIndex,type DailyTarget} from '../daily'

const props=defineProps<{daily?:DailyIndex;data:DeskData;courses:Course[];current?:Course;review?:Point;reviewName?:string;questions?:InquirySummary[]}>()
const emit=defineEmits<{open:[p:Point];article:[d:DailyTarget];material:[item:ResumeMaterial];choice:[id:string]}>()
const material=computed(()=>props.data.last_material)
const storageKey='learndesk.study-window.'+props.data.generation
const intents=['随便看看','继续上次','学点新东西','解决一个问题','复习一下']
const times=[5,10,20,30,60,0]
function preference(){
  try{
    const value=JSON.parse(localStorage.getItem(storageKey)||'{}')
    return {time:times.includes(value.time)?Number(value.time):0,
      intent:intents.includes(value.intent)?String(value.intent):intents[0],
      picks:value.picks&&typeof value.picks==='object'?value.picks as Record<string,string>:{}}
  }catch{return {time:0,intent:intents[0],picks:{} as Record<string,string>}}
}
const initial=preference(),budget=ref(initial.time),intent=ref(initial.intent),picks=ref(initial.picks)
const slot=computed(()=>intent.value+'/'+budget.value)
watch([budget,intent,picks],()=>{
  try{localStorage.setItem(storageKey,JSON.stringify({time:budget.value,intent:intent.value,picks:picks.value}))}catch{}
})
type Option={id:string;label:string;reason:string;context?:string;main?:boolean;go:()=>void}
const options=computed(()=>{
  const result:Option[]=[]
  const minutes=budget.value||Infinity
  const wants=(...values:string[])=>intent.value===intents[0]||values.includes(intent.value)
  const questions=(props.questions||[]).filter(v=>!v.paused&&!v.archived).slice(0,3)
  if(wants('解决一个问题','复习一下'))for(const question of questions){
    const prior=question.current||question.initial
    if(question.clueCount)result.push({id:'clue/'+question.id,label:'看一条新线索',reason:'约 3 分钟 · 核对原文是否回答了「'+question.title+'」',go:()=>openInquiryClues(question.id)})
    if(prior||intent.value!=='复习一下')result.push({id:'question/'+question.id,label:question.title,
      reason:prior?'约 3 分钟 · 先写一句，再对照原来的想法':question.draft?'约 3 分钟 · 接着整理尚未写完的解释':'约 3 分钟 · 写下你的第一种解释',
      go:()=>openInquiry(question.id,'recall')})
    if(question.evidenceCount>1)result.push({id:'compare/'+question.id,label:'对照两条证据',reason:'约 5 分钟 · 围绕「'+question.title+'」写下一处分歧',go:()=>openInquiry(question.id,'compare')})
  }
  if(intent.value==='解决一个问题'&&!questions.length)result.push({id:'ask',label:'记下一个疑问',reason:'只写问题，等遇到证据再补上',go:()=>captureInquiry()})
  const daily=props.daily, due=daily?.due,latest=daily?.items[0]
  if(due?.available&&due.recall&&wants('复习一下')){
    result.push({id:dailyAction(due,'recall'),label:'回忆第 '+due.issue+' 篇',reason:'先试着独立回答，再回看原文',go:()=>emit('article',target(due,'recall'))})
  }
  // 先按意图找候选，再按剩余时间决定读一篇还是一段。同日多篇按来源、日期和篇号区分。
  const reading=[daily?.resume,latest,daily?.short,...daily?.items||[]].filter((item):item is DailyItem=>
    !!item?.available&&!item.read&&wants(item.opened||item.percent?'继续上次':'学点新东西'))
  const seen=new Set<string>()
  for(const item of reading){
    const left=remainingMinutes(item),id=dailyAction(item,'read')
    if(left==null||left>minutes||seen.has(id))continue
    seen.add(id)
    const current=latest&&id===dailyAction(latest,'read')
    result.push({id,context:'每日阅读 · '+item.title,label:current?'读完本期文章':item.title,
      reason:(item.opened||item.percent?'接着读，约 ':'阅读约 ')+left+' 分钟'+(item.ready?' · 可以接着做检验题':''),
      go:()=>emit('article',target(item,'read'))})
    if(seen.size>=3)break
  }
  if(!seen.size&&reading.length){
    const item=reading[0]
    result.push({id:dailyAction(item,'read'),label:latest&&dailyAction(item,'read')===dailyAction(latest,'read')?'只读本期的下一小节':'接着读一段',
      reason:'在段落或小节结束处停下，保留续读位置',go:()=>emit('article',{...target(item,'read'),minutes:budget.value||undefined})})
  }
  const courses=[props.current,...props.courses.filter(c=>c!==props.current)]
  let count=0
  for(const course of courses){
    if(!course)continue
    const list=lessons(course)
    if(!list.length)continue
    const first=firstLesson(props.data,course)
    const lesson=intent.value==='学点新东西'
      ?list.find(l=>l.minutes<=minutes&&!position(props.data,course,l))||list.find(l=>!position(props.data,course,l))
      :first
    if(!lesson||!lesson.minutes)continue
    const record=position(props.data,course,lesson)
    if(record?.done||!wants(record?'继续上次':'学点新东西'))continue
    const id='lesson/'+course.id+'/'+lesson.id
    const point=continueLesson(course,lesson,record)
    const video=studyTime(record),handout=record?.handout
    const page=handout&&lesson.resources.some(r=>r.kind==='pdf'&&record.resource_keys[r.id]===handout)?record.pages?.[handout]:undefined
    const place=video?'从 '+time(video)+' 续看':page?'从讲义第 '+page+' 页续读':record?'接着上次的内容':'从本节开头开始'
    const short=lesson.minutes>minutes
    const reason=point.question?'有一道随堂题未答完 · 补完这道题即可停下':
      point.tab==='lab'?'实验还没完成 · 先记录一步操作和观察结果':
      short?place+'，在下一个完整例子或段落后停下':place+' · 全节约 '+lesson.minutes+' 分钟'
    const unit=course.units.find(u=>u.lessons.includes(lesson))
    const context=unit?course.title+'　/　第 '+(course.units.indexOf(unit)+1)+' 单元 · 第 '+(unit.lessons.indexOf(lesson)+1)+' 节':course.title
    const resume=budget.value===5&&video&&!point.question&&point.tab!=='lab'
      ?'预计 '+Math.min(5,lesson.minutes)+' 分钟 · 从 '+time(video)+' 续看'+(page?' · 讲义第 '+page+' 页':''):reason
    const option={id,context,label:lesson.title,reason:resume,main:course===props.current&&lesson===first,go:()=>emit('open',point)}
    if(option.main&&(intent.value==='继续上次'||budget.value>=30&&intent.value===intents[0]&&!short))result.unshift(option)
    else result.push(option)
    const note=record?.notes[0]
    if(short&&note)result.push({id:id+'/'+note.id,label:'重看一个笔记片段',reason:'回到「'+lesson.title+'」的笔记，核对当时的判断',go:()=>emit('open',notePoint(entry(course,lesson),note))})
    if(++count===3)break
  }
  if(wants('复习一下')&&props.review&&props.reviewName)result.push({id:'review/'+props.review.course_id+'/'+props.review.lesson_id+'/'+props.review.question,label:props.reviewName,reason:'复习一道随堂题',go:()=>emit('open',props.review!)})
  const quiz=[daily?.resume,latest].find(i=>i?.available&&i.ready&&i.read&&!i.done)
  if(quiz&&wants('复习一下'))result.push({id:dailyAction(quiz,'quiz'),label:'第 '+quiz.issue+' 篇 · 阅读检验',reason:'试做一道检验题',go:()=>emit('article',target(quiz,'quiz'))})
  const last=material.value
  if(wants('继续上次')&&last)result.push({id:'material/'+last.id,label:last.title,reason:last.kind==='video'?'续看一段':'续读一段',go:()=>emit('material',last)})
  return result
})
const choice=computed(()=>options.value.find(opt=>opt.id===picks.value[slot.value])||options.value[0])
const brief=defineModel<boolean>('brief',{required:true})
const controls=ref<HTMLElement>(),startNow=ref<HTMLButtonElement>()
function chooseTime(n:number){
  budget.value=n
  if(n===5&&choice.value&&!props.data.exam)brief.value=true
}
watch(brief,active=>{
  const button=active?startNow.value:controls.value?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')
  button?.focus()
},{flush:'post'})
watch(choice,value=>{if(!value)brief.value=false})
watch(()=>choice.value?.id,id=>emit('choice',id||''),{immediate:true})
function another(){
  const list=options.value
  if(list.length<2)return
  const next=list[(list.indexOf(choice.value)+1)%list.length]
  picks.value={...picks.value,[slot.value]:next.id}
}
</script>
<template>
  <section v-if="brief&&choice" class="study-window short-study">
    <header class="row between">
      <span class="row"><Clock3/>当前可用 · 5 分钟</span><small>{{intent==='随便看看'?'只做一件事':intent}}</small>
    </header>
    <article>
      <div aria-live="polite">
        <small>{{choice.context||'今天的一小步'}}</small>
        <h1>{{choice.label}}</h1>
        <p>{{choice.reason}}</p>
      </div>
      <div class="row wrap">
        <button ref="startNow" class="primary" @click="choice.go">{{choice.main?'继续学习（5 分钟）':'开始这一项'}}</button>
        <button v-if="options.length>1" class="plain" @click="another"><Shuffle/>换一项</button>
      </div>
      <footer v-if="choice.main"><slot name="reminder"/></footer>
    </article>
  </section>
  <section v-else class="study-window" ref="controls">
    <div class="row between wrap how"><h3>今天想怎么学</h3>
      <select v-model="intent" aria-label="学习意图"><option v-for="v in intents" :key="v">{{v}}</option></select>
    </div>
    <div class="time-choice" role="group" aria-label="按可用时间学习">
      <button v-for="n in times" :key="n" :aria-pressed="budget===n" @click="chooseTime(n)">{{n?n+' 分钟':'不限'}}</button>
    </div>
    <div class="choices" aria-live="polite">
      <template v-if="choice">
        <button v-if="!choice.main" class="plain chosen-action" @click="choice.go"><span class="grow">{{choice.label}}</span><ArrowRight/></button>
        <p>{{choice.reason}}</p>
        <div class="row between wrap">
          <button v-if="budget" class="link" @click="choice.go">{{budget>=30&&choice.main?'继续本节学习':'今天就学这一小段'}}</button>
          <button class="plain" v-if="options.length>1" @click="another"><Shuffle/>换一项</button>
        </div>
      </template>
      <p v-else>{{intent==='复习一下'?'暂时没有待回想的内容。':intent==='继续上次'?'没有可续学的记录，试试学点新东西。':'没有符合当前时长的内容，可以换个时长或方向。'}}</p>
    </div>
    <button v-if="material&&choice?.id!=='material/'+material.id" class="list-row resume-material" @click="emit('material',material)">
      <small>上次资料</small><span class="grow clip">{{material.title}}</span>
      <small v-if="material.page">第 {{material.page}} 页</small><small v-else-if="material.seconds">{{time(material.seconds)}}</small>
    </button>
  </section>
</template>
<style scoped>
.study-window{container-type:inline-size;margin-bottom:22px;min-width:0}
.ui .how{margin:0 0 13px;gap:6px}
.ui .how h3{margin:0;font-size:16px}
.ui .how select{width:auto;background:transparent;border:0;padding:4px;font-size:13px;color:var(--ui-muted);max-width:100%}
.time-choice{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}
.ui .time-choice button{padding:7px 4px;border-radius:5px;background:var(--paper);border:1px solid var(--ui-line);font-weight:400}
.ui .time-choice button[aria-pressed=true]{background:var(--brand-ink);color:var(--ui-on-accent);border-color:transparent}
.choices{margin:12px 0 0}
.choices+.resume-material{margin-top:8px;border-top:1px solid var(--ui-line)}
.ui .choices button{padding:6px 0;font-size:13px;white-space:normal;text-align:left}
.ui .choices .chosen-action{width:100%;font-size:15px;font-weight:600;line-height:1.6;overflow-wrap:anywhere}
.choices p{line-height:1.8;color:var(--ui-muted);font-size:13px;margin:4px 0}
.ui .resume-material{font-size:13px;max-width:100%}
@container(min-width:510px){.time-choice{grid-template-columns:repeat(6,1fr)}}
.ui .short-study{margin:0 auto;width:min(100%,540px);overflow-wrap:anywhere}
.short-study header,.short-study article{border:1px solid var(--ui-line);border-radius:7px;background:var(--paper)}
.short-study header{padding:11px 18px;font-size:14px;margin-bottom:16px}
.short-study header svg{width:17px;color:var(--brand-ink)}
.short-study header small{color:var(--copper)}
.short-study article{padding:clamp(22px,2.6vw,32px)}
.short-study small{font-size:13px;color:var(--ui-muted);letter-spacing:.03em}
.ui .short-study h1{font:700 clamp(22px,2vw,27px)/1.5 var(--folio-serif);margin:9px 0 10px}
.short-study p{font-size:15px;line-height:1.8;color:var(--ui-muted);margin:0 0 20px}
.ui .short-study .primary{background:var(--brand-ink);border-color:transparent;border-radius:5px;padding:10px 22px}
.ui .short-study .primary:hover{filter:brightness(1.12)}
.ui .short-study .plain{font-size:13px}
.short-study footer:not(:empty){border-top:1px solid var(--ui-line);margin-top:20px;padding-top:12px}
.short-study footer :deep(.leave-idea){font-size:14px;color:var(--ui-ink)}
.short-study footer :deep(.leave-idea svg){color:var(--copper)}
</style>
