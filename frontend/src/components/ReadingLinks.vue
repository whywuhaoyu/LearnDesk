<script setup lang="ts">
import {onUnmounted,ref,shallowRef,watch} from 'vue'
import {inquiryError,inquiryReady,inquiryStates,inquiryUpdates,listInquiries,openInquiry,openInquirySource,type InquirySource,type InquirySummary} from '../inquiry'
const props=defineProps<{bookId?:string;materialId?:string}>()
const entries=shallowRef<(InquirySummary&{relatedSources?:InquirySource[]})[]>([])
const total=ref(0),error=ref(''),busy=ref(false)
let active:AbortController|undefined
async function load(more=false){
  active?.abort();error.value=''
  if(!more){entries.value=[];total.value=0}
  if(!inquiryReady.value||!props.bookId&&!props.materialId)return
  const controller=active=new AbortController()
  busy.value=true
  try{
    const result=await listInquiries({view:'any',bookId:props.bookId,materialId:props.materialId,offset:entries.value.length,limit:15},controller.signal)
    if(controller.signal.aborted)return
    total.value=result.total;entries.value=[...entries.value,...result.items]
  }catch(e){if(!controller.signal.aborted)error.value=inquiryError(e)}
  finally{if(!controller.signal.aborted)busy.value=false}
}
watch([()=>props.materialId,()=>props.bookId,inquiryReady,inquiryUpdates],()=>load(),{immediate:true})
onUnmounted(()=>active?.abort())
</script>
<template>
  <details v-if="inquiryReady&&(total||error)" class="reading-links">
    <summary>关联的问题 · {{total}}</summary>
    <section v-for="row in entries" :key="row.id">
      <button @click="openInquiry(row.id)">{{row.title}}</button>
      <small>{{row.archived?'已归档':row.paused?'暂时放下':inquiryStates[row.status]}} · {{row.evidenceCount}} 条证据</small>
      <template v-for="(s,k) in row.relatedSources" :key="k">
        <button v-if="s.quote||s.page||s.seconds!=null" class="citation" @click="openInquirySource(s)">
          {{s.section||(s.page?'第 '+s.page+' 页':'原始出处')}} {{s.quote?.slice(0,80)}}{{s.quote&&s.quote.length>80?'…':''}}
        </button>
      </template>
    </section>
    <button v-if="entries.length<total" :disabled="busy" @click="load(true)">更多问题</button>
    <button v-if="error" @click="load()">{{error}} 重试</button>
  </details>
</template>
<style scoped>
.reading-links{border-block:1px solid var(--ui-line);line-height:1.7;margin-block:8px;font-size:14px;padding:8px 0}
.reading-links summary{color:var(--ui-accent);cursor:pointer}
.reading-links section{display:grid;gap:4px;padding:9px 0}
.reading-links section+section{border-top:1px solid var(--ui-line)}
.reading-links section button{padding:3px 0;text-align:left;white-space:normal;overflow-wrap:anywhere;justify-content:flex-start;line-height:1.6;background:none;border:0}
.reading-links .citation,.reading-links small{font-size:13px;color:var(--ui-muted)}
</style>
