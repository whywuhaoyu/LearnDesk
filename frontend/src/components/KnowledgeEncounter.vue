<script setup lang="ts">
import {onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {
  canOpenInquirySource,captureInquiry,getEncounter,getInquiry,inquiryDay,inquiryError,inquiryGeneration,inquiryMessage,inquiryReady,inquiryUpdates,
  openInquiry,openInquirySource,previewInquirySource,type Encounter
} from '../inquiry'

const props=defineProps<{courseId?:string;today:string}>()
const item=shallowRef<Encounter>(),card=ref<HTMLElement>()
const key=()=>'learndesk.encounter.'+inquiryGeneration.value
const captions={inquiry:'记下的问题',clip:'文章中的摘录',hint:'曾用提示的检验题'}
let observer:IntersectionObserver|undefined,visible=false,recorded=false
let lookup:AbortController|undefined
function remember(id?:string){
  try{localStorage.setItem(key(),JSON.stringify({at:Date.now(),id}))}catch{}
  recorded=true
}
function recordVisible(){
  if(visible&&item.value&&!recorded&&!document.hidden)remember(item.value.id)
}
watch(card,el=>{
  observer?.disconnect()
  visible=false
  if(!el)return
  observer=new IntersectionObserver(entries=>{
    if(card.value!==el)return
    visible=entries.some(entry=>entry.intersectionRatio>=0.5)
    recordVisible()
  },{threshold:0.5})
  observer.observe(el)
})
document.addEventListener('visibilitychange',recordVisible)
onBeforeUnmount(()=>{
  lookup?.abort()
  observer?.disconnect()
  document.removeEventListener('visibilitychange',recordVisible)
})
watch([inquiryReady,inquiryGeneration,inquiryUpdates,()=>props.courseId,()=>props.today],async(_,__,cleanup)=>{
  item.value=undefined
  if(!inquiryReady.value)return
  let saved:{at?:number;id?:string}={}
  try{saved=JSON.parse(localStorage.getItem(key())||'{}')||{}}catch{}
  const now=Date.now()
  const recent=saved.at&&saved.at<=now&&now-saved.at<7*86400000
  if(recent&&(!saved.id||inquiryDay(new Date(saved.at!).toISOString())!==inquiryDay(new Date(now).toISOString())))return
  recorded=!!recent
  const request=new AbortController()
  cleanup(()=>request.abort())
  try{
    const result=await getEncounter(props.courseId,recent?saved.id:undefined,request.signal)
    if(!request.signal.aborted)item.value=result.item||undefined
  }catch{/* 回顾不可用时仍可正常续课 */}
},{immediate:true})
function view(row:Encounter){
  if(row.kind==='inquiry')openInquiry(row.id)
  else if(row.source)previewInquirySource(row.source)
}
async function origin(row:Encounter){
  lookup?.abort()
  const request=lookup=new AbortController()
  try{
    const {source}=await getInquiry(row.id,request.signal)
    if(request.signal.aborted||item.value!==row)return
    if(!source)return openInquiry(row.id)
    if(source.kind!=='daily'&&canOpenInquirySource(source))openInquirySource(source)
    else previewInquirySource(source,row.id)
  }catch(e){if(!request.signal.aborted)inquiryMessage(inquiryError(e))}
}
function dismiss(){
  remember()
  item.value=undefined
}
</script>

<template>
  <section v-if="item" ref="card" class="old-idea" aria-label="知识偶遇">
    <h3>知识偶遇</h3>
    <small>{{item.date}} · {{captions[item.kind]}}{{item.clues?' · 有新线索':''}}</small>
    <button class="plain idea-title" @click="view(item)"><span>{{item.title}}</span></button>
    <div class="row wrap">
      <button v-if="item.kind==='inquiry'" class="link" @click="openInquiry(item.id,'recall')">重新想一想</button>
      <button v-else-if="item.source" class="link" @click="captureInquiry(item.source)">记下新想法</button>
      <button v-if="item.hasSource" class="link" @click="origin(item)">看看原处</button>
      <button v-else-if="item.source" class="link" @click="previewInquirySource(item.source)">
        {{item.kind==='hint'?'查看原题':'看看原文'}}
      </button>
      <button class="link" @click="dismiss">暂时放下</button>
    </div>
  </section>
</template>

<style scoped>
.old-idea .row{gap:4px}
.old-idea .idea-title{display:block;max-width:100%;padding:8px 0;text-align:left;white-space:normal}
.old-idea .idea-title span{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;line-height:1.7;overflow-wrap:anywhere}
.ui .old-idea .link{font-size:13px}
</style>
