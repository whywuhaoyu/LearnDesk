<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ArrowLeft,Bookmark,BookOpen,Check,ChevronLeft,ChevronRight,Clock3,FileText,Highlighter,List,Maximize,Minimize,Moon,PanelRight,PanelRightClose,PanelRightOpen,PenLine,Play,RotateCcw,RotateCw,Settings2,Star,Sun,X} from 'lucide-vue-next'
import {api,ApiError,native} from '../api'
import {openMaterialLink,renderMaterialMarkdown} from '../materials'
import {entry,fileUrl,lessons,playbackRates,playbackRate,noteLocation,notePlace,notePoint,parseTime,time,uid,type Attempt,type Course,type Detail,type DraftAnchor,type Lesson,type LessonNote,type LessonState,type Point,type RecordRow,type Resource,type StudyPosition,type Tool} from '../course'
import {date} from '../types'
import {quoteRange,type ReaderPosition} from '../pdf_reader'
import {MessageCircleQuestion,Search,CornerUpLeft,PanelLeft,Plus,Quote,NotebookPen} from 'lucide-vue-next'
import {captureInquiry,inquiryCapture,inquiryFocus,inquiryUpdates,markInquiry,listInquiries,openInquiry,openInquirySource,type CaptureMode,type InquirySource,type InquirySummary} from '../inquiry'
import InquiryReminder from './InquiryReminder.vue'
import ClassLab from './ClassLab.vue'
import ClassQuiz from './ClassQuiz.vue'
import PdfReader from './PdfReader.vue'
import WebSource from './WebSource.vue'
import Diagram from './LessonDiagram.vue'

const props=defineProps<{course:Course;point:Point;generation:string;covered:boolean;narrow?:boolean;records?:RecordRow[]}>()
const emit=defineEmits<{search:[];toggleNav:[];leave:[];open:[point:Point];mode:[mode:'class'|'quiz'|'lab'];message:[value:string];resource:[r:Resource];reload:[]}>()
const detail=ref<Detail>()
const revisiting=ref(!!(props.point.revisit||props.point.note))
const courseQuestions=ref<InquirySummary[]>([])
const chapterQuestions=computed(()=>courseQuestions.value.filter(row=>row.source?.lessonId===props.point.lesson_id))
const previewText=ref('')
let queryIndex=0
async function refreshQuestions(){
  const index=++queryIndex
  try{
    const data=await listInquiries({courseId:props.course.id,limit:200})
    if(alive&&queryIndex===index)courseQuestions.value=data.items
  }catch{ /* 本节资源在个人问题列表不可用时仍可使用。 */ }
}
watch(inquiryUpdates,refreshQuestions)
const lesson=computed(()=>detail.value!.lesson)
const record=computed(()=>detail.value!.record)
const ordered=lessons(props.course)
const seq=ordered.findIndex(l=>l.id===props.point.lesson_id)
const unit=props.course.units.findIndex(u=>u.lessons.some(l=>l.id===props.point.lesson_id))
const number=props.course.units[unit]?.lessons.findIndex(l=>l.id===props.point.lesson_id)+1
const catalogFilter=ref('')
const chapters=computed(()=>{
  const query=catalogFilter.value.trim().toLowerCase()
  return props.course.units.map((chapter,index)=>({
    ...chapter,index,lessons:chapter.lessons.filter(l=>[chapter.stage,chapter.title,l.title,l.goal].join(' ').toLowerCase().includes(query))
  })).filter(chapter=>chapter.lessons.length)
})
const lessonRecords=computed(()=>{
  const rows=new Map<string,LessonState>()
  for(const r of props.records||[])if(r.course_id===props.course.id)rows.set(r.lesson_id,r)
  if(detail.value)rows.set(lesson.value.id,record.value)
  return rows
})
const completed=computed(()=>ordered.filter(l=>lessonRecords.value.get(l.id)?.done).length)
const mode=ref<'class'|'quiz'|'lab'>('class')
const tab=ref<Tool>('guide'),panel=ref(true),catalog=ref(false),options=ref(false)
const room=ref<HTMLElement>(),movie=ref<HTMLVideoElement>(),pdf=ref<InstanceType<typeof PdfReader>>()
const quiz=ref<InstanceType<typeof ClassQuiz>>(),lab=ref<InstanceType<typeof ClassLab>>()
const remote=ref<InstanceType<typeof WebSource>>(),webGuide=ref<InstanceType<typeof WebSource>>()
const videos=computed(()=>lesson.value.resources.filter(x=>x.kind==='video'))
const materials=computed(()=>lesson.value.resources.filter(x=>x.kind!=='video'))
const source=ref<Resource>(),material=ref<Resource>()
const localVideo=computed(()=>!!(source.value?.file||source.value?.media_url))
const localPdf=computed(()=>material.value?.kind==='pdf'&&!!(material.value.file||material.value.media_url))
const key=(r?:Resource)=>r?detail.value?.resource_keys[r.id]||'':''
const seconds=ref(0),page=ref(1),manual=ref(''),speed=ref(playbackRate()),error=ref(''),unavailable=ref(false)
const selected=ref(''),body=ref(''),prompt=ref(''),suggestion=ref(''),busy=ref(false),asked=ref(false),tipsOpen=ref(false)
const article=ref(''),mediaError=ref(''),guideError=ref('')
const savingNote=ref(false),retryNote=ref(false),noteAnchor=ref<DraftAnchor>(),selectionAnchor=ref<DraftAnchor>()
type NoteWrite={draft:boolean;content:string;anchor?:DraftAnchor}
const unconfirmed=ref<NoteWrite&{revision:number}>(),noteConflict=ref(false),reloading=ref(false)
const recoveredText=ref(''),needsRestart=ref(false)
const restartDialog=ref<HTMLDialogElement>(),restartText=ref(''),copyFailed=ref(false)
const noteBlocked=computed(()=>!!unconfirmed.value||noteConflict.value||reloading.value)
const conflictMessage='本节已有不同记录。当前文字仍在，重新载入前不会覆盖已有内容。'
const editing=computed(()=>detail.value?.record.notes.find(n=>n.id===noteAnchor.value?.id))
const noteFilter=ref(''),noteInput=ref<HTMLTextAreaElement>(),noteConfirmed=ref(false)
const visibleNotes=computed(()=>record.value.notes.filter(n=>n.body.toLowerCase().includes(noteFilter.value.trim().toLowerCase())))
const noteStatus=computed(()=>{
  if(noteConflict.value)return '已暂停保存'
  if(unconfirmed.value)return '保存结果待核对'
  if(savingNote.value)return '正在保存…'
  if(retryNote.value)return '尚未保存为笔记'
  if(!body.value)return noteConfirmed.value&&!noteAnchor.value?'笔记已保存':'Ctrl + Enter 保存'
  return body.value===record.value.note_draft&&noteAnchor.value?.id===record.value.note_draft_anchor?.id?'草稿已保存':'草稿待保存'
})
let noteWrite:Promise<void>|undefined
protectDraft('课堂笔记',()=>detail.value&&(noteBlocked.value||retryNote.value||savingNote.value||
  body.value!==(record.value.note_draft||''))?[body.value]:undefined)
const articleHtml=computed(()=>material.value?.file?.toLowerCase().endsWith('.md') ? renderMaterialMarkdown(article.value) : '')
const question=ref(props.point.question)
const full=ref(false)
const paper=computed(()=>!!detail.value&&!videos.value.length&&!material.value?.url&&
  (!material.value||material.value.kind==='text'||material.value.kind==='article'))
const paperLayout=computed(()=>paper.value&&!full.value)
const textLight=ref(localStorage.getItem('learndesk.text-light'))
const videoLight=ref(localStorage.getItem('learndesk.class-light')==='1')
const light=computed({
  get:()=>paper.value?(textLight.value===null?document.documentElement.dataset.theme!=='dark':textLight.value==='1'):videoLight.value,
  set(value:boolean){
    if(paper.value)textLight.value=value?'1':'0'
    else videoLight.value=value
    localStorage.setItem(paper.value?'learndesk.text-light':'learndesk.class-light',value?'1':'0')
  }
})
const compact=ref(window.innerWidth<=980)
const autoWidth=()=>Math.min(600,Math.max(378,Math.round(window.innerWidth*(paper.value ? .255 : .32))))
const railWidth=ref(Math.min(600,Math.max(310,Number(localStorage.getItem('learndesk.handout-width'))||autoWidth())))
const railStyle=computed(()=>({'--rail':railWidth.value+'px'}))
watch(paper,()=>{if(!localStorage.getItem('learndesk.handout-width'))railWidth.value=autoWidth()})
const hidden=computed(()=>mode.value!=='class'||props.covered||options.value||catalog.value)
const showVideo=computed(()=>!hidden.value&&(!compact.value||!panel.value))
const readingFirst=computed(()=>(!compact.value||paper.value)&&!source.value&&!!material.value&&['pdf','article','text'].includes(material.value.kind))
const showGuide=computed(()=>!hidden.value&&(readingFirst.value?!compact.value||!panel.value:panel.value&&tab.value==='guide'))
const pdfBesideVideo=computed(()=>!!source.value&&tab.value==='guide'&&localPdf.value&&!guideError.value)
const quotingGuide=computed(()=>pdfBesideVideo.value&&inquiryCapture.value?.options.classroom?.pdf)
const expandedGuide=ref(false),panelToggle=ref<HTMLButtonElement>()
watch([panel,compact,pdfBesideVideo],([shown,narrow,available])=>{
  if(!shown||narrow||!available)expandedGuide.value=false
  if(!shown&&room.value?.querySelector('.hand')?.contains(document.activeElement))void nextTick(()=>panelToggle.value?.focus())
})
const personal=computed(()=>record.value?.bookmarks[key(material.value)])
const questions=computed(()=>Object.keys(detail.value?.questions||{}).length)
const tabs=computed(()=>[
  {id:'guide' as Tool,name:materials.value.length&&!readingFirst.value?'讲义':'本节'},
  {id:'notes' as Tool,name:'笔记'},
  ...(questions.value?[{id:'quiz' as Tool,name:'练习'}]:[]),
  ...(lesson.value.lab?[{id:'lab' as Tool,name:'实验'}]:[])
])
let alive=true,version=0,interval:ReturnType<typeof setInterval>|undefined
let queue=Promise.resolve(),reminder:ReturnType<typeof setTimeout>|undefined
let lastMedia=-1,lastPage=-1
let temporaryPdfPage:number|undefined
function report(e:unknown){error.value=e instanceof Error?e.message:String(e)}
async function action(work:()=>unknown|Promise<unknown>){try{await work()}catch(e){report(e)}}
function conflict(){
  noteConflict.value=true;unconfirmed.value=undefined;clearTimeout(reminder)
  return Error(conflictMessage)
}
function samePosition(a?:DraftAnchor,b?:DraftAnchor){
  if(!a||!b)return a===b
  return a.id===b.id&&a.seconds===b.seconds&&a.page===b.page&&
    a.resource_id===b.resource_id&&a.resource_id_key===b.resource_id_key&&
    a.handout_id===b.handout_id&&a.handout_id_key===b.handout_id_key
}
async function readCurrent(){
  const boot=await api<{generation:string}>('/bootstrap')
  if(boot.generation!==props.generation){
    needsRestart.value=true
    throw conflict()
  }
  const latest=await api<Detail>('/lessons/'+props.course.id+'/'+props.point.lesson_id)
  if(!alive||!detail.value||latest.lesson.id!==props.point.lesson_id)throw Error('当前小节已关闭或更换')
  const same=latest.course_revision===detail.value.course_revision
  return {latest,same}
}
async function verifyNote(){
  const pending=unconfirmed.value
  if(!pending)return
  const {latest,same}=await readCurrent().catch(e=>{
    if(needsRestart.value)throw e
    throw Error('保存结果尚未确认。当前文字仍在，请恢复连接后再核对。')
  })
  if(pending!==unconfirmed.value)return
  if(!same)throw conflict()
  const state=latest.record
  if(state.revision===pending.revision){unconfirmed.value=undefined;return}
  const found=state.notes.find(n=>n.id===pending.anchor?.id)
  const matches=pending.draft
    ?state.note_draft===pending.content&&samePosition(pending.anchor,state.note_draft_anchor)
    :found?.body===pending.content&&samePosition(pending.anchor,found)&&!state.note_draft
  if(state.revision<pending.revision||!matches)throw conflict()
  // 只采纳已核对过的结果。响应断流时不能带着旧修订号再次提交。
  detail.value!.record=state
  unconfirmed.value=undefined
  return pending
}
async function save(path:string,changes:Record<string,unknown>,note?:NoteWrite){
  const write=queue.then(async()=>{
    if(!detail.value||!alive)throw Error('当前小节已关闭')
    if(noteBlocked.value)throw Error(noteConflict.value?conflictMessage:'请先核对笔记保存结果。')
    const revision=record.value.revision
    try{
      const updated=await api<LessonState>(path,{
        generation:props.generation,course_id:props.course.id,lesson_id:lesson.value.id,revision,
        course_revision:detail.value.course_revision,active:!revisiting.value,...changes})
      if(alive)detail.value.record=updated
      return updated
    }catch(e){
      if(e instanceof ApiError){
        if(e.dataChanged||e.status===409&&(quiz.value||lab.value)){
          needsRestart.value=true
          throw conflict()
        }
        if(note&&(!e.responseComplete||e.status===409||(e.status||0)>=500)){
          unconfirmed.value={...note,revision}
          if(await verifyNote())return record.value
        }
        if(e.status===409&&(note||body.value.trim()))throw conflict()
      }
      throw e
    }
  })
  queue=write.then(()=>{},()=>{})
  return write
}
function progress(changes:Record<string,unknown>){return save('/lessons/progress',changes)}
function setMode(value:'class'|'quiz'|'lab'){mode.value=value;emit('mode',value)}
watch(catalog,async shown=>{
  if(!shown)return
  catalogFilter.value=''
  await nextTick()
  room.value?.querySelector<HTMLElement>('.chapter [aria-current=step]')?.scrollIntoView({block:'nearest'})
})
function settings(){
  options.value=!options.value;catalog.value=false;manual.value=time(seconds.value)
}
async function retry(){
  error.value=''
  if(!detail.value){await initialize();return}
  if(retryNote.value&&body.value.trim())await saveNote()
  else if(unconfirmed.value)await storeDraft()
}
async function copyNoteText(text:string){
  try{await navigator.clipboard.writeText(text);emit('message','已复制笔记文字')}
  catch{
    if(text===body.value)noteInput.value?.select()
    throw Error('复制未成功。文字仍保留，请选中文字并按 Ctrl+C。')
  }
}
async function restartWithDrafts(copy:boolean){
  if(reloading.value)return
  reloading.value=true
  try{
    if(copy)await navigator.clipboard.writeText(restartText.value)
    // 等待系统剪贴板期间仍可用 Esc 返回课堂。迟到的回执不能刷新已继续编辑的窗口。
    if(restartDialog.value?.open)window.location.reload()
  }catch{
    if(!restartDialog.value?.open)return
    copyFailed.value=true
    restartDialog.value?.querySelector('textarea')?.select()
  }finally{reloading.value=false}
}
async function reloadNotes(){
  if(!noteConflict.value||reloading.value)return
  reloading.value=true
  try{
    if(needsRestart.value){
      // 课堂、随堂练习和实验共用写入入口，切库后要让用户核对当前全部文字。
      restartText.value=[body.value,recoveredText.value,quiz.value?.recoveryText(),lab.value?.recoveryText()].filter(Boolean).join('\n\n')
      copyFailed.value=false
      restartDialog.value?.showModal()
      return
    }
    const {latest,same}=await readCurrent()
    if(!same){
      needsRestart.value=true
      error.value='本地数据或课程版本已经改变。请先复制当前文字，再重新打开知习。'
      return
    }
    // 由用户明确选择重读。只载入最新记录，冲突中的文字留作副本，不参与自动保存。
    recoveredText.value=body.value
    detail.value!.record=latest.record
    body.value=latest.record.note_draft||'';noteAnchor.value=latest.record.note_draft_anchor
    lastMedia=currentPosition().seconds;lastPage=page.value
    noteConflict.value=false;retryNote.value=false;error.value=''
    if(mode.value==='class'){tab.value='notes';panel.value=true;catalog.value=false;options.value=false}
  }finally{reloading.value=false}
}
function speedChange(){
  localStorage.setItem('learndesk.playback-rate',String(speed.value))
  if(movie.value)movie.value.playbackRate=Number(speed.value)
}
function clock(value:number){
  if(!Number.isFinite(value))return
  seconds.value=Math.max(0,Math.floor(value))
}
function loaded(){
  if(!movie.value)return
  movie.value.playbackRate=speed.value
  if(seconds.value>0&&Number.isFinite(movie.value.duration))movie.value.currentTime=Math.min(seconds.value,movie.value.duration)
}
function skip(delta:number){
  const video=movie.value
  if(video&&Number.isFinite(video.duration))seek(Math.min(video.duration,Math.max(0,video.currentTime+delta)))
}
function pdfReady(count:number){
  const requested=temporaryPdfPage??page.value
  if(requested<=count)return
  // PDF 阅读器会把过大的初始页截到末页。这个自动调整不能改写个人续读页。
  temporaryPdfPage=count
  emit('message','这份讲义共 '+count+' 页，无法定位到第 '+requested+' 页。已显示末页，原续读位置保持不变。')
}
function pdfState(pos:ReaderPosition){
  if(selectionAnchor.value?.handout_kind==='pdf'&&selectionAnchor.value.page!==pos.page)clearSelection()
  page.value=pos.page
  restorePdfQuote()
  // 跨资料跳回笔记时，首次绘制可能在 goTo 返回之后。临时定位仍不能覆盖个人续读页。
  if(temporaryPdfPage===pos.page)lastPage=pos.page
  temporaryPdfPage=undefined
}
function currentPosition():StudyPosition{
  const video=movie.value
  if(video&&video.dataset.source===source.value?.id&&video.readyState>0&&mode.value==='class')clock(video.currentTime)
  return {resource_id:source.value?.id||'',seconds:seconds.value,handout_id:material.value?.id||'',page:page.value}
}
async function savePlace(){
  if(!detail.value||noteBlocked.value||revisiting.value)return
  const video=source.value,m=material.value,token=version
  const at=currentPosition()
  if(video&&!mediaError.value&&at.seconds!==lastMedia){
    await progress({resource_id:video.id,seconds:at.seconds})
    if(video===source.value)lastMedia=at.seconds
  }
  const samePage=()=>token===version&&m===material.value&&at.page===page.value
  if(m&&samePage()&&!guideError.value&&['pdf','article','text'].includes(m.kind)&&at.page!==lastPage){
    await progress({resource_id:m.id,page:at.page,page_only:true})
    if(samePage())lastPage=at.page
  }
}
function anchorPayload(anchor?:DraftAnchor){
  if(!anchor)return undefined
  const {id,resource_id,seconds,handout_id,page}=anchor
  return {id,resource_id,seconds,handout_id,page}
}
function captureNote():DraftAnchor{
  return {id:uid(),...currentPosition(),handout_kind:material.value?.kind,
    resource_id_key:key(source.value)||undefined,handout_id_key:key(material.value)||undefined}
}
function inquirySource(anchor=selectionAnchor.value||captureNote(),quote=selected.value):InquirySource{
  const q=question.value, isQuiz=tab.value==='quiz'&&q&&detail.value?.questions[q]
  const hasClock=!!anchor.resource_id&&(anchor.seconds>0||localVideo.value)
  return {kind:mode.value==='lab'?'lab':isQuiz?'quiz':'lesson',
    courseTitle:props.course.title,courseId:props.course.id,lessonId:lesson.value.id,lessonTitle:lesson.value.title,
    title:(isQuiz?isQuiz.title:lesson.value.title).slice(0,200),questionId:isQuiz?q:undefined,
    quote:(quote||(isQuiz?isQuiz.title:'')).slice(0,20000)||undefined,
    videoId:anchor.resource_id||undefined,videoKey:anchor.resource_id_key||undefined,
    seconds:hasClock?anchor.seconds:undefined,handoutId:anchor.handout_id||undefined,
    handoutKey:anchor.handout_id_key||undefined,page:anchor.handout_id?anchor.page:undefined}
}
function capture(how:CaptureMode='new',instant=false,note?:LessonNote){
  if(!detail.value)return
  const src=note?{...inquirySource(note,note.body),kind:'note',noteId:note.id}:inquirySource()
  if(how==='evidence'&&mode.value==='lab'&&detail.value.record.lab){
    const work=detail.value.record.lab
    src.quote=[work.result,work.reflection].filter(Boolean).join('\n').slice(0,20000)
  }
  const media=movie.value,resume=media&&!media.paused
  if(resume)media.pause()
  const onClose=()=>{if(resume)void nextTick(()=>{
    if(alive&&showVideo.value&&movie.value===media)void media.play().catch(()=>{})
  })}
  if(instant)markInquiry(src,{onClose})
  else {
    const classroom=how==='new'&&!!selected.value&&src.kind==='lesson'
      ?{unit:unit+1,lesson:number,pdf:selectionAnchor.value?.handout_kind==='pdf'}:undefined
    captureInquiry(src,how,{onClose,classroom})
  }
}
async function adoptPosition(){
  const pos=currentPosition()
  if(pos.resource_id&&!mediaError.value)await progress({resource_id:pos.resource_id,seconds:pos.seconds,active:true})
  if(pos.handout_id&&['pdf','article','text'].includes(material.value?.kind||'')&&!guideError.value)
    await progress({resource_id:pos.handout_id,page:pos.page,page_only:true,active:true})
  await progress({tab:tab.value,cursor:tab.value==='quiz'&&question.value&&detail.value?.questions[question.value]?question.value:'',active:true})
  lastPage=pos.page;lastMedia=pos.seconds;revisiting.value=false
  emit('message','已将当前位置设为续学位置。')
}
function noteSaved(){
  retryNote.value=false;error.value=''
  body.value='';noteAnchor.value=undefined;noteFilter.value=''
  noteConfirmed.value=true
}
async function resolvePending(){
  if(noteConflict.value)throw Error(conflictMessage)
  if(!unconfirmed.value)return false
  const checked=await verifyNote()
  error.value=''
  if(!checked||checked.draft)return false
  noteSaved()
  return true
}
async function storeDraft(){
  clearTimeout(reminder)
  if(noteWrite)await noteWrite
  if(!detail.value||await resolvePending())return
  const anchor=body.value.trim()?noteAnchor.value:undefined
  if(body.value!==(record.value.note_draft||'')||anchor?.id!==record.value.note_draft_anchor?.id){
    await save('/lessons/progress',{note_draft:body.value,note_draft_anchor:anchorPayload(anchor)},
      {draft:true,content:body.value,anchor})
  }
}
function draftChanged(){
  noteConfirmed.value=false
  if(!body.value.trim()){
    if(!editing.value)noteAnchor.value=undefined
    retryNote.value=false
  }else noteAnchor.value??=captureNote()
  clearTimeout(reminder)
  reminder=setTimeout(()=>void action(storeDraft),520)
}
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
  mediaError.value=target.media_error||''
  seconds.value=Math.round(record.value.positions[key(target)]||0)
  lastMedia=seconds.value;manual.value=time(seconds.value)
  if(!initial&&!revisiting.value&&!mediaError.value)await progress({resource_id:target.id,seconds:seconds.value})
}
async function chooseHandout(id:string,preferBookmark=false,suggested=false){
  const target=materials.value.find(r=>r.id===id)
  if(!target)return
  const token=++version
  if(material.value){await savePlace();await webGuide.value?.hideNative()}
  if(!alive||token!==version)return
  clearSelection()
  material.value=target;guideError.value=target.media_error||'';article.value='';temporaryPdfPage=undefined
  const k=key(target)
  page.value=suggested&&target.kind==='pdf'?(target.page||1):
    (preferBookmark?record.value.bookmarks[k]:null)||record.value.pages?.[k]||record.value.bookmarks[k]||target.page||1
  lastPage=page.value
  if(guideError.value)return
  if(target.file&&target.kind==='article'){
    try{
      const response=await fetch(fileUrl(target))
      if(!response.ok)throw Error()
      const content=await response.text()
      if(!alive||token!==version)return
      article.value=content
    }catch{
      if(alive&&token===version)guideError.value='暂时不能读取这份文章。请检查文件或重新加载。'
      return
    }
  }
  if(!revisiting.value&&record.value.handout!==k&&['pdf','article','text'].includes(target.kind)){
    // 临时查看建议页或书签时，仅更换正在查看的资料，不把该页写成个人续读位置。
    await progress({resource_id:target.id,page:preferBookmark||suggested?undefined:page.value,page_only:true})
  }
  await nextTick()
  if(token===version)restoreText()
}
const textHost=ref<HTMLElement>()
function restoreText(){
  if(textHost.value&&showGuide.value)textHost.value.scrollTop=page.value-1
}
watch(showGuide,shown=>{if(shown)restoreText()},{flush:'post'})
function scrollText(){
  positionMenu()
  if(showGuide.value&&textHost.value&&(material.value?.kind==='text'||material.value?.kind==='article'&&material.value.file&&article.value)){
    page.value=Math.min(100000,Math.round(textHost.value.scrollTop)+1)
  }
}
async function jumpPage(value:number,temporary=false){
  if(!Number.isInteger(value)||value<1||value>100000)throw Error('请输入有效页码')
  const target=material.value,sourceKey=key(target),token=version
  const current=()=>alive&&token===version&&target===material.value&&sourceKey===key(target)
  if(temporary){
    // 手动翻页到自动保存之间也可能直接去看建议页。先保存已绘制的个人页，再执行临时跳转。
    const confirmedPage=page.value
    await savePlace()
    if(!current()||confirmedPage!==page.value)return
  }
  if(localPdf.value){
    // PdfReader 在页面绘制成功后才会报告可记录的位置。
    await nextTick()
    if(!current())return
    temporaryPdfPage=temporary?value:undefined
    if(!await pdf.value?.goTo(value)||!current())return
    temporaryPdfPage=undefined
  }else{
    page.value=value
    await nextTick()
    if(!current())return
    restoreText()
    if(target?.kind==='pdf')await webGuide.value?.toPage()
  }
  if(!current())return
  if(temporary)lastPage=page.value
  await savePlace()
}
const canBookmark=computed(()=>!guideError.value&&(!localPdf.value||pdf.value?.pageReady===true))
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
  emit('message',revisiting.value?'已临时定位，原续学位置保持不变。':'播放位置已保存')
}
async function saveNote(){
  if(noteWrite)return noteWrite
  if(!body.value.trim())throw Error('请填写笔记')
  clearTimeout(reminder)
  const content=body.value
  const anchor=noteAnchor.value??=captureNote()
  savingNote.value=true
  noteWrite=(async()=>{
    try{
      if(await resolvePending())return
      await savePlace()
      await save('/lessons/notes',{...anchorPayload(anchor),body:content},{draft:false,content,anchor})
      noteSaved()
    }catch(e){
      retryNote.value=true
      throw e
    }finally{savingNote.value=false;noteWrite=undefined}
  })()
  return noteWrite
}
function classPosition():Point{
  if(!detail.value)return props.point
  const input=noteInput.value,at=captureNote()
  return {...entry(props.course,lesson.value,tab.value),question:tab.value==='quiz'?question.value:undefined,
    review:props.point.review&&question.value===props.point.question,
    revisit:revisiting.value?noteLocation(at):undefined,
    context:{panel:panel.value,expanded:mode.value!=='class',filter:noteFilter.value,
      scroll:room.value?.querySelector('.journal')?.scrollTop||0,
      selection:input?[input.selectionStart,input.selectionEnd]:undefined}}
}
// 对话框接管焦点后，仍以实际 Range 标出引用位置。选文变化时不回写讲义 DOM。
const textMenu=ref<{left:number;top:number}>()
const highlights=CSS.highlights as HighlightRegistry & Map<string,Highlight>
// PDF.js 会在栏宽变化时替换文字层。仅在原页、原选段且出现次序相同的情况下重建高亮。
let pdfQuote:{occurrence:number;layer:ChildNode|null}|undefined
function restorePdfQuote(){
  if(!pdfQuote||!selected.value||selectionAnchor.value?.page!==page.value)return
  const layer=room.value?.querySelector<HTMLElement>('.pdf-text-layer')
  if(!layer?.firstChild||layer.firstChild===pdfQuote.layer)return
  pdfQuote.layer=layer.firstChild
  const range=quoteRange(layer,selected.value,pdfQuote.occurrence)
  if(range&&range.toString().replace(/\s/g,'')===selected.value.replace(/\s/g,'')){
    highlights.set('lesson-quote',new Highlight(range))
  }
}
function clearSelection(){
  pdfQuote=undefined
  selected.value='';selectionAnchor.value=undefined;textMenu.value=undefined
  highlights?.delete('lesson-quote')
}
function positionMenu(){
  if(!textMenu.value)return
  const range=highlights?.get('lesson-quote') as (Highlight & Set<Range>)|undefined
  const selection=range?.values().next().value
  const rect=selection?.getBoundingClientRect()
  const host=room.value?.querySelector('.canvas .study-text,.canvas .reading')?.getBoundingClientRect()
  if(!selection||!rect||!host||rect.bottom<host.top||rect.top>host.bottom){textMenu.value=undefined;return}
  const last=Array.from(selection.getClientRects()).at(-1)
  const available=last&&last.right+192<host.right&&last.bottom<host.bottom-12&&last.top>=host.top+12
  const top=available?last.top-9:rect.top-host.top>50?rect.top-47:Math.min(rect.bottom+6,host.bottom-46)
  const left=available?last.right+10:rect.left+Math.min(44,rect.width/4)
  textMenu.value={left:Math.max(host.left+5,Math.min(host.right-182,left)),top:Math.max(host.top+2,top)}
}
function captureSelection(text:string,atPage?:number){
  if(!text.trim())return
  clearSelection()
  selected.value=text.trim().slice(0,4000)
  const selection=window.getSelection()
  if(selection?.rangeCount&&!selection.isCollapsed&&room.value?.contains(selection.anchorNode)&&
      room.value?.contains(selection.focusNode)&&highlights&&typeof Highlight!=='undefined'){
    const range=selection.getRangeAt(0).cloneRange()
    highlights.set('lesson-quote',new Highlight(range))
    const layer=atPage&&room.value.querySelector('.pdf-text-layer')
    if(layer&&layer.contains(range.startContainer)){
      const prefix=document.createRange()
      prefix.selectNodeContents(layer);prefix.setEnd(range.startContainer,range.startOffset)
      const needle=selected.value.replace(/\s/g,'').toLowerCase()
      const occurrence=prefix.toString().replace(/\s/g,'').toLowerCase().split(needle).length-1
      pdfQuote={occurrence,layer:layer.firstChild}
    }
    if(paper.value&&room.value.querySelector('.canvas')?.contains(range.startContainer)){
      textMenu.value={left:0,top:0}
      positionMenu()
    }
  }
  selectionAnchor.value=captureNote()
  if(atPage)selectionAnchor.value.page=atPage
  if(text.trim().length>4000)emit('message','选段较长，已截取前 4000 字。')
}
async function addSelection(){
  if(!selected.value.trim()||savingNote.value||noteBlocked.value)return
  const anchor=selectionAnchor.value||captureNote()
  if(!body.value.trim()&&!editing.value)noteAnchor.value=anchor
  const title=materials.value.find(r=>r.id===anchor.handout_id)?.title
  const cite=[title,notePlace(anchor,lesson.value)].filter(Boolean).join(' · ')
  body.value+=(body.value?'\n\n':'')+'摘自 '+cite+'\n> '+selected.value.replaceAll('\n','\n> ')+'\n\n'
  clearSelection();draftChanged()
  await show('notes')
  noteInput.value?.setSelectionRange(body.value.length,body.value.length)
}
function markPosition(){
  if(noteBlocked.value)return
  if(!body.value.trim()&&!editing.value)noteAnchor.value=captureNote()
  return show('notes')
}
function edit(n:LessonNote){
  if(body.value.trim()&&editing.value?.id!==n.id){error.value='请先保存正在写的笔记。';return}
  if(editing.value?.id!==n.id){noteAnchor.value=n;body.value=n.body}
  noteInput.value?.focus()
}
function moveNote(){
  noteAnchor.value=captureNote()
  if(body.value.trim())draftChanged()
  noteInput.value?.focus()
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
  if(next==='quiz'||next==='lab')clearSelection()
  tab.value=next;catalog.value=false;options.value=false
  if(!revisiting.value&&(initial||record.value.tab!==next)){
    await progress({tab:next,resource_id:source.value?.id||''})
  }
  await nextTick()
  if(next==='notes'&&(!initial||!paper.value))noteInput.value?.focus()
}
async function returnFromTask(attempt?:Attempt){
  await flush()
  if(question.value&&!Object.hasOwn(detail.value!.questions,question.value))question.value=undefined
  setMode('class');tab.value='guide';panel.value=!compact.value||!source.value
  await nextTick()
  if(attempt?.source){
    const r=videos.value.find(x=>key(x)===attempt.source)
    if(r&&r.id!==source.value?.id)await chooseSource(r.id)
    if(r)seek(attempt.seconds||0)
    else error.value='原视频已调整，保留作答时的时间点。'
  }
  if(attempt?.handout){
    const original=materials.value.find(x=>key(x)===attempt.handout)
    if(!original)error.value='作答时的资料已更换，原作答仍保留。'
    else{
      if(original.id!==material.value?.id)await chooseHandout(original.id)
      const at=attempt.bookmarks?.[attempt.handout]
      if(at)await jumpPage(at,true)
    }
  }
  if(!revisiting.value)await progress({tab:'guide'})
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
function excerptSelection(event:MouseEvent){
  const selection=window.getSelection()
  const host=event.currentTarget as HTMLElement
  if(selection&&!selection.isCollapsed&&host.contains(selection.anchorNode)&&host.contains(selection.focusNode)){
    captureSelection(selection.toString())
  }else if(paper.value&&(event.target as HTMLElement).closest('.canvas'))clearSelection()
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
let foldedForReading=false
function measure(){
  const narrow=window.innerWidth<=980
  if(narrow!==compact.value){
    if(narrow){
      // 优先保留正文或视频，正在编辑的笔记和主动放大的讲义仍在前台。
      const following=paper.value?tab.value==='guide'||tab.value==='notes':!!source.value&&tab.value==='guide'
      foldedForReading=mode.value==='class'&&panel.value&&following&&!expandedGuide.value&&
        (!room.value?.querySelector('.hand')?.contains(document.activeElement)||!!textMenu.value&&!body.value)
      if(foldedForReading)panel.value=false
    }else if(foldedForReading){panel.value=true;foldedForReading=false}
    compact.value=narrow
  }
  if(!localStorage.getItem('learndesk.handout-width'))railWidth.value=autoWidth()
  void nextTick(positionMenu)
  remote.value?.resize();webGuide.value?.resize()
}
function resizeByKey(e:KeyboardEvent){
  if(!['ArrowLeft','ArrowRight'].includes(e.key))return
  e.preventDefault()
  railWidth.value=Math.min(Math.round(window.innerWidth*.5),600,Math.max(310,railWidth.value+(e.key==='ArrowLeft'?20:-20)))
  localStorage.setItem('learndesk.handout-width',String(railWidth.value))
}
function resizeRail(e:PointerEvent){
  const splitter=e.currentTarget as HTMLElement
  splitter.setPointerCapture(e.pointerId)
  splitter.onpointermove=ev=>{railWidth.value=Math.min(window.innerWidth*.5,600,Math.max(310,window.innerWidth-ev.clientX))}
  splitter.onlostpointercapture=()=>{splitter.onpointermove=null;localStorage.setItem('learndesk.handout-width',String(railWidth.value))}
}
function keydown(e:KeyboardEvent){
  if(!detail.value||props.covered||e.defaultPrevented||e.isComposing||document.querySelector('dialog[open],[aria-modal="true"]'))return
  if(e.key==='Escape'){
    if(textMenu.value){clearSelection();window.getSelection()?.removeAllRanges();e.preventDefault()}
    else if(options.value)options.value=false
    else if(catalog.value)catalog.value=false
    else if(showGuide.value&&pdf.value?.searchOpen)return
    else if(expandedGuide.value){e.preventDefault();expandedGuide.value=false}
    else if(compact.value&&panel.value&&pdfBesideVideo.value){e.preventDefault();panel.value=false}
    else if(full.value)void action(fullscreen)
    else if(!compact.value&&!panel.value)panel.value=true
    return
  }
  if(hidden.value||(e.target as HTMLElement)?.closest('input,textarea,select,[contenteditable=true]'))return
  if(e.ctrlKey&&e.key.toLowerCase()==='n'){e.preventDefault();void action(markPosition)}
  if(e.ctrlKey&&e.key==='\\'){e.preventDefault();panel.value=!panel.value}
  if(movie.value&&['j','l'].includes(e.key.toLowerCase())&&!e.ctrlKey&&!e.altKey&&!e.metaKey){
    e.preventDefault();skip(e.key.toLowerCase()==='j'?-10:10)
  }
}
function syncFullscreen(){if(!window.__TAURI__)full.value=!!document.fullscreenElement}
async function initialize(){
  noteConfirmed.value=false
  const d=await api<Detail>('/lessons/'+props.course.id+'/'+props.point.lesson_id)
  if(!alive)return
  detail.value=d
  body.value=d.record.note_draft||''
  noteAnchor.value=d.record.note_draft_anchor
  const previous=d.record.revision?d.record.tab:undefined
  const note=record.value.notes.find(n=>n.id===props.point.note)
  const at=props.point.revisit||(note?noteLocation(note):undefined)
  if(props.point.note&&!note)previewText.value='这条笔记已变化，仅显示可核对的原处'
  const exactVideo=videos.value.find(r=>!r.media_error&&r.id===at?.videoId&&!!at.videoKey&&key(r)===at.videoKey)
  const exactGuide=materials.value.find(r=>!r.media_error&&r.id===at?.handoutId&&!!at.handoutKey&&key(r)===at.handoutKey)
  if(at&&(at.videoId&&!exactVideo||at.handoutId&&!exactGuide))previewText.value='部分来源已变化，未定位失效片段'
  else if(at?.videoId&&at.seconds==null)previewText.value='原播放器没有提供时间点'
  const video=exactVideo||videos.value.find(x=>!at?.videoId&&x.id===props.point.resource)||videos.value.find(x=>key(x)===record.value.source)||videos.value.find(x=>x.primary)||videos.value[0]
  if(video)await chooseSource(video.id,true)
  if(exactVideo&&at?.seconds!=null){seconds.value=at.seconds;manual.value=time(at.seconds)}
  const requested=exactGuide||materials.value.find(r=>!at?.handoutId&&r.id===props.point.resource)
  const guide=requested||materials.value.find(r=>key(r)===record.value.handout)||materials.value.find(x=>x.kind==='pdf')||materials.value[0]
  if(guide)await chooseHandout(guide.id,props.point.bookmark,props.point.suggested)
  if(exactGuide&&at?.page){
    page.value=at.page;temporaryPdfPage=at.page
    await nextTick();restoreText()
    if(localPdf.value&&pdf.value)await jumpPage(at.page,true)
  }
  const preferred=props.point.note?'guide':props.point.question?'quiz':props.point.tab||(previous&&previous!=='outline'?previous:lesson.value.lab?'lab':paper.value?'notes':'guide')
  const next=preferred==='quiz'&&!questions.value&&!props.point.question||preferred==='lab'&&!lesson.value.lab?'guide':preferred
  if(next==='quiz'&&question.value&&!Object.hasOwn(d.questions,question.value)){
    // 复习入口指向旧题时保留原游标，不自动进入另一题。
    tab.value='quiz';setMode('quiz')
  }else await show(next,next==='quiz'&&(props.point.context?.expanded??true),true)
  if(compact.value&&paper.value&&!props.point.note&&next!=='lab'&&next!=='quiz'&&(!props.point.tab||props.point.tab==='guide')){
    panel.value=false;foldedForReading=true
  }
  if(compact.value&&videos.value.length&&next==='guide'&&!requested&&!props.point.bookmark)panel.value=false
  const context=props.point.context
  if(context){
    panel.value=context.panel
    noteFilter.value=context.filter
    await nextTick()
    if(context.selection)noteInput.value?.setSelectionRange(...context.selection)
    room.value?.querySelector('.journal')?.scrollTo({top:context.scroll})
  }
  void refreshQuestions()
  interval=setInterval(()=>{if(alive&&detail.value&&mode.value==='class')void action(savePlace)},5500)
}
onMounted(()=>{
  window.addEventListener('resize',measure);window.addEventListener('keydown',keydown)
  document.addEventListener('fullscreenchange',syncFullscreen)
  if(window.__TAURI__)void window.__TAURI__.window.getCurrentWindow().isFullscreen().then(x=>full.value=x).catch(()=>{})
  void initialize().catch(e=>{unavailable.value=!detail.value;report(e)})
})
onBeforeUnmount(()=>{
  alive=false;clearInterval(interval);clearTimeout(reminder);clearSelection()
  window.removeEventListener('resize',measure);window.removeEventListener('keydown',keydown)
  document.removeEventListener('fullscreenchange',syncFullscreen)
  if(busy.value&&window.__TAURI__)void native('lesson_tutor_cancel').catch(()=>{})
})
defineExpose({flush,hideSources,capture,classPosition,paperLayout})
</script>

<template>
  <section ref="room" class="lecture" :class="{cinema:mode==='class'&&!light,studio:mode==='class',paper:paper&&mode==='class',compactRoom:compact}" :style="railStyle">
    <div v-if="noteConflict" class="ui alert-line row wrap" role="alert">
      <span class="grow">{{error||conflictMessage}}</span>
      <button v-if="body&&!needsRestart" @click="action(()=>copyNoteText(body))">复制当前文字</button>
      <button :disabled="reloading" @click="action(reloadNotes)">{{needsRestart?'核对草稿并重新载入':'重新载入本节'}}</button>
    </div>
    <div v-else-if="error" class="ui alert-line row" role="alert">
      <span class="grow">{{error}}</span>
      <button v-if="!detail||retryNote||unconfirmed" :disabled="savingNote" @click="action(retry)">{{unconfirmed?'核对保存结果':detail?'重试保存':'重新打开'}}</button>
      <button v-if="!unconfirmed" class="compact" @click="error=''" aria-label="关闭提示"><X/></button>
    </div>
    <dialog ref="restartDialog" class="ui restart-drafts" aria-label="核对课堂草稿">
      <h2>核对课堂草稿</h2>
      <p>本机记录已变化。重新载入会离开当前课堂，下面的文字不会自动写入新记录。</p>
      <textarea v-if="restartText" readonly rows="8" aria-label="课堂草稿副本" :value="restartText"/>
      <p v-else>当前没有可复制的文字。</p>
      <p v-if="copyFailed" class="error-text" role="alert">复制未成功，课堂仍然打开。请按 Ctrl+C 复制并另存后再继续。</p>
      <div class="row wrap">
        <button :disabled="reloading" @click="restartDialog?.close()">返回课堂</button>
        <button v-if="restartText" class="primary" :disabled="reloading" @click="restartWithDrafts(true)">复制全部并重新载入</button>
        <button :disabled="reloading" @click="restartWithDrafts(false)">{{restartText?'我已另存，重新载入':'重新载入知习'}}</button>
      </div>
    </dialog>
    <div v-if="!detail" class="ui blank"><BookOpen/><p>{{unavailable?'暂时无法打开这节课':'正在读取本节内容…'}}</p><button @click="emit('leave')">回到课程</button></div>
    <template v-else>
      <div v-if="revisiting&&mode!=='class'" class="ui row moment">
        <span class="clip grow">临时查阅 · 续学位置保持不变</span>
        <button class="link" @click="action(adoptPosition)">从这里继续</button>
        <button class="plain" @click="emit('leave')"><CornerUpLeft/>返回原处</button>
      </div>
      <ClassQuiz v-if="mode==='quiz'" ref="quiz" :detail="detail" :question="question" :review="point.review&&question===point.question" :save="save" :position="currentPosition"
        @cursor="v=>question=v" @back="a=>action(()=>returnFromTask(a))" @message="v=>emit('message',v)"/>
      <ClassLab @evidence="capture('evidence')" v-if="mode==='lab'" ref="lab" :detail="detail" :save="save" @back="action(()=>returnFromTask())" @message="v=>emit('message',v)"/>
      <div v-show="mode==='class'" class="classroom" :class="{'quoting-guide':quotingGuide}">
        <header v-if="paper" class="ui bar row paper-header">
          <button v-if="!full" class="compact" :aria-label="narrow?'展开导航':'折叠导航'" :aria-expanded="!narrow" @click="emit('toggleNav')"><PanelLeft/></button>
          <div class="crumb">
            <button class="plain" aria-label="退出课堂" title="返回上页" @click="emit('leave')"><ArrowLeft/><span>课程</span></button>
            <ChevronRight/><button class="clip" :title="course.title+' · 打开目录'" @click="catalog=!catalog;options=false">{{course.title}}</button><ChevronRight/><strong>图文课堂</strong>
          </div>
          <button class="search-launch" aria-label="全局搜索" @click="emit('search')"><Search/><span class="clip">搜索课程、笔记或问题</span><kbd>Ctrl K</kbd></button>
          <button class="primary question-mark" title="在当前位置记问题　Ctrl + Shift + Q" aria-label="记问题" @click="capture()"><Plus/><span>记问题</span></button>
        </header>
        <header v-else-if="quotingGuide" class="ui bar row quote-header">
          <span><ArrowLeft/>返回课程</span>
          <span class="clip grow">{{course.title}}　/　第 {{unit+1}} 单元　/　第 {{number}} 节</span>
          <small class="numeric">讲义第 {{selectionAnchor?.page}} 页 · {{time(selectionAnchor?.seconds??seconds)}}</small>
          <span><NotebookPen/>记问题</span>
        </header>
        <header v-else class="ui bar row media-header">
          <button class="plain room-back" aria-label="退出课堂" title="返回上页" @click="emit('leave')"><ArrowLeft/><span>返回课程</span></button>
          <span class="heading clip" :title="course.title+' / '+lesson.title"><span class="prefix">{{course.title}}　/　</span>第 {{unit+1}} 单元　/　第 {{number}} 节<span class="lesson-name">　{{lesson.title}}</span></span>
          <div class="grow"/>
          <button class="plain" :class="{active:catalog}" :aria-expanded="catalog" @click="catalog=!catalog;options=false"><List/>目录</button>
          <button class="plain room-search" aria-label="全局搜索" title="全局搜索　Ctrl + K" @click="emit('search')"><Search/><span>搜索</span></button>
          <button class="plain question-mark" title="在当前位置记问题　Ctrl + Shift + Q" aria-label="记问题" @click="capture()"><MessageCircleQuestion/><span>记问题</span></button>
          <button ref="panelToggle" class="plain focus-switch" :class="{active:!panel}" :aria-expanded="panel" :aria-label="panel?'收起侧栏':'展开侧栏'" title="切换侧栏（Ctrl + \）" @click="panel=!panel">
            <PanelRight/><span v-if="compact&&!panel&&pdfBesideVideo" class="open-guide">展开讲义</span><span v-else>{{panel?'专注模式':'展开工具'}}</span>
          </button>
          <button class="compact" :aria-label="full?'退出全屏':'全屏'" @click="action(fullscreen)"><Minimize v-if="full"/><Maximize v-else/></button>
        </header>
        <div class="ui row moment" v-if="revisiting||inquiryFocus">
          <template v-if="revisiting"><span class="clip grow">{{previewText||'临时查阅 · 续学位置保持不变'}}</span>
            <button class="link" @click="action(adoptPosition)">从这里继续</button>
            <button class="plain" @click="emit('leave')"><CornerUpLeft/>返回原处</button></template>
          <template v-else-if="inquiryFocus"><button class="link grow" @click="openInquiry(inquiryFocus!.id)"><span class="clip">{{inquiryFocus.title}}</span></button><button @click="capture('evidence')">补充证据</button></template>
        </div>
        <main class="stage" :class="{'reading-first':readingFirst,'wide-guide':expandedGuide}">
          <section v-show="!compact||!panel||quotingGuide" class="canvas">
            <template v-if="source">
              <div v-if="localVideo&&!mediaError" class="movie">
                <video :key="source.id" :data-source="source.id" :src="fileUrl(source)" :aria-label="source.title" ref="movie" controls playsinline preload="metadata"
                  @loadedmetadata="loaded" @timeupdate="clock(($event.target as HTMLVideoElement).currentTime)"
                  @pause="action(savePlace)" @ended="action(savePlace)" @error="mediaError='视频不能播放，请检查文件或切换来源。'"/>
              </div>
              <WebSource v-else-if="source.url" ref="remote" :key="source.id" :visible="showVideo" :resume="seconds" slot-name="primary"
                :resource="source" @time="clock" @error="v=>mediaError=v"/>
              <section v-else class="ui blank">
                <Play/><h3>暂时无法播放</h3><p>{{mediaError}}</p>
                <div class="row wrap">
                  <button v-if="!source.media_error" class="primary" @click="mediaError=''">重试播放</button>
                  <button v-else @click="emit('open',classPosition())">重新检查资料</button>
                  <button v-if="videos.length>1" @click="settings">切换来源</button>
                  <button @click="action(()=>show('guide'))">查看本节资料</button>
                </div>
              </section>
            </template>
            <article v-else-if="!readingFirst" class="ui reading stack" @mouseup="excerptSelection" @scroll="positionMenu">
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
          <div v-if="textMenu&&paper&&selected&&!hidden&&(!compact||!panel)" class="ui row text-menu" role="group" aria-label="选段操作"
            :style="{top:textMenu.top+'px',left:textMenu.left+'px'}" @mousedown.prevent>
            <button class="plain" :disabled="savingNote||noteBlocked" @click="action(addSelection)"><PenLine/>做笔记</button>
            <button class="plain" @click="capture()"><MessageCircleQuestion/>提问</button>
          </div>
          <div v-if="panel&&!compact&&!expandedGuide" class="seam" role="separator" tabindex="0" aria-orientation="vertical" :aria-valuenow="railWidth"
            aria-label="拖动或按左右键调整工具宽度" @keydown="resizeByKey" @pointerdown="resizeRail"/>
          <aside v-show="panel||quotingGuide" class="hand">
            <div v-if="quotingGuide" class="quote-heading"><small>{{material?.title}} · 第 {{selectionAnchor?.page}} 页</small><strong>{{lesson.title}}</strong></div>
            <nav class="ui row handtabs">
              <button v-if="compact" class="plain" @click="panel=false"><ChevronLeft/>{{source?'视频':'正文'}}</button>
              <button v-for="t in tabs" :key="t.id" :aria-current="tab===t.id" :aria-label="t.name" class="plain" @click="action(()=>show(t.id))"><template v-if="paper&&t.id==='notes'"><NotebookPen/>课堂笔记</template><template v-else>{{t.name}}</template></button>
              <div class="grow"/>
              <button v-if="pdfBesideVideo&&!compact" class="reading-size" :aria-expanded="expandedGuide" :title="expandedGuide?'恢复侧栏宽度（Esc）':'放宽讲义，保留视频'"
                @click="expandedGuide=!expandedGuide">
                <PanelRightClose v-if="expandedGuide"/><PanelRightOpen v-else/>{{expandedGuide?'收起阅读':'展开阅读'}}
              </button>
              <button class="compact" aria-label="关闭工具" @click="panel=false"><template v-if="paper">收起<ChevronRight/></template><X v-else/></button>
            </nav>
            <article v-if="readingFirst&&tab==='guide'" class="ui study-text stack reading-outline">
              <small>{{course.units[unit].title}} · 预计 {{lesson.minutes}} 分钟</small>
              <h2>{{lesson.title}}</h2>
              <p v-if="lesson.goal" class="explanation">{{lesson.goal}}</p>
              <p v-if="lesson.prerequisite" class="muted">预备知识　{{lesson.prerequisite}}</p>
              <Diagram v-if="lesson.diagram" :lesson="lesson"/>
              <p v-if="lesson.guide" class="explanation">{{lesson.guide}}</p>
              <blockquote v-if="lesson.example">{{lesson.example}}</blockquote>
              <pre v-if="lesson.code">{{lesson.code}}</pre>
              <template v-if="lesson.action"><h3>动手试试</h3><p class="explanation">{{lesson.action}}</p></template>
              <template v-if="lesson.check"><h3>自查</h3><p class="explanation">{{lesson.check}}</p></template>
              <p v-if="lesson.mistake" class="muted">容易混淆的地方　{{lesson.mistake}}</p>
              <button v-if="questions" @click="action(()=>show('quiz',true))">开始随堂练习</button>
              <button v-if="lesson.lab" @click="action(()=>show('lab'))">进入实验</button>
              <button class="link" @click="action(markPosition)"><PenLine/>记下想法</button>
            </article>
            <Teleport defer to=".lecture .canvas" :disabled="!readingFirst">
            <div v-show="readingFirst||tab==='guide'" :inert="!showGuide||undefined" class="handview">
              <div v-if="materials.length>1" class="ui selector">
                <select aria-label="本节资料" :value="material?.id" @change="action(()=>chooseHandout(($event.target as HTMLSelectElement).value))">
                  <option v-for="r in materials" :key="r.id" :value="r.id">{{r.title}}</option>
                </select>
              </div>
              <div class="ui row between wrap mark" v-if="material?.kind==='pdf'">
                <button class="link" @click="action(()=>jumpPage(material!.page||1,true))"><BookOpen/>建议 {{material.page||1}} 页</button>
                <button v-if="personal" class="plain" @click="action(()=>jumpPage(personal!,true))"><Bookmark/>书签 {{personal}} 页</button>
                <button :disabled="!canBookmark" @click="action(bookmark)" aria-label="保存当前页书签" title="保存当前页书签"><Bookmark :fill="personal===page?'currentColor':'none'"/>{{personal?'更新':'记下当前页'}}</button>
                <label v-if="material.url" class="remote-page">原站页码<input type="number" min="1" :value="page" @change="action(()=>jumpPage(Number(($event.target as HTMLInputElement).value)))"/></label>
              </div>
              <div v-if="guideError" class="ui blank"><FileText/><p>{{guideError}}</p>
                <button v-if="material?.media_error" @click="emit('open',classPosition())">重新检查资料</button>
                <button v-else-if="material" @click="action(()=>chooseHandout(material!.id))">重新加载资料</button>
                <button @click="action(()=>show('notes'))">先记一笔</button>
              </div>
              <PdfReader v-else-if="material&&localPdf" ref="pdf" :fit-inset="4" :key="material.id" :url="fileUrl(material)"
                :title="material.title" :initial-state="{page,zoom:1,scroll:0}" @ready="pdfReady" @state="pdfState" @selection="s=>{if(s)captureSelection(s.quote,s.page)}"/>
              <WebSource v-else-if="material?.url" ref="webGuide" :key="material.id" :resource="material" :page="page" slot-name="companion" :visible="showGuide" :resume="0" @error="v=>guideError=v"/>
              <div v-else-if="material?.ref" class="ui blank"><FileText/><h3>{{material.title}}</h3>
                <button @click="emit('resource',material)">打开{{material.kind==='book'?'教材':'资料'}}</button></div>
              <div v-else ref="textHost" :key="material?.id" class="ui study-text stack" @scroll="scrollText" @mouseup="excerptSelection">
                <template v-if="material">
                  <header v-if="paper" class="text-heading"><small>第 {{String(number).padStart(2,'0')}} 节 · 图文课堂</small><h1>{{lesson.title}}</h1></header>
                  <div v-if="articleHtml" class="handout-article" @click="openMaterialLink" v-html="articleHtml"/>
                  <template v-else><h3 v-if="!paper">{{material.title}}</h3><p class="explanation">{{material.text||article}}</p></template>
                  <div v-if="paper&&(questions||lesson.lab)" class="row wrap paper-practice">
                    <button v-if="questions" class="primary" @click="action(()=>show('quiz',true))">随堂练习<ChevronRight/></button>
                    <button v-if="lesson.lab" @click="action(()=>show('lab'))">进入实验</button>
                  </div>
                </template>
                <template v-else>
                  <h3>学习目标</h3><p class="explanation">{{lesson.goal||lesson.title}}</p>
                  <template v-if="source&&lesson.guide"><h3>本节导读</h3><p class="explanation">{{lesson.guide}}</p></template>
                  <template v-if="lesson.check"><h3>自查</h3><p class="explanation">{{lesson.check}}</p></template>
                  <template v-if="lesson.mistake"><h3>容易混淆的地方</h3><p class="explanation">{{lesson.mistake}}</p></template>
                  <button v-if="questions" @click="action(()=>show('quiz',true))">开始随堂练习</button>
                </template>
              </div>
              <div class="ui selected row wrap" v-if="selected&&(!paper||!textMenu)"><span class="clip grow">{{selected}}</span>
                <button class="link" :disabled="savingNote" @click="action(addSelection)"><Highlighter/>摘到笔记</button>
                <button class="link" @click="capture()">记问题</button>
                <button class="link" @click="capture('evidence')">补到问题</button>
                <button class="plain" @click="tipsOpen=true;action(()=>show('notes'))">引用提问</button>
                <button class="compact" aria-label="取消选段" @click="clearSelection"><X/></button></div>
            </div>
            </Teleport>
            <div v-if="mode==='class'&&tab==='notes'" class="ui study-text stack journal">
              <section v-if="paper&&selected" class="paper-quote">
                <div class="row"><Quote/>当前选段摘录<button aria-label="取消选段" class="compact" @click="clearSelection"><X/></button></div>
                <blockquote>{{selected}}</blockquote>
                <div v-if="!textMenu||compact" class="row wrap quote-actions">
                  <button class="link" :disabled="savingNote||noteBlocked" @click="action(addSelection)">摘到笔记</button>
                  <button class="link" @click="capture('evidence')">补到问题</button>
                </div>
              </section>
              <InquiryReminder :source="inquirySource()"/>
              <div class="row wrap note-links">
                <button class="link" @click="capture('note')">给下次留句话</button>
                <button class="link" @click="capture('evidence')">补到问题</button>
                <button class="link" @click="capture('new',true)">这里没懂</button>
              </div>
              <div class="compose stack">
                <div v-if="!paper||editing||noteAnchor" class="row between wrap">
                  <h3 v-if="!paper||editing">{{editing?'修改笔记':source?'时间点笔记':'课堂笔记'}}</h3>
                  <span class="numeric">{{noteAnchor?notePlace(noteAnchor,lesson):[source?time(seconds):'',material?.kind==='pdf'?'第 '+page+' 页':''].filter(Boolean).join(' · ')}}</span>
                </div>
                <textarea ref="noteInput" class="note-input" aria-label="笔记内容" v-model="body" :disabled="savingNote" :readonly="noteBlocked" maxlength="200000" @input="draftChanged" :placeholder="paper?'记下你对本节的理解和疑问…':'记下自己的理解和疑问…'" @keydown.ctrl.enter.prevent="!noteBlocked&&action(saveNote)"/>
                <div class="row wrap"><small class="grow" role="status">{{noteStatus}}</small>
                  <button v-if="noteAnchor&&!editing" class="link" :disabled="savingNote||noteBlocked" @click="moveNote">用当前位置</button>
                  <button v-if="editing" class="link" :disabled="savingNote||noteBlocked" @click="moveNote">另记一条</button>
                  <button class="primary" :disabled="savingNote||noteBlocked||!body.trim()" @click="action(saveNote)">{{editing?'保存修改':'保存笔记'}}</button>
                </div>
                <div v-if="recoveredText" class="stack">
                  <label>重新载入前的文字（仅在当前课堂保留）<textarea aria-label="重新载入前的文字" readonly :value="recoveredText" rows="3"/></label>
                  <button class="link" @click="action(()=>copyNoteText(recoveredText))">复制保留的文字</button>
                </div>
              </div>
              <details :open="tipsOpen" @toggle="tipsOpen=($event.target as HTMLDetailsElement).open" class="tutor">
              <summary>本节选段与提示{{selected?' · 已选文字':''}}</summary>
              <div class="stack">
              <blockquote v-if="selected">{{selected}}
                <div class="row"><button class="link" :disabled="savingNote" @click="action(addSelection)">引用到笔记</button><button class="link" @click="clearSelection">清除选段</button></div>
              </blockquote>
              <label v-if="!selected">本节选段（向 DeepTutor 提问时使用）<textarea aria-label="引用选段" rows="2" maxlength="4000" placeholder="粘贴需要解释的文字" @change="captureSelection(($event.target as HTMLTextAreaElement).value)"/></label>
              <label>思考提问<textarea aria-label="思考提问" maxlength="1500" rows="2" :disabled="busy" v-model="prompt" placeholder="对照这节课，我还需要核对什么？"/></label>
              <div class="row wrap">
                <button :disabled="busy" @click="action(()=>ask(false))">看本节提示</button><button :disabled="busy" @click="asked=!asked">问 DeepTutor</button>
              </div>
              <section v-if="asked" class="quote stack">
                <small>只向本机 DeepTutor 发送上面的{{selected?'选段和':''}}问题。服务可能调用你配置的外部模型。</small>
                <div class="row wrap"><button :disabled="busy" @click="asked=false">取消</button>
                  <button class="primary" :disabled="busy||!prompt.trim()||!selected.trim()" @click="action(()=>ask(true))">{{busy?'等待回答…':'确认发送'}}</button></div>
              </section>
              <div v-if="suggestion" class="quote stack"><p class="explanation">{{suggestion}}</p><button :disabled="savingNote||noteBlocked" @click="attachReply">摘到笔记草稿</button></div>
              </div>
              </details>
              <div v-if="record.notes.length" class="row between wrap note-list-title">
                <small v-if="paper">本节已保存 ({{record.notes.length}})</small>
                <h3 v-else>本节笔记 <small>{{record.notes.length}}</small></h3>
                <input v-if="record.notes.length>1" v-model="noteFilter" type="search" placeholder="查找笔记" aria-label="查找本节笔记">
              </div>
              <p v-if="noteFilter&&!visibleNotes.length" class="muted">本节没有匹配的笔记。</p>
              <div v-for="n in visibleNotes" :key="n.id" class="sheet-note stack">
                <div class="row">
                  <button class="stamp numeric" @click="emit('open',notePoint(point,n))">{{paper?'第 '+String(number).padStart(2,'0')+' 节 · ':''}}{{notePlace(n,lesson)}}</button>
                  <div class="grow"/><small :title="date(n.updated_at)">{{date(n.updated_at,'date')}}</small>
                  <button class="plain edit-note" aria-label="编辑" :disabled="savingNote||noteBlocked" @click="edit(n)"><PenLine v-if="paper"/><template v-else>编辑</template></button>
                  <button v-if="paper" class="plain" aria-label="作为问题证据" title="作为问题证据" @click="capture('evidence',false,n)"><MessageCircleQuestion/></button>
                </div>
                <p class="explanation">{{n.body}}</p>
                <button v-if="!paper" class="link" @click="capture('evidence',false,n)">作为问题证据</button>
              </div>
            </div>
            <ClassQuiz v-if="mode==='class'&&tab==='quiz'&&questions" ref="quiz" compact :detail="detail" :question="question" :save="save" :position="currentPosition" @cursor="v=>question=v"
              :expand="()=>show('quiz',true)" @back="a=>action(()=>returnFromTask(a))" @message="v=>emit('message',v)"/>
          </aside>
          <div v-if="options||catalog" class="ui scrim" @click.self="options=false;catalog=false">
            <aside class="drawer stack" :class="{left:catalog}">
              <div class="row between"><h2>{{catalog?'课程目录':'播放与来源'}}</h2><button class="compact" aria-label="收起" @click="options=false;catalog=false"><X/></button></div>
              <template v-if="catalog">
                <div class="course-map stack">
                  <small>{{course.units[unit].stage||course.title}} · 第 {{seq+1}} / {{ordered.length}} 节<span v-if="records"> · 已学完 {{completed}} 节</span></small>
                  <h3>{{lesson.title}}</h3>
                  <p v-if="lesson.goal">{{lesson.goal}}</p>
                  <p v-if="lesson.prerequisite" class="muted">预备知识　{{lesson.prerequisite}}</p>
                  <div class="row wrap">
                    <button v-if="materials.length" class="link" @click="action(()=>show('guide'))">本节资料 {{materials.length}}</button>
                    <button v-if="questions" class="link" @click="action(()=>show('quiz',true))">随堂练习 {{questions}}</button>
                    <button v-if="lesson.lab" class="link" @click="action(()=>show('lab'))">进入实验</button>
                  </div>
                </div>
                <details class="revisit-links" v-if="chapterQuestions.length||record.notes.length" open>
                  <summary>只看有疑问和笔记的地方</summary>
                  <div class="row" v-for="row in chapterQuestions" :key="row.id">
                    <button class="link grow" @click="openInquiry(row.id)"><span class="clip">{{row.title}}</span></button>
                    <button v-if="row.source" class="plain" @click="openInquirySource(row.source)">{{row.source.seconds!=null?time(row.source.seconds):row.source.page&&row.source.handoutId?'回到讲义':'回到原处'}}</button>
                  </div>
                  <button class="link" v-for="n in record.notes" :key="n.id" @click="openInquirySource({...inquirySource(n,n.body),kind:'note',noteId:n.id})">{{notePlace(n,lesson)}}　<span class="clip">{{n.body}}</span></button>
                </details>
                <input v-model="catalogFilter" type="search" aria-label="查找课程章节" placeholder="查找阶段、章节或学习目标">
                <p v-if="!chapters.length" class="muted">本课程没有匹配的章节。</p>
                <div v-for="(u,idx) in chapters" :key="u.id" class="chapter">
                  <small v-if="u.stage&&u.stage!==chapters[idx-1]?.stage" class="accent">{{u.stage}}</small>
                  <h4>第 {{u.index+1}} 单元　{{u.title}}</h4>
                  <button v-for="v in u.lessons" :key="v.id" class="plain" :class="{active:v.id===lesson.id}" :aria-current="v.id===lesson.id?'step':undefined"
                    @click="v.id===lesson.id?catalog=false:action(()=>navigate(v))">
                    <span class="grow">{{v.title}}</span>
                    <small>{{lessonRecords.get(v.id)?.done?'已学完':lessonRecords.has(v.id)?'学习中':v.minutes+' 分钟'}}</small>
                  </button>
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
                  <label v-if="localVideo">播放速度<select v-model.number="speed" @change="speedChange"><option v-for="rate in playbackRates" :key="rate" :value="rate">{{rate}}×</option></select></label>
                  <label>手动保存时间点<input aria-label="手动时间点" v-model="manual" placeholder="12:36" @keydown.enter="action(confirmTime)"/></label>
                  <button @click="action(confirmTime)"><Clock3/>保存位置</button>
                  <small>各来源单独记录。原站无法读取的位置，可按播放器显示的时间手动填写。</small>
                  <hr class="rule"/>
                </template>
                <small>Ctrl + N 记下当前位置，Ctrl + \ 切换侧栏。<template v-if="localVideo">J 后退 10 秒，L 前进 10 秒。</template></small>
                <h4>本节资料</h4>
                <button v-for="r in materials" :key="r.id" class="plain item" @click="action(async()=>{await chooseHandout(r.id);await show('guide')})"><FileText/>{{r.title}}</button>
                <p v-if="!materials.length" class="muted">本节没有额外资料。</p>
                <h4>完成条件</h4><p class="explanation">{{lesson.check||'完成学习后手动标记。'}}</p>
                <button :class="{active:record.done}" @click="action(done)"><Check/>{{record.done?'恢复为学习中':'标记本节学完'}}</button>
              </template>
            </aside>
          </div>
        </main>
        <footer class="ui row between bar" :class="{'media-footer':!paper}">
          <div class="row room-turn">
            <button class="plain" :disabled="seq<=0" @click="action(()=>navigate(ordered[seq-1]))"><ChevronLeft/>上一节</button>
            <button v-if="seq<ordered.length-1" class="plain" @click="action(()=>navigate(ordered[seq+1]))">下一节<ChevronRight/></button>
            <button v-else class="plain" @click="emit('leave')">回到课程<ChevronRight/></button>
          </div>
          <div class="row playback">
            <template v-if="localVideo&&!mediaError">
              <button aria-label="后退 10 秒" title="后退 10 秒（J）" class="plain skip" @click="skip(-10)"><RotateCcw/>10</button>
              <button aria-label="前进 10 秒" title="前进 10 秒（L）" class="plain skip" @click="skip(10)">10<RotateCw/></button>
              <select v-model.number="speed" aria-label="视频倍速" @change="speedChange"><option v-for="rate in playbackRates" :key="rate" :value="rate">{{rate}}×</option></select>
            </template>
              <button class="compact" :aria-label="record.starred?'取消收藏':'收藏本节'" :title="record.starred?'取消收藏':'收藏本节'" @click="action(()=>progress({starred:!record.starred}))"><Star :fill="record.starred?'currentColor':'none'"/></button>
            <button class="compact" :class="{active:options}" :aria-label="paper?'课堂设置':'播放与来源'" :title="paper?'课堂设置':'播放与来源'" @click="settings"><Settings2/></button>
            <button class="compact" aria-label="切换课堂明暗" title="切换课堂明暗" @click="light=!light"><Sun v-if="!light"/><Moon v-else/></button>
            <template v-if="paper">
              <button class="plain" :aria-expanded="catalog" @click="catalog=!catalog;options=false"><List/>目录</button>
              <button class="compact" :aria-label="full?'退出全屏':'全屏'" :title="full?'退出全屏':'全屏'" @click="action(fullscreen)"><Minimize v-if="full"/><Maximize v-else/></button>
              <button ref="panelToggle" class="compact" :aria-expanded="panel" :aria-label="panel?'收起侧栏':'展开侧栏'" :title="panel?'收起侧栏':'展开侧栏'" @click="panel=!panel"><PanelRight/></button>
            </template>
          </div>
          <div class="row room-actions">
            <button class="plain end" :class="{active:record.done}" @click="action(done)"><Check/>{{record.done?'已学完':'标记学完'}}</button>
            <button class="at-time numeric" title="Ctrl + N" @click="action(markPosition)"><PenLine/>{{source?'记时间点（'+time(seconds)+'）':'记笔记'}}</button>
            <button v-if="!paper" class="quick-doubt" @click="capture('new',true)"><MessageCircleQuestion/>这里没懂</button>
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
.lecture.cinema{--ui-page:#1c2128;--ui-ink:#e1e4eb;--ui-line:#303946;--ui-accent:#90bcee;--ui-control:#262e39;--ui-surface:#191d22;--ui-hover:#323b45;--ui-muted:#abb3bf;--chosen:#25364d;--ui-on-accent:#111a24;--canvas:#15191f;--nav-bg:#202731;color-scheme:dark}
.ui.bar{flex:none;min-height:49px;padding:5px 17px;gap:8px;background:var(--ui-page);border-bottom:1px solid var(--ui-line)}
.lecture.cinema :is(.media-header,.media-footer){background:var(--canvas)}
.media-header .room-back{padding-right:20px;border-radius:0;border-right:1px solid var(--ui-line);margin-right:10px}
.media-header .heading{font-size:14px;letter-spacing:.02em}
.media-header .lesson-name{color:var(--ui-muted)}
.lecture .media-footer .room-actions,.lecture .room-turn{gap:6px}
.lecture .media-footer .at-time{color:var(--ui-ink);font-weight:500}
.media-footer .quick-doubt{color:var(--ui-accent);background:var(--chosen);border-color:transparent}
.media-footer .quick-doubt:hover{border-color:var(--ui-accent)}
.lecture .media-footer .playback{gap:4px}
.lecture .media-footer .playback select{margin-right:8px}
.lecture .media-footer .playback .compact{border-color:transparent;background:transparent}
.lecture .media-footer .playback .compact:is(.active,:hover){background:var(--chosen)}
@media(max-width:1200px){
  .media-header .lesson-name{display:none}
}
@media(max-width:980px){
  .media-header :is(.room-search,.room-back) span{display:none}
  .media-header .room-back{padding-right:9px;margin-right:2px}
  .lecture .media-footer .row{gap:2px}
  .lecture .media-footer .row button{padding-inline:6px}
  .lecture .media-footer .row .compact{width:29px}
}
@media(max-width:875px){.lecture .media-footer .playback .skip{display:none}}
.ui.bar .heading{font-weight:500;max-width:55vw;min-width:0;flex-shrink:1}
.ui.moment{background:var(--ui-page);padding:4px 20px;flex:none;color:var(--ui-muted);font-size:13px}
.revisit-links summary{padding:10px 0;cursor:pointer}
.revisit-links button{min-width:0;max-width:100%}
.selected .grow{flex-basis:90%}
@media(max-width:1160px){.question-mark span{display:none}}
.lecture .ui.bar button{font-size:13px;padding-block:5px}
.lecture footer.bar{border:0;border-top:1px solid var(--ui-line);min-height:46px;position:relative}
.lecture .playback{gap:3px}
.lecture .playback select{width:auto;font-size:13px;padding:4px 6px;margin-left:6px}
.lecture .playback .skip{gap:5px;color:var(--ui-muted)}
.stage{flex:1;display:flex;min-height:0;min-width:0;position:relative;overflow:hidden}
.canvas{display:flex;flex:1;align-items:center;justify-content:center;min-width:0;min-height:0;background:var(--canvas);overflow:hidden}
.reading-first .canvas{background:var(--ui-page)}
.reading-first .canvas .handview{height:100%}
.reading-first .canvas .selector{align-self:center;width:min(100%,820px)}
.reading-first .canvas .mark{justify-content:center;gap:22px}
.reading-first .canvas .study-text{padding:clamp(22px,4.7vw,72px);font-size:18px;line-height:1.94}
.reading-first .canvas .study-text>*{width:min(100%,40em);margin-inline:auto}
.reading-first .canvas .study-text .explanation,.reading-first .handout-article{font-size:inherit;line-height:inherit}
.reading-first .handout-article :deep(h1){font-size:27px}
.reading-first .handout-article :deep(h2){font-size:22px}
.reading-outline{background:var(--ui-surface);overflow-wrap:anywhere}
.movie{width:100%;height:100%;min-width:0;display:flex;align-items:center;justify-content:center;padding:clamp(9px,1.5vw,27px)}
.movie video{display:block;width:100%;height:auto;max-height:100%;border-radius:7px;background:#101317;box-shadow:0 0 0 1px var(--ui-line)}
.movie video:focus-visible,.seam:focus-visible,.tutor summary:focus-visible{outline:2px solid var(--ui-accent)}
.reading{align-self:stretch;overflow:auto;max-width:800px;width:100%;padding:clamp(25px,5vw,72px) clamp(24px,4.2vw,60px) 60px;gap:22px}
.reading>*{flex-shrink:0}.reading h1{font-size:26px}.reading p.explanation{font-size:16px;line-height:2.05}
blockquote{margin:0;border-left:2px solid var(--ui-accent);padding:7px 16px;white-space:pre-wrap;line-height:1.95;overflow-wrap:anywhere}
.lecture pre,.lecture .quote{padding:15px 17px;border:1px solid var(--ui-line);background:var(--ui-surface);border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
.seam{width:7px;flex:none;margin-inline:-3px;z-index:4;cursor:col-resize;touch-action:none;background:linear-gradient(to right,transparent 3px,var(--ui-line) 3px 4px,transparent 4px)}
.seam:hover,.seam:focus-visible{background:var(--ui-accent)}
.hand{width:clamp(310px,var(--rail),50%);flex:none}
.wide-guide .hand{width:min(67%,860px);border-left:1px solid var(--ui-line)}
.handview{container:reading / inline-size}
.handtabs{flex:none;border-bottom:1px solid var(--ui-line);padding:0 15px;gap:12px;overflow-x:auto}
.handtabs:has(.reading-size){gap:6px;padding-inline:10px}
.handtabs .reading-size{gap:5px;padding:4px 7px;font-size:13px;color:var(--ui-accent);background:var(--chosen);border-color:transparent}
.handtabs button.plain{border-radius:0;min-height:45px;padding-inline:3px;border-bottom:2px solid transparent;color:var(--ui-muted)}
.handtabs button.plain[aria-current=true]{border-bottom-color:var(--ui-accent);color:var(--ui-accent);font-weight:600}
.study-text{overflow:auto;flex:1;min-height:0;padding:22px;gap:17px}
.study-text>*{flex-shrink:0}.study-text .row button,.ui.mark button{font-size:13px;padding:4px 7px}
.mark,.selector,.selected{padding:12px 13px;gap:5px;flex:none}
.ui.selector select{font-size:13px;padding-block:5px}
.selector+.mark{padding-top:0}.mark .remote-page{display:flex;align-items:center;gap:9px}.mark .remote-page input{width:82px;padding:4px 7px}
.selected{border-top:1px solid var(--ui-line)}
.journal .compose{gap:10px}
.journal .compose .numeric{color:var(--ui-accent);font-size:13px}
.journal .compose .row{gap:5px}
.journal .tutor{border-block:1px solid var(--ui-line);padding-block:13px}
.journal .tutor summary{cursor:pointer;color:var(--ui-muted);font-size:14px}
.journal .tutor[open] summary{color:var(--ui-ink);margin-bottom:15px}
.journal .tutor blockquote{max-height:180px;overflow:auto}
.journal input[type=search]{max-width:50%;padding:5px 8px;font-size:13px}
.journal .sheet-note .row{gap:6px;flex-wrap:wrap}
.journal .sheet-note p{font-size:15px;overflow-wrap:anywhere}
.sheet-note{border-bottom:1px solid var(--ui-line);padding-bottom:17px;gap:8px}
.journal .sheet-note .stamp{border-color:var(--ui-accent);color:var(--ui-accent);font-size:13px;background:none;padding:1px 7px}
.journal .note-input{min-height:142px;font-size:16px;line-height:1.8}
.scrim{position:absolute;inset:0;background:#090c1140;display:flex;z-index:8}
.drawer{margin-left:auto;background:var(--ui-page);width:min(420px,100%);height:100%;padding:21px;overflow:auto;box-shadow:0 8px 28px #11172233;overflow-wrap:anywhere}
.drawer>*{flex-shrink:0}
.drawer.left{margin:0 auto 0 0}
.drawer .course-map{border-block:1px solid var(--ui-line);padding-block:16px;line-height:1.8;gap:8px}
.drawer .chapter button small{white-space:nowrap;flex:none;font-variant-numeric:tabular-nums}
.drawer.left input{position:sticky;top:0;z-index:1}
.chapter h4{padding-block:8px}
.chapter button.plain,.drawer button.item{display:flex;width:100%;text-align:left;justify-content:flex-start;white-space:normal;overflow-wrap:anywhere}
.alert-line{padding:7px 16px;color:#81361e;background:#ffefe6;max-height:125px;overflow:auto;flex:none;overflow-wrap:anywhere}
.alert-line button{background:white;border-color:#fad1ba}
.restart-drafts{width:min(550px,90vw);max-height:85vh;overflow:auto;margin:auto;border:1px solid var(--ui-line);border-radius:12px;padding:22px;background:var(--ui-surface);color:var(--ui-ink)}
.restart-drafts::backdrop{background:rgb(8 15 27 / 45%)}
.restart-drafts p{margin:12px 0;line-height:1.65}
.restart-drafts textarea{width:100%;margin-bottom:12px;max-height:38vh}
.lecture.cinema .alert-line{color:#ffe1c7;background:#503121}
.lecture.cinema .alert-line button{background:var(--ui-control);border-color:var(--ui-line)}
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
.compactRoom .hand{flex:1;width:auto}.compactRoom .prefix{display:none}
.compactRoom .ui.bar{gap:5px;padding-inline:9px}
.compactRoom .focus-switch span:not(.open-guide){display:none}
@media(max-width:710px){.lecture .playback select{display:none}}
@media(max-width:710px){.lecture .ui.bar button.end{display:none}.ui.bar .heading{max-width:30vw}.handtabs{gap:5px}}
.handout-article{font-size:15px;line-height:1.88;overflow-wrap:anywhere;min-width:0}
.handout-article :deep(:is(h1,h2,h3)){line-height:1.5;font-weight:600;margin:1.3em 0 .55em}
.handout-article :deep(h1){font-size:20px}.handout-article :deep(h2){font-size:17px}
.handout-article :deep(h3){font-size:16px}.handout-article > :deep(:first-child){margin-top:0}
.handout-article :deep(p){margin:.65em 0}.handout-article :deep(:is(ul,ol)){padding-left:1.5em}
.handout-article :deep(pre){font:13px/1.7 Consolas,monospace;overflow:auto;border-radius:6px;padding:12px;background:var(--ui-hover)}
.handout-article :deep(blockquote){margin:1em 0;border-left:2px solid var(--ui-accent);padding-left:12px;color:var(--ui-muted)}
.handout-article :deep(a){color:var(--ui-accent)}.handout-article :deep(table){display:block;overflow:auto;border-collapse:collapse}
.handout-article :deep(:is(th,td)){border:1px solid var(--ui-line);padding:5px 9px;min-width:7em}

/* 图文课保留工作台导航，正文在独立纸页滚动。视频仍使用全宽的深色播放区。 */
.lecture.studio.paper:not(.cinema){
  --ui-page:#f8f7f3;--ui-ink:#202a35;--ui-line:#dddfdb;--ui-accent:#233f67;--ui-control:#fff;
  --ui-surface:#efeee9;--ui-hover:#eaece9;--ui-muted:#586574;--chosen:#e6edf5;--canvas:var(--ui-page);
  --paper:#fffdf8;--copper:#945832;--brand-ink:#233f67
}
.lecture.studio.paper.cinema{--paper:#232932;--copper:#e2af83;--brand-ink:#b1cef4;--canvas:var(--ui-page)}
.quoting-guide .hand{width:clamp(500px,42%,660px);max-width:52%;background:var(--ui-control);color:var(--ui-ink)}
:root:not([data-theme=dark]) .quoting-guide .hand{--ui-control:#f6f7f9;--ui-ink:#19263b;--ui-muted:#536277;--ui-line:#dde3eb;--ui-page:var(--ui-control);color-scheme:light}
.quoting-guide .handview :deep(.pdf-paper){box-shadow:none}
.quoting-guide .quote-header span:last-child{background:#233f67;color:#fff}
.quoting-guide .quote-header{height:55px;background:var(--canvas);padding-inline:28px;gap:20px}
.quote-header span{display:flex;align-items:center;gap:9px;font-size:14px}
.quote-header span:first-child{padding-right:21px;border-right:1px solid var(--ui-line)}
.quote-header small,.quote-header span:last-child{background:var(--chosen);border-radius:5px;padding:7px 13px;font-size:13px}
.quote-header small::before{content:"";display:inline-block;margin-right:9px;border-radius:50%;width:6px;height:6px;background:var(--pine)}
.quote-heading{padding:26px 32px 15px;display:grid;gap:8px}
.quote-heading small{color:var(--ui-muted);font-size:13px}
.quote-heading strong{font-size:18px;border-bottom:1px solid var(--ui-line);padding-bottom:14px}
.quoting-guide :is(.handtabs,.selected,.selector,.mark,.seam,footer.bar),.quoting-guide .handview :deep(.pdf-toolbar){display:none}
.quoting-guide .handview :deep(.pdf-scroll){background:transparent}
.quoting-guide .handview :deep(.pdf-reader){padding:0 30px;background:transparent}
.quoting-guide .handview :deep(.pdf-page-wrap){padding-top:0}
.quoting-guide .movie{padding:24px}
@media(max-width:1100px){
  .quoting-guide .movie{padding:12px}
}
@media(max-width:980px){
  .compactRoom .quoting-guide .hand{width:min(100%,482px);max-width:none;flex:none}
  .quoting-guide .quote-heading{padding:18px 24px 10px}
  .quoting-guide .handview :deep(.pdf-reader){padding:0 20px}
  .quoting-guide .quote-header span.grow{display:block;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
}
.lecture .paper-header{height:55px;padding-inline:clamp(16px,2.5vw,32px);gap:12px}
.paper-header .crumb{min-width:0}
.paper-header .crumb .clip{flex-shrink:1;text-overflow:ellipsis;display:block}
.paper-header .crumb button:first-child svg{width:16px;height:16px}
.paper-header .search-launch{color:var(--ui-muted);width:min(29%,246px);justify-content:flex-start}
.paper-header .search-launch kbd{font:11px/1.3 var(--font-ui);background:var(--ui-surface);border-radius:4px;padding:3px 6px;margin-left:auto}
.lecture .paper-header .question-mark{font-size:14px;min-height:34px;background:var(--brand-ink);border-color:var(--brand-ink)}
.lecture .paper-header .question-mark:hover{filter:brightness(1.14)}
.paper .stage .canvas{background:var(--ui-page);padding:clamp(16px,3.4vh,32px) clamp(16px,3.1vw,42px) 18px}
.paper .stage .canvas :is(.study-text,.reading){
  flex:1;align-self:center;width:min(100%,844px);min-width:0;height:100%;max-width:none;
  padding:clamp(26px,3.1vw,46px) clamp(24px,3.7vw,54px) 54px;
  background:var(--paper);border:1px solid var(--ui-line);border-radius:7px;
  font:19px/1.88 var(--folio-serif);letter-spacing:.01em;overflow-wrap:anywhere;gap:26px
}
.paper .stage .canvas .reading{flex:none}
.paper .canvas .text-heading,.paper .canvas .reading h1{padding-bottom:20px;border-bottom:1px solid var(--ui-line);margin-bottom:4px}
.paper .canvas :is(.text-heading h1,.reading h1){font:700 clamp(23px,2.2vw,30px)/1.44 var(--folio-serif);letter-spacing:.01em;color:var(--ui-ink)}
.paper .canvas :is(.text-heading,.reading)>small{display:block;font:500 13px/1.5 var(--font-ui);letter-spacing:.065em;margin-bottom:11px;color:var(--copper)}
.paper .canvas :is(.explanation,.handout-article){font:inherit;letter-spacing:inherit}
.paper .handout-article :deep(p){margin:0 0 1em;text-align:justify}
.paper .handout-article :deep(:is(h2,h3)){font:600 17px/1.65 var(--font-ui);letter-spacing:.02em;margin:1.6em 0 .7em}
.paper .handout-article :deep(table:not(:has(tr>:nth-child(5)))){display:table;width:100%;border-collapse:separate;border-spacing:0;table-layout:fixed;font:14px/1.7 var(--font-ui);border-radius:7px;border:1px solid var(--ui-line);overflow:hidden}
.paper .handout-article :deep(:is(th,td)){padding:11px 13px;border:0;text-align:left;min-width:0;vertical-align:top;overflow-wrap:anywhere}
.paper .handout-article :deep(th){color:var(--ui-muted);background:var(--ui-page);font-weight:500}
.paper .handout-article :deep(td){border-top:1px solid var(--ui-line)}
.paper .handout-article :deep(:is(ul,ol)){padding:0;list-style-position:inside}
.paper .handout-article :deep(li){border:1px solid var(--ui-line);border-radius:6px;padding:9px 13px;margin-block:8px;font:15px/1.85 var(--font-ui)}
.paper .handout-article :deep(li::marker){color:var(--copper);font-variant-numeric:tabular-nums}
.paper .handout-article :deep(li li){margin-left:1rem;border:0;padding:3px 0}
.paper .paper-practice{border-top:1px solid var(--ui-line);padding-top:18px;font:14px/1.5 var(--font-ui)}
.paper .hand{background:var(--ui-page)}
.paper .handtabs{gap:10px}
.paper .handtabs button.plain[aria-current=true]{background:transparent;border-color:transparent}
.paper .handtabs button.plain[aria-current=false]{font-size:13px}
.paper .handtabs .compact{width:auto;padding-inline:5px;gap:2px;font-size:13px;background:transparent;border:0}
.paper .handtabs button.plain[aria-current=true]{color:var(--brand-ink)}
.paper .journal{padding:20px;gap:16px}
.paper .journal .note-links{order:2;gap:4px 12px}
.paper .journal .note-links button{padding:4px 0}
.paper .journal .tutor{order:2}
.paper .journal .note-input{font-size:15px;padding:12px 14px;min-height:104px;background:var(--paper)}
.paper .journal .compose .row:empty{display:none}
.paper .journal .sheet-note,.paper .paper-quote{background:var(--paper);border:1px solid var(--ui-line);border-radius:7px;padding:14px 15px}
.paper .journal .note-list-title{border-top:1px solid var(--ui-line);padding-top:12px}
.paper .journal .note-list-title input{border-color:transparent;background:transparent;font-size:12px}
.paper .journal .note-list-title input:focus{border-color:var(--ui-accent)}
.paper .journal .sheet-note{gap:6px;padding:11px 15px}
.paper .journal .sheet-note p{font-size:14px;line-height:1.8}
.paper .journal .sheet-note .plain{padding:2px;min-height:24px;color:var(--ui-muted)}
.paper .journal .sheet-note .plain svg{width:15px;height:15px}
.paper .journal .sheet-note .stamp{max-width:55%;white-space:normal;text-align:left}
.paper .canvas :deep(::selection){background-color:rgb(94 136 184 / 18%);color:var(--ui-ink)}
.paper .journal .sheet-note .stamp{border:0;padding:0}
.paper .paper-quote>.row:first-child{color:var(--copper);font-size:12px;gap:6px}
.paper .paper-quote .compact{border:0;background:transparent;padding:1px;margin-left:auto;color:var(--ui-muted)}
.paper .paper-quote blockquote{margin-top:8px;font:16px/1.8 var(--folio-serif);font-weight:400;padding:0 0 0 12px;max-height:17vh;overflow:auto}
.paper .paper-quote .quote-actions{justify-content:flex-end;gap:12px;margin-top:5px}
.paper .quote-actions button{padding-inline:0}
.paper .text-menu{position:fixed;z-index:6;background:var(--ui-control);box-shadow:0 3px 12px #11263c1a;border:1px solid var(--ui-line);border-radius:7px;gap:4px;padding:3px}
.paper .text-menu button{font-size:13px;gap:6px;padding:5px 10px}
.paper .text-menu button:first-child svg{color:var(--ui-accent)}
.paper .text-menu button:last-child svg{color:var(--copper)}
.lecture.paper footer.bar .at-time{color:var(--ui-accent);border:0;background:none}
.lecture.paper footer.bar .playback{order:-1}
.lecture.paper footer.bar .room-turn{order:1}
.lecture.paper footer.bar{min-height:42px;gap:6px}
.lecture.paper footer.bar .compact{padding-inline:6px;border:0;background:transparent}
.lecture.paper footer.bar .compact:hover{background:var(--ui-hover)}
.lecture.paper footer.bar .row{gap:4px}
.lecture.paper footer.bar .playback{gap:2px}
.lecture.paper footer.bar .plain{padding-inline:6px}
@media(max-width:1140px){
  .paper .stage .canvas{padding:15px}
  .paper .stage .canvas :is(.study-text,.reading){padding:26px;font-size:17px}
  .paper .journal{padding:15px}
  .paper .handtabs{gap:6px;padding-inline:9px}
  .paper .paper-header .search-launch kbd{display:none}
}
@media(max-width:900px){
  .paper .paper-header .search-launch{width:auto}
  .paper .paper-header .search-launch span,.paper .paper-header .crumb button:first-child span{display:none}
  .lecture.paper footer.bar{overflow-x:auto;padding-inline:8px}
  .lecture.paper footer.bar .playback button,.lecture.paper footer.bar .row>button{gap:3px;padding-inline:4px}
}
@media(max-height:655px){.paper .stage .canvas{padding-block:10px}.paper .stage .canvas :is(.study-text,.reading){padding-block:19px}}
</style>
<style>
::highlight(lesson-quote){background-color:rgb(94 136 184 / 24%);text-decoration:underline #466c95}
</style>
