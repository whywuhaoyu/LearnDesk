<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onMounted,onUnmounted,ref,shallowRef,watch} from 'vue'
import {ArrowLeft,ArrowRight,Bookmark,BookOpen,ChevronDown,ChevronUp,CircleHelp,FileSearch,Highlighter,List,Maximize2,Minimize2,NotebookPen,Plus,Search,Settings2,X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import {openMaterialLink} from '../materials'
import {clipLocator,clipMark,dailyError,dateLabel,durationLabel,renderDaily,reflections,recallLabels,type RecallResult,type Clip,type DailyArticle,type DailyLocator,type DailyTab,type DailyTarget,type Progress,type Step} from '../daily'
import {dailyPosition} from '../dailyPosition'
import {clearDailyHighlight,type DailyHit} from '../dailyText'
import {dailyDisplay} from '../dailyDisplay'
import DailyPreferences from './DailyPreferences.vue'
import {captureInquiry,markInquiry,inquiryDialogOpen,inquiryFocus,inquiryReady,openInquiry,previewInquiryClue,endInquiryFocus,type CaptureMode,type InquirySource,type InquiryClue as Clue} from '../inquiry'
import InquiryClue from './InquiryClue.vue'
import InquiryReminder from './InquiryReminder.vue'
import DailyQuiz from './DailyQuiz.vue'

const props=defineProps<{target:DailyTarget;from:'today'|'history'|'shelf'|'inquiry'|'search'|'class';generation:string;navigating:boolean}>()
const emit=defineEmits<{history:[];home:[];back:[];search:[];focus:[active:boolean];issue:[id:string];position:[entry:DailyTarget]}>()
const original=ref<HTMLDialogElement>()
const doc=ref<DailyArticle>(),tab=ref<DailyTab>('read'),index=ref(0)
const {page,article,outline,active,current,source,section,selectionBlock,jump,restore,onScroll,
  find,locate,showHit,passage,layout,markerTop,stoppingPoint}=dailyPosition(doc,tab,schedule)
const typography=dailyDisplay(props.generation)
const {display,style,loadDisplay,saveDisplay}=typography
type Panel=NonNullable<DailyTarget['panel']>|''
const initial={...props.target}
const panel=ref<Panel>(initial.panel||''),focused=ref(!!initial.focused),reviewed=ref(false)
const preview=ref(!!initial.preview),locator=shallowRef(initial.locate),minutes=ref(initial.minutes)
const previewQuestion=computed(()=>{
  const d=doc.value,point=locator.value,n=point?.question
  if(!preview.value||!d||!n||point.version!==d.version)return
  const question=d.questions[n-1]
  if(question&&(!point.quote||point.quote===question.title))return question
})
const locationNotice=ref(''),locationQuote=ref(''),savedPoint=shallowRef<DailyTarget['temporary']>()
const pauseAt=shallowRef<ReturnType<typeof stoppingPoint>>()
const imageDialog=ref<HTMLDialogElement>(),picture=shallowRef<{src:string;alt:string}>(),zoomed=ref(false)
const notePanel=ref<HTMLElement>()
const selectionBar=ref<HTMLElement>(),barStyle=ref<Record<string,string>>({})
const sideClue=shallowRef<Clue>()
const rereading=ref(false)
const showingClue=computed(()=>!panel.value&&sideClue.value&&marked.value.some(m=>m.clue.id===sideClue.value?.id)?sideClue.value:undefined)
let quoteBlock=0
const busy=ref(false),loading=ref(false),error=ref(''),quote=ref(''),saved=ref('')
const locked=computed(()=>busy.value||loading.value||props.navigating)
const checkDialog=ref<HTMLDialogElement>(),latest=ref<DailyArticle>(),unsaved=ref(''),merged=ref('')
const cleared=ref('')
const needsCheck=ref(false),saveFailed=ref(false),libraryChanged=ref(false)
const previous=ref<DailyTarget[]>(initial.trail?.slice()||[])
type Reference=Pick<DailyTarget,'date'|'issue'>
const fetchArticle=({date,issue}:Reference,signal?:AbortSignal)=>api<DailyArticle>('/daily/'+date+'?issue='+encodeURIComponent(issue),undefined,signal)
let opening:AbortController|undefined,disposed=false
const hasQuiz=computed(()=>!!doc.value?.questions.length)
const html=(text:string)=>renderDaily(text,doc.value?.links||{},doc.value?.images||{})
const intro=computed(()=>html(doc.value?.intro||''))
const body=computed(()=>html(doc.value?.body||''))
const pause=computed(()=>html(doc.value?.pause||''))
const full=computed(()=>html(doc.value?.original||''))
const backText=computed(()=>previous.value.length?'第 '+previous.value.at(-1)!.issue+' 篇':
  ({today:'今天',history:'学习回顾',shelf:'每日阅读',inquiry:'我的问题',search:'搜索结果',class:'课堂'})[props.from])
const hiddenAnswers=computed(()=>!!doc.value?.questions.some(q=>!q.events.some(e=>e.action==='submit'||e.action==='pass'||e.action==='reveal')))
const markers=shallowRef<Clue[]>([]),hideFocus=ref(false)
const marked=computed(()=>{
  if(!layout.value||hiddenAnswers.value||tab.value!=='read'||!inquiryReady.value)return []
  const seen=new Set<number>()
  return markers.value.flatMap(clue=>{
    if(!clue.source.quote||clue.source.contentVersion&&doc.value?.contentVersion!==clue.source.contentVersion)return []
    const hit=locate({quote:clue.source.quote,section:clue.source.section})
    if(!hit||seen.has(hit.block))return []
    const top=markerTop(hit.block)
    if(top===undefined)return []
    seen.add(hit.block)
    return [{clue,top}]
  })
})
const pauseTop=computed(()=>layout.value&&pauseAt.value?markerTop(pauseAt.value.block,true):undefined)
const articleSource=computed<InquirySource|undefined>(()=>{
  const d=doc.value
  if(!d)return
  return {kind:'daily',title:d.title,date:d.date,issue:d.issue,channel:d.channel,version:d.version,
    contentVersion:d.contentVersion,fields:d.fields,domain:d.domain}
})
let timer:ReturnType<typeof setTimeout>|undefined
let writes=Promise.resolve(),persisted='',draftChanged=false,discardOnce=false
protectDraft('每日阅读',()=>{
  const current=doc.value
  if(!current||preview.value)return
  const prior=persisted?JSON.parse(persisted):{}
  const clips=current.clips.filter(c=>!(prior.clips||[]).some((old:Clip)=>old.id===c.id&&old.thought===c.thought))
  const changed=current.note!==(prior.note||'')
  if(!draftChanged&&!changed&&!clips.length&&!unsaved.value&&!merged.value)return
  return [changed?current.note:'',draftChanged?current.questions[index.value]?.draft||'':'',
    ...clips.map(c=>[c.quote,c.thought].filter(Boolean).join('\n')),merged.value||unsaved.value]
})

function payload(d:DailyArticle){
  return {note:d.note,offset:d.offset,read:d.read,unfolded:d.unfolded||!d.questions.length&&(d.offset>0||d.read),guess:d.guess,
    favorite:d.favorite,percent:d.percent,anchor:d.anchor,reflection:d.reflection,clips:d.clips}
}
function send(d:DailyArticle,route:string,fields:object){
  return api<Progress>('/daily/'+d.date+'/'+route,{
    generation:d.generation,issue:d.issue,version:d.version,channel:d.channel,revision:d.revision,...fields
  })
}
function queue(task:()=>Promise<void>){
  const result=writes.then(()=>{
    if(needsCheck.value)throw Error('请先核对记录，避免覆盖已经保存的内容。')
    return task()
  })
  writes=result.catch(e=>{
    if(e instanceof ApiError&&(!e.responseComplete||e.status===409||e.dataChanged))needsCheck.value=true
    error.value=needsCheck.value?'保存结果需要核对。先检查本机记录，无需重复提交。':dailyError(e)
    if(needsCheck.value||saveFailed.value)saved.value=needsCheck.value?'请核对本机记录':'保存失败，输入还在本页'
  })
  return result
}
async function persist(){
  try{
    await saveInputs()
    if(saveFailed.value)error.value=''
    saveFailed.value=false
  }catch(e){saveFailed.value=true;throw e}
}
async function saveInputs(){
  await saveDisplay()
  const d=doc.value
  if(!d||preview.value)return
  const fields=payload(d),snapshot=JSON.stringify(fields)
  if(snapshot!==persisted){
    const response=await send(d,'reading',fields)
    d.revision=response.revision
    if(response.review)d.review=response.review
    persisted=snapshot
  }
  if(draftChanged){
    const number=index.value+1,q=d.questions[index.value],answer=q.draft
    const response=await send(d,'answer',{action:'draft',number,answer})
    d.revision=response.revision
    if(q.draft===answer)draftChanged=false
  }
  if(!draftChanged&&snapshot===JSON.stringify(payload(d)))saved.value='已保存到本机'
}
async function flush(){
  clearTimeout(timer)
  if(discardOnce){discardOnce=false;return}
  await queue(persist)
}
function schedule(){
  clearTimeout(timer)
  if(needsCheck.value)return
  timer=setTimeout(()=>{void flush().catch(()=>{})},400)
}
function toggleFocus(){
  focused.value=!focused.value
  panel.value=''
  emit('focus',focused.value)
}
function showPanel(key:Panel){
  panel.value=panel.value===key?'':key
}
function goTo(block:number){
  if(window.innerWidth<=1100)panel.value=''
  void nextTick(()=>jump(block))
}
const finding=ref(false),query=ref(''),findInput=ref<HTMLInputElement>(),hitIndex=ref(0)
const matches=shallowRef<DailyHit[]>([])
let priorFocus:HTMLElement|null=null
function startFind(){
  if(!finding.value)priorFocus=document.activeElement as HTMLElement|null
  finding.value=true
  if(quote.value)query.value=quote.value.slice(0,160)
  void nextTick(()=>{findInput.value?.focus();findInput.value?.select();updateFind()})
}
function closeFind(restoreFocus=true){
  finding.value=false;matches.value=[];hitIndex.value=0
  clearDailyHighlight()
  if(restoreFocus&&priorFocus?.isConnected)priorFocus.focus({preventScroll:true})
  priorFocus=null
}
function updateFind(){
  clearDailyHighlight()
  matches.value=find(query.value)
  hitIndex.value=0
  if(matches.value[0])showHit(matches.value[0])
}
function nextHit(step:number){
  const len=matches.value.length
  if(!len)return
  hitIndex.value=(hitIndex.value+step+len)%len
  showHit(matches.value[hitIndex.value])
}
function findChanged(e:Event){
  if((e as InputEvent).isComposing)return
  query.value=(e.target as HTMLInputElement).value
  updateFind()
}
function findEnter(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  event.preventDefault();nextHit(event.shiftKey?-1:1)
}
function showPicture(img:HTMLImageElement){
  if(!img.getAttribute('src')?.startsWith('/api/daily/'))return
  picture.value={src:img.src,alt:img.alt}
  zoomed.value=false
  imageDialog.value?.showModal()
}
function pictureKey(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229||!(e.target instanceof HTMLImageElement)||!['Enter',' '].includes(e.key))return
  e.preventDefault();showPicture(e.target)
}
function keys(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229||document.querySelector('dialog[open],.window-layer')||e.defaultPrevented||inquiryDialogOpen.value)return
  if(e.ctrlKey&&!e.altKey&&e.key.toLowerCase()==='f'&&doc.value&&tab.value==='read'&&!locked.value){
    e.preventDefault();startFind();return
  }
  if(e.key!=='Escape')return
  if(finding.value)closeFind()
  else if(quote.value)clearSelection()
  else if(panel.value)panel.value=''
  else if(showingClue.value)sideClue.value=undefined
  else if(focused.value)toggleFocus()
}
async function review(result:RecallResult){
  await perform(async()=>{
    await flush()
    const d=doc.value!
    await queue(async()=>{
      const response=await send(d,'review',{result})
      d.revision=response.revision;d.review=response.review
      reviewed.value=true
    })
  })
}
function editReflection(key:keyof typeof reflections){
  const d=doc.value!
  d.reflection=d.reflection===key?'':key
  editNote()
}
function editNote(){
  saved.value=needsCheck.value?'请先核对本机记录':'正在保存…'
  schedule()
}
function clearSelection(){
  quote.value=''
  window.getSelection()?.removeAllRanges()
}
function selection(){
  const sel=window.getSelection()
  quoteBlock=selectionBlock()
  const body=(node:Node|null)=>node?.parentElement?.closest('.daily-markdown')
  quote.value=sel&&!sel.isCollapsed&&article.value?.contains(sel.anchorNode)&&article.value.contains(sel.focusNode)
    &&body(sel.anchorNode)&&body(sel.focusNode)?sel.toString().trim():''
  if(quote.value)void nextTick(placeSelectionBar)
}
watch(page,(box,_,cleanup)=>{
  if(!box)return
  const observer=new ResizeObserver(placeSelectionBar)
  observer.observe(box)
  cleanup(()=>observer.disconnect())
})
function placeSelectionBar(){
  const bar=selectionBar.value,box=page.value,s=window.getSelection()
  if(!bar||!box||!s?.rangeCount||s.isCollapsed||!quote.value)return
  const r=s.getRangeAt(0).getBoundingClientRect(),root=box.getBoundingClientRect()
  if(r.bottom<root.top||r.top>root.bottom){quote.value='';return}
  bar.style.maxWidth=Math.max(0,box.clientWidth-12)+'px'
  const above=r.top-root.top-bar.offsetHeight-9,below=r.bottom-root.top+9
  const bottom=box.clientHeight-bar.offsetHeight-6
  const start=s.getRangeAt(0).startContainer
  const block=(start instanceof Element?start:start.parentElement)?.closest('p,ul,ol,blockquote,pre,table')
  const heading=block?.previousElementSibling
  const title=heading?.matches('h1,h2,h3,h4,h5,h6')?heading.getBoundingClientRect():null
  let y=above>=6?above:Math.max(6,Math.min(below,bottom))
  if(title&&above>=6&&title.bottom>root.top+above){
    // 窄窗底部没有下方空间时，保留小标题和选文的上下文。
    const beforeTitle=title.top-root.top-bar.offsetHeight-9
    if(below<=bottom)y=below
    else if(beforeTitle>=6)y=beforeTitle
  }
  const x=Math.max(6,Math.min((r.left+r.right)/2-root.left-bar.offsetWidth/2,box.clientWidth-bar.offsetWidth-6))
  barStyle.value={top:y+'px',left:x+'px',bottom:'auto',transform:'none'}
}
function inquirySource(clip?:Clip,question?:number){
  const base=articleSource.value,d=doc.value
  if(!base||!d)return
  if(question!==undefined){
    const q=d.questions[question]
    if(!q)return
    return {...base,question:question+1,quote:q.title,section:'每日三题'}
  }
  if(clip)return {...base,...clipLocator(clip),mark:clipMark(clip.contentVersion,d.contentVersion)}
  const block=quote.value?quoteBlock:current.value
  const text=quote.value||passage(block).slice(0,1000)
  return {...base,section:section(block)?.label,block,quote:text||undefined}
}
async function capture(mode:CaptureMode='new',clip?:Clip,question?:number){
  const selected=question??(tab.value==='quiz'?index.value:undefined)
  const entry=inquirySource(clip,selected)
  if(!entry||locked.value)return
  if((entry.quote?.length||0)>4000){error.value='请把选段缩短到 4000 字以内。原文仍在这里。';return}
  if(clip&&!preview.value){
    // 新摘录可能仍在等自动保存，先让服务端能按摘录标识核对原句。
    try{await flush()}catch{return}
    if(disposed||locked.value||!doc.value?.clips.includes(clip))return
  }
  captureInquiry(entry,mode,{questionId:mode==='evidence'?inquiryFocus.value?.id:undefined,
    thought:clip?.thought,onClose:()=>{quote.value=''}})
}
function markCurrent(){
  const entry=inquirySource()
  if(!entry||locked.value)return
  if((entry.quote?.length||0)>4000){error.value='选段超过 4000 字，请缩短后再记。';return}
  markInquiry(entry,{onClose:()=>{quote.value=''}})
}
function showPassage(location:DailyLocator){
  const hit=locate(location)
  clearDailyHighlight()
  locationNotice.value='';locationQuote.value=''
  if(!hit){
    locationNotice.value=find(location.quote||'').length?'原句出现多次，无法唯一确定原段。请核对当时的选段。':
      '当前正文中找不到这段原句。已保留当时的选段，请核对原文。'
    locationQuote.value=location.quote||''
    return
  }
  if(location.contentVersion&&location.contentVersion!==doc.value?.contentVersion)
    locationNotice.value='原文已有修订。已按原句重新定位，请核对上下文。'
  else if(location.clipId&&!location.contentVersion)
    locationNotice.value='旧摘录没有记录正文版本。已按原句定位，请核对上下文。'
  if(window.innerWidth<=1100)panel.value=''
  showHit(hit)
}
function locateRecord(location:DailyLocator){
  if(location.question){
    if(!previewQuestion.value){
      locationNotice.value='原题暂不可用或题面已有变化。这里保留了记下问题时的题干。'
      locationQuote.value=location.quote||''
    }
    return
  }
  if(location.kind==='note'||location.kind==='clip'||location.kind==='thought'){
    const clip=Array.from(notePanel.value?.querySelectorAll<HTMLElement>('[data-clip]')||[]).find(el=>el.dataset.clip===location.clipId)
    const field=location.kind==='note'?notePanel.value?.querySelector<HTMLTextAreaElement>('#daily-memo'):clip?.querySelector('textarea')
    if(!field){
      locationNotice.value='未找到对应笔记，记录可能已更新。'
      return
    }
    const row=clip||field
    row.scrollIntoView({block:'nearest'})
    if(location.kind==='clip'){
      const selected=doc.value?.clips.find(i=>i.id===location.clipId)
      if(selected)showPassage(clipLocator(selected))
    }else if(location.query){
      const words=location.query.toLowerCase().split(/\s+/).filter(Boolean)
      const word=words.find(term=>field.value.toLowerCase().includes(term))
      if(word){
        const index=field.value.toLowerCase().indexOf(word)
        requestAnimationFrame(()=>{
          if(field.isConnected&&!disposed){field.focus({preventScroll:true});field.setSelectionRange(index,index+word.length)}
        })
      }
    }
  }else if(location.quote)showPassage(location)
  else if(location.query&&location.kind!=='metadata'){
    query.value=location.query;finding.value=true;updateFind()
  }else if(location.kind==='metadata')jump(0)
}
function position(includeTrail=true):DailyTarget{
  const d=doc.value
  if(!d)return initial
  return {date:d.date,issue:d.issue,channel:d.channel,tab:tab.value,question:index.value,
    panel:panel.value||undefined,focused:focused.value,preview:preview.value,locate:locator.value,minutes:minutes.value,
    temporary:preview.value?{anchor:d.anchor?{...d.anchor}:null,offset:d.offset,percent:d.percent,contentVersion:d.contentVersion}:undefined,
    trail:includeTrail&&previous.value.length?previous.value.slice():undefined}
}
function syncPosition(){if(doc.value&&!disposed)emit('position',position())}
watch([tab,panel,index,preview,focused],syncPosition)
async function beginReading(resume=false){
  if(!preview.value||!doc.value)return
  await perform(async()=>{
    if(resume&&savedPoint.value){
      Object.assign(doc.value!,savedPoint.value)
      await restore()
    }
    preview.value=false;locator.value=undefined;locationNotice.value='';locationQuote.value=''
    await flush()
  })
}
function excerpt(){
  const d=doc.value
  if(!d||!quote.value||preview.value)return
  if(quote.value.length>4000||d.clips.length>=250){
    error.value='每篇可摘录 250 条，每段最多 4000 字。可以先复制选段。';return
  }
  d.clips.unshift({id:crypto.randomUUID(),quote:quote.value,thought:'',block:quoteBlock,section:section(quoteBlock)?.label||'',
    version:d.version,contentVersion:d.contentVersion})
  clearSelection()
  panel.value='notes';editNote()
  void nextTick(()=>notePanel.value?.querySelector<HTMLTextAreaElement>('.clip-thought')?.focus())
}
function draft(answer:string){
  doc.value!.questions[index.value].draft=answer
  draftChanged=true;schedule()
}
async function perform(task:()=>Promise<void>){
  if(busy.value||loading.value)return
  busy.value=true
  if(!needsCheck.value)error.value=''
  try{await task()}catch(e){if(!needsCheck.value)error.value=dailyError(e)}
  finally{busy.value=false}
}
async function load(entry:Reference,where:DailyTab,checked?:DailyArticle,returning?:DailyTarget){
  if(disposed)return
  loading.value=true
  const request=opening=new AbortController()
  try{
    const data=checked||await fetchArticle(entry,request.signal)
    if(request.signal.aborted)return
    if(data.generation!==props.generation)throw Error('本地库已经切换，请重新打开知习。')
    if(data.channel!==initial.channel||data.date!==entry.date||data.issue!==entry.issue)throw Error('阅读目录或篇目已切换，请回到每日阅读刷新目录。')
    persisted=checked?JSON.stringify(payload(data)):''
    const from=doc.value
    const dest=returning??(!from?initial:undefined)
    if(from&&!checked){
      // 去相关原文时显式压栈。正文主动点回上一篇与按“返回”是两种操作。
      if(returning)previous.value.pop()
      else previous.value.push(position(false))
    }
    if(!checked){
      preview.value=dest?.preview??preview.value
      panel.value=dest?.panel||''
      locator.value=dest?.locate
      // 档案停留期间若题面换版，只回查旧题干，不打开同序的新题或写入其进度。
      const ref=locator.value
      if(ref?.question&&where==='quiz'&&(ref.version!==data.version||!data.questions[ref.question-1]||
        ref.quote&&ref.quote!==data.questions[ref.question-1].title))preview.value=true
      if(locator.value?.clipId&&!locator.value.quote&&!locator.value.kind){
        panel.value='notes';locator.value={...locator.value,kind:'clip'}
      }
      minutes.value=dest?.minutes
      focused.value=dest?.focused??focused.value
      emit('focus',focused.value)
      savedPoint.value={anchor:data.anchor,offset:data.offset,percent:data.percent,contentVersion:data.contentVersion}
      if(preview.value&&dest?.temporary&&data.contentVersion===dest.temporary.contentVersion)
        Object.assign(data,dest.temporary)
    }
    closeFind(false);query.value='';markers.value=[];sideClue.value=undefined;pauseAt.value=undefined
    locationQuote.value='';locationNotice.value=''
    reviewed.value=false
    doc.value=data
    rereading.value=data.read&&data.unfolded&&!hiddenAnswers.value
    tab.value=preview.value||where==='recall'&&!data.recall?'read':data.questions.length?where:'read'
    const specific=dest?.question
    if(!checked)index.value=Math.max(0,Math.min((specific??data.cursor-1),data.questions.length-1))
    if(!checked&&specific===undefined&&where==='quiz'&&data.questions[index.value]?.events.at(-1)?.correct){
      const pending=data.questions.findIndex(q=>!q.events.at(-1)?.correct)
      if(pending!==-1)index.value=pending
    }
    draftChanged=false;quote.value='';saved.value=''
    emit('issue',data.issue)
    await restore()
    if(tab.value==='read'&&!checked){
      if(locator.value&&(locator.value.question||!dest?.temporary||dest.temporary.contentVersion!==data.contentVersion))locateRecord(locator.value)
      if(minutes.value&&!preview.value)pauseAt.value=stoppingPoint(minutes.value)
    }
    syncPosition()
    // 主动重开一篇旧文也应成为“继续阅读”的入口。只看书架时不会改动进度。
    if(!checked&&!preview.value&&!request.signal.aborted)await flush()
  }catch(e){
    if(!request.signal.aborted)throw e
  }finally{opening=undefined;loading.value=false}
}
// 读取实际保存的状态，绝不自动重放提交。只有用户选择合并时，才把未存文字追加为本地笔记。
async function checkRecords(){
  await perform(async()=>{
    clearTimeout(timer)
    await writes
    const d=doc.value!
    latest.value=undefined;libraryChanged.value=false
    try{
      const r=await fetchArticle(d)
      libraryChanged.value=r.generation!==d.generation
      if(!libraryChanged.value&&r.channel===d.channel&&r.version===d.version&&r.issue===d.issue)latest.value=r
    }catch{
      // 原文同时离线时也要区分切库，旧输入不能自动写到另一份数据库。
      try{libraryChanged.value=(await api<{generation:string}>('/bootstrap')).generation!==d.generation}
      catch{/* 仍可先复制本次输入 */}
    }
    const r=latest.value,i=index.value,draft=d.questions[i]?.draft
    const stored=persisted?JSON.parse(persisted):undefined
    const noteChanged=d.note!==(stored?.note??'')&&d.note!==r?.note
    const pendingDraft=draftChanged&&draft!==r?.questions[i]?.draft
    const label='第 '+(i+1)+' 题草稿'
    cleared.value=[noteChanged&&!d.note?'随手记':'',pendingDraft&&draft===''?label:''].filter(Boolean).join('、')
    const note=noteChanged?d.note:''
    const pending=pendingDraft&&draft?label+'　'+draft:''
    const before:Clip[]=stored?.clips||[]
    const changed=d.clips.filter(c=>!before.some(v=>v.id===c.id&&v.thought===c.thought)&&
      !r?.clips.some(v=>v.id===c.id&&v.thought===c.thought)).map(c=>'摘录 · '+c.quote+'\n'+c.thought)
    unsaved.value=[note,pending,...changed].filter(Boolean).join('\n\n')
    merged.value=[r?.note,unsaved.value].filter(Boolean).join('\n\n')
    const localChoices=['favorite','read','guess','reflection'].some(key=>{
      const field=key as 'favorite'|'read'|'guess'|'reflection'
      return r&&stored&&d[field]!==stored[field]&&r[field]!==d[field]
    })
    if(r&&!unsaved.value&&!cleared.value&&!localChoices){
      await useChecked(false)
      return
    }
    needsCheck.value=true
    error.value='请核对本次输入，再决定如何保存。'
    await nextTick()
    checkDialog.value?.showModal()
  })
}
async function retryCleared(){
  if(!latest.value||latest.value.revision!==doc.value?.revision)return
  checkDialog.value?.close()
  needsCheck.value=false;error.value=''
  await flush()
}
async function useChecked(merge:boolean){
  const r=latest.value
  checkDialog.value?.close()
  needsCheck.value=false;saveFailed.value=false;error.value=''
  if(libraryChanged.value){window.location.reload();return}
  if(!r){discardOnce=true;emit('home');return}
  await load(r,tab.value,r)
  if(merge){
    doc.value!.note=merged.value
    await flush()
  }
  saved.value=merge?'两份内容已保存在随手记':'已核对本机记录'
}
async function change(where:DailyTab,n?:number){
  if(preview.value)return
  await perform(async()=>{
    await flush()
    closeFind(false);query.value='';markers.value=[];locationNotice.value='';locationQuote.value=''
    tab.value=where;panel.value=''
    if(n!==undefined)index.value=n
    quote.value=''
    await restore()
  })
}
async function action(kind:Step|'deliver'){
  await perform(async()=>{
    clearTimeout(timer)
    await queue(async()=>{
      await persist()
      const d=doc.value!
      const response=kind==='deliver'?await send(d,'deliver',{}):await send(d,'answer',{
        number:index.value+1,action:kind,answer:kind==='submit'?d.questions[index.value].draft:''
      })
      if(kind==='deliver'){
        d.delivery=response.delivery
        d.feedback=response.feedback
        if(!response.questions.length)error.value='题解暂不可用。已保留记录，请核对后再作答。'
      }else Object.assign(d,response)
      draftChanged=false
    })
    await nextTick()
    const buttons=page.value?.querySelector('.daily-actions')
    if(buttons&&buttons.getBoundingClientRect().bottom>window.innerHeight)buttons.scrollIntoView({block:'end'})
  })
}
function predict(choice:number|null){
  const d=doc.value!
  d.guess=choice;d.unfolded=true
  schedule()
  void nextTick(()=>{
    const evidence=page.value?.querySelector('.daily-evidence')
    if(evidence&&(choice===null||evidence.getBoundingClientRect().top>window.innerHeight*.75))evidence.scrollIntoView({block:'start'})
  })
}
async function link(e:MouseEvent){
  if(e.target instanceof HTMLImageElement){showPicture(e.target);return}
  const a=(e.target as HTMLElement).closest('a')
  if(!a)return
  e.preventDefault()
  const target=a.getAttribute('href')||''
  if(target==='#daily-index'){original.value?.close();emit('history');return}
  const entry=doc.value!.related.find(item=>target==='#daily-'+item.issue)||
    (/^#daily-\d{3,6}$/.test(target)?doc.value!.navigation?.[target.slice(7)]:undefined)
  if(entry&&entry.issue!==doc.value!.issue){
    original.value?.close()
    await openRelated(entry)
  }else{
    try{await openMaterialLink(e)}catch(err){error.value=dailyError(err)}
  }
}
async function openRelated(entry:Reference){
  await perform(async()=>{
    await flush()
    await load(entry,'read')
  })
}
async function refreshDelivery(){
  const d=doc.value
  if(!d||busy.value||loading.value||d.delivery!=='pending')return
  try{
    const state=await fetchArticle(d)
    if(doc.value===d&&d.generation===state.generation&&d.channel===state.channel&&d.revision===state.revision&&d.version===state.version){
      d.delivery=state.delivery
      d.feedback=state.feedback
    }
  }catch{/* 暂时无法复核时保留上次确认的状态。 */}
}
async function back(){
  if(previous.value.length){
    await perform(async()=>{
      await flush()
      const from=previous.value.at(-1)!
      await load(from,from.tab,undefined,from)
    })
  }else if(props.from!=='today')emit('back')
  else emit('home')
}
async function finish(quiz=false){
  doc.value!.read=true;doc.value!.percent=100
  if(quiz)await change('quiz')
  else await back()
}
function wave(j:number,sound:boolean){
  const gap=Math.abs(j-50)<11
  const r=gap?(sound?6+15*Math.abs(Math.cos(2.61*j)):.8):2+18*Math.sin(j*.21+.6)**2*(.35+.65*Math.abs(Math.cos(1.17*j)))
  return 'M'+(j*5+2.5)+' '+(26-r)+'v'+2*r
}
onMounted(()=>{
  void perform(async()=>{await loadDisplay();await load(initial,initial.tab)})
  window.addEventListener('keydown',keys)
  window.addEventListener('focus',refreshDelivery)
})
function leave(){
  opening?.abort()
  syncPosition()
  return flush()
}
onUnmounted(()=>{disposed=true;opening?.abort();window.removeEventListener('keydown',keys);clearTimeout(timer);window.removeEventListener('focus',refreshDelivery)})
defineExpose({flush:leave,capture,position,back})
</script>

<template>
  <main class="ui daily-workspace" :data-paper="display.paper" :style="style" :class="{focused}">
    <nav class="daily-tabs" aria-label="文章视图" :inert="locked">
      <button class="plain" @click="back"><ArrowLeft/>{{backText}}</button>
      <template v-if="doc">
        <button v-if="!preview" class="plain" :class="{active:tab==='read'}" @click="change('read')">阅读</button>
        <template v-if="hasQuiz&&!preview">
          <button class="plain" :class="{active:tab==='quiz'}" @click="change('quiz')">三道题</button>
          <button class="plain" :class="{active:tab==='result'}" @click="change('result')">回看</button>
        </template>
        <button v-if="doc.recall&&!preview" class="plain" :class="{active:tab==='recall'}" @click="change('recall')">回忆</button>
        <span class="grow clip chapter-now">{{tab==='read'?section(active)?.label:doc.title}}</span>
        <template v-if="tab==='read'">
          <small v-if="!preview" class="numeric">{{doc.percent}}%</small>
          <button class="plain" aria-label="查找原文" title="查找原文 (Ctrl + F)" :aria-expanded="finding" @click="finding?closeFind():startFind()"><FileSearch/><span>查找</span></button>
          <button class="plain" aria-label="章节目录" title="章节目录" :aria-expanded="panel==='outline'" @click="showPanel('outline')"><List/><span>目录</span></button>
          <button class="plain" aria-label="随手记与摘录" title="随手记与摘录" :aria-expanded="panel==='notes'" @click="showPanel('notes')"><NotebookPen/><span>笔记</span></button>
          <button v-if="inquiryReady&&focused" class="plain" aria-label="记下问题" title="记下问题" @click="capture()"><CircleHelp/><span>记问题</span></button>
          <button v-else-if="inquiryReady" class="plain" aria-label="这里没懂" title="标记这里没懂" @click="markCurrent"><CircleHelp/><span>这里没懂</span></button>
          <button class="plain" aria-label="阅读设置" title="阅读设置" :aria-expanded="panel==='display'" @click="showPanel('display')"><Settings2/><span>排版</span></button>
          <button v-if="!preview" class="plain" :aria-pressed="doc.favorite" :aria-label="doc.favorite?'取消收藏':'收藏文章'" :title="doc.favorite?'取消收藏':'收藏文章'" @click="doc.favorite=!doc.favorite;editNote()"><Bookmark :fill="doc.favorite?'currentColor':'none'"/></button>
        </template>
        <button class="plain" :aria-label="focused?'退出专注':'专注阅读'" :title="focused?'退出专注 (Esc)':'专注阅读'" @click="toggleFocus"><component :is="focused?Minimize2:Maximize2"/></button>
      </template>
      <button v-if="!focused" class="link to-shelf" @click="emit('history')">往期与记录</button>
      <button v-if="!focused" class="plain" aria-label="全局搜索" title="全局搜索 (Ctrl + K)" @click="emit('search')"><Search/><span>全局搜索</span></button>
      <button v-if="!focused&&doc&&inquiryReady" class="primary" aria-label="记问题" title="记问题 (Ctrl + Shift + Q)" @click="capture()"><Plus/>记问题</button>
    </nav>
    <div v-if="doc&&tab==='read'&&!preview" class="read-meter"><div :style="{width:doc.percent+'%'}"/></div>
    <div v-if="doc&&preview" class="reader-strip row wrap" :inert="locked">
      <small class="grow">临时查阅，原来的阅读进度与作答保持不变。</small>
      <button v-if="savedPoint?.offset" class="link" @click="beginReading(true)">回到原阅读位置</button>
      <button class="link" @click="beginReading()">从这里继续阅读<ArrowRight/></button>
    </div>
    <details v-if="previewQuestion" open class="reader-strip question-source">
      <summary>第 {{locator?.question}} 题 · 原题回查</summary>
      <div>{{previewQuestion.title}}</div>
      <ol v-if="previewQuestion.options.length" type="A"><li v-for="(option,i) in previewQuestion.options" :key="i">{{option}}</li></ol>
    </details>
    <div v-if="doc&&tab==='read'&&inquiryFocus&&inquiryReady&&!focused" class="reader-strip row" :inert="locked">
      <button class="link" :aria-expanded="!hideFocus" @click="hideFocus=!hideFocus"><CircleHelp/>正在研究</button>
      <template v-if="!hideFocus">
        <button class="plain study-question" @click="openInquiry(inquiryFocus.id)"><span class="clip">{{inquiryFocus.title}}</span></button>
        <button class="link" @click="capture('evidence')">补充证据</button>
        <button class="plain" @click="endInquiryFocus()">结束探索</button>
      </template>
    </div>
    <div v-if="doc&&tab==='read'&&finding" class="reader-strip row find-daily" role="search" :inert="locked">
      <input ref="findInput" v-model="query" type="search" class="grow" aria-label="在正文中查找" placeholder="在正文中查找" maxlength="160"
        @input="findChanged" @keydown.enter="findEnter">
      <small role="status" class="numeric">{{matches.length?(hitIndex+1)+' / '+matches.length:query?'没有匹配':'输入文字'}}</small>
      <button class="compact" aria-label="上一处" :disabled="!matches.length" @click="nextHit(-1)"><ChevronUp/></button>
      <button class="compact" aria-label="下一处" :disabled="!matches.length" @click="nextHit(1)"><ChevronDown/></button>
      <button class="compact" aria-label="关闭查找" @click="closeFind()"><X/></button>
    </div>
    <div v-if="locationNotice" class="reader-strip row" role="status">
      <div class="grow"><small>{{locationNotice}}</small><blockquote v-if="locationQuote">{{locationQuote}}</blockquote></div>
      <button class="compact" aria-label="关闭定位说明" @click="locationNotice=''"><X/></button>
    </div>
    <div v-if="pauseAt&&tab==='read'" class="reader-strip row wrap">
      <small class="grow">约 {{pauseAt.minutes}} 分钟，读到{{pauseAt.chapter?'小节末':'段末'}}的书签处就好。</small>
      <button class="link" @click="goTo(pauseAt.block)">查看停靠处</button>
      <button class="link" @click="back">保留进度并返回</button>
      <button class="compact" aria-label="不限制阅读范围" @click="minutes=undefined;pauseAt=undefined"><X/></button>
    </div>
    <div v-if="error" class="row between wrap daily-error" role="alert">
      <span>{{error}}</span>
      <button v-if="!doc" @click="perform(()=>load(target,target.tab))">重新读取</button>
      <button v-else-if="needsCheck" @click="checkRecords">核对记录</button>
      <div v-else-if="saveFailed" class="row wrap">
        <button @click="perform(flush)">重试保存</button>
        <button @click="checkRecords">核对记录</button>
      </div>
      <button v-else @click="error=''">知道了</button>
    </div>
    <p v-if="loading&&!doc" class="muted loading-article">正在读取文章…</p>
    <div class="reading-studio" :inert="locked">
      <div class="daily-page" ref="page" @scroll.passive="onScroll();placeSelectionBar()">
        <template v-if="doc">
          <article v-if="tab==='read'" ref="article" class="daily-article" @mouseup="selection" @keyup="selection" @click="link" @keydown="pictureKey">
            <header class="article-heading">
              <div class="row between wrap">
                <div class="kicker">第 {{doc.issue}} 篇　·　{{[doc.fields,doc.minutes&&durationLabel(doc.minutes)].filter(Boolean).join(' · ')}}</div>
                <button class="link" @click="original?.showModal()"><BookOpen/>归档原文</button>
              </div>
              <h1>{{doc.title}}</h1>
              <div class="muted row wrap daily-meta">
                <span>{{dateLabel(doc.date)}}</span>
                <span v-if="doc.words">正文约 {{doc.words.toLocaleString('zh-CN')}} 字</span>
                <span v-if="doc.difficulty">难度 {{doc.difficulty}} / 5</span>
              </div>
              <div v-if="!hasQuiz" class="daily-message">题解未就绪或题面已变化。仍可阅读全文，知习暂不判分。</div>
              <InquiryReminder v-if="articleSource&&inquiryReady&&!preview&&!focused&&!hiddenAnswers" :source="articleSource"/>
              <InquiryClue v-if="inquiryReady&&!preview" :key="doc.channel+doc.date+doc.issue" surface="reader" :article="doc" :condensed="rereading" :hidden-answers="hiddenAnswers" :focus="focused" @markers="v=>markers=v"/>
              <div v-if="inquiryReady&&!focused" class="row wrap article-actions">
                <button class="link" @click="capture('evidence')">补到已有问题</button>
                <button class="link" @click="capture('note')">给下次留一句话</button>
              </div>
            </header>
            <template v-if="hasQuiz">
              <div class="daily-markdown daily-intro" v-html="intro"/>
              <figure v-if="doc.cover==='sound'" class="daily-signal">
                <template v-for="(label,k) in doc.guesses.slice(0,2)" :key="k">
                  <b>{{label}}</b>
                  <svg aria-hidden="true" viewBox="0 0 505 52" preserveAspectRatio="none">
                    <rect x="197" width="111" height="52" rx="4" fill="#ffecd5"/>
                    <path v-for="j in 101" :key="j" :d="wave(j-1,!!k)" :stroke="Math.abs(j-51)<11?'#c97526':'var(--ui-accent)'" stroke-width="2.8" stroke-linecap="round"/>
                  </svg>
                </template>
                <figcaption>橙色区域是被剪掉的部分。波形仅作示意。</figcaption>
              </figure>
              <component :is="rereading&&!preview?'details':'div'" class="daily-guess">
                <summary v-if="rereading&&!preview">{{doc.guess===null?'回看读前问题':'读前判断 · '+(doc.guesses[doc.guess]||'还拿不准')}}</summary>
                <small v-else>{{preview?'原文中的思考题':'读前想一想 · 不计分，可直接往下读'}}</small>
                <div class="daily-markdown" v-html="pause"/>
                <div v-if="!preview" class="row wrap">
                  <button v-for="(guess,i) in [...doc.guesses,'还拿不准']" :key="i" :aria-pressed="doc.guess===i" @click="predict(i)">{{guess}}</button>
                  <button class="link" @click="doc.unfolded?article?.querySelector('.daily-evidence')?.scrollIntoView():predict(null)">{{doc.unfolded?'跳到正文':'直接往下读'}}<ArrowRight/></button>
                </div>
              </component>
            </template>
            <div class="daily-markdown daily-evidence" v-html="body"/>
            <button v-for="{clue,top} in marked" :key="clue.id" class="compact daily-marker" :style="{top:top+'px'}"
              aria-label="查看这段关联的问题" title="这一段与你的问题有关" @click="sideClue=clue;panel=''">问</button>
            <button v-if="pauseTop!==undefined" class="compact daily-stop" :style="{top:pauseTop-24+'px'}"
              title="今天先读到这里，保留位置并返回" aria-label="今天先读到这里" @click="back"><Bookmark fill="currentColor"/></button>
            <footer class="daily-end">
              <p v-if="doc.guess!==null&&hasQuiz&&!preview" class="muted">读前判断　{{doc.guesses[doc.guess]||'还拿不准'}}</p>
              <section v-if="doc.principle" class="takeaway">
                <h3>再想一想</h3><p>{{doc.principle}}</p>
              </section>
              <section v-if="doc.related.length" class="connections">
                <h3>放在一起读</h3>
                <div v-for="entry in doc.related" :key="entry.issue">
                  <button class="link" @click="openRelated(entry)">第 {{entry.issue}} 篇 · {{entry.title}}<ArrowRight/></button>
                  <p v-if="entry.text">{{entry.text}}</p>
                </div>
              </section>
              <section v-if="!preview" class="personal">
                <div class="row wrap"><span>读后感受</span>
                  <button v-for="(label,key) in reflections" :key="key" :aria-pressed="doc.reflection===key" @click="editReflection(key)">{{label}}</button>
                </div>
                <small>自评只存本机，不计入答题结果。{{saved}}</small>
              </section>
              <div v-if="preview" class="row between wrap">
                <button @click="back"><ArrowLeft/>返回{{backText}}</button>
                <button class="daily-outline" @click="beginReading()">从这里继续阅读</button>
              </div>
              <div v-else class="row between wrap">
                <button @click="finish()">{{doc.read?'已读，返回':'标为已读并返回'}}</button>
                <button v-if="hasQuiz" class="daily-outline" @click="finish(true)">{{doc.read?'去做三道题':'读完，去做三道题'}}<ArrowRight/></button>
                <button v-else class="link" @click="original?.showModal()">查看原文和文末问题<ArrowRight/></button>
              </div>
            </footer>
          </article>
          <section v-else-if="tab==='recall'" class="recall-view">
            <div class="kicker">第 {{doc.issue}} 篇　·　个人回忆</div>
            <h1>{{doc.recall}}</h1>
            <p class="muted">先试着回想，再按这次感受调整间隔。只保存在本机，不计入三道题。</p>
            <div class="row wrap">
              <button v-for="(label,key) in recallLabels" :key="key" :aria-pressed="reviewed&&doc.review?.result===key" @click="review(key)">{{label}}</button>
            </div>
            <div v-if="reviewed" class="daily-message" role="status">
              <b>已记录本次回忆</b><p v-if="doc.review">下次建议在 {{dateLabel(doc.review.due)}} 回想。当天修改自评只记一次。</p>
              <p v-if="doc.principle">{{doc.principle}}</p>
            </div>
            <button class="link" @click="change('read')">回看原文 · {{doc.title}}<ArrowRight/></button>
          </section>
          <DailyQuiz v-else :doc="doc" :index="index" :result="tab==='result'" :busy="locked"
            @draft="draft" @act="action" @tab="change" @link="link" @deliver="action('deliver')" @home="emit('home')"
            @inquiry="(number,mode)=>capture(mode,undefined,number)"/>
        </template>
      </div>
      <aside v-if="showingClue" class="reading-tools daily-clue-side">
        <header class="row between"><h3>你曾经问过</h3><button class="compact" aria-label="关闭线索" @click="sideClue=undefined"><X/></button></header>
        <button class="plain clue-title" @click="openInquiry(showingClue.inquiryId)">{{showingClue.title}}</button>
        <small>关联原因</small><p>{{showingClue.reason}}</p>
        <div class="row wrap"><button @click="previewInquiryClue(showingClue)">查看原段</button><small>尚未写入证据</small></div>
        <footer>只在你确认后，才会把原段加入问题证据。</footer>
      </aside>
      <aside v-else-if="doc&&tab==='read'&&panel" ref="notePanel" class="reading-tools" :key="panel">
        <header class="row between"><h3>{{panel==='notes'?'随手记与摘录':panel==='outline'?'章节目录':'阅读设置'}}</h3>
          <button class="compact" aria-label="关闭面板" @click="panel=''"><X/></button>
        </header>
        <div v-if="panel==='outline'" class="stack toc">
          <button class="plain" @click="goTo(0)">回到开头</button>
          <button v-for="h in outline" :key="h.block" class="plain" :class="{active:active===h.block,sub:h.level>2}" @click="goTo(h.block)">{{h.label}}</button>
          <button class="link" v-if="source" @click="goTo(source.block)">查看资料来源</button>
          <button class="link" @click="original?.showModal()">查看归档原文</button>
        </div>
        <div v-else-if="panel==='notes'" class="stack notes-panel">
          <label>随手记<textarea id="daily-memo" v-model="doc.note" :readonly="preview" maxlength="20000" placeholder="记一个想法，或留下还没弄懂的问题…" @input="editNote"/></label>
          <small role="status">{{preview?'临时查阅时笔记只读。':saved||'选中正文可以摘录，笔记只存本机。'}}</small>
          <button v-if="inquiryReady&&!preview" class="link" @click="capture('note')">给下次的自己留一句话</button>
          <article v-for="(clip,i) in doc.clips" :key="clip.id" :data-clip="clip.id">
            <button class="link" @click="showPassage(clipLocator(clip))">{{clip.section||'回到摘录位置'}}<ArrowRight/></button>
            <small v-if="!clip.contentVersion||clip.contentVersion!==doc.contentVersion">{{clipMark(clip.contentVersion,doc.contentVersion)}}，请核对原句。</small>
            <blockquote>{{clip.quote}}</blockquote>
            <textarea class="clip-thought" :aria-label="'摘录想法 '+(i+1)" :readonly="preview" v-model="clip.thought" maxlength="4000" placeholder="我的想法…" @input="editNote"/>
            <div v-if="inquiryReady" class="row wrap">
              <button class="link" @click="capture('new',clip)">记问题</button>
              <button class="link" @click="capture('evidence',clip)">补到已有问题</button>
            </div>
          </article>
        </div>
        <DailyPreferences v-else :generation="generation" :reader="typography" @edit="schedule"/>
      </aside>
      <div v-if="quote&&(!preview||inquiryReady)" ref="selectionBar" :style="barStyle" class="daily-clip row wrap" role="group" aria-label="选段操作" @mousedown.prevent>
        <button v-if="!preview" class="plain" @click="excerpt"><Highlighter/>摘录到笔记</button>
        <button v-if="inquiryReady" class="plain" @click="capture()"><CircleHelp/>记问题</button>
        <button v-if="inquiryReady" class="plain" @click="capture('evidence')"><Plus/>补到已有问题</button>
        <button class="compact" aria-label="取消选择" @click="clearSelection"><X/></button>
      </div>
    </div>
    <dialog v-if="doc" ref="original" class="daily-original" aria-label="归档原文" @keydown="pictureKey">
      <header class="row between"><b>归档原文 · 第 {{doc.issue}} 篇</b><button class="compact" aria-label="关闭归档原文" @click="original?.close()"><X/></button></header>
      <div class="daily-markdown" @click="link" v-html="full"/>
    </dialog>
    <dialog ref="imageDialog" class="daily-original daily-picture" aria-label="查看正文配图" @close="picture=undefined">
      <header class="row between">
        <span class="grow clip">{{picture?.alt}}</span>
        <button class="plain" @click="zoomed=!zoomed">{{zoomed?'适合窗口':'原始尺寸'}}</button>
        <button class="compact" aria-label="关闭配图" @click="imageDialog?.close()"><X/></button>
      </header>
      <div class="picture-view" :class="{zoomed}">
        <img v-if="picture" :src="picture.src" :alt="picture.alt" @click="zoomed=!zoomed">
      </div>
    </dialog>
    <dialog ref="checkDialog" class="daily-original daily-check" aria-label="核对本机记录">
      <header><b>核对本机记录</b></header>
      <p v-if="libraryChanged">本地库已经切换。请先复制未保存的文字，再重新载入。旧库的输入不会写入新库。</p>
      <p v-else-if="latest">请对照本机内容。合并只会把下方文字追加到随手记，不会再次提交答案。合并或重新载入时，收藏、读前判断和自评以已保存的状态为准。</p>
      <p v-else>暂时无法核对当前文章。可以先复制本次输入，稍后再试。</p>
      <p v-if="cleared">你清空了{{cleared}}，这次清空尚未确认。载入或合并会保留本机原有内容。</p>
      <label v-if="latest">已保存的随手记<textarea readonly :value="latest.note" placeholder="空白"/></label>
      <label v-if="unsaved">本次未保存的文字<textarea readonly :value="unsaved" placeholder="没有待复制的文字"/></label>
      <p v-if="latest&&merged.length>20000">合并后超过两万字，请先复制或缩短本次输入。</p>
      <div class="row between wrap">
        <button @click="checkDialog?.close()">继续编辑</button>
        <button v-if="cleared&&latest&&latest.revision===doc?.revision" class="primary" @click="perform(retryCleared)">确认清空并保存本次编辑</button>
        <button @click="perform(()=>useChecked(false))">{{libraryChanged?'放弃本次未存改动，重新载入':latest?'放弃本次改动，载入已保存记录':'放弃本次改动并返回今天'}}</button>
        <button v-if="latest&&unsaved" class="primary" :disabled="merged.length>20000" @click="perform(()=>useChecked(true))">合并到随手记</button>
      </div>
    </dialog>
  </main>
</template>

<style>
.daily-article .daily-signal{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:9px 15px;align-items:center;background:var(--daily-soft);padding:18px 22px 12px;border-radius:7px;margin:18px 0 21px}
.daily-article .daily-signal svg{width:100%;height:49px;display:block}
.daily-signal figcaption{grid-column:1/-1;text-align:center;font-size:12px;color:var(--ui-muted)}

:root[data-theme=dark] .ui.daily-workspace:not([data-paper=white],[data-paper=warm]),.ui.daily-workspace[data-paper=night]{--daily-positive:#91e1c5}
.ui.daily-workspace{--daily-positive:#116951;--daily-soft:color-mix(in srgb,var(--chosen) 42%,var(--ui-page));flex:1;min-height:0;display:flex;flex-direction:column;background:var(--ui-page);color:var(--ui-ink);overflow-wrap:anywhere}
.daily-workspace:is([data-paper=white],[data-paper=warm]){color-scheme:light;--ui-page:#fff;--ui-ink:#202937;--ui-surface:#f2f5f9;--ui-control:var(--ui-page);--ui-muted:#556475;--ui-line:#d8dee4;--ui-accent:#20599e;--ui-on-accent:white;--chosen:#dfedfa;--ui-hover:#e8f0f8}
.daily-workspace[data-paper=warm]{--ui-page:#f8f3e8;--ui-ink:#363328;--ui-muted:#69604e;--ui-surface:#f0eada;--ui-line:#d9cfba;--ui-accent:#326457;--chosen:#d5e7de;--ui-hover:#e6e9db}
.daily-workspace[data-paper=night]{color-scheme:dark;--ui-page:#191e25;--ui-surface:#222932;--ui-ink:#e0e1de;--ui-muted:#acb7c6;--ui-line:#394453;--ui-control:#1e2530;--ui-hover:#2d3948;--chosen:#2c3e56;--ui-accent:#a5c9f9;--ui-on-accent:#172339}
.daily-tabs{display:flex;gap:4px;align-items:center;padding:8px clamp(12px,1.6vw,30px);flex:none;border-bottom:1px solid var(--ui-line);overflow:auto hidden;scrollbar-width:none}
.daily-tabs .chapter-now{font-size:13px;color:var(--ui-muted);text-align:center;min-width:0}
.ui .daily-tabs button{padding:6px 9px;min-height:34px}
.ui.daily-workspace .daily-tabs button:focus-visible{outline-offset:-2px}
.daily-tabs .numeric{min-width:42px;text-align:right;margin-right:6px}
.ui.daily-workspace button[aria-expanded=true],.ui.daily-workspace button[aria-pressed=true]{color:var(--ui-accent);background:var(--chosen)}
.read-meter{height:2px;flex:none;margin-top:-1px}
.read-meter div{height:100%;background:var(--ui-accent)}
.reading-studio{display:flex;flex:1;min-height:0;position:relative}
.daily-workspace .daily-page{min-height:0;min-width:0;flex:1;overflow:auto;scrollbar-gutter:stable both-edges;overflow-anchor:none}
.daily-article{--gutter:clamp(28px,4vw,54px);position:relative;box-sizing:border-box;max-width:calc(var(--read-width) + 2 * var(--gutter));width:calc(100% - 44px);margin:clamp(18px,3vw,40px) auto 6vh;padding:clamp(35px,5vh,64px) var(--gutter) 12vh;border:1px solid var(--ui-line);border-radius:5px;background:var(--ui-page)}
.daily-workspace[data-paper=auto] .daily-article{background:var(--paper,var(--ui-page))}
.daily-workspace.focused .daily-article{border-color:transparent}
.daily-article .article-heading .kicker{font-size:13px;letter-spacing:.05em;color:var(--copper,var(--ui-accent))}
.daily-workspace .daily-article .daily-intro{border-left:2px solid color-mix(in srgb,var(--copper,#98623c) 65%,var(--ui-line));padding-left:17px;color:var(--ui-muted);font-family:inherit;font-size:calc(var(--read-size) * .86);line-height:2;margin-top:22px}
.daily-workspace .daily-markdown ::selection{color:var(--ui-ink);background:color-mix(in srgb,var(--ui-accent) 21%,var(--ui-page))}
.daily-workspace .daily-markdown ::highlight(learndesk-daily-match){color:var(--ui-ink)}
.daily-workspace .daily-clue-side .clue-title{white-space:normal;text-align:left;width:100%;font:600 17px/1.8 var(--folio-serif,serif);padding:12px 0 17px;border-bottom:1px solid var(--ui-line);margin:5px 0 14px}
.daily-clue-side p{color:var(--ui-muted);line-height:1.85;margin:10px 0 22px}
.daily-clue-side{display:flex;flex-direction:column;gap:8px}
.daily-clue-side>header h3::before{content:"";display:inline-block;background:var(--pine);width:7px;height:7px;border-radius:50%;margin-right:9px;vertical-align:middle}
.daily-clue-side>footer{margin-top:auto;border-top:1px solid var(--ui-line);padding-top:16px;font-size:13px;line-height:1.7;color:var(--ui-muted)}
.daily-clue-side>.clue-title{flex-shrink:0}
.daily-article .article-heading h1{font:700 clamp(27px,2.65vw,40px)/1.5 var(--folio-serif,"SimSun",serif);text-wrap:pretty;margin:12px 0 15px}
.daily-workspace .question-source{max-height:29vh;overflow:auto;user-select:text;line-height:1.8}
.daily-workspace .question-source summary{cursor:pointer;font-size:14px;color:var(--ui-accent)}
.daily-workspace .question-source :is(ol,div){max-width:var(--read-width);margin:6px auto}
.daily-article .daily-meta{gap:5px 17px;border-bottom:1px solid var(--ui-line);padding-bottom:23px;margin-bottom:24px}
.daily-workspace .daily-markdown{user-select:text;cursor:text;font:var(--read-size)/var(--read-height) var(--read-face);line-break:strict;overflow-wrap:anywhere;text-wrap:pretty}
.daily-workspace .daily-markdown :is(p,ol,ul){font:inherit;line-height:inherit;margin:var(--read-spacing) 0}
.daily-markdown h2{margin:2em 0 .8em;font-size:1.28em;line-height:1.55}
.daily-markdown :is(h3,h4){margin:1.7em 0 .6em;font-size:1.1em}
.daily-markdown :is(ul,ol){padding-left:1.6em}
.daily-markdown li{margin:.45em 0}
.daily-markdown a,.daily-markdown a:not(:disabled):hover{display:inline;cursor:pointer;white-space:normal;color:var(--ui-accent);border:0;background:none;border-radius:0;padding:0;text-decoration:underline;text-underline-offset:4px;text-decoration-thickness:1px}
.daily-markdown a:not(:disabled):hover{background:var(--chosen)}
.daily-markdown table{display:block;overflow-x:auto;border-collapse:collapse;max-width:100%;font-size:.89em;margin:1.3em 0}
.daily-markdown :is(th,td){padding:9px 14px;border:1px solid var(--ui-line);min-width:6em;vertical-align:top}
.daily-markdown th{background:var(--daily-soft)}
.daily-markdown pre{font:.89em/1.7 Consolas,monospace;background:var(--ui-surface);padding:14px;overflow:auto}
.daily-markdown code{font-family:Consolas,monospace;white-space:pre-wrap}
.daily-markdown blockquote,.notes-panel blockquote{margin:1.2em 0;border-left:3px solid var(--ui-accent);padding:1px 16px;line-height:1.9}
.daily-markdown img{display:block;margin:1.4em auto;max-width:100%;height:auto;object-fit:contain;cursor:zoom-in}
.daily-markdown img:focus-visible{outline:2px solid var(--ui-accent);outline-offset:5px}
.daily-article .daily-guess{margin:1.7em 0;padding:20px 22px;background:var(--ui-surface);border-radius:6px}
.daily-article details.daily-guess{padding:0;border-block:1px solid var(--ui-line);border-radius:0;background:none}
.daily-article details.daily-guess[open]{padding-bottom:14px}
.daily-article .daily-guess summary{padding:12px 0;cursor:pointer;color:var(--ui-muted);font:500 14px/1.7 var(--font-ui);overflow-wrap:anywhere}
.daily-guess .daily-markdown p{margin:.4em 0 .7em}
.daily-guess button,.daily-workspace .connections button,.daily-workspace .recall-view button,.daily-workspace .reading-tools button:not(.compact){text-align:left;white-space:normal;overflow-wrap:anywhere}
.daily-workspace .daily-end{padding-top:20px;border-top:1px solid var(--ui-line);margin-top:34px}
.daily-article .daily-end section{margin:18px 0 28px}
.daily-end .personal small{display:block;margin-top:10px}
.daily-end .connections button{padding-left:0;margin:10px 0 3px;font-size:16px}
.daily-end :is(.connections,.takeaway) p{font-size:16px;line-height:1.85;white-space:pre-wrap}
.daily-end .takeaway p{margin-top:7px;font-size:var(--read-size)}
.reading-tools{flex:0 0 clamp(280px,23vw,350px);min-width:0;padding:0 21px 38px;overflow:auto;border-left:1px solid var(--ui-line);background:var(--ui-page)}
.reading-tools>header{position:sticky;top:0;z-index:1;background:var(--ui-page);padding:18px 0 14px}
.reading-tools .toc{gap:4px}
.reading-tools .toc button{justify-content:start;line-height:1.65}
.reading-tools .toc button.sub{padding-left:24px;font-size:13px}
.notes-panel #daily-memo{height:160px}
.notes-panel blockquote{font-size:15px;white-space:pre-wrap;margin:8px 0;max-height:32vh;overflow:auto}
.daily-workspace .reading-tools .notes-panel article{border-top:1px solid var(--ui-line);padding-top:12px}
.daily-workspace .reading-tools .link{padding-left:0}
.daily-workspace .daily-clip{position:absolute;bottom:23px;left:50%;transform:translateX(-50%);box-shadow:0 5px 23px #13264122;z-index:5;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:8px;padding:5px;gap:2px;width:max-content;max-width:94%}
.daily-workspace .daily-clip .plain{font-size:14px}
.daily-workspace .reader-strip{padding:5px clamp(12px,2vw,30px);border-bottom:1px solid var(--ui-line);background:var(--daily-soft);min-height:0;flex:none}
.reader-strip blockquote{white-space:pre-wrap;font-size:14px;max-height:12vh;overflow:auto;margin:3px 0;user-select:text}
.daily-workspace .reader-strip .study-question{flex:1;justify-content:start;text-align:left}
.daily-workspace .find-daily{justify-content:flex-end;background:var(--ui-page);gap:6px}
.daily-workspace .find-daily input{max-width:32em;padding:5px 9px}
.daily-workspace .find-daily small{white-space:nowrap}
.daily-workspace .article-actions{gap:4px 14px}
.daily-workspace .article-actions .link{font-size:13px;padding:3px 0;color:var(--ui-muted)}
.daily-workspace .daily-marker,.daily-workspace .daily-stop{position:absolute;z-index:1;left:calc(100% + 4px);color:var(--ui-accent);background:var(--ui-page);width:28px;height:28px;padding:0}
.daily-workspace .daily-marker{left:calc(var(--gutter) - 28px);border:none;border-radius:2px;border-left:3px solid currentColor;color:var(--copper,var(--ui-accent));font-size:13px;background:none;min-height:22px;height:22px;width:24px}
.daily-workspace .daily-stop{left:calc(100% - var(--gutter) + 2px);color:var(--daily-positive)}
.daily-workspace .daily-marker:hover,.daily-workspace .daily-stop:hover{background:var(--chosen)}
.daily-workspace .daily-article ::highlight(learndesk-daily-match){background-color:color-mix(in srgb,#e8af43 48%,transparent);text-decoration:underline;text-decoration-color:var(--ui-accent)}
.daily-workspace dialog.daily-picture{width:min(90vw,1440px);padding:0;overflow:hidden}
.daily-workspace .daily-picture header{padding:8px 16px}
.daily-picture .picture-view{display:flex;overflow:auto;max-height:calc(88vh - 64px)}
.daily-picture img{margin:auto;max-width:100%;max-height:calc(88vh - 64px);cursor:zoom-in}
.daily-picture .zoomed img{max-width:none;max-height:none;cursor:zoom-out}
.daily-workspace .daily-message{padding:14px 17px;background:var(--daily-soft);border-left:3px solid var(--ui-accent);margin:18px 0;line-height:1.9}
.daily-workspace .daily-message p{margin:6px 0;white-space:pre-wrap}
.daily-workspace .daily-message b{color:var(--ui-accent)}
.daily-workspace .daily-outline{border-color:color-mix(in srgb,var(--ui-accent) 40%,var(--ui-page));color:var(--ui-accent);font-weight:600}
.daily-workspace .daily-error,.daily-workspace .loading-article{padding:12px 20px;flex:none;background:var(--ui-surface);border-left:3px solid #c97526}
.daily-workspace .daily-grid{display:grid;grid-template-columns:minmax(0,1fr) clamp(240px,22vw,315px);gap:clamp(26px,4vw,70px);align-items:start;max-width:1210px;margin:auto;padding:36px clamp(23px,3.6vw,60px) 52px}
.daily-aside{border-left:1px solid var(--ui-line);padding-left:22px;min-width:0;position:sticky;top:20px;max-height:calc(100vh - 175px);overflow:auto}
.daily-aside section+section{margin-top:19px;border-top:1px solid var(--ui-line);padding-top:19px}
.daily-aside h3{margin-bottom:12px}
.daily-aside section p{line-height:1.85;margin:9px 0;font-size:14px}
.recall-view{max-width:720px;margin:8vh auto;padding:24px}
.recall-view h1{margin:17px 0;font-size:clamp(23px,2.1vw,31px);line-height:1.65}
.recall-view .row{margin-block:22px}
.daily-workspace .daily-original{background:var(--ui-page);color:var(--ui-ink);width:min(830px,94vw);max-height:88vh;border:1px solid var(--ui-line);border-radius:10px;padding:0 24px 20px;box-shadow:0 15px 65px #16203b30}
.daily-original::backdrop{background:#14244466}
.daily-original header{padding:13px 0;position:sticky;top:0;background:var(--ui-page);border-bottom:1px solid var(--ui-line)}
.daily-check p,.daily-check label{display:block;margin:15px 0;line-height:1.8}
.daily-check textarea{display:block;width:100%;height:105px;margin-top:6px;resize:vertical}
@media(max-width:1480px){.ui.daily-workspace:not(.focused) .daily-tabs button:not(.primary){padding-inline:7px}.daily-workspace:not(.focused) .daily-tabs [aria-label="全局搜索"] span{display:none}}
@media(max-width:1320px){.daily-tabs button span{display:none}.daily-tabs .chapter-now{visibility:hidden}}
@media(max-width:1100px){.reading-tools{position:absolute;inset:0 0 0 auto;width:min(350px,92%);box-shadow:-8px 0 30px #121e3114;z-index:3}.daily-workspace .daily-grid{gap:24px}}
@media(min-width:746px) and (max-width:1100px){
  .reading-tools.daily-clue-side{position:static;flex:0 0 clamp(222px,28vw,280px);padding-inline:16px;box-shadow:none}
  .reading-studio:has(.daily-clue-side) .daily-article{width:calc(100% - 20px);--gutter:28px}
}
@media(max-width:970px){.ui .daily-tabs button{padding:6px}.daily-tabs .to-shelf{display:none}.daily-workspace .daily-grid{grid-template-columns:minmax(0,1fr) 208px;padding:24px 17px}.daily-aside{padding-left:14px}}
@media(max-width:745px){.daily-workspace .daily-grid{display:flex;flex-direction:column}.daily-aside{position:static;width:100%;border-left:0;border-top:1px solid var(--ui-line);padding:17px 0 0;max-height:none}.daily-article{width:calc(100% - 60px)}.daily-workspace .daily-marker{left:100%}.daily-workspace .daily-stop{left:-28px}.daily-workspace .reader-strip{gap:4px}}
</style>
