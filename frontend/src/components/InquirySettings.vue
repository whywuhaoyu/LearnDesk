<script setup lang="ts">
import {onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {Check} from 'lucide-vue-next'
import {
  guardInquiryExit,inquiryError,inquiryGeneration,inquiryReady,inquiryUpdates,listInquiries,
  saveInquiryPreferences,type InquiryPreferences
} from '../inquiry'
type Choice=Exclude<keyof InquiryPreferences,'revision'>
const choices:{key:Choice;name:string;detail:string}[]=[
  {key:'enabled',name:'主动寻找问题线索',detail:'仅在当前资料库内查找。关闭后，仍可在问题详情手动检索。'},
  {key:'home',name:'在今天显示重要线索',detail:'首页只突出一项可回到原段的关联。'},
  {key:'daily',name:'在文章中提示相关问题',detail:'读前预测和独立检验期间，隐藏可能透露答案的内容。'},
  {key:'history',name:'记下问题后查找旧内容',detail:'根据已归档的文章，在问题详情里提示可核对的段落。'},
  {key:'solved',name:'继续关注已验证的问题',detail:'新线索不会改变已保存的解释和验证状态。'},
  {key:'hideInFocus',name:'专注阅读时隐藏线索',detail:'退出专注后再查看，正文保持原样。'},
  {key:'encounters',name:'偶尔回看过去的记录',detail:'每周至多一天，在首页重遇一个旧问题、一段摘录或一道曾用过提示的检验题。'}
]
const prefs=shallowRef<InquiryPreferences>(),loading=ref(false),error=ref(''),saved=ref(false)
let request:AbortController|undefined
let saving:Promise<void>|undefined
async function load(){
  request?.abort()
  prefs.value=undefined;error.value='';saved.value=false
  if(!inquiryReady.value)return
  const controller=request=new AbortController()
  loading.value=true
  try{
    const result=await listInquiries({limit:1},controller.signal)
    if(!controller.signal.aborted)prefs.value=result.preferences
  }catch(e){if(!controller.signal.aborted)error.value=inquiryError(e)}
  finally{if(!controller.signal.aborted)loading.value=false}
}
function change(key:Choice,value:boolean){
  if(!prefs.value||saving)return
  const updated={...prefs.value,[key]:value}
  loading.value=true;saved.value=false;error.value=''
  saving=saveInquiryPreferences(updated).then(result=>{
    prefs.value=result;saved.value=true;inquiryUpdates.value++
  }).catch(e=>{
    error.value=inquiryError(e)+' 请重新读取设置，核对本机保存结果。'
    prefs.value=undefined
  }).finally(()=>{saving=undefined;loading.value=false})
}
watch([inquiryReady,inquiryGeneration],load,{immediate:true})
guardInquiryExit(async()=>{await saving})
onBeforeUnmount(()=>request?.abort())
</script>
<template>
  <section class="ui iq iq-settings" aria-label="我的问题与每日阅读">
    <div class="iq-line">
      <h2>我的问题与每日阅读</h2>
      <small v-if="loading" role="status">{{prefs?'正在保存…':'正在读取…'}}</small>
      <small v-else-if="saved" class="iq-confirmed" role="status"><Check/> 已保存到本机</small>
    </div>
    <p class="iq-subtle">问题、个人解释和证据只在本机使用。这些设置不改变每日阅读的反馈授权。</p>
    <p v-if="!inquiryReady" class="iq-hint">当前无法调整个人问题设置。请在资料库就绪并结束计时考试后重试。</p>
    <div v-if="error" class="iq-row"><span class="error-text" role="alert">{{error}}</span><button class="link" @click="load">重新读取</button></div>
    <template v-if="prefs">
      <label v-for="choice in choices" :key="choice.key" class="option-row">
        <div>{{choice.name}}<small>{{choice.detail}}</small></div>
        <input type="checkbox" role="switch" :checked="prefs[choice.key]" :aria-label="choice.name"
          :disabled="loading||choice.key!=='enabled'&&!prefs.enabled||choice.key==='hideInFocus'&&!prefs.daily"
          @change="change(choice.key,($event.target as HTMLInputElement).checked)">
      </label>
    </template>
  </section>
</template>
<style scoped>
.iq-settings>p{margin:9px 0 12px}
.iq-settings svg{vertical-align:middle}
.iq-settings .option-row{cursor:pointer;flex-direction:row;flex-wrap:nowrap;text-align:left;align-items:center}
.iq-settings .option-row>div{flex:1;min-width:0}
.iq-settings .option-row>input{flex:none}
.iq-settings .option-row:has(:disabled){cursor:default}
.iq-settings .option-row input[role=switch]{appearance:none;cursor:pointer;position:relative;border:none;border-radius:25px;width:37px;height:22px;background:color-mix(in srgb,var(--ui-muted) 48%,var(--ui-control));padding:0}
.iq-settings input[role=switch]::before{position:absolute;content:"";width:16px;height:16px;top:3px;left:3px;border-radius:50%;background:white;transition:transform .15s}
.iq-settings .option-row input[role=switch]:checked{background:var(--ui-accent)}
.iq-settings input[role=switch]:checked::before{transform:translateX(15px);background:var(--ui-on-accent)}
.iq-settings input[role=switch]:disabled{opacity:.48;cursor:default}
</style>
