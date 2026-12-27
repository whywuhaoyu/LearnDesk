<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {Check,ChevronLeft,MessageCircleQuestion,NotebookPen,Plus,Search} from 'lucide-vue-next'
import {
  type CaptureMode,type InquiryDetail,type InquiryReminder,type InquirySource,type InquirySummary,
  getInquiry,guardInquiryExit,inquiryCapture,inquiryError,inquiryFocus,inquiryMessage,InquiryNotice,inquiryPreview,
  inquiryUndo,inquiryWriter,listInquiryReminders,listInquiries,natures,relations,samePassage,sourceKey,sourcePlace
} from '../inquiry'
import {time} from '../course'
import InquiryOverlay from './InquiryOverlay.vue'
import InquiryPicker from './InquiryPicker.vue'

const props=defineProps<{item:NonNullable<typeof inquiryCapture.value>}>()
const {source,options,instant}=props.item
const mode=ref<CaptureMode>(props.item.mode)
const classroom=options.classroom
const quick=computed(()=>!!classroom&&mode.value==='new')
const lessonPlace=computed(()=>{
  if(!classroom||!source)return ''
  const number='第 '+classroom.unit+' 单元 · 第 '+classroom.lesson+' 节'
  return [source.courseTitle,number,classroom.pdf&&source.page?'讲义第 '+source.page+' 页':'',
    source.seconds!=null?time(source.seconds):''].filter(Boolean).join(' · ')
})
const title=ref(options.title||''),thought=ref(options.thought||''),quote=ref(''),origin=ref('')
const relation=ref(options.relation||relations[0]),nature=ref(options.nature||natures[0]),upstream=ref('')
const target=shallowRef<InquiryDetail>(),reminder=shallowRef<InquiryReminder>(),similar=shallowRef<InquirySummary[]>()
const titleField=ref<HTMLTextAreaElement>(),showGuess=ref(!!thought.value||quick.value),saving=ref(false)
const loadError=ref(''),confirmDiscard=ref(false),loading=ref(false),touched=ref(false),force=ref(false)
const command=inquiryWriter(),memo=inquiryWriter<InquiryReminder>('/reminders')
protectDraft('新问题、证据或留话',()=>touched.value?[title.value,origin.value,quote.value,thought.value,upstream.value]:undefined)
const writer=computed(()=>mode.value==='note'?memo:command)
const pending=computed(()=>saving.value||writer.value.busy.value)
const locked=computed(()=>pending.value||writer.value.unknown.value)
const error=computed(()=>loadError.value||writer.value.error.value)
const selected=ref(options.questionId||(mode.value==='evidence'?inquiryFocus.value?.id:'')||'')
const request=new AbortController()
let suggestTimer:ReturnType<typeof setTimeout>,suggestRequest:AbortController|undefined,sequence=0
const sourceValue=computed<InquirySource>(()=>source||{kind:'personal',title:origin.value.trim()||'个人记录',quote:quote.value.trim()})
const duplicate=computed(()=>target.value?.evidence.find(e=>!e.removed&&samePassage(e.source,sourceValue.value)))
// 从带引文的新问题转为补充证据时，原文保持不变，草拟的疑问随理解一起保存。
const includeTitle=computed(()=>!!source&&props.item.mode==='new'&&mode.value==='evidence')
const evidenceNote=computed(()=>[includeTitle.value?title.value.trim():'',thought.value.trim()].filter(Boolean).join('\n'))
const canSave=computed(()=>{
  if(writer.value.unknown.value)return true
  if(pending.value||loading.value||loadError.value||writer.value.conflict.value)return false
  if(mode.value==='new')return !!(source||title.value.trim())
  if(mode.value==='note')return !!source&&!!thought.value.trim()
  return evidenceNote.value.length<=20000&&!!target.value&&!duplicate.value&&!!(source||quote.value.trim())&&!target.value.related.some(r=>r.relation==='mergedInto')
})
const heading=computed(()=>quick.value?'快速记问题':mode.value==='new'?options.parentId?'拆出一个子问题':options.relatedId?'记录相关问题':'记下问题':
  mode.value==='note'?'给下次的自己留一句话':'补到已有问题')
const button=computed(()=>writer.value.unknown.value?'核对本次保存':pending.value?'正在保存…':mode.value==='new'?
  quick.value&&!title.value.trim()?'保存问题草稿':!title.value.trim()&&source?'先记下这个位置':'保存问题':mode.value==='note'?'保存留话':duplicate.value?'已经加入':'加入证据')

function close(action:'request'|'discard'|'saved'='request'){
  if(action!=='saved'&&locked.value)return
  if(action==='request'&&touched.value){confirmDiscard.value=!confirmDiscard.value;return}
  if(inquiryCapture.value===props.item){
    inquiryCapture.value=undefined
    options.onClose?.()
  }
}
guardInquiryExit(async()=>{
  await writer.value.settled()
  if(inquiryCapture.value===props.item&&touched.value)throw new InquiryNotice('请先保存或取消正在编辑的个人记录。')
})
watch(title,value=>{
  clearTimeout(suggestTimer);suggestRequest?.abort();similar.value=undefined
  const q=value.trim()
  if(q.length<3||mode.value!=='new')return
  const controller=suggestRequest=new AbortController()
  suggestTimer=setTimeout(async()=>{
    try{
      const page=await listInquiries({q,limit:4,view:'any'},controller.signal)
      if(!controller.signal.aborted)similar.value=page.items
    }catch{/* 相似项暂时不可用时，仍可直接记录 */}
  },260)
})
async function load(keepInput=false){
  const token=++sequence
  loadError.value='';loading.value=true
  try{
    if(mode.value==='note'&&source){
      const all=await listInquiryReminders(request.signal)
      if(token!==sequence)return
      reminder.value=all.find(item=>sourceKey(item.source)===sourceKey(source))
      if(!keepInput&&!options.thought)thought.value=reminder.value?.next||''
    }else if(mode.value==='evidence'&&selected.value){
      const detail=await getInquiry(selected.value,request.signal)
      if(token!==sequence)return
      target.value=detail
    }
    if(keepInput)force.value=true
    writer.value.conflict.value=false
    writer.value.error.value=''
  }catch(e){if(!request.signal.aborted&&token===sequence)loadError.value=inquiryError(e)}
  finally{if(token===sequence)loading.value=false}
}
function choose(id:string){
  selected.value=id;target.value=undefined;loadError.value='';force.value=false
  if(id)void load()
}
function changeMode(next:CaptureMode,id=''){
  if(locked.value)return
  sequence++;mode.value=next;loading.value=false;confirmDiscard.value=false
  if(next==='evidence')choose(id||inquiryFocus.value?.id||'')
  else{target.value=undefined;loadError.value=''}
}
async function save(){
  if(!canSave.value||pending.value)return
  saving.value=true;confirmDiscard.value=false
  try{
    if(mode.value==='note'){
      await memo.run(memo.unknown.value?undefined:{source,revision:reminder.value?.revision??0,next:thought.value.trim(),nextDone:false})
      inquiryMessage('已保存留话，下次可以从这里继续。')
    }else{
      const current=target.value
      const payload=mode.value==='new'?{action:'create',source,title:title.value.trim(),initial:thought.value.trim(),
        parentId:options.parentId,relatedId:options.relatedId}:
        {action:'addEvidence',source:sourceValue.value,id:current?.id,revision:current?.revision,relation:relation.value,
          nature:nature.value,upstream:upstream.value.trim(),note:evidenceNote.value}
      const row=await command.run(command.unknown.value?undefined:payload)
      if(mode.value==='evidence'){
        const e=row.evidence.find(e=>!e.removed&&!current?.evidence.some(old=>!old.removed&&old.id===e.id))
        if(e)inquiryUndo.value={detail:row,evidenceId:e.id}
        else inquiryMessage('这条内容已经保存在问题中。')
        if(inquiryPreview.value&&samePassage(inquiryPreview.value.source,sourceValue.value))inquiryPreview.value=undefined
      }else inquiryMessage(source&&!title.value.trim()?'已记下这个位置，可在「我的问题」中补充。':'已保存到「我的问题」。')
      options.onSaved?.(row)
    }
    touched.value=false
    close('saved')
  }catch{/* 由写入状态显示错误，保持输入和来源 */}
  finally{saving.value=false}
}
onMounted(async()=>{
  if(instant){await save();return}
  if(mode.value==='note'||selected.value)await load()
  await nextTick()
  titleField.value?.focus()
})
onBeforeUnmount(()=>{request.abort();clearTimeout(suggestTimer);suggestRequest?.abort()})
</script>
<template>
  <InquiryOverlay :title="heading" :locked="locked" :beside-lesson="quick" @close="close()" @save="save">
    <template v-if="quick" #icon><MessageCircleQuestion/></template>
    <div v-if="quick&&source" class="lesson-origin">
      <div class="iq-line">
        <small>{{classroom?.pdf?'引用讲义片段':'引用课堂选段'}}</small>
        <button v-if="!options.parentId&&!options.relatedId" :disabled="locked" class="link" @click="changeMode('evidence')">补到已有问题</button>
      </div>
      <blockquote>{{source.quote}}</blockquote>
      <small :title="source.title">出处　{{lessonPlace}}</small>
    </div>
    <div v-else-if="source" class="iq-column capture-origin">
      <div class="iq-metadata"><NotebookPen/> {{sourcePlace(source)}}</div>
      <blockquote v-if="source.quote" class="iq-quote">{{source.quote}}</blockquote>
    </div>
    <fieldset :disabled="locked" class="iq-column" @input="touched=true;confirmDiscard=false">
      <template v-if="mode==='new'">
        <label>{{quick?'问题标题':'我想弄明白什么'}}
          <textarea ref="titleField" v-model="title" :placeholder="quick?'用一句话概括你的疑问（选填）':source?'可以稍后补充，先保存当前位置。':'把问题写下来，不需要先分类。'"
            :class="{'quick-title':quick}" :rows="quick?1:2" maxlength="1000" autofocus/>
        </label>
        <div v-if="similar?.length" class="iq-column">
          <small>有相似的记录。可以另存新问题，也可以选择一条补充。</small>
          <button v-for="row in similar" :key="row.id" class="iq-inline" @click="quote=title;changeMode('evidence',row.id)">{{row.title}}</button>
        </div>
        <label v-if="showGuess">{{quick?'初步想法草稿':'最初的想法'}}
          <textarea v-model="thought" rows="3" maxlength="20000" placeholder="现在怎样理解？哪些地方还拿不准？"/>
        </label>
        <div v-if="!quick" class="iq-row">
          <button v-if="!showGuess" class="link" @click="showGuess=true"><Plus/>写下最初的想法</button>
          <button v-if="source&&!options.parentId&&!options.relatedId" class="link" @click="changeMode('evidence')">补到已有问题</button>
        </div>
      </template>
      <template v-else-if="mode==='note'">
        <label>下次回来，先做什么？
          <textarea ref="titleField" v-model="thought" rows="3" :disabled="loading" maxlength="2000" placeholder="写下还想继续的思路或要核对的地方。"/>
        </label>
        <small v-if="reminder?.nextDone">这条留话已处理。重新保存后，下次会再次显示。</small>
        <blockquote v-if="force&&reminder" class="iq-quote">另一窗口保存的留话　{{reminder.next}}</blockquote>
      </template>
      <template v-else>
        <div v-if="target" class="iq-column">
          <div class="iq-line"><span class="iq-caption">补到这个问题</span><button class="link" @click="choose('')"><Search/>换一个</button></div>
          <h3>{{target.title}}</h3>
          <div v-if="target.related.some(r=>r.relation==='mergedInto')" class="iq-hint">这条问题已合并，请选择主问题。</div>
          <div v-else-if="duplicate" class="iq-hint">这段内容已经加入过，不会重复保存。</div>
        </div>
        <InquiryPicker v-else-if="!selected" @choose="row=>choose(row.id)"/>
        <template v-if="!source">
          <label>来源标题<input v-model="origin" maxlength="1000" placeholder="例如课堂实验或自己的观察"></label>
          <label>原始内容<textarea v-model="quote" maxlength="20000" rows="3" placeholder="记录一段原文或观察到的事实。"/></label>
        </template>
        <template v-if="!duplicate">
          <div class="iq-columns">
            <label>和问题的关系<select v-model="relation"><option v-for="r in relations" :key="r">{{r}}</option></select></label>
            <label>来源性质<select v-model="nature"><option v-for="r in natures" :key="r">{{r}}</option></select></label>
          </div>
          <label v-if="includeTitle">随证据保留的疑问（可选）<textarea v-model="title" rows="2" maxlength="1000"/></label>
          <label>我的理解（可选）<textarea v-model="thought" rows="2" maxlength="20000" placeholder="这条内容补充或改变了什么？"/></label>
          <small v-if="evidenceNote.length>20000" role="alert">疑问和理解合计不能超过 20000 字，请精简后保存。</small>
          <details><summary>补充原始出处</summary><input v-model="upstream" aria-label="原始出处" maxlength="2000" placeholder="同一研究被多处引用时，记下原研究的名称或编号"></details>
        </template>
        <button v-if="item.mode==='new'" class="link" @click="changeMode('new')"><ChevronLeft/>另存为新问题</button>
      </template>
    </fieldset>
    <small v-if="loading">正在核对当前记录…</small>
    <div v-if="error" class="iq-row" role="alert">
      <span class="error-text">{{error}}</span>
      <button v-if="loadError||writer.conflict.value" class="link" @click="load(!!writer.conflict.value)">读取最新版</button>
    </div>
    <p v-if="force" class="iq-hint">已取回最新记录。核对后再次保存，才会写入当前输入。</p>
    <p v-if="confirmDiscard" role="alert" class="iq-hint">这里还有未保存的内容。放弃后只保留之前已保存的记录。</p>
    <template #actions>
      <small v-if="!confirmDiscard" class="iq-stretch">{{quick?'Ctrl + S':'只保存在本机 · Ctrl + S'}}</small>
      <button v-if="confirmDiscard" @click="confirmDiscard=false">继续编辑</button>
      <button :class="{plain:quick}" :disabled="locked" @click="close(confirmDiscard?'discard':'request')">{{confirmDiscard?'放弃本次输入':'取消'}}</button>
      <button v-if="!confirmDiscard" class="primary" :disabled="!canSave||pending" @click="save"><Check v-if="!quick"/>{{button}}</button>
    </template>
  </InquiryOverlay>
</template>
<style scoped>
.capture-origin{gap:8px}
.capture-origin svg{vertical-align:middle;margin-right:5px}
.capture-origin .iq-quote{max-height:19vh;overflow:auto;font-size:15px}
.iq-dialog-body textarea{min-height:4.3em}
.iq-dialog-body textarea.quick-title{min-height:2.6em;line-height:1.55;max-height:7em}
.lesson-origin .link{font-size:12px;padding:0;color:var(--ui-accent)}
.lesson-origin{background:var(--ui-page);border-left:2px solid var(--brand-ink);padding:12px 14px;color:var(--ui-ink);border-radius:0 5px 5px 0}
.lesson-origin small{display:block;overflow-wrap:anywhere;line-height:1.6}
.lesson-origin blockquote{margin:5px 0 8px;padding:0;border:0;white-space:pre-wrap;line-height:1.75;max-height:12vh;overflow:auto;overflow-wrap:anywhere;font-size:14px}
</style>
