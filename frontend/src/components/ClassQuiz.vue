<script setup lang="ts">
import {computed,onUnmounted,reactive,ref} from 'vue'
import {ArrowLeft,ArrowRight,BookmarkCheck,BookmarkPlus,CheckCircle2,ChevronLeft,ChevronRight,Eye,RotateCcw} from 'lucide-vue-next'
import {kinds,type Answer,type Question} from '../types'
import {time,type Attempt,type Detail,type LessonState} from '../course'
const props=defineProps<{detail:Detail;question?:string;compact?:boolean;expand?:()=>Promise<void>;save:(path:string,changes:Record<string,unknown>)=>Promise<LessonState>}>()
const emit=defineEmits<{back:[attempt?:Attempt];message:[s:string]}>()
const keys=computed(()=>Object.keys(props.detail.questions))
const key=ref([props.question,props.detail.record.cursor].find(k=>k&&keys.value.includes(k))||keys.value[0]||'')
const index=computed(()=>keys.value.indexOf(key.value))
const entry=computed<Attempt>(()=>props.detail.record.practice[key.value]||{})
const q=computed<Question>(()=>entry.value.question||props.detail.questions[key.value])
const reveal=ref(false),busy=ref(false),error=ref(''),dirty=ref(false)
const answer=reactive<Required<Answer>>({text:'',choices:[],parts:{}})
const options=computed(()=>q.value.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:q.value.options)
const selected=(id:string)=>answer.choices.includes(id)
const feedback=computed(()=>!!entry.value.submitted||reveal.value)
const canSubmit=computed(()=>!!answer.text.trim()||!!answer.choices.length||Object.values(answer.parts).some(x=>x.trim()))
const levels=[{id:'learning',name:'没想清'},{id:'familiar',name:'基本懂'},{id:'mastered',name:'能解释'}] as const
let timeout:ReturnType<typeof setTimeout>|undefined
let version=0
function load(){
  const draft=entry.value.answer
  answer.text=draft?.text||''
  answer.parts={...(draft?.parts||{})}
  answer.choices=[...(draft?.choices||[])]
  reveal.value=false;dirty.value=false;error.value=''
}
load()
function changed(){
  version++
  dirty.value=true
  clearTimeout(timeout)
  timeout=setTimeout(()=>void flush().catch(()=>{}),440)
}
function choose(id:string){
  const multiple=q.value.question_type==='multiple_choice'
  answer.choices=multiple?selected(id)?answer.choices.filter(x=>x!==id):[...answer.choices,id]:[id]
  changed()
}
async function write(action:string,extra:Record<string,unknown>={}){
  const serial=version,current=key.value
  const payload={text:answer.text,choices:[...answer.choices],parts:{...answer.parts}}
  await props.save('/lesson-practice',{question_id:current,action,answer:payload,...extra})
  if(current===key.value&&version===serial){
    if(['draft','submit'].includes(action))dirty.value=false
    error.value=''
  }
}
async function flush(){
  clearTimeout(timeout)
  if(!dirty.value||entry.value.submitted)return
  try{await write('draft')}catch(e){error.value='保存失败，请保留草稿。'+String(e);throw e}
}
async function run(work:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await work()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function step(delta:number){
  const next=keys.value[index.value+delta]
  if(!next)return
  await flush()
  await props.save('/lessons/progress',{cursor:next,tab:'quiz'})
  key.value=next;load()
}
function act(action:string,extra:Record<string,unknown>={}){
  void run(async()=>{
    clearTimeout(timeout)
    if(action!=='submit')await flush()
    await write(action,extra)
    if(action==='repeat')load()
  })
}
function back(){void run(async()=>{await flush();emit('back',entry.value)})}
onUnmounted(()=>clearTimeout(timeout))
defineExpose({flush})
</script>

<template>
  <section class="ui quiz-room" :class="{mini:compact}">
    <div v-if="!q" class="blank"><h2>这节课还没有练习</h2><p>在课程编辑里添加随堂题或关联题库后，就能在这里作答。</p><button @click="back">回到课堂</button></div>
    <template v-else>
      <div class="quiz-top">
        <div class="row between wrap">
          <small>随堂练习　·　第 {{index+1}} / {{keys.length}} 题　{{kinds[q.question_type]}}</small>
          <button v-if="compact&&expand" class="link" :disabled="busy" @click="run(expand)">展开作答<ArrowRight/></button>
          <div v-else-if="keys.length>1" class="row"><button class="plain" :disabled="index<1||busy" @click="run(()=>step(-1))"><ChevronLeft/>上一题</button><button class="plain" :disabled="index>=keys.length-1||busy" @click="run(()=>step(1))">下一题<ChevronRight/></button></div>
        </div>
        <h1>{{q.title}}</h1>
        <p class="explanation" v-if="q.material">{{q.material}}</p>
      </div>
      <div class="quiz-panes">
        <section class="stack">
          <div class="row between"><h3>{{entry.submitted?'原回答':'你的回答'}}</h3>
            <small>{{entry.submitted?'已提交':dirty?'保存中…':entry.answer?'草稿已保存':''}}</small>
          </div>
          <div v-if="options.length" class="stack">
            <button class="quiz-option" :disabled="entry.submitted||busy" v-for="o in options" :key="o.id" :aria-pressed="selected(o.id)" :class="{active:selected(o.id)}" @click="choose(o.id)">
              <span>{{q.question_type==='true_false'?(o.id==='true'?'✓':'×'):o.id}}</span>{{o.text}}
            </button>
          </div>
          <template v-else-if="q.parts.length">
            <label v-for="part in q.parts" :key="part.id">{{part.title}}
              <textarea v-model="answer.parts[part.id]" :disabled="entry.submitted||busy" @input="changed" rows="4" maxlength="20000"></textarea>
            </label>
          </template>
          <textarea v-else-if="!entry.submitted" rows="8" placeholder="先不看答案，用自己的话写下来。" aria-label="你的回答" v-model="answer.text" :disabled="busy" @input="changed" maxlength="60000"></textarea>
          <p v-else class="explanation">{{answer.text}}</p>
          <div class="row wrap">
            <button class="primary" v-if="!entry.submitted" :disabled="busy||!canSubmit" @click="act('submit')">提交答案</button>
            <button v-if="!entry.submitted" class="plain" @click="reveal=!reveal"><Eye/>{{reveal?'收起参考':'查看参考'}}</button>
            <button v-else class="plain" :disabled="busy" @click="act('repeat')"><RotateCcw/>再答一次</button>
          </div>
          <template v-if="entry.submitted&&detail.lesson.hints.length">
            <h3>核对思路</h3>
            <p class="quiz-hint" v-for="(hint,n) in detail.lesson.hints" :key="n"><span>{{String(n+1).padStart(2,'0')}}</span>{{hint}}</p>
          </template>
        </section>
        <section v-if="feedback" class="stack">
          <h3>参考答案</h3>
          <b v-if="entry.submitted&&entry.correct!==null" :class="entry.correct?'accent':'error-text'">{{entry.correct?'回答正确':'再核对一下'}}</b>
          <p v-if="q.correct?.length">{{options.filter(x=>q.correct.includes(x.id)).map(x=>x.text).join('、')}}</p>
          <p class="explanation" v-if="q.reference">{{q.reference}}</p>
          <p v-for="(x,n) in q.parts" :key="x.id" class="explanation">{{n+1}}. {{x.reference}}</p>
          <p class="explanation" v-if="q.explanation">{{q.explanation}}</p>
          <template v-if="entry.submitted">
            <hr class="rule"><h3>学习自评</h3>
            <div class="row grade">
              <button v-for="level in levels" :key="level.id" :class="{active:level.id===entry.mastery}" :aria-pressed="level.id===entry.mastery" :disabled="busy" @click="act('rate',{mastery:level.id})"><CheckCircle2 v-if="level.id===entry.mastery"/>{{level.name}}</button>
            </div>
            <small v-if="!entry.mastery">对照参考答案，选出自己的理解程度。</small>
          </template>
          <small v-else>查看参考答案不会计入掌握记录。</small>
        </section>
        <section v-else-if="!compact" class="stack"><h3>完成后核对</h3><p class="muted">提交后可以对照参考答案，自评掌握程度，并把存疑的内容加入复习。</p></section>
      </div>
      <p class="error-text" role="alert" v-if="error">{{error}}</p>
      <div class="quiz-footer row wrap">
        <div v-if="compact&&keys.length>1" class="row">
          <button class="compact" :disabled="index===0" aria-label="上一题" @click="run(()=>step(-1))"><ChevronLeft/></button>
          <button class="compact" :disabled="index===keys.length-1" aria-label="下一题" @click="run(()=>step(1))"><ChevronRight/></button>
        </div>
        <button :disabled="busy" @click="act('review',{review:!entry.review})"><component :is="entry.review?BookmarkCheck:BookmarkPlus"/>{{entry.review?'已加入复习':'加入复习'}}</button>
        <button v-if="!compact" class="primary" @click="back"><ArrowLeft/>回到原课 {{entry.seconds?time(entry.seconds):''}}</button>
      </div>
    </template>
  </section>
</template>
<style scoped>
.quiz-room{display:flex;flex-direction:column;flex:1;min-height:0;min-width:0;padding:28px clamp(24px,3.5vw,60px) 0;overflow:auto;background:var(--ui-page)}
.quiz-top{padding-bottom:22px;display:grid;gap:15px;border-bottom:1px solid var(--ui-line)}
.quiz-top h1{font-size:25px;overflow-wrap:anywhere;white-space:pre-wrap}
.quiz-top>.row>small:first-child{background:var(--nav-bg);color:var(--ui-muted);padding:4px 9px;border-radius:5px;font-size:12px}
.quiz-panes{display:grid;grid-template-columns:1fr 1fr;flex:1;min-height:fit-content}
.quiz-panes section{padding:28px 32px 32px 0}
.quiz-panes section+section{padding:28px 0 32px 34px;border-left:1px solid var(--ui-line)}
.quiz-room .quiz-option{justify-content:flex-start;white-space:normal;padding:13px 17px;gap:16px;text-align:left}
.quiz-room .quiz-option span,.quiz-hint span{display:inline-grid;place-items:center;width:27px;height:27px;flex:none;border-radius:5px;color:var(--ui-accent);background:var(--chosen);font-size:12px}
.quiz-room button.active{border-color:var(--ui-accent)}
.quiz-room .grade{flex-wrap:wrap}
.quiz-room .grade button{flex:1;gap:5px;min-width:75px}
.quiz-room .quiz-hint{display:flex;gap:12px;align-items:baseline;line-height:1.7}
.quiz-footer{justify-content:flex-end;position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:18px 0}
.quiz-room.mini{padding:15px 16px 0;display:block;height:100%;background:transparent}
.mini .quiz-top h1{font-size:17px}
.mini .quiz-top{gap:10px;padding-bottom:14px}
.mini .quiz-panes{display:block}
.mini .quiz-panes section{border:0;padding:16px 0;gap:11px}
.mini .quiz-panes section+section{border-top:1px solid var(--ui-line)}
.mini .quiz-footer{position:static;padding:12px 0;background:transparent}
.mini .quiz-footer .row{margin-right:auto}
@media(max-width:920px){.quiz-panes{grid-template-columns:1fr}.quiz-panes section+section{border-left:0;padding:10px 0 16px;border-top:1px solid var(--ui-line)}.quiz-panes section{padding:18px 0}.quiz-footer{padding:10px 0}}
</style>
