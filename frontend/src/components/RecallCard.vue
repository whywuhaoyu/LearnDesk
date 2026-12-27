<script lang="ts">
import type {Attempt} from '../course'
import type {DailyItem} from '../daily'
import type {InquirySummary} from '../inquiry'

export type RecallChoice={
  key:string;category:string;title:string;reason:string;action:string;open:()=>void
  attempt?:Attempt;inquiry?:InquirySummary;daily?:DailyItem;note?:string
}
</script>
<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowUpRight,BookOpen,Bookmark,Check,ChevronDown,ChevronLeft,ChevronRight,CircleHelp,ClipboardPenLine,NotebookPen,PenLine} from 'lucide-vue-next'
import {api} from '../api'
import {clipLocator,clipMark,target,type Clip,type DailyArticle,type DailyTarget} from '../daily'
import {answerText} from '../types'

const props=defineProps<{
  choice?:RecallChoice;index:number;count:number;active:boolean;reviewed:boolean;draft:string;generation:string
}>()
const emit=defineEmits<{draft:[value:string];previous:[];advance:[remembered:boolean];article:[item:DailyTarget]}>()
const writing=computed({get:()=>props.draft,set:(text:string)=>emit('draft',text)})
const field=ref<HTMLTextAreaElement>(),writingOpen=ref(false)
const editing=computed(()=>!!(props.active&&props.choice||props.draft||writingOpen.value))
async function toggleWriting(){
  writingOpen.value=!writingOpen.value
  if(!writingOpen.value)return
  await nextTick()
  field.value?.focus()
}
const expanded=ref(false),loading=ref(false),error=ref(''),shown=ref(3)
const clips=shallowRef<Clip[]>([]),memo=ref('')
const quiz=computed(()=>props.choice?.attempt)
const problem=computed(()=>props.choice?.inquiry)
const reading=computed(()=>props.choice?.daily)
const number=computed(()=>String(props.index+1).padStart(2,'0'))
const kind=computed(()=>quiz.value?'一道随堂题':problem.value?'一个问题':reading.value?'一篇阅读':props.choice?.category||'原记录已变更')
const icon=computed(()=>quiz.value?ClipboardPenLine:problem.value?CircleHelp:reading.value?BookOpen:props.choice?.note?NotebookPen:Bookmark)
const comparison=computed(()=>{
  if(quiz.value?.submitted&&quiz.value.question){
    const q=quiz.value.question
    if(q.explanation||q.reference||q.correct?.length||q.parts?.some(part=>part.reference||part.explanation))return '原理解析'
    if(quiz.value.answer)return '原回答'
  }
  if(problem.value&&(problem.value.current.trim()||problem.value.initial.trim()))return '旧理解'
  if(reading.value?.clipCount)return '当时摘录'
  if(reading.value?.noted)return '当时的随手记'
  if(reading.value?.principle)return '文章要点'
  return props.choice?.note?'课堂笔记':''
})
const prompt=computed(()=>{
  if(problem.value)return (problem.value.evidenceCount?'已记录 '+problem.value.evidenceCount+' 条证据，':'')+
    (comparison.value?'先回忆你的判断':'试着想出一种解释')
  if(reading.value)return reading.value.recall||'还记得文章里哪个观点，或哪一个例子？'
  if(quiz.value)return '试着不看笔记，用自己的话写出核心原因。'
  return '回想一下，当时为什么想再看这里？'
})
let request:AbortController|undefined
watch([()=>props.choice,()=>props.generation],()=>{
  request?.abort()
  expanded.value=false;writingOpen.value=false;loading.value=false;error.value='';clips.value=[];memo.value='';shown.value=3
})
onBeforeUnmount(()=>request?.abort())

// 目录只含摘录数量和笔记摘要。用户展开后再取原句，只读取对应版本，不推进原文位置。
async function toggle(){
  expanded.value=!expanded.value
  const item=reading.value
  if(!expanded.value){request?.abort();loading.value=false;return}
  if(!item||!item.clipCount&&!item.noted)return
  const controller=request=new AbortController()
  loading.value=true;error.value='';clips.value=[];memo.value='';shown.value=3
  try{
    const doc=await api<DailyArticle>('/daily/'+item.date+'?issue='+encodeURIComponent(item.issue),undefined,controller.signal)
    if(controller.signal.aborted)return
    if(doc.generation!==props.generation||doc.channel!==item.channel||doc.date!==item.date||doc.issue!==item.issue||
       doc.version!==item.version||doc.contentVersion!==item.contentVersion||doc.revision!==item.revision){
      error.value='这篇文章或学习记录已有变化，请回到原文核对。'
      return
    }
    clips.value=doc.clips
    memo.value=doc.note
  }catch{
    if(!controller.signal.aborted)error.value='暂时无法读取这篇文章的个人记录，请稍后重试。'
  }finally{if(!controller.signal.aborted)loading.value=false}
}
function visit(clip:Clip){
  const item=reading.value
  if(item)emit('article',{...target(item,'read'),preview:true,locate:clipLocator(clip)})
}
</script>
<template>
  <article class="recall-card" tabindex="-1" :aria-current="active?'step':undefined" :aria-label="number+' · '+kind">
    <header>
      <span class="recall-kind">{{number}} · {{kind}}</span>
      <span v-if="choice" class="recall-origin">·　{{choice.reason}}</span>
      <span v-if="reviewed" class="iq-confirmed"><Check/>想过了</span>
      <button v-if="choice&&comparison" class="compact" :title="choice.action" :aria-label="choice.action" @click="choice.open()">
        <component :is="icon"/>
      </button>
    </header>
    <template v-if="choice">
      <h2>{{reading?'《'+choice.title+'》':choice.title}}</h2>
      <p v-if="reading||!editing" class="recall-prompt">{{prompt}}</p>
    </template>
    <p v-else class="recall-prompt">此项已完成、已调整或暂时无法访问。这里不判定作答结果。</p>
    <label v-if="editing" class="recall-writing">
      <span>先写下你的回忆 <small v-if="draft">仅在本组临时保留</small></span>
      <textarea ref="field" v-model="writing" maxlength="20000" rows="3" :aria-label="'第 '+(index+1)+' 项回忆'"
        :placeholder="quiz?prompt:'用自己的话写下来…'" @focus="writingOpen=!active"/>
    </label>
    <footer class="iq-line">
      <button v-if="comparison" class="link recall-toggle" :aria-expanded="expanded" @click="toggle">
        <ChevronDown/>{{expanded?'收起':'展开'}}{{comparison}}
      </button>
      <button v-else-if="choice" class="link" @click="choice.open()">{{choice.action}}<ArrowUpRight/></button>
      <button v-if="choice&&!active&&!draft" class="plain recall-write" :aria-expanded="writingOpen" @click="toggleWriting">
        <PenLine/>{{writingOpen?'收起输入':'写下回忆'}}
      </button>
      <div v-if="active" class="iq-row recall-steps">
        <button v-if="index" class="plain" @click="emit('previous')"><ChevronLeft/>上一项</button>
        <button class="plain" @click="emit('advance',false)">先跳过</button>
        <button v-if="choice" class="link" @click="emit('advance',true)">我想过了{{index+1<count?'，下一项':''}}<ChevronRight/></button>
      </div>
    </footer>
    <section v-if="expanded&&choice" class="recall-compare">
      <template v-if="quiz?.submitted&&quiz.question">
        <p v-if="quiz.question.explanation">{{quiz.question.explanation}}</p>
        <p v-if="quiz.question.reference">{{quiz.question.reference}}</p>
        <p v-if="quiz.question.correct?.length">{{answerText(quiz.question,{text:'',choices:quiz.question.correct})}}</p>
        <div v-for="part in quiz.question.parts" :key="part.id">
          <small>{{part.title}}</small><p>{{part.reference}}</p><p v-if="part.explanation">{{part.explanation}}</p>
        </div>
        <div v-if="quiz.answer"><small>当时的回答</small><p>{{answerText(quiz.question,quiz.answer)}}</p></div>
      </template>
      <template v-else-if="problem">
        <div v-if="problem.initial.trim()"><small>最初的想法</small><p>{{problem.initial}}</p></div>
        <div v-if="problem.current.trim()"><small>已保存的解释</small><p>{{problem.current}}</p></div>
      </template>
      <template v-else-if="reading">
        <p v-if="loading" role="status">正在读取个人记录…</p>
        <p v-else-if="error" role="alert">{{error}}</p>
        <template v-else>
          <div v-for="clip in clips.slice(0,shown)" :key="clip.id">
            <small>{{clipMark(clip.contentVersion,reading.contentVersion)}} {{clip.section}}</small>
            <blockquote class="iq-quote">{{clip.quote}}</blockquote>
            <p v-if="clip.thought">当时的想法　{{clip.thought}}</p>
            <button class="link" @click="visit(clip)">回到摘录位置<ArrowUpRight/></button>
          </div>
          <button v-if="shown<clips.length" class="link" @click="shown+=5">查看更多摘录</button>
          <div v-if="memo"><small>当时的随手记</small><p>{{memo}}</p></div>
          <p v-if="!clips.length&&!memo">{{reading.principle||'当前没有可对照的个人记录。'}}</p>
        </template>
      </template>
      <p v-else>{{choice.note}}</p>
      <button class="link" @click="choice.open()">{{choice.action}}<ArrowUpRight/></button>
    </section>
  </article>
</template>
<style scoped>
.recall-card{min-width:0;padding:26px 28px 22px;background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:8px;scroll-margin:18px}
.recall-card:focus{outline:none}
.recall-card:focus-visible{outline:2px solid var(--ui-accent);outline-offset:3px}
.recall-card header{display:flex;align-items:center;gap:7px 10px;font-size:13px;color:var(--ui-muted)}
.recall-card header .compact{margin-left:auto;margin-right:-6px;color:var(--ui-ink)}
.recall-card .recall-kind{flex:none;color:var(--iq-brass);font-variant-numeric:tabular-nums}
.recall-card .recall-origin{min-width:0}
.recall-card .iq-confirmed{display:inline-flex;flex:none;gap:4px;align-items:center}
.recall-card h2{font:600 20px/1.55 var(--font-ui);margin-top:9px;white-space:pre-line;text-wrap:pretty}
.recall-card .recall-prompt,.recall-card .recall-writing>span{color:var(--ui-muted);font-size:13px;line-height:1.7}
.recall-card .recall-prompt{margin-top:13px}
.recall-card .recall-writing{margin-top:21px;gap:8px}
.recall-card .recall-writing small{margin-left:8px;font-size:12px}
.recall-card textarea{font-size:14px;line-height:1.6;min-height:90px;padding:11px 14px;background:var(--ui-page);border-radius:5px}
.recall-card textarea::placeholder{color:var(--ui-muted)}
.recall-card footer.iq-line{margin-top:20px;border-top:1px solid var(--ui-line);padding-top:8px;gap:4px 12px}
.recall-card footer button,.recall-card .recall-compare button{font-size:13px}
.recall-card .recall-toggle{margin-left:-6px}
.recall-card .recall-toggle[aria-expanded=true] svg{transform:rotate(180deg)}
.recall-card .recall-steps{gap:2px 5px;margin-left:auto}
.recall-card .recall-steps .plain,.recall-card .recall-write{color:var(--ui-muted)}
.recall-card .recall-compare{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;justify-items:start;padding-top:16px;line-height:1.9}
.recall-card .recall-compare p{white-space:pre-wrap}
.recall-card .recall-compare small{display:block;margin-bottom:4px;color:var(--iq-brass)}
@container(max-width:590px){
  .recall-card{padding:17px 18px 14px}
  .recall-card h2{font-size:18px}
  .recall-card header{flex-wrap:wrap}
  .recall-card .recall-origin{order:3;width:100%}
  .recall-card .recall-steps button{padding-inline:4px}
}
</style>
