<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,Bookmark,BookOpen,Check,CircleCheck,ChevronDown,ChevronRight,FileText,FolderInput,NotebookPen,PenLine,Play,Plus,SquarePen} from 'lucide-vue-next'
import {activeCourses,continueLesson,entry,firstLesson,lessons,notePoint,notePlace,position,reviewList,studyTime,time,type Course,type DeskData,type Lesson,type Point,type ResumeMaterial,type Tool,type Unit} from '../course'
import FirstStudy from './FirstStudy.vue'
import DailyBanner from './DailyBanner.vue'
import StudyWindow from './StudyWindow.vue'
import {dailyAction,dailyError,dailyIndex,homeTab,nextLabel,target,type DailyIndex,type DailyTarget} from '../daily'
import InquiryReminder from './InquiryReminder.vue'
import KnowledgeEncounter from './KnowledgeEncounter.vue'
import {captureInquiry,inquiryUpdates,listInquiries,openInquiry,sourceKinds,type InquirySummary} from '../inquiry'
import Diagram from './LessonDiagram.vue'

const brief=defineModel<boolean>('brief',{required:true})
const props=defineProps<{data:DeskData;courseId:string;catalog:boolean;state:{courseId:string;query:string;opened:string;group:number;filter:string}}>()
const emit=defineEmits<{open:[target:Point];select:[course:Course];create:[];collect:[];library:[];edit:[course:Course];import:[];examples:[];exam:[id:string];subjects:[];history:[filter?:string];article:[entry:DailyTarget];material:[item:ResumeMaterial]}>()
const list=computed(()=>activeCourses(props.data))
const course=computed(()=>{
  const prefer=props.catalog?props.courseId:props.data.active?.course_id
  return list.value.find(c=>c.id===prefer&&(props.catalog||lessons(c).length))||list.value.find(c=>lessons(c).length)||list.value[0]
})
const lesson=computed(()=>course.value&&firstLesson(props.data,course.value))
const unit=computed(()=>course.value?.units.find(u=>u.lessons.some(x=>x.id===lesson.value?.id)))
const row=computed(()=>position(props.data,course.value,lesson.value))
const finished=computed(()=>!!course.value&&lessons(course.value).every(v=>position(props.data,course.value,v)?.done))
const upcoming=computed(()=>unit.value?.lessons.filter(x=>x.id!==lesson.value?.id&&!position(props.data,course.value,x)?.done)||[])
const stages=computed(()=>{
  const groups:{title:string;units:Unit[]}[]=[]
  for(const u of course.value?.units||[]){
    const last=groups.at(-1)
    if(last&&last.title===u.stage)last.units.push(u)
    else groups.push({title:u.stage,units:[u]})
  }
  return groups
})
const due=computed(()=>reviewList(props.data).filter(x=>lessons(list.value.find(c=>c.id===x.record.course_id)).some(l=>l.id===x.record.lesson_id)))
const guide=computed(()=>lesson.value?.resources.find(x=>x.kind==='pdf')||lesson.value?.resources.find(x=>x.kind!=='video'))
const bookmark=computed(()=>guide.value&&row.value?.bookmarks[row.value.resource_keys[guide.value.id]])
const elapsed=computed(()=>studyTime(row.value))
const latestNotes=computed(()=>[...(row.value?.notes||[])].sort((a,b)=>b.updated_at.localeCompare(a.updated_at)).slice(0,2))
const answered=computed(()=>Object.values(row.value?.practice||{}).filter(a=>a.submitted).length)
const hasPractice=computed(()=>!!(lesson.value?.questions.length||lesson.value?.bank_ids.length||lesson.value?.question_ids.length))
const recent=computed(()=>list.value.filter(c=>c.id!==course.value?.id&&lessons(c).length).slice(0,3))
const topics=ref<InquirySummary[]>([]),query=ref(''),topicReady=ref(false)
const encounters=ref(false)
const choiceId=ref('')
const narrowHome=window.matchMedia('(max-width:885px)')
const inlinePlan=ref(narrowHome.matches),planDock=ref<HTMLElement>()
function resizePlan(){inlinePlan.value=narrowHome.matches}
const filters=['全部','进行中','待补学','有实践','已完成']
const filter=ref('全部')
let topicQuery=0
async function loadTopics(){
  const serial=++topicQuery
  try{
    const result=await listInquiries({view:'all',limit:40,courseId:props.catalog?course.value?.id:undefined})
    if(serial!==topicQuery)return
    topics.value=result.items
    encounters.value=result.preferences.enabled&&result.preferences.encounters
  }catch{if(serial===topicQuery){topics.value=[];encounters.value=false}}
  finally{if(serial===topicQuery)topicReady.value=true}
}
watch([inquiryUpdates,()=>props.catalog,course],loadTopics)
const catalogRows=computed(()=>{
  const rows=lessons(course.value)
  const latestTouched=rows.reduce((max,l,i)=>position(props.data,course.value,l)?i:max,-1)
  return rows.map((l,i)=>{
    const record=position(props.data,course.value,l)
    const state=record?.done?'已完成':record?'进行中':i<latestTouched?'待补学':'未开始'
    return {lesson:l,state,record}
  })
})
const rowState=computed(()=>new Map(catalogRows.value.map(r=>[r.lesson.id,r.state])))
const results=computed(()=>{
  const term=query.value.toLowerCase().trim()
  return catalogRows.value.filter(({lesson:l,state})=>{
    if(filter.value==='有实践'?!l.lab:filter.value!=='全部'&&state!==filter.value)return false
    return !term||[l.title,l.goal,l.prerequisite,l.guide,...l.resources.map(r=>r.title)].join(' ').toLowerCase().includes(term)
  })
})
const resumeSource=computed(()=>{
  const l=lesson.value,r=row.value
  if(!l)return
  const video=l.resources.find(x=>r&&x.kind==='video'&&r.resource_keys[x.id]===r.source)
  const handout=l.resources.find(x=>r?.handout&&r.resource_keys[x.id]===r.handout)
  return {kind:'lesson' as const,title:l.title,courseTitle:course.value.title,courseId:course.value.id,lessonId:l.id,
    videoId:video?.id,videoKey:video?r?.source:undefined,seconds:video?elapsed.value:undefined,
    handoutId:handout?.id,handoutKey:handout?r?.handout:undefined,page:handout&&r?.handout?r.pages?.[r.handout]:undefined}
})
function leaveMessage(){
  if(resumeSource.value)captureInquiry(resumeSource.value,'note')
}
const group=ref(0),opened=ref(''),showCheck=ref(false)
const calendar=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'long',day:'numeric'})
const weekday=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',weekday:'long'})
const dateTitle=(day:Date)=>calendar.format(day)+' · '+weekday.format(day)
const today=ref(dateTitle(new Date()))
const localDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'})
let midnight:number
function refreshDate(){
  const now=new Date()
  today.value=dateTitle(now)
  clearTimeout(midnight)
  const nextDay=Date.parse(localDay.format(now)+'T00:00:00+08:00')+86400000
  midnight=window.setTimeout(loadDaily,Math.max(1000,nextDay-Date.now()+250))
}
const magazine=ref<DailyIndex>(),loading=ref(false),error=ref('')
const latest=computed(()=>magazine.value?.items[0])
const fresh=computed(()=>!props.catalog&&!course.value&&!props.data.subjects.length&&!props.data.exam&&
  !props.data.last_material&&!magazine.value?.source&&!latest.value&&!topics.value.length&&topicReady.value&&!error.value&&!loading.value)
const resumeArticle=computed(()=>{
  const item=magazine.value?.resume
  if(!item||!item.available||latest.value&&dailyAction(item,'read')===dailyAction(latest.value,'read'))return
  if(choiceId.value!==dailyAction(item,homeTab(item)))return item
})
const recall=computed(()=>{
  const item=magazine.value?.due
  if(item&&choiceId.value!==dailyAction(item,'recall'))return item
})
const courseLeft=computed(()=>lessons(course.value).filter(x=>!position(props.data,course.value,x)?.done))
const reviewPoint=computed<Point|undefined>(()=>{
  const x=due.value[0]
  if(x)return {course_id:x.record.course_id,lesson_id:x.record.lesson_id,tab:'quiz',question:x.question_id,review:true}
})
const lastPlace=computed(()=>{
  const r=row.value
  if(!r)return ''
  const handout=lesson.value?.resources.find(x=>x.kind==='pdf'&&r.handout===r.resource_keys[x.id])
  const page=r.handout&&handout&&r.pages?.[r.handout]
  return [elapsed.value?'上次播放到 '+time(elapsed.value):'',page?'资料第 '+page+' 页':'',
    r.tab==='lab'?'实验记录':r.tab==='notes'?'上次停在笔记':r.tab==='quiz'?'上次停在练习':''].filter(Boolean).join(' · ')
})
async function loadDaily(){
  refreshDate()
  if(props.catalog||loading.value)return
  loading.value=true;error.value=''
  try{magazine.value=await dailyIndex()}
  catch(e){error.value=dailyError(e)}
  finally{loading.value=false}
}
onMounted(()=>{narrowHome.addEventListener('change',resizePlan);void loadTopics();void loadDaily();window.addEventListener('focus',loadDaily)})
onUnmounted(()=>{narrowHome.removeEventListener('change',resizePlan);clearTimeout(midnight);window.removeEventListener('focus',loadDaily)})
watch(()=>props.catalog,catalog=>{if(!catalog)void loadDaily()})
watch([unit,()=>props.catalog],([u,isCatalog])=>{
  if(isCatalog&&course.value&&props.state.courseId===course.value.id){
    group.value=props.state.group;opened.value=props.state.opened;query.value=props.state.query;filter.value=props.state.filter;return
  }
  query.value='';filter.value='全部'
  group.value=Math.max(0,stages.value.findIndex(s=>s.units.includes(u!)))
  opened.value=u?.id||''
  showCheck.value=false
},{immediate:true})
watch([group,opened,query,filter,course,()=>props.catalog],()=>{
  if(props.catalog&&course.value)Object.assign(props.state,{group:group.value,opened:opened.value,query:query.value,filter:filter.value})
},{immediate:true})
const progress=(u:Unit)=>u.lessons.filter(x=>position(props.data,course.value,x)?.done).length
const number=(u:Unit)=>course.value.units.indexOf(u)+1
const resumeTitle=computed(()=>{
  if(props.data.exam)return '返回考试'
  if(finished.value)return '查看学习记录'
  if(!row.value)return '开始学习'
  const next=continueLesson(course.value,lesson.value!,row.value)
  if(next.question)return '继续作答'
  if(next.tab==='lab')return '继续实验'
  return '继续学习'
})
function start(c:Course,l?:Lesson,tab?:Tool){
  if(!l)return
  emit('open',tab?entry(c,l,tab):continueLesson(c,l,position(props.data,c,l)))
}
function openResource(resource:string, target?:'bookmark'|'suggested'){
  if(!lesson.value)return
  emit('open',{...entry(course.value,lesson.value,'guide'),resource,
    bookmark:target==='bookmark',suggested:target==='suggested'})
}
function resume(){
  if(props.data.exam)emit('exam',props.data.exam.bank_id)
  else if(finished.value)emit('history','all')
  else start(course.value,lesson.value)
}
</script>

<template>
  <FirstStudy v-if="fresh" :today="today" @collect="emit('collect')" @examples="emit('examples')" @read="emit('history','daily')" @library="emit('library')" @import="emit('import')"/>
  <section v-else-if="!course||(!lesson&&!catalog)" class="ui panel launch-empty" :class="{'brief-home':brief,onboarding:!latest&&!data.exam}">
    <div class="welcome">
      <div class="row between wrap"><h1>{{catalog?'课程':'今天'}}</h1><small v-if="!catalog">{{today}}</small></div>
      <button v-if="data.exam" class="primary" @click="emit('exam',data.exam.bank_id)">返回考试</button>
      <template v-if="!catalog&&(latest||data.last_material||topics.length)">
        <StudyWindow v-model:brief="brief" @choice="v=>choiceId=v" :daily="magazine" :data="data" :questions="topics" :courses="list" @material="item=>emit('material',item)" @article="p=>emit('article',p)" @open="p=>emit('open',p)"/>
        <button v-if="resumeArticle" class="list-row" @click="emit('article',target(resumeArticle,homeTab(resumeArticle)))">
          <span class="accent">{{nextLabel(resumeArticle,homeTab(resumeArticle))}}</span><span class="grow">{{resumeArticle.title}}</span><ArrowRight/>
        </button>
      </template>
      <DailyBanner :selection="choiceId" v-if="!catalog" :index="magazine" :loading="loading" :error="error" @reload="loadDaily" @history="emit('history','daily')" @article="p=>emit('article',p)"/>
      <InquiryReminder v-if="!catalog&&!brief&&!data.exam"/>
      <KnowledgeEncounter v-if="!catalog&&!brief&&encounters&&!data.exam" :today="today"/>
      <section v-if="!catalog&&recall?.recall" class="intro-course stack">
        <h3>值得回顾</h3>
        <button class="list-row" @click="emit('article',target(recall,'recall'))"><span class="grow">{{recall.recall}}</span><ArrowRight/></button>
      </section>
      <div class="intro-course stack">
        <h2>{{course?'为课程添加第一节课':'建立你的第一门课'}}</h2>
        <p>{{course?'课程目录已保存在本机，可以继续编排。':'从一段本机视频、一份讲义或已有题库开始。也可以先试一节示例课。'}}</p>
        <div class="row wrap">
          <button v-if="course" class="primary" @click="emit('edit',course)">编辑课程</button>
          <button v-else :class="{primary:!latest&&!data.exam}" @click="emit('create')"><Plus/>新建科目</button>
          <button @click="emit('collect')">从已有资料建课</button>
          <button @click="emit('import')"><FolderInput/>导入课程包</button>
          <button class="link" @click="captureInquiry()">{{topics.length?'记下新问题':'记下第一个问题'}}</button>
          <button class="link" @click="emit('examples')">添加 AI 入门和 Java 实践示例<ArrowRight/></button>
          <button v-if="data.subjects.length" class="plain" @click="emit('subjects')">管理已有科目</button>
        </div>
      </div>
    </div>
  </section>
  <div v-else class="ui overview" :class="{deskhome:!catalog,'brief-home':brief}">
    <main class="overview-main">
      <template v-if="!catalog">
        <div class="row between masthead wrap"><h1>{{today}}</h1><button class="link" @click="emit('history','recall')">今天回想<ArrowRight/></button></div>
        <div class="current">
          <div class="course-title">
            <div class="kicker">{{course.title}}　/　第 {{number(unit!)}} 单元 · 第 {{unit!.lessons.indexOf(lesson)+1}} 节</div>
            <h2>{{lesson.title}}</h2>
            <p class="goal">{{lastPlace||lesson.goal||'本节预计 '+lesson.minutes+' 分钟'}}</p>
            <button class="link attached" v-if="row?.note_draft||row?.notes.length" @click="start(course,lesson,'notes')"><NotebookPen/><span class="clip">{{row.note_draft||row.notes[0]?.body}}</span></button>
          </div>
          <svg class="lecture-plate" viewBox="0 0 200 136" fill="none" stroke="currentColor" aria-hidden="true">
            <path d="M100 22V32 M39 47Q45 33 100 32Q155 33 161 47 M100 32V47" opacity=".65"/>
            <circle cx="100" cy="16" r="6"/><circle cx="100" cy="16" r="2.4" fill="currentColor"/>
            <g v-for="i in 3" :key="i" :transform="'translate('+(i*61-22)+' 51)'">
              <path d="M-4 3L-22 21L0 50L22 21L4 3 M0 6V49 M-22 21H22 M-19 21L0 35L19 21 M0 50V61" opacity=".62"/>
              <circle r="5"/><circle cy="50" r="3" fill="currentColor"/>
              <g v-for="n in 3" :key="n" :transform="'translate('+(n-2)*22+' 21)'">
                <rect x="-4" y="-3" width="8" height="6" rx="1" fill="var(--paper)"/>
                <path d="M-6 7H6M-3 10H3" stroke-width=".8" opacity=".65"/>
              </g>
              <path d="M-13 62H13M-7 66H7" opacity=".6"/>
            </g>
          </svg>
          <div class="row wrap">
            <button class="primary resume-button" @click="resume"><Play/>{{resumeTitle}}</button>
            <button class="link" @click="emit('select',course)">单元进度 {{progress(unit!)}} / {{unit!.lessons.length}} 节<ChevronRight/></button>
          </div>
        </div>
        <div ref="planDock" class="plan-dock"></div>
        <button v-if="resumeArticle" class="list-row resume-article" @click="emit('article',target(resumeArticle,homeTab(resumeArticle)))">
          <span class="accent">{{nextLabel(resumeArticle,homeTab(resumeArticle))}}</span><span class="grow">{{resumeArticle.title}}</span>
          <small v-if="resumeArticle.percent&&!resumeArticle.read">{{resumeArticle.percent}}%</small><ArrowRight/>
        </button>
        <DailyBanner :selection="choiceId" :index="magazine" :loading="loading" :error="error" @reload="loadDaily" @history="emit('history','daily')" @article="p=>emit('article',p)"/>
        <div v-if="upcoming.length" class="upcoming">
          <h3>本单元其他未完成小节</h3>
          <button class="list-row" v-for="x in upcoming.slice(0,3)" :key="x.id" @click="start(course,x)">
            <small class="serial">{{unit!.lessons.indexOf(x)+1}}.</small><span class="grow">{{x.title}}</span><small>{{x.minutes}} 分钟</small>
          </button>
        </div>
        <button class="link" @click="emit('select',course)">{{finished?'课程已学完，回看目录':'查看课程目录'}}<ChevronRight/></button>
      </template>
      <template v-else>
        <div class="row between wrap">
          <div><h1>{{course.title}}</h1><small><template v-if="stages.some(s=>s.title)">{{stages.length}} 阶段　·　</template>{{course.units.length}} 单元　·　共 {{lessons(course).length}} 小节</small></div>
          <div class="row">
            <button class="plain" @click="emit('edit',course)"><SquarePen/>编辑课程</button>
            <button class="compact" title="导入课程包" @click="emit('import')"><FolderInput/></button>
            <button class="compact" title="管理科目" @click="emit('subjects')"><PenLine/></button>
          </div>
        </div>
        <select v-if="list.length>1" aria-label="课程切换" class="course-switch" :value="course.id" @change="emit('select',list.find(x=>x.id===($event.target as HTMLSelectElement).value)!)"><option v-for="c in list" :key="c.id" :value="c.id">{{c.subject}} / {{c.title}}</option></select>
        <section v-if="lesson" class="study-route">
          <div class="row wrap between">
            <b>{{finished?'课程回顾':unit?.stage||'当前单元'}} · {{unit?.title}}</b>
            <small>{{courseLeft.length?'还剩 '+courseLeft.length+' 节':'小节已全部完成'}}</small>
          </div>
          <div class="route-main">
            <div class="grow">
              <h3>{{lesson.title}}</h3>
              <p v-if="lesson.goal">{{lesson.goal}}</p>
              <p v-if="lesson.prerequisite" class="muted">先确认　{{lesson.prerequisite}}</p>
              <p v-if="lastPlace" class="muted">{{lastPlace}}</p>
              <div class="row wrap"><button class="primary" @click="start(course,lesson)">{{finished?'回看本节':row?'继续本节':'开始本节'}}<ArrowRight/></button>
              <button v-if="lesson.check" class="link" @click="showCheck=!showCheck" :aria-expanded="showCheck">检验目标</button></div>
              <p v-if="showCheck" class="goal">{{lesson.check}}</p>
            </div>
            <button v-if="lesson.diagram" class="preview" :aria-label="lesson.title" @click="start(course,lesson)"><Diagram :lesson="lesson" :elapsed="elapsed"/></button>
          </div>
        </section>
        <div class="row wrap find-lesson">
          <input type="search" class="grow" v-model="query" placeholder="搜索小节、学习目标与资料" aria-label="查找课程内容"/>
          <div class="row filter-lessons" role="group" aria-label="课程学习状态">
            <button v-for="name in filters" :key="name" class="plain" :aria-pressed="filter===name" @click="filter=name">{{name}}</button>
          </div>
        </div>
        <div v-if="query.trim()||filter!=='全部'" class="outline">
          <div class="row between"><small>找到 {{results.length}} 节</small><button class="link" @click="query='';filter='全部'">返回完整目录</button></div>
          <button v-for="{lesson:x,state} in results" :key="x.id" class="list-row" @click="start(course,x)">
            <span class="grow">{{x.title}}</span><small>{{x.lab?'实践 · ':''}}{{state}}</small>
          </button>
          <p v-if="!results.length">没有符合条件的小节。可以换个词或选择其他状态。</p>
        </div>
        <div v-else class="outline">
          <section v-for="(s,n) in stages" :key="n">
            <button class="plain stage-head" v-if="s.title" :aria-expanded="group===n" @click="group=group===n?-1:n;opened=s.units[0].id">
              <component :is="group===n?ChevronDown:ChevronRight"/>
              <b>第 {{n+1}} 阶段　·　{{s.title}}</b>
              <small>{{s.units.length}} 单元　·　{{s.units.reduce((a,v)=>a+v.lessons.length,0)}} 小节</small>
            </button>
            <template v-if="!s.title||group===n">
              <article v-for="u in s.units" :key="u.id" class="unit-group">
                <button class="plain unit-head" :aria-expanded="opened===u.id" @click="opened=opened===u.id?'':u.id">
                  <component :is="opened===u.id?ChevronDown:ChevronRight"/>
                  <b>第 {{number(u)}} 单元　·　{{u.title}}</b><small>{{progress(u)}} / {{u.lessons.length}} 已完成</small>
                </button>
                <template v-if="u.id===opened">
                  <button v-for="(x,k) in u.lessons" :key="x.id" class="list-row outline-item" :class="{active:x.id===lesson?.id}" @click="start(course,x)">
                    <CircleCheck class="accent" v-if="position(data,course,x)?.done"/><Play v-else-if="x.id===lesson?.id"/><i v-else class="dot"></i>
                    <span class="grow"><span class="lesson-number">{{String(k+1).padStart(2,'0')}}</span>{{x.title}} <small v-if="x.lab" class="lab-mark">实践</small></span>
                    <small v-if="studyTime(position(data,course,x))" title="上次播放位置">上次 {{time(studyTime(position(data,course,x)))}}</small>
                    <small v-else>{{x.minutes}} 分钟</small>
                    <span class="jump-pill" v-if="x.id===lesson?.id">{{finished?'回看':row?'继续学习':'开始'}}</span>
                    <small v-else class="lesson-status" :data-state="rowState.get(x.id)">{{rowState.get(x.id)}}</small>
                  </button>
                  <button v-if="!u.lessons.length" class="link" @click="emit('edit',course)">添加小节</button>
                </template>
              </article>
            </template>
          </section>
        </div>
      </template>
    </main>
    <aside v-if="lesson" class="overview-tools">
      <Teleport v-if="!catalog" :to="planDock||'body'" :disabled="brief||!inlinePlan||!planDock">
      <StudyWindow v-model:brief="brief" @choice="v=>choiceId=v" :daily="magazine" :data="data" :questions="topics" :courses="list" :current="course" :review="reviewPoint"
          :review-name="due[0]?.item.question?.title||due[0]?.record.title" @material="item=>emit('material',item)" @article="p=>emit('article',p)" @open="p=>emit('open',p)">
        <template #reminder><InquiryReminder :source="resumeSource" @empty="leaveMessage" offer/></template>
      </StudyWindow>
      <InquiryReminder v-if="!brief" @empty="leaveMessage" offer/>
      </Teleport>
      <section v-if="topics.length" class="recent-topics">
        <div class="row between"><h3>{{catalog?'本课问题':'最近问题'}}</h3><button class="link" @click="openInquiry()">全部<ChevronRight/></button></div>
        <button v-for="(t,i) in topics.slice(0,3)" class="plain" :key="t.id" @click="openInquiry(t.id)"><small>{{i+1}}.</small><span>{{t.title}}<small v-if="!catalog&&t.source">来自 {{t.source.courseTitle||sourceKinds[t.source.kind]||t.source.title}}</small></span></button>
      </section>
      <KnowledgeEncounter v-if="!catalog&&!brief&&encounters&&!data.exam" :course-id="course.id" :today="today"/>
      <section v-if="!catalog||lesson.resources.length" class="lesson-resources">
        <div class="row between"><h3>本节资料</h3><small v-if="catalog">共 {{lesson.resources.length}} 份</small></div>
        <template v-if="catalog">
          <button v-for="r in lesson.resources" :key="r.id" class="plain resource-link" @click="openResource(r.id)">
            <component :is="r.kind==='video'?Play:FileText"/><span>{{r.title}}</span><ChevronRight/>
          </button>
        </template>
        <button v-if="guide&&(!catalog||guide.kind==='pdf')" class="plain" @click="openResource(guide.id,'suggested')"><FileText/><span>{{guide.kind==='pdf'?'讲义建议读第 '+(guide.page||1)+' 页':guide.title}}</span></button>
        <button v-if="bookmark&&guide?.kind==='pdf'" class="plain" @click="openResource(guide.id,'bookmark')"><Bookmark class="accent"/>个人书签 第 {{bookmark}} 页</button>
        <template v-if="!catalog">
          <button class="plain" @click="start(course,lesson,'notes')"><NotebookPen/>本节笔记（{{row?.notes.length||0}} 条）</button>
          <button v-if="hasPractice" class="plain" @click="start(course,lesson,'quiz')"><BookOpen/>随堂练习</button>
          <button v-if="lesson.lab" class="plain" @click="start(course,lesson,'lab')"><Check/>实验记录</button>
        </template>
      </section>
      <section v-if="catalog" class="lesson-jottings">
        <div class="row between">
          <h3>笔记</h3>
          <button class="link" :aria-label="'本节笔记（'+(row?.notes.length||0)+' 条）'" @click="start(course,lesson,'notes')">{{latestNotes.length?'查看全部 '+row!.notes.length+' 条':'写第一条笔记'}}<ChevronRight/></button>
        </div>
        <button class="plain" v-for="n in latestNotes" :key="n.id" @click="emit('open',notePoint(row!,n))"><small>{{notePlace(n,lesson)}}</small><span>{{n.body}}</span></button>
      </section>
      <section v-if="catalog&&(hasPractice||lesson.lab)" class="lesson-exercises">
        <div class="row between"><h3>练习</h3><small v-if="answered">已有 {{answered}} 题作答记录</small></div>
        <button v-if="hasPractice" @click="start(course,lesson,'quiz')"><BookOpen/>随堂练习</button>
        <button v-if="lesson.lab" @click="start(course,lesson,'lab')"><Check/>实验记录</button>
      </section>
      <section v-if="!catalog">
        <h3>值得回顾</h3>
        <button v-if="recall?.recall" class="plain due-row" @click="emit('article',target(recall,'recall'))">
          <strong>{{recall.recall}}</strong><small>回忆第 {{recall.issue}} 篇</small>
        </button>
        <p v-if="!due.length&&!recall" class="muted">还没有安排回忆，可以看看之前的学习记录。</p>
        <button class="plain due-row" v-for="x in due.slice(0,4)" :key="x.record.course_id+x.record.lesson_id+x.question_id" @click="emit('open',{course_id:x.record.course_id,lesson_id:x.record.lesson_id,tab:'quiz',question:x.question_id,review:true})">
          <strong>{{x.item.question?.title||x.record.title}}</strong><small>{{x.record.title}}</small>
        </button>
        <button v-if="due.length>4" class="link" @click="emit('history','review')">全部 {{due.length}} 道</button>
        <button class="link" @click="emit('history','profile')">个人认知档案<ArrowRight/></button>
      </section>
      <section v-if="recent.length">
        <h3>{{finished?'还可以学':'其他课程'}}</h3>
        <div class="another" v-for="c in recent" :key="c.id">
          <strong>{{c.title}}</strong>
          <button @click="start(c,firstLesson(data,c))"><span class="grow">{{firstLesson(data,c).title}}</span><span class="accent">{{position(data,c,firstLesson(data,c))?.done?'回看':position(data,c,firstLesson(data,c))?'继续':'开始'}}</span></button>
        </div>
      </section>
      <section v-if="catalog"><button class="plain" @click="emit('collect')"><FolderInput/>从已有资料建课</button><button class="plain" @click="emit('create')"><Plus/>新建科目</button><button class="plain" @click="emit('examples')">添加示例课</button></section>
    </aside>
  </div>
</template>

<style scoped>
.plan-dock{display:none}
@media(max-width:885px){
  .plan-dock{display:grid;gap:8px;padding:8px 0 16px;min-width:0;border-bottom:1px solid var(--ui-line)}
  .plan-dock :deep(.study-window){margin-bottom:0}
  .plan-dock :deep(.choices){display:flex;align-items:center;gap:4px 14px;flex-wrap:wrap}
  .plan-dock :deep(.choices>p){flex:1;min-width:200px}
  .plan-dock :deep(.choices>.chosen-action){width:100%}
}
.deskhome .masthead{border-bottom:1px solid var(--ui-line);padding-bottom:14px;gap:10px}
.masthead h1,.current h2{font-family:Georgia,'Source Han Serif SC','Songti SC','SimSun',serif;letter-spacing:.015em}
.masthead h1{font-size:clamp(23px,2.18vw,32px);font-weight:700}
.deskhome .current{border:1px solid var(--ui-line);background:var(--paper);padding:clamp(18px,2.2vw,34px);border-radius:7px;grid-template-columns:minmax(0,1fr) min(28%,185px);gap:13px 18px;align-items:center;container-type:inline-size}
.current .course-title{min-width:0!important}
.deskhome .current h2{font-size:clamp(22px,2vw,33px);margin:8px 0;line-height:1.45}
.current .goal{color:var(--ui-muted);font-size:14px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.current .attached{max-width:100%;font-weight:400;font-size:13px;padding-left:0}
.ui .current .lecture-plate{height:auto;stroke-width:1;grid-row:1/3;grid-column:2;width:100%;color:var(--brand-ink);opacity:.62;background:var(--ui-page)}
.ui.deskhome .current .resume-button{background:var(--brand-ink);border-color:var(--brand-ink);border-radius:5px;padding:7px 19px;min-height:38px}
.ui.deskhome .current .resume-button:hover{filter:brightness(1.15)}
.ui.deskhome .current .kicker{color:var(--ui-muted);font-weight:500;font-size:13px}
.ui.deskhome .current>.row{gap:15px;margin-top:6px}
.ui.deskhome .current>.row .link{font-size:13px;color:var(--ui-muted)}
.ui.deskhome .current h2{font:700 clamp(22px,1.9vw,29px)/1.5 var(--folio-serif);margin:8px 0}
.ui.deskhome .overview-tools .recent-topics>button{align-items:baseline;gap:5px;border-bottom:1px solid var(--ui-line);border-radius:0;padding:11px 0;font-size:14px;line-height:1.65}
.ui.deskhome .overview-tools .recent-topics>button:last-child{border-bottom:0}
.ui.deskhome .recent-topics>button span small{display:block;font-size:12px;margin-top:4px}
@media(min-width:1151px){
  .ui.deskhome{padding-top:clamp(28px,2.6vw,40px)}
  .ui.deskhome .overview-main{padding-left:clamp(32px,3.13vw,48px);padding-right:clamp(22px,2vw,31px)}
  .ui.deskhome .overview-tools{width:clamp(328px,28.5vw,434px);padding:0 clamp(24px,3vw,44px) 26px 10px}
  .ui.deskhome .current{margin-block:28px}
}
.deskhome .current>.row{grid-column:1}
.deskhome .overview-tools{border:0}
.recent-topics{margin-top:20px}
.recent-topics .row h3{margin:0}
.ui .find-lesson{margin-top:18px;gap:8px}
.ui .find-lesson input{width:12em;min-width:0}
.ui .filter-lessons{gap:2px}
.ui .filter-lessons button{font-size:13px;padding:7px 10px}
.ui .filter-lessons button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent)}
.lesson-number{font:500 13px/1 var(--font-ui);font-variant-numeric:tabular-nums;margin-right:13px;color:var(--ui-muted)}
.lesson-status{display:inline-block;min-width:54px;text-align:center;font-size:12px;padding:3px 7px;border-radius:5px;background:var(--ui-page);white-space:nowrap}
.lesson-status[data-state="已完成"]{color:var(--pine);background:color-mix(in srgb,var(--pine) 9%,var(--paper))}
.lesson-status[data-state="待补学"]{color:var(--copper);background:color-mix(in srgb,var(--copper) 8%,var(--paper))}
.lesson-status[data-state="进行中"]{color:var(--ui-accent);background:var(--chosen)}
.missed{color:var(--ui-accent)}
.lab-mark{font-size:12px;border:1px solid var(--ui-line);border-radius:3px;padding:1px 4px;margin-left:4px}
.overview-tools .lesson-jottings button.plain{display:grid;gap:4px;padding:10px 12px;margin:4px 0;background:var(--ui-surface)}
.overview-tools .row h3{margin:0}
.overview-tools section>.row:first-child:not(:last-child){margin-bottom:12px}
.overview-tools .lesson-exercises>button{width:100%;justify-content:center;color:var(--brand-ink);border-color:var(--brand-ink)}
.overview-tools .lesson-exercises>button+button{margin-top:10px}
.overview-tools .lesson-resources .resource-link{background:var(--ui-page);margin-bottom:7px;padding:11px}
.overview-tools .resource-link span{min-width:0;flex:1}
.overview-tools .resource-link svg{flex-shrink:0}
.overview-tools .resource-link svg:last-child{width:14px;color:var(--ui-muted)}
.lesson-jottings span{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;line-height:1.65}
.overview:not(.deskhome) .overview-tools{border-left:0}
.overview:not(.deskhome) .overview-tools section{background:var(--ui-control);border:1px solid var(--ui-line);padding:15px;margin-bottom:16px;border-radius:7px}
@media(max-width:1150px){.ui .current .lecture-plate{display:none}.deskhome .current{grid-template-columns:minmax(0,1fr)}}
.welcome{max-width:960px;margin:auto}
.onboarding{display:flex}
.onboarding .welcome{width:100%;max-width:850px;margin:clamp(10px,6vh,70px) auto auto}
.onboarding .intro-course h2{font-size:21px}
@media(max-height:740px){.onboarding .welcome{margin-top:0}}
.intro-course{border-top:1px solid var(--ui-line);margin-top:32px;padding-block:27px}
.intro-course p{line-height:1.9;color:var(--ui-muted)}
.course-title{min-width:min(250px,100%)!important}
.course-title h2{margin-top:5px;overflow-wrap:anywhere}
.ui .resume-button{min-height:42px;padding:8px 19px}
.ui .current{margin:22px 0 15px;display:grid;gap:10px;overflow-wrap:anywhere}
.ui .current h2{font-size:clamp(21px,1.85vw,29px)}
.active-exam{background:var(--ui-surface);padding:18px 21px;border-radius:7px}
.ui .goal,.study-route p{font-size:15px;line-height:1.8}
.ui .resume-article{padding:10px 0}
.ui .resume-article span{overflow-wrap:anywhere}
.study-route{container-type:inline-size;border:1px solid var(--ui-line);background:var(--ui-control);padding:17px 21px;margin:19px 0 12px;border-radius:8px;overflow-wrap:anywhere}
.study-route b{color:var(--ui-accent)}
.route-main{display:flex;align-items:center;gap:21px;margin-top:13px}
.route-main .grow{display:grid;gap:9px}
.ui .route-main .preview{width:42%}
@container(min-width:435px) and (max-width:610px){.ui .route-main .preview{display:none}}
@container(max-width:435px){
  .route-main{flex-direction:column;align-items:stretch}
  .ui .route-main .preview{align-self:center;width:min(300px,100%)}
}
.ui .upcoming{margin-block:24px 8px}
.overview{display:flex;flex:1;width:100%;max-width:1610px;align-self:center;min-width:0;min-height:0;padding:clamp(20px,2vw,32px) 0 10px}
.overview-main{padding:0 clamp(24px,2.5vw,46px) 30px;min-width:0;flex:1;overflow:auto}
.ui .preview,.ui .preview:hover{display:block;padding:0;border:0;width:100%;height:auto;background:none;white-space:normal;text-align:left}
.tiny-progress{height:5px;background:var(--ui-surface);margin-top:6px;border-radius:8px;overflow:hidden}
.tiny-progress span{display:block;height:100%;background:var(--ui-accent)}
.upcoming h3{margin-bottom:12px}
.upcoming .serial{min-width:25px}
.ui .upcoming button{padding:13px 3px}
.overview-tools{border-left:1px solid var(--ui-line);width:clamp(300px,26vw,400px);padding:0 clamp(17px,2vw,31px) 24px;flex-shrink:0;overflow:auto}
.overview:not(.brief-home) .overview-tools section{padding-bottom:23px;margin-bottom:24px;border-bottom:1px solid var(--ui-line)}
.overview-tools section:last-child{border:0}
.overview-tools h3{margin-bottom:15px}
.overview-tools section>small{display:block;margin:-6px 0 11px}
.overview-tools button.plain,.another button{justify-content:flex-start;gap:11px;width:100%;text-align:left;white-space:normal;padding:10px 8px;overflow-wrap:anywhere}
.overview-tools .due-row{flex-direction:column;align-items:flex-start;gap:2px}
.due-row strong{font-weight:500}
.another strong{display:block;margin:14px 0 8px}
.another button{border:0;border-radius:6px;background:var(--nav-bg);padding:12px;font-weight:400}
.another button span:last-child{font-size:12px;flex-shrink:0;font-weight:600}
.ui .outline{border-top:1px solid var(--ui-line);margin-top:22px}
.outline section{border-bottom:1px solid var(--ui-line);padding:4px 0}
.outline .stage-head,.outline .unit-head{font-size:16px;width:100%;justify-content:flex-start;white-space:normal;text-align:left;padding:15px 3px;gap:10px}
.outline .stage-head b,.outline .unit-head b{font-weight:600}
.outline .stage-head small,.outline .unit-head small{margin-left:auto;white-space:nowrap}
.outline .unit-head{font-size:14px;padding:11px 8px;border-bottom:1px solid var(--ui-line);border-radius:0}
.outline .unit-group{margin:10px 0 16px;border:1px solid var(--ui-line);border-radius:7px;background:var(--paper);padding:0 14px}
.outline .unit-head[aria-expanded=false]{border-bottom:0}
.outline .unit-head svg{flex:none}
.outline .unit-head b{overflow-wrap:anywhere}
.outline .outline-item+.outline-item:not(.active){border-top-color:var(--ui-line);border-radius:0}
.outline .unit-group .outline-item{min-height:50px;white-space:normal;overflow-wrap:anywhere;text-align:left}
.outline .outline-item .grow{min-width:0}
.outline .outline-item small{flex-shrink:0}
@media(max-width:1120px){.outline .unit-group{padding:0 6px}.outline .lesson-number{margin-right:7px}}
.outline button.outline-item{padding:11px 12px;font-size:14px;border:1px solid transparent;border-radius:6px}
.outline button.outline-item.active{background:var(--chosen);color:var(--ui-accent);border-color:color-mix(in srgb,var(--ui-accent) 18%,transparent)}
.outline .outline-item .dot{display:block;width:5px;height:5px;background:var(--ui-line);margin:0 6px;border-radius:50%}
.outline .jump-pill{background:var(--ui-accent);color:var(--ui-on-accent);font-size:13px;padding:5px 10px;border-radius:5px;white-space:nowrap}
.ui .course-switch{display:none;margin-top:16px}
.ui .hide-on-wide{display:none}
@media(max-width:1100px){.overview-tools{width:268px}.ui .course-switch{display:block}.overview-main{padding:0 20px 30px}}
@media(max-width:885px){.overview{flex-direction:column;overflow:auto}.overview-main{flex:none;overflow:visible}.overview-tools{border:0;border-top:1px solid var(--ui-line);width:100%;overflow:visible;padding:20px;display:grid;grid-template-columns:repeat(2,1fr);gap:20px}}
.ui.overview.brief-home,.ui.launch-empty.brief-home{display:block;overflow:auto;padding:clamp(20px,3vh,38px) 24px}
.ui.brief-home .welcome,.ui.deskhome.brief-home .overview-tools{display:block;width:100%;max-width:none;padding:0;margin:0;overflow:visible;border:0}
.brief-home>.overview-main,.brief-home>.overview-tools>:not(.study-window),.brief-home>.welcome>:not(.study-window){display:none}
</style>
