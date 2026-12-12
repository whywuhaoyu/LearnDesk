<script setup lang="ts">
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowDown,ArrowLeft,ArrowUp,BookOpen,CalendarDays,ChevronRight,Clock3,FileInput,FolderOpen,GraduationCap,History,NotebookPen,PanelLeft,Plus,Search,Settings2,SquarePen,X} from 'lucide-vue-next'
import {createDesk} from './desk'
import {api,native} from './api'
import {activeCourses,emptyData,entry,lessons,templates,type Course,type DeskData,type Point,type Resource,type Subject,type Template,type View} from './course'
import {hydratePreferencesFromDatabase} from './preferences_sync'
import type {MaterialItem} from './material_types'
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
const Materials=defineAsyncComponent(()=>import('./components/LearningMaterials.vue'))
const LocalModels=defineAsyncComponent(()=>import('./components/LocalModels.vue'))
const ModelSettings=defineAsyncComponent(()=>import('./components/IndependentAssistantSettings.vue'))

const tabs=[
  {id:'today',name:'今天',icon:CalendarDays},{id:'courses',name:'课程',icon:BookOpen},
  {id:'practice',name:'练习',icon:SquarePen},{id:'library',name:'资料',icon:FolderOpen},{id:'history',name:'记录',icon:History}
] as const
const practices={practice:'自由练习',review:'错题复习',exam:'模拟考试',teacher:'背诵教师',bank:'题库管理',imports:'导入题库'}
type PracticeMode=keyof typeof practices
type Settings='appearance'|'data'|'models'|'evaluation'|'subjects'
type Page={flush:()=>Promise<void>}
type Hit={title:string;group:string;go:()=>Promise<void>}
const d=reactive(createDesk())
const view=ref<View>('today'),desk=ref(emptyData()),ready=ref(false),narrow=ref(false)
const courseId=ref(''),edit=ref<Course>(),subject=ref<Subject>(),point=ref<Point>()
const mode=ref<'class'|'quiz'|'lab'>('class'),origin=ref<View>('today')
const settings=ref<Settings>('appearance'),practice=ref<PracticeMode>('practice')
const active=computed(()=>activeCourses(desk.value))
const current=computed(()=>active.value.find(c=>c.id===(view.value==='today'?desk.value.active?.course_id:courseId.value))||active.value[0])
const currentLesson=computed(()=>lessons(current.value).find(x=>x.id===point.value?.lesson_id))
const lessonRoom=ref<Page&{hideSources:()=>Promise<void>}>(),editor=ref<{dirty:boolean}>()
const libraryEditor=ref<{dirty:boolean}>()
const bankOpen=ref(false),importBatch=ref(''),imports=ref<{prepareExit:()=>void}>()
const library=ref<'materials'|'books'>('materials'),bookId=ref(''),materialId=ref(''),reading=ref(false)
const mediaPage=ref<number>(),mediaOffset=ref<number>(),quote=ref(''),media=ref<Page>(),assistant=ref<Page>()
const materialList=ref<{openArchive:()=>void;openItem:(id:string)=>Promise<void>}>()
const config=ref<{busy:boolean;unsaved:boolean}>()
const returnPoint=ref<Point>()
const historyFilter=ref('all')
const title=computed(()=>tabs.find(t=>t.id===view.value)?.name||({edit:'课程编排',import:'课程包导入',settings:'设置',class:mode.value==='lab'?'实验':'随堂练习'} as Record<string,string>)[view.value])
const selected=computed(()=>view.value==='class'?mode.value==='quiz'?'practice':'courses':['edit','import'].includes(view.value)?'courses':view.value)
const immersive=computed(()=>view.value==='class'&&mode.value==='class'||reading.value)
const theme=ref(localStorage.getItem('learndesk.theme')||'light')
const createTitle=ref(''),template=ref<Template>('custom'),modify=ref<Subject>()
const showSearch=ref(false),query=ref(''),searchBox=ref<HTMLInputElement>(),more=ref<Hit[]>([])
const switchKey=ref(0)
let pollTimer:ReturnType<typeof setInterval>|undefined,msgTimer:ReturnType<typeof setTimeout>|undefined,unlisten:(()=>void)|undefined
let pollPending=false,searchTimer:ReturnType<typeof setTimeout>|undefined,request=0
watch(theme,v=>{document.documentElement.dataset.theme=v;localStorage.setItem('learndesk.theme',v)},{immediate:true})
watch(()=>d.notice,msg=>{
  clearTimeout(msgTimer)
  if(msg&&/已(保存|添加|完成|更新|标记|恢复为|复制)/.test(msg)&&!msg.includes('失败'))msgTimer=setTimeout(()=>{if(d.notice===msg)d.notice=''},4100)
})
watch(()=>d.page,v=>{if(v==='imports'&&view.value==='practice'&&practice.value!=='imports')void d.run(()=>work('imports'))})
d.readingFlush=async()=>{
  await assistant.value?.flush()
  await media.value?.flush()
  await lessonRoom.value?.flush()
  imports.value?.prepareExit()
}
async function refresh(){
  const data=await api<DeskData>('/courses')
  if(data.generation!==d.generation)throw Error('本地数据库刚刚切换，请重新打开知习。')
  desk.value=data
}
async function initialize(){
  await hydratePreferencesFromDatabase()
  await d.init();await refresh()
  ready.value=true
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
async function transit(where:View,setup?:()=>void){
  if(!await mayLeave())return
  await flush()
  if(view.value==='class')await lessonRoom.value?.hideSources()
  if(['today','courses','history','settings','edit','class'].includes(where))await refresh()
  reading.value=false;materialId.value='';bookId.value='';quote.value='';mediaPage.value=undefined;mediaOffset.value=undefined
  if(where!=='library')returnPoint.value=undefined
  d.page=where==='today'?'home':where
  showSearch.value=false
  setup?.()
  view.value=where;switchKey.value++
}
async function go(where:View){
  if(where==='practice')return work('practice')
  if(where==='library')return resource('materials')
  if(where==='history')return history()
  if(where==='settings')return setup('appearance')
  await transit(where)
}
async function setup(section:Settings){
  await transit('settings',()=>{settings.value=section;resetSubject()})
}
async function catalog(c:Course){await transit('courses',()=>courseId.value=c.id)}
async function start(p:Point){
  const c=active.value.find(v=>v.id===p.course_id)
  if(!c||!lessons(c).some(x=>x.id===p.lesson_id))throw Error('这节课已调整或归档，原有记录仍然保留。')
  const from=view.value
  await transit('class',()=>{
    if(from!=='class'&&from!=='library')origin.value=from
    if(from==='library'&&!returnPoint.value)origin.value='today'
    courseId.value=p.course_id;point.value=p;mode.value='class'
  })
}
async function leave(){
  const where=origin.value
  await go(['courses','history','today'].includes(where)?where:'courses')
}
async function builder(c?:Course,s?:Subject){
  await transit('edit',()=>{edit.value=c;subject.value=s})
}
async function afterEdit(id:string){
  await transit('courses',()=>courseId.value=id);d.notify('课程已保存')
}
async function examples(){
  const rows=await api('/courses/examples',{generation:d.generation,names:['evidence','java']})
  await refresh()
  d.notify(rows.some((v:{changed:boolean})=>v.changed)?'已添加示例课程。学习记录从这里开始。':'示例已经存在，保留了本机内容。')
}
async function history(filter='all'){await transit('history',()=>historyFilter.value=filter)}
async function work(which:PracticeMode,bank?:string,batch=''){
  await transit('practice',()=>{
    practice.value=which;importBatch.value=batch
    d.page=which==='bank'?'library':which==='imports'?'imports':'practice'
    d.reviewMode=which==='review';d.examMode=which==='exam';d.teacherMode=which==='teacher'
  })
  if(view.value==='practice'&&bank&&bank!==d.bankId)await d.switchBank(bank)
}
async function resource(kind:'books'|'materials',id='',page?:number|null,offset?:number|null,text=''){
  const from=view.value==='class'?point.value:returnPoint.value
  await transit('library',()=>{
    returnPoint.value=from;library.value=kind;mediaPage.value=page||undefined;mediaOffset.value=offset??undefined;quote.value=text
    if(kind==='books')bookId.value=id
    else materialId.value=id
  })
}
async function linked(r:Resource){
  if(!r.ref)return
  if(r.kind==='book')await resource('books',r.ref)
  else await openMaterial(r.ref)
}
async function openMaterial(id:string){
  const item=await api<MaterialItem>('/materials/'+encodeURIComponent(id))
  if(item.kind==='document'){await resource('materials',id);return}
  if(item.kind==='bank'){await work('practice',id);return}
  await resource('materials');await nextTick();await materialList.value?.openItem(id)
}
async function archive(){
  await resource('materials');await nextTick();materialList.value?.openArchive()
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
async function search(){
  showSearch.value=true;query.value=''
  await nextTick();searchBox.value?.focus()
}
const hits=computed<Hit[]>(()=>{
  const value=query.value.toLowerCase().trim()
  const matches=(s:string)=>s.toLowerCase().includes(value)
  const list:Hit[]=[]
  for(const c of active.value){
    if(matches(c.title))list.push({title:c.title,group:'课程',go:()=>catalog(c)})
    if(value)for(const l of lessons(c)){
      if(matches(l.title))list.push({title:l.title,group:c.title,go:()=>start(entry(c,l))})
      for(const r of l.resources)if(matches(r.title))list.push({title:r.title,group:'课堂资料',go:()=>start(entry(c,l,'guide'))})
    }
  }
  if(value){
    for(const r of desk.value.records)for(const n of r.notes)if(matches(n.body))list.push({title:n.body,group:'笔记',go:()=>start({course_id:r.course_id,lesson_id:r.lesson_id,note:n.id})})
    for(const b of d.banks)if(matches(b.title))list.push({title:b.title,group:'题库',go:()=>work('practice',b.id)})
  }
  return [...list.slice(0,60),...more.value]
})
watch(query,q=>{
  clearTimeout(searchTimer);more.value=[]
  const token=++request
  if(!q.trim())return
  searchTimer=setTimeout(async()=>{
    try{
      const [m,b]=await Promise.all([api('/materials?q='+encodeURIComponent(q)),api('/books')])
      if(token!==request)return
      more.value=[...m.items.filter((x:MaterialItem)=>x.kind!=='bank').map((x:MaterialItem)=>({title:x.title,group:'学习资料',go:()=>openMaterial(x.id)})),
        ...b.items.filter((x:any)=>x.title.toLowerCase().includes(q.toLowerCase())).slice(0,20).map((x:any)=>({title:x.title,group:'教材',go:()=>resource('books',x.id)}))]
    }catch(e){if(token===request)d.notify(String(e))}
  },180)
})
function keys(e:KeyboardEvent){
  if(e.key==='Escape'&&showSearch.value)showSearch.value=false
  if(e.key.toLowerCase()==='k'&&e.ctrlKey&&!d.dialog&&!d.busy){e.preventDefault();void search()}
}
function requestClose(){
  void d.run(async()=>{
    if(!await mayLeave())return
    if(config.value?.unsaved||config.value?.busy)throw Error('请先保存或取消模型设置。')
    await d.close()
  })
}
onMounted(async()=>{
  window.addEventListener('keydown',keys)
  if(window.__TAURI__){
    unlisten=await window.__TAURI__.event.listen('learndesk-close',requestClose);await native('mark_ready')
  }
  await d.run(initialize)
  pollTimer=setInterval(()=>{
    if(d.busy||!ready.value||pollPending)return
    pollPending=true;void d.poll().catch(()=>{}).finally(()=>pollPending=false)
  },2600)
})
onUnmounted(()=>{
  window.removeEventListener('keydown',keys);unlisten?.()
  clearInterval(pollTimer);clearTimeout(searchTimer);clearTimeout(msgTimer)
  d.teacher.cancelPreparation();void d.speech.stop(true)
})
</script>

<template>
  <div class="frame" :inert="!!d.dialog||showSearch||undefined">
    <nav v-if="!immersive" class="ui nav-rail" :class="{narrow}" aria-label="主导航">
      <div class="brand"><BookOpen/><b>知习</b></div>
      <button v-for="t in tabs" :key="t.id" class="nav-link" :class="{active:selected===t.id}" :aria-label="t.name" :disabled="!ready||d.busy" @click="d.run(()=>go(t.id))">
        <component :is="t.icon"/><span>{{t.name}}</span>
      </button>
      <div v-if="ready" class="nav-group">
        <small>我的课程</small>
        <button v-for="c in active" :key="c.id" class="nav-link" :class="{active:c.id===current?.id&&['courses','today','class'].includes(view)}" :title="c.title" @click="d.run(()=>catalog(c))"><span class="clip">{{c.title}}</span></button>
        <button class="nav-link plus" @click="d.run(()=>builder())"><Plus/><span>新建科目</span></button>
      </div>
      <div class="foot">
        <button class="nav-link" :class="{active:view==='settings'}" :disabled="!ready" aria-label="设置" @click="d.run(()=>setup('appearance'))"><Settings2/><span>设置</span></button>
      </div>
    </nav>
    <section class="content">
      <header v-if="!immersive" class="ui app-bar">
        <button class="compact" aria-label="折叠导航" @click="narrow=!narrow"><PanelLeft/></button>
        <div class="crumb">
          <template v-if="view==='class'"><button aria-label="返回上页" @click="d.run(leave)"><ArrowLeft/></button><button class="clip" @click="d.run(()=>catalog(current!))">{{current?.title}}</button><ChevronRight/><span class="clip">{{currentLesson?.title}}</span><ChevronRight/></template>
          <template v-else-if="['edit','import','courses'].includes(view)"><button @click="d.run(()=>go('courses'))">我的课程</button><ChevronRight/></template>
          <template v-if="view==='practice'"><span>练习</span><ChevronRight/><strong>{{practices[practice]}}</strong></template>
          <strong v-else class="clip">{{view==='courses' && current?current.title:title}}</strong>
        </div>
        <select v-if="view==='practice'&&d.banks.length&&['review','exam','teacher'].includes(practice)"
            class="mode-bank" aria-label="当前题库" :value="d.bankId" :disabled="d.busy"
            @change="d.run(()=>d.switchBank(($event.target as HTMLSelectElement).value))">
          <option v-for="bank in d.banks" :key="bank.id" :value="bank.id">{{bank.title}}</option>
        </select>
        <button v-if="ready" class="search-launch" aria-label="全局搜索" @click="search"><Search/><span class="clip">搜索课程、笔记或资料</span><kbd>Ctrl K</kbd></button>
        <button v-if="view==='courses'||view==='today'" class="compact" aria-label="导入课程包" title="导入课程包" @click="d.run(()=>go('import'))"><FileInput/></button>
      </header>
      <div v-if="!ready" class="ui blank"><GraduationCap/><p>{{d.notice||'正在打开本地课程…'}}</p><button v-if="d.notice" @click="d.run(initialize)">重新加载</button></div>
      <template v-else>
        <LearnOverview v-if="view==='today'||view==='courses'" :data="desk" :course-id="courseId" :catalog="view==='courses'"
          @create="d.run(()=>builder())" @edit="c=>d.run(()=>builder(c))" @import="d.run(()=>go('import'))" @subjects="d.run(()=>setup('subjects'))"
          @select="c=>d.run(()=>catalog(c))" @examples="d.run(examples)" @open="p=>d.run(()=>start(p))"
          @exam="id=>d.run(()=>work('exam',id))" @history="d.run(()=>history())"/>
        <CourseEditor v-else-if="view==='edit'" ref="editor" :key="'edit-'+switchKey" :course="edit" :subject="subject" :data="desk" :banks="d.banks"
          @message="d.notify" @saved="id=>d.run(()=>afterEdit(id))" @back="d.run(()=>go('courses'))"/>
        <CourseImport v-else-if="view==='import'" :data="desk" @back="d.run(()=>go('courses'))" @done="id=>d.run(()=>afterEdit(id))"/>
        <LessonRoom v-else-if="view==='class' && current&&point" ref="lessonRoom" :key="'class-'+switchKey" :generation="d.generation" :course="current"
          :point="point" :covered="showSearch||!!d.dialog" @mode="v=>mode=v" @message="d.notify" @open="p=>d.run(()=>start(p))"
          @leave="d.run(leave)" @resource="r=>d.run(()=>linked(r))" @reload="d.safe(refresh)"/>
        <StudyHistory v-else-if="view==='history'" :key="'history-'+switchKey" :data="desk" :start="historyFilter" @open="p=>d.run(()=>start(p))" @message="d.notify" @backup="d.run(()=>setup('data'))"/>
        <section class="tools-page" v-else-if="view==='practice'">
          <nav class="mode-strip" aria-label="练习方式">
            <button v-for="(label,id) in practices" :key="id" :disabled="d.busy" :aria-current="practice===id" @click="d.run(()=>work(id))">{{label}}</button>
            <button class="in-class" @click="d.run(()=>history('review'))">随堂复习</button>
          </nav>
          <section class="legacy" :class="{flat:practice!=='imports'}" :key="'practice-'+switchKey">
            <Library ref="libraryEditor" @imports="d.run(()=>work('imports'))" v-if="practice==='bank'" :d="d" :bank-picker-open="bankOpen"/>
            <Imports v-else-if="practice==='imports'" ref="imports" :d="d" :initial-batch-id="importBatch" @archive="d.run(archive)"
              @open-source="(id,k,page,offset)=>d.run(()=>resource(k==='book'?'books':'materials',id,page,offset))"/>
            <div v-else-if="!d.bankId" class="ui blank">
              <SquarePen/><h2>建立第一套题库</h2><p>可以在题库管理里手动录入，也可以导入自己的题目。课程自带的小测保存在各自的小节里。</p>
              <div class="row wrap"><button class="primary" @click="d.run(()=>work('bank'))">管理题库</button><button @click="d.run(()=>work('imports'))">从文件导入</button></div>
            </div>
            <Teacher v-else-if="practice==='teacher'" :d="d" :bank-picker-open="bankOpen"/>
            <Exam v-else-if="practice==='exam'" :d="d"/>
            <Review v-else-if="practice==='review'" :d="d" :bank-picker-open="bankOpen"/>
            <Practice v-else :d="d" :bank-picker-open="bankOpen" @manage="d.run(()=>work('bank'))" @imports="d.run(()=>work('imports'))"/>
          </section>
        </section>
        <section class="tools-page" v-else-if="view==='library'" :key="'library-'+switchKey">
          <nav class="ui switcher subnav" v-show="!reading">
            <button :class="{active:library==='materials'}" @click="d.run(()=>resource('materials'))">学习资料</button>
            <button :class="{active:library==='books'}" @click="d.run(()=>resource('books'))">教材与技术书</button>
            <button @click="d.run(()=>history('notes'))">课堂笔记</button>
            <div class="grow"/><button class="link" v-if="returnPoint" @click="d.run(()=>start(returnPoint!))"><ArrowLeft/>回到课堂</button>
          </nav>
          <section class="legacy" :class="{immersive:reading}">
            <Books v-if="library==='books'" ref="media" :generation="d.generation" :initial-book-id="bookId" :initial-source-page="mediaPage" :initial-source-offset="mediaOffset"
              :assistant-before-close="async()=>{await assistant?.flush()}" @view-change="reading=$event" @open-material="id=>d.run(()=>openMaterial(id))">
              <template #assistant="{book,chapter,page,offset,selection,jump,close,initialIntent}">
                <Assistant v-if="book" ref="assistant" :generation="d.generation" :bank-id="d.bankId" :book="book" :chapter="chapter" :page="page"
                  :position-offset="offset" :selection="selection" :jump="jump" :close="close" :initial-intent="initialIntent"
                  @profile-changed="v=>Object.assign(book,v)" @open-material-source="(id,p,q,o)=>d.run(()=>resource('materials',id,p,o,q))"
                  @open-book="(id,p,o)=>d.run(()=>resource('books',id,p,o))" @model-settings="d.run(()=>setup('models'))" @import-batch="id=>d.run(()=>work('imports',undefined,id))"/>
              </template>
            </Books>
            <Reading v-else-if="materialId" ref="media" :material-id="materialId" :generation="d.generation" :bank-id="d.bankId"
              :initial-source-page="mediaPage" :initial-source-quote="quote" :initial-source-offset="mediaOffset" @back="d.run(()=>resource('materials'))"
              @open-material="id=>d.run(()=>openMaterial(id))" @open-material-source="(id,p,q,o)=>d.run(()=>resource('materials',id,p,o,q))"
              @open-book="(id,p,o)=>d.run(()=>resource('books',id,p,o))" @open-batch="id=>d.run(()=>work('imports',undefined,id))"/>
            <Materials v-else ref="materialList" :desk="d" @bank="item=>d.run(()=>work(item.action==='questions'?'bank':'practice',item.id))"
              @import="id=>d.run(()=>work('imports',undefined,id))" @read="id=>d.run(()=>resource('materials',id))"/>
          </section>
        </section>
        <section class="tools-page" v-else-if="view==='settings'">
          <div class="ui panel">
            <div class="stack settings-body">
              <h1>设置</h1>
              <nav class="switcher">
                <button :class="{active:settings==='appearance'}" @click="d.run(()=>setup('appearance'))">外观</button>
                <button :class="{active:settings==='subjects'}" @click="d.run(()=>setup('subjects'))">科目管理</button>
                <button :class="{active:settings==='data'}" @click="d.run(()=>setup('data'))">数据与备份</button>
                <button :class="{active:settings==='models'}" @click="d.run(()=>setup('models'))">阅读助手</button>
                <button :class="{active:settings==='evaluation'}" @click="d.run(()=>setup('evaluation'))">评阅与语音</button>
              </nav>
              <template v-if="settings==='appearance'">
                <section class="option-row">
                  <div>界面主题<small>课堂可以单独设置明暗。</small></div>
                  <select aria-label="界面主题" v-model="theme"><option value="light">浅色</option><option value="dark">深色</option></select>
                </section>
                <section class="option-row"><div>示例课<small>添加自编的 AI 入门和 Java 实践内容。不会覆盖你的课程。</small></div><button @click="d.run(examples)">添加示例课</button></section>
                <section class="option-row"><div>本地数据目录<small>{{d.dataRoot}}</small></div><button @click="d.run(()=>setup('data'))">管理备份</button></section>
                <small>知习 LearnDesk 0.1.0</small>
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
              <DataPanel v-else-if="settings==='data'" :generation="d.generation" :root="d.dataRoot" :flush="flush" @restored="d.run(initialize)"/>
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
  <div v-if="showSearch" class="ui window-layer search" @click.self="showSearch=false">
    <div class="sheet" role="dialog" aria-label="搜索所有学习内容">
      <header class="sheet-top"><Search/>
        <input ref="searchBox" class="grow" v-model="query" aria-label="搜索内容" placeholder="课程、小节、笔记、资料或题库" @keydown.enter="hits[0]&&d.run(hits[0].go)"/>
        <button class="compact" aria-label="关闭搜索" @click="showSearch=false"><X/></button>
      </header>
      <div class="sheet-body">
        <button class="list-row" v-for="(h,index) in hits" :key="index" @click="d.run(h.go)"><span class="clip grow">{{h.title}}</span><small class="clip">{{h.group}}</small></button>
        <small v-if="!hits.length">没有匹配的学习内容。</small>
      </div>
    </div>
  </div>
  <div v-if="d.notice&&ready" class="ui toastline" role="status"><span>{{d.notice}}</span><button class="compact" aria-label="关闭提示" @click="d.notice=''"><X/></button></div>
  <AppTooltip/>
</template>
<style scoped>
.subnav{padding:9px 22px;border-bottom:1px solid var(--ui-line);flex:none}
.ui.app-bar .mode-bank{width:auto;max-width:min(250px,24vw);min-width:110px;min-height:30px;padding:5px 9px;border:1px solid transparent;font-size:13px;text-overflow:ellipsis;background:var(--ui-surface);color:var(--ui-ink);cursor:pointer}
.ui.toastline{bottom:auto;left:auto;top:60px;right:18px;transform:none;max-width:min(410px,76vw)}
.ui.toastline:has(button:hover){opacity:1}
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
.ui.search{align-items:start;padding-top:11vh}
.ui.search .sheet{max-height:80vh}.ui.search .sheet-body{gap:0}
.ui.search .sheet-body .list-row{flex:none;text-align:left}
.ui.toastline span{max-height:33vh;overflow:auto}
</style>
