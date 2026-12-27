<script setup lang="ts">
import {onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {MessageSquareText} from 'lucide-vue-next'
import {
  captureInquiry,guardInquiryExit,inquiryGeneration,inquiryReady,inquiryUpdates,inquiryWriter,listInquiryReminders,
  openInquirySource,sourceKey,type InquiryReminder,type InquirySource
} from '../inquiry'
const props=defineProps<{source?:InquirySource;offer?:boolean}>()
defineEmits<{empty:[]}>()
const saved=shallowRef<InquiryReminder>(),loading=ref(false)
const {run,settled,busy,unknown,error,conflict}=inquiryWriter<InquiryReminder>('/reminders')
let request:AbortController|undefined
async function load(){
  request?.abort();saved.value=undefined
  if(!inquiryReady.value)return
  const controller=request=new AbortController()
  loading.value=true
  try{
    const all=await listInquiryReminders(controller.signal)
    if(controller.signal.aborted)return
    saved.value=all.find(r=>!r.nextDone&&(!props.source||sourceKey(r.source)===sourceKey(props.source)))
    if(conflict.value){conflict.value=false;error.value=''}
  }catch{/* 不让留话查询影响用户原有学习状态 */}
  finally{if(!controller.signal.aborted)loading.value=false}
}
watch([inquiryReady,inquiryGeneration,inquiryUpdates,()=>props.source&&sourceKey(props.source)],load,{immediate:true})
onBeforeUnmount(()=>request?.abort())
guardInquiryExit(async()=>{if(busy.value||unknown.value)await settled()})
async function done(){
  const row=saved.value
  if(!row||busy.value)return
  try{
    await run(unknown.value?undefined:{source:row.source,next:row.next,revision:row.revision,nextDone:true})
  }catch{/* 按原操作核对 */}
}
</script>
<template>
  <aside v-if="saved&&!loading" class="ui iq iq-reminder">
    <div class="iq-row iq-caption"><MessageSquareText/>上次留给自己的一句话</div>
    <p>{{saved.next}}</p>
    <div class="iq-row">
      <button v-if="!source" class="link" @click="openInquirySource(saved.source)">回到{{saved.source.title}}</button>
      <button class="link" :disabled="busy||unknown" @click="captureInquiry(saved.source,'note')">修改</button>
      <button v-if="conflict" class="link" @click="load">查看最新留话</button>
      <button v-else class="link" :disabled="busy" @click="done">{{unknown?'核对保存':'已处理'}}</button>
      <small v-if="error" role="alert" class="error-text">{{error}}</small>
    </div>
  </aside>
  <button v-else-if="offer&&!loading&&inquiryReady" class="ui plain leave-idea" @click="$emit('empty')"><MessageSquareText/>给下次续课留一句话</button>
</template>
<style scoped>
.ui.leave-idea{font-size:14px;text-align:left;padding:8px 2px;color:var(--ui-accent);max-width:100%;white-space:normal}
.ui.leave-idea svg{flex:none}
.ui.iq.iq-reminder{padding:8px 0 8px 16px;border-left:2px solid var(--iq-brass);text-align:left}
.ui.iq.iq-reminder p{font-size:15px;white-space:pre-wrap;margin:5px 0;max-height:10em;overflow:auto}
.ui.iq.iq-reminder .link{padding:2px 1px;white-space:normal;text-align:left}
</style>
