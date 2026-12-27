<script setup lang="ts">
import {inquiryReady,captureInquiry,type CaptureMode,type InquirySource} from '../inquiry'
import {captureReading} from '../readingInquiry'
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowLeft,ChevronRight,RefreshCw} from 'lucide-vue-next'
import {ApiError} from '../api'
import type {MaterialItem} from '../material_types'
import {encodeId,requestId,workbenchApi,workbenchError,workbenchTime,type HistoryPage,type HistoryDetail,type HistoryItem} from '../workbench'
import {renderMaterialMarkdown} from '../materials'
const props=defineProps<{generation:string;revisit?:InquirySource;initialQuery?:string;initialPage?:number}>()
const emit=defineEmits<{'open-material':[id:string];saved:[item:MaterialItem]}>()
const result=ref<HistoryPage>({items:[],total:0,page:1,page_size:20}),detail=ref<HistoryDetail|null>(null),selected=ref<string[]>([])
const query=ref(props.initialQuery||''),page=ref(props.initialPage||1),error=ref(''),busy=ref(false),notice=ref(''),savedNote=ref<MaterialItem|null>(null),abandonConfirm=ref(false)
type PendingCopy={key:string;body:{generation:string;request_id:string;title:string;record_ids:string[]}}
const pendingCopy=ref<PendingCopy|null>(null),blocked=computed(()=>busy.value||!!pendingCopy.value)
let sequence=0,disposed=false
const pendingKey=()=> 'learndesk.local-history.copy.'+props.generation
function forgetPending(){pendingCopy.value=null;abandonConfirm.value=false;try{localStorage.removeItem(pendingKey())}catch{}}
function recoverPending(){
  pendingCopy.value=null
  try{
    const raw=localStorage.getItem(pendingKey());if(!raw)return
    const value=JSON.parse(raw) as PendingCopy
    if(typeof value.key!=='string'||value.body?.generation!==props.generation||typeof value.body.request_id!=='string'||typeof value.body.title!=='string'||!Array.isArray(value.body.record_ids)||!value.body.record_ids.every(id=>typeof id==='string'))throw new Error('invalid')
    pendingCopy.value=value
  }catch{error.value='无法读取上次另存标识。请先在学习资料中核对是否已有笔记，再决定是否重新另存。'}
}
async function load(){
  if(busy.value)return
  const n=++sequence;busy.value=true;error.value=''
  try{const params=new URLSearchParams({kind:'chat',q:query.value,page:String(page.value),page_size:'20'});const value=await workbenchApi<HistoryPage>('/history?'+params);if(!disposed&&n===sequence)result.value=value}
  catch(e){if(!disposed&&n===sequence)error.value=workbenchError(e)}finally{if(!disposed&&n===sequence)busy.value=false}
}
async function open(item:Pick<HistoryItem,'id'>){
  if(blocked.value)return
  const n=++sequence;busy.value=true;error.value='';selected.value=[];savedNote.value=null
  try{const value=await workbenchApi<HistoryDetail>('/history/chat/'+encodeId(item.id)+'?page=1&page_size=30');if(!disposed&&n===sequence)detail.value=value}
  catch(e){if(!disposed&&n===sequence)error.value=workbenchError(e)}finally{if(!disposed&&n===sequence)busy.value=false}
}
async function submitCopy(){
  const pending=pendingCopy.value;if(!pending||busy.value)return
  const n=++sequence;busy.value=true;error.value='';abandonConfirm.value=false
  try{
    const item=await workbenchApi<MaterialItem>('/history/chat/'+encodeId(pending.key)+'/copy',pending.body)
    if(disposed||n!==sequence)return
    forgetPending();selected.value=[];savedNote.value=item;notice.value='已保存到「'+item.title+'」，来源与引用一并保留。';emit('saved',item)
  }catch(e){
    if(disposed||n!==sequence)return
    if(e instanceof ApiError&&e.responseComplete)forgetPending()
    error.value=workbenchError(e)+(pendingCopy.value?' 另存结果尚未确认，请重试原请求核对。':'')
  }finally{if(!disposed&&n===sequence)busy.value=false}
}
async function save(){
  if(blocked.value||!detail.value||!selected.value.length)return
  const pending={key:detail.value.item.id,body:{generation:props.generation,request_id:requestId(),title:Array.from(detail.value.item.title).slice(0,200).join(''),record_ids:[...selected.value]}}
  try{localStorage.setItem(pendingKey(),JSON.stringify(pending))}catch{error.value='无法保存另存请求标识，请检查本机存储后再试。';return}
  pendingCopy.value=pending;await submitCopy()
}
function abandon(){if(busy.value)return;forgetPending();error.value='';notice.value='已停止重试。请先在学习资料核对上次是否已创建笔记，再发起新的另存。'}
function toggle(id:string){if(!blocked.value)selected.value=selected.value.includes(id)?selected.value.filter(x=>x!==id):[...selected.value,id]}
function back(){if(blocked.value)return;++sequence;detail.value=null;selected.value=[];savedNote.value=null;error.value=''}
function turnPage(delta:number){if(blocked.value)return;page.value+=delta;void load()}
async function flush(){if(pendingCopy.value)throw new Error('另存问答的结果尚未确认，请先重试原请求或核对后停止重试。')}
watch(()=>props.generation,()=>{++sequence;busy.value=false;detail.value=null;selected.value=[];savedNote.value=null;notice.value='';error.value='';page.value=1;abandonConfirm.value=false;recoverPending();void load()})
onMounted(async()=>{recoverPending();await load();if(!disposed&&props.revisit?.kind==='assistant'&&props.revisit.questionId)await open({id:props.revisit.questionId})})
onUnmounted(()=>{disposed=true;++sequence})
function source(record?:HistoryDetail['records'][number]):InquirySource|undefined{
  const d=detail.value
  if(!d)return
  let text=record?.text
  const selected=window.getSelection()
  if(record&&selected&&!selected.isCollapsed){
    const node=selected.anchorNode?.parentElement?.closest<HTMLElement>('[data-record]')
    if(node?.dataset.record===record.id&&node.contains(selected.focusNode))text=selected.toString().trim()||text
  }
  return {kind:'assistant',title:d.item.title.slice(0,1000),questionId:d.item.id,
    mark:record?.role==='assistant'?'助手回答':record?.role==='user'?'我的提问':record?'引用依据（保存时快照）':'问答记录',quote:text}
}
function capture(mode:CaptureMode='new',record?:HistoryDetail['records'][number]){
  const here=source(record)
  if(!here){captureInquiry(undefined,mode);return}
  captureReading(here,mode,mode==='new'?here.title:'',record?.role==='assistant'?'AI 辅助解释':undefined)
}
function position(){return {source:source(),query:query.value,page:page.value}}
defineExpose({flush,capture,position})
</script>
<template>
<section class="local-history" aria-label="本地问答记录">
  <header><div><h2>本地问答记录</h2><p>查看材料与书籍中已保存的问答，无需启动助手。</p></div><button :disabled="blocked" @click="load"><RefreshCw/>刷新</button></header>
  <p v-if="error" role="alert" class="save-error">{{error}}</p><p v-if="notice" role="status">{{notice}}</p>
  <div v-if="pendingCopy" class="pending-copy" role="status"><p>上次另存「{{pendingCopy.body.title}}」的结果尚未确认。重试会使用原请求标识核对，不会新建第二次请求。</p><div class="history-actions"><button :disabled="busy" @click="submitCopy">重试原另存请求</button><button v-if="!abandonConfirm" :disabled="busy" @click="abandonConfirm=true">已核对，停止重试</button><template v-else><span>请先在学习资料中核对是否已有笔记。</span><button :disabled="busy" @click="abandon">确认停止重试</button><button :disabled="busy" @click="abandonConfirm=false">继续保留</button></template></div></div>
  <button v-if="savedNote" :disabled="busy" @click="emit('open-material',savedNote.id)">打开已保存笔记</button>
  <template v-if="!detail"><form @submit.prevent="page=1;load()"><input v-model="query" :disabled="blocked" maxlength="200" aria-label="搜索问答" placeholder="搜索问答或校对内容"/><button :disabled="blocked">搜索</button></form>
    <p v-if="busy">正在读取…</p><p v-else-if="!result.items.length">暂无本地问答记录。</p>
    <button v-for="item in result.items" :key="item.id" class="row" :disabled="blocked" @click="open(item)"><span>{{item.title}}<small>{{workbenchTime(item.updated_at||item.created_at)}}</small><small v-if="item.summary">{{item.summary}}</small></span><ChevronRight/></button>
    <footer><button :disabled="page<=1||blocked" @click="turnPage(-1)">上一页</button><span>{{page}} / {{Math.max(1,Math.ceil(result.total/result.page_size))}}</span><button :disabled="page*result.page_size>=result.total||blocked" @click="turnPage(1)">下一页</button></footer>
  </template>
  <template v-else><button :disabled="blocked" @click="back"><ArrowLeft/>返回列表</button><h3>{{detail.item.title}}</h3>
    <article v-for="record in detail.records" :key="record.id" class="record" :data-record="record.id"><label v-if="record.role==='user'||record.role==='assistant'"><input type="checkbox" :checked="selected.includes(record.id)" :disabled="blocked" @change="toggle(record.id)"/><span>{{record.role==='user'?'我的提问':'助手回答'}}</span></label><strong v-else>{{record.title||'引用依据'}}</strong><div class="workbench-markdown" v-html="renderMaterialMarkdown(record.text)"/>
      <div v-if="inquiryReady&&record.text" class="history-actions" @mousedown.prevent>
        <button v-if="record.role==='user'" @click="capture('new',record)">记为个人问题</button>
        <button @click="capture('evidence',record)">{{record.role==='user'?'补到已有问题':record.role==='assistant'?'将回答补到问题':'引用为证据'}}</button>
      </div>
    </article>
    <button class="primary" :disabled="blocked||!selected.length" @click="save">另存为笔记</button>
  </template>
</section>
</template>
<style scoped>
.local-history{padding:20px;overflow:auto;min-width:0;background:var(--ui-control)}.local-history header{display:flex;justify-content:space-between;gap:12px;align-items:start;flex-wrap:wrap}.local-history h2{margin:0}.local-history h3{overflow-wrap:anywhere}.local-history p,.local-history small{color:var(--ui-muted);line-height:1.7}.local-history form,.local-history footer{display:flex;gap:8px;margin:16px 0;align-items:center;flex-wrap:wrap}.local-history form input{flex:1;min-width:0;min-height:36px;border-radius:6px!important}.local-history button{min-height:36px;border-radius:6px!important;white-space:normal}.local-history button:focus-visible,.local-history input:focus-visible{outline:2px solid var(--ui-focus);outline-offset:2px}.local-history .row{width:100%;border:0;border-bottom:1px solid var(--ui-line);border-radius:0!important;background:transparent;display:flex;align-items:center;gap:12px;justify-content:space-between;text-align:left;padding:14px 4px}.row span{min-width:0;display:flex;flex-direction:column;gap:5px;overflow-wrap:anywhere}.row small{font-weight:400}.local-history svg{width:16px;height:16px;flex:none}.record{margin:16px 0;padding:14px;border:1px solid var(--ui-line);border-radius:6px;overflow-wrap:anywhere}.record label{display:grid;grid-template-columns:16px minmax(0,1fr);align-items:center;gap:8px;font-weight:600}.record input[type=checkbox]{width:16px!important;height:16px!important;min-height:0;margin:0!important;padding:0!important}.pending-copy{padding:12px 14px;border:1px solid var(--ui-line);border-radius:6px;overflow-wrap:anywhere}.pending-copy p{margin:0 0 10px}.history-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
</style>
