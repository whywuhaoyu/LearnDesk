<script setup lang="ts">
import {CircleHelp,MessageSquareText} from 'lucide-vue-next'
import {inquiryReady,type CaptureMode,type InquirySource} from '../inquiry'
import {captureReading,keepCitation,studyPrompts} from '../readingInquiry'
import ReadingLinks from './ReadingLinks.vue'
import InquiryReminder from './InquiryReminder.vue'
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowLeft,ArrowUpRight,BookOpen,Check,Download,FileText,Highlighter,Library,LoaderCircle,MessageCircle,PanelRightClose,PanelRightOpen,PenLine,Plus,RefreshCw,Send,Square,X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import type {MaterialItem,MaterialList,MaterialNote} from '../material_types'
import {openMaterialLink,renderMaterialMarkdown} from '../materials'
import type {ReaderPosition,ReaderSelection} from '../pdf_reader'
import {encodeId,exportWorkbenchNote,questionPending,questionStatusLabel,requestId,workbenchApi,workbenchError,workbenchTime,type AssistantStatus,type KnowledgeBase,type QuestionScope,type ReadingAnnotation,type ReadingDetail,type ReadingQuestion,type ReadingSource} from '../workbench'
import PdfReader from './PdfReader.vue'
import AppSelect from './AppSelect.vue'
import {verifyBookSource,verifyMaterialSource} from '../source_integrity'
import '../workbench.css'

const props=defineProps<{materialId:string;generation:string;bankId:string;revisit?:InquirySource;returnLabel?:string;initialIntent?:'question'|'outline'|'draft';initialSourcePage?:number;initialSourceQuote?:string;initialSourceOffset?:number|null}>()
const emit=defineEmits<{back:[];saved:[material:MaterialItem];'open-material':[id:string];'open-material-source':[id:string,page:number|null,quote:string,offset:number|null];'open-book':[id:string,page:number|null,offset:number|null];'open-batch':[id:string]}>()
const detail=ref<ReadingDetail|null>(null),loading=ref(true),error=ref(''),notice=ref(''),busy=ref(false)
const pdf=ref<InstanceType<typeof PdfReader>>(),noteScroll=ref<HTMLElement>(),noteBody=ref<HTMLElement>(),root=ref<HTMLElement>(),sidePanel=ref<HTMLElement>()
const position=reactive<ReaderPosition>({page:1,zoom:1,scroll:0}),positionStatus=ref<'saved'|'pending'|'saving'|'error'>('saved'),positionError=ref('')
const panel=ref<'ask'|'notes'|null>(null),compact=ref(false),selection=ref<ReaderSelection|null>(null),hasPageText=ref(false),noteRaw=ref(false)
const assistant=ref<AssistantStatus|null>(null),assistantBusy=ref(false),assistantError=ref(''),questionInput=ref(''),scope=ref<QuestionScope>('document')
const knowledgeBases=ref<KnowledgeBase[]>([]),knowledgeBaseId=ref(''),knowledgeLoading=ref(false),knowledgeError=ref(''),parentQuestionId=ref<string|null>(null),questionEditor=ref<HTMLTextAreaElement>()
const questions=ref<ReadingQuestion[]>([]),pollError=ref(''),historyExpanded=ref(false),askScroll=ref<HTMLElement>()
const taskKind=ref<'question'|'summary'|'outline'|'quiz'>(props.initialIntent==='draft'?'quiz':props.initialIntent==='outline'?'outline':'question')
const quizType=ref('short_answer'),quizCount=ref(5),onlineAddress=ref('')
const olderLoading=ref(false),olderError=ref(''),hasOlder=ref(false)
const annotations=ref<ReadingAnnotation[]>([]),relatedNotes=ref<MaterialItem[]>([])
const saveDialog=ref<HTMLElement>(),draft=reactive({open:false,title:'',body:'',mode:'new' as 'new'|'append',target:'',revision:null as number|null,version:'',request:'',questionId:'',annotationId:'',error:'',busy:false,uncertain:false,discard:false,initial:''})
const noteOptions=ref<MaterialItem[]>([]),noteQuery=ref(''),noteOptionsPage=ref(1),noteOptionsTotal=ref(0),noteOptionsLoading=ref(false),targetLoading=ref(false)
const selectedNote=computed(()=>noteOptions.value.find(item=>item.id===draft.target))
const scopeOptions=computed(()=>[{value:'document' as const,label:'当前资料'},{value:'chapter' as const,label:'当前页'},{value:'selection' as const,label:'选中内容',disabled:!selection.value},{value:'knowledge' as const,label:'跨资料检索',disabled:!assistant.value?.knowledge_qa}].filter(item=>taskKind.value!=='quiz'||item.value==='chapter'||item.value==='selection'))
const knowledgeOptions=computed(()=>knowledgeBases.value.map(item=>({value:item.id,label:item.title,description:item.status==='ready'?item.document_count+' 份资料':item.reason||'暂不可用于问答',disabled:item.status!=='ready'})))
const selectedKnowledge=computed(()=>knowledgeBases.value.find(item=>item.id===knowledgeBaseId.value))
const parentQuestion=computed(()=>questions.value.find(item=>item.id===parentQuestionId.value))
const sourceLinks=computed(()=>detail.value?.source_links||[])
const scopeHint=computed(()=>scope.value==='knowledge'?'在学习资料中按关键词检索，只依据返回的引用片段回答，不代表读完全部资料。':scope.value==='selection'?'仅依据这段选文回答':scope.value==='chapter'?'使用当前页的内容':'从当前资料中选取相关片段回答')
const scopeSignature=computed(()=>JSON.stringify([props.materialId,detail.value?.version,scope.value,scope.value==='knowledge'?knowledgeBaseId.value:'',scope.value==='selection'?selection.value:null,scope.value==='chapter'?position.page:null]))
const notesForSelect=computed(()=>noteOptions.value.map(item=>({value:item.id,label:item.title,description:item.category_path.join(' / ')||'未分类'})))
const pending=computed(()=>questions.value.filter(questionPending)),visibleQuestions=computed(()=>historyExpanded.value?questions.value:questions.value.slice(-8))
const canAsk=computed(()=>assistant.value?.phase==='ready'&&assistant.value.model.configured&&!assistant.value.consent_required&&!pending.value.length&&(scope.value!=='knowledge'||(assistant.value.knowledge_qa&&!knowledgeLoading.value&&!knowledgeError.value&&selectedKnowledge.value?.status==='ready'))&&(scope.value!=='selection'||!!selection.value))
const draftChanged=computed(()=>draft.title+'\n'+draft.body!==draft.initial)
const currentTitle=computed(()=>detail.value?.material.title||'阅读资料')
const draftSourceLabel=computed(()=>questions.value.find(item=>item.id===draft.questionId)?.scope==='knowledge'?'问答范围：保存时所选知识库，来源片段会随笔记保留':'来源：'+currentTitle.value)
const assistantLabel=computed(()=>({offline:'学习助手未连接',starting:'正在准备学习助手',ready:'学习助手已连接',error:'学习助手暂不可用',stopping:'正在停止学习助手'}[assistant.value?.phase||'offline']))
let sequence=0,disposed=false,saveTimer:ReturnType<typeof setTimeout>|undefined,pollTimer:ReturnType<typeof setTimeout>|undefined,statusTimer:ReturnType<typeof setTimeout>|undefined,searchTimer:ReturnType<typeof setTimeout>|undefined
let savePromise:Promise<void>|null=null,saveContext=0,positionRevision=0,savedPositionRevision=0,observer:ResizeObserver|undefined,returnFocus:HTMLElement|null=null,panelReturnFocus:HTMLElement|null=null,loadingController:AbortController|null=null
let targetSequence=0,noteSearchSequence=0,knowledgeSequence=0,assistantSequence=0,previewScroll=0,questionRequest:{signature:string;id:string}|null=null,annotationRequest:{signature:string;id:string}|null=null,autoContinueId:string|null=null
const temporary=ref(!!props.revisit),allowLocation=ref(true)
const materialPath=()=>'/materials/'+encodeId(props.materialId)
const compareQuestions=(a:ReadingQuestion,b:ReadingQuestion)=>a.created_at===b.created_at?(a.id<b.id?-1:a.id>b.id?1:0):(a.created_at<b.created_at?-1:1)

async function load(){
  const current=++sequence;clearTimeout(saveTimer);clearTimeout(pollTimer);loadingController?.abort();loadingController=new AbortController()
  loading.value=true;error.value='';notice.value='';selection.value=null;questionInput.value='';questionRequest=null;annotationRequest=null;panel.value=null;busy.value=false;noteRaw.value=false;previewScroll=0
  positionRevision=0;savedPositionRevision=0;positionStatus.value='saved';positionError.value='';detail.value=null
  questions.value=[];historyExpanded.value=false;olderLoading.value=false;olderError.value='';hasOlder.value=false
  newTopic(false);scope.value='document';knowledgeBaseId.value='';knowledgeBases.value=[];knowledgeError.value='';knowledgeLoading.value=false;++knowledgeSequence
  try{
    const result=await workbenchApi<ReadingDetail>(materialPath()+'/reading',undefined,loadingController.signal)
    if(current!==sequence||disposed)return
    const raw=props.revisit?.page??props.initialSourcePage
    allowLocation.value=!props.revisit||props.revisit.materialId===result.material.id&&(!props.revisit.version||props.revisit.version===result.version)
    if(!allowLocation.value)notice.value='资料版本已有变化，已打开此前的阅读位置。请对照原摘录重新核对。'
    else if(raw&&raw>=1&&raw<=result.pages)result.state={...result.state,page:raw,scroll:0}
    else if(raw&&result.material.kind==='document'){allowLocation.value=false;notice.value='原来的页码不可用，已保留原阅读位置。'}
    detail.value=result;Object.assign(position,result.state);annotations.value=result.annotations;relatedNotes.value=result.notes;questions.value=result.questions.slice().sort(compareQuestions);hasOlder.value=result.questions.length===20
    loading.value=false;await nextTick();if(noteScroll.value){noteScroll.value.scrollTop=result.state.scroll;updatePosition({page:1,zoom:1,scroll:noteScroll.value.scrollTop})}
    if(props.initialIntent){panel.value='ask';if(props.initialIntent==='draft'||props.initialIntent==='outline')scope.value='chapter';await refreshAssistant()}
    startPolling()
    if(result.material.kind==='note'&&allowLocation.value){
      if(props.initialSourceQuote)await locateNoteQuote(props.initialSourceQuote,props.initialSourceOffset)
      else if(props.initialSourceOffset!=null){
        const offset=props.initialSourceOffset
        if(offset>=0&&offset<result.body.length)await locateNoteQuote(result.body.slice(offset,offset+40),offset)
        else notice.value='原文位置已变化，请核对来源笔记。'
      }
    }
  }catch(e){if(current===sequence&&!disposed&&(e as Error)?.name!=='AbortError')error.value=workbenchError(e)}finally{if(current===sequence)loading.value=false}
}
function updatePosition(value:ReaderPosition){
  if(!detail.value||loading.value)return
  Object.assign(position,value)
  if(temporary.value)return
  positionRevision++;positionStatus.value='pending';clearTimeout(saveTimer)
  saveTimer=setTimeout(()=>{void savePosition().catch(()=>{})},800)
}
function noteScrolled(){if(noteScroll.value&&!noteRaw.value)updatePosition({page:1,zoom:1,scroll:noteScroll.value.scrollTop})}
async function setNoteRaw(value:boolean){
  if(noteRaw.value===value)return
  if(value)previewScroll=noteScroll.value?.scrollTop||0
  noteRaw.value=value;clearSelection();await nextTick()
  if(noteScroll.value)noteScroll.value.scrollTop=value?0:previewScroll
}
function savePosition():Promise<void>{
  clearTimeout(saveTimer)
  if(temporary.value)return Promise.resolve()
  if(savePromise&&saveContext===sequence)return savePromise
  if(!detail.value||positionRevision===savedPositionRevision)return Promise.resolve()
  const context=sequence,id=props.materialId,generation=props.generation,version=detail.value.version
  saveContext=context
  const operation:Promise<void>=(async()=>{
    while(context===sequence&&positionRevision!==savedPositionRevision){
      const revision=positionRevision,snapshot={page:position.page,zoom:position.zoom,scroll:position.scroll};positionStatus.value='saving';positionError.value=''
      try{await workbenchApi('/materials/'+encodeId(id)+'/reading',{generation,version,...snapshot});if(context===sequence){savedPositionRevision=revision;positionStatus.value=positionRevision===revision?'saved':'pending'}}
      catch(e){if(context===sequence){positionStatus.value='error';positionError.value=workbenchError(e)}throw e}
    }
  })().finally(()=>{if(savePromise===operation)savePromise=null})
  savePromise=operation;return operation
}
async function flush(){
  if(busy.value||draft.busy)throw new Error('正在保存本次操作，请稍候再离开。')
  if(draft.open)throw new Error('笔记草稿尚未保存，请先保存或关闭草稿后再离开。')
  if(questionInput.value.trim())throw new Error('还有未发送的提问，请先发送或清空后再离开。')
  await savePosition()
}
async function goBack(){try{await flush();emit('back')}catch(e){error.value=workbenchError(e)}}
async function openMaterial(id:string){try{await flush();emit('open-material',id)}catch(e){error.value=workbenchError(e)}}
async function openBookSource(id:string,page:number|null,offset:number|null,version:string){try{await verifyBookSource(id,version);await flush();emit('open-book',id,page,offset)}catch(e){error.value=workbenchError(e)}}
async function refreshAssistant(){
  const current=++assistantSequence;assistantError.value=''
  try{const [result,settings]=await Promise.all([workbenchApi<AssistantStatus>('/assistant/status'),workbenchApi<{base_url:string}>('/assistant/config')]);if(!disposed&&current===assistantSequence){assistant.value=result;onlineAddress.value=settings.base_url;if(result.phase==='starting'||result.phase==='stopping')scheduleStatus()}}
  catch(e){if(!disposed&&current===assistantSequence)assistantError.value=workbenchError(e)}
}
async function loadKnowledgeBases(){
  if(assistant.value?.phase!=='ready'||!assistant.value.knowledge_qa)return
  const current=++knowledgeSequence;knowledgeLoading.value=true;knowledgeError.value=''
  try{const result=await workbenchApi<KnowledgeBase[]>('/knowledge-bases');if(!disposed&&current===knowledgeSequence){knowledgeBases.value=result;if(knowledgeBaseId.value&&!result.some(item=>item.id===knowledgeBaseId.value&&item.status==='ready'))knowledgeBaseId.value='';if(!knowledgeBaseId.value)knowledgeBaseId.value=result.find(item=>item.status==='ready')?.id||''}}
  catch(e){if(!disposed&&current===knowledgeSequence){knowledgeError.value=workbenchError(e);knowledgeBases.value=[]}}
  finally{if(current===knowledgeSequence)knowledgeLoading.value=false}
}
function newTopic(focus=true){parentQuestionId.value=null;autoContinueId=null;if(focus)void nextTick(()=>questionEditor.value?.focus())}
function sameScope(item:ReadingQuestion){
  return item.material_id===props.materialId&&item.version===detail.value?.version&&item.scope===scope.value&&
    (item.scope!=='knowledge'||item.knowledge_base_id===knowledgeBaseId.value)&&
    (item.scope!=='selection'||(item.selection===selection.value?.quote&&item.page===selection.value?.page))&&
    (item.scope!=='chapter'||item.page===position.page)
}
function questionScopeLabel(item:ReadingQuestion){return item.scope==='knowledge'?'知识库 · '+(knowledgeBases.value.find(base=>base.id===item.knowledge_base_id)?.title||'保存时所选范围'):item.scope==='selection'?'选中内容'+(item.page?' · 第 '+item.page+' 页':''):item.scope==='chapter'?'第 '+item.page+' 页':'当前资料'}
async function continueQuestion(item:ReadingQuestion){
  if(busy.value||pending.value.length)return
  if(!assistant.value?.multi_turn){notice.value='当前助手尚未提供连续追问，请更新配套能力后再试。';return}
  if(item.status!=='completed'||item.version!==detail.value?.version){notice.value='这条回答未完成或属于旧版资料，请开始新话题。';return}
  if(item.scope==='knowledge'){
    if(!assistant.value.knowledge_qa){notice.value='当前助手尚未提供知识库问答。';return}
    const current=sequence,context=scopeSignature.value
    await loadKnowledgeBases()
    if(disposed||current!==sequence||context!==scopeSignature.value||busy.value||pending.value.length||knowledgeLoading.value)return
    if(!knowledgeBases.value.some(base=>base.id===item.knowledge_base_id&&base.status==='ready')){notice.value='原知识库当前不可用于问答，请选择可用知识库后开始新话题。';return}
    knowledgeBaseId.value=item.knowledge_base_id
  }
  if(item.scope==='selection'){
    if(!item.page||!item.selection){notice.value='原选文不完整，请在原文中重新选择。';return}
    selection.value={page:item.page,quote:item.selection}
  }
  if(item.scope==='chapter'&&item.page&&item.page!==position.page){if(pdf.value)await pdf.value.goTo(item.page);else{notice.value='请先回到这条问答所对应的页面。';return}}
  scope.value=item.scope;taskKind.value='question';parentQuestionId.value=item.id;autoContinueId=null
  await nextTick();questionEditor.value?.focus()
}
async function openPanel(value:'ask'|'notes'){
  panel.value=panel.value===value?null:value
  if(panel.value==='ask')await refreshAssistant()
}
async function connect(){
  if(assistantBusy.value)return;assistantBusy.value=true;assistantError.value=''
  try{assistant.value=await workbenchApi<AssistantStatus>('/assistant/connect',{generation:props.generation});if(assistant.value.phase==='starting')scheduleStatus()}
  catch(e){assistantError.value=workbenchError(e)}finally{assistantBusy.value=false}
}
function scheduleStatus(){clearTimeout(statusTimer);statusTimer=setTimeout(async()=>{if(!disposed)await refreshAssistant()},1500)}
async function consent(){
  if(!assistant.value)return;assistantBusy.value=true;assistantError.value=''
  try{assistant.value=await workbenchApi<AssistantStatus>('/assistant/consent',{generation:props.generation,consent_key:assistant.value.consent_key})}
  catch(e){assistantError.value=workbenchError(e)}finally{assistantBusy.value=false}
}
function textSelection(){
  const picked=window.getSelection();if(!picked||picked.isCollapsed||!noteBody.value?.contains(picked.anchorNode)||!noteBody.value.contains(picked.focusNode))return
  const quote=picked.toString().replace(/\s+/g,' ').trim();if(!quote)return
  if(detail.value?.material.format!=='text'&&!noteRaw.value){notice.value='预览会隐藏排版标记。请切换到“标记原文”后选择需要引用的文字。';selection.value=null;return}
  if(quote.length>20000){error.value='选中文字超过 20000 字，请缩小范围。';selection.value=null;return}
  selection.value={page:1,quote}
}
function changeSelection(value:ReaderSelection|null){selection.value=value;if(!value&&scope.value==='selection')scope.value=taskKind.value==='quiz'?'chapter':'document'}
async function explainSelection(){if(!selection.value)return;scope.value='selection';panel.value='ask';if(!questionInput.value.trim())questionInput.value='请解释这段内容，并指出理解时需要注意的地方。';await refreshAssistant()}
function clearSelection(){selection.value=null;if(scope.value==='selection')scope.value=taskKind.value==='quiz'?'chapter':'document';window.getSelection()?.removeAllRanges()}
async function ask(resume:ReadingQuestion|null=null){
  if(!detail.value||busy.value||(!resume&&taskKind.value==='question'&&!questionInput.value.trim()))return
  if(resume){
    if(!canResume(resume)){error.value='这条任务的原文版本、类型或状态不支持直接续做，请重新选择范围发起。';return}
    if(assistant.value?.phase!=='ready'||assistant.value.consent_required||pending.value.length){panel.value='ask';await refreshAssistant();return}
  }else if(!canAsk.value){panel.value='ask';await refreshAssistant();return}
  if(!resume&&scope.value==='selection'&&!selection.value){error.value='请先在原文中选择一段文字。';return}
  const current=sequence,generation=props.generation,id=props.materialId,version=detail.value.version
  if(!resume&&parentQuestionId.value&&(!assistant.value?.multi_turn||!parentQuestion.value||!sameScope(parentQuestion.value)||parentQuestion.value.status!=='completed'))newTopic(false)
  const kind=resume?.task_kind||taskKind.value
  const text=resume?.question||(kind==='question'?questionInput.value.trim():kind==='summary'?'请总结当前内容。':kind==='outline'?'请整理学习提纲和自测问题。':'生成复习题')
  const targetScope=resume?.scope||scope.value
  if(kind==='quiz'&&!['selection','chapter'].includes(targetScope)){error.value='请选择当前页或选中内容生成复习题。';return}
  const payload={generation,version,question:text,scope:targetScope,task_kind:kind,...(targetScope==='selection'?{page:resume?.page??selection.value!.page,selection:resume?.selection??selection.value!.quote}:targetScope==='chapter'?{page:resume?.page??position.page}:{}),...(targetScope==='knowledge'?{knowledge_base_id:resume?.knowledge_base_id||knowledgeBaseId.value}:{}),...((resume?resume.parent_question_id:kind==='question'?parentQuestionId.value:null)?{parent_question_id:resume?.parent_question_id||parentQuestionId.value}:{}),...(resume?{resume_question_id:resume.id,assistant_mode:resume.assistant_mode||'study',preferences:resume.preferences||''}:{}),...(kind==='quiz'?{bank_id:resume?.quiz_bank_id||props.bankId,question_type:resume?.quiz_type||quizType.value,count:resume?.quiz_count||quizCount.value}:{})}
  const signature=JSON.stringify(payload);if(questionRequest?.signature!==signature)questionRequest={signature,id:requestId()}
  busy.value=true;error.value='';pollError.value=''
  try{
    const result=await workbenchApi<ReadingQuestion>('/materials/'+encodeId(id)+(kind==='quiz'?'/quiz-drafts':'/questions'),{...payload,request_id:questionRequest.id})
    if(current!==sequence||disposed)return
    autoContinueId=assistant.value?.multi_turn&&kind==='question'?result.id:null;mergeQuestion(result);if(!resume)questionInput.value='';questionRequest=null;startPolling();await nextTick();askScroll.value?.scrollTo({top:askScroll.value.scrollHeight,behavior:'smooth'})
  }catch(e){if(current===sequence){error.value=workbenchError(e);await refreshAssistant()}}finally{if(current===sequence)busy.value=false}
}
function canResume(item:ReadingQuestion){return ['cancelled','failed','interrupted'].includes(item.status)&&item.version===detail.value?.version&&['document','chapter','selection','knowledge'].includes(item.scope)&&['question','summary','outline','quiz'].includes(item.task_kind||'question')&&item.provider!=='legacy'&&(item.scope!=='knowledge'||item.knowledge_base_id==='learndesk:learning:v1')&&!item.reviewed_text&&!!(item.text||item.stage_draft||item.partial_summaries?.length)}
function mergeQuestion(item:ReadingQuestion){
  const index=questions.value.findIndex(row=>row.id===item.id);if(index<0)questions.value.push(item);else questions.value[index]=item;questions.value.sort(compareQuestions)
  if(item.id===autoContinueId&&!questionPending(item)){
    if(item.status==='completed'&&sameScope(item)&&assistant.value?.multi_turn)parentQuestionId.value=item.id
    autoContinueId=null
  }
}
async function loadOlderQuestions(){
  const before=questions.value[0]?.id;if(!before||olderLoading.value||!hasOlder.value)return
  const current=sequence,id=props.materialId;olderLoading.value=true;olderError.value=''
  try{
    const result=await workbenchApi<ReadingQuestion[]>('/materials/'+encodeId(id)+'/questions?'+new URLSearchParams({limit:'20',before_id:before}))
    if(current!==sequence||disposed)return
    const container=askScroll.value,height=container?.scrollHeight||0,top=container?.scrollTop||0
    const merged=new Map(result.map(item=>[item.id,item]));questions.value.forEach(item=>merged.set(item.id,item))
    questions.value=Array.from(merged.values()).sort(compareQuestions);hasOlder.value=result.length===20;startPolling()
    await nextTick();if(current===sequence&&!disposed&&container===askScroll.value&&container)container.scrollTop=top+container.scrollHeight-height
  }catch(e){if(current===sequence&&!disposed)olderError.value='更早问答未能载入，已有记录仍保留。'+workbenchError(e)}
  finally{if(current===sequence)olderLoading.value=false}
}
function startPolling(){clearTimeout(pollTimer);if(!pending.value.length||disposed)return;pollTimer=setTimeout(()=>{void pollQuestions()},1200)}
async function pollQuestions(){
  const current=sequence,items=pending.value.slice();if(!items.length||disposed)return
  try{
    const result=await Promise.all(items.map(item=>workbenchApi<ReadingQuestion>('/questions/'+encodeId(item.id))))
    if(current!==sequence||disposed)return
    result.forEach(mergeQuestion);pollError.value='';startPolling()
  }catch(e){if(current===sequence&&!disposed)pollError.value='回答连接中断，已收到的内容仍保留。'+workbenchError(e)}
}
async function cancelQuestion(item:ReadingQuestion){const current=sequence;try{const next=await workbenchApi<ReadingQuestion>('/questions/'+encodeId(item.id)+'/cancel',{generation:props.generation});if(current===sequence&&!disposed)mergeQuestion(next)}catch(e){if(current===sequence)error.value=workbenchError(e)}}
async function refreshQuestion(item:ReadingQuestion){const current=sequence;try{const next=await workbenchApi<ReadingQuestion>('/questions/'+encodeId(item.id));if(current===sequence&&!disposed){mergeQuestion(next);startPolling();if(next.status==='interrupted')notice.value=next.error||'原任务暂时无法恢复连接，已收到的内容仍保留。'}}catch(e){if(current===sequence)error.value=workbenchError(e)}}
function editQuestion(item:ReadingQuestion){
  if(questionInput.value.trim()){notice.value='输入区已有未发送的问题，请先处理当前内容。';return}
  newTopic(false)
  questionInput.value=item.question
  if(item.scope==='knowledge'){scope.value='knowledge';knowledgeBaseId.value=item.knowledge_base_id;void loadKnowledgeBases()}
  else if(item.scope==='selection'&&item.version===detail.value?.version&&item.page&&item.selection){selection.value={page:item.page,quote:item.selection};scope.value='selection'}
  else{scope.value='document';if(item.scope==='selection')notice.value='这条问题使用旧版选文，请在当前原文中重新选择范围。'}
}
async function jumpSource(source:ReadingSource){
  if(!detail.value)return
  if(source.kind==='knowledge'){
    if(source.knowledge_base_id!=='learndesk:learning:v1'){notice.value='旧知识库引用只保留摘录，没有可确认的本地原文位置。';return}
    try{await flush();if(source.book_id){await verifyBookSource(source.book_id,source.version);emit('open-book',source.book_id,source.page,source.offset??null);return}
      await verifyMaterialSource(source.material_id,source.version)
      if(source.material_id!==props.materialId){emit('open-material-source',source.material_id,source.page,source.quote,source.offset??null);return}
    }catch(e){notice.value=workbenchError(e);return}
  }
  if(source.material_id!==props.materialId||source.version!==detail.value.version){notice.value='这条引用属于另一份资料或旧版本，请对照保存时的来源摘录。';return}
  if(source.page&&pdf.value){await pdf.value.goTo(source.page,source.quote);if(compact.value)panel.value=null}
  else if(detail.value.material.kind==='note')await locateNoteQuote(source.quote,source.offset)
  else notice.value='这条引用没有可靠页码，请根据来源摘录核对原文。'
}
async function locateNoteQuote(quote:string,offset?:number|null){
  if(!detail.value||!quote)return
  const body=detail.value.body,start=offset!=null&&body.slice(offset,offset+quote.length)===quote?offset:body.indexOf(quote)
  if(start<0){notice.value='当前笔记中未找到完整引文，请核对保存时的快照。';return}
  if(offset!==start&&body.indexOf(quote,start+1)!==-1){notice.value='这句话出现多次，无法唯一确定原段。请核对摘录。';return}
  noteRaw.value=true;await nextTick()
  const text=noteBody.value?.firstChild,host=noteScroll.value
  if(!text||text.nodeType!==Node.TEXT_NODE||!host)return
  const range=document.createRange();range.setStart(text,start);range.setEnd(text,start+quote.length)
  const selection=window.getSelection();selection?.removeAllRanges();selection?.addRange(range)
  const rect=range.getBoundingClientRect(),bounds=host.getBoundingClientRect()
  host.scrollTop+=rect.top-bounds.top-48
  notice.value='已定位到笔记的原始 Markdown 引文。'
}
async function annotate(){
  if(!detail.value||!selection.value||busy.value)return
  busy.value=true;error.value='';const picked={...selection.value},current=sequence
  const payload={generation:props.generation,version:detail.value.version,page:picked.page,quote:picked.quote,body:''},signature=JSON.stringify(payload)
  if(annotationRequest?.signature!==signature)annotationRequest={signature,id:requestId()}
  try{
    const item=await workbenchApi<ReadingAnnotation>(materialPath()+'/annotations',{...payload,request_id:annotationRequest.id})
    if(current!==sequence||disposed)return
    if(!annotations.value.some(row=>row.id===item.id))annotations.value.push(item);panel.value='notes';notice.value='原文摘录已保存，可继续整理成笔记。'
  }catch(e){if(current===sequence)error.value=workbenchError(e)}finally{if(current===sequence)busy.value=false}
}
function openDraft(body='',questionId='',annotationId='',version=detail.value?.version||''){
  returnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null
  ++targetSequence;targetLoading.value=false
  Object.assign(draft,{open:true,title:(currentTitle.value+' · 阅读笔记').slice(0,200),body,mode:'new',target:'',revision:null,version,request:requestId(),questionId,annotationId,error:'',busy:false,uncertain:false,discard:false})
  draft.initial=draft.title+'\n'+body;void nextTick(()=>saveDialog.value?.querySelector<HTMLInputElement>('input')?.focus())
}
function saveAnswer(item:ReadingQuestion){openDraft('## 问题\n\n'+item.question+'\n\n## 助手整理\n\n'+(item.status==='completed'?'':'> 这是一段未完成的回答（'+questionStatusLabel[item.status]+'），请核对后使用。\n\n')+item.text,item.id,'',item.version)}
function saveAnnotation(item:ReadingAnnotation){openDraft('## 原文摘录\n\n> '+item.quote.replace(/\n/g,'\n> ')+'\n\n## 我的理解\n\n', '',item.id)}
function closeDraft(force=false){if(draft.busy)return;if(!force&&(draftChanged.value||draft.uncertain)){draft.discard=true;return}draft.open=false;void nextTick(()=>returnFocus?.isConnected&&returnFocus.focus())}
async function findNotes(){
  const current=++noteSearchSequence;noteOptionsLoading.value=true
  try{const result=await api<MaterialList>('/materials?'+new URLSearchParams({kind:'note',q:noteQuery.value,page:String(noteOptionsPage.value),page_size:'20'}));if(current===noteSearchSequence&&!disposed){noteOptions.value=result.items;noteOptionsTotal.value=result.total}}
  catch(e){if(current===noteSearchSequence)draft.error=workbenchError(e)}finally{if(current===noteSearchSequence)noteOptionsLoading.value=false}
}
async function chooseTarget(){
  const current=++targetSequence;draft.revision=null;draft.error='';if(!draft.target)return
  targetLoading.value=true
  try{const target=await api<MaterialNote>('/materials/'+encodeId(draft.target)+'/note');if(current===targetSequence)draft.revision=target.revision}
  catch(e){if(current===targetSequence)draft.error=workbenchError(e)}finally{if(current===targetSequence)targetLoading.value=false}
}
async function saveDraft(){
  if(!detail.value||draft.busy)return
  if(!draft.body.trim()){draft.error='请先填写要保存的笔记内容。';return}
  if(draft.mode==='new'&&!draft.title.trim()){draft.error='请填写笔记名称。';return}
  if(draft.mode==='append'&&(!draft.target||draft.revision===null)){draft.error='请选择一份笔记，并等待当前修订读取完成。';return}
  draft.busy=true;draft.error='';const current=sequence
  try{
    if(!draft.uncertain)await savePosition()
    const result=await workbenchApi<{material:MaterialItem;revision:number}>(materialPath()+'/notes',{generation:props.generation,request_id:draft.request,version:draft.version,title:draft.title.trim(),body:draft.body,...(draft.mode==='append'?{target_note_id:draft.target,expected_revision:draft.revision}:{}),...(draft.questionId?{question_id:draft.questionId}:{}),...(draft.annotationId?{annotation_id:draft.annotationId}:{})})
    if(current!==sequence||disposed)return
    draft.open=false;panel.value='notes';notice.value='已保存到「'+result.material.title+'」。';emit('saved',result.material)
    const existing=relatedNotes.value.findIndex(item=>item.id===result.material.id);if(existing<0)relatedNotes.value.unshift(result.material);else relatedNotes.value[existing]=result.material
    if(result.material.id===props.materialId){
      try{const updated=await workbenchApi<ReadingDetail>(materialPath()+'/reading');if(current===sequence&&!disposed){detail.value=updated;annotations.value=updated.annotations;selection.value=null;updatePosition({...position})}}
      catch(e){notice.value+=' 原文尚未刷新，请重新打开这份笔记。'+workbenchError(e)}
    }
    await nextTick();returnFocus?.isConnected&&returnFocus.focus()
  }catch(e){if(current===sequence){draft.uncertain=!(e instanceof ApiError)||!e.responseComplete;draft.error=workbenchError(e)+(draft.uncertain?' 保存结果尚未确认，请先点击保存核对原请求，再继续编辑。':'');if(!draft.uncertain)draft.request=requestId()}}finally{if(current===sequence)draft.busy=false}
}
async function exportNote(item:MaterialItem){try{const saved=await exportWorkbenchNote(item.id,item.title);if(saved)notice.value='笔记已导出；导出文件与工作台中的笔记独立保存。'}catch(e){error.value=workbenchError(e)}}
function dialogKey(event:KeyboardEvent){
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeDraft();return}
  if(event.key!=='Tab'||!saveDialog.value||saveDialog.value.querySelector(':popover-open'))return
  const focusable=Array.from(saveDialog.value.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex="0"]')).filter(item=>item.getClientRects().length)
  const first=focusable[0],last=focusable.at(-1)
  if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus()}
}
function panelKey(event:KeyboardEvent){
  if(!compact.value||draft.open)return
  if(sidePanel.value?.querySelector(':popover-open'))return
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();panel.value=null;return}
  if(event.key!=='Tab'||!sidePanel.value)return
  const targets=Array.from(sidePanel.value.querySelectorAll<HTMLElement>('button:not(:disabled):not([tabindex="-1"]),input:not(:disabled),textarea:not(:disabled),a[href],summary,[tabindex="0"]')).filter(item=>item.getClientRects().length)
  if(event.shiftKey&&document.activeElement===targets[0]){event.preventDefault();targets.at(-1)?.focus()}else if(!event.shiftKey&&document.activeElement===targets.at(-1)){event.preventDefault();targets[0]?.focus()}
}
function panelTabKey(event:KeyboardEvent){
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return
  event.preventDefault();panel.value=event.key==='Home'?'ask':event.key==='End'?'notes':panel.value==='ask'?'notes':'ask'
  ;(event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>('button')[panel.value==='ask'?0:1]?.focus()
  if(panel.value==='ask')void refreshAssistant()
}
watch(panel,async(value,old)=>{
  if(!compact.value)return
  if(value&&!old){panelReturnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null;await nextTick();sidePanel.value?.querySelector<HTMLButtonElement>('[aria-selected="true"]')?.focus()}
  else if(!value&&old){await nextTick();if(panelReturnFocus?.isConnected)panelReturnFocus.focus()}
})
watch(scopeSignature,()=>newTopic(false),{flush:'sync'})
watch(()=>[assistant.value?.phase,assistant.value?.instance_id,assistant.value?.knowledge_qa],()=>{
  if(assistant.value?.phase==='ready'&&assistant.value.knowledge_qa){if(scope.value==='knowledge')void loadKnowledgeBases()}
  else{++knowledgeSequence;knowledgeLoading.value=false;knowledgeBases.value=[];knowledgeError.value=''}
})
watch(scope,value=>{if(value==='knowledge'){taskKind.value='question';if(!knowledgeLoading.value)void loadKnowledgeBases()}})
watch(()=>[props.materialId,props.generation],()=>{draft.open=false;void load()})
watch(()=>draft.mode,mode=>{draft.target='';draft.revision=null;if(mode==='append'){noteOptionsPage.value=1;void findNotes()}})
watch(()=>draft.target,()=>{void chooseTarget()})
watch(noteQuery,()=>{noteOptionsPage.value=1;clearTimeout(searchTimer);searchTimer=setTimeout(()=>{void findNotes()},250)})
watch(noteOptionsPage,()=>{void findNotes()})
onMounted(()=>{observer=new ResizeObserver(entries=>{compact.value=(entries[0]?.contentRect.width||1200)<1080});if(root.value)observer.observe(root.value);document.addEventListener('selectionchange',textSelection);void load()})
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(saveTimer);clearTimeout(pollTimer);clearTimeout(statusTimer);clearTimeout(searchTimer);loadingController?.abort();observer?.disconnect();document.removeEventListener('selectionchange',textSelection)})
function source(selected=true):InquirySource|undefined{
  const d=detail.value
  if(!d)return
  const quote=selected?selection.value?.quote:undefined
  const offset=quote&&d.material.kind==='note'?d.body.indexOf(quote):-1
  return {kind:d.material.kind==='note'?'note':'material',title:d.material.title,materialId:d.material.id,
    page:d.material.kind==='document'?(selected&&selection.value?.page||position.page):undefined,version:d.version,
    quote,offset:quote&&offset>=0&&offset===d.body.lastIndexOf(quote)?offset:undefined}
}
function capture(mode:CaptureMode='new'){
  const here=source()
  if(here)captureReading(here,mode)
}
function keepAnswer(item:ReadingQuestion,answer:boolean){
  captureReading({kind:'assistant',title:item.question.slice(0,1000),questionId:item.id,mark:answer?'助手回答':'我的提问',
    quote:answer?item.reviewed_text||item.text:item.question},answer?'evidence':'new',answer?'':item.question,answer?'AI 辅助解释':undefined)
}
function mediaPosition(){return {materialId:props.materialId,source:temporary.value?source(false)??props.revisit:undefined}}
function continueHere(){temporary.value=false;updatePosition({...position})}
defineExpose({flush,capture,mediaPosition})
</script>

<template>
  <section ref="root" class="reading-workspace" :class="{'has-assistant':!!panel,'is-compact':compact}" aria-label="阅读工作区">
    <header class="reading-header" :inert="compact&&panel?true:undefined">
      <button class="icon" :aria-label="returnLabel||'返回学习资料'" :data-tooltip="returnLabel||'返回学习资料'" @click="goBack"><ArrowLeft/></button>
      <div class="reading-title"><h1>{{currentTitle}}</h1><p>{{detail?.material.category_path.join(' / ')||'未分类'}}<span v-if="temporary"> · 临时查阅，原位置不变</span><span v-else-if="positionStatus==='saved'"> · 阅读位置已保存</span><span v-else-if="positionStatus==='saving'"> · 正在保存位置</span><span v-else-if="positionStatus==='pending'"> · 等待保存</span></p></div>
      <div class="reading-header-actions"><button v-if="temporary&&detail" @click="continueHere">从这里继续阅读</button><button v-if="inquiryReady&&detail" aria-label="从资料记问题" @click="capture()"><CircleHelp/><span>记问题</span></button><button v-if="inquiryReady&&detail" aria-label="给这份资料留话" title="留给下次" @click="capture('note')"><MessageSquareText/><span>留话</span></button><button v-if="detail?.material.kind==='note'" data-tooltip="导出这份笔记" @click="exportNote(detail.material)"><Download/><span>导出</span></button><button :class="{active:panel==='notes'}" :aria-pressed="panel==='notes'" @click="openPanel('notes')"><PenLine/><span>笔记</span></button><button :class="{active:panel==='ask'}" :aria-pressed="panel==='ask'" @click="openPanel('ask')"><MessageCircle/><span>阅读助手</span></button></div>
    </header>
    <div v-if="error||positionError" class="workbench-feedback error" role="alert"><span>{{error||positionError}}</span><button v-if="positionError" @click="savePosition().catch(()=>{})">重新保存</button><button v-else class="icon" aria-label="关闭提示" @click="error=''"><X/></button></div>
    <div v-if="notice" class="workbench-feedback" role="status"><span>{{notice}}</span><button class="icon" aria-label="关闭提示" @click="notice=''"><X/></button></div>
    <div v-if="loading" class="workbench-empty"><LoaderCircle class="spin"/><h2>正在打开资料</h2><p>原文、阅读位置和笔记从本机读取。</p></div>
    <div v-else-if="!detail" class="workbench-empty"><FileText/><h2>资料尚未打开</h2><button @click="load">重新打开</button></div>
    <div v-else class="reading-layout">
      <div class="reading-main" :inert="compact&&panel?true:undefined">
        <div v-if="selection" class="reading-selection" role="status"><Highlighter/><span>已选择 {{selection.quote.length}} 字<span v-if="detail.material.kind==='document'"> · 第 {{selection.page}} 页</span></span><button v-if="inquiryReady" @click="capture()">记问题</button><button v-if="inquiryReady" @click="capture('evidence')">补到已有问题</button><button @click="explainSelection">解释选段</button><button :disabled="busy" @click="annotate">保存摘录</button><button class="icon" aria-label="取消选中范围" @click="clearSelection"><X/></button></div>
        <PdfReader v-if="detail.original_url&&detail.material.kind==='document'" ref="pdf" :url="detail.original_url" :title="detail.material.title" :initial-state="detail.state" :initial-quote="allowLocation?initialSourceQuote:undefined" @state="updatePosition" @selection="changeSelection" @availability="hasPageText=$event"/>
        <article v-else ref="noteScroll" class="reading-note-scroll" tabindex="0" aria-label="笔记原文" @scroll.passive="noteScrolled">
          <div class="reading-note-heading"><span>{{noteRaw?'标记原文':'笔记正文'}}</span><div v-if="detail.material.format!=='text'" class="note-view-switch" role="group" aria-label="笔记显示方式"><button :aria-pressed="!noteRaw" :class="{active:!noteRaw}" @click="setNoteRaw(false)">预览</button><button :aria-pressed="noteRaw" :class="{active:noteRaw}" @click="setNoteRaw(true)">标记原文</button></div><small>修订 {{detail.note_revision??'—'}}</small></div>
          <div v-if="detail.material.format==='text'||noteRaw" ref="noteBody" class="reading-note-body reading-plain-text">{{detail.body}}</div><div v-else ref="noteBody" class="workbench-markdown reading-note-body" @click="openMaterialLink" v-html="renderMaterialMarkdown(detail.body)"/>
          <p v-if="!detail.body.trim()" class="muted">这份笔记还没有正文。</p>
          <section v-if="sourceLinks.length" class="note-source-links" aria-label="笔记来源">
            <h2>笔记来源 <span>{{sourceLinks.length}}</span></h2><p>摘录按整理时保留；打开来源资料时显示当前版本。</p>
            <details v-for="(link,index) in sourceLinks" :key="index">
              <summary><Library v-if="link.scope==='knowledge'"/><FileText v-else/><span>{{link.scope==='knowledge'?'知识库问答':link.title||'来源资料'}}<small>{{link.scope==='knowledge'?'关联阅读：'+link.title:link.system==='LearnDesk'?'本机资料':'外部学习资料'}}{{link.page?(link.book_id&&link.location_unit!=='page'?' · 章节位置 '+link.page:' · 第 '+link.page+' 页'):''}}</small></span></summary>
              <div class="note-source-content"><button v-if="link.system==='LearnDesk'&&link.book_id&&!link.sources.length" @click="openBookSource(link.book_id,link.page,link.offset??null,link.version)">打开来源书籍 <ArrowUpRight/></button><button v-else-if="link.system==='LearnDesk'&&link.material_id" @click="openMaterial(link.material_id)">{{link.scope==='knowledge'?'打开关联阅读资料':'打开来源资料'}} <ArrowUpRight/></button><blockquote v-if="link.quote">{{link.quote}}</blockquote><div v-for="source in link.sources" :key="source.id"><strong>{{source.title}}</strong><small>{{source.kind==='knowledge'?'知识库检索片段':source.page?(source.location_unit==='page'?'第 '+source.page+' 页':'章节位置 '+source.page):'资料片段'}}</small><blockquote>{{source.quote}}</blockquote><button v-if="link.system==='LearnDesk'&&link.book_id&&source.page" @click="openBookSource(link.book_id,source.page,source.offset??null,source.version||link.version)">打开这段原文 <ArrowUpRight/></button></div><p v-if="!link.quote&&!link.sources.length">{{link.scope==='knowledge'?'这次知识库问答没有返回来源片段；关联阅读资料不作为回答依据。':'这份笔记保留了来源关联；打开资料时显示当前版本，请结合整理时的内容核对。'}}</p></div>
            </details>
          </section>
        </article>
      </div>
      <button v-if="panel&&compact" class="reading-panel-backdrop" aria-label="收起侧栏，返回原文" @click="panel=null"/>
      <aside v-if="panel" ref="sidePanel" class="reading-assistant" :role="compact?'dialog':undefined" :aria-modal="compact?true:undefined" aria-label="阅读助手与关联笔记" @keydown="panelKey">
        <header class="reading-side-header"><div role="tablist" aria-label="阅读工具" @keydown="panelTabKey"><button role="tab" :tabindex="panel==='ask'?0:-1" :aria-selected="panel==='ask'" :class="{active:panel==='ask'}" @click="panel='ask';refreshAssistant()">问答</button><button role="tab" :tabindex="panel==='notes'?0:-1" :aria-selected="panel==='notes'" :class="{active:panel==='notes'}" @click="panel='notes'">笔记</button></div><button class="icon" aria-label="收起侧栏" data-tooltip="收起侧栏" @click="panel=null"><PanelRightClose/></button></header>
        <template v-if="panel==='ask'">
          <div class="assistant-status" role="status"><span class="assistant-dot" :class="{ready:assistant?.phase==='ready'}"/><span>{{assistantLabel}}</span><button class="icon" aria-label="刷新助手状态" data-tooltip="刷新状态" :disabled="assistantBusy" @click="refreshAssistant"><RefreshCw/></button></div>
          <div v-if="!assistant||assistant.phase!=='ready'" class="assistant-connection"><p>{{assistant?.message||'需要提问时再启用助手，原文阅读和笔记保存始终可用。'}}</p><button class="primary" :disabled="assistantBusy||assistant?.phase==='starting'||assistant?.phase==='stopping'" @click="connect"><LoaderCircle v-if="assistantBusy" class="spin"/><PanelRightOpen v-else/>{{assistantBusy?'正在连接…':'启用阅读助手'}}</button></div>
          <div v-if="assistantError" class="assistant-inline-error" role="alert">{{assistantError}}</div>
          <div v-if="assistant?.phase==='ready'" class="assistant-model"><span>{{assistant.model.name||'尚未配置模型'}}</span><span>{{assistant.model.location==='local'?'本机处理':assistant.model.location==='external'?'外部模型':'需要配置'}}</span></div>
          <div v-if="assistant?.consent_required" class="assistant-consent"><strong>确认在线发送</strong><p>服务：{{onlineAddress}}。提问、{{scopeHint}}及必要对话会发送给「{{assistant.model.name}}」。较长内容可能分段处理，产生多次调用及费用；正式笔记仍保存在本机。</p><button :disabled="assistantBusy" @click="consent">确认发送范围</button></div>
          <div ref="askScroll" class="reading-conversation" aria-label="当前资料的问答记录">
            <div v-if="!questions.length" class="assistant-intro"><BookOpen/><h2>把不理解的地方，问清楚</h2><p>选择当前资料或一段选文，再提问、核对来源，把理解保存为笔记。</p><small>回答可能有误，请结合来源摘录核对。</small></div>
            <button v-if="questions.length>8&&!historyExpanded" class="conversation-more" @click="historyExpanded=true">查看更早的 {{questions.length-8}} 条问答</button>
            <button v-else-if="hasOlder" class="conversation-more" :disabled="olderLoading" :aria-busy="olderLoading" @click="loadOlderQuestions"><LoaderCircle v-if="olderLoading" class="spin"/>{{olderLoading?'正在加载更早问答…':olderError?'重新加载更早问答':'加载更早问答'}}</button>
            <p v-if="olderError" class="assistant-inline-error" role="alert">{{olderError}}</p>
            <article v-for="item in visibleQuestions" :key="item.id" class="reading-turn" :class="{'is-continuing':parentQuestionId===item.id}">
              <div class="reading-question"><p>{{item.question}}</p><small>{{questionScopeLabel(item)}} · {{workbenchTime(item.created_at)}}<span v-if="item.parent_question_id"> · 追问</span><span v-if="item.version!==detail.version"> · 旧版本</span></small><details v-if="item.selection"><summary>查看当时选文</summary><blockquote>{{item.selection}}</blockquote></details></div>
              <div class="reading-answer">
                <div class="answer-status" role="status"><LoaderCircle v-if="questionPending(item)" class="spin"/><span>{{questionStatusLabel[item.status]}}</span><button v-if="questionPending(item)" @click="cancelQuestion(item)"><Square/>停止</button></div>
                <div v-if="item.text" class="workbench-markdown" @click="openMaterialLink" v-html="renderMaterialMarkdown(item.text)"/><p v-if="item.error" class="assistant-inline-error">{{item.error}}</p>
                <div v-if="item.sources.length" class="reading-sources"><span>本次检索片段，请结合原文核对</span>
                  <details v-for="source in item.sources" :key="source.id" class="reading-source-row">
                    <summary><Library v-if="source.kind==='knowledge'"/><FileText v-else/><span>{{source.title}}<small>{{source.kind==='knowledge'?(source.book_id?'书籍 · 位置 '+source.page:source.page?'资料 · 第 '+source.page+' 页':'知识库片段'):source.page?'第 '+source.page+' 页':'资料片段'}}</small></span><span class="source-action">查看摘录</span></summary>
                    <div><blockquote>{{source.quote||'未返回可显示的摘录。'}}</blockquote><button v-if="inquiryReady&&source.quote" @click="keepCitation(source)">引用为证据</button><button v-if="source.kind!=='knowledge'||source.knowledge_base_id==='learndesk:learning:v1'" @click="jumpSource(source)">定位原文 <ArrowUpRight/></button><p v-else class="source-location-note">此处保留检索时的片段，不将未知位置标作原文页码。</p></div>
                  </details>
                </div>
                <div class="answer-actions"><button v-if="inquiryReady&&!item.quiz_batch_id" class="answer-save" @click="keepAnswer(item,false)">记为个人问题</button><button v-if="inquiryReady&&item.text&&!questionPending(item)&&!item.quiz_batch_id" class="answer-save" @click="keepAnswer(item,true)">将回答补到问题</button><button v-if="canResume(item)" class="answer-save" :disabled="busy||!!pending.length||assistant?.phase!=='ready'||assistant?.consent_required" @click="ask(item)">继续未完成部分</button><button v-if="item.status==='interrupted'" class="answer-save" @click="refreshQuestion(item)">重新读取进度</button><button v-if="!questionPending(item)&&item.status!=='completed'" class="answer-save" @click="editQuestion(item)">重新编辑问题</button><button v-if="item.quiz_batch_id" class="answer-save" @click="emit('open-batch',item.quiz_batch_id)">前往校对草稿</button><button v-if="item.text&&!questionPending(item)&&!item.quiz_batch_id" class="answer-save" @click="saveAnswer(item)"><PenLine/>保存为笔记</button><button v-if="item.status==='completed'&&!item.quiz_batch_id&&assistant?.multi_turn&&item.version===detail.version" class="answer-save" :disabled="busy||!!pending.length||knowledgeLoading" :aria-pressed="parentQuestionId===item.id" @click="continueQuestion(item)"><MessageCircle/>{{parentQuestionId===item.id?'正在延续':'继续追问'}}</button></div>
              </div>
            </article>
            <div v-if="pollError" class="assistant-inline-error" role="alert">{{pollError}}<button @click="pollQuestions">恢复接收</button></div>
          </div>
          <form class="reading-composer" @submit.prevent="ask()">
            <div class="answer-actions" v-if="scope!=='knowledge'"><button type="button" :class="{active:taskKind==='question'}" @click="taskKind='question'">问答</button><button type="button" :class="{active:taskKind==='summary'}" @click="taskKind='summary';scope='chapter'">总结本页</button><button type="button" :class="{active:taskKind==='outline'}" @click="taskKind='outline';scope='chapter'">整理提纲</button><button type="button" :class="{active:taskKind==='quiz'}" @click="taskKind='quiz';scope=selection?'selection':'chapter'">生成复习题</button></div>
            <div v-if="taskKind==='quiz'" class="answer-actions"><label>题型 <AppSelect v-model="quizType" label="题型" :options="[{value:'short_answer',label:'简答'},{value:'single_choice',label:'单选'},{value:'multiple_choice',label:'多选'},{value:'true_false',label:'判断'}]"/></label><label>题数 <AppSelect v-model="quizCount" label="题数" :options="[{value:5,label:'5 道'},{value:10,label:'10 道'}]"/></label><small>生成后需校对并确认入库。</small></div>
            <div class="composer-scope"><AppSelect v-model="scope" :options="scopeOptions" label="提问范围" :disabled="busy||!!pending.length"/><AppSelect v-if="scope==='knowledge'" v-model="knowledgeBaseId" :options="knowledgeOptions" label="选择知识库" :placeholder="knowledgeLoading?'正在读取知识库…':'选择一个知识库'" searchable search-placeholder="搜索知识库" :disabled="busy||!!pending.length||knowledgeLoading||!assistant?.knowledge_qa"/><span v-else-if="scope==='selection'&&selection">{{selection.quote.length}} 字</span></div>
            <div v-if="scope==='knowledge'" class="knowledge-state" :aria-busy="knowledgeLoading"><p>{{knowledgeError||selectedKnowledge?.reason||'只检索已保存的学习资料和学习书籍；原创正文、助手生成笔记不作为检索依据。'}}</p><button v-if="knowledgeError||!knowledgeBases.length" type="button" :disabled="knowledgeLoading" @click="loadKnowledgeBases">刷新知识库</button></div>
            <p class="composer-range">{{scopeHint}}</p>
            <div class="composer-topic"><span>{{assistant?.multi_turn?(parentQuestion?'延续当前对话 · 最多带入最近 4 轮':'新话题 · 不带入其他问答'):'当前助手按单次问题回答'}}<small v-if="parentQuestion">接续：{{parentQuestion.question}}</small></span><button v-if="assistant?.multi_turn" type="button" :disabled="busy||!parentQuestionId" @click="newTopic()">新话题</button></div>
            <select v-if="taskKind==='question'&&!questionInput" aria-label="选择思考方向" @change="questionInput=($event.target as HTMLSelectElement).value"><option value="">选择思考方向</option><option v-for="(text,key) in studyPrompts" :key="key" :value="text">{{key}}</option></select>
            <textarea v-if="taskKind==='question'" ref="questionEditor" v-model="questionInput" name="reading-question" autocomplete="off" :placeholder="parentQuestion?'围绕所选范围继续追问…':'围绕所选范围，你想弄懂什么？（最多400字）'" aria-label="问题内容" rows="3" maxlength="400" :disabled="busy" @keydown.ctrl.enter.prevent="ask()"/>
            <div class="composer-actions"><button v-if="questionInput.trim()&&taskKind==='question'" type="button" :disabled="busy" @click="questionInput=''">清空</button><small>{{pending.length?'正在回答，可先继续阅读':'理解由你判断，保存前请核对'}}</small><button class="primary" :disabled="busy||(taskKind==='question'&&!questionInput.trim())||!canAsk" :aria-label="taskKind==='question'?'发送提问':'开始生成'"><Send/>{{taskKind==='question'?'发送':'开始生成'}}</button></div>
          </form>
        </template>
        <template v-else>
          <div class="reading-notes-actions"><span>{{relatedNotes.length}} 篇关联笔记</span><button @click="openDraft()"><Plus/>新建笔记</button></div>
          <div class="reading-notes-scroll"><InquiryReminder v-if="inquiryReady" :source="source(false)"/><ReadingLinks :material-id="materialId"/><p class="reading-notes-guide">把原文摘录、助手解释和自己的理解整理在一起。保存后会关联到这份资料。</p><article v-for="item in relatedNotes" :key="item.id" class="related-note"><button @click="openMaterial(item.id)"><FileText/><span><strong>{{item.title}}</strong><small>{{workbenchTime(item.updated_at)}}</small></span><ArrowUpRight/></button><button class="icon" :aria-label="'导出'+item.title" data-tooltip="导出笔记" @click="exportNote(item)"><Download/></button></article><section class="reading-excerpts"><h2>原文摘录 <span>{{annotations.length}}</span></h2><p v-if="!annotations.length" class="muted">在原文中选中文字，即可保存摘录。</p><article v-for="item in annotations" :key="item.id"><blockquote>{{item.quote}}</blockquote><p v-if="item.body">{{item.body}}</p><div><button @click="jumpSource({id:item.id,material_id:item.material_id,version:item.version,title:currentTitle,page:item.page,quote:item.quote})">{{detail.material.kind==='document'?'第 '+item.page+' 页':'查看原文'}}</button><button @click="saveAnnotation(item)">整理成笔记 <ArrowUpRight/></button></div></article></section></div>
        </template>
      </aside>
    </div>
    <Teleport to="body"><div v-if="draft.open" class="modal-backdrop workbench-modal-backdrop" @keydown="dialogKey"><section ref="saveDialog" class="modal workbench-note-modal" role="dialog" aria-modal="true" aria-label="整理阅读笔记"><header><div><h2>整理阅读笔记</h2><p>编辑后保存，来源会一并保留。</p></div><button class="icon" aria-label="关闭笔记编辑" :disabled="draft.busy" @click="closeDraft()"><X/></button></header><div class="workbench-modal-body"><div class="workbench-segmented" role="group" aria-label="笔记保存方式"><button :class="{active:draft.mode==='new'}" :aria-pressed="draft.mode==='new'" :disabled="draft.busy||draft.uncertain" @click="draft.mode='new'">新建笔记</button><button :class="{active:draft.mode==='append'}" :aria-pressed="draft.mode==='append'" :disabled="draft.busy||draft.uncertain" @click="draft.mode='append'">追加到已有笔记</button></div><label v-if="draft.mode==='new'" class="workbench-field">笔记名称<input v-model="draft.title" maxlength="200" :disabled="draft.busy||draft.uncertain"/></label><div v-else class="note-target-picker"><label class="workbench-field">查找目标笔记<input v-model="noteQuery" placeholder="输入笔记名称或内容" :disabled="draft.busy||draft.uncertain"/></label><AppSelect v-model="draft.target" :options="notesForSelect" label="选择目标笔记" :disabled="draft.busy||draft.uncertain||noteOptionsLoading" placeholder="选择要追加的笔记"/><div class="note-target-pagination"><span>{{noteOptionsLoading?'正在查找…':noteOptionsTotal+' 篇笔记'}}<span v-if="targetLoading"> · 正在读取修订</span><span v-else-if="draft.revision!==null"> · 修订 {{draft.revision}}</span></span><button :disabled="noteOptionsPage<=1||noteOptionsLoading" @click="noteOptionsPage--">上一页</button><button :disabled="noteOptionsPage*20>=noteOptionsTotal||noteOptionsLoading" @click="noteOptionsPage++">下一页</button></div><p v-if="selectedNote" class="muted">将追加到「{{selectedNote.title}}」末尾，不覆盖原正文。</p></div><label class="workbench-field">笔记正文<textarea v-model="draft.body" rows="12" :disabled="draft.busy||draft.uncertain" placeholder="写下你真正理解的内容…"/></label><details class="workbench-note-preview"><summary>预览排版</summary><div class="workbench-markdown" @click="openMaterialLink" v-html="renderMaterialMarkdown(draft.body)"/></details><p class="workbench-source-note"><FileText/>{{draftSourceLabel}}<span v-if="draft.version!==detail?.version">（保存时的旧版本）</span></p><div v-if="draft.error" class="assistant-inline-error" role="alert">{{draft.error}}<button v-if="draft.mode==='append'&&!draft.uncertain" :disabled="draft.busy||targetLoading" @click="chooseTarget">重新读取目标修订</button></div><div v-if="draft.discard" class="workbench-discard"><p>{{draft.uncertain?'上次保存结果尚未确认。关闭后请先核对笔记列表，避免重复保存。':'关闭会放弃尚未保存的这份草稿。'}}</p><button @click="draft.discard=false">继续编辑</button><button @click="closeDraft(true)">放弃草稿</button></div></div><footer><button :disabled="draft.busy" @click="closeDraft()">取消</button><button class="primary" :disabled="draft.busy||targetLoading" @click="saveDraft"><LoaderCircle v-if="draft.busy" class="spin"/><Check v-else/>{{draft.busy?'正在保存…':'保存笔记'}}</button></footer></section></div></Teleport>
  </section>
</template>
