<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,reactive,ref,shallowRef,watch} from 'vue'
import {ChevronLeft,ChevronRight,CircleHelp,List,NotebookPen,Pin,Plus,Rows3,Search,SlidersHorizontal,SquarePen} from 'lucide-vue-next'
import {type DeskData} from '../course'
import {
  captureInquiry,inquiryBack,inquiryDate,inquiryError,inquiryGeneration,inquiryListState,inquiryPosition,
  inquiryReady,inquiryStates,inquiryUpdates,inquiryViews,listInquiries,openInquiry,openInquiryClues,sourceKinds,sourcePlace,
  type InquiryMode,type InquirySummary
} from '../inquiry'
import InquiryDetail from './InquiryDetail.vue'

const props=defineProps<{data:DeskData;initialId?:string;mode?:InquiryMode}>()
const initial=inquiryListState.value
const tabs={recent:'最近在想什么',clues:'有新线索',all:'全部'}
const defaults={view:'all',q:'',source:'',courseId:'',status:'',domain:'',issue:'',evidence:'',fromDay:'',toDay:'',sort:'recent'}
const filters=reactive({...defaults,...initial?.filters} as typeof defaults)
const compact=ref(initial?.compact||false),advanced=ref(initial?.advanced||false),page=ref(initial?.page||1)
const showSummaries=ref(false)
const selected=ref(initial?.selected||''),list=ref<HTMLElement>(),search=ref<HTMLInputElement>()
const rows=shallowRef<InquirySummary[]>([]),loading=ref(false),error=ref(''),total=ref(0)
const pageSize=computed(()=>compact.value?60:32)
const pages=computed(()=>Math.max(1,Math.ceil(total.value/pageSize.value)))
const hasFilters=computed(()=>Object.entries(filters).some(([key,value])=>value!==defaults[key as keyof typeof defaults]))
const valid=computed(()=>!filters.fromDay||!filters.toDay||filters.fromDay<=filters.toDay)
const currentId=computed(()=>props.mode==='list'?'':props.initialId||'')
let timer:ReturnType<typeof setTimeout>,request:AbortController|undefined,restore=initial?.scroll||0,restoreFocus=!!initial?.selected
function remember(){
  if(currentId.value||!inquiryReady.value)return
  inquiryListState.value={filters:{...filters},scroll:list.value?.scrollTop||0,page:page.value,
    compact:compact.value,advanced:advanced.value,selected:selected.value}
}
function open(row:InquirySummary,mode:InquiryMode|'clues'='detail'){
  showSummaries.value=false
  selected.value=row.id;inquiryBack.value=[];inquiryPosition.value=undefined;remember()
  if(mode==='clues')openInquiryClues(row.id)
  else openInquiry(row.id,mode)
}
function matchText(row:InquirySummary){
  return !loading.value&&filters.q.trim()&&row.snippet!==row.title?row.snippet:''
}
function create(){
  captureInquiry(undefined,'new',{onSaved:row=>open(row)})
}
function reset(){
  Object.assign(filters,defaults);page.value=1
}
function load(debounce=false){
  request?.abort();clearTimeout(timer)
  if(!inquiryReady.value||currentId.value||!valid.value){rows.value=[];loading.value=false;total.value=0;return}
  const controller=request=new AbortController()
  loading.value=true;error.value=''
  timer=setTimeout(async()=>{
    try{
      const args={...filters,q:filters.q.trim(),domain:filters.domain.trim(),issue:filters.issue.trim(),
        limit:pageSize.value,offset:(page.value-1)*pageSize.value}
      const result=await listInquiries(args,controller.signal)
      if(controller.signal.aborted)return
      rows.value=result.items;total.value=result.total
      if(page.value>pages.value){page.value=pages.value;return}
      await nextTick()
      if(list.value){
        list.value.scrollTop=restore
        if(selected.value&&restoreFocus&&(!document.activeElement||document.activeElement===document.body)){
          const match=Array.from(list.value.querySelectorAll<HTMLButtonElement>('[data-inquiry]')).find(button=>button.dataset.inquiry===selected.value)
          match?.focus({preventScroll:true})
        }
      }
      restore=0;restoreFocus=false
    }catch(e){if(!controller.signal.aborted)error.value=inquiryError(e)}
    finally{if(!controller.signal.aborted)loading.value=false}
  },debounce?190:0)
}
watch([currentId,inquiryReady,inquiryGeneration,inquiryUpdates],()=>load(),{immediate:true})
watch(filters,()=>{showSummaries.value=false;page.value=1;restore=0;restoreFocus=false;load(true)},{deep:true})
watch(page,()=>load())
watch(compact,()=>{showSummaries.value=false;page.value=1;load()})
function keys(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  if(event.ctrlKey&&event.key.toLowerCase()==='f'){event.preventDefault();search.value?.focus();search.value?.select()}
  if(event.key==='Escape'&&event.target===search.value)filters.q=''
}
onBeforeUnmount(()=>{request?.abort();clearTimeout(timer);remember()})
</script>
<template>
  <main v-if="!inquiryReady" class="ui iq blank"><CircleHelp/><h2>个人问题暂时收起</h2>
    <p>请等待本机资料库就绪。计时考试期间，个人问题和证据会保持隐藏。</p>
  </main>
  <InquiryDetail v-else-if="currentId" :key="currentId" :id="currentId" :mode="mode||'detail'"/>
  <main v-else ref="list" class="ui iq iq-desk inquiry-page" @keydown="keys">
    <div class="iq-directory">
      <header>
        <h1>我的问题</h1>
        <p class="iq-subtle">记下阅读与思考中悬而未决的疑问，遇到新证据时再回来修订。</p>
      </header>
      <div class="iq-line iq-filter-bar">
        <nav aria-label="问题视图" class="switcher">
          <button v-for="(label,key) in tabs" :key="key" :class="{active:filters.view===key}"
            :aria-pressed="filters.view===key" @click="filters.view=key">{{label}}</button>
        </nav>
        <div class="iq-controls">
          <div class="iq-search">
            <Search/><input ref="search" type="search" v-model="filters.q" maxlength="1000" aria-label="搜索我的问题" placeholder="搜索问题、解释或证据">
          </div>
          <button class="plain" :class="{active:advanced}" :aria-expanded="advanced" aria-label="筛选" title="筛选与排序" @click="advanced=!advanced"><SlidersHorizontal/></button>
          <button class="plain" :title="compact?'普通列表':'紧凑列表'" :aria-label="compact?'普通列表':'紧凑列表'" @click="compact=!compact">
            <Rows3 v-if="compact"/><List v-else/>
          </button>
          <button v-if="!compact&&!filters.q.trim()&&rows.length" class="link" :aria-pressed="showSummaries" @click="showSummaries=!showSummaries">{{showSummaries?'收起摘要':'显示摘要'}}</button>
          <button class="link" @click="create"><SquarePen/>记录一个问题</button>
        </div>
      </div>
      <section v-if="advanced" class="iq-filters">
        <label>问题视图<select v-model="filters.view"><option v-for="(name,key) in inquiryViews" :key="key" :value="key">{{name}}</option></select></label>
        <label>来源<select v-model="filters.source"><option value="">所有来源</option><option v-for="(name,key) in sourceKinds" :key="key" :value="key">{{name}}</option></select></label>
        <label>所属课程<select v-model="filters.courseId"><option value="">全部课程</option><option v-for="course in data.courses" :key="course.id" :value="course.id">{{course.title}}</option></select></label>
        <label>理解状态<select v-model="filters.status"><option value="">全部状态</option><option v-for="(name,key) in inquiryStates" :key="key" :value="key">{{name}}</option></select></label>
        <label>证据<select v-model="filters.evidence"><option value="">不限</option><option value="true">有证据</option><option value="false">还没有证据</option></select></label>
        <label>学科<input v-model="filters.domain" maxlength="120" placeholder="如统计学"></label>
        <label>文章篇号<input v-model="filters.issue" inputmode="numeric" maxlength="6" placeholder="如 003"></label>
        <label>更新起日<input type="date" v-model="filters.fromDay"></label><label>更新止日<input type="date" v-model="filters.toDay"></label>
        <label>排序<select v-model="filters.sort"><option value="recent">最近更新在前</option><option value="oldest">最早更新在前</option></select></label>
      </section>
      <div v-if="hasFilters&&(advanced||rows.length)" class="iq-line iq-summary" role="status">
        <span>{{inquiryViews[filters.view as keyof typeof inquiryViews]}} · {{loading?'正在查找…':total+' 个问题'}}</span>
        <button class="link" @click="reset">清除筛选</button>
      </div>
      <div v-if="!valid" class="error-text" role="alert">起始日期应早于或等于结束日期。</div>
      <div v-else-if="error" class="iq-row iq-hint" role="alert"><span class="error-text">{{error}}</span><button @click="load()">重新读取</button></div>
      <div v-else-if="!rows.length&&!loading" class="blank iq-zero">
        <NotebookPen/>
        <h2>{{hasFilters?'没有匹配的问题':'有什么想弄明白的？'}}</h2>
        <p>{{hasFilters?'可以换一个关键词，或清除筛选条件。':'先写下一句话。以后遇到有用的段落、课堂讲解或反例，再把它们放到一起看。'}}</p>
        <button v-if="hasFilters" @click="reset">清除筛选</button>
        <button v-else class="primary" @click="create"><Plus/>记下第一个问题</button>
      </div>
      <section v-else class="iq-list" :class="{dense:compact}" :aria-busy="loading">
        <article v-for="row in rows" :key="row.id" class="iq-row-item">
          <section>
            <h2><button class="iq-inline" :data-inquiry="row.id" @click="open(row)">{{row.title}}</button></h2>
            <p v-if="matchText(row)" class="iq-overflow iq-thought"><b>相关内容</b>　{{matchText(row)}}</p>
            <p v-else-if="showSummaries&&(row.current||row.initial||row.draft||row.next)" class="iq-overflow iq-thought">
              <b>{{row.draft?'草稿':row.current||row.initial?'上一次想法':'下次留话'}}</b>　{{row.draft||row.current||row.initial||row.next}}
            </p>
            <div class="iq-row iq-metadata">
              <span v-if="row.pinned" class="iq-brass"><Pin/>置顶</span>
              <span v-if="!compact" class="iq-origin iq-overflow">{{row.source?'来源　':''}}{{sourcePlace(row.source)}}</span>
              <span>{{inquiryDate(row.updatedAt)}}</span>
              <span>{{row.archived?'已归档':row.paused?'暂时放下':inquiryStates[row.status]}}</span>
              <span v-if="row.draft&&!showSummaries" class="iq-brass">有草稿</span>
            </div>
          </section>
          <div class="iq-entry-actions">
            <span v-if="row.evidenceCount">{{row.evidenceCount}} 条证据</span>
            <button v-if="row.clueCount" class="iq-inline" @click="open(row,'clues')">有新线索</button>
            <button v-if="!compact&&!row.archived&&!showSummaries&&!matchText(row)&&(row.current.trim()||row.initial.trim())" class="link" @click="open(row,'recall')">重新想想</button>
          </div>
        </article>
        <footer v-if="pages>1" class="iq-row">
          <button :disabled="loading||page<=1" @click="page--"><ChevronLeft/>上一页</button>
          <span>第 {{page}} / {{pages}} 页</span>
          <button :disabled="loading||page>=pages" @click="page++">下一页<ChevronRight/></button>
        </footer>
      </section>
    </div>
  </main>
</template>
<style scoped>
.iq-desk{flex:1;min-height:0;overflow:auto;padding:clamp(22px,2.8vw,44px) clamp(20px,3.5vw,64px);container-type:inline-size}
.iq-directory{max-width:920px;margin:0 auto;padding-bottom:38px}
.iq-directory header{margin-bottom:27px}
.iq-directory h1{font-size:clamp(25px,2.2vw,30px);line-height:1.45;font-weight:700;margin-bottom:8px}
.iq-directory .iq-search{width:clamp(185px,19vw,240px);background:var(--iq-paper);border-radius:4px;border-color:color-mix(in srgb,var(--ui-muted) 58%,var(--ui-line))}
.iq-directory .iq-filter-bar{gap:13px;border-bottom:1px solid var(--ui-line);padding-bottom:17px;margin-bottom:24px}
.iq-directory .iq-filter-bar .iq-controls{gap:4px}
.iq-directory .iq-filter-bar button.plain{padding:7px}
.iq-directory .iq-filter-bar .switcher{flex-wrap:wrap}
.iq-directory .iq-filter-bar .switcher button{padding:7px 14px}
.iq-directory .iq-filter-bar .switcher button.active{background:var(--iq-paper)}
.iq-directory .iq-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(142px,1fr));gap:13px;padding:0 0 20px}
.iq-directory .iq-filters>label{font-size:13px;color:var(--ui-muted)}
.iq-directory .iq-filters :is(select,input){font-size:14px;color:var(--ui-ink)}
.iq-directory .iq-filters>button{align-self:end}
.iq-directory .iq-summary{color:var(--ui-muted);padding-bottom:10px}
.iq-directory .iq-list{background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:7px}
.iq-directory .iq-row-item{display:flex;align-items:flex-start;justify-content:space-between;gap:10px 25px;padding:23px clamp(18px,2.6vw,34px)}
.iq-directory .iq-row-item+.iq-row-item{border-top:1px solid var(--ui-line)}
.iq-directory .iq-row-item>section{flex:1;min-width:0}
.iq-directory .iq-row-item h2{font-size:clamp(18px,1.55vw,21px);font-weight:650;line-height:1.58;margin:0 0 9px}
.iq-directory .iq-row-item h2 button{color:var(--ui-ink);text-wrap:pretty}
.iq-directory .iq-row-item h2 button:hover{color:var(--ui-accent)}
.iq-directory .iq-row-item p{font-size:14px;line-height:1.85;color:var(--ui-muted);margin:0 0 13px;max-width:53em}
.iq-directory .iq-thought b{color:var(--ui-ink);font-weight:500}
.iq-directory .iq-origin{max-width:min(100%,44em);-webkit-line-clamp:1}
.iq-directory .iq-entry-actions{display:flex;flex-direction:column;align-items:flex-end;gap:3px;min-width:66px;padding-top:3px;color:var(--iq-brass);font-size:13px}
.iq-directory .iq-entry-actions .iq-inline{color:var(--iq-brass)}
.iq-directory .iq-entry-actions .link{font-size:13px;padding:4px 0}
.iq-directory .iq-metadata svg{width:14px;height:14px;vertical-align:-2px;margin-right:5px}
.iq-directory .dense .iq-row-item{padding:12px 21px}
.iq-directory .dense h2{font-size:16px;margin:0 0 4px}
.iq-directory .iq-zero{min-height:52vh}
.iq-directory footer{justify-content:center;padding:16px;border-top:1px solid var(--ui-line)}
@container(max-width:580px){.iq-directory .iq-row-item{flex-direction:column}.iq-directory .iq-entry-actions{flex-direction:row;align-items:center;gap:12px}.iq-directory .iq-controls{width:100%}.iq-directory .iq-search{flex:1;min-width:140px}}
</style>
