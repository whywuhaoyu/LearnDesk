<script setup lang="ts">
import {onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {Check,Search} from 'lucide-vue-next'
import {inquiryError,listInquiries,sourcePlace,type InquirySummary} from '../inquiry'

const props=defineProps<{exclude?:string;selected?:string;initial?:string;includeArchive?:boolean}>()
const emit=defineEmits<{choose:[item:InquirySummary]}>()
const query=ref(props.initial||''),rows=shallowRef<InquirySummary[]>([]),active=ref(0)
const error=ref(''),loading=ref(false),menu=ref<HTMLElement>(),total=ref(0)
let timer:ReturnType<typeof setTimeout>,request:AbortController|undefined
function load(more=false){
  clearTimeout(timer);request?.abort()
  const pending=request=new AbortController()
  if(!more){active.value=0;rows.value=[];total.value=0}
  loading.value=true;error.value=''
  timer=setTimeout(async()=>{
    try{
      const page=await listInquiries({q:query.value.trim(),view:props.includeArchive?'any':'all',limit:20,
        offset:rows.value.length},pending.signal)
      if(pending.signal.aborted)return
      total.value=page.total
      rows.value=[...rows.value,...page.items]
    }catch(e){if(!pending.signal.aborted)error.value=inquiryError(e)}
    finally{if(!pending.signal.aborted)loading.value=false}
  },more||!query.value?0:170)
}
watch(query,()=>load(),{immediate:true})
onBeforeUnmount(()=>{clearTimeout(timer);request?.abort()})
function keys(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  const visible=rows.value.filter(r=>r.id!==props.exclude)
  if(!visible.length||!['ArrowUp','ArrowDown','Enter'].includes(event.key))return
  event.preventDefault()
  if(event.key==='Enter'){emit('choose',visible[active.value]);return}
  active.value=(active.value+(event.key==='ArrowUp'?-1:1)+visible.length)%visible.length
  menu.value?.querySelectorAll('button[data-choice]')[active.value]?.scrollIntoView({block:'nearest'})
}
</script>
<template>
  <div class="iq-picker">
    <div class="iq-search">
      <Search/><input v-model="query" type="search" aria-label="检索已有问题" placeholder="搜索问题、解释或证据" @keydown="keys">
    </div>
    <div ref="menu" class="iq-menu" aria-label="已有问题">
      <button v-for="(row,i) of rows.filter(r=>r.id!==exclude)" :key="row.id" data-choice class="list-row"
        :class="{active:row.id===selected||i===active}" :aria-pressed="row.id===selected" @click="emit('choose',row)">
        <span class="iq-stretch"><b class="iq-overflow">{{row.title}}</b><small class="iq-overflow">{{sourcePlace(row.source)}}</small></span>
        <Check v-if="row.id===selected"/>
      </button>
      <small v-if="loading">正在查找…</small>
      <div v-else-if="error" class="iq-row"><span class="error-text">{{error}}</span><button class="link" @click="load()">重试</button></div>
      <button v-else-if="rows.length<total" class="link" @click="load(true)">查看更多</button>
      <small v-else-if="!rows.some(r=>r.id!==exclude)">{{query?'没有找到匹配的问题。':'这里还没有其他问题。'}}</small>
    </div>
  </div>
</template>
<style scoped>
.iq-picker .iq-menu{max-height:min(27vh,260px);overflow:auto;overscroll-behavior:contain;padding-top:7px}
.iq-picker .iq-menu>button{padding:9px 12px}
.iq-picker .iq-menu>small{display:block;padding:8px 2px}
.iq-picker .iq-menu>button b{font-weight:500;white-space:normal}
.iq-picker .iq-menu>button small{font-size:12px;white-space:normal}
</style>
