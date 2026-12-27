<script setup lang="ts">
import {computed,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowUpRight,BookOpen,BookmarkPlus,MessagesSquare} from 'lucide-vue-next'
import {
  canOpenInquirySource,captureInquiry,changeClue,inquiryError,inquiryFocus,inquiryPreview,
  openInquiry,openInquirySource,readInquirySource,sourcePlace,inquiryDate,
  type InquiryPreview as Preview,type InquiryClue
} from '../inquiry'
import InquiryOverlay from './InquiryOverlay.vue'

const props=defineProps<{item:NonNullable<typeof inquiryPreview.value>}>()
const source=computed(()=>props.item.source),clue=computed(()=>props.item.clue)
const detail=shallowRef<Preview>(),error=ref(''),feedback=ref(''),loading=ref(false),saving=ref(false)
let controller:AbortController|undefined
const daily=computed(()=>source.value.kind==='daily'&&!!(source.value.channel&&source.value.date&&source.value.issue))
const original=computed(()=>daily.value&&source.value.mark!=='随手记')
const canOpen=computed(()=>canOpenInquirySource(source.value)&&
  (!daily.value||!!detail.value?.available&&!!(detail.value.paragraph||!source.value.quote)))
const live=computed(()=>detail.value?.source||source.value)
const activeId=computed(()=>props.item.questionId||inquiryFocus.value?.id)
function close(){inquiryPreview.value=undefined}
async function load(){
  controller?.abort()
  const request=controller=new AbortController()
  detail.value=undefined;error.value='';feedback.value='';loading.value=false
  const item=props.item
  if(!daily.value)return
  loading.value=true
  try{
    const result=await readInquirySource(item.source,request.signal)
    if(request.signal.aborted)return
    detail.value=result
    if(item.clue?.state==='new'&&result.available&&result.paragraph){
      try{await changeClue(item.clue,'seen')}catch(e){if(!request.signal.aborted)feedback.value=inquiryError(e)}
    }
  }catch(e){if(!request.signal.aborted)error.value=inquiryError(e)}
  finally{if(!request.signal.aborted)loading.value=false}
}
watch(()=>props.item,load,{immediate:true})
onBeforeUnmount(()=>controller?.abort())
function openText(){
  if(!canOpen.value)return
  const link=live.value
  if(clue.value)inquiryFocus.value={id:clue.value.inquiryId,title:clue.value.title}
  close();openInquirySource(link)
}
function openQuestion(){
  const id=activeId.value
  if(id){close();openInquiry(id)}
}
async function respond(item:InquiryClue,state:'later'|'dismissed'|'muted'){
  if(saving.value)return
  saving.value=true
  try{await changeClue(item,state);close()}
  catch(e){feedback.value=inquiryError(e)}
  finally{saving.value=false}
}
</script>
<template>
  <InquiryOverlay :title="original?'原文回查':'查看记录'" wide :locked="saving" @close="!saving&&close()">
    <div class="iq-column iq-source-head">
      <small class="iq-caption">{{daily?'每日阅读 · 临时查阅':'当时保存的来源'}}</small>
      <h2>{{source.title}}</h2>
      <span class="iq-metadata">{{sourcePlace({...source,title:''})}}</span>
    </div>
    <section v-if="clue" class="iq-column iq-hint">
      <span class="iq-metadata">你在 {{inquiryDate(clue.createdAt)}} 问过</span>
      <button class="iq-inline" @click="openQuestion">{{clue.title}}</button>
      <p>{{clue.reason}}</p>
      <details v-if="clue.current||clue.initial||clue.origin">
        <summary>查看当时的想法和出处</summary>
        <p v-if="clue.origin" class="iq-metadata">{{sourcePlace(clue.origin)}}</p>
        <p class="iq-prose">{{clue.current||clue.initial}}</p>
      </details>
    </section>
    <p v-if="loading" class="iq-subtle">正在核对原始出处…</p>
    <div v-if="error" role="alert" class="iq-row"><span class="error-text">{{error}}</span><button class="link" @click="load">重新核对</button></div>
    <div v-if="detail?.notice" class="iq-hint">{{detail.notice}}</div>
    <template v-if="detail?.available&&detail.paragraph">
      <div class="iq-column iq-original">
        <p v-if="detail.before" class="iq-prose iq-subtle">{{detail.before}}</p>
        <blockquote class="iq-prose iq-quote">{{detail.paragraph}}</blockquote>
        <p v-if="detail.after" class="iq-prose iq-subtle">{{detail.after}}</p>
      </div>
    </template>
    <div v-if="source.quote&&(!detail?.available||!detail.paragraph||detail.changed||detail.paragraph!==source.quote)" class="iq-column">
      <small class="iq-caption">{{original?'原来保存的选段':source.kind==='personal'?'手录内容':daily?'我的随手记':'原始记录'}}</small>
      <blockquote class="iq-prose iq-quote">{{source.quote}}</blockquote>
    </div>
    <p v-if="!daily&&!canOpen&&source.kind!=='personal'" class="iq-metadata">这条记录没有可定位的来源，仅显示保存时的内容。</p>
    <details v-if="detail?.body"><summary>{{detail.available?'展开更多上下文':'查看当前全文，手动核对原句'}}</summary><p class="iq-prose">{{detail.body}}</p></details>
    <p v-if="daily" class="iq-metadata">临时查阅不会更改阅读进度、完成状态或作答记录。</p>
    <div v-if="clue" class="iq-row">
      <button class="link" :disabled="saving" @click="respond(clue,'later')">暂时放下</button>
      <button class="link" :disabled="saving" @click="respond(clue,'dismissed')">不相关</button>
      <button class="link" :disabled="saving" @click="respond(clue,'muted')">不再提醒这条线索</button>
    </div>
    <p v-if="feedback" role="alert" class="error-text">{{feedback}}</p>
    <template #actions>
      <button v-if="activeId" class="link" @click="openQuestion"><MessagesSquare/>回到问题</button>
      <span class="iq-stretch"/>
      <button v-if="canOpen" @click="openText"><BookOpen/>{{daily?'定位到全文':'打开来源'}}<ArrowUpRight/></button>
      <button v-if="clue||!item.questionId" class="primary" :disabled="saving||loading||daily&&!canOpen"
        @click="captureInquiry(source.clipId?source:live,'evidence',{questionId:activeId})"><BookmarkPlus/>补到我的问题</button>
      <button v-else @click="close">返回</button>
    </template>
  </InquiryOverlay>
</template>
<style scoped>
.iq-source-head,.iq-hint{gap:6px}
.iq-original{border-block:1px solid var(--ui-line);padding:21px 0}
.iq-original .iq-prose{font-size:17px;line-height:1.95}
.iq-original .iq-subtle{font-size:15px}
</style>
