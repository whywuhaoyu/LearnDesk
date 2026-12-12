<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ArrowLeft,Bookmark,BookOpen,Check,ChevronLeft,ChevronRight,Clock3,FileText,Highlighter,List,Maximize,Minimize,Moon,PanelRight,PenLine,Play,Settings2,Star,Sun,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {openMaterialLink,renderMaterialMarkdown} from '../materials'
import {entry,fileUrl,lessons,parseTime,time,uid,type Attempt,type Course,type Detail,type Lesson,type LessonNote,type LessonState,type Point,type Resource,type Tool} from '../course'
import type {ReaderPosition} from '../pdf_reader'
import ClassLab from './ClassLab.vue'
import ClassQuiz from './ClassQuiz.vue'
import PdfReader from './PdfReader.vue'
import WebSource from './WebSource.vue'
import Diagram from './LessonDiagram.vue'

const props=defineProps<{course:Course;point:Point;generation:string;covered:boolean}>()
const emit=defineEmits<{leave:[];open:[point:Point];mode:[mode:'class'|'quiz'|'lab'];message:[value:string];resource:[r:Resource];reload:[]}>()
const detail=ref<Detail>()
const lesson=computed(()=>detail.value!.lesson)
const record=computed(()=>detail.value!.record)
const ordered=lessons(props.course)
const seq=ordered.findIndex(l=>l.id===props.point.lesson_id)
const unit=props.course.units.findIndex(u=>u.lessons.some(l=>l.id===props.point.lesson_id))
const number=props.course.units[unit]?.lessons.findIndex(l=>l.id===props.point.lesson_id)+1
const mode=ref<'class'|'quiz'|'lab'>('class')
const tab=ref<Tool>('guide'),panel=ref(true),catalog=ref(false),options=ref(false)
const room=ref<HTMLElement>(),movie=ref<HTMLVideoElement>(),pdf=ref<InstanceType<typeof PdfReader>>()
const quiz=ref<InstanceType<typeof ClassQuiz>>(),lab=ref<InstanceType<typeof ClassLab>>()
const remote=ref<InstanceType<typeof WebSource>>(),webGuide=ref<InstanceType<typeof WebSource>>()
const videos=computed(()=>lesson.value.resources.filter(x=>x.kind==='video'))
const materials=computed(()=>lesson.value.resources.filter(x=>x.kind!=='video'))
const source=ref<Resource>(),material=ref<Resource>()
const key=(r?:Resource)=>r?detail.value?.resource_keys[r.id]||'':''
const seconds=ref(0),page=ref(1),manual=ref(''),speed=ref(1),error=ref(''),unavailable=ref(false)
const selected=ref(''),body=ref(''),editId=ref<string>(),prompt=ref(''),suggestion=ref(''),busy=ref(false),asked=ref(false)
const article=ref(''),mediaError=ref(''),guideError=ref('')
const savingNote=ref(false)
type NoteAnchor=Pick<LessonNote,'id'|'resource_id'|'seconds'|'handout_id'|'page'>
let pendingNote:NoteAnchor|undefined
const articleHtml=computed(()=>material.value?.file?.toLowerCase().endsWith('.md') ? renderMaterialMarkdown(article.value) : '')
const question=ref(props.point.question)
const full=ref(false),light=ref(localStorage.getItem('learndesk.class-light')==='1')
const compact=ref(window.innerWidth<=980)
const railWidth=ref(Math.min(550,Math.max(320,Number(localStorage.getItem('learndesk.handout-width'))||378)))
const railStyle=computed(()=>({'--rail':railWidth.value+'px'}))
const hidden=computed(()=>mode.value!=='class'||props.covered||options.value||catalog.value)
const showVideo=computed(()=>!hidden.value&&(!compact.value||!panel.value))
const showGuide=computed(()=>!hidden.value&&panel.value&&tab.value==='guide')
const personal=computed(()=>record.value?.bookmarks[key(material.value)])
const questions=computed(()=>Object.keys(detail.value?.questions||{}).length)
const tabs=computed(()=>[
  {id:'guide' as Tool,name:materials.value.length?'讲义':'本节'},
  {id:'notes' as Tool,name:'笔记'},
  ...(questions.value?[{id:'quiz' as Tool,name:'练习'}]:[]),
  ...(lesson.value.lab?[{id:'lab' as Tool,name:'实验'}]:[])
])
let alive=true,version=0,interval:ReturnType<typeof setInterval>|undefined
let queue=Promise.resolve(),reminder:ReturnType<typeof setTimeout>|undefined
let lastMedia=-1,lastPage=-1
function report(e:unknown){error.value=e instanceof Error?e.message:String(e)}
async function action(work:()=>unknown|Promise<unknown>){try{await work()}catch(e){report(e)}}
async function save(path:string,changes:Record<string,unknown>){
  const write=queue.then(async()=>{
    if(!detail.value||!alive)throw Error('当前小节已关闭')
    const updated=await api<LessonState>(path,{
      generation:props.generation,course_id:props.course.id,lesson_id:lesson.value.id,revision:record.value.revision,
      course_revision:detail.value.course_revision,...changes})
    if(alive)detail.value.record=updated
    return updated
  })
  queue=write.then(()=>{}).catch(report)
  return write
}
function progress(changes:Record<string,unknown>){return save('/lessons/progress',changes)}
function setMode(value:'class'|'quiz'|'lab'){mode.value=value;emit('mode',value)}
watch(light,enabled=>localStorage.setItem('learndesk.class-light',enabled?'1':'0'))
function settings(){
  options.value=!options.value;catalog.value=false;manual.value=time(seconds.value)
}
function dismissError(){error.value='';pendingNote=undefined}
async function retry(){
  error.value=''
  if(!detail.value){unavailable.value=false;await initialize();return}
  if(pendingNote&&body.value.trim()){await saveNote();return}
  await flush()
  emit('message','本节记录已保存')
}
function speedChange(){
  if(movie.value)movie.value.playbackRate=Number(speed.value)
}
function clock(value:number){
  if(!Number.isFinite(value))return
  seconds.value=Math.max(0,Math.floor(value))
}
function loaded(){
  if(!movie.value)return
  movie.value.playbackRate=speed.value
  if(seconds.value>0&&seconds.value<movie.value.duration)movie.value.currentTime=seconds.value
}
function pdfState(pos:ReaderPosition){page.value=pos.page}
async function savePlace(){
  if(!detail.value)return
  if(movie.value&&movie.value.readyState>0&&mode.value==='class')clock(movie.value.currentTime)
  const video=source.value,m=material.value
  if(video&&seconds.value!==lastMedia){
    const value=seconds.value
    await progress({resource_id:video.id,seconds:value})
    lastMedia=value
  }
  if(m&&['pdf','article'].includes(m.kind)&&page.value!==lastPage){
    const value=page.value
    await progress({resource_id:m.id,page:value,page_only:true})
    lastPage=value
  }
}
async function storeDraft(){
  clearTimeout(reminder)
  if(detail.value&&body.value!==(record.value.note_draft||''))await progress({note_draft:body.value})
}
function draftChanged(){if(!body.value.trim())pendingNote=undefined;clearTimeout(reminder);reminder=setTimeout(()=>void action(storeDraft),520)}
async function flush(){
  clearTimeout(reminder)
  if(!detail.value)return
  await quiz.value?.flush();await lab.value?.flush()
  await storeDraft()
  await savePlace()
  await queue
}
async function hideSources(){await remote.value?.hideNative();await webGuide.value?.hideNative()}
async function chooseSource(id:string,initial=false){
  const target=videos.value.find(r=>r.id===id)
  if(!target)return
  if(!initial){await savePlace();await remote.value?.hideNative()}
  source.value=target
  mediaError.value=''
  seconds.value=Math.round(record.value.positions[key(target)]||0)
  lastMedia=seconds.value;manual.value=time(seconds.value)
  if(!initial)await progress({resource_id:target.id,seconds:seconds.value})
}
async function chooseHandout(id:string,preferBookmark=false,suggested=false){
  const target=materials.value.find(r=>r.id===id)
  if(!target)return
  if(material.value){await savePlace();await webGuide.value?.hideNative()}
  const token=++version
  material.value=target;guideError.value='';article.value=''
  const k=key(target)
  page.value=suggested&&target.kind==='pdf'?(target.page||1):
    (preferBookmark?record.value.bookmarks[k]:null)||record.value.pages?.[k]||record.value.bookmarks[k]||target.page||1
  lastPage=page.value
  if(target.file&&target.kind==='article'){
    const response=await fetch(fileUrl(target))
    if(token!==version)return
    if(!response.ok){guideError.value='暂时不能读取这份文章。';return}
    const content=await response.text()
    if(token===version)article.value=content
  }
  if(alive&&record.value.handout!==k&&['pdf','article'].includes(target.kind)){
    await progress({resource_id:target.id,page:page.value,page_only:true})
  }
  await nextTick()
  if(textHost.value&&target.kind==='article')textHost.value.scrollTop=page.value-1
}
const textHost=ref<HTMLElement>()
function scrollText(){
  if(material.value?.kind==='article'&&material.value.file&&textHost.value)page.value=Math.min(100000,Math.round(textHost.value.scrollTop)+1)
}
async function jumpPage(value:number){
  if(!Number.isInteger(value)||value<1||value>100000)throw Error('请输入有效页码')
  page.value=value
  await nextTick()
  if(material.value?.kind==='article'&&textHost.value)textHost.value.scrollTop=value-1
  if(material.value?.kind==='pdf'){
    await pdf.value?.goTo(value)
    await webGuide.value?.toPage()
  }
  await savePlace()
}
const canBookmark=computed(()=>!material.value?.file||pdf.value?.pageReady===true)
async function bookmark(){
  const target=material.value,value=page.value
  if(!target||!canBookmark.value)return
  await progress({resource_id:target.id,page:value})
  if(material.value===target){
    lastPage=value
    emit('message','已保存个人书签，第 '+value+' 页')
  }
}
function seek(value:number){
  if(movie.value&&Number.isFinite(movie.value.duration)&&value>movie.value.duration)throw Error('这个时间超过了视频时长')
  seconds.value=Math.round(value);manual.value=time(value)
  if(movie.value&&movie.value.readyState>0)movie.value.currentTime=value
  remote.value?.seekTo(value)
}
async function confirmTime(){
  const s=parseTime(manual.value)
  if(s===null)throw Error('时间格式应为 12:36 或 1:12:36')
  seek(s)
  await savePlace()
  options.value=false
  emit('message','播放位置已保存')
}
async function saveNote(){
  if(savingNote.value)return
  if(!body.value.trim())throw Error('请填写笔记')
  clearTimeout(reminder)
  const prior=record.value.notes.find(n=>n.id===editId.value)
  const content=body.value
  // 初次点击就固定位置，等待重试时播放和翻页都不会改变这条笔记的锚点。
  const anchor=pendingNote??{
    id:prior?.id??uid(),resource_id:prior?prior.resource_id:source.value?.id||'',
    seconds:prior?prior.seconds:seconds.value,handout_id:prior?prior.handout_id:material.value?.id||'',
    page:prior?prior.page:page.value
  }
  savingNote.value=true
  try{
    await savePlace()
    await save('/lessons/notes',{...anchor,body:content})
    pendingNote=undefined
    error.value=''
    if(body.value===content){body.value='';editId.value=undefined}
    emit('message','笔记已保存')
  }catch(e){
    pendingNote=anchor
    throw e
  }finally{savingNote.value=false}
}
async function restoreNote(n:LessonNote){
  if(n.resource_id_key&&detail.value?.resource_keys[n.resource_id]!==n.resource_id_key)throw Error('笔记关联的视频已更换，原记录仍保留。')
  if(n.handout_id_key&&detail.value?.resource_keys[n.handout_id]!==n.handout_id_key)throw Error('笔记对应的讲义已更换，原记录仍保留。')
  if(n.resource_id&&n.resource_id!==source.value?.id)await chooseSource(n.resource_id)
  if(n.resource_id)seek(n.seconds)
  if(n.handout_id&&n.handout_id!==material.value?.id)await chooseHandout(n.handout_id)
  await show('guide')
  if(n.handout_id)await jumpPage(n.page)
}
function addSelection(){body.value+=(body.value?'\n':'')+selected.value;draftChanged()}
function edit(n:LessonNote){
  if(body.value.trim()&&body.value!==n.body){error.value='请先保存正在写的笔记。';return}
  pendingNote=undefined;editId.value=n.id;body.value=n.body
}
async function show(next:Tool,expanded=false,initial=false){
  if(!initial)await flush()
  if(next==='lab'||next==='quiz'&&expanded){
    movie.value?.pause()
    await hideSources()
    setMode(next)
  }else{
    setMode('class')
    panel.value=true
  }
  tab.value=next;catalog.value=false;options.value=false
  if(initial||record.value.tab!==next){
    await progress({tab:next,resource_id:source.value?.id||''})
  }
  await nextTick()
  if(next==='notes')room.value?.querySelector<HTMLTextAreaElement>('.note-input')?.focus()
}
async function returnFromTask(attempt?:Attempt){
  await flush()
  setMode('class');tab.value='guide';panel.value=!compact.value
  await nextTick()
  if(attempt?.source){
    const r=videos.value.find(x=>key(x)===attempt.source)
    if(r&&r.id!==source.value?.id)await chooseSource(r.id)
    if(r)seek(attempt.seconds||0)
    else error.value='原视频已调整，保留作答时的时间点。'
    const original=materials.value.find(x=>key(x)===attempt.handout)
    if(original&&original.id!==material.value?.id)await chooseHandout(original.id)
    const at=attempt.bookmarks?.[key(material.value)]
    if(at)await jumpPage(at)
  }
  await progress({tab:'guide'})
}
async function navigate(l?:Lesson){
  if(!l)return
  await flush();await hideSources()
  emit('open',entry(props.course,l))
}
async function done(){
  await flush()
  await progress({done:!record.value.done})
  emit('message',record.value.done?'已标记学完，作答与实验结果单独记录。':'已恢复为学习中')
  emit('reload')
}
function excerptSelection(){
  const selection=window.getSelection()
  if(selection&&selection.toString().trim()&&room.value?.contains(selection.anchorNode))selected.value=selection.toString().slice(0,4000)
}
async function ask(confirmed:boolean){
  suggestion.value=''
  const question=prompt.value.trim()||'能给我一点提示吗？'
  busy.value=true
  try{
    const data=await api('/tutor/prepare',{generation:props.generation,course_id:props.course.id,lesson_id:lesson.value.id,
      excerpt:selected.value.slice(0,4000),question,confirmed})
    if(!confirmed){
      suggestion.value=(data.hints.length?data.hints:[lesson.value.guide||lesson.value.goal||'试着把疑问写成一句能验证的问题。']).join('\n')
      return
    }
    const result=await native<{answer:string;status:number}>('lesson_tutor_ask',{excerpt:data.excerpt,question:data.question})
    if(result.status===401)throw Error('请先登录本机 DeepTutor。')
    if(!result.answer)throw Error('未收到有效回复，可以先查看本节提示。')
    suggestion.value=result.answer
  }finally{asked.value=false;busy.value=false}
}
function attachReply(){
  body.value+= (body.value?'\n\n':'')+suggestion.value
  draftChanged()
}
async function fullscreen(){
  if(window.__TAURI__){
    const w=window.__TAURI__.window.getCurrentWindow()
    await w.setFullscreen(!await w.isFullscreen());full.value=await w.isFullscreen()
  }else{
    if(document.fullscreenElement)await document.exitFullscreen()
    else await room.value?.requestFullscreen()
    full.value=!!document.fullscreenElement
  }
}
function measure(){compact.value=window.innerWidth<=980;remote.value?.resize();webGuide.value?.resize()}
function resizeRail(e:PointerEvent){
  const splitter=e.currentTarget as HTMLElement
  splitter.setPointerCapture(e.pointerId)
  splitter.onpointermove=ev=>{railWidth.value=Math.min(window.innerWidth*.5,600,Math.max(310,window.innerWidth-ev.clientX))}
  splitter.onlostpointercapture=()=>{splitter.onpointermove=null;localStorage.setItem('learndesk.handout-width',String(railWidth.value))}
}
function keydown(e:KeyboardEvent){
  if(props.covered)return
  if(e.key==='Escape'){if(options.value)options.value=false;else if(catalog.value)catalog.value=false;else if(full.value)void action(fullscreen)}
  if(e.ctrlKey&&e.key.toLowerCase()==='n'&&mode.value==='class'&&!['INPUT','TEXTAREA'].includes((e.target as HTMLElement)?.tagName)){e.preventDefault();void action(()=>show('notes'))}
}
async function initialize(){
  const d=await api<Detail>('/lessons/'+props.course.id+'/'+props.point.lesson_id)
  if(!alive)return
  detail.value=d
  const previous=d.record.revision?d.record.tab:undefined
  const video=videos.value.find(x=>x.id===props.point.resource)||videos.value.find(x=>key(x)===record.value.source)||videos.value.find(x=>x.primary)||videos.value[0]
  if(video)await chooseSource(video.id,true)
  const requested=materials.value.find(r=>r.id===props.point.resource)
  const guide=requested||materials.value.find(r=>key(r)===record.value.handout)||materials.value.find(x=>x.kind==='pdf')||materials.value[0]
  if(guide)await chooseHandout(guide.id,props.point.bookmark,props.point.suggested)
  body.value=record.value.note_draft||''
  const preferred=props.point.tab||(previous&&previous!=='outline'?previous:lesson.value.lab?'lab':'guide')
  const next=preferred==='quiz'&&!questions.value||preferred==='lab'&&!lesson.value.lab?'guide':preferred
  await show(next,next==='quiz',true)
  if(compact.value&&videos.value.length&&next==='guide'&&!requested&&!props.point.bookmark)panel.value=false
  const note=record.value.notes.find(n=>n.id===props.point.note)
  if(note)await restoreNote(note)
  interval=setInterval(()=>{if(alive&&detail.value&&mode.value==='class')void action(savePlace)},5500)
}
onMounted(()=>{
  window.addEventListener('resize',measure);window.addEventListener('keydown',keydown)
  if(window.__TAURI__)void window.__TAURI__.window.getCurrentWindow().isFullscreen().then(x=>full.value=x).catch(()=>{})
  void initialize().catch(e=>{unavailable.value=!detail.value;report(e)})
})
onBeforeUnmount(()=>{
  alive=false;clearInterval(interval);clearTimeout(reminder)
  window.removeEventListener('resize',measure);window.removeEventListener('keydown',keydown)
  if(busy.value&&window.__TAURI__)void native('lesson_tutor_cancel').catch(()=>{})
})
defineExpose({flush,hideSources})
</script>

<template>
  <section ref="room" class="lecture" :class="{cinema:mode==='class'&&!light,studio:mode==='class',compactRoom:compact}" :style="railStyle">
    <div v-if="error" class="ui alert-line row" role="alert">
      <span class="grow">{{error}}</span>
      <button :disabled="savingNote" @click="action(retry)">重试保存</button>
      <button class="compact" @click="dismissError" aria-label="关闭提示"><X/></button>
    </div>
    <div v-if="!detail" class="ui blank"><BookOpen/><p>{{unavailable?'暂时无法打开这节课':'正在读取本节内容…'}}</p><button @click="emit('leave')">回到课程</button></div>
    <template v-else>
      <ClassQuiz v-if="mode==='quiz'" ref="quiz" :detail="detail" :question="question" :save="save" @back="a=>action(()=>returnFromTask(a))" @message="v=>emit('message',v)"/>
      <ClassLab v-if="mode==='lab'" ref="lab" :detail="detail" :save="save" @back="action(()=>returnFromTask())" @message="v=>emit('message',v)"/>
      <div v-show="mode==='class'" class="classroom">
        <header class="ui bar row">
          <span class="logo row"><BookOpen/>知习</span>
          <button class="compact" aria-label="退出课堂" title="返回" @click="emit('leave')"><ArrowLeft/></button>
          <span class="heading clip" :title="course.title+' / '+lesson.title"><span class="prefix">{{course.title}}　·　</span>第{{unit+1}}单元 第{{number}}节　{{lesson.title}}</span>
          <button class="plain" :class="{active:catalog}" @click="catalog=!catalog;options=false"><List/>目录</button>
          <div class="grow"/>
          <button class="compact" :class="{active:record.starred}" :aria-label="record.starred?'取消收藏':'收藏本节'" @click="action(()=>progress({starred:!record.starred}))"><Star :fill="record.starred?'currentColor':'none'"/></button>
          <button class="compact" :class="{active:options}" aria-label="播放与来源" title="播放与来源" @click="settings"><Settings2/></button>
          <button class="compact" aria-label="切换课堂明暗" @click="light=!light"><Sun v-if="!light"/><Moon v-else/></button>
          <button class="compact" :class="{active:panel}" :aria-label="panel?'收起侧栏':'展开侧栏'" @click="panel=!panel"><PanelRight/></button>
          <button class="compact" :aria-label="full?'退出全屏':'全屏'" @click="action(fullscreen)"><Minimize v-if="full"/><Maximize v-else/></button>
        </header>
        <main class="stage">
          <section v-show="!compact||!panel" class="canvas" @mouseup="excerptSelection">
            <template v-if="source">
              <div v-if="source.file&&!mediaError" class="movie">
                <video :key="source.id" :src="fileUrl(source)" ref="movie" controls playsinline preload="metadata"
                  @loadedmetadata="loaded" @timeupdate="clock(($event.target as HTMLVideoElement).currentTime)"
                  @pause="action(savePlace)" @ended="action(savePlace)" @error="mediaError='视频不能播放，请检查文件或切换来源。'"/>
              </div>
              <WebSource v-else-if="source.url" ref="remote" :key="source.id" :visible="showVideo" :resume="seconds" slot-name="primary"
                :resource="source" @time="clock" @error="v=>mediaError=v"/>
              <section v-else class="ui blank">
                <Play/><h3>暂时无法播放</h3><p>{{mediaError}}</p>
                <div class="row wrap">
                  <button class="primary" @click="mediaError=''">重试播放</button>
                  <button v-if="videos.length>1" @click="settings">切换来源</button>
                  <button @click="action(()=>show('guide'))">查看本节资料</button>
                </div>
              </section>
            </template>
            <article v-else class="ui reading stack">
              <small>{{course.title}}　/　第 {{unit+1}} 单元</small>
              <h1>{{lesson.title}}</h1>
              <p v-if="lesson.goal" class="explanation">{{lesson.goal}}</p>
              <Diagram v-if="lesson.diagram" :lesson="lesson"/>
              <p v-if="lesson.prerequisite" class="muted">预备知识　{{lesson.prerequisite}}</p>
              <p class="explanation" v-if="lesson.guide">{{lesson.guide}}</p>
              <blockquote v-if="lesson.example">{{lesson.example}}</blockquote>
              <pre v-if="lesson.code">{{lesson.code}}</pre>
              <h3 v-if="lesson.action">动手试试</h3><p v-if="lesson.action" class="explanation">{{lesson.action}}</p>
              <div class="row wrap">
                <button v-if="lesson.lab" @click="action(()=>show('lab'))">进入实验</button>
                <button v-if="questions" class="primary" @click="action(()=>show('quiz',true))">随堂练习</button>
              </div>
            </article>
          </section>
          <div v-if="panel&&!compact" class="seam" role="separator" aria-label="拖动调整工具宽度" @pointerdown="resizeRail"/>
          <aside v-show="panel" class="hand">
            <nav class="ui row handtabs">
              <button v-if="compact" class="plain" @click="panel=false"><ChevronLeft/>{{source?'视频':'正文'}}</button>
              <button v-for="t in tabs" :key="t.id" :aria-current="tab===t.id" class="plain" @click="action(()=>show(t.id))">{{t.name}}</button>
              <div class="grow"/>
              <button class="compact" aria-label="关闭工具" @click="panel=false"><X/></button>
            </nav>
            <div v-show="tab==='guide'" class="handview" @mouseup="excerptSelection">
              <div v-if="materials.length>1" class="ui selector">
                <select aria-label="本节资料" :value="material?.id" @change="action(()=>chooseHandout(($event.target as HTMLSelectElement).value))">
                  <option v-for="r in materials" :key="r.id" :value="r.id">{{r.title}}</option>
                </select>
              </div>
              <div class="ui row between wrap mark" v-if="material?.kind==='pdf'">
                <button class="link" @click="action(()=>jumpPage(material!.page||1))"><BookOpen/>建议 {{material.page||1}} 页</button>
                <button v-if="personal" class="plain" @click="action(()=>jumpPage(personal!))"><Bookmark/>书签 {{personal}} 页</button>
                <button :disabled="!canBookmark" @click="action(bookmark)" aria-label="保存当前页书签" title="保存当前页书签"><Bookmark :fill="personal===page?'currentColor':'none'"/>{{personal?'更新':'记下当前页'}}</button>
                <label v-if="material.url" class="remote-page">原站页码<input type="number" min="1" :value="page" @change="action(()=>jumpPage(Number(($event.target as HTMLInputElement).value)))"/></label>
              </div>
              <div v-if="guideError" class="ui blank"><FileText/><p>{{guideError}}</p><button @click="action(()=>show('notes'))">先记一笔</button></div>
              <PdfReader v-else-if="material?.kind==='pdf'&&material.file" ref="pdf" :fit-inset="4" :key="material.id" :url="fileUrl(material)"
                :title="material.title" :initial-state="{page,zoom:1,scroll:0}" @state="pdfState" @selection="s=>{if(s)selected=s.quote}"/>
              <WebSource v-else-if="material?.url" ref="webGuide" :key="material.id" :resource="material" :page="page" slot-name="companion" :visible="showGuide" :resume="0" @error="v=>guideError=v"/>
              <div v-else-if="material?.ref" class="ui blank"><FileText/><h3>{{material.title}}</h3>
                <button @click="emit('resource',material)">打开{{material.kind==='book'?'教材':'资料'}}</button></div>
              <div v-else ref="textHost" class="ui study-text stack" @scroll="scrollText">
                <template v-if="material">
                  <div v-if="articleHtml" class="handout-article" @click="openMaterialLink" v-html="articleHtml"/>
                  <template v-else><h3>{{material.title}}</h3><p class="explanation">{{material.text||article}}</p></template>
                </template>
                <template v-else>
                  <h3>学习目标</h3><p class="explanation">{{lesson.goal||lesson.title}}</p>
                  <template v-if="source&&lesson.guide"><h3>本节导读</h3><p class="explanation">{{lesson.guide}}</p></template>
                  <template v-if="lesson.check"><h3>自查</h3><p class="explanation">{{lesson.check}}</p></template>
                  <template v-if="lesson.mistake"><h3>容易混淆的地方</h3><p class="explanation">{{lesson.mistake}}</p></template>
                  <button v-if="questions" @click="action(()=>show('quiz',true))">开始随堂练习</button>
                </template>
              </div>
              <div class="ui selected row" v-if="selected"><span class="clip grow">{{selected}}</span>
                <button class="link" @click="action(()=>show('notes'))"><Highlighter/>引用提问</button>
                <button class="compact" aria-label="取消选段" @click="selected=''"><X/></button></div>
            </div>
            <div v-if="mode==='class'&&tab==='notes'" class="ui study-text stack journal">
              <div v-for="n in record.notes" :key="n.id" class="sheet-note stack">
                <div class="row">
                  <button class="stamp numeric" @click="action(()=>restoreNote(n))">{{n.resource_id?time(n.seconds):'回看本节'}}{{n.handout_id?'　·　'+n.page+' 页':''}}</button>
                  <div class="grow"/><small>已保存</small><button class="plain" @click="edit(n)">编辑</button>
                </div>
                <p class="explanation">{{n.body}}</p>
              </div>
              <label>{{editId?'修改笔记':source?'时间点笔记　'+time(seconds):'我的笔记'}}
                <textarea class="note-input" aria-label="笔记内容" v-model="body" @input="draftChanged" placeholder="记下自己的理解和疑问…" @keydown.ctrl.enter.prevent="action(saveNote)"/>
              </label>
              <div class="row"><small class="grow">{{body&&body===record.note_draft?'草稿已保存':'Ctrl + Enter 保存'}}</small>
                <button class="primary" :disabled="savingNote||!body.trim()" @click="action(saveNote)">{{editId?'保存修改':'保存笔记'}}</button></div>
              <hr class="rule"/>
              <h3>本节选段与提示</h3>
              <blockquote v-if="selected">{{selected}}
                <div class="row"><button class="link" @click="addSelection">引用到笔记</button><button class="link" @click="selected=''">清除选段</button></div>
              </blockquote>
              <label v-if="!selected">本节选段（向 DeepTutor 提问时使用）<textarea aria-label="引用选段" rows="2" maxlength="4000" placeholder="粘贴需要解释的文字" @change="selected=($event.target as HTMLTextAreaElement).value"/></label>
              <label>思考提问<textarea aria-label="思考提问" maxlength="1500" rows="2" :disabled="busy" v-model="prompt" placeholder="对照这节课，我还需要核对什么？"/></label>
              <div class="row wrap">
                <button :disabled="busy" @click="action(()=>ask(false))">看本节提示</button><button :disabled="busy" @click="asked=!asked">问 DeepTutor</button>
              </div>
              <section v-if="asked" class="quote stack">
                <small>只向本机 DeepTutor 发送上面的{{selected?'选段和':''}}问题。服务可能调用你配置的外部模型。</small>
                <div class="row wrap"><button :disabled="busy" @click="asked=false">取消</button>
                  <button class="primary" :disabled="busy||!prompt.trim()||!selected.trim()" @click="action(()=>ask(true))">{{busy?'等待回答…':'确认发送'}}</button></div>
              </section>
              <div v-if="suggestion" class="quote stack"><p class="explanation">{{suggestion}}</p><button @click="attachReply">摘到笔记草稿</button></div>
            </div>
            <ClassQuiz v-if="mode==='class'&&tab==='quiz'&&questions" ref="quiz" compact :detail="detail" :question="question" :save="save"
              @expand="action(()=>show('quiz',true))" @back="a=>action(()=>returnFromTask(a))" @message="v=>emit('message',v)"/>
          </aside>
          <div v-if="options||catalog" class="ui scrim" @click.self="options=false;catalog=false">
            <aside class="drawer stack" :class="{left:catalog}">
              <div class="row between"><h2>{{catalog?'课程目录':'播放与来源'}}</h2><button class="compact" aria-label="收起" @click="options=false;catalog=false"><X/></button></div>
              <template v-if="catalog">
                <div v-for="(u,idx) in course.units" :key="u.id" class="chapter">
                  <h4>第 {{idx+1}} 单元　{{u.title}}</h4>
                  <button v-for="v in u.lessons" :key="v.id" class="plain" :class="{active:v.id===lesson.id}" @click="action(()=>navigate(v))">{{v.title}}</button>
                </div>
              </template>
              <template v-else>
                <template v-if="source">
                  <label>课程视频
                    <select aria-label="视频来源" :value="source.id" @change="action(()=>chooseSource(($event.target as HTMLSelectElement).value))">
                      <option v-for="r in videos" :value="r.id" :key="r.id">{{r.primary?'主课　':''}}{{r.title}}</option>
                    </select>
                  </label>
                  <small>{{[source.author,source.access].filter(Boolean).join(' · ')}}</small>
                  <label v-if="source.file">播放速度<select v-model.number="speed" @change="speedChange"><option v-for="rate in [.5,.75,1,1.25,1.5,1.75,2]" :key="rate" :value="rate">{{rate}}×</option></select></label>
                  <label>手动保存时间点<input aria-label="手动时间点" v-model="manual" placeholder="12:36" @keydown.enter="action(confirmTime)"/></label>
                  <button @click="action(confirmTime)"><Clock3/>保存位置</button>
                  <small>各来源单独记录。原站无法读取的位置，可按播放器显示的时间手动填写。</small>
                  <hr class="rule"/>
                </template>
                <h4>本节资料</h4>
                <button v-for="r in materials" :key="r.id" class="plain item" @click="action(async()=>{await chooseHandout(r.id);await show('guide')})"><FileText/>{{r.title}}</button>
                <p v-if="!materials.length" class="muted">本节没有额外资料。</p>
                <h4>完成条件</h4><p class="explanation">{{lesson.check||'完成学习后手动标记。'}}</p>
                <button :class="{active:record.done}" @click="action(done)"><Check/>{{record.done?'恢复为学习中':'标记本节学完'}}</button>
              </template>
            </aside>
          </div>
        </main>
        <footer class="ui row between bar">
          <button class="plain" :disabled="seq<=0" @click="action(()=>navigate(ordered[seq-1]))"><ChevronLeft/>上一节</button>
          <button class="at-time numeric" @click="action(()=>show('notes'))"><PenLine/>{{source?'记时间点（'+time(seconds)+'）':'记笔记'}}</button>
          <div class="row">
            <button class="plain end" :class="{active:record.done}" @click="action(done)"><Check/>{{record.done?'已学完':'标记学完'}}</button>
            <button v-if="seq<ordered.length-1" class="plain" @click="action(()=>navigate(ordered[seq+1]))">下一节<ChevronRight/></button>
            <button v-else class="plain" @click="emit('leave')">回到课程<ChevronRight/></button>
          </div>
        </footer>
      </div>
    </template>
  </section>
</template>

<style scoped>
.lecture,.classroom,.hand,.handview {display:flex;flex-direction:column;min-width:0;min-height:0;flex:1;overflow:hidden}
.lecture{position:relative;background:var(--ui-page);color:var(--ui-ink)}
.lecture.studio{--ui-page:#f7f9fd;--ui-ink:#182438;--ui-line:#d6dde9;--ui-accent:#195abb;--ui-control:white;--ui-surface:#edf1f6;--ui-hover:#d9e5fb;--ui-muted:#596473;--chosen:#d8e9ff;--ui-on-accent:white;--canvas:#e6ebf2;color-scheme:light}
.lecture.cinema{--ui-page:#1e2126;--ui-ink:#e1e4eb;--ui-line:#393f48;--ui-accent:#69cceb;--ui-control:#282d33;--ui-surface:#191d22;--ui-hover:#323b45;--ui-muted:#abb3bf;--chosen:#2a3843;--ui-on-accent:#111a24;--canvas:#0f1115;--nav-bg:#202731;color-scheme:dark}
.ui.bar{flex:none;min-height:49px;padding:5px 17px;gap:8px;background:var(--ui-page);border-bottom:1px solid var(--ui-line)}
.ui.bar .logo{padding-right:17px;margin-right:4px;border-right:1px solid var(--ui-line);font-weight:600;font-size:17px;white-space:nowrap}
.ui.bar .logo svg{color:var(--ui-accent);width:19px;height:19px}
.ui.bar .heading{font-weight:500;max-width:69vw}
.lecture .ui.bar button{font-size:13px;padding-block:5px}
.lecture footer.bar{border:0;border-top:1px solid var(--ui-line);min-height:46px;position:relative}
.lecture footer.bar .at-time{position:absolute;left:50%;transform:translateX(-50%);color:var(--ui-accent)}
.stage{flex:1;display:flex;min-height:0;min-width:0;position:relative;overflow:hidden}
.canvas{display:flex;flex:1;align-items:center;justify-content:center;min-width:0;min-height:0;background:var(--canvas);overflow:hidden}
.movie{width:100%;height:100%;min-width:0;display:flex;align-items:center;justify-content:center;padding:clamp(9px,1.5vw,27px)}
.movie video{display:block;width:100%;height:auto;max-height:100%;border-radius:7px;background:#101317;box-shadow:0 0 0 1px var(--ui-line);outline:none}
.reading{align-self:stretch;overflow:auto;max-width:800px;width:100%;padding:clamp(25px,5vw,72px) clamp(24px,4.2vw,60px) 60px;gap:22px}
.reading>*{flex-shrink:0}.reading h1{font-size:26px}.reading p.explanation{font-size:16px;line-height:2.05}
blockquote{margin:0;border-left:2px solid var(--ui-accent);padding:7px 16px;white-space:pre-wrap;line-height:1.95;overflow-wrap:anywhere}
.lecture pre,.lecture .quote{padding:15px 17px;border:1px solid var(--ui-line);background:var(--ui-surface);border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
.seam{width:7px;flex:none;margin-inline:-3px;z-index:4;cursor:col-resize;touch-action:none;background:linear-gradient(to right,transparent 3px,var(--ui-line) 3px 4px,transparent 4px)}
.seam:hover{background:var(--ui-accent)}
.hand{width:clamp(310px,var(--rail),50%);flex:none}
.handtabs{flex:none;border-bottom:1px solid var(--ui-line);padding:0 15px;gap:12px}
.handtabs button.plain{border-radius:0;min-height:45px;padding-inline:3px;border-bottom:2px solid transparent;color:var(--ui-muted)}
.handtabs button.plain[aria-current=true]{border-bottom-color:var(--ui-accent);color:var(--ui-accent);font-weight:600}
.study-text{overflow:auto;flex:1;min-height:0;padding:22px;gap:17px}
.study-text>*{flex-shrink:0}.study-text .row button,.ui.mark button{font-size:13px;padding:4px 7px}
.mark,.selector,.selected{padding:12px 13px;gap:5px;flex:none}
.ui.selector select{font-size:13px;padding-block:5px}
.selector+.mark{padding-top:0}.mark .remote-page{display:flex;align-items:center;gap:9px}.mark .remote-page input{width:82px;padding:4px 7px}
.selected{border-top:1px solid var(--ui-line)}
.sheet-note{border-bottom:1px solid var(--ui-line);padding-bottom:17px;gap:8px}
.journal .sheet-note .stamp{border-color:var(--ui-accent);color:var(--ui-accent);font-size:13px;background:none;padding:1px 7px}
.journal .note-input{min-height:110px}
.scrim{position:absolute;inset:0;background:#090c1140;display:flex;z-index:8}
.drawer{margin-left:auto;background:var(--ui-page);width:min(420px,100%);height:100%;padding:21px;overflow:auto;box-shadow:0 8px 28px #11172233}
.drawer.left{margin:0 auto 0 0}
.chapter h4{padding-block:8px}
.chapter button.plain,.drawer button.item{display:flex;width:100%;text-align:left;justify-content:flex-start;white-space:normal;overflow-wrap:anywhere}
.alert-line{padding:7px 16px;color:#81361e;background:#ffefe6;max-height:125px;overflow:auto;flex:none;overflow-wrap:anywhere}
.alert-line button{background:white;border-color:#fad1ba}
.handview :deep(.pdf-reader){display:flex;flex-direction:column;flex:1;min-height:0;min-width:0;padding:0 9px 10px}
.handview :deep(.pdf-toolbar){display:flex;flex-wrap:wrap;gap:3px;height:auto;min-height:35px;padding:4px;background:var(--ui-surface);color:var(--ui-ink);justify-content:center}
.handview :deep(.pdf-toolbar button){width:auto;min-width:23px;min-height:25px;height:25px;padding:3px;color:inherit;font-size:12px;background:transparent}
.handview :deep(.pdf-toolbar .icon svg){width:15px;height:15px}
.handview :deep(.pdf-page-input){font-size:12px;gap:1px}.handview :deep(.pdf-toolbar-divider){display:none}
.handview :deep(.pdf-page-input input){width:39px;height:23px;font-size:12px}
.handview :deep(.pdf-scroll){padding:0;background:var(--ui-page)}
.handview :deep(.pdf-page-wrap){padding:8px 0;min-width:100%}
.handview :deep(.pdf-body){min-width:0}
.lecture.cinema .hand :deep(.kicker){background:var(--chosen);color:var(--ui-accent)}
.compactRoom .hand{flex:1;width:auto}.compactRoom .prefix,.compactRoom .logo{display:none}
.compactRoom .ui.bar{gap:5px;padding-inline:9px}
@media(max-width:710px){.lecture footer.bar .at-time{position:static;transform:none}.lecture .ui.bar button.end{display:none}.ui.bar .heading{max-width:30vw}.handtabs{gap:5px}}
.handout-article{font-size:15px;line-height:1.88;overflow-wrap:anywhere;min-width:0}
.handout-article :deep(:is(h1,h2,h3)){line-height:1.5;font-weight:600;margin:1.3em 0 .55em}
.handout-article :deep(h1){font-size:20px}.handout-article :deep(h2){font-size:17px}
.handout-article :deep(h3){font-size:16px}.handout-article > :deep(:first-child){margin-top:0}
.handout-article :deep(p){margin:.65em 0}.handout-article :deep(:is(ul,ol)){padding-left:1.5em}
.handout-article :deep(pre){font:13px/1.7 Consolas,monospace;overflow:auto;border-radius:6px;padding:12px;background:var(--ui-hover)}
.handout-article :deep(blockquote){margin:1em 0;border-left:2px solid var(--ui-accent);padding-left:12px;color:var(--ui-muted)}
.handout-article :deep(a){color:var(--ui-accent)}.handout-article :deep(table){display:block;overflow:auto;border-collapse:collapse}
.handout-article :deep(:is(th,td)){border:1px solid var(--ui-line);padding:5px 9px;min-width:7em}
</style>
