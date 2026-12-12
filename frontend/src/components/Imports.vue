<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch,type UnwrapNestedRefs} from 'vue'
import {FileInput,FileText,Plus,Pause,Play,Search,ChevronLeft,ChevronRight,Check,X,Trash2,Folder,PanelLeftClose,PanelLeftOpen,Info} from 'lucide-vue-next'
import {api,native,ApiError} from '../api'
import type {Desk} from '../desk'
import {blankQuestion,copy,date,sourceLabel,type Question,type Source} from '../types'
import {importDrafts,candidateStatus,importFileStatus,mergeSelectionIssue,appendImportPaths,importPathInfo,type ImportBatch,type ImportFile,type CandidateSummary,type CandidateDetail,type CandidatePage,type Preflight,type SheetMapping,type MappingPreview} from '../imports'
import {categoryOptions,type Category} from '../material_types'
import {renderMaterialMarkdown} from '../materials'
import QuestionEditor from './QuestionEditor.vue'
import DocumentPreview from './DocumentPreview.vue'
import CategoryPicker from './CategoryPicker.vue'
const props=defineProps<{d:UnwrapNestedRefs<Desk>;initialBatchId?:string;initialDraftId?:string}>(),d=props.d
const emit=defineEmits<{archive:[];'open-source':[id:string,kind:'book'|'material',page:number|null,offset:number|null]}>()
const batches=ref<ImportBatch[]>([]),batchId=ref(''),fileId=ref(''),fileSearch=ref(''),fileState=ref('all')
const files=ref<string[]>([]),target=ref(d.bankId),start=ref(1),end=ref<number|null>(null),ocr=ref(false),layout=ref('auto')
const creationUncertain=ref(false)
const fileRows=computed(()=>files.value.map(importPathInfo)),pdfCount=computed(()=>fileRows.value.filter(file=>file.suffix==='pdf').length)
const unsupported=computed(()=>fileRows.value.filter(file=>!file.supported))
const createIssue=computed(()=>creationUncertain.value?'创建结果未确认，请先查看历史批次，避免重复导入。':unsupported.value.length?'请先移出 '+unsupported.value.length+' 份不支持的文件':!d.banks.some(bank=>bank.id===target.value)?'请选择目标题库':pdfCount.value&&(!Number.isInteger(start.value)||start.value<1||end.value!==null&&end.value!==0&&(!Number.isInteger(end.value)||end.value<start.value))?'请填写有效的 PDF 页码范围':'')
const categories=ref<Category[]>([]),targetCategory=ref('all')
const categoryRows=computed(()=>categoryOptions(categories.value))
const categoryById=computed(()=>new Map(categoryRows.value.map(row=>[row.id,row])))
const targetBanks=computed(()=>d.banks.filter(bank=>targetCategory.value==='all'||(targetCategory.value==='unclassified'?!bank.category_id:bank.category_id===targetCategory.value||categoryById.value.get(bank.category_id||'')?.ancestors.includes(targetCategory.value))))
const outsideTarget=computed(()=>d.banks.find(bank=>bank.id===target.value&&!targetBanks.value.some(row=>row.id===bank.id)))
const batchTitle=(value:ImportBatch)=>value.current_bank_title||value.bank_title
const originalBatchTitle=(value:ImportBatch)=>value.current_bank_title&&value.current_bank_title!==value.bank_title?'导入时名称：'+value.bank_title:''
const targetPath=computed(()=>categoryById.value.get(d.banks.find(bank=>bank.id===target.value)?.category_id||'')?.path||'未分类')
const batchPath=computed(()=>categoryById.value.get(d.banks.find(bank=>bank.id===batch.value?.bank_id)?.category_id||'')?.path||'未分类')
const query=ref(''),state=ref('all'),page=ref(1),result=ref<CandidatePage>({items:[],total:0,page:1,page_size:100})
const selections=ref<Record<string,string[]>>({}),editing=ref<CandidateDetail|null>(null),editor=ref<InstanceType<typeof QuestionEditor>>()
const candidateCache=ref<Record<string,CandidateSummary>>({})
type QuizContext={source_id:string;source_kind:'book'|'material';source_page:number|null;source_offset:number|null;source_available:boolean;outline:{id:string;text:string;created_at:string}|null}
const quizContext=ref<QuizContext|null>(null),quizDetails=ref<Record<string,CandidateDetail>>({}),quizDetailsError=ref('')
function candidateAnswer(item:CandidateDetail){const q=item.question;if(q.reference?.trim())return q.reference;return q.correct?.map(value=>{const option=q.options?.find(row=>row.id===value);return option?option.id+' · '+option.text:value}).join('、')||'尚未填写参考答案，请打开校对。'}
const preflight=ref<Preflight|null>(null),requestId=ref(''),preflightIds=ref<string[]>([]),busy=ref(false),error=ref(''),mobilePane=ref('candidates')
const sourceViewer=ref<InstanceType<typeof DocumentPreview>>()
const workspace=ref<HTMLElement|null>(null),workspaceWidth=ref(window.innerWidth),fontFactor=ref(1),manualFilesCollapsed=ref<boolean|null>(null)
const filesCollapsed=computed(()=>manualFilesCollapsed.value??workspaceWidth.value<1380*fontFactor.value)
const filesWidth=computed(()=>Math.min(320,Math.max(250,280*fontFactor.value)))
const singlePane=computed(()=>workspaceWidth.value-(filesCollapsed.value?56:filesWidth.value)-12<820*fontFactor.value)
const preflightDialog=ref<HTMLDialogElement|null>(null)
let workspaceObserver:ResizeObserver|undefined,fontObserver:MutationObserver|undefined
let editingBaseline=''
let pendingFilter=false
const mapping=ref<MappingPreview|null>(null),maps=ref<SheetMapping[]>([]),mappedSheets=ref<string[]>([])
const mappingIssue=computed(()=>{if(!mappedSheets.value.length)return '请至少选择一张工作表';for(const map of maps.value.filter(row=>mappedSheets.value.includes(row.sheet))){const sheet=mapping.value?.sheets.find(row=>row.name===map.sheet);if(!sheet||!Number.isInteger(map.header_row)||map.header_row<1||map.header_row>=sheet.total_rows)return map.sheet+'：表头后至少需要一行数据';if(map.options.length>8)return map.sheet+'：选项列最多 8 列'}return ''})
const batch=computed(()=>batches.value.find(b=>b.id===batchId.value)),file=computed(()=>batch.value?.files.find(f=>f.id===fileId.value))
const selected=computed({get:()=>selections.value[batchId.value]||[],set:value=>{selections.value[batchId.value]=value}})
const mergeFileId=computed(()=>fileId.value||candidateCache.value[selected.value[0]]?.job_id||'')
const mergeIssue=computed(()=>{const rows=selected.value.map(id=>candidateCache.value[id]);return rows.some(row=>!row)?'请刷新候选后重新选择':mergeSelectionIssue(rows,mergeFileId.value)})
const visibleFiles=computed(()=>batch.value?.files.filter(f=>(!fileSearch.value||f.name.toLowerCase().includes(fileSearch.value.toLowerCase()))&&(fileState.value==='all'||(fileState.value==='failed'?f.status==='failed':f.stage===fileState.value)))||[])
const count=computed(()=>batch.value?.files.reduce((sum,f)=>sum+f.count,0)||0)
const uncommitted=computed(()=>batch.value?.files.reduce((sum,f)=>sum+f.reviewed_pending,0)||0)
const candidateCounts=computed(()=>{const rows=file.value?[file.value]:batch.value?.files||[];return rows.reduce((value,row)=>({all:value.all+row.count,pending:value.pending+row.count-row.committed-row.reviewed_pending,reviewed:value.reviewed+row.reviewed_pending,merged:value.merged+row.merged,committed:value.committed+row.committed-row.merged}),{all:0,pending:0,reviewed:0,merged:0,committed:0})})
const candidateFilters=[{id:'all',label:'全部'},{id:'pending',label:'待校对'},{id:'reviewed',label:'已校对待入库'},{id:'merged',label:'已合并'},{id:'committed',label:'已入库'}] as const
const chosenSource=computed<Source|null>(()=>editing.value?.question.source||result.value.items.find(c=>c.job_id===fileId.value&&c.source)?.source||defaultSource(file.value))
const mappingFields=[{key:'title',label:'题干'},{key:'reference',label:'答案 / 参考答案'},{key:'explanation',label:'解析'},{key:'chapter',label:'章节'},{key:'number',label:'题号'},{key:'question_type',label:'题型'}] as const
let listSequence=0,detailSequence=0,batchLoadSequence=0,timer:ReturnType<typeof setInterval>,debounce:ReturnType<typeof setTimeout>,polling=false,disposed=false,pendingBatchId=props.initialBatchId||'',attemptedBatchId=''
function defaultSource(f?:ImportFile):Source|null{if(!f?.document_id)return null;const suffix=f.name.split('.').pop()?.toLowerCase();return {document_id:f.document_id,kind:suffix==='docx'?'docx':['xlsx','csv'].includes(suffix||'')?'sheet':['txt','md','markdown'].includes(suffix||'')?'text':'pdf',...(suffix==='csv'?{sheet:'CSV'}:{})}}
function status(f:ImportFile){return importFileStatus(f,batch.value?.status)}
function remember(){if(!editing.value||!editor.value)return;const key=d.generation+':'+editing.value.id,value=editor.value.snapshot();if(JSON.stringify(value)!==editingBaseline)importDrafts.set(key,value);else importDrafts.delete(key)}
async function run(action:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';try{await action()}catch(e){error.value=e instanceof Error?e.message:String(e)}finally{busy.value=false}}
async function loadBatches(){if(pendingBatchId)attemptedBatchId=pendingBatchId;const sequence=++batchLoadSequence,rows=await api<ImportBatch[]>('/import-batches');if(disposed||sequence!==batchLoadSequence)return;batches.value=rows;const requested=pendingBatchId;if(requested){pendingBatchId='';if(rows.some(row=>row.id===requested)){if(batchId.value!==requested)await chooseBatch(requested)}else{error.value='指定的导入批次暂未找到，请从历史导入批次选择。';if(!batchId.value&&rows.length)await chooseBatch(rows[0].id)}}else if(!batchId.value&&rows.length)await chooseBatch(rows[0].id)}
function flushRequestedBatch(){if(pendingBatchId&&pendingBatchId!==attemptedBatchId&&!busy.value&&!disposed)void run(loadBatches)}
watch(()=>props.initialBatchId,id=>{if(!id||id===batchId.value)return;pendingBatchId=id;attemptedBatchId='';flushRequestedBatch()})
async function refreshCandidates(){const seq=++listSequence,id=batchId.value;if(!id)return;const params=new URLSearchParams({file_id:fileId.value,search:query.value,state:state.value,page:String(page.value),page_size:'100'});const rows=await api<CandidatePage>('/import-batches/'+id+'/candidates?'+params);if(seq!==listSequence||disposed)return;result.value=rows;for(const row of rows.items)candidateCache.value[row.id]=row;if(page.value>1&&(page.value-1)*100>=rows.total){page.value=1;await refreshCandidates();return}if(quizContext.value){quizDetails.value={};quizDetailsError.value='';const drafts=rows.items.filter(row=>row.warning.includes('由学习助手生成'));try{const details=await Promise.all(drafts.map(row=>api<CandidateDetail>('/candidates/'+encodeURIComponent(row.id))));if(seq===listSequence&&!disposed)quizDetails.value=Object.fromEntries(details.map(detail=>[detail.id,detail]))}catch{if(seq===listSequence&&!disposed)quizDetailsError.value='参考答案暂时无法加载，仍可打开候选进行校对。'}}}
async function chooseBatch(id:string){remember();++detailSequence;++listSequence;batchId.value=id;selected.value=selections.value[id]||[];preflight.value=null;quizContext.value=null;quizDetails.value={};quizDetailsError.value='';try{const context=await api<QuizContext>('/workbench/quiz-batches/'+encodeURIComponent(id)+'/context');if(batchId.value===id)quizContext.value=context}catch(e){if(!(e instanceof ApiError&&e.status===404))throw e}if(batchId.value===id)await chooseFile(batches.value.find(b=>b.id===id)?.files[0]?.id||'')}
async function chooseFile(id:string){remember();const seq=++detailSequence;fileId.value=id;editing.value=null;mapping.value=null;page.value=1;preflight.value=null;await refreshCandidates();if(seq!==detailSequence)return;if(file.value?.stage==='mapping'){const preview=await api<MappingPreview>('/import-files/'+id+'/mapping');if(seq!==detailSequence)return;mapping.value=preview;maps.value=preview.sheets.map(s=>preview.mapping.find(m=>m.sheet===s.name)||{sheet:s.name,header_row:1,title:0,reference:null,explanation:null,chapter:null,number:null,question_type:null,options:[]});mappedSheets.value=preview.sheets.map(s=>s.name)}}
async function chooseCandidate(id:string){remember();const seq=++detailSequence;const value=await api<CandidateDetail>('/candidates/'+id);if(seq!==detailSequence)return;if(value.committed_id){error.value=value.committed_id.startsWith('merged:')?'这道候选已合并，请校对合并后生成的新候选':'这道候选已入库，请在题库管理中编辑';return}editingBaseline=JSON.stringify({question:value.question,reviewed:value.reviewed,allow_conflict:value.allow_conflict});const draft=importDrafts.get(d.generation+':'+id);if(draft)Object.assign(value,copy(draft));editing.value=value;mobilePane.value='candidates'}
async function addFiles(){const paths=await native<string[]>('pick_import_files');if(!paths.length)return;remember();if(editing.value){const draft=importDrafts.get(d.generation+':'+editing.value.id);if(draft)Object.assign(editing.value,copy(draft))}const initial=!files.value.length,added=appendImportPaths(files.value,paths);files.value=added.paths;if(initial){target.value=d.bankId;targetCategory.value='all'}if(added.duplicates||added.overflow)d.notify([added.duplicates?'已跳过 '+added.duplicates+' 份重复文件':'',added.overflow?'本批最多 50 份，超出的 '+added.overflow+' 份未加入':''].filter(Boolean).join('；'));categories.value=await api<Category[]>('/categories')}
async function create(){
  if(!files.value.length||files.value.length>50)throw new Error('每批请选择 1 至 50 份资料')
  if(createIssue.value)throw new Error(createIssue.value)
  let response:{id:string}
  try{response=await api<{id:string}>('/import-batches',{generation:d.generation,bank_id:target.value,paths:files.value,page_start:pdfCount.value?start.value:1,page_end:pdfCount.value?end.value||null:null,ocr:!!pdfCount.value&&ocr.value,layout:pdfCount.value?layout.value:'auto'})}
  catch(error){if(error instanceof ApiError&&(!error.responseComplete||error.status===null||error.status>=500))creationUncertain.value=true;throw error}
  files.value=[];await loadBatches();await chooseBatch(response.id)
}
function cancelFiles(){if(creationUncertain.value)manualFilesCollapsed.value=false;files.value=[];creationUncertain.value=false}
function updateWorkspaceSize(){workspaceWidth.value=workspace.value?.getBoundingClientRect().width||window.innerWidth;fontFactor.value=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale'))||1}
async function control(resume:boolean,id?:string){await api('/import-batches/'+batchId.value+'/'+(resume?'resume':'pause'),{generation:d.generation,file_id:id||null});await loadBatches()}
async function save(question:Question,reviewed:boolean,allow_conflict:boolean){
  if(!editing.value)return
  const id=editing.value.id,generation=d.generation,key=generation+':'+id,value=editor.value?.snapshot()||{question,reviewed,allow_conflict},snapshot=JSON.stringify(value)
  importDrafts.set(key,copy(value))
  await api('/candidates/'+id,{generation,question,reviewed,allow_conflict})
  if(JSON.stringify(importDrafts.get(key))===snapshot)importDrafts.delete(key)
  if(disposed||generation!==d.generation)return
  editing.value=null;preflight.value=null;await Promise.all([refreshCandidates(),loadBatches()])
}
function cancelEdit(){remember();editing.value=null}
async function add(){if(!file.value)return;const question=blankQuestion(batch.value!.bank_id);question.title='待校对题干';question.source=chosenSource.value;const response=await api<{id:string}>('/imports/'+file.value.id+'/candidates',{generation:d.generation,question});await refreshCandidates();await chooseCandidate(response.id)}
async function split(){if(!editing.value)return;const question=editor.value?.current()||copy(editing.value.question);remember();const title=await d.ask('拆分候选','请输入第二道题的题干。原候选的编辑内容会保留，第二道题需要单独核对答案。','创建第二道题',false,true);if(typeof title!=='string'||!title.trim())return;question.title=title;question.reference='';question.correct=[];question.source_id='';const response=await api<{id:string}>('/imports/'+editing.value.job_id+'/candidates',{generation:d.generation,question});await refreshCandidates();await chooseCandidate(response.id)}
async function combine(){if(mergeIssue.value)throw new Error(mergeIssue.value);const ids=[...selected.value],file=mergeFileId.value,generation=d.generation;const latest=await Promise.all(ids.map(id=>api<CandidateDetail>('/candidates/'+id)));const issue=mergeSelectionIssue(latest.map(row=>({id:row.id,job_id:row.job_id,title:row.question.title,chapter:row.question.chapter,reviewed:row.reviewed,committed_id:row.committed_id,warning:row.warning,source:row.question.source})),file);if(issue)throw new Error(issue);if(ids.some(id=>importDrafts.has(generation+':'+id)))throw new Error('所选候选含未保存的校对内容，请先保存再合并。');if(!await d.ask('合并所选候选','将合并题干和参考答案，原候选保留合并标记。合并后需重新校对。','合并'))return;await api('/imports/'+file+'/combine',{generation,ids});selected.value=selected.value.filter(id=>!ids.includes(id));await Promise.all([refreshCandidates(),loadBatches()])}
function mappingColumns(index:number){const sheet=mapping.value?.sheets[index];if(!sheet)return [];const header=sheet.rows[maps.value[index].header_row-1]||[];return Array.from({length:Math.max(0,...sheet.rows.map(row=>row.length))},(_,column)=>({column,label:header[column]||'无表头'}))}
function mappingRows(index:number){const sheet=mapping.value?.sheets[index];return sheet?sheet.rows.slice(maps.value[index].header_row,maps.value[index].header_row+2):[]}
async function saveMapping(){if(mappingIssue.value)throw new Error(mappingIssue.value);await api('/import-files/'+fileId.value+'/mapping',{generation:d.generation,sheets:maps.value.filter(m=>mappedSheets.value.includes(m.sheet))});mapping.value=null;await loadBatches()}
async function attach(){if(!editing.value||!chosenSource.value)return;const response=await api(`/documents/${chosenSource.value.document_id}/pages/${sourceViewer.value?.page()||1}/attach`,{});editor.value?.attach(response.path)}
async function structure(){await api(`/imports/${fileId.value}/pages/${sourceViewer.value?.page()||1}/structure`,{});d.notify('已开始整理本页，结果仍需人工校对。')}
async function ocrPage(){const response=await api<{id:string}>(`/import-files/${fileId.value}/ocr-page`,{generation:d.generation,page:sourceViewer.value?.page()||1});await loadBatches();await chooseBatch(response.id)}
async function inspect(){remember();if(selected.value.some(id=>importDrafts.has(d.generation+':'+id)))throw new Error('所选候选含未保存的校对内容，请先保存校对，再进行预检。');preflightIds.value=[...selected.value];const checked=await api<Preflight>('/import-batches/'+batchId.value+'/preflight',{generation:d.generation,ids:preflightIds.value});preflight.value=checked;requestId.value=crypto.randomUUID()}
async function commit(){
  const checked=preflight.value,id=batchId.value,ids=[...preflightIds.value],rid=requestId.value,targetBank=batch.value?.bank_id
  if(!checked||checked.issues.length)return
  const response=await api<{imported:number;duplicates:number}>('/import-batches/'+id+'/commit',{generation:d.generation,ids,digest:checked.digest,request_id:rid})
  selected.value=selected.value.filter(candidate=>!ids.includes(candidate));preflight.value=null
  await Promise.all([refreshCandidates(),loadBatches()]);if(targetBank===d.bankId)await d.loadBank(true)
  d.notify('已入库 '+response.imported+' 题，跳过完全重复 '+response.duplicates+' 题。')
}

function pageSelect(){const ids=result.value.items.filter(c=>!c.committed_id).map(c=>c.id);selected.value=ids.every(id=>selected.value.includes(id))?selected.value.filter(id=>!ids.includes(id)):[...new Set([...selected.value,...ids])]}
function flushFilter(){if(!pendingFilter||busy.value)return;pendingFilter=false;void run(refreshCandidates)}
function filterChanged(){page.value=1;++listSequence;pendingFilter=true;clearTimeout(debounce);debounce=setTimeout(flushFilter,250)}
watch(busy,value=>{if(!value){if(pendingBatchId&&pendingBatchId!==attemptedBatchId)flushRequestedBatch();else flushFilter()}})
watch([query,state],filterChanged)
watch(workspace,element=>{workspaceObserver?.disconnect();if(element){workspaceObserver=new ResizeObserver(updateWorkspaceSize);workspaceObserver.observe(element);updateWorkspaceSize()}})
watch(preflight,async value=>{await nextTick();if(value&&!preflightDialog.value?.open)preflightDialog.value?.showModal();else if(!value&&preflightDialog.value?.open)preflightDialog.value.close()})
onMounted(()=>{fontObserver=new MutationObserver(updateWorkspaceSize);fontObserver.observe(document.documentElement,{attributes:true,attributeFilter:['style']});updateWorkspaceSize()})
onMounted(()=>{void run(async()=>{await Promise.all([loadBatches(),api<Category[]>('/categories').then(rows=>{categories.value=rows})]);if(props.initialDraftId)await reopenDraft(props.initialDraftId)});timer=setInterval(async()=>{if(polling||busy.value||document.hidden)return;const hasActive=batches.value.some(b=>['running','queued'].includes(b.status)||b.files.some(f=>['snapshot','waiting','parsing','running','queued'].includes(f.stage)));if(!hasActive)return;polling=true;try{const previous=batch.value?.files.map(f=>[f.count,f.reviewed,f.committed,f.merged,f.stage].join(':')).join('|');await loadBatches();if(previous!==batch.value?.files.map(f=>[f.count,f.reviewed,f.committed,f.merged,f.stage].join(':')).join('|')){await refreshCandidates();if(file.value?.stage==='mapping'&&!mapping.value&&!editing.value)await chooseFile(fileId.value)}}catch(e){error.value=e instanceof Error?e.message:String(e)}finally{polling=false}},2500)})
async function reopenDraft(id:string){
  if(editing.value?.id===id&&editor.value){mobilePane.value='candidates';return}
  const item=await api<CandidateDetail>('/candidates/'+encodeURIComponent(id))
  const owner=batches.value.find(batch=>batch.files.some(file=>file.id===item.job_id))
  if(!owner)throw new Error('原校对批次已不可用，请核对历史导入批次。')
  if(batchId.value!==owner.id)await chooseBatch(owner.id)
  if(fileId.value!==item.job_id)await chooseFile(item.job_id)
  await chooseCandidate(id)
}
function prepareExit(){
  if(busy.value)throw new Error('正在处理导入任务，请稍后再退出。')
  remember()
}
defineExpose({prepareExit,reopenDraft})
onBeforeUnmount(()=>{remember();disposed=true;++listSequence;++detailSequence;clearInterval(timer);clearTimeout(debounce);workspaceObserver?.disconnect();fontObserver?.disconnect();preflightDialog.value?.close()})
</script>

<template>
<section class="imports-page batch-page" :class="{'ai-draft-view':quizContext}" :aria-busy="busy">
  <header class="batch-toolbar">
    <div><h1>{{files.length?'确认本批文件':'导入中心'}}</h1><p>保存原件，完成校对和预检后再入库。</p></div>
    <div class="batch-summary" v-if="batch&&!files.length"><strong>{{batchTitle(batch)}}</strong><small>{{batchPath}}</small><small v-if="originalBatchTitle(batch)">{{originalBatchTitle(batch)}}</small><small>{{batch.files.length}} 份资料 · {{count}} 道候选 · {{uncommitted}} 道已校对待入库</small></div>
    <div class="actions"><template v-if="!files.length"><button :disabled="busy" @click="run(addFiles)"><Plus/>导入题目</button><button v-if="batch" :disabled="busy" @click="run(()=>control(batch!.status!=='running'))"><Pause v-if="batch.status==='running'"/><Play v-else/>{{batch.status==='running'?'暂停本批':'继续未完成项'}}</button></template><button :disabled="busy" @click="emit('archive')"><Folder/>保存到学习资料</button></div>
  </header>
  <p v-if="error" class="import-error" role="alert">{{error}}<button class="icon" aria-label="关闭导入提示" @click="error=''"><X/></button></p>
  <form v-if="files.length" class="batch-create" @submit.prevent="run(create)">
    <div class="batch-create-content">
      <section class="import-queue import-panel" aria-label="本批文件清单">
        <div class="panel-heading"><strong>已添加 {{files.length}} / 50 份</strong><button type="button" :disabled="busy||creationUncertain" @click="run(addFiles)"><Plus/>继续添加</button></div>
        <div class="import-queue-scroll"><table><thead><tr><th>文件</th><th>状态</th><th class="import-queue-action">操作</th></tr></thead><tbody>
          <tr v-for="item in fileRows" :key="item.path" :class="{'is-unsupported':!item.supported}"><td><div class="import-queue-name"><span class="import-format">{{item.suffix.toUpperCase()||'文件'}}</span><strong>{{item.name}}</strong></div><small>{{item.path}}</small></td><td><span class="import-file-state">{{creationUncertain?'结果未确认':item.issue||'等待开始'}}</span></td><td><button type="button" class="icon" :aria-label="'移出 '+item.name" :title="'移出 '+item.name" :disabled="busy||creationUncertain" @click="files=files.filter(path=>path!==item.path)"><Trash2/></button></td></tr>
        </tbody></table></div>
        <p class="import-queue-note"><Info/>{{unsupported.length?'有 '+unsupported.length+' 份格式不支持，请先移出清单。':'支持 PDF、DOCX、XLSX、CSV、TXT、Markdown，以及 LearnDesk 标准题库 JSON / ZIP。'}}</p>
      </section>
      <aside class="import-target-panel import-panel">
        <div class="import-target-heading"><h2>本批目标题库</h2><p>本批所有文件进入同一个题库。</p></div>
        <label class="import-field"><span>分类范围</span><CategoryPicker v-model="targetCategory" :options="categoryRows" :roots="[{id:'all',name:'全部分类'},{id:'unclassified',name:'未分类'}]" label="导入目标题库分类" :disabled="busy||creationUncertain"/></label>
        <label class="import-field"><span>目标题库</span><AppSelect v-model="target" label="本批目标题库" searchable :disabled="busy||creationUncertain" :options="[...(outsideTarget?[{value:outsideTarget.id,label:outsideTarget.title,description:'当前目标'}]:[]),...targetBanks.map(bank=>({value:bank.id,label:bank.title,description:bank.count+' 题'}))]"/><small>{{targetPath}}</small></label>
        <details v-if="pdfCount" class="import-pdf-options" open><summary>PDF 解析选项 <small>{{pdfCount}} 份 PDF 共用</small></summary><div class="import-pdf-fields"><div class="import-pdf-range"><label>起始页<input type="number" v-model.number="start" min="1" :disabled="busy||creationUncertain"/></label><span>至</span><label>结束页<input type="number" v-model.number="end" :min="start" placeholder="末页" :disabled="busy||creationUncertain"/></label></div><label>阅读顺序<AppSelect v-model="layout" label="阅读顺序" :options="[{'value':'auto','label':'原始顺序'},{'value':'single','label':'单栏'},{'value':'double','label':'双栏'}] as const" :disabled="busy||creationUncertain"/></label><label class="inline"><input type="checkbox" v-model="ocr" :disabled="busy||creationUncertain"/>使用 OCR 重新提取文字</label><small>仅作用于本批 PDF，其他文件按原格式解析。</small></div></details>
        <p class="import-target-hint"><Info/>创建后本批题库固定。暂停后可继续原批次，原件和已有校对内容都会保留。</p>
      </aside>
    </div>
    <footer class="import-create-footer"><button type="button" :disabled="busy" @click="cancelFiles">{{creationUncertain?'返回历史批次':'取消添加'}}</button><span class="spacer"/><span v-if="createIssue" class="import-create-issue" role="status">{{createIssue}}</span><button type="submit" class="primary" :disabled="busy||!!createIssue"><Check/>{{busy?'正在创建批次…':'保存原件并开始解析'}}</button></footer>
  </form>
  <div ref="workspace" class="batch-workspace" :class="{'files-collapsed':filesCollapsed,'single-pane':singlePane}" :style="{'--import-files-width':filesWidth+'px'}" v-else-if="batch">
    <aside class="import-files" aria-label="导入文件目录">
      <div class="import-file-toggle"><strong v-if="!filesCollapsed">本批文件 <small>{{batch.files.length}}</small></strong><button class="icon" :aria-label="filesCollapsed?'展开导入文件栏':'收起导入文件栏'" :title="filesCollapsed?'展开文件栏':'收起文件栏'" :aria-expanded="!filesCollapsed" @click="manualFilesCollapsed=!filesCollapsed"><PanelLeftOpen v-if="filesCollapsed"/><PanelLeftClose v-else/></button></div>
      <div v-if="!filesCollapsed" class="import-files-heading"><label>历史导入批次<AppSelect :model-value="batchId" label="历史导入批次" searchable search-placeholder="按批次时间或题库名筛选" selected-label="当前" menu-hint="按 Esc 或外部区域关闭" count-label="批" :disabled="busy" :options="batches.map(batch=>({value:batch.id,label:date(batch.created_at),description:batch.files.length+' 份 · '+batchTitle(batch)+(originalBatchTitle(batch)?'（'+originalBatchTitle(batch)+'）':'')}))" @change="run(()=>chooseBatch(($event.target as HTMLSelectElement).value))"/></label><label class="search"><Search/><input v-model="fileSearch" placeholder="搜索文件名" aria-label="搜索导入文件"/></label><AppSelect v-model="fileState" label="文件状态" :options="[{'value':'all','label':'全部文件'},{'value':'failed','label':'失败'},{'value':'mapping','label':'待映射'},{'value':'review','label':'待校对 / 已入库'},{'value':'waiting','label':'等待解析'}] as const" /><button :class="{current:!fileId}" :disabled="busy" @click="run(()=>chooseFile(''))">全部候选 · 跨文件校对</button></div>
      <div v-if="filesCollapsed" class="import-file-rail"><button class="icon" :class="{current:!fileId}" :disabled="busy" title="全部候选" aria-label="查看全部候选" @click="run(()=>chooseFile(''))"><FileInput/></button><button v-for="f in batch.files" :key="f.id" class="icon" :class="{current:fileId===f.id}" :disabled="busy" :title="f.name+' · '+status(f)" :aria-label="'查看导入文件 '+f.name" @click="run(()=>chooseFile(f.id))"><FileText/></button><small>{{batch.files.length}} 份</small></div>
      <div v-else class="import-file-scroll">
        <article v-for="f in visibleFiles" :key="f.id" :class="{current:fileId===f.id}">
          <button class="import-file-open" :disabled="busy" @click="run(()=>chooseFile(f.id))">
            <FileText aria-hidden="true"/><strong class="import-file-name" :title="f.name">{{f.name}}</strong>
            <span class="badge" :class="{amber:f.status==='failed'||f.stage==='mapping'}">{{status(f)}}</span>
            <span class="import-file-stats">
              <small v-if="f.stage==='snapshot'">{{Math.round(f.saved_bytes/Math.max(1,f.total_bytes)*100)}}% 已保存</small>
              <template v-else><small>{{f.count}} 题</small><small>{{f.reviewed_pending}} 待入库</small><small>{{f.committed-f.merged}} 已入库</small><small v-if="f.merged">{{f.merged}} 已合并</small></template>
            </span>
          </button>
          <progress v-if="f.status==='running'" :value="f.stage==='snapshot'?f.saved_bytes:f.total?f.completed:undefined" :max="f.stage==='snapshot'?Math.max(1,f.total_bytes):Math.max(1,f.total)"/>
          <p v-if="f.status==='failed'">{{f.message}}</p>
          <button v-if="f.status==='failed'||(f.paused||f.status==='paused')&&f.stage!=='review'&&f.stage!=='mapping'" class="small" :disabled="busy" @click="run(()=>control(true,f.id))">重试 / 继续</button>
          <button v-if="f.status==='running'" class="small" :disabled="busy" @click="run(()=>control(false,f.id))">暂停文件</button>
        </article>
        <p v-if="!visibleFiles.length" class="pad muted">没有匹配的文件</p>
      </div>
    </aside>
    <div class="import-review-area"><div v-if="file" class="import-file-message"><span>{{file.name}}</span><small>{{file.message}}</small></div>
      <section v-if="mapping" class="mapping-panel import-panel">
        <div class="panel-heading"><div><h2>确认字段映射</h2><small>将原表格列对应到题目字段，确认后再提取候选。</small></div><span>{{batchTitle(batch)}}</span></div>
        <div class="mapping-scroll"><section v-for="(sheet,index) in mapping.sheets" :key="sheet.name" class="mapping-sheet">
          <div class="mapping-sheet-heading"><label class="inline"><input type="checkbox" v-model="mappedSheets" :value="sheet.name" :disabled="busy"/><strong>{{sheet.name}} <small>{{sheet.total_rows}} 行</small></strong></label><label v-if="mappedSheets.includes(sheet.name)" class="inline">表头所在行<input type="number" min="1" :max="sheet.total_rows-1" v-model.number="maps[index].header_row" :aria-label="sheet.name+'表头所在行'" :disabled="busy"/></label></div>
          <template v-if="mappedSheets.includes(sheet.name)">
            <div class="mapping-fields"><label v-for="field in mappingFields" :key="field.key"><span>{{field.label}} <small v-if="field.key==='title'">必填</small></span><AppSelect v-model="maps[index][field.key]" :label="sheet.name+' '+field.label+'来源列'" searchable :disabled="busy" :options="[...(field.key!=='title'?[{value:null,label:'不映射'}]:[]),...mappingColumns(index).map(item=>({value:item.column,label:'第 '+(item.column+1)+' 列',description:item.label}))]"/></label></div>
            <details class="mapping-options"><summary>选项列映射 <small>已选 {{maps[index].options.length}} / 8 列</small></summary><fieldset><legend>按原列顺序对应 A、B…</legend><label v-for="item in mappingColumns(index)" :key="item.column" class="inline"><input type="checkbox" v-model="maps[index].options" :value="item.column" :disabled="busy||maps[index].options.length>=8&&!maps[index].options.includes(item.column)"/>第 {{item.column+1}} 列 · {{item.label}}</label></fieldset></details>
            <div class="mapping-preview-heading"><strong>映射预览</strong><small>当前预览范围内的前两行数据</small></div>
            <div v-if="mappingRows(index).length" class="source-table-scroll"><table><thead><tr><th>题干</th><th>参考答案</th><th>章节</th></tr></thead><tbody><tr v-for="(row,i) in mappingRows(index)" :key="i"><td>{{row[maps[index].title]||'—'}}</td><td>{{maps[index].reference===null?'未映射':row[maps[index].reference!]||'—'}}</td><td>{{maps[index].chapter===null?'未映射':row[maps[index].chapter!]||'—'}}</td></tr></tbody></table></div>
            <p v-else class="muted mapping-preview-note">当前只预览原表前 12 行。表头超出此范围时，请对照原文件核对映射。</p>
            <details class="mapping-source"><summary>查看原始表格预览</summary><div class="source-table-scroll"><table><thead><tr><th v-for="item in mappingColumns(index)" :key="item.column">第 {{item.column+1}} 列</th></tr></thead><tbody><tr v-for="(row,i) in sheet.rows" :key="i"><td v-for="(cell,j) in row" :key="j">{{cell}}</td></tr></tbody></table></div></details>
          </template>
        </section></div>
        <footer><small v-if="mappingIssue" role="status">{{mappingIssue}}</small><button class="primary" :disabled="busy||!!mappingIssue" @click="run(saveMapping)">保存映射并继续解析</button></footer>
      </section>
      <template v-else><div class="import-pane-tabs" role="group" aria-label="校对区域"><button :aria-pressed="mobilePane==='source'" @click="mobilePane='source'">原文</button><button :aria-pressed="mobilePane==='candidates'" @click="mobilePane='candidates'">候选与校对</button></div><div class="batch-review-split" :data-pane="mobilePane"><section v-if="quizContext&&!editing" class="import-panel source-pane ai-outline-pane"><div class="panel-heading"><div><span>同一资料的已有提纲</span><small>独立生成，与本次题目范围及资料版本一致</small></div><button v-if="quizContext.source_available" @click="emit('open-source',quizContext.source_id,quizContext.source_kind,quizContext.source_page,quizContext.source_offset)">返回资料整理</button></div><div v-if="quizContext.outline" class="ai-outline-content"><p v-if="!quizContext.source_available" class="muted">来源资料已变化或不可用，此处保留生成时的历史提纲。</p><div class="workbench-markdown" v-html="renderMaterialMarkdown(quizContext.outline.text)"></div></div><div v-else class="ai-outline-empty"><strong>当前范围还没有提纲</strong><p>可返回来源资料，生成并编辑学习提纲。</p><button v-if="quizContext.source_available" @click="emit('open-source',quizContext.source_id,quizContext.source_kind,quizContext.source_page,quizContext.source_offset)">返回来源资料</button><p v-else>来源资料已变化或不可用，请先检查资料。</p></div></section><section v-else class="import-panel source-pane"><div class="panel-heading"><span>原文与来源</span><small v-if="chosenSource">{{sourceLabel(chosenSource)}}</small></div><DocumentPreview ref="sourceViewer" v-if="chosenSource" :source="chosenSource" :job-id="fileId||undefined"/><div v-if="chosenSource&&(!chosenSource.kind||chosenSource.kind==='pdf')&&file?.name.toLowerCase().endsWith('.pdf')" class="pdf-actions"><button :disabled="busy" @click="run(ocrPage)">本页 OCR 解析副本</button><button :disabled="busy" @click="run(structure)">AI 整理本页</button><button :disabled="busy||!editing" @click="run(attach)">关联原页附件</button></div><div v-if="!chosenSource" class="empty-state"><FileText/><p>选择候选查看来源。原件保存后会在这里显示。</p></div></section>
      <section class="import-panel candidate-pane"><div class="panel-heading"><span>{{editing?'校对候选':'候选题 · '+result.total}}</span><div class="actions"><button v-if="editing" :disabled="busy" @click="run(split)">拆分</button><button :disabled="busy||!file" @click="run(add)"><Plus/>补题</button></div></div>
        <template v-if="editing"><p class="candidate-warning">{{editing.warning}}</p><div class="candidate-edit-scroll"><QuestionEditor ref="editor" :disabled="busy" :key="editing.id" :question="editing.question" candidate :generated="editing.warning.includes('由学习助手生成')" :initial-reviewed="editing.reviewed" :initial-conflict="editing.allow_conflict" @cancel="cancelEdit" @save="(q,r,c)=>run(()=>save(q,r,c))"/></div></template>
        <template v-else>
          <div class="candidate-state-tabs" role="group" aria-label="候选状态"><button v-for="filter in candidateFilters" :key="filter.id" :aria-pressed="state===filter.id" :disabled="busy" @click="state=filter.id">{{filter.label}} <span>{{candidateCounts[filter.id]}}</span></button></div>
          <div class="candidate-search"><label class="search"><Search/><input v-model="query" placeholder="搜索题干或文件名" aria-label="搜索候选"/></label><button :disabled="busy||!!mergeIssue" :title="mergeIssue||'将所选候选合并为一道新候选，随后重新校对'" @click="run(combine)">合并所选</button></div>
          <div class="candidate-select-row"><button :disabled="busy||!result.items.some(row=>!row.committed_id)" @click="pageSelect">选择 / 取消本页</button><small>已选 {{selected.length}} 题，跨页保留</small></div>
          <div class="batch-candidate-scroll"><article v-for="c in result.items" :key="c.id" :class="{'ai-draft-candidate':c.warning.includes('由学习助手生成')}"><input type="checkbox" v-model="selected" :value="c.id" :disabled="busy||!!c.committed_id" :aria-label="'选择候选 '+c.title"/><button :disabled="busy||!!c.committed_id" @click="run(()=>chooseCandidate(c.id))"><span class="badge">{{candidateStatus(c)}}</span><span v-if="c.warning.includes('由学习助手生成')" class="draft-origin">助手草稿</span><span class="muted">{{c.chapter}}</span><strong>{{c.title}}</strong><small v-if="c.source">{{sourceLabel(c.source)}}</small><div v-if="quizDetails[c.id]" class="ai-draft-answer"><b>参考答案</b><span>{{candidateAnswer(quizDetails[c.id])}}</span></div><small v-else-if="quizContext&&c.warning.includes('由学习助手生成')">{{quizDetailsError||'正在加载参考答案…'}}</small><small v-if="c.warning.includes('由学习助手生成')" class="draft-action">打开校对题干、答案与解析</small></button></article><p v-if="!result.total" class="empty-small">没有匹配的候选。解析中的文件会逐步显示结果。</p></div>
          <footer class="candidate-pagination"><button :disabled="page<=1||busy" aria-label="候选上一页" @click="page--;run(refreshCandidates)"><ChevronLeft/></button><span>{{page}} / {{Math.max(1,Math.ceil(result.total/100))}} · 每页 100 题</span><button :disabled="page*100>=result.total||busy" aria-label="候选下一页" @click="page++;run(refreshCandidates)"><ChevronRight/></button></footer>
        </template>
      </section></div></template>
    </div>
  </div>
  <div v-else-if="!files.length" class="import-welcome import-panel"><FileInput :size="36"/><h2>把资料整理成可练习的题库</h2><p>一次添加最多 50 份资料。解析、校对和入库分开进行，每一步都保留原件。</p><div class="import-steps"><span><b>1</b>选择资料与题库</span><span><b>2</b>确认映射、校对答案</span><span><b>3</b>预检、备份并入库</span></div><button class="primary" :disabled="busy" @click="run(addFiles)">选择文件并导入题目</button><small>DOC / XLS 请先另存为 DOCX / XLSX；ZIP 仅支持 LearnDesk 标准题库包。</small></div>
  <footer v-if="batch&&!files.length" class="batch-footer"><span>已选 <b>{{selected.length}}</b> 题<small>跨分页与文件保留</small></span><button :disabled="!selected.length" @click="selected=[];preflight=null">清空选择</button><span class="spacer"/><button class="primary" :disabled="busy||!selected.length" @click="run(inspect)">入库预检</button></footer>
  <Teleport to="body"><dialog ref="preflightDialog" class="import-preflight" aria-labelledby="import-preflight-title" @cancel.prevent="!busy&&(preflight=null)" @close="preflight=null">
    <template v-if="preflight"><header><div><h2 id="import-preflight-title">入库预检</h2><p>{{batch?batchTitle(batch):''}} · {{batchPath}}</p></div><button class="icon" aria-label="关闭入库预检" :disabled="busy" @click="preflight=null"><X/></button></header>
    <div class="modal-scroll"><p v-if="batch&&originalBatchTitle(batch)" class="muted">{{originalBatchTitle(batch)}}</p><div class="import-preflight-totals"><div><span>已选候选</span><strong>{{preflight.selected}}</strong></div><div><span>可新增</span><strong>{{preflight.ready}}</strong></div><div><span>完全重复</span><strong>{{preflight.duplicates}}</strong></div></div>
    <ul v-if="preflight.issues.length" class="import-preflight-issues"><li v-for="issue in preflight.issues" :key="issue.id"><strong>{{issue.title}}</strong><p>{{issue.message}}</p><button :disabled="busy" @click="selected=selected.filter(id=>id!==issue.id);preflight=null;run(()=>chooseCandidate(issue.id))">返回校对</button></li></ul>
    <p v-else class="import-preflight-ready"><Check/>预检完成，可以确认入库。</p><p class="muted">确认后先创建一份本机完整备份，再核验内容并写入题库。备份失败时停止入库，候选保留。</p><p v-if="error" class="import-error" role="alert">{{error}}</p></div>
    <footer><small>恢复学习数据属于整库操作，不是撤销本次导入。</small><button :disabled="busy" @click="preflight=null">取消</button><button class="primary" :disabled="busy||!!preflight.issues.length" @click="run(commit)">{{busy?'正在备份与入库…':'备份并确认入库'}}</button></footer></template>
  </dialog></Teleport>
</section>
</template>
