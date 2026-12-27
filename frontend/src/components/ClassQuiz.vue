<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onMounted,onUnmounted,reactive,ref} from 'vue'
import {ArrowLeft,ArrowRight,BookmarkCheck,BookmarkPlus,CheckCircle2,ChevronLeft,ChevronRight,Eye,Lightbulb,RotateCcw} from 'lucide-vue-next'
import {answerText,kinds,type Answer,type Question} from '../types'
import {attemptContext,time,type Attempt,type Detail,type LessonState,type StudyPosition} from '../course'
import SourcePreview from './SourcePreview.vue'
import AssetPreview from './AssetPreview.vue'
const props=defineProps<{detail:Detail;question?:string;review?:boolean;compact?:boolean;expand?:()=>Promise<void>;position:()=>StudyPosition;save:(path:string,changes:Record<string,unknown>)=>Promise<LessonState>}>()
const emit=defineEmits<{back:[attempt?:Attempt];message:[s:string];cursor:[key:string]}>()
const keys=computed(()=>Object.keys(props.detail.questions))
const cursor=props.detail.record.cursor
const key=ref(props.question||(cursor&&keys.value.includes(cursor)?cursor:keys.value[0])||'')
const index=computed(()=>keys.value.indexOf(key.value))
const removed=computed(()=>!!key.value&&index.value<0)
const entry=computed<Attempt>(()=>props.detail.record.practice[key.value]||{})
const q=computed<Question>(()=>entry.value.question||props.detail.questions[key.value])
const reveal=ref(false),busy=ref(false),error=ref(''),dirty=ref(false)
const host=ref<HTMLElement>(),reference=ref<HTMLElement>()
const answer=reactive<Required<Answer>>({text:'',choices:[],parts:{}})
protectDraft('随堂作答',()=>dirty.value?[answer.text,...Object.values(answer.parts),answer.choices.join('、')]:undefined)
const options=computed(()=>q.value.question_type==='true_false'?[{id:'true',text:'正确'},{id:'false',text:'错误'}]:q.value.options)
const selected=(id:string)=>answer.choices.includes(id)
const wrong=computed(()=>!!entry.value.submitted&&entry.value.correct===false)
const feedback=computed(()=>reveal.value||entry.value.submitted&&!wrong.value)
const hints=computed(()=>props.detail.lesson.hints)
const visibleHints=computed(()=>entry.value.submitted&&feedback.value?hints.value:hints.value.slice(0,entry.value.hint_count||0))
const rated=computed(()=>entry.value.self_rated||entry.value.correct==null&&!!entry.value.mastery)
const alreadySubmitted=computed(()=>keys.value.filter(k=>props.detail.record.practice[k]?.submitted).length)
const canSubmit=computed(()=>!!answer.text.trim()||!!answer.choices.length||Object.values(answer.parts).some(x=>x.trim()))
const levels=[{id:'learning',name:'没想清'},{id:'familiar',name:'基本懂'},{id:'mastered',name:'能解释'}] as const
let timeout:ReturnType<typeof setTimeout>|undefined
let version=0
let pending:Promise<void>|undefined
function load(){
  const draft=entry.value.answer
  answer.text=draft?.text||''
  answer.parts={...(draft?.parts||{})}
  answer.choices=[...(draft?.choices||[])]
  reveal.value=false;dirty.value=false;error.value=''
}
load()
onMounted(()=>{if(key.value&&!removed.value)emit('cursor',key.value)})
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
  if(pending)await pending
  if(!dirty.value||entry.value.submitted)return
  pending=write('draft')
  try{await pending}catch(e){error.value='草稿未保存，请保留文字。'+String(e);throw e}
  finally{pending=undefined}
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
  key.value=next;emit('cursor',next);load()
  host.value?.scrollTo({top:0})
}
function act(action:string,extra:Record<string,unknown>={}){
  void run(async()=>{
    clearTimeout(timeout)
    if(action!=='submit')await flush()
    await write(action,action==='submit'?{position:props.position()}:extra)
    if(action==='repeat'){load();host.value?.scrollTo({top:0})}
    if(action==='submit'&&feedback.value)await focusReference()
  })
}
async function focusReference(){
  await nextTick()
  if(props.compact||window.innerWidth<=920)reference.value?.scrollIntoView({block:'nearest'})
}
async function seeReference(){
  if(entry.value.submitted||entry.value.viewed_reference)return
  await flush()
  await write('reference')
}
async function beforeSource(){
  if(busy.value)throw Error('请稍后再查看原文')
  busy.value=true
  try{await seeReference()}catch(e){error.value=String(e);throw e}finally{busy.value=false}
}
function toggleReference(){
  void run(async()=>{
    if(reveal.value){reveal.value=false;return}
    await seeReference()
    reveal.value=true
    await focusReference()
  })
}
function shortcut(e:KeyboardEvent){
  if(e.isComposing||removed.value||busy.value||!canSubmit.value||entry.value.submitted)return
  e.preventDefault()
  act('submit')
}
function back(){void run(async()=>{await flush();emit('back',entry.value)})}
onUnmounted(()=>clearTimeout(timeout))
function recoveryText(){
  if(!q.value||entry.value.submitted||!canSubmit.value)return ''
  return ['随堂练习',q.value.title,answerText(q.value,answer)].join('\n')
}
defineExpose({flush,recoveryText})
</script>

<template>
  <section ref="host" class="ui quiz-room" :class="{mini:compact}" @keydown.ctrl.enter="shortcut">
    <div v-if="removed" class="blank" role="status">
      <h2>该题已从小节移出</h2>
      <p v-if="entry.question">{{entry.question.title}}</p>
      <p>原作答仍保留在学习记录中。回到课堂后可以选择本节现有练习。</p>
      <button @click="emit('back')">回到课堂</button>
    </div>
    <div v-else-if="!q" class="blank"><h2>这节课还没有练习</h2><p>在课程编辑里添加随堂题或关联题库后，就能在这里作答。</p><button @click="back">回到课堂</button></div>
    <template v-else>
      <div class="quiz-top">
        <div class="row between wrap">
          <small>随堂练习　·　第 {{index+1}} / {{keys.length}} 题　{{kinds[q.question_type]}}</small>
          <button v-if="compact&&expand" class="link" :disabled="busy" @click="run(expand)">展开作答<ArrowRight/></button>
          <div v-else-if="keys.length>1" class="row"><button class="plain" :disabled="index<1||busy" @click="run(()=>step(-1))"><ChevronLeft/>上一题</button><button class="plain" :disabled="index>=keys.length-1||busy" @click="run(()=>step(1))">下一题<ChevronRight/></button></div>
        </div>
        <h1>{{q.title}}</h1>
        <p class="explanation" v-if="q.material">{{q.material}}</p>
        <div v-if="q.source||q.attachments?.length" class="question-assets row wrap">
          <SourcePreview v-if="q.source" :source="q.source" :before-open="beforeSource" :allow-book-navigation="false"/>
          <AssetPreview v-for="path in q.attachments" :key="path" :path="path" thumbnail/>
        </div>
      </div>
      <div class="quiz-panes">
        <section class="stack">
          <div class="row between"><h3>{{entry.submitted?'原回答':'你的回答'}}</h3>
            <small role="status">{{entry.submitted?'已提交':dirty?(error?'草稿未保存':'正在保存…'):entry.answer?'草稿已保存':''}}</small>
          </div>
          <small v-if="attemptContext(entry)" class="answer-context">{{attemptContext(entry)}}</small>
          <small v-if="review&&entry.submitted">正在回看上次作答。选择「再答一次」后，原作答仍保留在学习记录中。</small>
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
            <button v-if="!entry.submitted&&visibleHints.length<hints.length" class="plain" :disabled="busy" @click="act('hint')"><Lightbulb/>{{visibleHints.length?'下一条提示':'看一条提示'}}</button>
            <button v-if="!entry.submitted" class="plain" :disabled="busy" :aria-expanded="reveal" @click="toggleReference"><Eye/>{{reveal?'收起参考':'查看参考'}}</button>
            <button v-else class="plain" :disabled="busy" @click="act('repeat')"><RotateCcw/>再答一次</button>
          </div>
          <template v-if="visibleHints.length">
            <h3>{{entry.submitted&&feedback?'核对思路':'本节提示'}}</h3>
            <p class="quiz-hint" v-for="(hint,n) in visibleHints" :key="n"><span>{{String(n+1).padStart(2,'0')}}</span>{{hint}}</p>
          </template>
        </section>
        <section v-if="feedback" ref="reference" class="stack">
          <h3>参考答案</h3>
          <b v-if="entry.submitted&&entry.correct!=null" :class="entry.correct?'accent':'error-text'">{{entry.correct?'回答正确':'再核对一下'}}</b>
          <p v-if="q.correct?.length">{{options.filter(x=>q.correct.includes(x.id)).map(x=>x.text).join('、')}}</p>
          <p class="explanation" v-if="q.reference">{{q.reference}}</p>
          <template v-for="(x,n) in q.parts" :key="x.id">
            <p class="explanation">{{n+1}}. {{x.reference}}</p>
            <p v-if="x.explanation" class="explanation muted">{{x.explanation}}</p>
          </template>
          <p class="explanation" v-if="q.explanation">{{q.explanation}}</p>
          <template v-if="entry.submitted">
            <hr class="rule"><h3>学习自评</h3>
            <div class="row grade">
              <button v-for="level in levels" :key="level.id" :class="{active:rated&&level.id===entry.mastery}" :aria-pressed="rated&&level.id===entry.mastery" :disabled="busy" @click="act('rate',{mastery:level.id})"><CheckCircle2 v-if="rated&&level.id===entry.mastery"/>{{level.name}}</button>
            </div>
            <small v-if="!rated">对照参考答案自评。选择“没想清”或“基本懂”会加入复习。</small>
          </template>
          <small v-else>本题会记为看过参考。提交后仍可核对自己的思路。</small>
        </section>
        <section v-else-if="wrong" class="stack retry" role="status">
          <h3>再核对一下</h3>
          <p>这次答案与参考不一致。可以先重答，也可以查看解析，原作答会保留。</p>
          <button :disabled="busy" @click="toggleReference"><Eye/>查看参考与解析</button>
        </section>
        <section v-else-if="!compact" class="stack guidance">
          <h3>{{q.question_type==='multiple_choice'?'选择所有符合条件的选项':options.length?'先作判断，再核对':'先写自己的判断'}}</h3>
          <p>{{options.length?'提交后会核对选项，答错时可以先重答。':'提交后可以对照参考答案，自评理解程度。'}}</p>
          <p v-if="hints.length">需要帮助时，可以逐条查看本节提示。作答记录会注明用过哪些帮助。</p>
          <small v-if="keys.length>1">本节已提交 {{alreadySubmitted}} / {{keys.length}} 题</small>
          <small>Ctrl + Enter 提交当前题</small>
        </section>
      </div>
      <p class="error-text" role="alert" v-if="error">{{error}}</p>
      <div class="quiz-footer row wrap">
        <div v-if="compact&&keys.length>1" class="row">
          <button class="compact" :disabled="index===0" aria-label="上一题" @click="run(()=>step(-1))"><ChevronLeft/></button>
          <button class="compact" :disabled="index===keys.length-1" aria-label="下一题" @click="run(()=>step(1))"><ChevronRight/></button>
        </div>
        <button :disabled="busy" @click="act('review',{review:!entry.review})"><component :is="entry.review?BookmarkCheck:BookmarkPlus"/>{{entry.review?'已加入复习':'加入复习'}}</button>
        <button v-if="!compact" :disabled="busy" :class="{primary:entry.submitted}" @click="back"><ArrowLeft/>回到原课 {{entry.source?time(entry.seconds):''}}</button>
      </div>
    </template>
  </section>
</template>
<style scoped>
.quiz-room{display:flex;flex-direction:column;flex:1;min-height:0;min-width:0;padding:28px clamp(24px,3.5vw,60px) 0;overflow:auto;background:var(--ui-page);overflow-wrap:anywhere}
.quiz-room .quiz-top,.quiz-room .quiz-footer{flex:none}
.quiz-room .question-assets :deep(img){max-width:100%;max-height:220px;object-fit:contain}
.quiz-room .question-assets :deep(button){white-space:normal}
.quiz-room .explanation,.quiz-room .quiz-option,.quiz-room textarea{font-size:16px;line-height:1.85}
.quiz-room .answer-context{color:var(--ui-accent);font-variant-numeric:tabular-nums}
.quiz-room .retry,.quiz-room .guidance{font-size:15px;line-height:1.85;color:var(--ui-muted)}
.quiz-room .retry h3,.quiz-room .guidance h3{color:var(--ui-ink)}
.quiz-room .retry button{align-self:flex-start}
.quiz-room .quiz-option:disabled,.quiz-room textarea:disabled{opacity:1;cursor:default;-webkit-text-fill-color:currentColor}
.quiz-room .quiz-option:disabled:not(.active){color:var(--ui-muted)}
.quiz-room .quiz-option.active{background:var(--chosen);color:var(--ui-accent)}
.quiz-room .quiz-option.active span{color:var(--ui-on-accent);background:var(--ui-accent)}
.quiz-top{padding-bottom:22px;display:grid;gap:15px;border-bottom:1px solid var(--ui-line)}
.quiz-top h1{font-size:25px;overflow-wrap:anywhere;white-space:pre-wrap}
.quiz-top>.row>small:first-child{background:var(--nav-bg);color:var(--ui-muted);padding:4px 9px;border-radius:5px;font-size:12px}
.quiz-panes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));flex:1 0 auto}
.quiz-panes section{padding:28px 32px 32px 0;min-width:0}
.quiz-panes section+section{padding:28px 0 32px 34px;border-left:1px solid var(--ui-line)}
.quiz-room .quiz-option{justify-content:flex-start;white-space:pre-wrap;padding:13px 17px;gap:16px;text-align:left}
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
.mini .quiz-option{padding:10px;gap:10px;font-size:15px}
.mini .explanation{font-size:15px}
.mini .quiz-panes .row{gap:6px}
.mini .quiz-panes .row button{font-size:13px;padding:6px 8px}
.mini .quiz-footer{position:static;padding:12px 0;background:transparent}
.mini .quiz-footer .row{margin-right:auto}
@media(max-width:920px){.quiz-panes{grid-template-columns:1fr}.quiz-panes section+section{border-left:0;padding:10px 0 16px;border-top:1px solid var(--ui-line)}.quiz-panes section{padding:18px 0}.quiz-footer{padding:10px 0}}
</style>
