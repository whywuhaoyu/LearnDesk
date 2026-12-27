<script setup lang="ts">
import {computed,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowRight,BookMarked} from 'lucide-vue-next'
import {
  changeClue,inquiryError,inquiryGeneration,inquiryReady,inquiryUpdates,listInquiryClues,openInquiry,previewInquiryClue,
  type InquiryClue,type InquiryPreferences
} from '../inquiry'

const props=defineProps<{
  surface:'home'|'reader'
  article?:{date:string;issue:string;channel:string;version?:string}
  focus?:boolean;hiddenAnswers?:boolean;condensed?:boolean
}>()
const emit=defineEmits<{markers:[items:InquiryClue[]]}>()
const rows=shallowRef<InquiryClue[]>([]),prefs=shallowRef<InquiryPreferences>()
const expanded=ref(false),open=ref(false),saving=ref(false),error=ref('')
const visible=computed(()=>inquiryReady.value&&!!prefs.value?.enabled&&
  (props.surface==='home'?prefs.value.home:prefs.value.daily&&!(props.focus&&prefs.value.hideInFocus)))
const clues=computed(()=>visible.value?rows.value:[])
let request:AbortController|undefined
watch([clues,()=>props.hiddenAnswers],()=>emit('markers',props.hiddenAnswers?[]:clues.value),{immediate:true})
watch([inquiryReady,inquiryGeneration,inquiryUpdates,()=>props.article,()=>props.surface,
  ()=>props.article?.version,()=>props.article?.date,()=>props.article?.issue,()=>props.article?.channel],async()=>{
  request?.abort()
  const controller=request=new AbortController(),article=props.article
  rows.value=[];expanded.value=false;error.value=''
  if(!inquiryReady.value||props.surface==='reader'&&!article)return
  try{
    const result=await listInquiryClues({scope:props.surface==='home'?'home':'daily',date:article?.date,
      issue:article?.issue,channel:article?.channel},controller.signal)
    if(controller.signal.aborted)return
    prefs.value=result.preferences
    rows.value=result.items.filter(c=>c.state==='new'||(props.surface==='reader'&&c.state==='seen'))
  }catch{/* 线索是附加内容。临时离线时保持原有的阅读与首页流程。 */}
},{immediate:true})
onBeforeUnmount(()=>{request?.abort();emit('markers',[])})
async function later(item:InquiryClue){
  if(saving.value)return
  saving.value=true
  try{await changeClue(item,'later')}catch(e){error.value=inquiryError(e)}finally{saving.value=false}
}
</script>
<template>
  <aside v-if="clues.length" class="ui iq iq-clue" :class="surface" aria-label="与你的问题有关">
    <button v-if="condensed&&!hiddenAnswers" class="link compact-clues" :aria-expanded="open" @click="open=!open">
      <BookMarked/>你曾经问过 · {{clues.length}} 条线索　{{open?'收起':'展开'}}
    </button>
    <div v-else class="iq-row iq-caption"><BookMarked/>{{surface==='home'?'你的问题有了新线索':'你曾经问过'}}</div>
    <p v-if="hiddenAnswers" class="iq-subtle">这篇文章与你的个人记录有关。独立尝试三题后，可在这里回看。</p>
    <template v-else-if="!condensed||open">
      <section v-for="clue in clues.slice(0,expanded?clues.length:1)" :key="clue.id">
        <button class="iq-inline" @click="openInquiry(clue.inquiryId)">{{clue.title}}</button>
        <p class="iq-subtle">{{clue.reason}}</p>
        <div class="iq-row">
          <button class="link" @click="previewInquiryClue(clue)">看看这一段 <ArrowRight/></button>
          <button class="link" @click="openInquiry(clue.inquiryId)">回到我的问题</button>
          <button class="link iq-subtle" :disabled="saving" @click="later(clue)">暂时放下</button>
        </div>
      </section>
      <button v-if="clues.length>1" class="link" @click="expanded=!expanded">{{expanded?'收起其他线索':'另有 '+(clues.length-1)+' 条线索'}}</button>
      <small v-if="error" role="alert" class="error-text">{{error}}</small>
    </template>
  </aside>
</template>
<style scoped>
.ui.iq.iq-clue{margin-block:15px;padding:1px 0 1px 17px;border-inline-start:2px solid var(--iq-brass);text-align:left}
.ui.iq.iq-clue .iq-caption{gap:7px;margin-bottom:5px}
.ui.iq.iq-clue .compact-clues{font-size:14px;font-weight:500}
.ui.iq.iq-clue .iq-inline{color:var(--ui-ink);font-weight:600;font-size:16px;line-height:1.7}
.ui.iq.iq-clue .link{padding:3px 1px}
.ui.iq.iq-clue p{margin:4px 0}
.ui.iq.iq-clue section+section{border-top:1px solid var(--ui-line);padding-top:10px;margin-top:10px}
</style>
