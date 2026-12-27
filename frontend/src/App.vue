<script setup lang="ts">
import brandIcon from '../../desktop/loading/icon.svg?inline'
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowDown,ArrowLeft,ArrowUp,BookOpen,CalendarDays,ChevronRight,Clock3,FileInput,FolderOpen,GraduationCap,Newspaper,History,NotebookPen,PanelLeft,Plus,Search,Settings2,SquarePen,X} from 'lucide-vue-next'
import {createDesk} from './desk'
import {api,native} from './api'
import {activeCourses,emptyData,entry,lessons,templates,type Course,type DeskData,type Point,type Resource,type Subject,type Template,type View} from './course'
import {flushPreferences,hydratePreferencesFromDatabase} from './preferences_sync'
import {pendingStudyDrafts,type StudyDraft} from './studyDrafts'
import type {MaterialView} from './components/LearningMaterials.vue'
import type {MaterialItem} from './material_types'
import {MessageCircleQuestion,Compass,Keyboard,ChevronLeft,BookMarked} from 'lucide-vue-next'
import StudyPreferences from './components/StudyPreferences.vue'
import InquiryHost from './components/InquiryHost.vue'
import KnowledgeSearch,{type SearchState,type SearchMatch} from './components/KnowledgeSearch.vue'
import {captureInquiry,endInquiryFocus,flushInquiries,inquiryDialogOpen,inquiryFocus,inquiryPosition,inquiryUndo,openInquiry,type CaptureMode,type InquiryMode,type InquirySource} from './inquiry'
import {emptyFilters,type DailyTarget} from './daily'
const ConditionLab=defineAsyncComponent(()=>import('./components/ConditionLab.vue'))
const DailyPreferences=defineAsyncComponent(()=>import('./components/DailyPreferences.vue'))
const InquiryDesk=defineAsyncComponent(()=>import('./components/InquiryDesk.vue'))
const InquirySettings=defineAsyncComponent(()=>import('./components/InquirySettings.vue'))
import LearnOverview from './components/LearnOverview.vue'
import AppTooltip from './components/AppTooltip.vue'
import DataPanel from './components/DataPanel.vue'
import StudyHistory from './components/StudyHistory.vue'
import CourseImport from './components/CourseImport.vue'
const CourseEditor=defineAsyncComponent(()=>import('./components/CourseEditor.vue'))
const LessonRoom=defineAsyncComponent(()=>import('./components/LessonRoom.vue'))
const Practice=defineAsyncComponent(()=>import('./components/Practice.vue'))
const Library=defineAsyncComponent(()=>import('./components/Library.vue'))
const Teacher=defineAsyncComponent(()=>import('./components/Teacher.vue'))
const Exam=defineAsyncComponent(()=>import('./components/Exam.vue'))
const Review=defineAsyncComponent(()=>import('./components/Review.vue'))
const Imports=defineAsyncComponent(()=>import('./components/Imports.vue'))
const Books=defineAsyncComponent(()=>import('./components/BooksWorkspace.vue'))
const Assistant=defineAsyncComponent(()=>import('./components/BookAssistantPanel.vue'))
const Reading=defineAsyncComponent(()=>import('./components/ReadingWorkspace.vue'))
const DailyReader=defineAsyncComponent(()=>import('./components/DailyReader.vue'))
const Materials=defineAsyncComponent(()=>import('./components/LearningMaterials.vue'))
const LocalModels=defineAsyncComponent(()=>import('./components/LocalModels.vue'))
const ModelSettings=defineAsyncComponent(()=>import('./components/IndependentAssistantSettings.vue'))

const tabs=[
  {id:'today',name:'今天',icon:CalendarDays},{id:'courses',name:'课程',icon:BookOpen},
  {id:'daily',name:'每日阅读',icon:Newspaper},{id:'inquiry',name:'我的问题',icon:MessageCircleQuestion},{id:'practice',name:'练习',icon:SquarePen},{id:'library',name:'资料',icon:FolderOpen},{id:'history',name:'学习回顾',icon:History}
] as const
const practices={practice:'自由练习',review:'错题复习',exam:'模拟考试',teacher:'背诵教师',bank:'题库管理',imports:'导入题库',experiment:'改变一个条件'}
type PracticeMode=keyof typeof practices
type Settings='appearance'|'classroom'|'privacy'|'inquiry'|'reading'|'shortcuts'|'data'|'models'|'evaluation'|'subjects'
type Page={flush:()=>Promise<void>;capture?:(mode?:CaptureMode)=>void;position?:()=>DailyTarget}
const quickKeys=[['全局搜索','Ctrl + K'],['在当前位置记问题','Ctrl + Shift + Q'],['返回上一次查阅','Alt + ←']]
const shortcuts=[...quickKeys,['在搜索结果中移动','↑ / ↓'],['打开选中的结果','Enter'],['退出搜索并回到原处','Esc'],
  ['课堂中记录当前位置','Ctrl + N'],['课堂中展开或收起侧栏','Ctrl + \\'],['课堂视频后退或前进 10 秒','J / L']]
const d=reactive(createDesk())
const compactWindow=window.matchMedia('(max-width:1020px)')
const view=ref<View>('today'),desk=ref(emptyData()),ready=ref(false),narrow=ref(compactWindow.matches)
function resizeRail(){narrow.value=compactWindow.matches}
const collecting=ref(false)
const courseId=ref(''),edit=ref<Course>(),subject=ref<Subject>(),point=ref<Point>()
const mode=ref<'class'|'quiz'|'lab'>('class'),origin=ref<View>('today')
const settings=ref<Settings>('appearance'),practice=ref<PracticeMode>('practice')
const active=computed(()=>activeCourses(desk.value))
const current=computed(()=>active.value.find(c=>c.id===(view.value==='today'?desk.value.active?.course_id:courseId.value))||active.value[0])
const currentLesson=computed(()=>lessons(current.value).find(x=>x.id===point.value?.lesson_id))
const lessonRoom=ref<Page&{hideSources:()=>Promise<void>;classPosition:()=>Point;paperLayout:boolean}>(),editor=ref<{dirty:boolean}>()
const libraryEditor=ref<{dirty:boolean}>()
const bankOpen=ref(false),importBatch=ref(''),imports=ref<{prepareExit:()=>void}>()
const library=ref<'materials'|'books'>('materials'),bookId=ref(''),materialId=ref(''),reading=ref(false)
const mediaSource=ref<InquirySource>()
const materialView=ref<MaterialView>()
interface MediaSnapshot{materialId?:string;bookId?:string;request?:MaterialItem|'archive';view?:MaterialView;source?:InquirySource}
const mediaPage=ref<number>(),mediaOffset=ref<number>(),quote=ref(''),media=ref<Page&{mediaPosition?:()=>MediaSnapshot}>(),assistant=ref<Page>()
const materialRequest=ref<MaterialItem|'archive'>()
const config=ref<{busy:boolean;unsaved:boolean}>()
const returnPoint=ref<Point>()
const historyFilter=ref('all'),shelfFilters=reactive(emptyFilters()),focused=ref(false)
const dailyPage=ref<Page>(),dailyTarget=ref<DailyTarget>(),dailyFrom=ref<'today'|'history'|'shelf'|'inquiry'|'search'|'class'>('today')
const title=computed(()=>view.value==='history'&&historyFilter.value==='daily'?'每日阅读':view.value==='daily'?'每日一篇　/　第 '+dailyTarget.value?.issue+' 篇':
  tabs.find(t=>t.id===view.value)?.name||({edit:'课程编排',import:'课程包导入',settings:'设置',class:mode.value==='lab'?'实验':'随堂练习'} as Record<string,string>)[view.value])
const isRecall=computed(()=>view.value==='history'&&historyFilter.value==='recall')
const selected=computed(()=>isRecall.value?'today':view.value==='daily'||view.value==='history'&&historyFilter.value==='daily'?'daily':view.value==='class'?mode.value==='quiz'?'practice':'courses':['edit','import'].includes(view.value)?'courses':view.value)
const coursePage=computed(()=>view.value==='class'&&mode.value==='class')
const immersive=computed(()=>coursePage.value&&!lessonRoom.value?.paperLayout||reading.value||view.value==='daily'&&focused.value)
const theme=ref(localStorage.getItem('learndesk.theme')||'light')
const createTitle=ref(''),template=ref<Template>('custom'),modify=ref<Subject>()
const switchKey=ref(0),showSearch=ref(false)
const demoSource=ref<InquirySource>()
const dataPanel=ref<{busy:boolean}>()
const readingOptions=ref<Page>()
const sessionCover=ref<HTMLDialogElement>()
const resumeError=ref('')
const switched=ref(false)
const interrupted=ref<StudyDraft[]>([])
const discardFor=ref<''|'exit'|'reload'>('')
const showPending=ref(false)
function libraryChanged(){
  if(switched.value)return
  const drafts=pendingStudyDrafts()
  if(editor.value?.dirty)drafts.push({label:'课程编排',text:''})
  if(libraryEditor.value?.dirty)drafts.push({label:'题目编辑',text:''})
  if(config.value?.unsaved)drafts.push({label:'模型设置',text:''})
  interrupted.value=drafts
  switched.value=true
  if(d.dialog)d.closeDialog(false)
}
function leaveOldWindow(action:'exit'|'reload',confirmed=false){
  if(interrupted.value.length&&!confirmed){discardFor.value=action;return}
  if(action==='exit')void native('finish_exit')
  else reloadLibrary()
}
const inExam=computed(()=>view.value==='practice'&&practice.value==='exam')
const localExam=ref('')
let examChangeNumber=0
const restoreNoticeKey='learndesk.restore.notice'
const emptySearch=():SearchState=>({q:'',key:'',filter:'全部',top:0,limit:36})
const searchState=ref(emptySearch())
const historyState=reactive({course:'',query:'',expanded:'',shown:24})
const courseState=reactive({courseId:'',query:'',group:0,opened:'',filter:'全部'})
const inquiryId=ref(''),inquiryMode=ref<InquiryMode>('list')
const locked=computed(()=>!!desk.value.exam)
// 五分钟只改变这一次首页的布局，保留用户自己的导航宽度和时长偏好。
const shortStudy=ref(false)
watch([view,locked],()=>{shortStudy.value=false})
const suspended=computed(()=>switched.value||locked.value&&(view.value!=='today'||inquiryDialogOpen.value)&&(!inExam.value||localExam.value!==desk.value.exam?.id))
const examTitle=computed(()=>d.banks.find(b=>b.id===desk.value.exam?.bank_id)?.title||'模拟考试')
watch(suspended,active=>{
  if(!active)return
  document.querySelectorAll<HTMLMediaElement>('.frame video,.frame audio').forEach(media=>media.pause())
  void d.speech.stop(switched.value)
  if(view.value==='practice'&&practice.value==='teacher'){
    d.teacher.cancelPreparation()
    if(!switched.value)void d.safe(d.teacher.pauseAndFlush)
  }
},{flush:'sync'})
function guardPlayback(event:Event){
  if(suspended.value&&event.target instanceof HTMLMediaElement)event.target.pause()
}
// 计时可能从另一窗口开始。原生模态层盖住已打开的弹窗，无需销毁其中未提交的文字。
watch(sessionCover,cover=>{
  resumeError.value=''
  if(cover&&!cover.open)cover.showModal()
},{flush:'post'})
async function returnToExam(){
  const exam=desk.value.exam
  if(!exam||switched.value||d.busy)return
  if(d.dialog||editor.value?.dirty||libraryEditor.value?.dirty||config.value?.unsaved||
    document.querySelector('dialog[open]:not(.session-cover),[aria-modal="true"]:not(.session-cover)')){
    resumeError.value='此窗口有尚未关闭的编辑或对话框。请在原考试窗口继续，交卷后可回来处理。'
    return
  }
  await d.run(()=>work('exam',exam.bank_id))
  if(suspended.value)resumeError.value='此页还有内容未能保存。请在原考试窗口继续，交卷后可回来核对。'
}
const canSearch=computed(()=>ready.value&&!locked.value&&!switched.value&&!inquiryDialogOpen.value&&!d.dialog)
let beforeSearch:HTMLElement|null=null
const lastFocus=()=>document.activeElement instanceof HTMLElement?document.activeElement:null
function scrollPanel(){
  const inner=document.querySelector<HTMLElement>('.content .panel,.content .overview-main,.content .inquiry-page,.content .legacy')
  if(inner?.classList.contains('overview-main')&&getComputedStyle(inner).overflowY==='visible')return inner.parentElement
  return inner
}
function snapshot(){
  const panel=scrollPanel()
  const here=media.value?.mediaPosition?.()
  return {view:view.value,mode:mode.value,demo:demoSource.value,practice:practice.value,bank:d.bankId,course:courseId.value,
    point:lessonRoom.value?.classPosition()??point.value,origin:origin.value,
    filter:historyFilter.value,from:dailyFrom.value,daily:dailyPage.value?.position?.()??(dailyTarget.value&&{...dailyTarget.value}),focused:focused.value,
    library:library.value,material:here?.materialId??materialId.value,book:here?.bookId??bookId.value,request:here?here.request:materialRequest.value,materialView:here?.view,returnPoint:returnPoint.value,
    source:here?here.source:mediaSource.value,page:here?here.source?.page:mediaPage.value,offset:here?here.source?.offset:mediaOffset.value,quote:here?here.source?.quote||'':quote.value,settings:settings.value,
    inquiryId:inquiryId.value,inquiryMode:inquiryMode.value,
    search:showSearch.value?{...searchState.value}:undefined,top:panel?.scrollTop||0,
    focus:(showSearch.value?beforeSearch:lastFocus())?.getAttribute('aria-label')}
}
const trail=ref<ReturnType<typeof snapshot>[]>([])
let restoring=false
const backLabel=computed(()=>{
  const last=trail.value.at(-1)
  if(!last)return ''
  if(last.search)return '返回搜索结果'
  if(last.view==='settings')return '返回设置'
  if(last.view==='history'&&last.filter==='daily')return '返回每日阅读'
  return '返回'+(last.view==='class'?'课堂':last.view==='daily'?'文章':tabs.find(t=>t.id===last.view)?.name||'上页')
})
async function back(){
  const last=trail.value.at(-1)
  if(!last||locked.value||restoring)return
  restoring=true
  try{
    const previous=switchKey.value
    if(last.view==='practice')await work(last.practice,last.bank,'',last.demo)
    else await transit(last.view,()=>{
      mode.value=last.mode;courseId.value=last.course;point.value=last.point;origin.value=last.origin
      historyFilter.value=last.filter;dailyFrom.value=last.from;dailyTarget.value=last.daily;focused.value=last.focused
      library.value=last.library;materialId.value=last.material;bookId.value=last.book;materialRequest.value=last.request;materialView.value=last.materialView
      returnPoint.value=last.returnPoint;mediaSource.value=last.source;mediaPage.value=last.page;mediaOffset.value=last.offset;quote.value=last.quote
      settings.value=last.settings;inquiryId.value=last.inquiryId
      // 快捷入口给出起始模式。查阅来源返回时按离开前的面板恢复，保留对照两侧的真实引用。
      const saved=inquiryPosition.value
      inquiryMode.value=last.view==='inquiry'&&saved?.id===last.inquiryId
        ?(saved.panel==='recall'?'recall':'detail'):last.inquiryMode
    })
    if(switchKey.value===previous)return
    trail.value.pop()
    await nextTick()
    const panel=scrollPanel()
    if(panel)panel.scrollTop=last.top
    if(last.focus)document.querySelector<HTMLElement>('.frame [aria-label="'+CSS.escape(last.focus)+'"]')?.focus({preventScroll:true})
    if(last.search){searchState.value=last.search;showSearch.value=true}
  }finally{restoring=false}
}
function canReturn(e:Event){
  return !e.defaultPrevented&&!d.busy&&!showSearch.value&&!inquiryDialogOpen.value&&!d.dialog&&trail.value.length&&!locked.value&&!document.querySelector('dialog[open],[aria-modal="true"]')
}
function mouseBack(e:MouseEvent){
  if(e.button===3&&canReturn(e)){e.preventDefault();void d.run(back)}
}
function examChange(exam:DeskData['exam']){
  localExam.value=exam?.id||''
  updateExam(exam)
}
function updateExam(exam:DeskData['exam']){
  examChangeNumber++
  desk.value.exam=exam
  if(exam){
    if(d.dialog)d.closeDialog(false)
    trail.value=[];showSearch.value=false;searchState.value=emptySearch()
  }
}
let checkingExam=false
async function checkExam(){
  if(!ready.value||document.hidden||switched.value||checkingExam||d.examVerifying||dataPanel.value?.busy)return
  checkingExam=true
  const before=examChangeNumber
  try{
    const data=await api<Pick<DeskData,'generation'|'exam'>>('/exams/active')
    if(before!==examChangeNumber||!ready.value||d.examVerifying||dataPanel.value?.busy)return
    if(data.generation!==d.generation){libraryChanged();return}
    if(data.exam?.id!==desk.value.exam?.id)updateExam(data.exam)
  }catch{
    // 本机服务短时不可用时保持最后确认的考试状态，不凭一次失败解锁。
  }finally{checkingExam=false}
}
let pollTimer:ReturnType<typeof setInterval>|undefined,msgTimer:ReturnType<typeof setTimeout>|undefined,unlisten:(()=>void)|undefined
let pollPending=false
watch(theme,v=>{document.documentElement.dataset.theme=v;localStorage.setItem('learndesk.theme',v)},{immediate:true})
watch(()=>d.notice,msg=>{
  clearTimeout(msgTimer)
  if(msg&&/已(保存|添加|完成|更新|标记|恢复为|复制)/.test(msg)&&!msg.includes('失败'))msgTimer=setTimeout(()=>{if(d.notice===msg)d.notice=''},4100)
})
watch(()=>d.page,v=>{if(v==='imports'&&view.value==='practice'&&practice.value!=='imports')void d.run(()=>work('imports'))})
d.readingFlush=async()=>{
  await flushInquiries()
  await readingOptions.value?.flush()
  await dailyPage.value?.flush()
  await assistant.value?.flush()
  await media.value?.flush()
  await lessonRoom.value?.flush()
  await flushPreferences()
  imports.value?.prepareExit()
}
async function refresh(){
  const data=await api<DeskData>('/courses')
  if(data.generation!==d.generation){
    if(ready.value)libraryChanged()
    throw Error('学习库已切换，请重新加载。')
  }
  if(d.examVerifying&&!data.exam)data.exam=desk.value.exam
  desk.value=data
  updateExam(data.exam)
}
async function initialize(){
  ready.value=false
  d.notice=''
  await d.init()
  await hydratePreferencesFromDatabase(d.generation,d.notify)
  await refresh()
  ready.value=true
  try{
    const raw=sessionStorage.getItem(restoreNoticeKey)
    if(raw){
      const notice=JSON.parse(raw)
      if(notice.generation===d.generation)d.notify([d.notice,notice.message].filter(Boolean).join(' '))
      sessionStorage.removeItem(restoreNoticeKey)
    }
  }catch{ /* 浏览器会话存储不可用时仍可加载已恢复的学习库。 */ }
}
function reloadLibrary(){
  ready.value=false
  showSearch.value=false
  window.location.reload()
}
function afterRestore(message:string,generation:string){
  try{sessionStorage.setItem(restoreNoticeKey,JSON.stringify({message,generation}))}catch{}
  reloadLibrary()
}
async function flush(){
  if(config.value?.unsaved||config.value?.busy)throw Error('请先处理尚未保存的模型设置。')
  await d.readingFlush();await d.materialsFlush()
  await d.teacher.pauseAndFlush();await d.speech.stop()
  await d.examFlush();await d.reviewFlush();await d.flush();await d.saveSession()
}
async function mayLeave(){
  if(libraryEditor.value?.dirty&&!await d.ask('题目尚未保存','离开将放弃本次修改，已保存的历史作答不会改变。','放弃编辑'))return false
  if(editor.value?.dirty&&!await d.ask('课程还没有保存','离开后会放弃本次编辑。已保存的课程和学习记录保持不变。','放弃编辑'))return false
  return true
}
async function transit(where:View,setup?:()=>void,returnHere=false){
  if(switched.value||dataPanel.value?.busy)return
  if(locked.value&&where!=='today'&&where!=='practice'){d.notify('考试仍在计时，交卷后可以继续查阅资料。');return}
  const remember=!restoring&&!locked.value&&!['edit','import'].includes(view.value)&&
    (returnHere||showSearch.value||where!==view.value&&(['class','inquiry','daily'].includes(where)||['class','daily','inquiry'].includes(view.value))||where==='library'&&view.value==='library')
  const prior=remember?snapshot():undefined
  const previousNotice=d.notice
  if(!await mayLeave())return
  await flush()
  if(view.value==='class')await lessonRoom.value?.hideSources()
  if(['today','courses','history','settings','edit','class','inquiry'].includes(where))await refresh()
  if(locked.value&&where!=='today'&&where!=='practice'){d.notify('考试仍在计时，请先回到考试。');view.value='today';return}
  if(prior&&!locked.value){trail.value.push(prior);if(trail.value.length>32)trail.value.shift()}
  else if(!restoring&&where!=='inquiry'&&where!==view.value)trail.value=[]
  // 只在成功离开后收起上一页提示。保存或载入时新产生的消息仍须展示。
  if(d.notice===previousNotice)d.notice=''
  inquiryUndo.value=undefined
  materialRequest.value=undefined
  materialView.value=undefined;mediaSource.value=undefined;reading.value=false;materialId.value='';bookId.value='';quote.value='';mediaPage.value=undefined;mediaOffset.value=undefined
  if(where!=='library')returnPoint.value=undefined
  d.page=where==='today'?'home':where
  showSearch.value=false
  setup?.()
  view.value=where;switchKey.value++
}
async function go(where:View){
  if(where==='today')shortStudy.value=false
  if(where==='inquiry')return inquiry()
  if(where==='daily')return history('daily')
  if(where==='practice')return locked.value?work('exam',desk.value.exam?.bank_id):work('practice')
  if(where==='library')return resource('materials')
  if(where==='history')return history()
  if(where==='settings')return setup('appearance')
  await transit(where)
}
async function setup(section:Settings){
  await transit('settings',()=>{
    settings.value=section;resetSubject()
    document.querySelector('.settings-body')?.parentElement?.scrollTo(0,0)
  })
}
async function catalog(c:Course){await transit('courses',()=>courseId.value=c.id)}
async function start(p:Point){
  const c=active.value.find(v=>v.id===p.course_id)
  if(!c||!lessons(c).some(x=>x.id===p.lesson_id))throw Error('这节课已调整或归档，原有记录仍然保留。')
  const from=view.value,returning=!!returnPoint.value
  await transit('class',()=>{
    if(from!=='class'&&from!=='library')origin.value=from
    if(from==='library'&&!returning)origin.value='today'
    courseId.value=p.course_id;point.value=p;mode.value='class'
  },from==='class'&&!!p.revisit)
}
async function leave(){
  if(trail.value.length)return back()
  const where=origin.value
  if(where==='history')return history(historyFilter.value)
  await go(where==='today'?'today':'courses')
}
async function builder(c?:Course,s?:Subject,collect=false){
  await transit('edit',()=>{edit.value=c;subject.value=s;collecting.value=collect})
}
async function afterEdit(id:string){
  await transit('courses',()=>courseId.value=id);d.notify('课程已保存')
}
async function examples(){
  const rows=await api('/courses/examples',{generation:d.generation,names:['evidence','java']})
  await refresh()
  d.notify(rows.some((v:{changed:boolean})=>v.changed)?'已添加示例课程。学习记录从这里开始。':'示例已经存在，保留了本机内容。')
}
async function history(filter='all',configure=false){
  await transit('history',()=>{
    historyFilter.value=filter
    shelfFilters.configure=filter==='daily'&&configure
  },view.value==='settings')
}
async function daily(target:DailyTarget){
  const source=showSearch.value?'search':view.value==='class'?'class':view.value==='inquiry'?'inquiry':view.value==='history'?(historyFilter.value==='daily'?'shelf':'history'):'today'
  await transit('daily',()=>{
    focused.value=false
    dailyFrom.value=source
    dailyTarget.value=target
  })
}
async function work(which:PracticeMode,bank?:string,batch='',demo?:InquirySource){
  if(locked.value&&which!=='exam'){d.notify('交卷后可以继续练习。');return}
  const previous=switchKey.value
  await transit('practice',()=>{
    practice.value=which;importBatch.value=batch;demoSource.value=demo
    if(which==='exam')localExam.value=desk.value.exam?.id||''
    d.page=which==='bank'?'library':which==='imports'?'imports':'practice'
    d.reviewMode=which==='review';d.examMode=which==='exam';d.teacherMode=which==='teacher'
  },view.value==='history'&&which==='review')
  if(switchKey.value!==previous&&view.value==='practice'&&bank&&bank!==d.bankId)await d.switchBank(bank)
}
async function resource(kind:'books'|'materials',id='',options:{
  source?:InquirySource;page?:number|null;offset?:number|null;text?:string;request?:MaterialItem|'archive';lessonResource?:string
}={}){
  const {page,offset,text='',request,lessonResource}=options,p=point.value
  const from:Point|undefined=view.value==='class'&&p?{course_id:p.course_id,lesson_id:p.lesson_id,
    ...(lessonResource?{resource:lessonResource,tab:'guide' as const}:{})}:returnPoint.value
  await transit('library',()=>{
    returnPoint.value=from;mediaSource.value=options.source;library.value=kind;mediaPage.value=page||undefined;mediaOffset.value=offset??undefined;quote.value=text
    if(kind==='books')bookId.value=id
    else{materialId.value=id;materialRequest.value=request}
  })
}
async function linked(r:Resource){
  if(!r.ref)return
  if(r.kind==='book')await resource('books',r.ref,{lessonResource:r.id})
  else await openMaterial(r.ref,r.id)
}
async function openMaterial(id:string,lessonResource?:string){
  const item=await api<MaterialItem>('/materials/'+encodeURIComponent(id))
  if(item.removed)throw Error('资料已移除，可以在资料列表中查看已移除的内容。')
  if(item.kind==='document'){await resource('materials',id,{lessonResource});return}
  if(item.kind==='bank'){await work('practice',id);return}
  await resource('materials','',{request:item,lessonResource})
}
async function archive(){
  await resource('materials','',{request:'archive'})
}
function resetSubject(s?:Subject){
  modify.value=s;createTitle.value=s?.title||'';template.value=s?.template||'custom'
}
async function updateSubject(s?:Subject,archived=false,position?:number){
  const title=position!==undefined||archived!==!!s?.archived?s!.title:createTitle.value
  const chosen=position!==undefined||archived!==!!s?.archived?s!.template:template.value
  await api('/subjects',{generation:d.generation,id:s?.id,title,template:chosen,archived,position})
  await refresh();resetSubject()
}
async function courseStatus(c:Course){
  const {revision,subject_id,archived,...course}=c
  await api('/courses',{generation:d.generation,course,subject_id,expected_revision:revision,archived:!archived})
  await refresh()
}
async function inquiry(id='',mode:InquiryMode='list'){
  if(locked.value)return
  await transit('inquiry',()=>{inquiryId.value=id;inquiryMode.value=mode})
}
async function followSource(s:InquirySource){
  if(locked.value)return
  if(s.kind==='demo')return work('experiment',undefined,'',s)
  if(s.kind==='daily'&&s.issue&&s.date&&s.channel){
    await daily({date:s.date,issue:s.issue,channel:s.channel,tab:'read',preview:true,locate:{
      quote:s.quote,question:s.question,block:s.block,section:s.section,version:s.version,contentVersion:s.contentVersion,clipId:s.clipId}})
  }else if(s.courseId&&s.lessonId){
    await start({course_id:s.courseId,lesson_id:s.lessonId,note:s.noteId,tab:s.kind==='lab'?'lab':s.kind==='quiz'?'quiz':'guide',
      question:s.kind==='quiz'?s.questionId:undefined,resource:s.resourceId,revisit:s})
  }else if(s.kind==='assistant'&&s.questionId)await resource('materials','',{source:s})
  else if(s.bookId)await resource('books',s.bookId,{page:s.page,offset:s.offset,text:s.quote,source:s})
  else if(s.materialId){
    if(s.seconds!=null){
      const item=await api<MaterialItem>('/materials/'+encodeURIComponent(s.materialId))
      if(item.removed)throw Error('原视频已移除，记录的时间点仍然保留。')
      await resource('materials','',{request:item,source:s})
    }else if(s.page||s.offset!=null||s.quote)await resource('materials',s.materialId,{page:s.page,offset:s.offset,text:s.quote,source:s})
    else await openMaterial(s.materialId)
  }else if(s.bankId){
    await work('practice',s.bankId)
    if(view.value!=='practice'||d.bankId!==s.bankId||locked.value)return
    if(s.questionId&&d.session.queue.includes(s.questionId))await d.jump(d.session.queue.indexOf(s.questionId))
    else if(s.questionId)d.notify('当前题库或筛选范围内没有这道题，未跳转到原题。')
  }
  else d.notify('未找到可打开的原件，已保存的内容仍在问题中。')
}
async function openResult(item:SearchMatch){
  if(locked.value)return
  if(item.article)await daily(item.article)
  else if(item.inquiry)await inquiry(item.inquiry,'detail')
  else if(item.bank)await work('practice',item.bank)
  else if(item.course){
    const c=active.value.find(c=>c.id===item.course)
    if(c)await catalog(c)
  }else if(item.source?.kind==='note'&&item.source.materialId&&item.title.toLowerCase().includes(searchState.value.q.trim().toLowerCase())){
    await openMaterial(item.source.materialId)
  }else if(item.group==='课程'&&item.source?.kind==='lesson'&&!item.source.quote&&item.source.courseId&&item.source.lessonId){
    const source=item.source
    const resource=source.resourceId||source.videoId||source.handoutId
    await start({course_id:item.source.courseId,lesson_id:item.source.lessonId,resource,
      tab:resource?'guide':undefined})
  }else if(item.source)await followSource(item.source)
}
function search(){
  if(!canSearch.value||d.busy||showSearch.value||document.querySelector('dialog[open],[aria-modal="true"]'))return
  beforeSearch=lastFocus();searchState.value=emptySearch();showSearch.value=true
}
function closeSearch(){
  showSearch.value=false
  void nextTick(()=>{if(beforeSearch?.isConnected)beforeSearch.focus({preventScroll:true})})
}
function capture(mode:CaptureMode='new'){
  if(!canSearch.value)return
  if(view.value==='class'&&lessonRoom.value?.capture)return lessonRoom.value.capture(mode)
  if(view.value==='daily'&&dailyPage.value?.capture)return dailyPage.value.capture(mode)
  if(view.value==='library'&&media.value?.capture)return media.value.capture(mode)
  if(view.value==='practice'&&practice.value==='practice'&&d.current){
    captureInquiry({kind:'practice',title:d.current.title.slice(0,200),quote:d.current.title.slice(0,20000),questionId:d.current.id,bankId:d.bankId},mode);return
  }
  captureInquiry(undefined,mode)
}
function keys(e:KeyboardEvent){
  if(suspended.value||e.defaultPrevented||e.isComposing||e.keyCode===229||d.dialog||inquiryDialogOpen.value)return
  if(showSearch.value&&e.key==='Escape'&&!document.querySelector('dialog[open]')){
    e.preventDefault();closeSearch();return
  }
  if(shortStudy.value&&e.key==='Escape'&&!showSearch.value&&!document.querySelector('dialog[open]')){
    e.preventDefault();shortStudy.value=false;return
  }
  if(e.altKey&&e.key==='ArrowLeft'&&canReturn(e)){e.preventDefault();void d.run(back);return}
  if(e.ctrlKey&&!e.altKey&&e.key.toLowerCase()==='k'){
    e.preventDefault();search()
  }else if(e.ctrlKey&&e.shiftKey&&e.key.toLowerCase()==='q'&&!showSearch.value&&!d.busy){
    e.preventDefault();capture()
  }
}
let closePending=false,closing=false
// Windows 已交给应用处理关闭请求。切页尚在保存时只保留一次，遇到确认框不替用户选择。
function requestClose(){
  if(closing||d.dialog)return
  if(dataPanel.value?.busy){closePending=true;return}
  if(switched.value){leaveOldWindow('exit');return}
  if(!ready.value){void native('finish_exit');return}
  if(d.busy){closePending=true;return}
  closePending=false
  closing=true
  void d.run(async()=>{
    if(!await mayLeave())return
    if(config.value?.unsaved||config.value?.busy)throw Error('请先保存或取消模型设置。')
    await d.close()
  }).finally(()=>closing=false)
}
watch(()=>[d.busy,d.dialog,dataPanel.value?.busy],()=>{
  if(d.dialog)closePending=false
  else if(closePending&&!d.busy&&!dataPanel.value?.busy)requestClose()
},{flush:'post'})
onMounted(async()=>{
  compactWindow.addEventListener('change',resizeRail)
  window.addEventListener('keydown',keys)
  window.addEventListener('mouseup',mouseBack)
  if(window.__TAURI__){
    unlisten=await window.__TAURI__.event.listen('learndesk-close',requestClose);await native('mark_ready')
  }
  await d.run(initialize)
  document.addEventListener('visibilitychange',checkExam)
  window.addEventListener('focus',checkExam)
  pollTimer=setInterval(()=>{
    void checkExam()
    if(d.busy||!ready.value||pollPending||switched.value||dataPanel.value?.busy)return
    pollPending=true;void d.poll().catch(()=>{}).finally(()=>pollPending=false)
  },2600)
})
onUnmounted(()=>{
  compactWindow.removeEventListener('change',resizeRail)
  window.removeEventListener('keydown',keys);unlisten?.()
  window.removeEventListener('mouseup',mouseBack)
  document.removeEventListener('visibilitychange',checkExam)
  window.removeEventListener('focus',checkExam)
  clearInterval(pollTimer);clearTimeout(msgTimer)
  d.teacher.cancelPreparation();void d.speech.stop(true)
})
</script>

<template>
  <InquiryHost v-if="ready" :generation="d.generation" :blocked="locked||switched"
    @open="(id,m)=>d.run(()=>inquiry(id,m))" @source="s=>d.run(()=>followSource(s))" @message="d.notify"/>
  <dialog v-if="suspended" ref="sessionCover" class="ui session-cover exam-return" :aria-label="switched?'学习库已切换':'考试仍在计时'" @cancel.prevent @keydown.stop>
    <template v-if="switched">
      <h1>学习库已切换</h1>
      <p>已暂停旧库的操作。重新加载会打开当前学习库，本页未保存的输入不会带入新库。</p>
      <div v-if="interrupted.length" class="pending-edits">
        <p>旧窗口有待核对的修改 · {{interrupted.map(x=>x.label).join('、')}}</p>
        <template v-if="interrupted.some(x=>x.text)">
          <button class="link" :aria-expanded="showPending" @click="showPending=!showPending">{{showPending?'收起文字':'查看旧窗口待保留的文字'}}</button>
          <template v-if="showPending">
            <small>可以自行选中并复制。关闭旧窗口后这里的文字将不再保留。</small>
            <textarea readonly aria-label="旧窗口待保留的文字" :value="interrupted.filter(x=>x.text).map(x=>x.label+'\n'+x.text).join('\n\n')" @focus="($event.target as HTMLTextAreaElement).select()"/>
          </template>
        </template>
      </div>
      <div v-if="discardFor" class="row wrap">
        <button @click="discardFor=''">留在旧窗口</button>
        <button class="danger" @click="leaveOldWindow(discardFor==='exit'?'exit':'reload',true)">{{discardFor==='exit'?'放弃未保存的修改并退出':'放弃未保存的修改并重新加载'}}</button>
      </div>
      <button v-else class="primary" @click="leaveOldWindow('reload')">重新加载</button>
    </template>
    <template v-else>
      <Clock3/><h1>考试仍在计时</h1><p>交卷后即可继续查看这里的内容。</p>
      <button class="primary" :disabled="d.busy" @click="returnToExam">返回考试</button>
      <p v-if="resumeError" role="alert">{{resumeError}}</p>
    </template>
  </dialog>
  <div class="frame" :class="{'session-paused':suspended}" @play.capture="guardPlayback" :inert="suspended||!!d.dialog||showSearch||inquiryDialogOpen||undefined">
    <nav v-if="!immersive" class="ui nav-rail" :class="{narrow:narrow||shortStudy}" aria-label="主导航">
      <div class="brand"><span class="book-logo"><img :src="brandIcon" alt=""></span><b>知习 LearnDesk<small>个人桌面学习与研究</small></b></div>
      <button v-for="t in tabs" :key="t.id" class="nav-link" :class="{active:selected===t.id}" :aria-current="selected===t.id?'page':undefined" :aria-label="t.name" :title="narrow||shortStudy?t.name:undefined" :disabled="!ready||d.busy||locked&&t.id!=='today'&&t.id!=='practice'" @click="d.run(()=>go(t.id))">
        <component :is="t.icon"/><span>{{t.name}}</span>
      </button>
      <details v-if="ready&&!locked&&active.length" class="nav-group">
        <summary>我的课程</summary>
        <button v-for="c in active.slice(0,5)" :key="c.id" class="nav-link" :class="{active:c.id===current?.id&&['courses','class'].includes(view)}" :title="c.title" @click="d.run(()=>catalog(c))"><span class="clip">{{c.title}}</span></button>
        <button class="nav-link plus" @click="d.run(()=>builder())"><Plus/><span>新建课程</span></button>
      </details>
      <div class="foot">
        <button class="nav-link" :class="{active:view==='settings'}" :disabled="!ready||locked" aria-label="设置" :title="narrow||shortStudy?'设置':undefined" @click="d.run(()=>setup('appearance'))"><Settings2/><span>设置</span></button>
      </div>
    </nav>
    <section class="content">
      <header v-if="!immersive&&!coursePage&&view!=='daily'" class="ui app-bar">
        <button v-if="shortStudy" class="compact" title="回到完整首页" aria-label="退出五分钟模式" @click="shortStudy=false"><PanelLeft/></button>
        <button v-else class="compact" :aria-label="narrow?'展开导航':'折叠导航'" :aria-expanded="!narrow" @click="narrow=!narrow"><PanelLeft/></button>
        <button v-if="backLabel&&!shortStudy&&view!=='class'&&!locked" class="plain trail-back" @click="d.run(back)" :aria-label="backLabel" :title="backLabel"><ChevronLeft/><span>{{backLabel}}</span></button>
        <div class="crumb">
          <template v-if="view==='class'"><button aria-label="返回上页" @click="d.run(leave)"><ArrowLeft/></button><button class="clip" @click="d.run(()=>catalog(current!))">{{current?.title}}</button><ChevronRight/><span class="clip">{{currentLesson?.title}}</span><ChevronRight/></template>
          <template v-else-if="['edit','import','courses'].includes(view)"><button @click="d.run(()=>go('courses'))">我的课程</button><ChevronRight/></template>
          <template v-if="locked&&inExam"><span>模拟考试</span><ChevronRight/><strong class="clip" :title="examTitle">{{examTitle}}</strong></template>
          <template v-else-if="shortStudy"><strong>今天 · 5 分钟模式</strong></template>
          <template v-else-if="isRecall"><button @click="d.run(()=>go('today'))">今天</button><ChevronRight/><strong>回想</strong></template>
          <template v-else-if="view==='history'&&['profile','journal'].includes(historyFilter)">
            <button @click="d.run(()=>history())">学习回顾</button><ChevronRight/><strong class="clip">{{historyFilter==='journal'?'每周一页':'个人认知档案'}}</strong>
          </template>
          <template v-else-if="view==='practice'"><span>练习</span><ChevronRight/><strong>{{practices[practice]}}</strong></template>
          <strong v-else class="clip">{{view==='courses' && current?current.title:title}}</strong>
        </div>
        <span v-if="locked&&inExam" class="exam-lock-note">交卷后可查阅资料</span>
        <span v-if="inExam" id="exam-timer-slot"></span>
        <select v-if="!locked&&view==='practice'&&d.banks.length&&['review','exam','teacher'].includes(practice)"
            class="mode-bank" aria-label="当前题库" :value="d.bankId" :disabled="d.busy"
            @change="d.run(()=>d.switchBank(($event.target as HTMLSelectElement).value))">
          <option v-for="bank in d.banks" :key="bank.id" :value="bank.id">{{bank.title}}</option>
        </select>
        <button v-if="isRecall" class="link return-history" @click="d.run(()=>history())"><History/>全部记录</button>
        <button v-if="shortStudy" class="plain" title="Esc" @click="shortStudy=false">返回完整首页</button>
        <button v-else-if="ready&&!locked" class="search-launch" aria-label="全局搜索" :disabled="!canSearch||d.busy" @click="search"><Search/><span class="clip">搜索原文、问题与笔记</span><kbd>Ctrl K</kbd></button>
        <button v-if="ready&&!locked" class="quick-ask" :class="{outlined:view==='today'}" title="记问题　Ctrl + Shift + Q" aria-label="记问题" @click="capture()"><Plus/><span>记问题</span></button>
        <button v-if="!locked&&view==='courses'" class="compact" aria-label="导入课程包" title="导入课程包" @click="d.run(()=>go('import'))"><FileInput/></button>
      </header>
      <div v-if="inquiryFocus&&!locked&&view!=='inquiry'&&view!=='daily'&&!coursePage&&!immersive" class="ui row research-strip">
        <button class="link" @click="openInquiry(inquiryFocus!.id)"><Compass/><span class="clip">{{inquiryFocus.title}}</span></button>
        <button class="plain" @click="capture('evidence')">补充证据</button><button class="compact" title="结束本次探索" aria-label="结束本次探索" @click="endInquiryFocus"><X/></button>
      </div>
      <div id="inquiry-receipt"></div>
      <div v-if="d.notice&&ready" class="ui app-notice" role="status">
        <span>{{d.notice}}</span><button class="compact" aria-label="关闭提示" @click="d.notice=''"><X/></button>
      </div>
      <div v-if="!ready" class="ui blank"><GraduationCap/><p>{{d.notice||'正在打开本地课程…'}}</p><button v-if="d.notice&&!d.busy" @click="reloadLibrary">重新加载</button></div>
      <template v-else>
        <div v-if="locked&&view==='today'" class="ui panel exam-return">
          <Clock3/><h1>考试仍在计时</h1><p>继续作答会沿用原来的截止时间。交卷后即可查阅笔记和资料。</p>
          <button class="primary" @click="d.run(()=>work('exam',desk.exam!.bank_id))">返回考试</button>
        </div>
        <InquiryDesk v-else-if="view==='inquiry'" :key="switchKey" :initial-id="inquiryId" :mode="inquiryMode" :data="desk"/>
        <LearnOverview v-model:brief="shortStudy" v-else-if="view==='today'||view==='courses'" :data="desk" :course-id="courseId" :state="courseState" @collect="d.run(()=>builder(undefined,undefined,true))" :catalog="view==='courses'" @library="d.run(()=>resource('materials'))"
          @material="item=>d.run(()=>item.kind==='video'?openMaterial(item.id):resource(item.kind==='book'?'books':'materials',item.id))"
          @create="d.run(()=>builder())" @edit="c=>d.run(()=>builder(c))" @import="d.run(()=>go('import'))" @subjects="d.run(()=>setup('subjects'))"
          @select="c=>d.run(()=>catalog(c))" @examples="d.run(examples)" @open="p=>d.run(()=>start(p))"
          @exam="id=>d.run(()=>work('exam',id))" @history="filter=>d.run(()=>history(filter))" @article="p=>d.run(()=>daily(p))"/>
        <DailyReader @search="search" v-else-if="view==='daily'&&dailyTarget" ref="dailyPage" :key="'daily-'+switchKey" :target="dailyTarget" @focus="v=>focused=v" @back="d.run(()=>trail.length?back():history(historyFilter))" :from="dailyFrom" :generation="d.generation" :navigating="d.busy"
          @position="p=>dailyTarget=p" @home="d.run(()=>go('today'))" @history="d.run(()=>history('daily'))"/>
        <CourseEditor :collect="collecting" v-else-if="view==='edit'" ref="editor" :key="'edit-'+switchKey" :course="edit" :subject="subject" :data="desk" :banks="d.banks"
          @message="d.notify" @library="d.run(()=>resource('materials'))" @saved="id=>d.run(()=>afterEdit(id))" @back="d.run(()=>go('courses'))"/>
        <CourseImport v-else-if="view==='import'" :data="desk" @back="d.run(()=>go('courses'))" @done="id=>d.run(()=>afterEdit(id))"/>
        <LessonRoom v-else-if="view==='class' && current&&point" ref="lessonRoom" :key="'class-'+switchKey" :generation="d.generation" :course="current"
          :records="desk.records" :point="point" :narrow="narrow" @toggle-nav="narrow=!narrow" @search="search" :covered="suspended||showSearch||!!d.dialog||inquiryDialogOpen" @mode="v=>mode=v" @message="d.notify" @open="p=>d.run(()=>start(p))"
          @leave="d.run(leave)" @resource="r=>d.run(()=>linked(r))" @reload="d.safe(refresh)"/>
        <StudyHistory v-else-if="view==='history'" :key="'history-'+switchKey" :data="desk" :banks="d.banks" :bank-id="d.bankId" @review="id=>d.run(()=>work('review',id))" :start="historyFilter" :state="historyState" :filters="shelfFilters" @filter="v=>historyFilter=v" @open="p=>d.run(()=>start(p))" @message="d.notify" @backup="d.run(()=>setup('data'))"
          @article="p=>d.run(()=>daily(p))" @home="d.run(()=>go('today'))"/>
        <section class="tools-page" v-else-if="view==='practice'">
          <nav v-if="!locked" class="mode-strip" aria-label="练习方式">
            <button v-for="(label,id) in practices" :key="id" :disabled="d.busy" :aria-current="practice===id" @click="d.run(()=>work(id))">{{label}}</button>
            <button class="in-class" @click="d.run(()=>history('review'))">随堂复习</button>
          </nav>
          <section class="legacy" :class="{flat:practice!=='imports'}" :key="'practice-'+switchKey">
            <Library ref="libraryEditor" @imports="d.run(()=>work('imports'))" v-if="practice==='bank'" :d="d" :bank-picker-open="bankOpen"/>
            <Imports v-else-if="practice==='imports'" ref="imports" :d="d" :initial-batch-id="importBatch" @archive="d.run(archive)"
              @open-source="(id,k,page,offset)=>d.run(()=>resource(k==='book'?'books':'materials',id,{page,offset}))"/>
            <ConditionLab v-else-if="practice==='experiment'&&!locked" :source="demoSource" @back="d.run(()=>trail.length?back():work('practice'))"/>
            <div v-else-if="!d.bankId" class="ui blank">
              <SquarePen/><h2>建立第一套题库</h2><p>可以在题库管理里手动录入，也可以导入自己的题目。课程自带的小测保存在各自的小节里。</p>
              <div class="row wrap"><button class="primary" @click="d.run(()=>work('bank'))">管理题库</button><button @click="d.run(()=>work('imports'))">从文件导入</button></div>
            </div>
            <Teacher v-else-if="practice==='teacher'" :d="d" :bank-picker-open="bankOpen"/>
            <Exam v-else-if="practice==='exam'" :d="d" @active="examChange"/>
            <Review v-else-if="practice==='review'" :d="d" :bank-picker-open="bankOpen"/>
            <Practice v-else :d="d" :bank-picker-open="bankOpen" @manage="d.run(()=>work('bank'))" @imports="d.run(()=>work('imports'))"/>
          </section>
        </section>
        <section class="tools-page" v-else-if="view==='library'" :key="'library-'+switchKey">
          <nav class="ui switcher subnav" v-show="!reading">
            <button :class="{active:library==='materials'}" @click="d.run(()=>resource('materials'))">学习资料</button>
            <button :class="{active:library==='books'}" @click="d.run(()=>resource('books'))">教材与技术书</button>
            <button @click="d.run(()=>history('notes'))">课堂笔记</button>
            <div class="grow"/>
            <button class="primary build-from-library" @click="d.run(()=>builder(undefined,undefined,true))"><BookMarked/>从已有资料建课</button>
            <button class="link" v-if="returnPoint" @click="d.run(()=>trail.length?back():start(returnPoint!))"><ArrowLeft/>回到课堂</button>
          </nav>
          <section class="legacy" :class="{immersive:reading}">
            <Books v-if="library==='books'" ref="media" :generation="d.generation" :return-label="backLabel" @back="d.run(()=>trail.length?back():resource('books'))" :initial-book-id="bookId" :initial-source-quote="quote" :revisit="mediaSource" :initial-source-page="mediaPage" :initial-source-offset="mediaOffset"
              :assistant-before-close="async()=>{await assistant?.flush()}" @view-change="reading=$event" @open-material="id=>d.run(()=>openMaterial(id))">
              <template #assistant="{book,chapter,page,offset,selection,jump,close,initialIntent}">
                <Assistant v-if="book" ref="assistant" :generation="d.generation" :bank-id="d.bankId" :book="book" :chapter="chapter" :page="page"
                  :position-offset="offset" :selection="selection" :jump="jump" :close="close" :initial-intent="initialIntent"
                  @profile-changed="v=>Object.assign(book,v)" @open-material-source="(id,p,q,o)=>d.run(()=>resource('materials',id,{page:p,offset:o,text:q}))"
                  @open-book="(id,p,o)=>d.run(()=>resource('books',id,{page:p,offset:o}))" @model-settings="d.run(()=>setup('models'))" @import-batch="id=>d.run(()=>work('imports',undefined,id))"/>
              </template>
            </Books>
            <Reading v-else-if="materialId" ref="media" :revisit="mediaSource" :material-id="materialId" :return-label="backLabel" :generation="d.generation" :bank-id="d.bankId"
              :initial-source-page="mediaPage" :initial-source-quote="quote" :initial-source-offset="mediaOffset" @back="d.run(()=>trail.length?back():resource('materials'))"
              @open-material="id=>d.run(()=>openMaterial(id))" @open-material-source="(id,p,q,o)=>d.run(()=>resource('materials',id,{page:p,offset:o,text:q}))"
              @open-book="(id,p,o)=>d.run(()=>resource('books',id,{page:p,offset:o}))" @open-batch="id=>d.run(()=>work('imports',undefined,id))"/>
            <Materials v-else ref="media" :desk="d" :revisit="mediaSource" :initial-view="materialView" :initial-item="materialRequest" @bank="item=>d.run(()=>work(item.action==='questions'?'bank':'practice',item.id))"
              @import="id=>d.run(()=>work('imports',undefined,id))" @read="id=>d.run(()=>resource('materials',id))"/>
          </section>
        </section>
        <section class="tools-page" v-else-if="view==='settings'">
          <div class="ui panel">
            <div class="stack settings-body">
              <h1 class="settings-heading">设置</h1>
              <nav class="switcher settings-switch" aria-label="设置类别">
                <button :class="{active:settings==='appearance'}" @click="d.run(()=>setup('appearance'))">外观</button>
                <button :class="{active:settings==='reading'}" @click="d.run(()=>setup('reading'))">阅读排版</button>
                <button :class="{active:settings==='classroom'}" @click="d.run(()=>setup('classroom'))">课堂与复习</button>
                <button :class="{active:settings==='inquiry'}" @click="d.run(()=>setup('inquiry'))">问题与线索</button>
                <button :class="{active:settings==='shortcuts'}" @click="d.run(()=>setup('shortcuts'))">快捷键</button>
                <button :class="{active:settings==='subjects'}" @click="d.run(()=>setup('subjects'))">科目管理</button>
                <button :class="{active:settings==='data'}" @click="d.run(()=>setup('data'))">数据与备份</button>
                <button :class="{active:settings==='privacy'}" @click="d.run(()=>setup('privacy'))">隐私与资料</button>
                <button :class="{active:settings==='models'}" @click="d.run(()=>setup('models'))">阅读助手</button>
                <button :class="{active:settings==='evaluation'}" @click="d.run(()=>setup('evaluation'))">评阅与语音</button>
              </nav>
              <section v-if="settings==='appearance'" class="setting-paper">
                <section class="option-row">
                  <div><strong>界面主题</strong><small>课堂明暗可在「课堂与复习」单独设置。</small></div>
                  <div class="theme-control">
                    <div class="theme-options" role="group" aria-label="主题预览">
                      <button v-for="id in ['light','dark']" class="theme-tile" :class="id" :aria-label="id==='light'?'浅色纸张':'深色夜读'" :aria-pressed="theme===id" :key="id" @click="theme=id">
                        <i aria-hidden="true"></i><strong>{{id==='light'?'浅色纸张':'深色夜读'}}</strong>
                      </button>
                    </div>
                    <select aria-label="界面主题" v-model="theme"><option value="light">浅色</option><option value="dark">深色</option></select></div>
                </section>
                <DailyPreferences ref="readingOptions" compact :generation="d.generation"/>
                <div class="setting-title"><h2>常用快捷键</h2><button class="link" @click="d.run(()=>setup('shortcuts'))">查看全部</button></div>
                <div class="option-row key-row" v-for="[label,key] in quickKeys" :key="key"><span>{{label}}</span><kbd>{{key}}</kbd></div>
                <section class="option-row"><div>示例课<small>添加自编的 AI 入门和 Java 实践内容。不会覆盖你的课程。</small></div><button @click="d.run(examples)">添加示例课</button></section>
                <section class="option-row"><div>本地数据目录<small>{{d.dataRoot}}</small></div><button @click="d.run(()=>setup('data'))">管理备份</button></section>
                <small class="setting-version">知习 LearnDesk · 版本 0.2.0</small>
              </section>
              <StudyPreferences v-else-if="settings==='classroom'||settings==='privacy'" :key="settings" :section="settings" :generation="d.generation" :root="d.dataRoot"
                @review="filter=>d.run(()=>history(filter))" @source="d.run(()=>history('daily',true))" @data="d.run(()=>setup('data'))"/>
              <InquirySettings v-else-if="settings==='inquiry'"/>
              <DailyPreferences v-else-if="settings==='reading'" ref="readingOptions" :generation="d.generation"/>
              <template v-else-if="settings==='shortcuts'">
                <h2 class="row"><Keyboard/> 常用快捷键</h2>
                <section class="option-row" v-for="[label,key] in shortcuts" :key="key"><span>{{label}}</span><kbd>{{key}}</kbd></section>
                <p>中文输入法选词期间不会触发搜索或记录。计时考试期间暂停查阅和提问。</p>
              </template>
              <template v-else-if="settings==='subjects'">
                <div class="row wrap command">
                  <input aria-label="科目名称" v-model.trim="createTitle" maxlength="250" placeholder="科目名称" @keyup.enter="d.run(()=>updateSubject(modify))"/>
                  <select aria-label="默认模板" v-model="template"><option v-for="(v,k) in templates" :value="k" :key="k">{{v}}</option></select>
                  <button v-if="modify" @click="resetSubject()">取消</button>
                  <button class="primary" :disabled="!createTitle" @click="d.run(()=>updateSubject(modify))">{{modify?'保存修改':'新增科目'}}</button>
                </div>
                <section v-for="(s,index) in desk.subjects" :key="s.id" class="subject">
                  <div class="row wrap">
                    <strong class="grow">{{s.title}}</strong><small>{{s.archived?'已归档':templates[s.template]}}</small>
                    <button class="compact" aria-label="上移科目" :disabled="index===0||!!s.archived" @click="d.run(()=>updateSubject(s,false,index-1))"><ArrowUp/></button>
                    <button class="compact" aria-label="下移科目" :disabled="index>=desk.subjects.filter(x=>!x.archived).length-1" @click="d.run(()=>updateSubject(s,false,index+1))"><ArrowDown/></button>
                    <button v-if="!s.archived" class="plain" @click="resetSubject(s)">编辑</button>
                    <button class="plain" @click="d.run(()=>updateSubject(s,!s.archived))">{{s.archived?'恢复':'归档'}}</button>
                    <button v-if="!s.archived" class="link" @click="d.run(()=>builder(undefined,s))"><Plus/>添加课程</button>
                  </div>
                  <div class="row child" v-for="c in desk.courses.filter(v=>v.subject_id===s.id)" :key="c.id">
                    <BookOpen/><span class="clip grow">{{c.title}}</span>
                    <button v-if="!s.archived&&!c.archived" class="link" @click="d.run(()=>builder(c))">编排</button>
                    <button v-if="!s.archived" class="plain" @click="d.run(()=>courseStatus(c))">{{c.archived?'恢复课程':'归档课程'}}</button>
                  </div>
                </section>
              </template>
              <DataPanel ref="dataPanel" v-else-if="settings==='data'" :generation="d.generation" :root="d.dataRoot" :flush="flush" @restored="afterRestore"/>
              <ModelSettings v-else-if="settings==='models'" ref="config" :generation="d.generation"/>
              <LocalModels v-else :d="d"/>
            </div>
          </div>
        </section>
      </template>
    </section>
  </div>
  <div v-if="d.dialog" class="ui window-layer" role="dialog" aria-modal="true" @keydown.esc="d.closeDialog(false)">
    <form class="sheet" @submit.prevent="d.closeDialog(true)">
      <header class="sheet-top"><h2>{{d.dialog.title}}</h2></header>
      <div class="sheet-body"><p class="explanation">{{d.dialog.text}}</p><input v-if="d.dialog.input" :aria-label="d.dialog.title" v-model="d.dialog.value" required autofocus/></div>
      <footer class="sheet-actions"><button type="button" @click="d.closeDialog(false)">取消</button><button class="primary" :class="{danger:d.dialog.danger}">{{d.dialog.confirm}}</button></footer>
    </form>
  </div>
  <KnowledgeSearch v-if="showSearch&&!locked" :desk="desk" :banks="d.banks" :busy="d.busy" :state="searchState"
    @close="closeSearch" @open="h=>d.run(()=>openResult(h))" @capture="s=>captureInquiry(s)"/>
  <AppTooltip/>
</template>
<style scoped>
.settings-heading{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.ui .settings-body{max-width:1040px;gap:12px}
.ui .settings-body>nav.settings-switch{gap:4px clamp(8px,1.2vw,18px);margin-bottom:5px}
.ui .settings-body>nav.settings-switch button{font-size:14px;white-space:nowrap}
.setting-paper{background:var(--paper,var(--ui-surface));border:1px solid var(--ui-line);border-radius:8px;padding:0 clamp(18px,2.2vw,34px) 6px;min-width:0}
.ui .setting-paper :deep(h2),.ui .setting-paper h2{font-size:16px;margin:0;padding:17px 0 4px;font-weight:600}
.ui .settings-body .setting-paper :deep(.option-row){padding:15px 0}
.ui .settings-body .setting-paper .key-row{padding:9px 0;font-size:14px}
.setting-title{display:flex;justify-content:space-between;align-items:baseline}
.setting-version{display:block;padding:16px 0 10px}
.ui .settings-body .option-row>.theme-control{display:flex;justify-content:flex-end;flex:0 0 auto}
.theme-options{display:flex;gap:12px}
.theme-control select{display:none}
.ui .theme-tile{position:relative;display:grid;grid-template-columns:minmax(0,1fr);justify-content:stretch;justify-items:stretch;width:156px;min-height:103px;padding:9px 9px 7px;gap:9px;border-radius:6px;border:1px solid var(--ui-line);background:var(--ui-surface);text-align:left}
.ui .theme-tile strong{text-align:left;padding-left:4px;font-size:13px;color:var(--ui-ink)}
.ui .theme-tile i{display:block;position:relative;height:62px;border:1px solid #dfdcd5;border-radius:4px;background:#fcfbf7;color:#2b3f57}
.ui .theme-tile.dark i{background:#171b22;color:#e4e8ef;border-color:#474f5b}
.ui .theme-tile i::before,.ui .theme-tile i::after{content:'';position:absolute;top:10px;left:11px;background:currentColor;border-radius:3px;width:55px;height:5px}
.ui .theme-tile i::after{top:34px;width:78%;height:3px;opacity:.22;box-shadow:0 8px currentColor}
.ui .theme-tile[aria-pressed=true]{border-color:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-accent)}
.ui .theme-tile[aria-pressed=true]::after{content:'✓';position:absolute;right:11px;bottom:9px;color:var(--ui-accent);border:1px solid currentColor;width:15px;height:15px;border-radius:50%;text-align:center;font:600 11px/14px var(--font-ui)}
@media(max-width:960px){.ui .theme-tile{width:122px}.ui .settings-body>nav.settings-switch{gap:2px 9px}.ui .settings-body>nav.settings-switch button{font-size:13px}}
@media(max-width:735px){.theme-control select{display:block}.theme-options{display:none}}
#inquiry-receipt{flex:none;min-width:0}
#inquiry-receipt:empty{display:none}
.settings-body kbd{font:13px/1.5 Consolas,monospace;border:1px solid var(--ui-line);padding:3px 9px;border-radius:4px;background:var(--ui-surface)}
.ui.subnav .build-from-library{display:inline-flex;align-items:center;gap:7px;padding-inline:15px}
.subnav{padding:9px 22px;border-bottom:1px solid var(--ui-line);flex:none}
.ui.app-bar .mode-bank{width:auto;max-width:min(250px,24vw);min-width:110px;min-height:30px;padding:5px 9px;border:1px solid transparent;font-size:13px;text-overflow:ellipsis;background:var(--ui-surface);color:var(--ui-ink);cursor:pointer}
.legacy{display:flex;flex-direction:column;flex:1;position:relative;min-height:0;min-width:0;padding:8px 19px 16px;overflow:auto}
.legacy.flat,.legacy.immersive{padding:0}
.mode-strip{height:50px;display:flex;flex:none;align-items:stretch;overflow:auto hidden;scrollbar-width:none;gap:clamp(15px,2vw,31px);padding:0 clamp(20px,2.55vw,46px);background:var(--ui-page);border-bottom:1px solid var(--ui-line)}
.mode-strip button{border:0;border-radius:0;background:transparent;box-shadow:none;white-space:nowrap;flex:none;min-height:0;margin:0;height:auto;padding:0 1px;line-height:1.45;font-size:14px;color:var(--ui-muted);position:relative;font-weight:500;font-family:var(--font-ui)}
.mode-strip button:hover,.mode-strip button[aria-current=true]{color:var(--ui-accent);background:transparent}
.mode-strip button[aria-current=true]{font-weight:600}
.mode-strip button[aria-current=true]::after{content:"";position:absolute;inset:auto 0 0;height:2px;background:currentColor}
.mode-strip button.in-class{margin-left:auto}
@media(max-height:740px){.mode-strip{height:42px}.ui.app-bar{height:46px}}
.legacy>:deep(section),.legacy>:deep(.library-page),.legacy>:deep(.imports-page){height:100%;min-width:0;flex:1}
.subject{padding:10px 0 15px;border-bottom:1px solid var(--ui-line)}
.child{margin:6px 8px 0 20px;font-size:14px}.child svg{color:var(--ui-muted)}
.command{padding-block:13px;border-bottom:1px solid var(--ui-line)}
.command input{flex:1;min-width:145px}.command select{width:185px}
.ui .primary.danger{background:#ab3427;color:white}
.research-strip{min-width:0;padding:6px 24px;background:var(--chosen);gap:10px}
.research-strip button:first-child{flex:1;justify-content:start}
.session-paused{visibility:hidden}
.session-cover{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;border:0;margin:0;background:var(--ui-page);color:var(--ui-ink);padding:32px}
.session-cover::backdrop{background:var(--ui-page)}
.session-cover p{max-width:32em;line-height:1.7}
.session-cover .pending-edits{display:grid;gap:8px;width:min(32em,79vw);justify-items:start;overflow-wrap:anywhere}
.session-cover .pending-edits textarea{width:100%;height:clamp(80px,22vh,240px);resize:vertical}
.session-cover[open]{overflow:auto;align-content:safe center}
.exam-lock-note{color:var(--ui-muted);font-size:13px;white-space:nowrap}
#exam-timer-slot{display:contents}
@media(max-width:980px){.exam-lock-note{display:none}}
.exam-return{display:grid;place-content:center;justify-items:start;gap:16px}
</style>
