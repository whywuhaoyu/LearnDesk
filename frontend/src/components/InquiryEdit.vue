<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,onBeforeUnmount,ref,shallowRef} from 'vue'
import {Link2,Save} from 'lucide-vue-next'
import {getInquiry,guardInquiryExit,inquiryError,InquiryNotice,natures,relations,sourcePlace,type InquiryDetail,type InquiryEvidence} from '../inquiry'
import InquiryOverlay from './InquiryOverlay.vue'
import InquiryPicker from './InquiryPicker.vue'

const props=defineProps<{doc:InquiryDetail;type:'edit'|'check'|'evidence'|'link'|'next';item?:InquiryEvidence;locked:boolean;
  message:string;unknown:boolean;conflict:boolean}>()
const emit=defineEmits<{close:[];save:[command:{action:string;[key:string]:unknown}];retry:[];reload:[]}>()
const title=ref(props.doc.title),initial=ref(props.doc.initial),next=ref(props.doc.next)
const text=ref(''),basis=ref(''),verified=ref(false),evidenceIds=ref<string[]>([])
const relation=ref(props.item?.relation||relations[0]),nature=ref(props.item?.nature||natures[0])
const note=ref(props.item?.note||''),upstream=ref(props.item?.upstream||'')
const other=shallowRef<InquiryDetail>(),link=ref<'child'|'related'|'merge'>('related')
const loading=ref(false),dirty=ref(false),discard=ref(false),error=ref('')
protectDraft('问题编辑',()=>{
  if(!dirty.value)return
  if(props.type==='check')return [text.value,basis.value]
  if(props.type==='edit')return [title.value,initial.value]
  if(props.type==='next')return [next.value]
  return props.type==='evidence'?[note.value,upstream.value]:[]
})
const names={edit:'修改问题',check:'记录验证与实践',evidence:'整理这条证据',link:'整理相关问题',next:'留给下次的思路'}
const command=computed(()=>{
  switch(props.type){
    case 'edit':return title.value.trim()?{action:'edit',title:title.value.trim(),...(!props.doc.initial?{initial:initial.value}:{} )}:undefined
    case 'next':return {action:'edit',next:next.value.trim(),nextDone:false}
    case 'check':return text.value.trim()&&basis.value.trim()?{action:'check',text:text.value.trim(),basis:basis.value.trim(),
      verified:verified.value,evidenceIds:evidenceIds.value}:undefined
    case 'evidence':return {action:'editEvidence',evidenceId:props.item?.id,relation:relation.value,nature:nature.value,note:note.value,upstream:upstream.value}
    case 'link':return other.value?link.value==='merge'?{action:'merge',otherId:other.value.id,otherRevision:other.value.revision}:
      {action:'link',otherId:other.value.id,relation:link.value}:undefined
  }
})
let request:AbortController|undefined
async function choose(id:string){
  request?.abort()
  const controller=request=new AbortController()
  error.value='';loading.value=true;other.value=undefined
  try{
    const record=await getInquiry(id,controller.signal)
    if(!controller.signal.aborted)other.value=record
  }catch(e){if(!controller.signal.aborted)error.value=inquiryError(e)}
  finally{if(!controller.signal.aborted)loading.value=false}
}
function save(){
  if(props.unknown){emit('retry');return}
  if(command.value&&!props.locked&&!loading.value)emit('save',command.value)
}
function close(){
  if(props.unknown||props.locked&&!props.conflict)return
  if(dirty.value&&!discard.value){discard.value=true;return}
  emit('close')
}
guardInquiryExit(async()=>{if(dirty.value)throw new InquiryNotice('请先处理正在编辑的内容，再离开问题。')})
onBeforeUnmount(()=>request?.abort())
</script>
<template>
  <InquiryOverlay :title="names[type]" :locked="locked&&!conflict" @close="close" @save="save">
    <p v-if="type!=='edit'" class="iq-subtle">{{doc.title}}</p>
    <fieldset class="iq-column" :disabled="locked" @input="dirty=true;discard=false">
      <template v-if="type==='edit'">
        <label>问题<textarea v-model="title" autofocus maxlength="1000" rows="3"/></label>
        <label v-if="!doc.initial">最初的想法（可选）<textarea v-model="initial" maxlength="20000" rows="4"/></label>
        <p v-else class="iq-subtle">这里只修改问题文字。最初的想法和已保存的解释版本会一直保留。</p>
      </template>
      <template v-if="type==='next'">
        <label>接下来想验证什么？<textarea v-model="next" autofocus maxlength="2000" rows="4" placeholder="留给下次的一句话。"/></label>
        <small v-if="doc.next">清空后保存将取消这条留话。</small>
      </template>
      <template v-if="type==='check'">
        <label>具体验证了什么<textarea v-model="text" autofocus maxlength="20000" rows="3" placeholder="写下你的判断、条件和实际做法。"/></label>
        <label>实际观察与依据<textarea v-model="basis" maxlength="20000" rows="4" placeholder="结果和预期一样吗？还有什么无法解释？"/></label>
        <details v-if="doc.evidenceCount">
          <summary>引用相关证据（{{evidenceIds.length}}）</summary>
          <label v-for="e in doc.evidence.filter(e=>!e.removed)" :key="e.id" class="iq-option">
            <input type="checkbox" v-model="evidenceIds" :value="e.id">{{sourcePlace(e.source)}}
          </label>
        </details>
        <label class="iq-option"><input type="checkbox" v-model="verified">依据上述结果，将这个问题标记为已经验证</label>
        <small>不勾选时只记录这次实践，仍可继续探索。</small>
      </template>
      <template v-if="type==='evidence'&&item">
        <small>{{sourcePlace(item.source)}}</small>
        <blockquote v-if="item.source.quote" class="iq-quote">{{item.source.quote}}</blockquote>
        <div class="iq-columns">
          <label>与问题的关系<select v-model="relation"><option v-for="r in relations" :key="r">{{r}}</option></select></label>
          <label>来源性质<select v-model="nature"><option v-for="n in natures" :key="n">{{n}}</option></select></label>
        </div>
        <label>个人说明<textarea v-model="note" rows="4" maxlength="20000"/></label>
        <label>共同上游或研究名称<input v-model="upstream" maxlength="2000"></label>
      </template>
      <template v-if="type==='link'">
        <div class="switcher">
          <button :class="{active:link==='related'}" @click="link='related'">相关问题</button>
          <button :class="{active:link==='child'}" @click="link='child'">子问题</button>
          <button :class="{active:link==='merge'}" @click="link='merge'">合并预览</button>
        </div>
        <InquiryPicker :exclude="doc.id" :selected="other?.id" include-archive @choose="row=>choose(row.id)"/>
        <small v-if="loading">正在读取记录…</small>
        <div v-if="other" class="iq-hint">
          <p><Link2/> {{other.title}}</p>
          <template v-if="link==='merge'">
            <p>将它归入当前问题。原问题会归档，完整保留 {{other.evidenceCount}} 条证据、{{other.versions.length}} 次解释和回忆、{{other.checks.length}} 条验证。</p>
            <p>合并后可从当前问题查看原始记录或解除合并，恢复之前的归档状态。不会把两边的解释改写成同一份。</p>
          </template>
          <p v-else>{{link==='child'?'它会成为当前问题的子问题。':'这两个问题之间将可以互相查看。'}}</p>
        </div>
      </template>
    </fieldset>
    <div v-if="error||message" class="iq-row" role="alert">
      <span class="error-text">{{error||message}}</span>
      <button v-if="conflict" @click="emit('reload')">先核对最新版</button>
    </div>
    <p v-if="discard" class="iq-hint" role="alert">还有未保存的输入。放弃后只保留之前已保存的记录。</p>
    <template #actions>
      <button v-if="discard" @click="discard=false">继续编辑</button>
      <button :disabled="locked&&!conflict" @click="close">{{discard?'放弃本次输入':'取消'}}</button>
      <button v-if="!discard" class="primary" :disabled="!unknown&&(locked||!command||loading)" @click="save"><Save/>
        {{unknown?'核对本次保存':type==='link'?(link==='merge'?'确认合并':'建立联系'):type==='check'?'保存验证记录':'保存'}}
      </button>
    </template>
  </InquiryOverlay>
</template>
<style scoped>
.iq-dialog .iq-quote{max-height:18vh;overflow:auto}
.iq-dialog .iq-hint p+p{margin-top:9px}
.iq-dialog .iq-hint svg{vertical-align:middle}
</style>
