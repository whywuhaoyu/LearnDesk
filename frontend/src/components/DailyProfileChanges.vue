<script setup lang="ts">
import {computed,ref,shallowRef,watch} from 'vue'
import {ArrowRight,ChevronDown} from 'lucide-vue-next'
import {
  getInquiry,inquiryDate,inquiryError,inquiryGeneration,inquiryReady,inquiryUpdates,listInquiries,
  openInquiry,previewInquirySource,sourcePlace,type InquiryDetail,type InquirySource,type InquirySummary
} from '../inquiry'

const props=defineProps<{from:string;today:string;generation:string}>()
const busy=ref(false),error=ref(''),retry=ref(0),total=ref(0)
const changes=shallowRef<InquirySummary[]>([])
const selected=ref(''),detail=shallowRef<InquiryDetail>(),detailError=ref('')
const sources=computed(()=>detail.value?.evidence.filter(e=>!e.removed)||[])
const previous=computed(()=>detail.value?.versions.filter(v=>v.kind==='explain').at(-2))
let pageRequest:AbortController|undefined,detailRequest:AbortController|undefined

function sourceLabel(source:InquirySource){
  if(source.kind!=='daily')return sourcePlace(source)
  return ['《'+source.title+'》',source.question?'第 '+source.question+' 题':source.section].filter(Boolean).join(' · ')
}
// 只分页读取有正式解释的未归档问题。筛选的是问题更新时间，不把它当成解释版本时间。
async function load(){
  if(busy.value||!inquiryReady.value||props.generation!==inquiryGeneration.value)return
  const request=pageRequest=new AbortController()
  busy.value=true;error.value=''
  try{
    const result=await listInquiries({view:'explained',fromDay:props.from,toDay:props.today,limit:3,offset:changes.value.length},request.signal)
    if(request.signal.aborted)return
    changes.value=[...changes.value,...result.items];total.value=result.total
  }catch(e){if(!request.signal.aborted)error.value=inquiryError(e)}
  finally{if(!request.signal.aborted)busy.value=false}
}
async function expand(row:InquirySummary){
  detailRequest?.abort()
  detail.value=undefined;detailError.value=''
  if(selected.value===row.id){selected.value='';return}
  selected.value=row.id
  const request=detailRequest=new AbortController()
  try{
    const result=await getInquiry(row.id,request.signal)
    if(request.signal.aborted)return
    if(result.revision!==row.revision){detailError.value='问题已有更新，请刷新后再对照。';return}
    detail.value=result
  }catch(e){if(!request.signal.aborted)detailError.value=inquiryError(e)}
}
watch([()=>props.from,()=>props.today,()=>props.generation,inquiryGeneration,inquiryReady,inquiryUpdates,retry],(_,__,cleanup)=>{
  busy.value=false;error.value='';changes.value=[];total.value=0;selected.value='';detail.value=undefined
  cleanup(()=>{pageRequest?.abort();detailRequest?.abort()})
  void load()
},{immediate:true})
</script>

<template>
  <p v-if="!inquiryReady||inquiryGeneration!==generation" class="muted">暂时无法读取当前资料库的个人问题。</p>
  <p v-else-if="!busy&&!error&&!changes.length" class="muted">
    {{from?'这段时间更新的问题中，还没有可对照的解释。':'未归档的问题中，还没有可对照的解释。'}}
    <button class="link" @click="openInquiry()">查看我的问题<ArrowRight/></button>
  </p>
  <article v-for="row in changes" :key="row.id" class="profile-change">
    <header>
      <h3><button class="plain" @click="openInquiry(row.id)">{{row.title}}</button></h3>
      <button v-if="row.source" class="link" :title="sourcePlace(row.source)"
        @click="previewInquirySource(row.source,row.id)">{{sourceLabel(row.source)}}</button>
      <button v-if="row.evidenceCount||!row.initial" class="link" :aria-expanded="selected===row.id"
        @click="expand(row)">{{selected===row.id?'收起':row.evidenceCount?'查看 '+row.evidenceCount+' 条证据':'核对旧版解释'}}<ChevronDown/></button>
    </header>
    <div class="profile-comparison">
      <div>
        <small>{{!row.initial&&detail?.id===row.id&&previous?'上一版解释':'最初理解'}}</small>
        <p>{{row.initial||(detail?.id===row.id&&previous?.text)||'没有留下最初的想法。'}}</p>
      </div>
      <div>
        <small>当前理解　{{row.status==='verified'?'已验证 · ':''}}问题更新于 {{inquiryDate(row.updatedAt)}}</small>
        <p>{{row.current}}</p>
      </div>
    </div>
    <div v-if="selected===row.id" class="profile-refs">
      <small v-if="detailError" role="alert">{{detailError}} <button class="link" @click="retry++">刷新</button></small>
      <small v-else-if="!detail" role="status">正在核对问题记录…</small>
      <template v-else>
        <small v-if="!row.initial&&!previous">只保存过一版解释，还没有更早的版本可对照。</small>
        <button v-for="e in sources.slice(0,4)" :key="e.id" class="link"
          @click="previewInquirySource(e.source,row.id)">{{e.relation}} · {{sourceLabel(e.source)}}</button>
        <button v-if="sources.length>4" class="link" @click="openInquiry(row.id)">查看全部证据<ArrowRight/></button>
      </template>
    </div>
  </article>
  <p v-if="busy" role="status" class="muted">正在核对保存过的解释…</p>
  <p v-else-if="error" role="alert" class="muted">{{error}} <button class="link" @click="load">重试</button></p>
  <button v-else-if="changes.length<total" class="link more" @click="load">更多理解变化<ChevronDown/></button>
</template>

<style scoped>
.profile-change{background:var(--paper);border:1px solid var(--ui-line);border-radius:6px;padding:16px 20px 20px;min-width:0}
.profile-change+.profile-change{margin-top:16px}
.profile-change header{display:flex;align-items:baseline;flex-wrap:wrap;gap:5px 16px;border-bottom:1px solid var(--ui-line);padding-bottom:12px;margin-bottom:16px}
.profile-change h3{flex:1 1 250px;min-width:0}
.profile-change button{white-space:normal;text-align:left;overflow-wrap:anywhere;padding:3px 0}
.profile-change h3 button{font-weight:650;font-size:16px}
.profile-change header .link,.profile-change small{font-size:13px}
.profile-comparison{display:grid;grid-template-columns:1fr 1fr;gap:24px}
.profile-comparison>div{min-width:0}
.profile-comparison>div+div{border-left:1px solid var(--ui-line);padding-left:24px}
.profile-comparison small{color:var(--copper)}
.profile-comparison>div+div small{color:var(--pine)}
.profile-comparison p{user-select:text;white-space:pre-wrap;margin:6px 0 0;line-height:1.85}
.profile-comparison>div:first-child p{color:var(--ui-muted)}
.profile-refs{display:flex;align-items:flex-start;flex-direction:column;border-top:1px solid var(--ui-line);margin-top:16px;padding-top:12px}
.profile-change [aria-expanded=true] svg{transform:rotate(180deg)}
.more{margin-top:10px}
@container daily (max-width:640px){
  .profile-comparison{grid-template-columns:minmax(0,1fr);gap:12px}
  .profile-comparison>div+div{border:0;border-top:1px solid var(--ui-line);padding:12px 0 0}
}
</style>
