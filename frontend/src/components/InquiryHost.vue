<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue'
import {Undo2,X} from 'lucide-vue-next'
import {
  bindInquirySession,guardInquiryExit,inquiryCapture,inquiryPreview,inquiryUndo,inquiryWriter,
  openInquiry,type InquiryMode,type InquirySource
} from '../inquiry'
import InquiryCapture from './InquiryCapture.vue'
import InquiryPreview from './InquiryPreview.vue'

const props=defineProps<{generation:string;blocked?:boolean}>()
const emit=defineEmits<{open:[id:string,mode:InquiryMode];source:[source:InquirySource];message:[text:string]}>()
const {run,settled,busy,unknown,error}=inquiryWriter()
const timer=ref<ReturnType<typeof setTimeout>>()
watch([()=>props.generation,()=>props.blocked],([generation,blocked])=>{
  bindInquirySession({generation,blocked:!!blocked,open:(id,mode)=>emit('open',id,mode),
    source:source=>emit('source',source),message:text=>emit('message',text)})
},{immediate:true,flush:'sync'})
watch(inquiryUndo,value=>{
  clearTimeout(timer.value)
  if(value){
    error.value=''
    timer.value=setTimeout(()=>{if(!busy.value&&!error.value)inquiryUndo.value=undefined},10000)
  }
})
onBeforeUnmount(()=>{clearTimeout(timer.value);bindInquirySession()})
guardInquiryExit(async()=>{if(busy.value||unknown.value)await settled()})
async function undo(){
  const saved=inquiryUndo.value
  if(!saved||busy.value)return
  clearTimeout(timer.value)
  try{
    const {detail,evidenceId}=saved
    await run(unknown.value?undefined:{id:detail.id,revision:detail.revision,action:'removeEvidence',evidenceId})
    inquiryUndo.value=undefined
    emit('message','已撤销这次关联，原始资料仍保留。')
  }catch{/* 保留回执状态，允许核对 */}
}
</script>
<template>
  <InquiryPreview v-if="inquiryPreview" :item="inquiryPreview"/>
  <InquiryCapture v-if="inquiryCapture" :item="inquiryCapture"/>
  <Teleport v-if="!blocked&&inquiryUndo&&!inquiryCapture&&!inquiryPreview" to="#inquiry-receipt">
  <aside class="ui iq iq-toast iq-row" role="status">
    <span>{{error||'证据已加入问题'}}</span>
    <button class="link" :disabled="busy||unknown" @click="openInquiry(inquiryUndo.detail.id)">查看问题</button>
    <button class="link" :disabled="busy" @click="undo"><Undo2/>{{unknown?'核对撤销':'撤销'}}</button>
    <button class="compact" aria-label="收起撤销提示" :disabled="busy||unknown" @click="inquiryUndo=undefined"><X/></button>
  </aside>
  </Teleport>
</template>
