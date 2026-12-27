<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {ArrowRight,ArrowUpRight,ChevronDown,ChevronUp} from 'lucide-vue-next'
import DailyJourney from './DailyJourney.vue'
import DailyProfileChanges from './DailyProfileChanges.vue'
import {dimensions,domains,reflections,recallLabels,target,type DailyIndex,type DailyItem,type ShelfFilters,type DailyTarget} from '../daily'
import {profileCourses,profileRange,profileRecords,profileSubjects} from '../dailyProfile'
import type {DeskData,Point} from '../course'
import {date} from '../types'

const props=defineProps<{data:DeskData;index:DailyIndex;filters:ShelfFilters}>()
const emit=defineEmits<{article:[entry:DailyTarget];open:[point:Point];browse:[field:string]}>()
const range=computed(()=>profileRange(props.index.today,props.filters.profileDays))
const recent=computed(()=>props.index.items.filter(i=>i.opened&&range.value.includes(i.updatedAt))
  .sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt)||b.date.localeCompare(a.date)))
const courses=computed(()=>profileCourses(props.data))
const subjects=computed(()=>profileSubjects(recent.value,courses.value,range.value))
const records=computed(()=>profileRecords(props.index.items,courses.value,range.value))
const subjectLimit=ref(props.filters.profileReturn?.subjectLimit??3),recordLimit=ref(props.filters.profileReturn?.recordLimit??4)
const detail=ref<HTMLElement>()
function openRecord(row:ReturnType<typeof profileRecords>[number]){
  props.filters.profileReturn={record:row.id,recordLimit:recordLimit.value,subjectLimit:subjectLimit.value}
  if(row.entry)emit('article',row.entry)
  else if(row.point){
    props.filters.returnTop=detail.value?.closest<HTMLElement>('.panel')?.scrollTop
    emit('open',row.point)
  }
}
function changeRange(days:number){
  props.filters.profileDays=days;subjectLimit.value=3;recordLimit.value=4
  resetFilter()
}
const coverage=computed(()=>{
  const counts=new Map<string,number>()
  for(const item of recent.value){
    if(!item.available)continue
    const name=domains[item.domain]||item.disciplines[0]||item.fields.split('×')[0].trim()
    if(name)counts.set(name,1+(counts.get(name)||0))
  }
  return Array.from(counts.entries()).sort((a,b)=>b[1]-a[1])
})
const unvisited=computed(()=>Object.entries(domains).filter(([k])=>!recent.value.some(i=>i.domain===k)).map(([,v])=>v))
const hasDomains=computed(()=>recent.value.some(i=>!!domains[i.domain]))
const view=computed(()=>props.filters.profileView)
const views={recent:'最近接触',independent:'独立首答正确',help:'用过提示或解析',mechanism:'机制待回看',transfer:'迁移待回看',boundary:'边界待回看',interest:'疑问与深入',inquiries:'关联个人问题',notes:'个人笔记',reviewed:'已回忆',links:'知识关联'}
const key=(item:DailyItem)=>item.date+'-'+item.issue
const expanded=(item:DailyItem)=>props.filters.profileEntry===key(item)
function toggle(item:DailyItem){props.filters.profileEntry=expanded(item)?'':key(item)}
function resetFilter(){props.filters.profileEntry='';props.filters.profileLimit=12}
const isWeak=(item:DailyItem,i:number)=>{
  const e=item.evidence[i]
  return e&&range.value.includes(e.lastAt)&&(e.first==='wrong'||e.correct===false||e.attempts>1||e.hints||e.revealed||e.skipped||item.judgments[i]==='暂时不会')
}
const items=computed(()=>recent.value.filter(item=>{
  switch(view.value){
    case 'independent':return item.evidence.some(e=>range.value.includes(e.lastAt)&&e.first==='correct')
    case 'help':return item.evidence.some(e=>range.value.includes(e.lastAt)&&(e.hints||e.revealed))
    case 'mechanism':return isWeak(item,0)
    case 'transfer':return isWeak(item,1)
    case 'boundary':return isWeak(item,2)
    case 'interest':return ['deeper','unsure'].includes(item.reflection)
    case 'inquiries':return item.inquiryCount
    case 'notes':return item.noted||item.clipCount
    case 'reviewed':return item.review?.count
    case 'links':return item.related?.length
    default:return true
  }
}))
const topics=['mechanism','transfer','boundary']
const revisit=computed(()=>topics.map((key,i)=>({key,label:dimensions[i],count:recent.value.filter(item=>isWeak(item,i)).length})).filter(t=>t.count))
function seeTopic(key:string){
  props.filters.profileView=key;resetFilter()
  void nextTick(()=>{detail.value?.scrollIntoView({block:'start'});detail.value?.focus({preventScroll:true})})
}
const recentLesson=(id:string)=>{
  const group=courses.value.find(c=>c.course.id===id)
  return group?.rows.find(r=>group.available.has(r.lesson_id))
}
function returnToCourse(id:string){
  const record=recentLesson(id)
  if(record)emit('open',{course_id:id,lesson_id:record.lesson_id})
}
function status(item:DailyItem,i:number){
  const e=item.evidence[i],details=[]
  if(e.first==='previous')details.push('恢复前已接触')
  if(e.first==='wrong')details.push('独立首答有误')
  if(e.hints)details.push(e.hints+' 级提示')
  if(e.revealed)details.push('已看解析')
  if(e.attempts>1)details.push(e.attempts+' 次提交')
  if(item.judgments[i]&&!details.includes(item.judgments[i]))details.push(item.judgments[i])
  return details.join(' · ')
}
</script>
<template>
  <div class="profile-body">
    <header class="profile-heading">
      <div>
        <h1>个人认知档案</h1>
        <p>回顾阅读、练习和问题修订中留下的记录</p>
      </div>
      <div class="profile-period" role="group" aria-label="统计周期">
        <button class="plain" :aria-pressed="filters.profileDays===30" @click="changeRange(30)">近 30 天</button>
        <button class="plain" :aria-pressed="filters.profileDays===-1" title="每年 3 月和 9 月起算" @click="changeRange(-1)">本学期</button>
        <select aria-label="文章记录更新时间" title="更多时间范围" :class="{other:![30,-1].includes(filters.profileDays)}"
          :value="filters.profileDays" @change="changeRange(Number(($event.target as HTMLSelectElement).value))">
          <option :value="0">全部时间</option>
          <option v-for="n in [7,30,90]" :key="n" :value="n">近 {{n}} 天</option>
          <option :value="-1">本学期</option>
        </select>
      </div>
    </header>
    <section class="profile-section">
      <div class="section-heading">
        <h2>近期接触的学科</h2>
        <div class="row wrap">
          <small>{{range.start?'统计周期　'+range.start+' 至 '+range.today:'全部时间，含未标明日期的旧记录'}}</small>
          <button v-if="subjects.length>subjectLimit" class="link subject-more" @click="subjectLimit+=6">更多学科<ChevronDown/></button>
        </div>
      </div>
      <div v-if="subjects.length" class="profile-subjects">
        <button v-for="(card,i) in subjects.slice(0,subjectLimit)" :key="card.id" class="subject-card"
          :disabled="!card.field&&!card.point" :title="card.field?'浏览该学科的文章':card.point?'回到最近学习的小节':'课程已调整或归档'"
          @click="card.field?emit('browse',card.field):card.point&&emit('open',card.point)">
          <small>{{String(i+1).padStart(2,'0')}} · {{card.category}}</small>
          <strong>{{card.title}}</strong>
          <span class="subject-facts">
            <span v-for="metric in card.metrics" :key="metric.label"><small>{{metric.label}}</small><b>{{metric.value}}</b></span>
          </span>
        </button>
      </div>
      <p v-else class="profile-placeholder muted">
        {{range.start?'这段时间没有可归类的学习记录。':'读过文章或学过课程后，这里会按学科整理记录。'}}
        <button v-if="range.start" class="link" @click="changeRange(0)">查看全部时间<ArrowRight/></button>
        <button v-else class="link" @click="emit('browse','')">浏览每日阅读<ArrowRight/></button>
      </p>
    </section>
    <section class="profile-section">
      <div class="section-heading">
        <h2>独立完成与提示记录</h2>
        <small v-if="records.length">每题保留最近记录，按时间倒序</small>
      </div>
      <table v-if="records.length" class="profile-records" aria-label="独立完成与提示记录">
        <thead><tr><th scope="col">题目 / 任务名称</th><th scope="col">完成方式</th><th scope="col">对应文章与题目链接</th></tr></thead>
        <tbody>
          <tr v-for="row in records.slice(0,recordLimit)" :key="row.id">
            <td :title="row.stamp?date(new Date(row.stamp).toISOString()):'时间不详'">{{row.title}}</td>
            <td><span :class="['method',row.tone]">{{row.method}}</span></td>
            <td>
              <button v-if="row.entry||row.point" class="link" :data-record="row.id" @click="openRecord(row)">
                <span>{{row.link}}</span><ArrowUpRight/>
              </button>
              <small v-else>{{row.link}} · 原题暂不可用</small>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="profile-placeholder muted">阅读检验和随堂练习会分别保留作答与求助记录。未提交的草稿不会计入。</p>
      <button v-if="records.length>recordLimit" class="link more" @click="recordLimit+=12">更多作答记录<ChevronDown/></button>
    </section>
    <section class="profile-section">
      <div class="section-heading">
        <h2>薄弱知识与理解变化</h2>
        <small>本期更新的未归档问题 · 对照最初的想法和当前解释</small>
      </div>
      <DailyProfileChanges :from="range.start" :today="index.today" :generation="data.generation"/>
      <div v-if="revisit.length" class="row wrap revisit">
        <small>曾答错、重试、求助或跳过的阅读题</small>
        <button v-for="topic in revisit" :key="topic.key" class="link" @click="seeTopic(topic.key)">{{topic.label}} · {{topic.count}} 篇<ArrowRight/></button>
      </div>
    </section>
    <div class="profile-details" ref="detail" tabindex="-1">
    <section>
      <div class="row between wrap">
        <h2>学过的主题与证据</h2>
        <select aria-label="按学习证据查看" v-model="filters.profileView" @change="resetFilter">
          <option v-for="(label,k) in views" :key="k" :value="k">{{label}}</option>
        </select>
      </div>
      <p class="muted">只统计实际打开的文章。阅读、独立首答、求助与个人自评分别记录。</p>
      <p v-if="!items.length" class="empty-profile">{{filters.profileDays?'这段时间没有符合条件的文章记录。':recent.length?'还没有这类记录。':'打开过的文章会出现在这里。'}}<button class="link" @click="emit('browse','')">浏览每日阅读<ArrowRight/></button></p>
      <article v-for="item in items.slice(0,filters.profileLimit)" :key="key(item)" :data-id="item.issue" :data-date="item.date">
        <small>{{item.updatedAt?date(item.updatedAt,'date')+' 更新':'归档于 '+item.date}} · 第 {{item.issue}} 篇 · {{item.read?'已读':item.percent?'读到 '+item.percent+'%':'已打开'}}{{item.reflection?' · 自评「'+reflections[item.reflection]+'」':''}}</small>
        <button class="plain profile-title" :disabled="!item.available" @click="emit('article',target(item,'read'))">{{item.title}}<ArrowRight/></button>
        <p v-if="item.principle">{{item.principle}}</p>
        <small v-if="!item.ready">{{item.available?'题解暂不可用':'原文暂不可用，记录已保留'}}</small>
        <small v-else-if="!item.started">尚未检验</small>
        <div v-if="item.started&&item.evidence.length" class="evidence">
          <button v-for="(e,i) in item.evidence" :key="i" class="plain" :disabled="!item.ready" @click="emit('article',{...target(item,'quiz'),question:i,locate:{question:i+1,version:item.version,quote:e.title}})">
            <strong>{{dimensions[i]}}</strong><span>{{status(item,i)}}</span>
          </button>
        </div>
        <button v-if="item.noted||item.clipCount" class="link" :disabled="!item.available" @click="emit('article',{...target(item,'read'),panel:'notes'})">随手记与摘录{{item.clipCount?' · '+item.clipCount+' 条摘录':''}}</button>
        <p v-if="item.note" class="muted note-preview">{{item.note}}</p>
        <p v-if="item.review?.result" class="muted">最近回忆于 {{item.review.last}} · 自评{{recallLabels[item.review.result]}} · 共 {{item.review.count}} 天</p>
        <button v-if="item.recall&&item.review?.due" class="link" @click="emit('article',target(item,'recall'))">{{item.review.due<=index.today?'试着回忆':'下次建议 '+item.review.due}}<ArrowRight/></button>
        <div v-if="view==='links'" v-for="r in item.related" :key="r.issue" class="linked">
          <button class="link" @click="emit('article',target({...item,date:r.date,issue:r.issue},'read'))">第 {{r.issue}} 篇 · {{r.title}}</button><p>{{r.text}}</p>
        </div>
        <button v-if="item.available||item.inquiryCount" class="link journey-toggle" :aria-expanded="expanded(item)" @click="toggle(item)">
          <component :is="expanded(item)?ChevronUp:ChevronDown"/>{{expanded(item)?'收起记录':'当时我是怎么想的'}}{{item.inquiryCount?' · '+item.inquiryCount+' 个问题':''}}
        </button>
        <DailyJourney v-if="expanded(item)" :item="item" :generation="data.generation" @article="entry=>emit('article',entry)"/>
      </article>
      <button v-if="items.length>filters.profileLimit" class="link" @click="filters.profileLimit+=12">显示更多</button>
    </section>
    <aside>
      <h3>领域分布</h3>
      <p class="muted">篇数只代表接触过的文章。旧文按第一学科归类。点击领域可继续找文章。</p>
      <button v-for="[name,count] in coverage" :key="name" class="plain distribution" @click="emit('browse',name)">
        <span>{{name}}</span><b>{{count}} 篇</b><i :style="{width:100*count/coverage[0][1]+'%'}"/>
      </button>
      <details v-if="hasDomains&&unvisited.length"><summary>{{filters.profileDays?'期间没有更新记录的领域':'新分类中还没打开过的领域'}}</summary><p class="muted">{{unvisited.join('、')}}。旧文不补猜一级领域。</p></details>
      <p v-if="!coverage.length" class="muted">尚无可统计的学科。</p>
      <h3 class="course-section">系统课程 · 全部时间</h3>
      <p v-if="!courses.length" class="muted">还没有课程学习记录。</p>
      <button v-for="{course,rows} in courses" :key="course.id" class="list-row course-entry" :disabled="!recentLesson(course.id)" @click="returnToCourse(course.id)">
        <b>{{course.title}}</b><small>有记录 {{rows.length}} 节 · 标为完成 {{rows.filter(r=>r.done).length}} 节</small>
      </button>
    </aside>
    </div>
  </div>
</template>
<style scoped>
.profile-body{overflow-wrap:anywhere;min-width:0}
.profile-body select{width:auto}
.profile-body button{white-space:normal;text-align:left}
.profile-heading,.section-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:10px 20px;flex-wrap:wrap}
.profile-heading{border-bottom:1px solid var(--ui-line);padding-bottom:24px}
.profile-heading h1{font-size:clamp(24px,3.2cqw,30px);font-weight:700}
.profile-heading p{font-size:14px;margin-top:5px;color:var(--ui-muted)}
.profile-period{display:flex;align-items:center;flex-wrap:wrap;background:var(--nav-bg);border:1px solid var(--ui-line);border-radius:6px;padding:2px}
.profile-period .plain,.profile-period select{background:none;border:1px solid transparent;padding:5px 12px;color:var(--ui-muted);font-size:13px;border-radius:5px}
.profile-period .plain[aria-pressed=true],.profile-period select.other{background:var(--paper);color:var(--brand-ink)}
.profile-period select:not(.other){width:26px;padding-inline:3px;cursor:pointer;text-indent:28px}
.profile-period option{color:var(--ui-ink);background:var(--ui-control);text-indent:0}
.profile-section{margin-top:38px}
.profile-heading+.profile-section{margin-top:30px}
.section-heading{margin-bottom:18px;align-items:baseline}
.section-heading h2{font-size:18px;font-weight:650}
.section-heading small,.section-heading .subject-more{font-size:12px}
.section-heading .subject-more{padding:0;gap:3px}
.profile-subjects{display:grid;gap:clamp(14px,2.3cqw,24px);grid-template-columns:repeat(auto-fit,minmax(min(100%,max(28%,244px)),1fr))}
.profile-subjects .subject-card{display:flex;flex-direction:column;align-items:stretch;gap:6px;justify-content:flex-start;width:100%;background:var(--paper);border:1px solid var(--ui-line);border-radius:6px;padding:clamp(14px,2cqw,20px);min-height:165px}
.profile-subjects .subject-card:disabled{opacity:1}
.profile-subjects .subject-card:not(:disabled):hover{border-color:var(--ui-accent);background:var(--paper)}
.subject-card>small{color:var(--copper);font-size:12px;letter-spacing:.025em}
.subject-card>strong{font-size:17px;line-height:1.55;margin-bottom:13px}
.subject-facts{margin-top:auto;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;border-top:1px solid var(--ui-line);padding-top:13px}
.subject-facts small{display:block;font-size:12px}
.subject-facts b{font-size:16px;display:block;margin-top:2px;font-variant-numeric:tabular-nums}
.subject-facts>span:last-child b{color:var(--ui-accent)}
.profile-records{width:100%;table-layout:fixed;background:var(--paper);border:1px solid var(--ui-line);border-collapse:separate;border-spacing:0;border-radius:6px;overflow:hidden}
.profile-records th,.profile-records td{text-align:left;white-space:normal;padding:10px clamp(12px,2cqw,20px);overflow-wrap:anywhere;line-height:1.65;border:0}
.profile-records th{background:var(--ui-page);color:var(--ui-muted);height:42px;font-size:12px;font-weight:600}
.profile-records th:first-child{width:39%}
.profile-records th:nth-child(2){width:24%}
.profile-records td{height:49px;border-top:1px solid var(--ui-line);font-size:14px}
.profile-records .link{justify-content:flex-start;padding:2px 0;gap:4px;max-width:100%}
.profile-records .link span{min-width:0}
.profile-records .method{display:flex;align-items:baseline;gap:6px;color:var(--brand-ink)}
.profile-records .method::before{content:'';background:currentColor;border-radius:50%;height:6px;width:6px;flex:none;align-self:center}
.profile-records .assisted{color:var(--copper)}
.profile-records .independent{color:var(--pine)}
.profile-body .more{margin-top:9px}
.profile-body .profile-placeholder{padding:18px 20px;background:var(--paper);border:1px solid var(--ui-line);border-radius:6px}
.profile-body .revisit{margin-top:14px}
.profile-details{display:grid;grid-template-columns:minmax(0,1fr) clamp(230px,23vw,330px);gap:clamp(28px,4vw,64px);border-top:1px solid var(--ui-line);margin-top:38px;padding-top:26px;outline:none}
.profile-details p{margin:8px 0;line-height:1.85}
.profile-details article{margin-top:20px;border-top:1px solid var(--ui-line);padding-top:18px}
.profile-details h2,.profile-details h3,.profile-body .profile-title{font-family:var(--folio-serif,Georgia,"SimSun",serif)}
.profile-body .profile-title{display:flex;justify-content:space-between;width:100%;font-size:21px;font-weight:700;line-height:1.55;margin:5px 0;padding:4px 0}
.profile-body .journey-toggle{display:flex;margin-top:12px}
.profile-body article>p:not(.muted){font-size:15px}
.profile-body .empty-profile{margin-top:28px}
.evidence{display:grid;grid-template-columns:repeat(3,1fr);background:var(--ui-surface);padding:7px;border-radius:5px;margin:12px 0}
.evidence button,.profile-body .course-entry{display:flex;flex-direction:column;align-items:flex-start;gap:4px;justify-content:start}
.evidence button span{color:var(--ui-muted);font-size:13px}
.evidence button:disabled{opacity:1;color:var(--ui-muted)}
.profile-body .distribution{display:flex;justify-content:space-between;width:100%;margin:12px 0;position:relative;padding:7px 0 10px}
.distribution i{position:absolute;inset:auto auto 0 0;height:3px;background:var(--ui-accent)}
.distribution b{white-space:nowrap;font-variant-numeric:tabular-nums}
.course-section{margin-top:30px}
.profile-body summary{cursor:pointer;color:var(--ui-muted)}
.profile-body .note-preview{white-space:pre-wrap}
.profile-body .linked{padding-left:13px;border-left:2px solid var(--ui-line)}
@container daily (max-width:810px){
  .profile-details{display:flex;flex-direction:column}
  .profile-subjects .subject-card{min-height:142px}
  .profile-records th:first-child{width:36%}
  .profile-records th:nth-child(2){width:26%}
  .profile-records th,.profile-records td{padding-inline:11px}
}
@container daily (max-width:620px){
  .profile-section,.profile-heading+.profile-section{margin-top:25px}
  .profile-records,.profile-records tbody{display:block}
  .profile-records thead{position:absolute;width:1px;height:1px;clip-path:inset(50%);overflow:hidden}
  .profile-records tr{display:grid;gap:6px;padding:14px 16px}
  .profile-records tr+tr{border-top:1px solid var(--ui-line)}
  .profile-records td{display:block;height:auto;border:0;padding:0}
  .profile-records td:first-child{font-weight:600}
  .evidence{grid-template-columns:1fr}
  .evidence button{flex-direction:row;gap:12px}
}
</style>
