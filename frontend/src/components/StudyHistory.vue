<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight,BookOpen,ChevronDown,History,NotebookPen,Pause,Star} from 'lucide-vue-next'
import {api} from '../api'
import {activeCourses,lessons,reviewList,studyTime,time,type Attempt,type DeskData,type Point,type RecordRow} from '../course'
import {answerText,date,ratings} from '../types'
const props=defineProps<{data:DeskData;start?:string}>()
const emit=defineEmits<{open:[t:Point];backup:[];message:[s:string]}>()
const filter=ref(props.start||'all'),course=ref(''),expanded=ref(''),attempts=ref<Attempt[]>([])
const tabs={all:'全部记录',practice:'小节练习',review:'待复习',notes:'笔记',lab:'实践成果',star:'收藏'}
const visible=computed(()=>activeCourses(props.data))
const name=(r:RecordRow)=>props.data.courses.find(c=>c.id===r.course_id)?.title||'原课程'
const enabled=(r:RecordRow)=>lessons(visible.value.find(c=>c.id===r.course_id)).some(v=>v.id===r.lesson_id)
const id=(r:RecordRow)=>r.course_id+'/'+r.lesson_id
const review=computed(()=>reviewList(props.data))
const rows=computed(()=>props.data.records.filter(r=>{
  if(course.value&&r.course_id!==course.value)return false
  switch(filter.value){
    case 'lab':return !!r.lab
    case 'notes':return r.notes.length||r.note_draft
    case 'star':return r.starred
    case 'practice':return Object.keys(r.practice||{}).length
    case 'review':return review.value.some(x=>x.record===r)
    default:return true
  }
}))
const grading=(a:Attempt)=>a.correct===true?'答对':a.correct===false?'答错':a.mastery?ratings[a.mastery]:'待自评'
async function expand(r:RecordRow){
  const match=id(r)
  if(expanded.value===match){expanded.value='';return}
  expanded.value=match;attempts.value=[]
  try{
    const data=await api<Attempt[]>('/lesson-practice/history?'+new URLSearchParams({course_id:r.course_id,lesson_id:r.lesson_id}))
    if(expanded.value===match)attempts.value=data
  }catch(e){emit('message',String(e))}
}
</script>
<template>
  <main class="ui panel history">
    <div class="row between wrap"><h1>学习记录</h1><button class="link" @click="emit('backup')">备份与恢复<ArrowRight/></button></div>
    <div class="row wrap tabs">
      <div class="switcher grow"><button v-for="(v,k) in tabs" :key="k" :class="{active:filter===k}" @click="filter=k">{{v}}{{k==='review'&&review.length?' '+review.length:''}}</button></div>
      <select aria-label="筛选课程" v-model="course"><option value="">全部课程</option><option v-for="c in data.courses" :value="c.id" :key="c.id">{{c.title}}</option></select>
    </div>
    <div v-if="!rows.length" class="blank">
      <History/><h3>{{filter==='review'?'暂时没有需要复习的小节题':'还没有相关记录'}}</h3>
      <p>学到哪里、能否独立作答、有没有完成实验，分别记录在这里。</p>
    </div>
    <section v-for="(r,index) in rows" :key="id(r)">
      <h4 v-if="!index||date(r.updated_at,'date')!==date(rows[index-1].updated_at,'date')">{{date(r.updated_at,'date')}}</h4>
      <div class="row line">
        <small>{{date(r.updated_at,'compact').slice(11)}}</small>
        <button class="grow plain row" :aria-expanded="expanded===id(r)" @click="expand(r)">
          <Star v-if="r.starred" class="accent"/><span class="clip">{{name(r)}}　 / 　{{r.title}}</span><ChevronDown/>
        </button>
        <small v-if="studyTime(r)" class="numeric">{{time(studyTime(r))}}</small>
        <small>{{r.done?'已学完':'学习中'}}</small>
        <button class="link" v-if="enabled(r)" @click="emit('open',{course_id:r.course_id,lesson_id:r.lesson_id,tab:filter==='lab'?'lab':filter==='notes'?'notes':undefined})">回到课程<ArrowRight/></button>
        <small v-else>课程已调整或归档</small>
      </div>
      <div v-if="expanded===id(r)||!['all','star'].includes(filter)" class="stack detail">
        <template v-if="filter==='notes'||expanded===id(r)">
          <div v-if="r.note_draft" class="explanation"><small>草稿　</small>{{r.note_draft}}</div>
          <div v-for="note in r.notes" :key="note.id" class="entry">
            <button class="link" :disabled="!enabled(r)" @click="emit('open',{course_id:r.course_id,lesson_id:r.lesson_id,note:note.id})"><NotebookPen/>{{note.resource_id?time(note.seconds):'本节笔记'}} {{note.handout_id?' · 第 '+note.page+' 页':''}}</button>
            <p class="explanation">{{note.body}}</p>
          </div>
        </template>
        <template v-if="filter==='practice'||filter==='review'||expanded===id(r)">
          <div class="row" v-for="(a,key) in r.practice" :key="key" v-show="filter!=='review'||a.review">
            <span class="clip grow">{{a.question?.title||'随堂练习'}}</span>
            <small>{{a.submitted?grading(a):a.answer?'有草稿':'待作答'}}</small>
            <button class="link" :disabled="!enabled(r)" @click="emit('open',{course_id:r.course_id,lesson_id:r.lesson_id,tab:'quiz',question:String(key)})">{{a.review?'去复习':'查看题目'}}</button>
          </div>
        </template>
        <div v-if="r.lab&&(filter==='lab'||expanded===id(r))" class="entry">
          <strong>实验{{r.lab.completed?'已完成':'进行中'}}</strong>
          <p class="explanation">{{r.lab.result}}</p><small>复盘　{{r.lab.reflection||'尚未填写'}}</small>
        </div>
        <template v-if="expanded===id(r)">
          <h4 v-if="attempts.length">历次作答</h4>
          <div v-for="a in attempts" :key="a.id" class="entry stack">
            <small>{{date(a.created_at||'')}}　{{grading(a)}}</small>
            <strong>{{a.question?.title}}</strong>
            <p v-if="a.answer&&a.question" class="explanation">{{answerText(a.question,a.answer)}}</p>
          </div>
          <p v-if="!r.notes.length&&!r.lab&&!attempts.length&&!r.note_draft" class="muted">暂时只有学习位置记录。</p>
        </template>
      </div>
    </section>
  </main>
</template>
<style scoped>
.history .tabs{padding-block:16px;border-bottom:1px solid var(--ui-line)}
.history .tabs select{width:min(210px,100%)}
.history section>h4{margin:22px 0 5px}
.history .line{border-bottom:1px solid var(--ui-line);min-height:56px;gap:16px}
.history .line button.grow{justify-content:flex-start;flex-shrink:1;gap:10px}
.history .line small{flex:none}
.history .detail{padding:18px 24px;background:var(--ui-surface)}
.history .entry{padding:5px 0 8px;overflow-wrap:anywhere}
</style>
