<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ArrowRight,Bookmark,BookOpen,Check,CircleCheck,ChevronDown,ChevronRight,FileText,FolderInput,GraduationCap,NotebookPen,PanelRight,PenLine,Play,Plus,SquarePen} from 'lucide-vue-next'
import {activeCourses,entry,firstLesson,lessons,position,reviewList,studyTime,time,type Course,type DeskData,type Lesson,type Point,type Tool,type Unit} from '../course'
import Diagram from './LessonDiagram.vue'

const props=defineProps<{data:DeskData;courseId:string;catalog:boolean}>()
const emit=defineEmits<{open:[target:Point];select:[course:Course];create:[];edit:[course:Course];import:[];examples:[];exam:[id:string];subjects:[];history:[]}>()
const list=computed(()=>activeCourses(props.data))
const course=computed(()=>{
  const prefer=props.catalog?props.courseId:props.data.active?.course_id
  return list.value.find(c=>c.id===prefer)||list.value.find(c=>lessons(c).length)||list.value[0]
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
const due=computed(()=>reviewList(props.data))
const guide=computed(()=>lesson.value?.resources.find(x=>x.kind==='pdf')||lesson.value?.resources.find(x=>x.kind!=='video'))
const bookmark=computed(()=>Object.entries(row.value?.bookmarks||{}).find(([k])=>k.startsWith(guide.value?.id+'-'))?.[1])
const elapsed=computed(()=>studyTime(row.value))
const recent=computed(()=>list.value.filter(c=>c.id!==course.value?.id&&lessons(c).length).slice(0,3))
const group=ref(0),opened=ref(''),right=ref(true)
const filter=ref('')
watch(unit,u=>{
  group.value=Math.max(0,stages.value.findIndex(s=>s.units.includes(u!)))
  opened.value=u?.id||''
  filter.value=''
},{immediate:true})
const progress=(u:Unit)=>u.lessons.filter(x=>position(props.data,course.value,x)?.done).length
const number=(u:Unit)=>course.value.units.indexOf(u)+1
const resumeTitle=computed(()=>{
  if(props.data.exam)return '返回考试'
  if(finished.value)return '查看学习记录'
  if(!row.value)return '开始学习'
  const r=row.value
  if(Object.values(r.practice).some(v=>v.answer&&!v.submitted))return '继续作答'
  if(lesson.value.lab&&r.lab&&!r.lab.completed)return '继续实验'
  return '继续学习'
})
function start(c:Course,l?:Lesson,tab?:Tool){
  if(!l)return
  const r=position(props.data,c,l)
  if(!tab&&r) {
    const draft=Object.entries(r.practice).find(([,v])=>v.answer&&!v.submitted)
    if(draft){emit('open',{...entry(c,l,'quiz'),question:draft[0]});return}
  }
  emit('open',entry(c,l,tab))
}
function openResource(resource:string, target?:'bookmark'|'suggested'){
  if(!lesson.value)return
  emit('open',{...entry(course.value,lesson.value,'guide'),resource,
    bookmark:target==='bookmark',suggested:target==='suggested'})
}
function resume(){
  if(props.data.exam)emit('exam',props.data.exam.bank_id)
  else if(finished.value)emit('history')
  else start(course.value,lesson.value)
}
</script>

<template>
  <section v-if="!course||(!lesson&&!catalog)" class="ui panel launch-empty">
    <div class="blank">
      <GraduationCap/><h1>{{course?'为课程添加第一节课':'建立你的第一门课'}}</h1>
      <p>{{course?'课程目录已保存在本机，可以继续编排。':'可以从本机视频、讲义和题库开始，也可以先试一节示例课。'}}</p>
      <div class="row wrap">
        <button v-if="data.exam" class="primary" @click="emit('exam',data.exam.bank_id)">返回考试</button>
        <button v-if="course" class="primary" @click="emit('edit',course)">编辑课程</button>
        <button v-else class="primary" @click="emit('create')"><Plus/>新建科目</button>
        <button @click="emit('import')"><FolderInput/>导入课程包</button>
      </div>
      <button class="link" @click="emit('examples')">添加 AI 入门和 Java 实践示例<ArrowRight/></button>
      <button v-if="data.subjects.length" class="plain" @click="emit('subjects')">管理已有科目</button>
    </div>
  </section>
  <div v-else class="ui overview" :class="{hideTools:!right}">
    <main class="overview-main">
      <template v-if="!catalog">
        <div class="row between"><h1>今天</h1><button class="compact hide-on-wide" @click="right=!right" title="本节资料"><PanelRight/></button></div>
        <div class="current">
          <div class="kicker">{{data.exam?'进行中的考试':finished?'课程已完成':row?'当前续学':'从这里开始'}}</div>
          <h2 v-if="data.exam">有一场计时考试正在进行</h2>
          <h2 v-else>{{course.title}}　·　第 {{number(unit!)}} 单元 第 {{unit!.lessons.indexOf(lesson)+1}} 节　{{lesson.title}}</h2>
          <button v-if="!data.exam" class="preview" :aria-label="lesson.title" @click="start(course,lesson)">
            <Diagram :lesson="lesson" :elapsed="elapsed"/>
          </button>
          <div class="row resume-line">
            <div class="grow">
              <div v-if="data.exam" class="muted">先回到答题页，已保存的草稿仍然保留。</div>
              <template v-else>
                <div class="row between muted">
                  <span class="numeric">{{elapsed?'上次播放到 '+time(elapsed):row?.tab==='lab'?'实验记录':row?.tab==='notes'?'上次停在笔记':'预计 '+lesson.minutes+' 分钟'}}</span>
                  <span>本单元已完成 {{progress(unit!)}} / {{unit!.lessons.length}} 节</span>
                </div>
                <div class="tiny-progress"><span :style="{width:progress(unit!)/unit!.lessons.length*100+'%'}"></span></div>
              </template>
            </div>
            <button class="primary" @click="resume"><Play/>{{resumeTitle}}</button>
          </div>
        </div>
        <div v-if="upcoming.length" class="upcoming">
          <h3>本单元剩余 {{upcoming.length}} 节</h3>
          <button class="list-row" v-for="x in upcoming" :key="x.id" @click="start(course,x)">
            <small class="serial">{{unit!.lessons.indexOf(x)+1}}.</small><span class="grow">{{x.title}}</span><small>{{x.minutes}} 分钟</small>
          </button>
        </div>
        <div v-else class="row between wrap"><span>{{finished?'这门课已学完':'本单元暂时没有更多小节'}}</span><button @click="emit('select',course)">查看课程目录<ChevronRight/></button></div>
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
        <div class="outline">
          <section v-for="(s,n) in stages" :key="n">
            <button class="plain stage-head" v-if="s.title" :aria-expanded="group===n" @click="group=group===n?-1:n;opened=s.units[0].id">
              <component :is="group===n?ChevronDown:ChevronRight"/>
              <b>第 {{n+1}} 阶段　·　{{s.title}}</b>
              <small>{{s.units.length}} 单元　·　{{s.units.reduce((a,v)=>a+v.lessons.length,0)}} 小节</small>
            </button>
            <template v-if="!s.title||group===n">
              <article v-for="u in s.units" :key="u.id" class="unit-group">
                <button class="plain unit-head" :aria-expanded="opened===u.id" @click="opened=opened===u.id?'':u.id">
                  <b>第 {{number(u)}} 单元　·　{{u.title}}</b><small>{{progress(u)}} / {{u.lessons.length}} 已完成</small>
                </button>
                <template v-if="u.id===opened">
                  <button v-for="(x,k) in u.lessons" :key="x.id" class="list-row outline-item" :class="{active:x.id===lesson?.id}" @click="start(course,x)">
                    <CircleCheck class="accent" v-if="position(data,course,x)?.done"/><Play v-else-if="x.id===lesson?.id"/><i v-else class="dot"></i>
                    <span class="grow">{{k+1}}. {{x.title}}</span>
                    <small v-if="studyTime(position(data,course,x))">{{time(studyTime(position(data,course,x)))}}</small>
                    <small v-else>{{x.minutes}} 分钟</small>
                    <span class="jump-pill" v-if="x.id===lesson?.id">{{row?'继续学习':'开始'}}</span>
                  </button>
                  <button v-if="!u.lessons.length" class="link" @click="emit('edit',course)">添加小节</button>
                </template>
              </article>
            </template>
          </section>
        </div>
      </template>
    </main>
    <aside v-if="lesson&&right" class="overview-tools">
      <section>
        <h3>本节资料</h3>
        <small v-if="catalog">{{lesson.title}}</small>
        <button v-if="guide" class="plain" @click="openResource(guide.id,'suggested')"><FileText/><span>{{guide.kind==='pdf'?'讲义建议读第 '+(guide.page||1)+' 页':guide.title}}</span></button>
        <button v-if="bookmark&&guide" class="plain" @click="openResource(guide.id,'bookmark')"><Bookmark class="accent"/>个人书签 第 {{bookmark}} 页</button>
        <button class="plain" @click="start(course,lesson,'notes')"><NotebookPen/>本节笔记（{{row?.notes.length||0}} 条）</button>
        <button v-if="lesson.questions.length||lesson.bank_ids.length||lesson.question_ids.length" class="plain" @click="start(course,lesson,'quiz')"><BookOpen/>随堂练习</button>
        <button v-if="lesson.lab" class="plain" @click="start(course,lesson,'lab')"><Check/>实验记录</button>
      </section>
      <section v-if="catalog&&lesson.resources.length>1">
        <h3>资料条目</h3>
        <button v-for="r in lesson.resources" :key="r.id" class="plain" @click="openResource(r.id)"><component :is="r.kind==='video'?Play:FileText"/><span>{{r.title}}</span></button>
      </section>
      <section v-if="!catalog">
        <h3>待复习</h3>
        <p v-if="!due.length" class="muted">暂无待复习的随堂题。</p>
        <button class="plain due-row" v-for="x in due.slice(0,4)" :key="x.record.course_id+x.record.lesson_id+x.question_id" @click="emit('open',{course_id:x.record.course_id,lesson_id:x.record.lesson_id,tab:'quiz',question:x.question_id,review:true})">
          <strong>{{x.item.question?.title||x.record.title}}</strong><small>{{x.record.title}}</small>
        </button>
        <button v-if="due.length>4" class="link" @click="emit('history')">全部 {{due.length}} 道</button>
      </section>
      <section v-if="recent.length">
        <h3>其他课程</h3>
        <div class="another" v-for="c in recent" :key="c.id">
          <strong>{{c.title}}</strong>
          <button @click="start(c,firstLesson(data,c))"><span class="grow">{{firstLesson(data,c).title}}</span><span class="accent">{{position(data,c,firstLesson(data,c))?'继续':'开始'}}</span></button>
        </div>
      </section>
      <section v-if="catalog"><button class="plain" @click="emit('create')"><Plus/>新建科目</button><button class="plain" @click="emit('examples')">添加示例课</button></section>
    </aside>
  </div>
</template>

<style scoped>
.launch-empty{display:flex}
.overview{display:flex;flex:1;min-width:0;min-height:0;padding:clamp(20px,2vw,32px) 0 10px}
.overview-main{padding:0 clamp(24px,2.5vw,46px) 30px;min-width:0;flex:1;overflow:auto}
.current{margin:18px 0 22px;display:grid;gap:13px;padding-bottom:22px;border-bottom:1px solid var(--ui-line)}
.current h2{font-size:18px}
.ui .preview,.ui .preview:hover{display:block;padding:0;border:0;width:100%;height:auto;background:none;white-space:normal;text-align:left}
.resume-line{margin-top:3px;gap:19px}
.resume-line .primary{padding:9px 18px}
.tiny-progress{height:5px;background:var(--ui-surface);margin-top:6px;border-radius:8px;overflow:hidden}
.tiny-progress span{display:block;height:100%;background:var(--ui-accent)}
.upcoming h3{margin-bottom:12px}
.upcoming .serial{min-width:25px}
.ui .upcoming button{padding:13px 3px}
.overview-tools{border-left:1px solid var(--ui-line);width:clamp(300px,26vw,400px);padding:0 clamp(17px,2vw,31px) 24px;flex-shrink:0;overflow:auto}
.overview-tools section{padding-bottom:23px;margin-bottom:24px;border-bottom:1px solid var(--ui-line)}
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
.outline .unit-group{padding:0 0 6px 21px}
.outline button.outline-item{padding:11px 12px;font-size:14px;border:1px solid transparent;border-radius:6px}
.outline button.outline-item.active{background:var(--chosen);color:var(--ui-accent);border-color:color-mix(in srgb,var(--ui-accent) 18%,transparent)}
.outline .outline-item .dot{display:block;width:5px;height:5px;background:var(--ui-line);margin:0 6px;border-radius:50%}
.outline .jump-pill{background:var(--ui-accent);color:var(--ui-on-accent);font-size:13px;padding:5px 10px;border-radius:5px;white-space:nowrap}
.ui .course-switch{display:none;margin-top:16px}
.ui .hide-on-wide{display:none}
@media(max-width:1100px){.overview-tools{width:268px}.ui .course-switch{display:block}.overview-main{padding:0 20px 30px}}
@media(max-width:885px){.overview{flex-direction:column;overflow:auto}.overview-main{min-height:max-content;overflow:visible}.overview-tools{border:0;border-top:1px solid var(--ui-line);width:100%;overflow:visible;padding:20px;display:grid;grid-template-columns:repeat(2,1fr);gap:20px}.ui .hide-on-wide{display:flex}}
</style>
