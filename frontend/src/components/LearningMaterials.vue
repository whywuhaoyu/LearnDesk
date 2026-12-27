<script setup lang="ts">
import {AlignJustify,CircleHelp,LayoutGrid,List} from 'lucide-vue-next'
import {inquiryReady,inquiryDialogOpen,captureInquiry,markInquiry,type CaptureMode,type InquirySource} from '../inquiry'
import {captureReading} from '../readingInquiry'
import ReadingLinks from './ReadingLinks.vue'
import InquiryReminder from './InquiryReminder.vue'
import AppSelect from './AppSelect.vue'
import MarkdownEditor from './MarkdownEditor.vue'
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowLeft,ArrowRightLeft,BookOpen,ChevronDown,ChevronLeft,ChevronRight,FileText,Folder,FolderPlus,Link,MoreHorizontal,PenLine,Play,Plus,RotateCcw,Search,Trash2,Upload,Video,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {date} from '../types'
import {categoryOptions,materialNames,materialTime,type Category,type MaterialItem,type MaterialKind,type MaterialList,type MaterialNote,type MaterialSource,type VideoProgress} from '../material_types'
import {createMaterialsSaver} from '../materials'
import DocumentPreview from './DocumentPreview.vue'
import CategoryPicker from './CategoryPicker.vue'
import MaterialArchive from './MaterialArchive.vue'
import WorkbenchHistory from './LocalQuestionHistory.vue'
import {materialArchive} from '../material_archive'
import '../materials.css'

type LibraryLayout='list'|'compact'|'grid'
export interface MaterialView {layout?:LibraryLayout;history?:boolean;historyQuery?:string;historyPage?:number;category:string;kind:string;query:string;removed:boolean;page:number;scroll:number;expanded:string[]}
const props=defineProps<{desk:any;revisit?:InquirySource;initialView?:MaterialView;initialItem?:MaterialItem|'archive'}>(),d=props.desk
const emit=defineEmits<{bank:[value:{id:string;action:'practice'|'questions'}];import:[batchId:string];read:[id:string]}>()
const sourceView=ref<'mine'|'deeptutor'>(props.revisit?.kind==='assistant'||props.initialView?.history?'deeptutor':'mine')
const layout=ref<LibraryLayout>(props.initialView?.layout||'list')
const viewModes={list:{icon:List,label:'普通列表'},compact:{icon:AlignJustify,label:'紧凑列表'},grid:{icon:LayoutGrid,label:'宫格'}}
const temporaryVideo=ref(props.revisit?.seconds!=null)
const historyPage=ref<InstanceType<typeof WorkbenchHistory>>()
const materialsRoot=ref<HTMLElement>()
const categories=ref<Category[]>([]),listing=ref<MaterialList>({items:[],total:0,page:1,page_size:20})
const start=props.initialView
const category=ref(start?.category||'all'),kind=ref(start?.kind||'all'),query=ref(start?.query||''),removed=ref(start?.removed||false),page=ref(start?.page||1)
const rowsViewport=ref<HTMLElement>()
const directoryOpen=ref(false),directoryToggle=ref<HTMLButtonElement>(),closeToggle=ref<HTMLButtonElement>()
async function openDirectory(){
  directoryOpen.value=true
  await nextTick()
  closeToggle.value?.focus()
}
function closeDirectory(){
  if(!directoryOpen.value)return
  directoryOpen.value=false
  void nextTick(()=>directoryToggle.value?.focus({preventScroll:true}))
}
let listScroll=start?.scroll||0
function snapshotView():MaterialView{
  const history=historyPage.value?.position()
  return {layout:layout.value,history:sourceView.value==='deeptutor',historyQuery:history?.query,historyPage:history?.page,category:category.value,kind:kind.value,query:query.value,removed:removed.value,page:page.value,scroll:rowsViewport.value?.scrollTop??listScroll,expanded:[...expanded.value]}
}
async function restoreList(){
  await refresh();await nextTick()
  if(rowsViewport.value)rowsViewport.value.scrollTop=listScroll
}
const selected=ref<MaterialItem|null>(null),checked=ref<string[]>([]),error=ref(''),busy=ref(false),loading=ref(false)
const videoElement=ref<HTMLVideoElement|null>(null),mediaError=ref(''),saver=createMaterialsSaver()
const noteEditor=ref<InstanceType<typeof MarkdownEditor>>(),newNoteEditor=ref<InstanceType<typeof MarkdownEditor>>(),formDiscard=ref(false)
const note=saver.note,video=saver.video,options=computed(()=>categoryOptions(categories.value))
const pageCount=computed(()=>Math.max(1,Math.ceil(listing.value.total/20)))
const currentOption=computed(()=>options.value.find(row=>row.id===category.value))
const categoryLabel=computed(()=>removed.value?'已移除':category.value==='all'?'全部资料':category.value==='unclassified'?'未分类':currentOption.value?.name||'学习资料')
const categoryPath=computed(()=>removed.value?'移除的资料可随时恢复':currentOption.value?.path||'学习资料')
const treeQuery=ref(''),expanded=ref<string[]>([]),modal=ref<HTMLElement|null>(null)
const branchIds=computed(()=>new Set(categories.value.map(row=>row.parent_id).filter(Boolean)))
const visibleCategories=computed(()=>{
  const search=treeQuery.value.trim().toLocaleLowerCase()
  if(!search)return options.value.filter(row=>row.ancestors.every(id=>expanded.value.includes(id)))
  const matches=options.value.filter(row=>row.path.toLocaleLowerCase().includes(search)),ids=new Set(matches.flatMap(row=>[row.id,...row.ancestors]))
  return options.value.filter(row=>ids.has(row.id))
})
const checkedItems=computed(()=>listing.value.items.filter(item=>checked.value.includes(item.kind+':'+item.id)))
const allChecked=computed(()=>listing.value.items.length>0&&checked.value.length===listing.value.items.length)
const sources=ref<MaterialSource[]>([]),archive=ref<InstanceType<typeof MaterialArchive>>()
const form=reactive({mode:'',id:'',title:'',category_id:'',parent_id:'',position:0,format:'markdown',body:'',targetBank:'',sourceId:'',pageStart:1,pageEnd:null as number|null,layout:'auto',ocr:false})
const parentOptions=computed(()=>options.value.filter(row=>row.id!==form.id&&!row.ancestors.includes(form.id)))
const destinationPath=computed(()=>options.value.find(row=>row.id===form.category_id)?.path||'未分类')
const formTitle=computed(()=>form.mode==='category'?(form.id?'编辑分类':'新增分类'):form.mode==='bank'?'新建题库':form.mode==='note'?'新建笔记':form.mode==='metadata'?'编辑名称与分类':form.mode==='move'?`移动 ${checkedItems.value.length} 项资料`:form.mode==='sources'?'加入已有来源':'从资料生成题目')
const formDescription=computed(()=>form.mode==='category'?'为题库、文档、笔记和视频建立归属。':form.mode==='move'?'选择目标分类，统一整理本页选中的资料。':form.mode==='metadata'?'更新展示名称与分类，已有学习记录继续保留。':'')
let listSequence=0,detailSequence=0,mediaFailureSequence=0,disposed=false,searchTimer:ReturnType<typeof setTimeout>|undefined
let formReturnFocus:HTMLElement|null=null
const idPath=(id:string)=>encodeURIComponent(id)
const fail=(e:unknown)=>e instanceof Error?e.message:String(e)
const currentCategory=()=>['all','unclassified'].includes(category.value)?null:category.value
const labelKind=(item:MaterialItem)=>item.kind==='note'&&item.format==='text'?'纯文本':materialNames[item.kind]
const iconFor=(item:MaterialItem)=>item.kind==='bank'?BookOpen:item.kind==='video'?Video:FileText
const saveLabel=(state:string)=>({saved:'已保存',pending:'等待保存',saving:'正在保存…',error:'保存失败'}[state]||state)
async function run(action:()=>Promise<unknown>){if(busy.value)return;busy.value=true;error.value='';try{await action()}catch(e){error.value=fail(e)}finally{busy.value=false}}
async function flush(){await noteEditor.value?.flush();await newNoteEditor.value?.flush();if(form.mode==='note'&&(form.title.trim()||form.body.trim()))throw new Error('新笔记尚未保存，请先保存或明确放弃后再离开。');await historyPage.value?.flush();if(archive.value)await archive.value.flush();else await materialArchive.stop();await saver.flush(videoElement.value)}
async function reloadNote(){
  if(!note.conflict||!note.id)return
  await noteEditor.value?.flush()
  if(!await d.ask('载入本机记录','本次未保存的编辑会被放弃，请先复制需要保留的文字。已保存的笔记不会被改写。','放弃本次编辑并载入',true))return
  const {id,generation}=note
  if(note.stale||(await api<{generation:string}>('/bootstrap')).generation!==generation){window.location.reload();return}
  const saved=await api<MaterialNote>(`/materials/${idPath(id)}/note`)
  if(!disposed&&id===note.id&&generation===note.generation)saver.loadNote(id,generation,saved)
}
async function loadCategories(){const data=await api<Category[]>('/categories');if(!disposed)categories.value=data}
async function loadList(){
  const sequence=++listSequence;loading.value=true
  const params=new URLSearchParams({category_id:category.value,kind:kind.value,q:query.value,removed:String(removed.value),page:String(page.value),page_size:'20'})
  try{const data=await api<MaterialList>('/materials?'+params);if(sequence===listSequence&&!disposed){listing.value=data;checked.value=[];if(page.value>1&&page.value>Math.max(1,Math.ceil(data.total/20))){page.value=1;await loadList()}}}
  finally{if(sequence===listSequence)loading.value=false}
}
async function refresh(){await Promise.all([loadCategories(),loadList(),d.refreshBankMetadata?.()])}
async function chooseCategory(id:string,showRemoved=false){await flush();if(showRemoved&&kind.value==='bank')kind.value='all';++detailSequence;saver.clear();selected.value=null;category.value=id;removed.value=showRemoved;page.value=1;await loadList();closeDirectory()}
async function back(){await flush();temporaryVideo.value=false;++detailSequence;saver.clear();selected.value=null;mediaError.value='';await restoreList()}
async function openItem(item:MaterialItem,read=true){
  listScroll=rowsViewport.value?.scrollTop??listScroll
  await flush();const sequence=++detailSequence,generation=d.generation
  if(item.kind==='document'&&!item.removed&&read){emit('read',item.id);return}
  if(item.kind==='bank'){saver.clear();selected.value=item;return}
  const [detail,content]=await Promise.all([api<MaterialItem>(`/materials/${idPath(item.id)}`),item.kind==='note'?api<MaterialNote>(`/materials/${idPath(item.id)}/note`):item.kind==='video'?api<VideoProgress>(`/materials/${idPath(item.id)}/progress`):Promise.resolve(null)])
  if(sequence!==detailSequence||disposed||generation!==d.generation)return
  saver.clear();selected.value=detail;mediaError.value=''
  if(detail.kind==='note')saver.loadNote(item.id,generation,content as MaterialNote)
  if(detail.kind==='video')saver.loadVideo(item.id,generation,content as VideoProgress)
  await nextTick()
}
function loadedMedia(){
  const element=videoElement.value;if(!element||!selected.value||selected.value.id!==video.id)return
  const duration=Number.isFinite(element.duration)?Math.max(0,element.duration):0
  if(temporaryVideo.value&&selected.value.id===props.revisit?.materialId){
    video.ready=false;video.duration=duration
    const at=props.revisit.seconds??0
    if(at<=duration)element.currentTime=at
    else mediaError.value='视频时长已有变化，无法定位原来的时间点。'
    return
  }
  video.ready=true;video.duration=duration;video.position=Math.max(0,Math.min(video.position,duration));element.currentTime=video.position
  saver.sampleVideo(element)
}
async function mediaFailed(event:Event){
  const element=event.currentTarget as HTMLVideoElement,item=selected.value
  if(!item||item.kind!=='video'||element!==videoElement.value||item.id!==video.id||video.generation!==d.generation)return
  const id=item.id,generation=d.generation,detail=detailSequence,sequence=++mediaFailureSequence,code=element.error?.code
  let message='视频无法读取，请检查本机文件后重新定位。'
  try{
    const response=await fetch(`/api/materials/${idPath(id)}/media`,{headers:{Range:'bytes=0-0'}})
    try{await response.body?.cancel()}catch{ /* 诊断只读响应头，立即释放媒体流。 */ }
    if(response.status===404)message='原视频文件已失联，可能已移动、重命名或删除。请重新定位文件。'
    else if(response.ok&&(code===3||code===4))message='当前视频无法解码，或本机 WebView2 不支持此编码。可重新定位其他受支持的视频文件。'
  }catch{ /* 请求失败时保留读取提示，不将网络错误误判为编码不支持。 */ }
  if(!disposed&&selected.value?.id===id&&generation===d.generation&&detail===detailSequence&&sequence===mediaFailureSequence)mediaError.value=message
}
function saveMedia(){if(temporaryVideo.value)return;saver.sampleVideo(videoElement.value);void saver.saveVideo().catch(()=>{})}
function resetForm(mode:string){Object.assign(form,{mode,id:'',title:'',category_id:currentCategory()||'',parent_id:'',position:0,format:'markdown',body:'',targetBank:d.bankId,sourceId:'',pageStart:1,pageEnd:null,layout:'auto',ocr:false})}
async function closeForm(){if(busy.value)return;if(form.mode==='note'){try{await newNoteEditor.value?.flush()}catch(e){error.value=fail(e);return}if(form.title.trim()||form.body.trim()){formDiscard.value=true;return}}form.mode=''}
async function changeNoteFormat(value:string){try{await newNoteEditor.value?.flush();form.format=value}catch(e){error.value=fail(e)}}
function modalKey(event:KeyboardEvent){
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();if(formDiscard.value)formDiscard.value=false;else closeForm();return}
  if(event.key!=='Tab'||!modal.value||modal.value.querySelector(':popover-open'))return
  const elements=Array.from(modal.value.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex="0"]')).filter(element=>element.getClientRects().length>0)
  const first=elements[0],last=elements.at(-1);if(!first)return
  if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
}
function toggleBranch(id:string){expanded.value=expanded.value.includes(id)?expanded.value.filter(value=>value!==id):[...expanded.value,id]}
function closeMenu(event:Event){(event.currentTarget as HTMLElement).closest('details')?.removeAttribute('open')}
function closeMenus(except?:HTMLDetailsElement){materialsRoot.value?.querySelectorAll<HTMLDetailsElement>('.materials-add-menu[open]').forEach(menu=>{if(menu!==except)menu.open=false})}
function menuToggle(event:Event){const menu=event.target;if(menu instanceof HTMLDetailsElement&&menu.open&&menu.classList.contains('materials-add-menu'))closeMenus(menu)}
function outsideMenus(event:Event){if(!(event.target instanceof Node))return;materialsRoot.value?.querySelectorAll<HTMLDetailsElement>('.materials-add-menu[open]').forEach(menu=>{if(!menu.contains(event.target as Node))menu.open=false})}
function blurMenus(){closeMenus()}
function menuKey(event:KeyboardEvent){
  if(event.key!=='Escape'||event.isComposing)return
  const menu=materialsRoot.value?.querySelector<HTMLDetailsElement>('.materials-add-menu[open]');if(!menu)return
  event.preventDefault();event.stopPropagation();closeMenus();menu.querySelector<HTMLElement>('summary')?.focus({preventScroll:true})
}
function newCategory(){resetForm('category');form.parent_id=currentCategory()||''}
function editCategory(){const row=categories.value.find(row=>row.id===category.value);if(!row)return;resetForm('category');Object.assign(form,{id:row.id,title:row.name,parent_id:row.parent_id||'',position:row.position})}
function editMetadata(){if(!selected.value)return;resetForm('metadata');Object.assign(form,{id:selected.value.id,title:selected.value.title,category_id:selected.value.category_id||''})}
async function submitForm(){
  const generation=d.generation
  if(['category','bank','note','metadata'].includes(form.mode)&&!form.title.trim())throw new Error('请填写名称。')
  if(form.mode==='category'){
    const path=form.id?`/categories/${idPath(form.id)}/update`:'/categories'
    await api(path,{generation,name:form.title.trim(),parent_id:form.parent_id||null,...(form.id?{position:form.position}:{})})
  }else if(form.mode==='bank'){
    await api('/banks',{generation,title:form.title.trim(),category_id:form.category_id||null})
  }else if(form.mode==='note'){
    await newNoteEditor.value?.flush()
    const item=await api<MaterialItem>('/materials',{generation,kind:'note',title:form.title.trim(),category_id:form.category_id||null,format:form.format,body:form.body})
    form.mode=''
    await nextTick()
    await openItem(item)
  }else if(form.mode==='metadata'){
    await flush();const item=selected.value;if(!item)return
    const result=await api<any>(`${item.kind==='bank'?'/banks':'/materials'}/${idPath(item.id)}/update`,{generation,title:form.title.trim(),category_id:form.category_id||null})
    selected.value={...item,...(item.kind==='bank'?{title:result.title,category_id:result.category_id,category_path:options.value.find(row=>row.id===result.category_id)?.path.split(' / ')||[]}:result)}
  }else if(form.mode==='move'){
    const items=listing.value.items.filter(item=>checked.value.includes(item.kind+':'+item.id)).map(({id,kind})=>({id,kind}))
    if(!items.length)throw new Error('请先选择资料。')
    await api('/materials/move',{generation,items,category_id:form.category_id||null})
  }else if(form.mode==='sources'){
    const source=sources.value.find(row=>row.id===form.sourceId);if(!source)throw new Error('请选择一份来源文档。')
    await api('/materials',{generation,kind:source.kind==='pdf'?'document':'note',title:form.title.trim()||source.name,document_id:source.id,category_id:form.category_id||null})
  }else if(form.mode==='generate'){
    if(!selected.value||!form.targetBank)throw new Error('请选择目标题库。')
    await flush()
    const batch=await api<{id:string}>(`/materials/${idPath(selected.value.id)}/question-import`,{generation,bank_id:form.targetBank,page_start:form.pageStart,page_end:form.pageEnd,layout:form.layout,ocr:form.ocr})
    form.mode='';emit('import',batch.id);return
  }
  form.mode='';await refresh()
}
async function deleteCategory(){
  const row=categories.value.find(row=>row.id===category.value);if(!row)return
  form.mode=''
  if(!await d.ask('删除分类','分类「'+row.name+'」必须已移出全部子分类和关联资料，已移除资料也需要先移动。','删除分类',true)){form.mode='category';return}
  await api(`/categories/${idPath(row.id)}/delete`,{generation:d.generation});category.value='all';await refresh()
}
const categoryTemplates:Array<{id:'general'|'exam'|'language'|'tech'|'research';label:string}>=[
  {id:'general',label:'添加通用学科模板'},
  {id:'exam',label:'添加考试备考模板'},
  {id:'language',label:'添加外语学习模板'},
  {id:'tech',label:'添加编程与技术模板'},
  {id:'research',label:'添加学术研究模板'},
]
async function addTemplate(template:'general'|'exam'|'language'|'tech'|'research'='general'){
  await api('/categories/template',{generation:d.generation,template})
  await refresh()
  const chosen=categoryTemplates.find(t=>t.id===template)?.label.replace('添加','')||'学科分类模板'
  d.notify(`${chosen}已添加，可自由改名、调整层级与批量归类。`)
}
async function showSources(){resetForm('sources');sources.value=await api<MaterialSource[]>('/materials/sources')}
async function importFiles(type:'document'|'note'|'video'){
  await archive.value?.open(type)
}
async function browseArchive(id?:string){kind.value='all';query.value='';await chooseCategory('all');if(id)await openItem(await api<MaterialItem>(`/materials/${idPath(id)}`))}
async function openArchive(){await archive.value?.open()}
async function changeSource(value:'mine'|'deeptutor'){await flush();++detailSequence;saver.clear();selected.value=null;sourceView.value=value}
async function openCopiedMaterial(id:string){sourceView.value='mine';await refresh();await openItem(await api<MaterialItem>(`/materials/${idPath(id)}`))}
async function readSelected(){if(!selected.value)return;await flush();emit('read',selected.value.id)}
function refreshArchive(){void refresh().catch(e=>{error.value=fail(e)})}
async function relink(){
  const item=selected.value;if(!item||item.kind!=='video')return
  await flush();const paths=await native<string[]>('pick_material_files',{kind:'video'});if(!paths.length)return
  if(paths.length!==1)throw new Error('重新定位时请选择一份视频文件。')
  const result=await api<MaterialItem>(`/materials/${idPath(item.id)}/relink`,{generation:d.generation,path:paths[0]});await openItem(result)
}
async function removeItem(){
  const item=selected.value;if(!item||item.kind==='bank')return
  await flush()
  if(!item.removed&&!await d.ask('移除资料','移除「'+item.title+'」后，可在已移除视图恢复。正文、播放进度和导入原件都会保留。','移除资料'))return
  await api(`/materials/${idPath(item.id)}/${item.removed?'restore':'remove'}`,{generation:d.generation});await back()
}
async function chooseBank(action:'practice'|'questions'){if(!selected.value)return;await flush();emit('bank',{id:selected.value.id,action})}
function toggleAll(){checked.value=allChecked.value?[]:listing.value.items.map(item=>item.kind+':'+item.id)}
function onKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||inquiryDialogOpen.value)return
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'&&!form.mode&&!selected.value){
    const field=materialsRoot.value?.querySelector<HTMLInputElement>('.materials-toolbar input[type="search"],.materials-toolbar .search input')
    if(field){event.preventDefault();field.focus();field.select()}
    return
  }
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();void run(flush)}}
watch([kind,removed],()=>{page.value=1;void loadList().catch(e=>{error.value=fail(e)})})
watch(query,()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{page.value=1;void loadList().catch(e=>{error.value=fail(e)})},250)})
watch(()=>d.generation,()=>{materialArchive.invalidate(d.generation);++detailSequence;saver.clear();selected.value=null;void run(refresh)})
watch([category,options],()=>{expanded.value=[...new Set([...expanded.value,...(currentOption.value?.ancestors||[])])]})
watch(()=>form.mode,async(value,previous)=>{
  formDiscard.value=false
  if(value&&!previous){formReturnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null;error.value='';await nextTick();modal.value?.querySelector<HTMLElement>('[autofocus],input:not(:disabled),.category-picker-trigger')?.focus({preventScroll:true})}
  else if(!value&&previous){await nextTick();if(formReturnFocus?.isConnected)formReturnFocus.focus({preventScroll:true})}
})
onMounted(()=>{
  if(start)expanded.value=[...start.expanded]
  d.materialsFlush=flush
  window.addEventListener('keydown',onKey)
  document.addEventListener('pointerdown',outsideMenus,true)
  document.addEventListener('focusin',outsideMenus,true)
  window.addEventListener('blur',blurMenus)
  const generation=d.generation
  void run(async()=>{
    await restoreList()
    if(disposed||generation!==d.generation||!props.initialItem)return
    if(props.initialItem==='archive')await openArchive()
    else await openItem(props.initialItem,!start)
  })
})
onUnmounted(()=>{disposed=true;++detailSequence;++listSequence;clearTimeout(searchTimer);saver.cancelTimers();window.removeEventListener('keydown',onKey);document.removeEventListener('pointerdown',outsideMenus,true);document.removeEventListener('focusin',outsideMenus,true);window.removeEventListener('blur',blurMenus);if(d.materialsFlush===flush)d.materialsFlush=async()=>{}})
function source():InquirySource|undefined{
  const item=selected.value||checkedItems.value.length===1&&checkedItems.value[0]
  if(!item||item.removed)return
  if(item.kind==='bank')return {kind:'practice',title:item.title,bankId:item.id}
  const seconds=item.kind==='video'&&item.id===video.id?videoElement.value?.currentTime??video.position:undefined
  const picked=window.getSelection()
  const quote=item.kind==='note'&&picked&&!picked.isCollapsed&&materialsRoot.value?.querySelector('.materials-note-detail')?.contains(picked.anchorNode)&&
    materialsRoot.value.querySelector('.materials-note-detail')?.contains(picked.focusNode)?picked.toString().trim():undefined
  return {kind:item.kind==='note'?'note':'material',title:item.title,materialId:item.id,seconds,quote}
}
function capture(mode:CaptureMode='new',instant=false){
  if(historyPage.value)return historyPage.value.capture(mode)
  const current=source()
  if(!current){captureInquiry(undefined,mode);return}
  if(selected.value?.kind==='video')videoElement.value?.pause()
  if(instant)markInquiry(current)
  else captureReading(current,mode)
}
function mediaPosition(){return {view:snapshotView(),materialId:'',request:selected.value||undefined,
  source:historyPage.value?.position().source||(temporaryVideo.value?source():undefined)}}
defineExpose({flush,openItem,openArchive,snapshotView,capture,mediaPosition})
</script>

<template>
  <section ref="materialsRoot" class="materials-page" :data-layout="layout" aria-label="学习资料" @toggle.capture="menuToggle" @keydown.capture="menuKey">
    <div v-if="selected" class="materials-heading">
      <div><div class="eyebrow">整理与学习</div><h1>学习资料</h1><p>把题库、文档、笔记和视频放在熟悉的位置。</p></div>
      <button :disabled="busy" @click="run(back)"><ArrowLeft/>返回资料列表</button>
    </div>
    <p v-if="error" class="materials-error" role="alert">{{error}}<button class="icon" aria-label="关闭提示" @click="error=''"><X/></button></p>
    <nav v-if="!selected&&sourceView==='deeptutor'" class="materials-source-tabs" aria-label="资料来源">
      <button :disabled="busy" @click="run(()=>changeSource('mine'))"><ArrowLeft/>我的资料</button>
      <strong>本地问答记录</strong>
    </nav>
    <WorkbenchHistory v-if="!selected&&sourceView==='deeptutor'" ref="historyPage" :generation="d.generation" :initial-query="start?.historyQuery" :initial-page="start?.historyPage" :revisit="revisit" @open-material="id=>run(()=>openCopiedMaterial(id))" @saved="refreshArchive"/>
    <div v-else-if="!selected" class="materials-layout">
      <aside class="materials-directory" :class="{opened:directoryOpen}" aria-label="分类目录" @keydown.esc="closeDirectory">
        <div class="materials-directory-heading"><button ref="closeToggle" class="directory-toggle" @click="closeDirectory"><ArrowLeft/>收起分类</button><strong>分类</strong><div class="actions"><button class="icon" aria-label="新增分类" :disabled="busy" @click="newCategory"><Plus/></button><details name="materials-actions" class="materials-add-menu materials-directory-more"><summary aria-label="分类更多操作"><MoreHorizontal/></summary><div><button v-for="tpl in categoryTemplates" :key="tpl.id" :disabled="busy" @click="event=>{closeMenu(event);run(()=>addTemplate(tpl.id))}"><FolderPlus/>{{tpl.label}}</button></div></details></div></div>
        <div class="materials-directory-search"><Search/><input v-model="treeQuery" type="search" aria-label="搜索分类" placeholder="搜索分类…"/></div>
        <div class="materials-tree-scroll"><nav class="materials-tree" aria-label="资料分类">
          <button class="materials-system-category" :class="{active:category==='all'&&!removed}" :aria-current="category==='all'&&!removed?'page':undefined" @click="run(()=>chooseCategory('all'))"><BookOpen/><span>全部资料</span></button>
          <button class="materials-system-category" :class="{active:category==='unclassified'&&!removed}" :aria-current="category==='unclassified'&&!removed?'page':undefined" @click="run(()=>chooseCategory('unclassified'))"><Folder/><span>未分类</span></button>
          <div class="materials-tree-divider"/>
          <div v-for="row in visibleCategories" :key="row.id" class="materials-tree-row" :style="{'--tree-depth':Math.min(row.depth,6)}" :class="{active:category===row.id&&!removed}">
            <button v-if="branchIds.has(row.id)" class="materials-tree-toggle" :aria-label="(treeQuery||expanded.includes(row.id)?'收起':'展开')+'分类 '+row.name" :aria-expanded="!!treeQuery||expanded.includes(row.id)" :disabled="!!treeQuery" @click="toggleBranch(row.id)"><ChevronDown v-if="treeQuery||expanded.includes(row.id)"/><ChevronRight v-else/></button><span v-else class="materials-tree-spacer"/>
            <button class="materials-tree-select" :title="row.path" :aria-current="category===row.id&&!removed?'page':undefined" @click="run(()=>chooseCategory(row.id))"><Folder/><span>{{row.name}}</span><small>{{row.count}}</small></button>
          </div>
          <p v-if="!options.length" class="materials-tree-hint">按学习方向创建分类，各分支可有不同深度。</p><div v-else-if="!visibleCategories.length" class="materials-tree-hint">没有匹配的分类<button @click="treeQuery=''">清空搜索</button></div>
        </nav></div>
        <div class="materials-directory-footer"><button :class="{active:removed}" :aria-current="removed?'page':undefined" @click="run(()=>chooseCategory('all',true))"><Trash2/>已移除</button></div>
      </aside>
      <div class="materials-list-panel">
        <div class="materials-list-title">
          <div class="materials-list-title-copy">
            <button class="directory-toggle" ref="directoryToggle" :aria-expanded="directoryOpen" @click="openDirectory"><Folder/>浏览分类</button>
            <h1 :title="categoryPath">{{categoryLabel}}<small>{{listing.total}} 项</small></h1>
            <button class="materials-history" :disabled="busy" @click="run(()=>changeSource('deeptutor'))">本地问答记录</button>
          </div>
          <div v-if="!removed" class="actions materials-create-actions"><button :disabled="busy" @click="resetForm('note')"><PenLine/>新建笔记</button><details name="materials-actions" class="materials-add-menu"><summary aria-label="资料更多操作"><MoreHorizontal/></summary><div><button :disabled="busy" @click="event=>{closeMenu(event);resetForm('bank')}"><BookOpen/>新建题库</button><button :disabled="busy" @click="event=>{closeMenu(event);run(showSources)}"><Link/>加入已有来源</button></div></details><details name="materials-actions" class="materials-add-menu materials-save-menu"><summary><Upload/>保存到学习资料<ChevronDown/></summary><div><button :disabled="busy" @click="event=>{closeMenu(event);run(()=>importFiles('document'))}">保存 PDF 副本</button><button :disabled="busy" @click="event=>{closeMenu(event);run(()=>importFiles('note'))}">保存笔记副本</button><button :disabled="busy" @click="event=>{closeMenu(event);run(()=>importFiles('video'))}">引用本机视频</button></div></details></div>
        </div>
        <div class="materials-toolbar"><div class="search"><Search/><input v-model="query" aria-label="搜索学习资料" placeholder="搜索资料名称或分类路径"/></div><AppSelect v-model="kind" label="资料类型" :options="[{value:'all',label:'全部类型'},...(!removed?[{value:'bank',label:'题库'}]:[]),{value:'document',label:'文档'},{value:'note',label:'笔记'},{value:'video',label:'视频'}]"/><div class="materials-view" role="group" aria-label="资料浏览方式"><button v-for="(value,key) in viewModes" :key="key" class="icon" :title="value.label" :aria-label="value.label" :aria-pressed="layout===key" @click="layout=key"><component :is="value.icon"/></button></div><button v-if="currentCategory()&&!removed" class="materials-manage-category" :disabled="busy" @click="editCategory"><PenLine/>管理当前分类</button></div>
        <div v-if="checked.length" class="materials-selection-bar" role="status"><strong>已选 {{checked.length}} 项 <span>· 仅本页</span></strong><button :disabled="busy" @click="resetForm('move')"><ArrowRightLeft/>移动分类</button><button class="materials-clear-selection" @click="checked=[]">取消选择<X/></button></div>
        <div v-if="materialArchive.state.files.length" class="materials-archive-summary"><span>保存清单 · {{materialArchive.state.files.length}} 份</span><button @click="openArchive">继续查看清单</button></div>
        <div ref="rowsViewport" class="materials-table-scroll" :aria-busy="loading">
          <table class="materials-table"><thead><tr><th><input type="checkbox" :checked="allChecked" :indeterminate="checked.length>0&&!allChecked" aria-label="全选本页资料" @change="toggleAll"/></th><th>资料名称</th><th>类型</th><th>所属分类</th><th>新增时间</th><th><span class="materials-sr-only">操作</span></th></tr></thead><tbody><tr v-for="item in listing.items" :key="item.kind+item.id" :class="{'is-checked':checked.includes(item.kind+':'+item.id)}"><td><input type="checkbox" v-model="checked" :value="item.kind+':'+item.id" :aria-label="'选择 '+item.title"/></td><td><button class="materials-row-title" @click="run(()=>openItem(item))"><span class="materials-row-icon" :data-kind="item.kind"><video v-if="layout==='grid'&&item.kind==='video'&&!item.removed" muted preload="metadata" aria-hidden="true" :src="'/api/materials/'+idPath(item.id)+'/media#t=0.1'"/><component v-else :is="iconFor(item)"/></span><span>{{item.title}}<small>{{item.kind==='bank'?(item.count||0)+' 道题目':item.kind==='video'?'引用本机原文件':item.kind==='note'?(item.format==='text'?'纯文本笔记':'Markdown 笔记'):'已保存 PDF 副本'}}</small></span></button></td><td><span class="badge">{{labelKind(item)}}</span></td><td class="materials-category-cell" :title="item.category_path.join(' / ')">{{item.category_path.at(-1)||'未分类'}}</td><td class="materials-date" :title="date(item.created_at)">{{date(item.created_at,'date')}}</td><td><button v-if="layout==='list'&&!item.removed" class="materials-open-link" :aria-label="'打开 '+item.title" @click="run(()=>openItem(item))">打开</button><button v-if="item.kind==='note'&&!item.removed" class="icon" :aria-label="'阅读与提问：'+item.title" @click="run(async()=>{await flush();emit('read',item.id)})"><BookOpen/></button><button class="icon" :aria-label="'资料信息：'+item.title" @click="run(()=>openItem(item,false))"><MoreHorizontal/></button></td></tr></tbody></table>
          <div v-if="!listing.total&&!loading" class="materials-empty"><Folder/><h2>{{query?'没有匹配的资料':removed?'还没有移除的资料':'这里还没有学习资料'}}</h2><p>{{query?'试试其他名称、分类或类型。':removed?'移除的笔记、文档和视频可在这里恢复。':'新建一份笔记，或导入已有的学习资料。'}}</p><button v-if="!removed&&!query" @click="resetForm('note')"><Plus/>新建笔记</button></div>
          <p v-if="loading" class="pad muted" role="status">正在读取目录…</p>
        </div>
        <footer class="materials-pager"><span>共 {{listing.total}} 项资料 · 每页 20 项</span><div><button :disabled="page<=1||busy" @click="run(async()=>{page--;await loadList()})"><ChevronLeft/>上一页</button><span>{{page}} / {{pageCount}}</span><button :disabled="page>=pageCount||busy" @click="run(async()=>{page++;await loadList()})">下一页<ChevronRight/></button></div></footer>
      </div>
    </div>
    <article v-else class="materials-detail" :class="{'materials-note-detail':selected.kind==='note'}">
      <header class="materials-detail-heading"><div><span class="eyebrow">{{labelKind(selected)}}{{selected.removed?' · 已移除':''}}</span><h2>{{selected.title}}</h2><p class="muted">{{selected.category_path.join(' / ')||'未分类'}}</p></div><div class="actions"><button v-if="inquiryReady&&!selected.removed" @click="capture()"><CircleHelp/>记问题</button><button v-if="inquiryReady&&!selected.removed" @click="capture('evidence')">补到已有问题</button><button v-if="inquiryReady&&!selected.removed&&selected.kind!=='bank'" @click="capture('note')">留给下次</button><button v-if="['document','note'].includes(selected.kind)&&!selected.removed" class="primary" :disabled="busy" @click="run(readSelected)"><BookOpen/>阅读与提问</button><button :disabled="busy" @click="editMetadata"><PenLine/>编辑{{selected.kind==='bank'?'题库':'资料'}}</button><button v-if="selected.kind!=='bank'&&!selected.removed&&selected.kind!=='video'" :disabled="busy" @click="resetForm('generate')">从资料生成题目</button><button v-if="selected.kind!=='bank'" :disabled="busy" @click="run(removeItem)"><RotateCcw v-if="selected.removed"/><Trash2 v-else/>{{selected.removed?'恢复资料':'移除资料'}}</button></div></header>
      <div v-if="selected.kind==='bank'" class="materials-bank-detail"><BookOpen/><h2>随时回到你的学习进度</h2><p>题库名称与分类统一管理，已有题目、作答和学习记录继续保留。</p><p class="muted">{{selected.count||0}} 道题目</p><div class="actions"><button class="primary" :disabled="busy" @click="run(()=>chooseBank('practice'))"><Play/>开始练习</button><button :disabled="busy" @click="run(()=>chooseBank('questions'))">管理题目</button></div></div>
      <template v-else-if="selected.kind==='note'">
        <div class="materials-note-toolbar"><span :class="{'materials-failed':note.status==='error'}" role="status">{{saveLabel(note.status)}} · 修订 {{note.revision}}</span><span class="muted" title="停止输入 1 秒后自动保存；Markdown 可在工具栏切换源码。">{{note.format==='markdown'?'Markdown 即时渲染':'纯文本'}} · 自动保存</span><button v-if="note.conflict" :disabled="busy" @click="run(reloadNote)">{{note.stale?'重新载入知习':'载入本机版本'}}</button><button v-else :disabled="busy||note.status==='saving'" @click="run(flush)">{{note.status==='error'?'重试保存':'保存'}} <small>Ctrl+S</small></button></div>
        <p v-if="note.error" class="materials-error" role="alert">{{note.error}} · 当前正文仍保留在编辑器中。{{note.conflict?'请先复制需要的内容，再载入本机记录。':'请重试保存，确认后再离开。'}}</p>
        <MarkdownEditor v-if="note.format==='markdown'" :key="note.id+note.generation" ref="noteEditor" :model-value="note.body" :disabled="busy" @update:model-value="saver.editNote" @save="run(flush)"/>
        <div v-else class="materials-note-workspace materials-text-note"><div class="materials-note-editor"><label for="material-note-body">纯文本正文</label><textarea id="material-note-body" :readonly="busy" :value="note.body" spellcheck="false" placeholder="从这里记录你的学习笔记…" @input="saver.editNote(($event.target as HTMLTextAreaElement).value)"/></div></div>
      </template>
      <template v-else-if="selected.kind==='video'"><div class="materials-video-toolbar"><span role="status">{{materialTime(video.position)}} / {{materialTime(video.duration)}} · {{saveLabel(video.status)}}</span><button :disabled="busy" @click="run(relink)"><Link/>重新定位</button></div><div class="materials-video-stage"><video ref="videoElement" :key="selected.id+selected.external_path" :src="`/api/materials/${idPath(selected.id)}/media`" controls preload="metadata" @loadedmetadata="loadedMedia" @timeupdate="saver.tickVideo(videoElement)" @pause="saveMedia" @seeked="saveMedia" @ended="saveMedia" @error="mediaFailed"/></div><p v-if="mediaError" class="materials-error" role="alert">{{mediaError}}</p><p v-if="video.error" class="materials-error" role="alert">播放进度保存失败：{{video.error}}<button @click="run(flush)">重试保存</button></p><div class="materials-video-help"><p v-if="temporaryVideo">临时查阅，不改变原来的播放进度。<button @click="temporaryVideo=false;video.ready=true;saveMedia()">从这里继续观看</button></p><p v-else>视频位置会自动恢复，请点击播放器开始观看。</p><p class="muted break">本机文件：{{selected.external_path}}</p><p class="muted">视频保留本机原文件引用；学习备份保存引用和进度，不包含视频文件。</p></div></template>
      <DocumentPreview v-else-if="selected.document_id" :source="{document_id:selected.document_id,kind:'pdf',page_start:1}"/>
      <InquiryReminder v-if="inquiryReady&&!selected.removed&&selected.kind!=='bank'" :source="{kind:selected.kind==='note'?'note':'material',materialId:selected.id,title:selected.title}"/>
      <ReadingLinks v-if="inquiryReady&&selected.kind!=='bank'" :material-id="selected.id"/>
    </article>
    <Teleport to="body">
      <div v-if="form.mode" class="modal-backdrop materials-modal-backdrop" @keydown="modalKey">
        <section ref="modal" class="modal materials-modal" :class="{'materials-note-create':form.mode==='note'}" role="dialog" aria-modal="true" :aria-label="formTitle" :aria-describedby="formDescription?'materials-form-description':undefined">
          <header><div><h2>{{formTitle}}</h2><p v-if="formDescription" id="materials-form-description">{{formDescription}}</p></div><button class="icon" :disabled="busy" aria-label="关闭对话框" @click="closeForm"><X/></button></header>
          <form class="materials-form" @submit.prevent="run(submitForm)">
            <div class="materials-form-body">
              <p v-if="error" class="materials-failed" role="alert">{{error}}</p>
              <template v-if="form.mode==='category'">
                <label>分类名称 <small>同一上级下不可重名</small><input v-model="form.title" aria-label="分类名称" required maxlength="200" autofocus placeholder="例如：高等数学、雅思阅读、数据结构"/></label>
                <div class="materials-field"><span>上级分类</span><CategoryPicker v-model="form.parent_id" :options="parentOptions" label="上级分类" :disabled="busy" :roots="[{id:'',name:'根目录',description:'作为一级分类'}]"/></div>
                <label v-if="form.id">同级排序位置<input v-model.number="form.position" type="number" min="0" step="1"/></label>
                <p class="materials-form-hint">分类可同时包含子分类和资料。改名或移动分类后，原文件位置与学习记录保持不变。</p>
              </template>
              <template v-else-if="form.mode==='generate'">
                <label>目标题库<AppSelect v-model="form.targetBank" label="目标题库" searchable required :options="d.banks.map((bank:any)=>({value:bank.id,label:bank.title}))"/></label>
                <div v-if="selected?.kind==='document'" class="field-row"><label>起始页<input v-model.number="form.pageStart" type="number" min="1" required/></label><label>结束页（留空为末页）<input v-model.number="form.pageEnd" type="number" min="1"/></label></div>
                <label v-if="selected?.kind==='document'">版式<AppSelect v-model="form.layout" label="版式" :options="[{'value':'auto','label':'自动识别'},{'value':'single','label':'单栏'},{'value':'double','label':'双栏'}] as const" /></label><label v-if="selected?.kind==='document'" class="inline"><input v-model="form.ocr" type="checkbox"/>使用 OCR</label>
                <p class="materials-form-hint">{{selected?.kind==='note'?'先保存当前笔记，再固定这一修订的来源。后续编辑不改变旧题和旧候选的原文。':'创建后进入导入中心继续解析、校对、预检和入库。'}}</p>
              </template>
              <template v-else>
                <div v-if="form.mode==='move'" class="materials-move-summary" aria-label="所选资料"><div v-for="item in checkedItems" :key="item.kind+item.id"><component :is="iconFor(item)"/><strong>{{item.title}}</strong><span>{{labelKind(item)}}</span></div></div>
                <label v-if="form.mode==='sources'">已有来源<AppSelect v-model="form.sourceId" label="已有来源" searchable required :options="[{value:'',label:'请选择来源文档'},...sources.map(source=>({value:source.id,label:source.name,description:source.kind==='pdf'?'PDF':'文本'}))]"/></label>
                <label v-if="form.mode!=='move'">名称<input v-model="form.title" :required="form.mode!=='sources'" maxlength="200" :placeholder="form.mode==='sources'?'留空沿用来源名称':''" autofocus/></label>
                <div class="materials-field"><span>{{form.mode==='move'?'目标分类':'主分类'}}</span><CategoryPicker v-model="form.category_id" :options="options" :label="form.mode==='move'?'目标分类':'主分类'" :disabled="busy"/><p class="materials-destination-path">{{destinationPath}}</p></div>
                <template v-if="form.mode==='note'"><label>编辑格式<AppSelect :model-value="form.format" @update:model-value="changeNoteFormat" label="编辑格式" :disabled="busy" :options="[{'value':'markdown','label':'Markdown 即时渲染'},{'value':'text','label':'纯文本'}] as const" /></label><div v-if="form.format==='markdown'" class="materials-field"><span>初始正文</span><MarkdownEditor ref="newNoteEditor" v-model="form.body" compact :disabled="busy" label="新笔记初始正文" @save="run(submitForm)"/></div><label v-else>初始正文<textarea v-model="form.body" rows="5" placeholder="可以留空，创建后继续编辑。"/></label></template>
                <p v-if="form.mode==='move'" class="materials-form-hint">移动分类不会移动原文件或改变学习记录。</p><p v-if="form.mode==='sources'&&!sources.length" class="materials-form-hint">当前没有可登记的 PDF 或文本来源。</p>
              </template>
            </div>
            <div v-if="formDiscard" class="materials-form-hint" role="alert"><p>新笔记尚未保存。继续编辑会保留当前内容。</p><button type="button" @click="formDiscard=false">继续编辑</button><button type="button" @click="form.mode=''">放弃新笔记</button></div>
            <footer><button v-if="form.mode==='category'&&form.id" type="button" class="danger" :disabled="busy" @click="run(deleteCategory)"><Trash2/>删除分类</button><span class="spacer"/><button type="button" :disabled="busy" @click="closeForm">取消</button><button type="submit" class="primary" :disabled="busy">{{busy?'处理中…':form.mode==='generate'?'创建导入任务':form.mode==='move'?'移动到此分类':form.mode==='category'?'保存分类':'保存'}}</button></footer>
          </form>
        </section>
      </div>
    </Teleport>
    <MaterialArchive ref="archive" :categories="categories" :generation="d.generation" :default-category="currentCategory()||''" @changed="refreshArchive" @browse="id=>run(()=>browseArchive(id))"/>
  </section>
</template>
<style scoped>
.materials-page{--library-paper:var(--paper,var(--ui-control));gap:12px}
.materials-page :is(.materials-list-panel,.materials-directory){border:0;background:none;backdrop-filter:none;box-shadow:none}
.materials-page .materials-layout{grid-template-columns:clamp(165px,16vw,228px) minmax(0,1fr);gap:clamp(15px,2.6vw,34px)}
.materials-page .materials-list-title,.materials-page .materials-toolbar,.materials-page .materials-pager{padding-inline:0}
.materials-page .materials-list-title{padding-top:5px;gap:8px}
.materials-page .materials-list-title-copy{display:flex;align-items:center;gap:10px}
.materials-page .materials-list-title-copy h1{font-size:calc(16px * var(--font-scale));line-height:1.65;margin:0}
.materials-page .materials-list-title-copy h1 small{display:inline-block;font-weight:400;font-size:12px;color:var(--ui-muted);margin-left:9px}
.materials-page .materials-list-title .materials-history,.materials-table .materials-open-link{background:none;border:0;color:var(--ui-accent);font-size:13px;white-space:nowrap;padding:4px 6px;min-height:30px}
.materials-page .materials-list-title .materials-history{font-size:12px;color:var(--ui-muted)}
.materials-page .materials-list-title .materials-history:hover,.materials-table .materials-open-link:hover{text-decoration:underline;color:var(--ui-accent)}
.materials-page .materials-row-title>span:last-child{font-size:calc(14px * var(--font-scale));line-height:1.6}
.materials-page .materials-row-title small{margin-top:1px;font-size:calc(12px * var(--font-scale))}
.materials-page .materials-table .materials-row-icon[data-kind=video]{color:var(--copper)}
@container(max-width:730px){.materials-open-link{display:none}}
.materials-page .materials-source-tabs{padding:0 0 12px;border-bottom:1px solid var(--ui-line)}
.materials-page .materials-view{display:flex;align-items:center;gap:2px}
.materials-view button[aria-pressed=true]{background:var(--chosen);color:var(--ui-accent)}
.materials-page .materials-row-icon{border-radius:5px;background:var(--ui-surface);color:var(--ui-accent)}
.materials-page .materials-row-icon[data-kind=note]{color:var(--copper,var(--ui-accent))}
.materials-page .materials-row-icon[data-kind=bank]{color:var(--pine,var(--ui-accent))}
.materials-page:not([data-layout=grid]) .materials-table{background:var(--library-paper);border:1px solid var(--ui-line);border-radius:7px;overflow:clip}
.materials-page[data-layout=list] .materials-table td{padding-block:13px}
.materials-page[data-layout=compact] .materials-table td{padding-block:3px}
.materials-page[data-layout=compact] .materials-row-title small{display:none}
.materials-page[data-layout=grid] .materials-table{display:block;min-width:0}
.materials-page[data-layout=grid] .materials-table thead{display:none}
.materials-page[data-layout=grid] .materials-table tbody{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(210px,100%),1fr));gap:14px}
.materials-page[data-layout=grid] .materials-table tr{display:grid;position:relative;grid-template-columns:1fr auto;align-items:center;border:1px solid var(--ui-line);border-radius:7px;background:var(--library-paper);padding:14px;min-width:0}
.materials-page[data-layout=grid] .materials-table td{display:flex;min-width:0;width:auto;max-width:100%;border:none;padding:4px 0}
.materials-page[data-layout=grid] .materials-table td:first-child{position:absolute;top:7px;left:10px;z-index:1}
.materials-page[data-layout=grid] .materials-table td:nth-child(2){grid-column:1/-1;min-width:0}
.materials-page[data-layout=grid] .materials-row-title{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;font-weight:600}
.materials-page[data-layout=grid] .materials-row-icon{display:grid;place-items:center;width:100%;height:108px;overflow:hidden}
.materials-page[data-layout=grid] .materials-row-icon svg{width:38px;height:38px;stroke-width:1.4}
.materials-page[data-layout=grid] video{width:100%;height:108px;object-fit:cover;pointer-events:none}
.materials-page[data-layout=grid] .materials-category-cell{overflow:hidden;text-overflow:ellipsis;max-width:8em}
.materials-page .directory-toggle{display:none}
@media(max-width:960px){
  .materials-page .directory-toggle{display:inline-flex;align-items:center;gap:6px;color:var(--ui-accent)}
  .materials-page .materials-directory-heading>strong{display:none}
  .materials-page .materials-list-title-copy{flex-wrap:wrap}
  .materials-page .materials-source-tabs{gap:4px;padding-bottom:5px}
  .materials-page .materials-source-tabs>span{display:none}
  .materials-page .materials-layout{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr);flex:1;min-height:0}
  .materials-page .materials-directory:not(.opened){display:none}
  .materials-page .materials-directory.opened{max-height:none}
  .materials-directory.opened+.materials-list-panel{display:none}
  .materials-page .materials-list-panel{min-height:0}
  .materials-page .materials-table-scroll{max-height:none}
  .materials-page .materials-tree-scroll{min-height:0}
  .materials-page .materials-list-title{padding-block:3px 8px}
  .materials-page .materials-toolbar{padding-block:4px 10px}
  .materials-page .materials-pager{padding-block:9px}
}
</style>
