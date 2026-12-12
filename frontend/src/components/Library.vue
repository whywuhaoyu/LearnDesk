<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {sourceLabel} from '../types'
import {computed,onMounted,ref,watch,nextTick,type UnwrapNestedRefs} from 'vue'
import {Plus,Search,BookOpen,Archive,PenLine,Trash2,LoaderCircle,ShieldCheck,Copy,ChevronLeft,ChevronRight,MoreHorizontal,FolderInput,RotateCcw} from 'lucide-vue-next'
import type {Desk} from '../desk'
import {api} from '../api'
import {blankQuestion,copy,kinds,type Question} from '../types'
import QuestionEditor from './QuestionEditor.vue'
const props=defineProps<{d:UnwrapNestedRefs<Desk>;bankPickerOpen:boolean}>(),{d}=props
const emit=defineEmits<{imports:[]}>()
const editor=ref<InstanceType<typeof QuestionEditor>>()
const menu=ref(false),serial=ref(0),showList=ref(true)
const compact=window.matchMedia('(max-width:850px)')
const dirty=computed(()=>!!editor.value?.changed)
async function allow(){
  if(!dirty.value)return true
  return !!await d.ask('题目尚未保存','切换后将放弃这道题的未保存内容。','放弃编辑')
}
function viewQuestion(row?:Question){
  editing.value=row?copy(row):null;serial.value++
  menu.value=false
  if(compact.matches&&row)showList.value=false
}
async function open(row:Question){
  if(editing.value?.id===row.id&&editing.value?.id)return
  if(!await allow())return
  viewQuestion(row)
}
function reset(){
  if(!editing.value)return
  if(!editing.value.id){
    viewQuestion(pageRows.value[0]);showList.value=true
  }else viewQuestion(d.questions.find(v=>v.id===editing.value?.id))
}
async function switchBank(id:string){
  if(!await allow())return
  await d.switchBank(id);viewQuestion(pageRows.value[0]);showList.value=true
}
async function duplicate(){
  if(!editing.value||!await allow())return
  viewQuestion({...copy(editing.value),id:'',number:'',source_id:'',version:0,archived:false})
}
defineExpose({dirty})
const search=ref(''),chapter=ref(''),kind=ref(''),archived=ref(false),editing=ref<Question|null>(null)
const availableKinds=computed(()=>{const present=new Set(d.questions.filter(q=>q.archived===archived.value).map(q=>q.question_type));return Object.fromEntries(Object.entries(kinds).filter(([key])=>present.has(key as Question['question_type'])))})
watch(availableKinds,values=>{if(kind.value&&!Object.hasOwn(values,kind.value))kind.value=''})
const rows=computed(()=>d.questions.filter(q=>q.archived===archived.value&&(!chapter.value||q.chapter===chapter.value)&&(!kind.value||q.question_type===kind.value)&&(!search.value||[q.title,q.number,...q.tags].join(' ').includes(search.value))))
const chapterCounts=computed(()=>{const counts:Record<string,number>=Object.create(null);for(const q of d.questions){if(q.archived===archived.value)counts[q.chapter]=(counts[q.chapter]||0)+1}return counts})
const totalCount=computed(()=>Object.values(chapterCounts.value).reduce((sum,count)=>sum+count,0))
const page=ref(1),pageCount=computed(()=>Math.max(1,Math.ceil(rows.value.length/100))),pageRows=computed(()=>rows.value.slice((page.value-1)*100,page.value*100))
const tableScroll=ref<HTMLElement|null>(null)
watch(page,()=>{if(tableScroll.value)tableScroll.value.scrollTop=0},{flush:'post'})
watch(pageCount,value=>{page.value=Math.min(page.value,value)})
interface DeletePreview {bank_id:string;title:string;generation:string;state_token:string;can_delete:boolean;reason:string;questions:number;attempts:number;drafts:number;review_rounds:number;exam_rounds:number;teacher_rounds:number;teacher_items:number;teacher_attempts:number;import_candidates:number;jobs:number}
interface DeleteStatus {phase:string;message:string;completed_bytes:number;total_bytes:number}
const deletion=ref<DeleteStatus|null>(null),deletingTitle=ref(''),deleteSeconds=ref(0)
const deletePercent=computed(()=>deletion.value?.total_bytes?Math.min(100,Math.floor(deletion.value.completed_bytes/deletion.value.total_bytes*100)):0)
const sizeLabel=(bytes:number)=>(bytes/1024/1024).toFixed(0)+' MB'
watch([search,chapter,kind,archived,()=>d.bankId],()=>{page.value=1})
watch(()=>d.bankId,()=>{chapter.value='';kind.value='';editing.value=null})
async function createBank(){if(!await allow())return;const title=await d.ask('新增题库','填写这个题库的名称。','创建题库',false,true);if(typeof title!=='string'||!title.trim())return;const bank=await api('/banks',{generation:d.generation,title,category_id:null});await d.refreshBankMetadata();await d.switchBank(bank.id);chapter.value='';editing.value=null;menu.value=false;showList.value=true}
async function save(question:Question){
  const first=!d.questions.some(q=>!q.archived)&&!d.session.queue.length
  const saved=await api<Question>('/questions',{generation:d.generation,question})
  await Promise.all([d.loadBank(true),d.refreshBankMetadata()])
  if(first&&!question.archived)await d.buildQueue()
  viewQuestion(question.archived===archived.value?d.questions.find(v=>v.id===saved.id)||saved:pageRows.value[0])
  d.notify('题目已保存')
}
async function archive(question:Question){if(!await allow())return;if(!await d.ask(question.archived?'恢复题目':'归档题目',question.archived?'恢复后可在新一轮练习中选择。':'归档后不再进入新练习，作答历史仍保留。',question.archived?'恢复':'归档'))return;await save({...copy(question),archived:!question.archived})}
async function deleteBank(){
  if(!await allow())return
  await d.teacher.pauseAndFlush();await d.reviewFlush();await d.flush();await d.saveSession()
  const preview=await api<DeletePreview>('/banks/'+encodeURIComponent(d.bankId)+'/delete-preview')
  if(!preview.can_delete){d.notify(preview.reason);return}
  const impact=`题库「${preview.title}」将删除 ${preview.questions} 道题、${preview.attempts} 次作答、${preview.drafts} 份草稿、${preview.review_rounds} 个复习轮次、${preview.exam_rounds} 场考试、${preview.teacher_rounds} 个教师轮次（${preview.teacher_items} 个问题、${preview.teacher_attempts} 次回答）、${preview.import_candidates} 道导入候选及 ${preview.jobs} 个关联任务。删除前会创建包含全部题库与附件的本机完整备份，资料较多时需要等待，页面将显示备份进度。原始 PDF 和共享附件保留。`
  if(!await d.ask('确认删除题库',impact,'继续核对',true))return
  const typed=await d.ask('再次确认题库名称','请完整输入「'+preview.title+'」确认删除。此操作会清除该题库的练习记录，之后可从本机完整备份恢复。','备份并删除',true,true)
  if(typed===null)return
  if(typed!==preview.title){d.notify('题库名称不一致，未删除任何数据。');return}
  deletingTitle.value=preview.title;deleteSeconds.value=0
  deletion.value={phase:'checking',message:'正在核对题库记录',completed_bytes:0,total_bytes:0}
  const started=Date.now();let polling=false,active=true
  const progressTimer=setInterval(()=>{
    deleteSeconds.value=Math.floor((Date.now()-started)/1000)
    if(polling)return
    polling=true
    void api<DeleteStatus>('/banks/'+encodeURIComponent(preview.bank_id)+'/delete-status')
      .then(value=>{if(active&&value.phase!=='idle')deletion.value=value})
      .catch(()=>{if(active&&deletion.value)deletion.value.message='进度连接暂不可用，正在等待删除结果，请勿重复操作'})
      .finally(()=>{polling=false})
  },800)
  try{
    const result=await api<{backup:{name:string};journal_warning:string}>('/banks/'+encodeURIComponent(preview.bank_id)+'/delete',{generation:preview.generation,confirmation_title:typed,state_token:preview.state_token})
    if(deletion.value)deletion.value.message='删除已完成，正在刷新题库'
    await d.init();chapter.value='';editing.value=null
    d.notify(`题库已删除，本机完整备份：${result.backup.name}${result.journal_warning?'；'+result.journal_warning:''}`)
  }finally{active=false;clearInterval(progressTimer);deletion.value=null}
}
onMounted(()=>{if(pageRows.value.length){editing.value=copy(pageRows.value[0])}})
function selectFirst(){
  if(!dirty.value&&editing.value?.id&&!pageRows.value.some(row=>row.id===editing.value?.id))editing.value=pageRows.value[0]?copy(pageRows.value[0]):null
  else if(!editing.value&&pageRows.value[0])editing.value=copy(pageRows.value[0])
}
watch([search,chapter,kind,archived,page],()=>nextTick(selectFirst))
</script>

<template>
  <div class="question-library" :class="{listOnly:showList||!editing}">
    <section class="ui catalogue">
      <header class="stack">
        <div class="row">
          <select v-if="d.banks.length" aria-label="选择题库" :value="d.bankId" @change="d.run(()=>switchBank(($event.target as HTMLSelectElement).value))">
            <option v-for="b in d.banks" :value="b.id" :key="b.id">{{b.title}}（{{b.count}}）</option>
          </select>
          <button class="plain" v-else @click="d.run(createBank)"><Plus/>新建题库</button>
          <button class="primary new-question" v-if="d.bankId" @click="d.run(()=>open(blankQuestion(d.bankId)))"><Plus/>新增题目</button>
          <button class="compact" aria-label="题库操作" @click="menu=!menu"><MoreHorizontal/></button>
        </div>
        <div class="bank-options stack" v-if="menu" @keydown.esc="menu=false">
          <button class="plain" @click="d.run(createBank)"><Plus/>新建题库</button>
          <button class="plain" @click="emit('imports')"><FolderInput/>导入题目</button>
          <button class="plain" :disabled="!d.bankId" @click="archived=!archived;menu=false"><Archive/>{{archived?'查看在用题目':'查看归档题目'}}</button>
          <button class="plain error-text" :disabled="!d.bankId" @click="menu=false;d.run(deleteBank)"><Trash2/>删除题库</button>
          <button class="plain" @click="menu=false">关闭</button>
        </div>
        <label v-if="d.bankId" class="row bank-query"><Search/><input v-model="search" placeholder="搜索题干、题号或标签" aria-label="搜索题库"/></label>
        <div v-if="d.bankId" class="row selectors">
          <select v-model="chapter" aria-label="筛选章节"><option value="">全部章节</option><option v-for="(n,key) in chapterCounts" :key="key" :value="key">{{key}}（{{n}}）</option></select>
          <select v-model="kind" aria-label="筛选题型"><option value="">全部题型</option><option v-for="(v,k) in availableKinds" :key="k" :value="k">{{v}}</option></select>
        </div>
      </header>
      <div v-if="archived" class="row between muted stash">正在查看归档题目<button class="link" @click="archived=false">返回</button></div>
      <div ref="tableScroll" class="question-list">
        <template v-for="(q,j) in pageRows" :key="q.id">
          <header v-if="!j||pageRows[j-1].chapter!==q.chapter" class="row between"><span class="clip">{{q.chapter}}</span><span>{{chapterCounts[q.chapter]}}</span></header>
          <button class="row question-tile" :class="{current:q.id===editing?.id}" @click="d.run(()=>open(q))">
            <span class="row"><small>{{kinds[q.question_type]}}</small><span class="grow clip">{{q.number||'第 '+((page-1)*100+j+1)+' 题'}}</span><small>{{d.status(q.id)}}</small></span>
            <span class="summary">{{q.title}}</span>
          </button>
        </template>
        <p class="nothing muted" v-if="!rows.length&&d.bankId">{{totalCount?'没有匹配的题目':archived?'还没有归档题目':'题目列表为空'}}</p>
      </div>
      <footer v-if="pageCount>1" class="row between">
        <button class="compact" :disabled="page<=1" aria-label="上一页" @click="page--"><ChevronLeft/></button>
        <small>{{page}} / {{pageCount}} 页</small>
        <button class="compact" :disabled="page===pageCount" aria-label="下一页" @click="page++"><ChevronRight/></button>
      </footer>
      <button class="link add" v-if="d.bankId" @click="d.run(createBank)"><Plus/>新建题库</button>
    </section>
    <main class="questions-form" v-if="editing">
      <header class="ui row heading">
        <button class="compact directory-back" aria-label="题目列表" @click="showList=true"><ChevronLeft/></button>
        <h2 class="clip">{{editing.id?(editing.number?'题号 '+editing.number:'编辑题目'):'新增题目'}}</h2>
        <small v-if="editing.id">第 {{editing.version}} 版</small><div class="grow"/>
        <button v-if="editing.id" class="plain" @click="d.run(duplicate)"><Copy/>复制题目</button>
        <button v-if="editing.id" class="plain" @click="d.run(()=>archive(editing!))"><Archive/>{{editing.archived?'恢复':'归档'}}</button>
      </header>
      <QuestionEditor ref="editor" :key="serial+'-'+editing.id" inline :question="editing" :disabled="d.busy"
        @cancel="reset" @save="question=>d.run(()=>save(question))"/>
    </main>
    <div v-else class="ui blank">
      <BookOpen/><h2>{{d.bankId?'为这套题库添加题目':'开始整理自己的题库'}}</h2>
      <p>{{d.bankId?'可以逐题填写，也可以从文件批量导入。':'创建一个空题库，再按章节添加练习。'}}</p>
      <div class="row wrap">
        <button v-if="d.bankId" class="primary" @click="d.run(()=>open(blankQuestion(d.bankId)))">手动录入</button>
        <button v-else class="primary" @click="d.run(createBank)">创建第一套题库</button>
        <button @click="emit('imports')">从文件导入</button>
      </div>
    </div>
  </div>
<Teleport to="body"><div v-if="deletion" class="modal-backdrop deletion-progress"><section class="modal" role="dialog" aria-modal="true" aria-label="题库删除进度"><header><h2>备份并删除题库</h2></header><div class="pad"><p class="deleting-title">{{deletingTitle}}</p><p class="deletion-phase" role="status"><LoaderCircle/>{{deletion.message}}</p><progress v-if="deletion.total_bytes" :value="deletion.completed_bytes" :max="deletion.total_bytes" :aria-label="'备份进度 '+deletePercent+'%'"/><progress v-else aria-label="正在准备备份"/><div class="deletion-count"><span>{{deletion.total_bytes?sizeLabel(deletion.completed_bytes)+' / '+sizeLabel(deletion.total_bytes):'正在准备'}}</span><span>{{deletePercent}}% · 已用 {{deleteSeconds}} 秒</span></div><p class="deletion-help"><ShieldCheck/>本机完整备份成功后才会删除。资料较多时需要等待，完成后会自动返回题库。</p></div></section></div></Teleport>
</template>

<style scoped>
.question-library{flex:1;min-height:0;display:flex;overflow:hidden;background:var(--ui-page);--space:clamp(23px,2.55vw,46px)}
.catalogue{width:clamp(314px,29vw,430px);display:flex;flex-direction:column;border-right:1px solid var(--ui-line);min-height:0;overflow:hidden}
.catalogue>header{padding:19px 17px 15px;position:relative;gap:12px;border-bottom:1px solid var(--ui-line)}
.catalogue>header .row{gap:7px}
.catalogue .new-question{padding-inline:9px}
.catalogue .bank-query{position:relative}
.catalogue .bank-query input{padding-left:33px;background:var(--ui-surface);border-color:transparent}
.bank-query svg{position:absolute;left:10px;color:var(--ui-muted)}
.catalogue .selectors select{font-size:13px;flex:1;padding:5px 8px}
.catalogue .bank-options{position:absolute;right:14px;top:58px;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:8px;padding:7px;gap:3px;box-shadow:0 8px 26px #12254520;z-index:9}
.catalogue .bank-options button{justify-content:flex-start}
.catalogue .question-list{flex:1;min-height:0;overflow:auto}
.question-list header{background:var(--ui-surface);padding:9px 20px;font-size:13px;font-weight:600;position:sticky;top:0}
.question-list button.question-tile{width:100%;border-radius:0;align-items:stretch;display:flex;flex-direction:column;border:none;border-bottom:1px solid var(--ui-line);padding:14px 20px;gap:7px;text-align:left;white-space:normal;font-weight:400}
.question-list button.question-tile:hover{border-bottom-color:var(--ui-line)}
.question-list .question-tile .row{color:var(--ui-muted);font-size:13px}
.question-tile small:first-child{background:var(--ui-surface);color:var(--ui-muted);padding:2px 7px;border-radius:4px;font-size:12px}
.question-list button.current{background:var(--chosen);box-shadow:inset 3px 0 var(--ui-accent)}
.question-list .current small:first-child{background:var(--ui-page);color:var(--ui-accent)}
.question-tile .summary{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;line-height:1.7;overflow-wrap:anywhere}
.nothing{padding:24px 17px;text-align:center}
.catalogue footer,.stash,.catalogue .add{border-top:1px solid var(--ui-line);padding:12px 17px;border-radius:0}
.catalogue .add{align-self:stretch;justify-content:flex-start}
.questions-form{min-width:0;flex:1;display:flex;flex-direction:column}
.heading{padding:13px var(--space);border-bottom:1px solid var(--ui-line);flex:none;gap:14px}
.heading .directory-back{display:none}.heading button.plain{font-size:13px}
.questions-form :deep(.inlineEdit){flex:1;min-height:0;overflow:hidden;display:flex;flex-direction:column;padding:0;margin:0;gap:0}
.questions-form :deep(.question-editor-fields){display:flex;flex-direction:column;gap:22px;min-height:0;flex:1;overflow:auto;padding:21px var(--space) 0;margin:0;font-size:14px}
.questions-form :deep(.question-editor-fields>* ){flex:none}
.questions-form :deep(.question-editor-fields label){color:var(--ui-ink);font-weight:500;gap:8px;font-size:14px}
.questions-form :deep(.question-editor-fields :is(input,textarea,button,.app-select-trigger)){font-size:14px;line-height:1.6;border-radius:6px;font-weight:400}
.questions-form :deep(.question-editor-fields textarea){font-size:15px;line-height:1.8;padding:11px 14px;min-height:82px;background-color:var(--ui-control)}
.questions-form :deep(.question-editor-fields .field-row){display:flex;gap:17px;flex-wrap:wrap;align-items:flex-start}
.questions-form :deep(.field-row label){flex:1;min-width:112px}
.questions-form :deep(.question-editor-fields details){font-size:14px;color:var(--ui-muted)}
.questions-form :deep(.question-editor-fields details>*:not(summary)){margin-top:14px}
.questions-form :deep(.question-editor-fields details summary){cursor:pointer}
.questions-form :deep(.options-editor){display:flex;flex-direction:column;gap:11px}
.questions-form :deep(.options-editor>button){align-self:flex-start;font-size:13px;border-color:transparent;color:var(--ui-accent);background:none;padding-left:0}
.questions-form :deep(.options-label){display:flex;justify-content:space-between;align-items:center;font-size:14px}
.questions-form :deep(.options-label small){color:var(--ui-muted);font-size:13px}
.questions-form :deep(.options-editor .option-edit){display:grid;grid-template-columns:21px 32px minmax(0,1fr) 42px;gap:8px;align-items:center}
.questions-form :deep(.option-edit input.narrow){width:100%;padding:6px 2px;text-align:center;background:none;border:1px solid transparent}
.questions-form :deep(.option-edit input[type=radio]),.questions-form :deep(.option-edit input[type=checkbox]){width:17px;height:17px;accent-color:var(--ui-accent)}
.questions-form :deep(.option-edit input:checked~input:not(.narrow)){border-color:var(--ui-accent)}
.questions-form :deep(.option-edit button.icon){border:0;color:var(--ui-muted);background:none;width:auto;padding:4px 0;font-size:12px}
.questions-form :deep(.editor-actions){display:flex;width:100%;align-items:center;justify-content:flex-end;gap:10px;position:sticky;bottom:0;margin-top:auto;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:15px 0;z-index:2}
.questions-form :deep(.editor-actions span){margin-right:auto;font-size:13px;color:var(--ui-muted)}
@media(max-width:1050px){.catalogue{width:300px}.catalogue>header{padding:13px}.catalogue .new-question{font-size:13px}.question-library{--space:20px}.questions-form :deep(.field-row){gap:8px}}
@media(max-width:850px){.question-library:not(.listOnly) .catalogue,.listOnly .questions-form{display:none}.question-library .catalogue{width:100%}.heading .directory-back{display:flex}}
</style>
