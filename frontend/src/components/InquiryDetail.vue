<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {
  Archive,ArchiveRestore,ArrowLeft,ArrowRight,BookOpen,ChevronDown,ChevronLeft,
  Clock3,Compass,FileText,FlaskConical,History,Link2,MessageSquareText,MoreHorizontal,
  NotebookPen,PanelRightClose,PanelRightOpen,Pause,PencilLine,Pin,PinOff,Play,Plus,Save,Scale,Undo2
} from 'lucide-vue-next'
import {
  canOpenInquirySource,captureInquiry,guardInquiryExit,inquiryBack,inquiryDate,inquiryError,inquiryFocus,inquiryPosition,inquiryReady,
  inquirySourceAction,inquiryStates,InquiryNotice,openInquiry,openInquirySource,previewInquirySource,sourceKinds,sourcePlace,
  type ComparisonView,type InquiryEvidence,type InquiryMode,type InquirySource
} from '../inquiry'
import {editInquiry} from '../inquiryEditor'
import InquiryCompare from './InquiryCompare.vue'
import InquiryEdit from './InquiryEdit.vue'
import InquiryExplore from './InquiryExplore.vue'
import InquiryOverlay from './InquiryOverlay.vue'

const props=defineProps<{id:string;mode:InquiryMode}>()
const {doc,latest,draft,loading,error,message,notice,dirty,saved,frozen,busy,readOnly,unknown,conflict,
  flush,apply,retry,load,resolve}=editInquiry(props.id)
const page=ref<HTMLElement>(),heading=ref<HTMLElement>(),sheet=ref<HTMLElement>(),research=ref<HTMLElement>()
const writing=ref<HTMLTextAreaElement>(),recallField=ref<HTMLTextAreaElement>()
const initial=props.mode==='detail'&&inquiryPosition.value?.id===props.id?inquiryPosition.value:undefined
const mode=ref<InquiryMode>(props.mode)
const side=ref(initial?.side||0),left=ref(initial?.left||''),right=ref(initial?.right||'')
const comparison=ref<ComparisonView>(initial?.comparison??{selections:{},offsets:{},trail:[],returnTop:0,fromExplore:false})
const expanded=ref(false),writingOpen=ref(false),researchOpen=ref(false)
const checkPrevious=ref(false)
watch(writingOpen,()=>{checkPrevious.value=false})
const sidebar=ref<HTMLElement>(),sourcePanel=ref<HTMLElement>(),sourceToggle=ref<HTMLButtonElement>()
const drawer=ref(initial?.drawer??false),showMore=ref(false),showConflict=ref(false),showHistory=ref(false),recall=ref('')
const recalling=ref(false),discardRecall=ref(false)
protectDraft('个人解释',()=>dirty.value?[draft.draft,draft.draftReason,draft.draftUncertain]:undefined)
protectDraft('本次回想',()=>recall.value?[recall.value]:undefined)
const tool=ref<''|'edit'|'check'|'evidence'|'link'|'next'>(''),item=shallowRef<InquiryEvidence>()
const feedback=ref(''),lastSavedEvidence=ref('')
const evidence=computed(()=>doc.value?.evidence.filter(e=>!e.removed)||[])
const removed=computed(()=>doc.value?.evidence.filter(e=>e.removed)||[])
const versions=computed(()=>doc.value?.versions.filter(v=>v.kind==='explain')||[])
const current=computed(()=>versions.value.at(-1))
const hasThought=computed(()=>!!(doc.value?.current.trim()||doc.value?.initial.trim()))
const hasDraft=computed(()=>!!(draft.draft||draft.draftReason||draft.draftUncertain||draft.draftEvidenceIds.length))
const old=computed(()=>doc.value?.versions.slice().reverse()||[])
const hasSources=computed(()=>!!(evidence.value.length||removed.value.length||doc.value?.trail.length))
async function toggleSources(){
  drawer.value=!drawer.value
  await nextTick()
  if(!drawer.value){sourceToggle.value?.focus();return}
  revealSources()
}
function revealSources(){
  const panel=sourcePanel.value
  if(!panel)return
  if(sidebar.value&&getComputedStyle(sidebar.value).position==='sticky')sidebar.value.scrollTop=panel.offsetTop
  else panel.scrollIntoView({block:'start'})
  panel.focus({preventScroll:true})
}
watch(sourcePanel,(panel,_,cleanup)=>{
  if(!panel||!sidebar.value)return
  const rail=sidebar.value
  let wasSticky=getComputedStyle(rail).position==='sticky'
  const observer=new ResizeObserver(()=>{
    const sticky=getComputedStyle(rail).position==='sticky'
    if(sticky!==wasSticky&&panel.contains(document.activeElement)){
      if(!sticky)panel.scrollIntoView({block:'start'})
      else sourceToggle.value?.scrollIntoView({block:'nearest'})
    }
    wasSticky=sticky
  })
  observer.observe(rail)
  cleanup(()=>observer.disconnect())
},{flush:'post'})
const sourcePosition=()=>({drawer:drawer.value,sideTop:sidebar.value?.scrollTop||0})
const recentVersions=computed(()=>versions.value.map((v,index)=>({...v,order:index+1})).slice(-2).reverse())
const beforeExplore=ref(0)
const merged=computed(()=>doc.value?.related.find(link=>link.relation==='mergedInto'))
const comparisonAvailable=computed(()=>!!doc.value&&(!!doc.value.initial.trim()||!!doc.value.source||
  !!doc.value.versions.length||!!doc.value.checks.length||!!evidence.value.length||!!doc.value.trail.length))
const mergedSources=computed(()=>new Set(evidence.value.filter(e=>e.upstream.trim()&&evidence.value.some(o=>
  e.id!==o.id&&o.upstream.trim()===e.upstream.trim())).map(e=>e.upstream.trim())))
const relationLabel={merged:'已合并的原问题',mergedInto:'所属主问题',related:'相关问题',parent:'主问题',child:'子问题'}
const evidenceById=(id:string)=>doc.value?.evidence.find(e=>e.id===id)
function remember(){
  if(!inquiryReady.value||inquiryPosition.value&&inquiryPosition.value.id!==props.id&&returning)return
  const panel=mode.value==='recall'?'recall':mode.value==='compare'?'compare':researchOpen.value?'research':writingOpen.value?'writing':showHistory.value?'history':''
  inquiryPosition.value={id:props.id,scroll:page.value?.scrollTop||0,panel,left:left.value,right:right.value,side:side.value,
    comparison:panel==='compare'?comparison.value:undefined,...sourcePosition()}
}
onBeforeUnmount(remember)
watch(doc,async(row,previous)=>{
  if(!row)return
  if(!previous){
    writingOpen.value=hasDraft.value||initial?.panel==='writing'
    expanded.value=!!(row.draftReason||row.draftUncertain||row.draftEvidenceIds?.length)
    researchOpen.value=initial?.panel==='research';showHistory.value=initial?.panel==='history'
    if(initial?.panel==='compare'&&mode.value!=='recall')mode.value='compare'
    await nextTick()
    if(initial&&page.value&&mode.value!=='recall'){
      page.value.scrollTop=initial.scroll
      if(sidebar.value)sidebar.value.scrollTop=initial.sideTop||0
      if(initial.panel==='clues'){
        const clue=research.value?.querySelector<HTMLButtonElement>('.iq-suggestion button')
        if(clue){
          research.value?.scrollIntoView({block:'start'})
          clue.focus({preventScroll:true})
        }else feedback.value='这条线索已经变化，请刷新问题列表后再看。'
      }
    }
    if(mode.value==='recall')(hasThought.value?recallField:writing).value?.focus()
    return
  }
  const added=row.evidence.find(e=>!e.removed&&!previous.evidence.some(x=>x.id===e.id&&!x.removed))
  if(added){
    lastSavedEvidence.value=added.id;drawer.value=true
    await nextTick()
    if(!researchOpen.value&&sourcePanel.value&&!document.querySelector('dialog[open]'))revealSources()
  }
})
function update(fields:Record<string,unknown>){
  showMore.value=false
  void apply({action:'edit',...fields})
}
function sourceLink(source:InquirySource){
  if(source.kind!=='daily'&&canOpenInquirySource(source)){
    inquiryFocus.value={id:props.id,title:doc.value!.title}
    openInquirySource(source)
  }else previewInquirySource(source,props.id)
}
function sourceNature(e:InquiryEvidence){
  const nature=e.nature==='未知'?'':e.nature
  if(e.source.kind==='personal')return ['手录内容',nature].filter(Boolean).join(' · ')
  return nature||sourceKinds[e.source.kind]||'来源待核'
}
async function readyToLeave(){
  try{await flush();return true}catch(e){feedback.value=inquiryError(e);return false}
}
async function navigate(id=''){
  if(!await readyToLeave())return
  if(id)inquiryBack.value=[...inquiryBack.value,{id:props.id,mode:mode.value,scroll:page.value?.scrollTop||0,...sourcePosition()}]
  else inquiryBack.value=[]
  openInquiry(id)
}
let returning=false
async function back(){
  if(!await readyToLeave())return
  const stack=inquiryBack.value
  const last=stack.at(-1)
  if(last){
    returning=true
    inquiryBack.value=stack.slice(0,-1)
    inquiryPosition.value={id:last.id,panel:'',scroll:last.scroll,left:'',right:'',side:0,drawer:last.drawer,sideTop:last.sideTop}
    openInquiry(last.id,last.mode)
  }else openInquiry()
}
async function edit(kind:typeof tool.value,evidence?:InquiryEvidence){
  showMore.value=false
  if(!await readyToLeave())return
  error.value='';feedback.value='';item.value=evidence;tool.value=kind
}
async function add(source?:InquirySource){
  if(!await readyToLeave())return
  captureInquiry(source,'evidence',{questionId:props.id})
}
function related(parent:boolean){
  if(!doc.value)return
  showMore.value=false
  captureInquiry(undefined,'new',{...(parent?{parentId:props.id}:{relatedId:props.id}),onSaved:row=>{void navigate(row.id)}})
}
function editAction(command:{action:string;[key:string]:unknown}){
  void apply(command,()=>{tool.value='';item.value=undefined})
}
async function write(evidenceId?:string){
  if(evidenceId&&!draft.draftEvidenceIds.includes(evidenceId))draft.draftEvidenceIds=[...draft.draftEvidenceIds,evidenceId]
  if(evidenceId)expanded.value=true
  writingOpen.value=true;await nextTick()
  writing.value?.focus();writing.value?.scrollIntoView({block:'center'})
}
function revise(){
  if(current.value&&!hasDraft.value){
    draft.draft=current.value.text
    draft.draftEvidenceIds=current.value.evidenceIds.filter(id=>evidence.value.some(e=>e.id===id))
  }
  void write()
}
async function explore(next=!researchOpen.value){
  if(next)beforeExplore.value=page.value?.scrollTop||0
  researchOpen.value=next;showMore.value=false
  await nextTick()
  if(page.value)page.value.scrollTop=next?0:beforeExplore.value
  if(next)research.value?.focus({preventScroll:true})
}
function explain(ids:string[]=[]){
  if(!draft.draft.trim())return
  const selected=[...new Set([...draft.draftEvidenceIds,...ids])].filter(id=>evidence.value.some(e=>e.id===id))
  void apply({action:'explain',text:draft.draft.trim(),reason:draft.draftReason.trim(),uncertain:draft.draftUncertain.trim(),
    evidenceIds:selected},()=>{
      writingOpen.value=false;expanded.value=false;lastSavedEvidence.value='';mode.value='detail';researchOpen.value=false
      void nextTick(()=>{if(page.value)page.value.scrollTop=0})
    })
}
function note(body:string){
  if(!doc.value)return
  void apply({action:'saveNote',title:('对照笔记 · '+doc.value.title).slice(0,200),text:body},()=>{
    notice.value='已另存到学习资料，并关联到这个问题。'
  })
}
async function compare(first='',second='',source?:InquirySource){
  comparison.value={candidate:source,selections:{},offsets:{},trail:[],returnTop:page.value?.scrollTop||0,fromExplore:researchOpen.value}
  left.value=first;right.value=source?'candidate':second;side.value=0
  mode.value='compare'
  await nextTick()
  if(page.value)page.value.scrollTop=0
}
async function leaveCompare(){
  mode.value='detail';researchOpen.value=comparison.value.fromExplore
  if(draft.draft||draft.draftReason)writingOpen.value=true
  await nextTick()
  if(page.value)page.value.scrollTop=comparison.value.returnTop
}
async function startRecall(){
  showMore.value=false
  if(!await readyToLeave())return
  mode.value='recall';await nextTick()
  if(page.value)page.value.scrollTop=0
  recallField.value?.focus()
}
function leaveRecall(){
  if(recall.value.trim()&&!discardRecall.value){discardRecall.value=true;return}
  if(!hasThought.value)writingOpen.value=hasDraft.value
  mode.value='detail';recall.value='';discardRecall.value=false
}
function saveRecall(){
  if(!hasThought.value||!recall.value.trim()||recalling.value)return
  recalling.value=true
  void apply({action:'recall',text:recall.value.trim()},row=>{
    recall.value='';mode.value='detail';showHistory.value=true;discardRecall.value=false
    const last=row.versions.at(-1)
    if(last&&(row.current||row.initial))void compare(current.value?.id||'initial',last.id)
  }).finally(()=>recalling.value=false)
}
function remove(id:string,restore=false){
  void apply({action:restore?'restoreEvidence':'removeEvidence',evidenceId:id},()=>{
    lastSavedEvidence.value=''
    if(!restore)notice.value='已解除这条关联，原资料和其他问题不受影响。'
  })
}
async function checkConflict(){
  await load(true)
  if(latest.value)showConflict.value=true
}
function accept(keep:boolean){
  resolve(keep);showConflict.value=false;feedback.value=''
}
function keys(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229||e.defaultPrevented)return
  if(e.ctrlKey&&e.key.toLowerCase()==='s'){
    e.preventDefault()
    if(mode.value==='recall'&&hasThought.value)saveRecall()
    else if(!frozen.value)void readyToLeave()
  }
  if(e.key==='Escape'){
    if(showMore.value){showMore.value=false;return}
    if((e.target as HTMLElement).closest('textarea,input,select'))return
    if(mode.value==='compare')void leaveCompare()
    else if(mode.value==='recall')leaveRecall()
    else if(researchOpen.value)void explore(false)
  }
}
guardInquiryExit(async()=>{if(recall.value.trim())throw new InquiryNotice('请先保存或取消这次回想，输入仍在页面中。')})
</script>
<template>
  <main ref="page" class="ui iq iq-detail inquiry-page" @keydown="keys">
    <div v-if="!doc&&loading" class="blank" role="status">正在读取这个问题…</div>
    <section v-if="message||feedback||latest" class="iq-line iq-alert" role="alert">
      <span class="error-text">{{message||feedback||'另一窗口修改了问题，请先核对最新版。'}}</span>
      <button v-if="unknown" :disabled="busy" @click="retry">核对本次保存</button>
      <button v-else-if="conflict||latest" :disabled="loading" @click="checkConflict">对照最新记录</button>
      <button v-else-if="!doc" @click="load()">重新读取</button>
      <button v-else-if="dirty" @click="readyToLeave">重试保存草稿</button>
      <button v-if="!doc" class="link" @click="openInquiry()">回到我的问题</button>
    </section>
    <template v-if="doc">
      <div v-if="mode==='detail'&&!researchOpen" class="iq-line iq-crumb">
        <div class="iq-row">
          <button class="link" @click="back"><ArrowLeft/>{{inquiryBack.length?'上一个问题':'我的问题'}}</button>
          <button v-if="inquiryBack.length" class="link" @click="navigate()">全部问题</button>
        </div>
        <small v-if="saved" role="status">{{saved}}</small>
        <div class="iq-controls" v-if="!readOnly">
          <button class="plain" :disabled="frozen" @click="update({pinned:!doc.pinned})"><PinOff v-if="doc.pinned"/><Pin v-else/>{{doc.pinned?'取消置顶':'置顶'}}</button>
          <button class="plain" aria-label="问题选项" :aria-expanded="showMore" @click="showMore=!showMore"><MoreHorizontal/></button>
        </div>
      </div>
      <div v-if="showMore&&mode==='detail'&&!researchOpen" class="iq-row iq-actions">
        <button class="plain" :disabled="frozen" @click="edit('edit')"><PencilLine/>修改问题</button>
        <button v-if="hasThought" class="plain" :disabled="frozen" @click="startRecall"><History/>重新想想</button>
        <button class="plain" :disabled="frozen" @click="edit('next')"><MessageSquareText/>给下次留话</button>
        <button v-if="doc.next&&doc.nextDone" class="plain" :disabled="frozen" @click="update({nextDone:false})">重新打开留话</button>
        <button class="plain" :disabled="frozen" @click="related(true)"><Plus/>拆出子问题</button>
        <button class="plain" :disabled="frozen" @click="related(false)">记录相关问题</button>
        <button class="plain" :disabled="frozen" @click="edit('link')"><Link2/>关联或合并</button>
        <button v-if="doc.status!=='exploring'" class="plain" :disabled="frozen" @click="update({status:'exploring',paused:false,archived:false})">
          <Compass/>{{doc.status==='new'?'开始探索':'重新探索'}}
        </button>
        <button class="plain" :disabled="frozen" @click="update({paused:!doc.paused})"><Play v-if="doc.paused"/><Pause v-else/>{{doc.paused?'继续探索':'暂时放下'}}</button>
        <button class="plain" :disabled="frozen" @click="update({archived:!doc.archived})"><ArchiveRestore v-if="doc.archived"/><Archive v-else/>{{doc.archived?'取消归档':'归档'}}</button>
      </div>
      <section v-if="mode==='recall'&&!hasThought" class="iq-recall iq-column">
        <div class="iq-line"><span class="iq-caption">第一次解释</span><button class="link" @click="leaveRecall"><ChevronLeft/>回到问题</button></div>
        <h1>{{doc.title}}</h1>
        <template v-if="writingOpen">
          <p class="iq-subtle">这个问题已有草稿，还没有确认过解释。继续整理后再保存第一版。</p>
          <button class="primary" :disabled="frozen" @click="leaveRecall();write()">继续草稿</button>
        </template>
        <template v-else>
          <p class="iq-subtle">先用自己的话写下现在的理解。今后再回想时，可以和这一版对照。</p>
          <textarea ref="writing" v-model="draft.draft" aria-label="第一版解释" rows="8" maxlength="20000" :disabled="frozen"/>
          <div class="iq-line"><small>{{saved||'自动保存草稿'}}</small><button class="primary" :disabled="frozen||!draft.draft.trim()" @click="explain()"><Save/>保存第一版解释</button></div>
        </template>
      </section>
      <section v-else-if="mode==='recall'" class="iq-recall iq-column">
        <div class="iq-line"><span class="iq-caption">重新想一想</span><button class="link" @click="leaveRecall"><ChevronLeft/>回到问题</button></div>
        <h1>{{doc.title}}</h1>
        <p class="iq-subtle">先不看过去的答案。试着用自己的话解释，保存后再对照。</p>
        <textarea ref="recallField" v-model="recall" aria-label="我的回想" rows="8" maxlength="20000" :disabled="frozen" @input="discardRecall=false"/>
        <div v-if="discardRecall" class="iq-row iq-hint"><span>还没有保存本次回想。</span><button @click="discardRecall=false">继续写</button><button @click="leaveRecall">放弃本次回想</button></div>
        <div class="iq-line"><small>回想单独保存，不替换原有解释，也不计入正式作答。</small><button class="primary" :disabled="frozen||!recall.trim()" @click="saveRecall">保存并对照 <ArrowRight/></button></div>
      </section>
      <InquiryCompare v-else-if="mode==='compare'" :doc="doc" :locked="frozen" :view="comparison" :saved="saved"
        v-model:left="left" v-model:right="right" v-model:side="side" v-model:text="draft.draft" v-model:reason="draft.draftReason"
        @back="leaveCompare" @note="note" @save="explain" @reference="add"/>
      <div v-else class="iq-study" :class="{rich:hasSources&&drawer&&!researchOpen,discover:researchOpen}">
        <article ref="sheet" v-show="!researchOpen" class="iq-paper">
          <div ref="heading" class="iq-column iq-title-block">
            <div class="iq-line">
              <span v-if="doc.source" class="iq-brass iq-origin"><Clock3/> {{sourcePlace(doc.source)}}</span>
              <small v-else>随手记下 · {{inquiryDate(doc.createdAt)}}</small>
              <span class="iq-metadata">{{doc.archived?'已归档 · ':doc.paused?'暂时放下 · ':''}}{{inquiryStates[doc.status]}}{{versions.length?' · 第 '+versions.length+' 版':''}}</span>
            </div>
            <h1>{{doc.title}}</h1>
            <div v-if="hasSources" class="iq-row iq-source-switch">
              <button ref="sourceToggle" class="link" :aria-expanded="drawer" :aria-label="drawer?'收起证据栏':'展开证据栏'" @click="toggleSources">
                <PanelRightClose v-if="drawer"/><PanelRightOpen v-else/>{{drawer?'收起证据栏':'展开证据栏'}}
              </button>
              <small>{{evidence.length}} 条证据<span v-if="doc.trail.length"> · {{doc.trail.length}} 份串读资料</span><span v-if="removed.length"> · {{removed.length}} 条已解除</span></small>
            </div>
            <blockquote v-if="doc.source?.quote" class="iq-quote iq-prose">{{doc.source.quote}}</blockquote>
            <div v-if="merged" class="iq-hint">已合并，原记录完整保留。<button class="iq-inline" @click="navigate(merged.id)">查看主问题「{{merged.title}}」</button></div>
            <div v-if="doc.next&&!doc.nextDone" class="iq-hint">
              <div class="iq-line"><b>上次留给自己的一句话</b><div class="iq-controls" v-if="!readOnly"><button class="link" @click="edit('next')">修改</button><button class="link" @click="update({nextDone:true})">已处理</button></div></div>
              <p class="iq-prose">{{doc.next}}</p>
            </div>
          </div>
          <section v-if="doc.initial.trim()" class="iq-folio-row iq-initial">
            <time>{{inquiryDate(doc.createdAt)}}</time>
            <div><h2>最初的想法</h2><p class="iq-prose">{{doc.initial}}</p></div>
          </section>
          <button v-if="current&&writingOpen&&!readOnly" class="iq-inline show-current" :aria-expanded="checkPrevious" @click="checkPrevious=!checkPrevious">
            <ChevronDown/>{{checkPrevious?'收起上一版':'对照上一版理解'}} · {{inquiryDate(current.createdAt)}}
          </button>
          <section v-if="current&&(!writingOpen||readOnly||checkPrevious)" class="iq-folio-row iq-current">
            <time>{{inquiryDate(current.createdAt)}}</time>
            <div>
              <h2>当前理解</h2>
              <p class="iq-prose">{{current.text}}</p>
              <p v-if="current.reason" class="iq-subtle">改变的原因　{{current.reason}}</p>
              <p v-if="current.uncertain" class="iq-subtle">还没想清楚　{{current.uncertain}}</p>
              <button v-for="eid in current.evidenceIds" :key="eid" class="iq-inline iq-citation" @click="evidenceById(eid)&&previewInquirySource(evidenceById(eid)!.source,doc.id)">
                {{evidenceById(eid)?.removed?'原关联已解除 · ':''}}{{sourcePlace(evidenceById(eid)?.source)}}
              </button>
            </div>
          </section>
          <div v-if="lastSavedEvidence&&!readOnly" class="iq-hint iq-line">
            <span>{{hasThought?'这条证据改变了你的想法吗？':'根据这条证据，你能先解释哪一点？'}}</span>
            <div class="iq-row"><button class="link" @click="write(lastSavedEvidence)">引用这条证据</button>
              <button v-if="hasThought" class="link" @click="compare('',lastSavedEvidence)">和原想法对照</button>
              <button class="plain" @click="lastSavedEvidence=''">暂不整理</button>
            </div>
          </div>
          <section v-if="writingOpen&&!readOnly" class="iq-column iq-writing">
            <div class="iq-line"><h2>{{current?'新的理解':'我现在的理解'}}</h2><small>{{saved||'自动保存草稿 · 确认后建立版本'}}</small></div>
            <textarea ref="writing" v-model="draft.draft" maxlength="20000" rows="5" aria-label="解释草稿" :disabled="frozen"
              placeholder="你现在会怎样解释？已确认的部分是什么？"/>
            <button class="iq-inline" :aria-expanded="expanded" @click="expanded=!expanded">{{expanded?'收起':'补充'}}改变原因、疑问和依据 <ChevronDown/></button>
            <template v-if="expanded">
              <label>改变的原因<textarea v-model="draft.draftReason" rows="2" maxlength="10000" :disabled="frozen" placeholder="加入了什么条件，或发现了哪一种其他解释？"/></label>
              <label>还存疑的部分<textarea v-model="draft.draftUncertain" rows="2" maxlength="10000" :disabled="frozen" placeholder="要再找到什么证据才能区分？"/></label>
              <fieldset v-if="evidence.length" class="iq-column" :disabled="frozen">
                <legend>引用证据</legend>
                <label v-for="e in evidence" :key="e.id" class="iq-option"><input type="checkbox" :value="e.id" v-model="draft.draftEvidenceIds">{{e.relation}} · {{sourcePlace(e.source)}}</label>
              </fieldset>
            </template>
          </section>
          <div v-if="!readOnly||doc.source" class="iq-row iq-primary-actions">
            <button v-if="!readOnly&&writingOpen" class="primary" :disabled="frozen||!draft.draft.trim()" @click="explain()"><Save/>保存新解释</button>
            <button v-else-if="!readOnly" class="primary" :disabled="frozen" @click="revise"><NotebookPen/>{{hasDraft?'继续草稿':current?'修订当前理解':'写下我的理解'}}</button>
            <button v-if="!readOnly&&comparisonAvailable" @click="compare()"><Scale/>证据对照</button>
            <button v-if="doc.source" class="plain" @click="sourceLink(doc.source)"><FileText/>{{inquirySourceAction(doc.source)}}</button>
            <button v-if="writingOpen&&!readOnly" class="plain" @click="writingOpen=false">收起草稿</button>
          </div>
          <div v-if="!readOnly" class="iq-row iq-tools">
            <button class="link" @click="explore()"><Compass/>带着问题学习</button>
            <button class="link" @click="add()"><Plus/>添加证据</button>
            <button class="link" @click="edit('check')"><FlaskConical/>记录验证</button>
          </div>
          <section v-if="old.length||doc.checks.length" class="iq-column iq-timeline">
            <button class="iq-line iq-history-toggle" :aria-expanded="showHistory" @click="showHistory=!showHistory">
              <h2>我曾经是怎么想的</h2>
              <span class="iq-metadata">{{old.length}} 次解释与回想 · {{doc.checks.length}} 次实践 <ChevronDown/></span>
            </button>
            <div v-if="!showHistory&&recentVersions.length" class="iq-version-outline">
              <div v-for="v in recentVersions" :key="v.id">
                <b>V{{v.order}}</b><span class="iq-overflow">{{v.reason||v.text}}</span>
                <small>{{inquiryDate(v.createdAt)}}</small>
              </div>
            </div>
            <template v-if="showHistory">
              <article v-for="entry in [...old,...doc.checks].sort((a,b)=>b.createdAt.localeCompare(a.createdAt))" :key="entry.id" class="iq-column iq-moment">
                <div class="iq-line"><span class="iq-caption">{{inquiryDate(entry.createdAt)}} · {{'kind' in entry?entry.kind==='recall'?'主动回想':'个人解释':entry.verified?'已验证':'实践记录'}}</span>
                  <button class="link" @click="compare(entry.id,entry.id===current?.id?'':current?.id||'')">对照</button>
                </div>
                <p class="iq-prose">{{entry.text}}</p>
                <p v-if="'basis' in entry" class="iq-subtle">依据　{{entry.basis}}</p>
                <template v-else>
                  <p v-if="entry.reason" class="iq-subtle">改变原因　{{entry.reason}}</p>
                  <p v-if="entry.uncertain" class="iq-subtle">仍有疑问　{{entry.uncertain}}</p>
                </template>
                <button v-for="id in entry.evidenceIds" :key="id" class="iq-inline" @click="evidenceById(id)&&previewInquirySource(evidenceById(id)!.source,doc.id)">
                  {{evidenceById(id)?.removed?'原关联已解除 · ':''}}{{sourcePlace(evidenceById(id)?.source)}}
                </button>
              </article>
            </template>
          </section>
          <section v-if="doc.related.length" class="iq-column iq-related">
            <h2>相关问题</h2>
            <div v-for="link in doc.related" :key="link.id+link.relation" class="iq-line">
              <span class="iq-metadata">{{relationLabel[link.relation]}}</span>
              <button class="iq-inline iq-stretch" @click="navigate(link.id)">{{link.title}}</button>
              <button v-if="!readOnly&&link.relation==='merged'" class="link" :disabled="frozen" @click="apply({action:'unmerge',otherId:link.id,otherRevision:link.revision})">解除合并</button>
              <button v-else-if="!readOnly" class="plain" :disabled="frozen" @click="apply({action:'unlink',otherId:link.id,relation:link.relation})">解除关系</button>
            </div>
          </section>
        </article>
        <div ref="sidebar" class="iq-sidebar">
          <div v-if="!readOnly" ref="research" class="iq-research" tabindex="-1">
            <InquiryExplore :doc="doc" :locked="frozen" :open="researchOpen" @toggle="v=>explore(v)" @capture="add"
              @trail="items=>update({trail:items})" @compare="s=>compare('','',s)"/>
          </div>
        <aside v-if="!researchOpen&&drawer&&hasSources" ref="sourcePanel" tabindex="-1" class="iq-column iq-sources">
          <header class="iq-line">
            <h2><BookOpen/> 证据与资料</h2>
            <button class="link" @click="toggleSources">收起证据</button>
          </header>
          <article v-for="(e,i) in evidence" :key="e.id" class="iq-column iq-evidence">
            <div class="iq-line">
              <span class="iq-caption">来源 {{i+1}} · {{sourceNature(e)}}</span><b class="iq-relation">{{e.relation}}</b>
            </div>
            <button v-if="e.source.kind!=='daily'&&canOpenInquirySource(e.source)" class="iq-inline" title="查看保存的记录" @click="previewInquirySource(e.source,doc.id)">{{sourcePlace(e.source)}}</button>
            <span v-else class="iq-source-title">{{sourcePlace(e.source)}}</span>
            <blockquote v-if="e.source.quote" class="iq-prose">{{e.source.quote}}</blockquote>
            <p v-if="e.note" class="iq-quote">{{e.note}}</p>
            <small v-if="e.upstream">{{mergedSources.has(e.upstream.trim())?'多条记录引用了同一出处　':'原始出处　'}}{{e.upstream}}</small>
            <div class="iq-line">
              <span class="iq-metadata">{{inquiryDate(e.createdAt)}}</span>
              <button class="link" @click="sourceLink(e.source)">{{inquirySourceAction(e.source)}} <ArrowRight/></button>
            </div>
            <div v-if="!readOnly" class="iq-row">
              <button class="link" @click="write(e.id)">引用</button>
              <button class="link" @click="compare('',e.id)">对照</button>
              <button class="link" @click="edit('evidence',e)">整理</button>
              <button class="plain" :disabled="frozen" @click="remove(e.id)">解除关联</button>
            </div>
          </article>
          <details v-if="removed.length">
            <summary>已解除的关联（{{removed.length}}）</summary>
            <div v-for="e in removed" :key="e.id" class="iq-line"><span class="iq-stretch">{{sourcePlace(e.source)}}</span>
              <button v-if="!readOnly" class="link" :disabled="frozen" @click="remove(e.id,true)"><Undo2/>恢复</button></div>
          </details>
          <div v-if="doc.trail.length&&!researchOpen" class="iq-column">
            <h3>专题串读</h3>
            <button v-for="(s,n) in doc.trail" :key="n" class="iq-inline" @click="sourceLink(s)">{{n+1}}　{{s.title}}</button>
          </div>
          <small v-if="evidence.length" class="iq-source-note">证据用于核对推理的前提。是否支持当前解释，由你判断。</small>
        </aside>
        </div>
      </div>
      <InquiryEdit v-if="tool" :type="tool" :doc="doc" :item="item" :locked="frozen" :message="message" :unknown="unknown"
        :conflict="conflict" @close="tool=''" @save="editAction" @retry="retry" @reload="checkConflict"/>
      <InquiryOverlay v-if="latest&&showConflict" title="核对另一窗口的修改" wide @close="showConflict=false">
        <p class="iq-subtle">已暂停自动保存。先比较两个版本，再决定保留哪一份草稿。此前确认的解释不会被删除。</p>
        <div class="iq-columns">
          <section class="iq-column"><h3>本页输入</h3><p>{{doc.title}}</p><p class="iq-prose">{{draft.draft||'草稿为空'}}</p>
            <p>{{draft.draftReason}}</p><p>{{draft.draftUncertain}}</p>
          </section>
          <section class="iq-column"><h3>本机最新版</h3><p>{{latest.title}}</p><p class="iq-prose">{{latest.draft||'草稿为空'}}</p>
            <p>{{latest.draftReason}}</p><p>{{latest.draftUncertain}}</p>
            <p v-if="latest.current" class="iq-subtle">已确认的解释　{{latest.current}}</p>
          </section>
        </div>
        <template #actions>
          <button @click="accept(false)">采用本机草稿</button>
          <button v-if="dirty" class="primary" @click="accept(true)">以本页草稿更新</button>
        </template>
      </InquiryOverlay>
    </template>
  </main>
</template>
<style scoped>
.ui.iq-detail{min-height:0;flex:1;overflow:auto;container-type:inline-size;padding:14px clamp(18px,3vw,52px) 48px}
.iq-detail .iq-crumb,.iq-detail .iq-actions,.iq-detail .iq-alert{width:min(100%,1190px);margin-inline:auto;padding:2px 0 13px}
.iq-detail .iq-crumb .link{padding-inline:0}
.iq-detail .iq-alert{position:sticky;top:0;z-index:4;background:var(--ui-control);padding:12px 15px;border-left:2px solid var(--sd-danger-fg)}
.iq-detail .iq-study{display:grid;grid-template-columns:minmax(0,1fr);gap:0;width:min(100%,940px);margin-inline:auto;border:1px solid color-mix(in srgb,var(--iq-brass) 33%,var(--ui-line));border-radius:5px;background:var(--ui-control);padding:clamp(20px,3.25vw,52px) clamp(22px,4vw,62px);--iq-margin:clamp(84px,9vw,116px)}
.iq-detail .iq-study.rich{grid-template-columns:minmax(0,2.05fr) minmax(300px,1fr);align-items:start;width:min(100%,1190px);gap:clamp(20px,2.5vw,36px);background:none;border:none;padding:4px 0;--iq-margin:0px}
.iq-detail .iq-study.discover{width:min(100%,1100px);border:none;background:none;padding:4px 0;--iq-margin:0px}
.iq-study .iq-paper{min-width:0}
.iq-study.rich .iq-paper,.iq-study.rich .iq-research:has(>section>div),.iq-study.rich .iq-sources{background:var(--iq-paper);border:1px solid var(--ui-line);border-radius:7px}
.iq-study.rich .iq-paper{padding:clamp(23px,2.5vw,40px)}
.iq-study.rich .iq-sidebar{min-width:0;position:sticky;top:0;overflow:auto;max-height:calc(100vh - 117px);overscroll-behavior:contain}
.iq-study.rich .iq-research:has(>section>div){padding:19px 20px;margin:0 0 22px}
.iq-study.rich h1{font-family:var(--font-ui);font-size:clamp(23px,2vw,29px);font-weight:700;letter-spacing:0}
.iq-study.rich h2{font-family:var(--font-ui);font-size:16px}
.iq-study .iq-source-switch{gap:10px}
.iq-study .iq-source-switch button.link{padding-inline:0;font-size:14px}
.iq-study .iq-sources{scroll-margin-top:12px;outline:none}
.iq-study .iq-title-block{gap:15px;padding:1px 0 27px;border-bottom:1px solid var(--ui-line);scroll-margin-top:10px}
.iq-study .iq-title-block>*{margin-left:var(--iq-margin)}
.iq-study .iq-title-block .iq-origin{font-size:13px;overflow-wrap:anywhere}
.iq-study .iq-title-block .iq-origin svg{width:15px;vertical-align:-4px}
.iq-study h1,.iq-recall h1{font:600 clamp(24px,2.2vw,32px)/1.56 var(--iq-serif);color:var(--ui-ink);text-wrap:pretty;letter-spacing:.025em}
.iq-study h2,.iq-recall h2{font:600 19px/1.6 var(--iq-serif);color:var(--ui-ink)}
.iq-study .iq-title-block blockquote{max-height:180px;overflow:auto;color:var(--ui-muted)}
.iq-study .iq-folio-row{display:grid;grid-template-columns:var(--iq-margin) minmax(0,1fr);margin:28px 0}
.iq-study .iq-folio-row time{display:block;color:var(--iq-brass);font-size:13px;font-variant-numeric:tabular-nums;padding-top:6px}
.iq-study .iq-folio-row>div{min-width:0}
.iq-study .iq-folio-row p{margin:10px 0 0}
.iq-study .iq-folio-row .iq-prose{font-size:17px}
.iq-study .iq-folio-row .iq-subtle{white-space:pre-wrap}
.iq-study .iq-current>div{padding:16px 21px;border-left:2px solid var(--ui-accent);background:var(--iq-paper)}
.iq-study .iq-current .iq-citation{display:block;font-size:13px;margin-top:12px}
.iq-study.rich .iq-folio-row{display:flex;flex-direction:column;position:relative;margin:20px 0}
.iq-study.rich .iq-folio-row time{position:absolute;right:18px;top:16px;color:var(--ui-muted);font-size:12px;padding:0}
.iq-study.rich .iq-initial{padding:16px 20px;background:var(--ui-page);border:1px solid var(--ui-line);border-radius:6px}
.iq-study.rich .iq-initial h2{font-weight:500;padding-right:86px;color:var(--ui-muted);font-size:14px}
.iq-study.rich .iq-initial h2::before{content:'';display:inline-block;width:7px;height:7px;background:var(--iq-brass);border-radius:50%;vertical-align:2px;margin-right:8px}
.iq-study.rich .iq-initial .iq-prose{font-size:15px}
.iq-study.rich .iq-initial p{margin-top:5px}
.iq-study.rich .iq-current>div{background:none;border:0;padding:0}
.iq-study.rich .iq-current time{position:static;order:2;align-self:flex-end;margin-top:7px}
.iq-study.rich .iq-current .iq-prose{border:1px solid var(--ui-line);border-radius:6px;padding:13px 16px;min-height:90px;background:var(--ui-control);font-size:16px}
.iq-study.rich .iq-title-block{border-bottom:0;padding-bottom:5px}
.iq-study.rich .iq-title-block>.iq-line :is(small,.iq-inline){color:var(--iq-brass)}
.iq-study .show-current{margin-left:var(--iq-margin);font-size:14px;color:var(--ui-muted)}
.iq-study .show-current[aria-expanded="true"] svg{transform:rotate(180deg)}
.iq-study .iq-writing{margin:26px 0 20px var(--iq-margin);padding:0;gap:12px}
.iq-study.rich .iq-writing textarea{background:var(--ui-control)}
.iq-study .iq-writing textarea{font-size:16px;line-height:1.9;background:var(--iq-paper);min-height:5em;padding:13px 16px}
.iq-study .iq-writing fieldset{gap:8px}
.iq-study .iq-primary-actions,.iq-study .iq-tools,.iq-study .iq-related,.iq-study .iq-timeline,.iq-study .iq-research{margin-left:var(--iq-margin)}
.iq-study .iq-primary-actions{margin-block:24px 12px;gap:9px}
.iq-study .iq-tools{gap:4px 14px}
.iq-study .iq-tools button,.iq-study .iq-related button.link{font-size:13px;padding:4px 0}
.iq-study .iq-research{scroll-margin-block:20px}
.iq-study:not(.discover,.rich) .iq-research:has(>section>div),.iq-study .iq-related,.iq-study .iq-timeline{border-top:1px solid var(--ui-line);padding-top:21px;margin-top:23px}
.iq-study .iq-history-toggle{width:100%;white-space:normal;justify-content:space-between;background:none;border:0;padding:0;text-align:left}
.iq-study .iq-history-toggle svg{vertical-align:middle}
.iq-study .iq-moment{border-left:1px solid var(--ui-line);padding:0 0 9px 18px;gap:7px}
.iq-study .iq-version-outline{border-left:1px solid var(--ui-line);margin-left:6px}
.iq-study .iq-version-outline>div{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:10px;padding:6px 0 6px 18px;align-items:center;font-size:13px;color:var(--ui-muted)}
.iq-study .iq-version-outline .iq-overflow{-webkit-line-clamp:1}
.iq-study .iq-version-outline>div:first-child{color:var(--ui-ink)}
.iq-study .iq-version-outline>div::before{content:'';position:absolute;left:-4px;width:7px;height:7px;border-radius:50%;background:var(--ui-line)}
.iq-study .iq-version-outline>div:first-child::before{background:var(--ui-accent)}
.iq-study .iq-sources{border-top:1px solid var(--ui-line);padding:22px 0 0 var(--iq-margin);margin-top:25px;gap:14px}
.iq-study .iq-sources h2 svg{vertical-align:-3px;color:var(--iq-brass);width:19px;height:19px}
.iq-study.rich .iq-sources{margin-top:0;padding:19px;gap:16px}
.iq-study .iq-source-note{color:var(--iq-brass);padding-top:12px;border-top:1px solid var(--ui-line)}
.iq-study.rich .iq-sources>header{border-bottom:1px solid var(--ui-line);padding-bottom:12px}
.iq-study .iq-evidence{gap:10px;min-width:0}
.iq-study .iq-evidence .iq-source-title{overflow-wrap:anywhere;color:var(--ui-ink);font-weight:500}
.iq-study.rich .iq-evidence{background:var(--ui-page);border:1px solid var(--ui-line);padding:15px 16px 12px;border-radius:6px;gap:8px}
.iq-study .iq-evidence .iq-relation{font-size:12px;color:var(--ui-muted);font-weight:500}
.iq-study .iq-evidence .iq-prose{font-size:15px;line-height:1.85;margin:0;max-height:min(38vh,350px);overflow:auto}
.iq-study .iq-evidence .iq-quote{font-size:14px;padding-left:12px}
.iq-study .iq-evidence .iq-row{gap:4px 11px;border-top:1px solid var(--ui-line);padding-top:6px}
.iq-study .iq-evidence :is(.link,.plain){font-size:13px;padding:3px 0}
.iq-detail .iq-recall{max-width:760px;margin:clamp(22px,6vh,80px) auto 20px;gap:22px}
.iq-detail .iq-recall textarea{font-size:17px;line-height:1.85;padding:18px 20px;background:var(--iq-paper)}
@container(max-width:850px){
  .iq-detail .iq-study.rich{grid-template-columns:minmax(0,1fr);gap:18px}
  .iq-detail .iq-study.rich .iq-sidebar{position:static;max-height:none}
}
@container(max-width:680px){
  .iq-detail .iq-study{--iq-margin:0px;padding:18px}
  .iq-study .iq-folio-row{display:flex;flex-direction:column;margin:20px 0}
  .iq-study .iq-folio-row time{padding:0 0 6px}
  .iq-study .iq-current>div{padding:12px 15px}
}
</style>
