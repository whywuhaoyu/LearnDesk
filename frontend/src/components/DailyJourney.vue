<script setup lang="ts">
import {computed,onUnmounted,ref,shallowRef,watch} from 'vue'
import {ArrowRight} from 'lucide-vue-next'
import {api} from '../api'
import {date} from '../types'
import {clipLocator,dailyError,dimensions,trail,target,type DailyArticle,type DailyItem,type DailyTarget} from '../daily'
import {inquiryReady,inquiryStates,inquiryUpdates,listInquiries,openInquiry,type InquirySummary} from '../inquiry'

const props=defineProps<{item:DailyItem;generation:string}>()
const emit=defineEmits<{article:[entry:DailyTarget]}>()
const record=shallowRef<DailyArticle>(),error=ref(''),busy=ref(false)
const linked=shallowRef<InquirySummary[]>([]),total=ref(0),questionsError=ref(''),loadingLinks=ref(false)
let opening:AbortController|undefined,searching:AbortController|undefined
const timeline=computed(()=>record.value?.questions.flatMap((q,i)=>q.events.map(e=>({
  ...e,number:i,description:trail({...q,draft:'',events:[e]})
}))).sort((a,b)=>a.at.localeCompare(b.at))||[])

/** 只读当前篇的真实操作。原文离线时也可查看仍保存在本机的个人问题。 */
async function load(){
  opening?.abort()
  const item=props.item
  record.value=undefined;error.value='';busy.value=false
  if(!item.available)return
  const request=opening=new AbortController()
  busy.value=true
  try{
    const doc=await api<DailyArticle>('/daily/'+item.date+'?issue='+encodeURIComponent(item.issue),undefined,request.signal)
    if(request.signal.aborted)return
    if(doc.generation!==props.generation||doc.channel!==item.channel||doc.issue!==item.issue||doc.date!==item.date||
       doc.version!==item.version||doc.contentVersion!==item.contentVersion||doc.revision!==item.revision)
      throw Error('这篇文章或你的记录已有变化，请刷新目录后再核对。')
    record.value=doc
  }catch(e){if(!request.signal.aborted)error.value=dailyError(e)}
  finally{if(!request.signal.aborted)busy.value=false}
}
async function loadLinks(more=false){
  searching?.abort()
  if(!more){linked.value=[];total.value=0}
  questionsError.value='';loadingLinks.value=false
  if(!inquiryReady.value)return
  const request=searching=new AbortController()
  loadingLinks.value=true
  try{
    const {date,channel,issue}=props.item
    const result=await listInquiries({view:'any',source:'daily',channel,sourceDate:date,issue,offset:linked.value.length,limit:12},request.signal)
    if(request.signal.aborted)return
    if(result.generation!==props.generation)throw Error('资料库已切换，请重新查看这篇文章。')
    linked.value=[...linked.value,...result.items];total.value=result.total
  }catch(e){if(!request.signal.aborted)questionsError.value=dailyError(e)}
  finally{if(!request.signal.aborted)loadingLinks.value=false}
}
watch(()=>props.item,load,{immediate:true})
watch([()=>props.item,inquiryReady,inquiryUpdates],()=>loadLinks(),{immediate:true})
onUnmounted(()=>{opening?.abort();searching?.abort()})
</script>

<template>
  <section class="journey" aria-label="当时的想法与记录">
    <small v-if="busy" role="status">正在核对本机记录…</small>
    <small v-else-if="error" role="alert">{{error}} <button class="link" @click="load">重试</button></small>
    <template v-if="record">
      <h4 v-if="record.guess!==null">读前判断</h4>
      <p v-if="record.guess!==null">{{record.guesses[record.guess]||'还拿不准'}}</p>
      <template v-if="timeline.length">
        <h4>从第一次尝试到最近一次作答</h4>
        <ol>
          <li v-for="step in timeline" :key="step.id">
            <time>{{date(step.at,'compact')}}</time>
            <button class="link" @click="emit('article',{...target(item,'read'),preview:true,locate:{question:step.number+1,version:record.version,quote:record.questions[step.number].title}})">
              {{dimensions[step.number]}}<ArrowRight/>
            </button>
            <span>{{step.description}}</span>
          </li>
        </ol>
      </template>
      <template v-if="record.clips.length">
        <h4>摘录与当时的想法</h4>
        <details v-for="clip in record.clips" :key="clip.id">
          <summary>{{clip.section||'文章摘录'}} · {{clip.quote.length>40?clip.quote.slice(0,40)+'…':clip.quote}}</summary>
          <blockquote>{{clip.quote}}</blockquote>
          <p v-if="clip.thought">我的想法　{{clip.thought}}</p>
          <button class="link" @click="emit('article',{...target(item,'read'),preview:true,locate:clipLocator(clip)})">对照原段<ArrowRight/></button>
        </details>
      </template>
      <small v-if="record.guess===null&&!record.clips.length&&!timeline.length">还没有保存读前判断、作答或摘录，暂时无法比较理解变化。</small>
    </template>
    <template v-if="inquiryReady&&linked.length">
      <h4>关联的问题</h4>
      <div v-for="question in linked" :key="question.id" class="related">
        <button class="link" @click="openInquiry(question.id)">{{question.title}}<ArrowRight/></button>
        <small>{{question.archived?'已归档':question.paused?'暂时放下':inquiryStates[question.status]}} · {{question.evidenceCount}} 条证据</small>
        <p v-if="question.initial">最初的想法　{{question.initial}}</p>
        <p v-if="question.current">目前的解释　{{question.current}}</p>
      </div>
      <button v-if="total>linked.length" class="link" :disabled="loadingLinks" @click="loadLinks(true)">更多问题</button>
    </template>
    <small v-if="questionsError" role="alert">{{questionsError}} <button class="link" @click="loadLinks()">重新查找</button></small>
  </section>
</template>

<style scoped>
.journey{margin:16px 0 0;border-left:2px solid var(--copper,var(--ui-line));padding:5px 0 6px 22px;font-size:15px}
.journey h4{font-size:15px;margin:20px 0 8px}
.journey h4:first-child{margin-top:0}
.journey ol{padding:0;list-style:none}
.journey li{display:flex;gap:6px 16px;align-items:center;flex-wrap:wrap;line-height:1.75}
.journey time{font-size:13px;font-variant-numeric:tabular-nums;color:var(--ui-muted)}
.journey p,.journey blockquote{margin:5px 0;white-space:pre-wrap;line-height:1.8;user-select:text}
.journey blockquote{font-family:var(--folio-serif,serif);font-size:17px}
.journey details{margin:9px 0;line-height:1.7}
.journey summary{cursor:pointer;color:var(--ui-accent)}
.journey button{white-space:normal;text-align:left}
.journey .related{margin-bottom:14px}
.journey .related small{display:block;margin:2px 0 6px}
</style>
