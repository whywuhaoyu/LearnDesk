<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,shallowRef,watch} from 'vue'
import {AlignJustify,ArrowLeft,ArrowRight,Bookmark,BookOpen,CalendarClock,CloudOff,FolderOpen,List,RefreshCw,Search,Settings2,SlidersHorizontal} from 'lucide-vue-next'
import {api,ApiError,pickFile} from '../api'
import {captureInquiry,inquiryReady} from '../inquiry'
import {dailyError,dailyIndex,dailyMatchSource,dailyState,dateLabel,durationLabel,emptyFilters,fieldNames,homeTab,matchLabels,nextLabel,reflections,remainingMinutes,searchTarget,target,type DailyIndex,type DailyItem,type DailyTarget,type ShelfFilters} from '../daily'
import type {DeskData,Point} from '../course'
import DailyCover from './DailyCover.vue'
import DailyProfile from './DailyProfile.vue'

const props=defineProps<{data:DeskData;filters:ShelfFilters;profile:boolean}>()
const emit=defineEmits<{article:[entry:DailyTarget];home:[];open:[point:Point];browse:[];profile:[]}>()
const shelf=ref<HTMLElement>()
const layouts={magazine:{label:'杂志浏览',icon:BookOpen},list:{label:'普通列表',icon:List},compact:{label:'紧凑列表',icon:AlignJustify}}
type Layout=keyof typeof layouts
const layout=ref<Layout>('magazine'),layoutWarning=ref('')
const layoutKey='learndesk.daily.shelf'
let changedLayout=false,persistLayout=Promise.resolve(),disposed=false
const scroller=()=>shelf.value?.closest<HTMLElement>('.panel')
async function loadLayout(){
  try{
    const response=await api<{items:Record<string,Layout>}>('/preferences')
    const key=response.items[layoutKey]
    if(!disposed&&!changedLayout&&Object.hasOwn(layouts,key))layout.value=key
  }catch{if(!changedLayout)layoutWarning.value='未读取到浏览偏好，本次使用默认版式。'}
}
function chooseLayout(value:Layout){
  layout.value=value;changedLayout=true;layoutWarning.value=''
  const generation=props.data.generation
  persistLayout=persistLayout.then(async()=>{
    if(layout.value!==value)return
    try{
      await api('/preferences',{generation,items:{[layoutKey]:value}})
      if(layout.value===value)layoutWarning.value=''
    }catch{if(layout.value===value)layoutWarning.value='版式仅本次生效。可重新选择来保存。'}
  })
}
function openArticle(entry:DailyTarget){
  props.filters.returnIssue=entry.issue;props.filters.returnDate=entry.date
  props.filters.returnTop=scroller()?.scrollTop
  props.filters.channel=entry.channel
  emit('article',entry)
}
function openResult(item:DailyItem){
  openArticle(props.filters.query.trim()?searchTarget(item,props.filters.query):target(item,'read'))
}
const index=shallowRef<DailyIndex>(),hits=shallowRef<DailyItem[]>(),busy=ref(false),configure=ref(false),error=ref('')
const source=ref(''),feedback=ref(false),searching=ref(false)
const showFilters=ref(!!(props.filters.month||props.filters.state))
const favoriting=ref(false),verifyFavorite=ref(false)
async function toggleFavorite(item:DailyItem){
  if(favoriting.value||!item.available||!item.version||item.revision===undefined||verifyFavorite.value)return
  favoriting.value=true;error.value=''
  try{
    const result=await api<{favorite:boolean;revision:number}>('/daily/'+item.date+'/favorite',{
      generation:props.data.generation,issue:item.issue,channel:item.channel,version:item.version,
      revision:item.revision,favorite:!item.favorite
    })
    const update=(row:DailyItem)=>row.channel===item.channel&&row.date===item.date&&row.issue===item.issue
      &&row.revision===item.revision?{...row,...result}:row
    if(index.value)index.value={...index.value,items:index.value.items.map(update)}
    if(hits.value)hits.value=hits.value.map(update)
  }catch(e){
    verifyFavorite.value=e instanceof ApiError&&(!e.responseComplete||e.status===409||e.dataChanged)
    error.value=verifyFavorite.value?'收藏结果需要核对。刷新书架可查看当前状态，无需重复操作。':dailyError(e)
  }finally{favoriting.value=false}
}
const fields=computed(()=>Array.from(new Set(index.value?.items.flatMap(fieldNames))))
const months=computed(()=>Array.from(new Set(index.value?.items.map(i=>i.date.slice(0,7)))))
const states={unread:'未打开',reading:'阅读中',read:'已读',star:'已收藏',notes:'有笔记或摘录',inquiries:'关联我的问题',unsure:'还有疑问',deeper:'想深入',due:'值得回忆',checked:'已回忆',help:'用过提示或答错',unverified:'未提交答案',related:'有作者关联',cross:'跨学科',offline:'仅原文或暂不可用'}
function match(item:DailyItem){
  const {state,field,month}=props.filters
  if(month&&!item.date.startsWith(month)||field&&!fieldNames(item).includes(field))return false
  switch(state){
    case 'unread':return !item.opened
    case 'reading':return item.opened&&!item.read
    case 'read':return item.read
    case 'star':return item.favorite
    case 'notes':return item.noted||item.clipCount
    case 'inquiries':return !!item.inquiryCount
    case 'deeper':case 'unsure':return item.reflection===state
    case 'due':return item.recall&&item.review?.due&&item.review.due<=index.value!.today
    case 'checked':return item.review?.count
    case 'help':return item.evidence.some(e=>e.hints||e.revealed||e.first==='wrong'||e.correct===false||e.attempts>1)
    case 'related':return item.related.length
    case 'cross':return item.disciplines.length>1
    case 'offline':return !item.ready
    case 'unverified':return item.available&&item.ready&&!item.answered
    default:return true
  }
}
const shown=computed(()=>(hits.value??index.value?.items??[]).filter(match))
const detailed=computed(()=>!!(props.filters.query.trim()||props.filters.month||props.filters.state))
const filtered=computed(()=>!!props.filters.field||detailed.value)
// 目录按归档日、篇号倒序排列。失联时只有本机记录，不能把摘录当作可打开的原文。
const latest=computed(()=>index.value?.items.find(i=>i.available))
const localTarget=computed(()=>props.filters.field?shown.value.find(i=>i.available):latest.value)
const hasToday=computed(()=>!!latest.value&&latest.value.date===index.value?.today)
const localEdition=computed(()=>!!index.value?.source&&!props.profile&&!configure.value&&!hasToday.value&&!detailed.value)
const feature=computed(()=>!filtered.value&&layout.value!=='compact'&&hasToday.value?latest.value:undefined)
const localSummary=computed(()=>{
  const data=index.value
  if(!data)return ''
  const current=latest.value
  if(current)return (data.notice||'今天的文章还没有归档，可以先读本机保存的往期文章。')+'最近一期是 '+dateLabel(current.date)+' 的第 '+current.issue+' 篇。'
  const reason=data.notice||'目录已连接，暂时没有可读的文章。'
  if(!data.items.length)return reason+'可重新选择归档，或稍后再试。'
  return reason+(data.items.some(i=>i.noted||i.clipCount)?'下方仍可查看本机的笔记和摘录。':'下方仍可查看本机的阅读记录。')
})
const topicFields=computed(()=>{
  const choices=new Set<string>()
  for(const item of index.value?.items??[]){
    if(!item.available||hasToday.value&&item===latest.value)continue
    const field=item.disciplines[0]||item.fields.split('×')[0].trim()||fieldNames(item)[0]
    if(field)choices.add(field)
    if(choices.size===3)break
  }
  if(props.filters.field&&!choices.has(props.filters.field))return [...choices].slice(0,2).concat(props.filters.field)
  return [...choices]
})
const entries=computed(()=>feature.value?shown.value.filter(i=>i!==feature.value):shown.value)
const picks=computed(()=>{
  if(!latest.value||!index.value||filtered.value||layout.value==='compact')return []
  const remaining=entries.value.filter(i=>i.available)
  const next=remaining.filter(i=>i.opened&&(!i.read||i.started&&!i.done&&i.ready)).sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt))[0]
  const due=remaining.find(i=>i!==next&&i.recall&&i.review?.due&&i.review.due<=index.value!.today)
  const candidates=new Map(remaining.filter(i=>i!==next&&i!==due).map(i=>[rowId(i),i]))
  const link=latest.value.related.find(r=>candidates.has(rowId(r)))
  const pair=link&&candidates.get(rowId(link))
  return [
    ...(next?[{label:'接着上次',item:next,entry:target(next,homeTab(next)),detail:dailyState(next)}]:[]),
    ...(pair?[{label:hasToday.value?'和本期一起读':'和最近一期一起读',item:pair,entry:target(pair,'read'),detail:link?.text||pair.fields}]:[]),
    ...(due?[{label:'回想一下',item:due,entry:target(due,'recall'),detail:due.recall}]:[])
  ]
})
const selection=ref('')
const rowId=(i:Pick<DailyItem,'date'|'issue'>)=>i.date+'-'+i.issue
const remotePicks=computed(()=>picks.value.filter(p=>!entries.value.slice(0,props.filters.limit).includes(p.item)))
const currentMatch=computed(()=>entries.value.find(item=>rowId(item)===selection.value)??entries.value[0])
const searchMode=computed(()=>!!props.filters.query.trim()&&!!currentMatch.value)
const magazine=computed(()=>layout.value==='magazine'&&!detailed.value)
const hasPrevious=computed(()=>magazine.value&&!filtered.value&&!!feature.value)
const archiveList=computed(()=>magazine.value&&localEdition.value)
const compactTools=computed(()=>(archiveList.value||hasPrevious.value)&&!!index.value?.items.length)
const filterCount=computed(()=>[props.filters.month,props.filters.field,props.filters.state].filter(Boolean).length)
async function localReading(){
  if(localTarget.value){openArticle(target(localTarget.value,'read'));return}
  clearFilters()
  await nextTick()
  const first=shelf.value?.querySelector<HTMLElement>('.archive .entry')
  first?.focus({preventScroll:true})
  first?.scrollIntoView({block:'start'})
}
function chooseSearch(item:DailyItem){selection.value=rowId(item)}
function captureResult(item:DailyItem){
  const source=dailyMatchSource(item)
  if(source)captureInquiry(source)
}
let controller:AbortController|undefined,timer:ReturnType<typeof setTimeout>|undefined
function stop(){
  controller?.abort();clearTimeout(timer);searching.value=false
}
async function search(){
  stop()
  if(props.profile||!props.filters.query.trim()){hits.value=undefined;return}
  searching.value=true
  const request=new AbortController()
  controller=request
  try{
    const result=await dailyIndex(true,props.filters.query,request.signal)
    if(request.signal.aborted)return
    if(result.source!==index.value?.source||result.generation&&result.generation!==props.data.generation){
      index.value=undefined;hits.value=[];error.value='阅读目录已切换，请刷新后再搜索。'
    }else hits.value=result.items
  }catch(e){
    if(!request.signal.aborted){hits.value=[];error.value=dailyError(e)}
  }finally{if(!request.signal.aborted)searching.value=false}
}
watch(()=>props.filters.query,()=>{
  stop();props.filters.limit=24;searching.value=true
  if(!verifyFavorite.value)error.value=''
  timer=setTimeout(search,220)
})
watch(()=>[props.filters.field,props.filters.month,props.filters.state],()=>{props.filters.limit=24})
function clearFilters(field=''){
  const {profileView,profileDays,profileLimit,channel}=props.filters
  Object.assign(props.filters,emptyFilters(),{field,profileView,profileDays,profileLimit,channel})
}
function queryKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||event.altKey||event.shiftKey||event.ctrlKey)return
  if(event.key==='Escape'&&props.filters.query){
    event.preventDefault();props.filters.query='';return
  }
  if(event.key==='Enter'){
    event.preventDefault()
    if(searching.value||!searchMode.value)void search()
    else if(currentMatch.value.available)openResult(currentMatch.value)
    return
  }
  if(searching.value||!searchMode.value||!['ArrowUp','ArrowDown'].includes(event.key))return
  event.preventDefault()
  const i=entries.value.indexOf(currentMatch.value),step=event.key==='ArrowUp'?-1:1
  const next=Math.max(0,Math.min(entries.value.length-1,i+step))
  props.filters.limit=Math.max(props.filters.limit,next+1)
  chooseSearch(entries.value[next])
  void nextTick(()=>shelf.value?.querySelector('.entry.selected')?.scrollIntoView({block:'nearest'}))
}
async function load(save=false){
  if(busy.value)return
  busy.value=true;error.value='';stop()
  try{
    if(save){
      await api('/daily/source',{generation:props.data.generation,source:source.value.trim(),feedback:feedback.value})
      if(index.value?.source!==source.value.trim())clearFilters()
      index.value=undefined;hits.value=undefined
    }
    const data=await dailyIndex(true)
    if(disposed)return
    if(data.generation&&data.generation!==props.data.generation){
      index.value=undefined;hits.value=undefined;source.value='';feedback.value=false
      Object.assign(props.filters,emptyFilters())
      throw Error('本地库已切换，请重新打开知习。')
    }
    verifyFavorite.value=false
    const channel=data.items[0]?.channel
    if(props.filters.channel&&channel&&props.filters.channel!==channel)Object.assign(props.filters,emptyFilters())
    if(channel)props.filters.channel=channel
    index.value=data;source.value=data.source;feedback.value=data.feedback
    configure.value=!props.profile&&(!data.source||!!props.filters.configure)
    props.filters.configure=false
    await search()
  }catch(e){error.value=dailyError(e)}
  finally{busy.value=false}
  if(props.filters.returnIssue||props.profile&&props.filters.profileReturn){
    const {returnIssue,returnDate,returnTop,profileReturn}=props.filters
    props.filters.returnIssue='';props.filters.returnDate='';props.filters.returnTop=undefined
    await nextTick()
    const box=scroller()
    selection.value=returnDate+'-'+returnIssue
    if(box&&returnTop!==undefined)box.scrollTop=returnTop
    // 一篇文章可能有多道题，返回时留在实际出发的题目，避免跳到下方同篇的阅读记录。
    if(props.profile&&profileReturn){
      props.filters.profileReturn=undefined
      const button=Array.from(shelf.value?.querySelectorAll<HTMLElement>('.profile-records [data-record]')||[])
        .find(el=>el.dataset.record===profileReturn.record)
      button?.scrollIntoView({block:'nearest'})
      button?.focus({preventScroll:true})
      return
    }
    const row=Array.from(shelf.value?.querySelectorAll<HTMLElement>('[data-id]')||[])
      .find(el=>el.dataset.id===returnIssue&&(!el.dataset.date||el.dataset.date===returnDate))
    row?.scrollIntoView({block:'nearest'})
    row?.querySelector<HTMLElement>('.title,.profile-title')?.focus({preventScroll:true})
  }
}
async function choose(fromShelf=false){
  if(busy.value)return
  try{
    const file=await pickFile('daily')
    if(file&&!disposed){
      if(fromShelf)configure.value=true
      if(!/[\\/]00-每日阅读\.md$/.test(file))throw Error('请选择正式目录中的 00-每日阅读.md。')
      const next=file.replace(/[\\/]00-每日阅读\.md$/,'')
      if(next!==source.value)feedback.value=next===index.value?.source&&index.value.feedback
      source.value=next
      error.value=''
    }
  }catch(e){
    if(fromShelf)configure.value=true
    error.value=dailyError(e)
  }
}
onMounted(async()=>{
  if(!props.profile)await loadLayout()
  if(!disposed)void load()
})
onUnmounted(()=>{disposed=true;stop()})
</script>
<template>
  <div class="daily-shelf" ref="shelf" :data-layout="layout" :class="{browsing:!!feature,filtered,'local-edition':localEdition}">
    <div v-if="!profile&&configure" class="row between wrap controls">
      <h1>每日阅读</h1>
      <button class="link" @click="emit('profile')">个人认知档案<ArrowRight/></button>
      <button v-if="index?.source" class="plain" :disabled="busy" @click="load()"><Settings2/>收起设置</button>
    </div>
    <p v-if="error||index?.notice&&!localEdition" class="error-text" role="alert">{{error||index?.notice}} <button v-if="!configure&&(!localEdition||verifyFavorite)||!index?.source&&!error" class="link" :disabled="busy" @click="load()">{{verifyFavorite?'核对收藏':'重试'}}</button></p>
    <section v-if="configure" class="settings stack">
      <h3>连接每日认知拓展</h3>
      <p v-if="index&&!index.source&&!index.notice" class="muted">还没有连接本地目录。选择已有的阅读归档，就能在这里读新刊和往期文章。</p>
      <form class="source-settings" @submit.prevent="source.trim()&&load(true)">
        <label for="daily-source">正式归档目录</label>
        <small id="daily-source-help">选择索引文件后会自动填入所在目录。也可以手动输入文件夹路径，无需填写文件名。</small>
        <div class="row wrap source-path">
          <button type="button" :disabled="busy" @click="choose()"><FolderOpen/>选择 00-每日阅读.md</button>
          <input id="daily-source" v-model="source" :disabled="busy" class="grow" aria-describedby="daily-source-help"
            placeholder="输入含有 00-每日阅读.md 的本机目录" @input="feedback=false">
          <button class="primary" :disabled="busy||!source.trim()">{{index?.source?'保存设置':'连接目录'}}</button>
          <button v-if="index?.source" type="button" :disabled="busy" @click="load()">取消</button>
        </div>
        <small>只读取已归档文章。题解未就绪时仍能读原文。不同目录的随手记、进度、作答和反馈分开保存，切回原目录即可查看。</small>
      </form>
      <div class="feedback-settings">
        <label class="row"><input type="checkbox" :disabled="busy" v-model="feedback" aria-describedby="daily-feedback-help">将新的答题反馈交给本机每日写作任务</label>
        <small id="daily-feedback-help">反馈默认关闭，关闭期间的新作答不会补发。重新开启后，先前已授权但还未送达的记录会继续交付。若写作任务使用云端服务，允许交付的记录会随任务一起处理。</small>
        <details :open="feedback">
          <summary>查看反馈内容和保留在本机的记录</summary>
          <small>仅交付日期、篇号、题面版本、题号、选项或数值、结果、求助过程、时间与去重标识。重新开启后，新提交仍按实际尝试次数和已用提示、解析标记。</small>
          <small>个人问题、解释、证据、笔记、摘录、收藏、预测、回忆自评与草稿留在本机。</small>
        </details>
      </div>
    </section>
    <p v-if="busy" class="muted" role="status">正在读取每日文章…</p>
    <template v-else-if="index">
      <DailyProfile v-if="profile" :index="index" :data="data" :filters="filters" @article="openArticle" @open="p=>emit('open',p)" @browse="v=>{clearFilters(v);emit('browse')}"/>
      <template v-else-if="index.source&&!configure">
        <section v-if="localEdition" class="local-source" aria-labelledby="local-edition-heading">
          <div>
            <div class="row source-status"><CloudOff v-if="index.notice"/><CalendarClock v-else/>本地源状态</div>
            <h1 id="local-edition-heading">今日暂无新刊</h1>
            <p>{{localSummary}}</p>
          </div>
          <div class="row wrap source-actions">
            <button class="primary" :disabled="favoriting" @click="choose(true)"><FolderOpen/>查找本机文件</button>
            <button :disabled="favoriting" @click="load()"><RefreshCw/>重试</button>
            <button v-if="localTarget||!latest&&index.items.length" class="link" :title="localTarget?'阅读《'+localTarget.title+'》':'转到本机保留的记录'" @click="localReading">{{localTarget?'本地阅读':'查看本机记录'}}</button>
          </div>
        </section>
        <section v-if="feature&&!searching" class="magazine-edition" :data-id="feature.issue" :data-date="feature.date">
          <div class="edition-copy">
            <div class="folio-line">
              <span>第 {{feature.issue}} 篇</span>
              <span v-if="feature.fields||feature.minutes" class="discipline">{{[feature.fields,feature.minutes].filter(Boolean).join(' · ')}}</span>
            </div>
            <h1><button class="plain title" @click="openResult(feature)">{{feature.title}}</button></h1>
            <p v-if="feature.lead&&feature.lead!==feature.title" class="edition-lead">{{feature.lead}}</p>
            <div class="row wrap field-line">
              <time :datetime="feature.date">今日主题　{{dateLabel(feature.date)}}</time>
              <span v-if="feature.words">{{feature.words.toLocaleString('zh-CN')}} 字</span>
              <span v-if="feature.opened||!feature.ready">{{dailyState(feature)}}</span>
            </div>
            <div class="row wrap edition-action">
              <button class="primary" @click="openArticle(target(feature,'read'))">{{nextLabel(feature,'read')}}<ArrowRight/></button>
              <button v-if="feature.version&&feature.revision!==undefined" class="shelf-bookmark" :disabled="favoriting||verifyFavorite"
                :aria-pressed="feature.favorite" @click="toggleFavorite(feature)">
                <Bookmark :fill="feature.favorite?'currentColor':'none'"/>{{favoriting?'正在保存…':feature.favorite?'取消收藏':'收藏文章'}}
              </button>
              <button v-if="feature.ready&&feature.started" class="link" @click="openArticle(target(feature))">{{nextLabel(feature)}}</button>
              <button v-if="feature.noted" class="link" @click="openArticle({...target(feature,'read'),panel:'notes'})">查看笔记</button>
            </div>
          </div>
          <button class="plain cover-link" :aria-label="'阅读《'+feature.title+'》'" @click="openResult(feature)">
            <span v-if="layout==='list'" class="plate-number">第 {{feature.issue}} 篇</span>
            <DailyCover large :domain="feature.domain" :kind="feature.cover" :title="feature.title" :fields="feature.fields" :issue="feature.issue"/>
            <span v-if="layout==='list'" class="plate-footer"><span>知习文库</span><span>{{feature.disciplines[0]}}</span></span>
          </button>
        </section>
        <div class="shelf-controls" :class="{inline:compactTools}">
          <div v-if="index.items.length||filtered" class="row between wrap heading">
            <h2>{{filtered?'筛选结果':magazine?localEdition&&!latest?'本机记录':'往期精选':layout==='list'?'编年目录':'全部文章'}}
              <small v-if="!searching">{{entries.length}} {{localEdition&&!latest?'条':'篇'}}{{archiveList&&entries.length&&entries.every(item=>item.available)?' · 可本地阅读':''}}</small>
            </h2>
            <div v-if="magazine&&(topicFields.length||hasPrevious&&entries.length)" class="row wrap topics" role="group" aria-label="按学科浏览">
              <button v-if="topicFields.length" class="plain" :aria-pressed="!filters.field" @click="filters.field=''">{{localEdition?'全部':'全部学科'}}</button>
              <button v-for="field in topicFields" :key="field" class="plain" :aria-pressed="filters.field===field" @click="filters.field=field">{{field}}</button>
              <button v-if="hasPrevious&&entries.length" class="link all-issues" @click="chooseLayout('compact')">查看全部归档<ArrowRight/></button>
            </div>
          </div>
          <p v-if="layoutWarning" class="muted" role="status">{{layoutWarning}}</p>
          <div v-if="remotePicks.length" class="row wrap distant">
            <button v-for="pick in remotePicks" :key="pick.label" class="link" :title="pick.detail" @click="openArticle(pick.entry)">{{pick.label}} · {{pick.item.title}}<ArrowRight/></button>
          </div>
          <div class="row wrap shelf-tools">
            <template v-if="index.items.length||filtered">
              <div class="search-area grow"><Search/><input type="search" aria-label="搜索每日阅读" :placeholder="compactTools?'搜索往期':'查标题、原理、正文、摘录或想法'" v-model="filters.query" maxlength="160" @keydown="queryKey"/></div>
              <button class="plain filter-toggle" aria-label="筛选" :title="compactTools?'筛选、切换版式或设置目录':'筛选'" :aria-expanded="showFilters" aria-controls="daily-filters daily-actions" @click="showFilters=!showFilters"><SlidersHorizontal/>筛选<span v-if="filterCount">{{filterCount}}</span></button>
            </template>
            <div v-show="!compactTools||showFilters" id="daily-actions" class="row wrap shelf-actions">
              <template v-if="index.items.length||filtered">
                <button v-if="filtered" class="link" @click="clearFilters()">清除筛选</button>
                <div class="row layouts" role="group" aria-label="浏览方式">
                  <button v-for="(option,key) in layouts" :key="key" class="compact" :title="option.label" :aria-label="option.label"
                    :aria-pressed="layout===key" @click="chooseLayout(key)"><component :is="option.icon"/></button>
                </div>
              </template>
              <button v-if="!localEdition" class="plain" :disabled="favoriting" @click="load()"><RefreshCw/>刷新</button>
              <button class="plain" :disabled="favoriting" @click="configure=true"><Settings2/>目录与反馈</button>
              <button v-if="index.items.some(item=>item.inquiryCount)" class="link" :aria-pressed="filters.state==='inquiries'" @click="clearFilters();filters.state='inquiries'">与我的问题有关</button>
              <button class="link" @click="emit('profile')">个人认知档案<ArrowRight/></button>
            </div>
          </div>
        </div>
        <div v-show="showFilters&&(index.items.length||filtered)" id="daily-filters" class="row wrap filters">
          <select v-model="filters.month" aria-label="归档月份"><option value="">全部月份</option><option v-for="m in months" :key="m">{{m}}</option></select>
          <select v-model="filters.field" aria-label="学科或领域"><option value="">全部学科</option><option v-for="f in fields" :key="f">{{f}}</option></select>
          <select v-model="filters.state" aria-label="阅读状态"><option value="">全部状态</option><option v-for="(v,k) in states" :key="k" :value="k">{{v}}</option></select>
        </div>
        <p v-if="searching" role="status" class="muted">正在检索正文和笔记…</p>
        <template v-else>
          <p v-if="!shown.length&&filtered" class="no-results">没有匹配的文章。试试更短的概念或清除筛选。</p>
          <p v-else-if="feature&&!entries.length" class="muted no-results">目前只有本期，后续归档的文章会按日期排列在这里。</p>
          <div v-if="entries.length" class="results" :class="{searching:searchMode}">
            <div class="archive" :class="{columns:hasPrevious,chronology:layout==='list'&&!filtered,'local-list':archiveList}">
            <article v-for="item in entries.slice(0,filters.limit)" :key="rowId(item)" class="row entry" :class="{selected:searchMode&&item===currentMatch}"
              :data-id="item.issue" :data-date="item.date" :tabindex="!item.available?-1:undefined" @focusin="chooseSearch(item)">
            <div class="grow">
              <div class="row wrap item-meta">
                <small class="issue">第 {{item.issue}} 篇 <Bookmark v-if="item.favorite&&(!archiveList||!item.available)" class="accent" aria-label="已收藏" fill="currentColor"/></small>
                <small v-if="(archiveList||hasPrevious)&&item.fields" class="item-discipline">{{item.fields}}</small>
                <small class="stamp">{{dateLabel(item.date)}}{{item.minutes?' · '+durationLabel(item.minutes):''}}</small>
                <button v-if="archiveList&&item.available&&item.version&&item.revision!==undefined" class="compact item-bookmark"
                  :disabled="favoriting||verifyFavorite" :title="item.favorite?'取消收藏':'收藏文章'" :aria-label="(item.favorite?'取消收藏':'收藏文章')+'《'+item.title+'》'"
                  :aria-pressed="item.favorite" @click="toggleFavorite(item)"><Bookmark :fill="item.favorite?'currentColor':'none'"/></button>
              </div>
              <button v-if="item.available" class="plain title" @click="openResult(item)">{{archiveList&&!item.title.startsWith('《')?'《'+item.title+'》':item.title}}</button>
              <h3 v-else class="title">{{item.title}}</h3>
              <template v-if="item.available">
                <p v-if="item.match?.snippet" class="lead match"><span>{{matchLabels[item.match.kind]}}{{item.match.section?' · '+item.match.section:''}}</span>{{item.match.snippet}}</p>
                <p v-else-if="item.lead&&layout==='magazine'" class="lead">{{item.lead}}</p>
                <div class="row wrap item-meta">
                  <small v-if="item.fields&&!archiveList&&!hasPrevious">{{item.fields}}</small>
                  <small v-if="item.opened||!item.ready||layout==='compact'">{{dailyState(item)}}{{item.reflection?' · '+reflections[item.reflection]:''}}</small>
                  <button v-if="item.noted||item.clipCount" class="link" @click="openArticle({...target(item,'read'),panel:'notes'})">查看笔记</button>
                  <button v-if="item.recall&&item.review?.due" class="link" @click="openArticle(target(item,'recall'))">{{item.review.due<=index.today?'试着回忆':'再回想一次'}}</button>
                  <small v-if="item.related.length">作者关联 {{item.related.length}} 篇</small>
                  <small v-if="item.inquiryCount">{{item.inquiryCount}} 个个人问题</small>
                  <template v-for="pick in picks" :key="pick.label">
                    <button v-if="pick.item===item&&pick.entry.tab!=='recall'" class="link" :title="pick.detail" @click="openArticle(pick.entry)">{{pick.label}}<ArrowRight/></button>
                  </template>
                </div>
              </template>
              <template v-else><small>原文暂不可用，已保留本机记录。</small><p class="explanation">{{item.note}}</p>
                <p v-for="clip in item.clips" :key="clip.id" class="explanation">「{{clip.quote}}」 {{clip.thought}}</p>
              </template>
            </div>
            <button v-if="item.available&&searchMode" class="link select-match" :aria-pressed="item===currentMatch" @click="chooseSearch(item)">预览</button>
            <button v-else-if="item.available&&(!hasPrevious&&!archiveList||item.started&&!item.done)" class="link result-open" @click="openArticle(target(item,homeTab(item)))">{{nextLabel(item,homeTab(item))}}<ArrowRight/></button>
            </article>
            <button v-if="entries.length>filters.limit" class="link more" @click="filters.limit+=24">再看 {{Math.min(24,entries.length-filters.limit)}} 篇</button>
            </div>
            <aside v-if="searchMode&&currentMatch" class="match-preview">
              <DailyCover v-if="currentMatch.available" large :domain="currentMatch.domain" :kind="currentMatch.cover" :title="currentMatch.title"
                :fields="currentMatch.fields" :issue="currentMatch.issue"/>
              <small>第 {{currentMatch.issue}} 篇　{{currentMatch.fields}}　{{durationLabel(currentMatch.minutes)}}</small>
              <h2>{{currentMatch.title}}</h2>
              <div v-if="currentMatch.match" class="hit-detail">
                <small>{{matchLabels[currentMatch.match.kind]}}{{currentMatch.match.section?' · '+currentMatch.match.section:''}}</small>
                <p>{{currentMatch.match.quote||currentMatch.match.snippet}}</p>
              </div>
              <p v-else-if="currentMatch.lead">{{currentMatch.lead}}</p>
              <div v-if="currentMatch.available" class="row wrap preview-action">
                <small class="grow">{{dailyState(currentMatch)}}{{!currentMatch.read&&remainingMinutes(currentMatch)?' · 约剩 '+remainingMinutes(currentMatch)+' 分钟':''}}</small>
                <button v-if="inquiryReady&&currentMatch.version" @click="captureResult(currentMatch)">记问题</button>
                <button class="primary" @click="openResult(currentMatch)">查看命中<ArrowRight/></button>
              </div>
              <p v-else class="muted">原文暂不可用，已保留本机记录。</p>
            </aside>
          </div>
        </template>
        <button class="plain bottom" @click="emit('home')"><ArrowLeft/>回到今天</button>
      </template>
    </template>
  </div>
</template>
<style scoped>
.daily-shelf{overflow-wrap:anywhere;container:daily / inline-size;--shelf-serif:var(--folio-serif,Georgia,"Noto Serif CJK SC","Songti SC","SimSun",serif);--shelf-rule:color-mix(in srgb,var(--copper,#97623b) 34%,var(--ui-line))}
.daily-shelf.local-edition{width:min(100%,max(94%,920px));margin-inline:auto}
.daily-shelf .controls{padding:0 0 10px}
.daily-shelf .controls h1{font-family:var(--shelf-serif);font-size:26px;margin-right:auto}
.daily-shelf .controls button{padding:4px 0;font-size:13px}
.daily-shelf .local-source{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:start;gap:18px clamp(18px,3.2cqw,40px);padding:clamp(20px,3cqw,33px) clamp(20px,3.3cqw,36px);margin:6px 0 clamp(22px,3.3cqw,39px);border-radius:8px;border:1px solid var(--ui-line);background:var(--paper)}
.daily-shelf .source-status{font-size:13px;gap:8px;color:var(--copper);letter-spacing:.06em}
.daily-shelf .local-source h1{font:700 25px/1.45 var(--shelf-serif);margin:10px 0 8px}
.daily-shelf .local-source p{color:var(--ui-muted);font-size:14px;line-height:1.85;text-wrap:pretty;max-width:38em}
.daily-shelf .source-actions{gap:11px;padding-top:3px}
.daily-shelf .source-actions button{padding:7px 14px;min-height:37px;border-radius:5px}
.daily-shelf .source-actions .primary{padding-inline:17px;background:var(--brand-ink);border-color:var(--brand-ink)}
.daily-shelf .source-actions .primary:hover{filter:brightness(1.12)}
.daily-shelf .source-actions .link{padding-inline:9px}
.daily-shelf .magazine-edition{display:grid;grid-template-columns:minmax(0,1.43fr) minmax(210px,1fr);align-items:center;gap:clamp(22px,5cqw,62px);padding-block:6px clamp(30px,4.8cqw,58px);border-bottom:1px solid var(--ui-line)}
.magazine-edition .folio-line,.magazine-edition .field-line{display:flex;align-items:center;flex-wrap:wrap;gap:5px 13px;color:var(--ui-muted);font-size:13px}
.magazine-edition .folio-line{font-size:14px;color:var(--copper);letter-spacing:.025em}
.magazine-edition .folio-line span:first-child{font-weight:600}
.magazine-edition .discipline{padding-left:14px;border-left:1px solid var(--shelf-rule)}
.magazine-edition time{font-variant-numeric:tabular-nums}
.daily-shelf .magazine-edition h1{margin:17px 0 18px}
.daily-shelf .magazine-edition .title{font-family:var(--shelf-serif);font-size:clamp(26px,3.1cqw,36px);font-weight:bold;line-height:1.45;letter-spacing:.015em;text-wrap:pretty;padding:0}
.daily-shelf .magazine-edition .edition-lead{font-size:16px;line-height:1.9;text-wrap:pretty;color:color-mix(in srgb,var(--ui-muted),var(--ui-ink) 25%);display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;margin:0 0 14px}
.daily-shelf[data-layout=list] .magazine-edition .edition-lead{font-family:var(--shelf-serif);font-size:17px}
.magazine-edition .edition-action{margin-top:25px;gap:10px 14px}
.daily-shelf .magazine-edition :is(.primary,.shelf-bookmark){padding:8px 20px;min-height:39px;border-radius:5px}
.daily-shelf .magazine-edition .primary{background:var(--brand-ink);border-color:var(--brand-ink)}
.daily-shelf .magazine-edition .primary:hover{filter:brightness(1.14)}
.daily-shelf .shelf-bookmark{background:none}
.daily-shelf .shelf-bookmark[aria-pressed=true]{color:var(--copper,#97623b)}
.daily-shelf .cover-link{width:100%;min-height:170px;padding:11px;overflow:hidden;border:1px solid var(--ui-line);border-radius:5px;aspect-ratio:1.25;background:var(--ui-control)}
.daily-shelf .cover-link .daily-cover.large{display:grid;place-items:center;width:100%;height:100%;aspect-ratio:auto;border-radius:0}
.daily-shelf .cover-link :deep(.daily-cover svg){width:100%;height:100%;max-height:clamp(210px,30cqw,350px)}
.daily-shelf[data-layout=list] .magazine-edition{grid-template-columns:minmax(185px,32%) minmax(0,1fr);border-block-color:var(--shelf-rule);border-top:1px solid var(--shelf-rule);padding-inline:clamp(0px,4cqw,50px)}
.daily-shelf[data-layout=list] .cover-link{grid-area:1/1;aspect-ratio:.83;position:relative;isolation:isolate;border:1px solid var(--shelf-rule);padding:24px 25px;display:flex;flex-direction:column;justify-content:space-between;align-items:flex-start;background:var(--paper,var(--ui-page))}
.daily-shelf[data-layout=list] .cover-link::before{content:"";position:absolute;inset:11px;border:1px solid var(--shelf-rule);outline:1px solid var(--ui-line);outline-offset:3px;pointer-events:none}
.daily-shelf[data-layout=list] .cover-link .daily-cover.large{width:72%;height:62%;background:none;align-self:center;color:var(--ui-accent)}
.daily-shelf .plate-number{font-size:13px;letter-spacing:.08em}
.daily-shelf .plate-footer{display:flex;width:100%;justify-content:space-between;color:var(--copper,#97623b);font-size:12px;gap:8px;white-space:normal}
.daily-shelf[data-layout=list] .magazine-edition .title::after{content:"";display:block;width:64px;border-block-end:1px solid var(--shelf-rule);margin-top:16px}
.daily-shelf .heading{padding:0 0 13px;border-bottom:1px solid var(--ui-line)}
.daily-shelf .magazine-edition+.shelf-controls{padding-top:24px}
.daily-shelf .magazine-edition+.shelf-controls>.heading{border:0}
.daily-shelf[data-layout=magazine] .magazine-edition+.shelf-controls{border:0;margin-bottom:12px}
@media(min-width:1150px) and (min-height:805px){
  .daily-shelf[data-layout=magazine] .magazine-edition{padding-bottom:clamp(62px,calc(60vh - 395px),212px)}
}
.daily-shelf .heading h2{font-size:19px}
.daily-shelf .heading h2 small{padding-left:6px;white-space:nowrap}
.daily-shelf .topics{gap:5px 8px}
.daily-shelf .topics button{font-size:13px;color:var(--ui-muted);border-radius:5px;white-space:normal;overflow-wrap:anywhere;padding:3px 11px;max-width:min(100%,18em)}
.daily-shelf .topics button[aria-pressed=true]{background:var(--ui-surface);color:var(--ui-ink);font-weight:600}
.daily-shelf.local-edition .topics button[aria-pressed=true]{background:var(--brand-ink);color:var(--ui-on-accent)}
.daily-shelf .topics .all-issues{padding-right:0;border-left:1px solid var(--ui-line);border-radius:0;color:var(--ui-accent)}
.daily-shelf .shelf-tools{gap:5px 9px;padding:11px 0;font-size:13px;color:var(--ui-muted)}
.daily-shelf .shelf-actions{gap:5px 9px}
.daily-shelf .shelf-controls:not(.inline) .shelf-actions{display:contents}
.daily-shelf .shelf-controls.inline{display:flex;flex-wrap:wrap;align-items:center;gap:10px 12px;padding-bottom:12px;border-bottom:1px solid var(--ui-line);margin:0 0 14px}
.daily-shelf .shelf-controls.inline :is(.heading,.shelf-tools){display:contents}
.daily-shelf .inline .heading h2{margin-right:auto}
.daily-shelf .inline .heading h2 small{font-size:12px;font-weight:400}
.daily-shelf .inline .topics{order:2;margin-left:auto}
.daily-shelf .inline .search-area{flex:0 1 147px;min-width:124px}
.daily-shelf .inline .search-area input{font-size:13px;padding:5px 6px 5px 32px;background:transparent;border-color:transparent}
.daily-shelf .inline .search-area input:is(:focus,:hover){border-color:var(--ui-line);background:var(--paper)}
.daily-shelf .inline .filter-toggle{gap:5px;font-size:13px;color:var(--ui-muted)}
.daily-shelf .inline :is(.shelf-actions,.distant){order:3;flex-basis:100%;margin:0}
.daily-shelf .inline .shelf-actions{padding-top:8px;border-top:1px solid var(--ui-line)}
.daily-shelf .shelf-tools .plain{padding:5px}
.daily-shelf .shelf-tools button[aria-expanded=true]{color:var(--ui-accent);background:var(--chosen)}
.daily-shelf .layouts{gap:3px}
.daily-shelf .layouts button[aria-pressed=true]{background:var(--chosen);color:var(--ui-accent)}
.daily-shelf .filters{padding-bottom:14px;border-bottom:1px solid var(--ui-line)}
.daily-shelf .distant{margin-bottom:12px}
.daily-shelf .distant .link{white-space:normal;text-align:left;overflow-wrap:anywhere}
.daily-shelf .entry .issue svg{vertical-align:middle;width:14px;height:14px}
.daily-shelf .search-area{position:relative;min-width:min(245px,100%)}
.daily-shelf .search-area svg{position:absolute;top:50%;transform:translateY(-50%);left:10px;color:var(--ui-muted);pointer-events:none}
.daily-shelf .search-area input{padding:6px 10px 6px 35px;color:var(--ui-ink);background:var(--paper)}
.filters select{width:auto;max-width:180px;text-overflow:ellipsis}
.daily-shelf .entry{gap:18px;padding:15px 0;border-bottom:1px solid var(--ui-line)}
.daily-shelf .entry .issue,.daily-shelf .columns .item-discipline{color:var(--copper);font-weight:600}
.daily-shelf .local-list .item-discipline{color:var(--pine)}
.daily-shelf .local-list .entry{padding:15px 0 19px;scroll-margin-top:12px}
.daily-shelf .local-list .entry:focus-visible{outline:2px solid var(--ui-focus);outline-offset:4px}
.daily-shelf .local-list .title{margin:2px 0 5px}
.daily-shelf .local-list .issue{font-family:var(--shelf-serif);letter-spacing:.055em}
.daily-shelf .local-list .item-bookmark{margin-left:auto;color:var(--ui-muted);padding:3px 5px;min-height:24px}
.daily-shelf .local-list .item-meta:empty{display:none}
.daily-shelf .local-list .item-meta{gap:3px 12px}
.daily-shelf .local-list .item-meta small{font-size:12px}
.daily-shelf .local-list .item-meta .stamp::before{content:'·';margin-right:12px}
.daily-shelf .local-list .item-meta .item-discipline::before{content:'·';margin-right:12px}
.daily-shelf .local-list .entry:last-child{border-bottom:0}
.daily-shelf .item-bookmark[aria-pressed=true]{color:var(--copper)}
.daily-shelf .local-list .lead,.daily-shelf .columns .lead{color:var(--ui-muted);line-height:1.85}
.daily-shelf .local-list .entry .lead:last-of-type{margin-bottom:0}
.daily-shelf .local-list .lead+.item-meta:not(:empty){margin-top:6px}
.daily-shelf .columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,max(28%,242px)),1fr));row-gap:24px;padding:22px 0}
.daily-shelf .columns .entry{display:block;padding:0 22px;border-bottom:none;border-left:1px solid var(--ui-line);min-width:0}
.daily-shelf .columns .entry:nth-child(3n+1){border-left:0;padding-left:0}
.daily-shelf .columns .entry:nth-child(3n){padding-right:0}
.daily-shelf .columns .entry:only-child{padding-inline:0}
.daily-shelf .columns .title{margin:6px 0}
.daily-shelf .columns .stamp{font-size:12px}
.daily-shelf .columns .more{grid-column:1/-1}
.daily-shelf .chronology .entry{border-color:var(--shelf-rule);padding:12px 0}
.daily-shelf .chronology .entry>.grow{display:grid;grid-template-columns:6em 1fr auto;align-items:center;gap:0 12px}
.daily-shelf .chronology .item-meta:first-child{display:contents}
.daily-shelf .chronology .issue{grid-area:1/1}
.daily-shelf .chronology .stamp{grid-area:1/3}
.daily-shelf .chronology .title{grid-area:1/2;font-weight:400}
.daily-shelf .chronology .item-meta:last-child{grid-column:2/-1}
.daily-shelf[data-layout=magazine] .entry .title,.daily-shelf .chronology .title{font-family:var(--shelf-serif);font-size:19px;font-weight:bold}
.daily-shelf[data-layout=compact] .entry{padding:10px 0}
.daily-shelf[data-layout=compact] .entry .title{font-size:16px;padding:0}
.daily-shelf .title{display:block;white-space:normal;text-align:left;font-size:18px;font-weight:600;padding:4px 0;overflow-wrap:anywhere}
.daily-shelf button.title:hover{color:var(--ui-accent);background:none}
.daily-shelf .lead{line-height:1.7;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;margin:2px 0 7px}
.daily-shelf .match span{margin-right:10px;color:var(--ui-accent);font-size:13px}
.daily-shelf .item-meta{gap:3px 14px}
.daily-shelf .item-meta .link{font-size:13px;padding:2px 0}
.daily-shelf .results.searching{display:grid;grid-template-columns:minmax(265px,2fr) minmax(0,3fr);align-items:start;gap:22px;padding-top:20px}
.daily-shelf .searching .archive{border:1px solid var(--ui-line);border-radius:5px;background:var(--ui-control)}
.daily-shelf .searching .entry{padding:15px 18px;gap:9px}
.daily-shelf .searching .entry:last-child{border-bottom:none}
.daily-shelf .searching .entry.selected{background:var(--ui-surface);box-shadow:inset 3px 0 var(--ui-accent)}
.daily-shelf .searching .entry .title{font-size:17px}
.daily-shelf .searching .entry .lead{font-size:14px;color:var(--ui-muted)}
.daily-shelf .searching .select-match{font-size:13px;padding:3px}
.daily-shelf .match-preview{position:sticky;top:10px;max-height:calc(100vh - 112px);overflow:auto;background:var(--paper,var(--ui-control));padding:clamp(18px,2.8cqw,33px);border:1px solid var(--shelf-rule);border-radius:5px}
.daily-shelf .match-preview .daily-cover{width:100%;aspect-ratio:2.4;display:grid;place-items:center;margin-bottom:22px}
.daily-shelf .match-preview :deep(.daily-cover svg){max-height:25cqw}
.daily-shelf .match-preview h2{margin:14px 0;font:700 clamp(23px,2.7cqw,32px)/1.5 var(--shelf-serif);text-wrap:pretty}
.daily-shelf .match-preview p{font:17px/1.9 var(--shelf-serif);white-space:pre-wrap;user-select:text}
.daily-shelf .match-preview .hit-detail p{max-height:24vh;overflow:auto}
.daily-shelf .hit-detail{border-inline-start:2px solid var(--shelf-rule);padding-left:15px}
.daily-shelf .hit-detail small{display:block;margin-bottom:5px;color:var(--copper,#97623b)}
.daily-shelf .preview-action{border-top:1px solid var(--ui-line);margin-top:24px;padding-top:17px}
.daily-shelf .preview-action small{min-width:125px}
.daily-shelf .settings{padding:18px;background:var(--ui-surface);border-radius:7px;margin:17px 0}
.daily-shelf .source-settings,.daily-shelf .feedback-settings{display:grid;gap:7px;min-width:0}
.daily-shelf .source-path{margin:4px 0}
.daily-shelf .source-path input.grow{flex:1 1 260px}
.daily-shelf .feedback-settings{border-top:1px solid var(--ui-line);padding-top:16px}
.daily-shelf .feedback-settings summary{cursor:pointer;color:var(--ui-accent);font-size:13px;width:fit-content}
.daily-shelf .feedback-settings details small{display:block;margin-top:5px}
.daily-shelf .bottom,.daily-shelf .more,.daily-shelf .no-results,.daily-shelf .error-text{margin:16px 0}
@container daily (max-width:790px){
  .daily-shelf .entry{gap:14px}
  .daily-shelf .local-source{grid-template-columns:minmax(0,1fr);gap:13px}
  .daily-shelf .shelf-tools .search-area{flex-basis:100%}
  .daily-shelf .filters select{flex:1;max-width:100%}
  .daily-shelf .magazine-edition{grid-template-columns:minmax(0,1fr) minmax(170px,34%);gap:18px}
  .daily-shelf .magazine-edition .edition-lead{font-size:15px}
  .daily-shelf .columns{grid-template-columns:repeat(2,minmax(0,1fr))}
  .daily-shelf .columns .entry:nth-child(odd){border-left:0;padding:0 16px 0 0}
  .daily-shelf .columns .entry:nth-child(even){border-left:1px solid var(--ui-line);padding:0 0 0 16px}
  .daily-shelf .results.searching{display:block}
  .daily-shelf .searching .select-match,.daily-shelf .match-preview{display:none}
  .daily-shelf .chronology .entry>.grow{display:block}
  .daily-shelf .chronology .item-meta:first-child{display:flex}
  .daily-shelf[data-layout=list] .magazine-edition{padding-inline:0}
}
@container daily (max-width:590px){
  .daily-shelf .source-actions{gap:8px}
  .daily-shelf .source-actions button{font-size:13px;padding-inline:10px}
  .daily-shelf .topics{gap:4px}
  .daily-shelf .topics button{padding-inline:8px}
  .daily-shelf .shelf-tools{gap:4px}
  .daily-shelf .source-path input.grow{flex-basis:100%}
  .daily-shelf .magazine-edition{display:flex;flex-direction:column-reverse;align-items:stretch}
  .daily-shelf .cover-link,.daily-shelf[data-layout=list] .cover-link{height:164px;min-height:0;aspect-ratio:auto}
  .daily-shelf .cover-link :deep(.daily-cover svg){max-height:142px}
  .daily-shelf .entry{gap:12px}
  .daily-shelf .columns{display:block;padding:0}
  .daily-shelf .columns .entry:nth-child(n){padding:15px 0;border:0;border-bottom:1px solid var(--ui-line)}
  .daily-shelf .entry .result-open{display:none}
  .daily-shelf .filters select{flex-basis:130px}
}
</style>
