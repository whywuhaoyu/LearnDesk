<script setup lang="ts">
import {protectDraft} from '../studyDrafts'
import {computed,ref} from 'vue'
import {ArrowLeft,Check,ClipboardCopy,ExternalLink} from 'lucide-vue-next'
import type {Detail,LessonState} from '../course'
import {native} from '../api'
const props=defineProps<{detail:Detail;save:(path:string,changes:Record<string,unknown>)=>Promise<LessonState>}>()
const emit=defineEmits<{evidence:[];back:[];message:[s:string]}>()
const l=props.detail.lesson
const result=ref(props.detail.record.lab?.result||''),reflection=ref(props.detail.record.lab?.reflection||'')
const checked=ref(!!props.detail.record.lab?.completed),busy=ref(false),show=ref(checked.value),error=ref('')
const steps=l.action.split(/[\n。]+/).map(x=>x.trim()).filter(Boolean)
const pass=computed(()=>!l.expected||l.expected.trim()===result.value.trim())
const edited=computed(()=>result.value!==(props.detail.record.lab?.result||'')||reflection.value!==(props.detail.record.lab?.reflection||'')||checked.value!==!!props.detail.record.lab?.completed)
const fieldName=!!l.expected&&l.action.includes('字段名')
protectDraft('课堂实验',()=>edited.value?[result.value,reflection.value]:undefined)
const priorChanged=computed(()=>!!props.detail.record.lab?.completed&&!pass.value&&checked.value)
const confirmReset=ref(false),reflectionInput=ref<HTMLTextAreaElement>()
let pending:Promise<void>|undefined
function revise(){checked.value=false;show.value=false;confirmReset.value=false}
async function copyReflection(){
  try{await navigator.clipboard.writeText(reflection.value);emit('message','已复制本次复盘')}
  catch{reflectionInput.value?.select();error.value='请按 Ctrl+C 复制选中的复盘文字。'}
}
function keepOriginal(){
  const prior=props.detail.record.lab
  if(!prior||!priorChanged.value||busy.value)return
  if(!confirmReset.value){confirmReset.value=true;return}
  result.value=prior.result;reflection.value=prior.reflection;checked.value=prior.completed
  show.value=true;confirmReset.value=false;error.value=''
  emit('message','已恢复原实验记录')
}
async function flush(){
  if(pending)return pending
  if(!edited.value)return
  if(priorChanged.value)throw Error('原记录与当前预期不同。请先重新核对结果，或保留原记录。')
  busy.value=true
  pending=props.save('/labs',{result:result.value,reflection:reflection.value,completed:checked.value&&pass.value})
    .then(()=>{error.value=''})
    .catch(e=>{error.value=String(e);throw e})
    .finally(()=>{busy.value=false;pending=undefined})
  return pending
}
async function saveLab(){
  if(busy.value||!edited.value)return
  try{await flush();emit('message','实验记录已保存')}catch(e){error.value=String(e)}
}
async function copy(){
  try{await navigator.clipboard.writeText(l.code||'');emit('message','已复制代码片段')}catch{error.value='请选中代码后按 Ctrl+C 复制。'}
}
async function original(url:string){
  if(window.__TAURI__)await native('open_web_link',{url}).catch(e=>error.value=String(e))
  else window.open(url,'_blank','noopener,noreferrer')
}
function recoveryText(){
  if(!edited.value)return ''
  return ['实验结果',result.value,'个人复盘',reflection.value,checked.value?'本人已核对':'尚未确认'].join('\n')
}
defineExpose({flush,recoveryText})
</script>
<template>
  <div class="ui ld-lab">
    <main>
      <div class="row between wrap"><h1>{{l.title}}</h1><small class="kicker">实践学习</small></div>
      <p v-if="l.goal">{{l.goal}}</p>
      <p class="lab-boundary">请在自己的练习环境中验证。知习{{l.expected?'只比对输入文字并保存复盘':'只保存你的观察和自评'}}，不会运行代码或请求接口。</p>
      <div v-if="l.example" class="lab-section"><h3>{{/^(GET|POST|PUT|DELETE|PATCH)\s/.test(l.example)?'接口与输入':'示例与输入'}}</h3><code>{{l.example}}</code></div>
      <div v-if="l.guide" class="lab-section"><h3>{{l.guide.includes('模拟工单')?'模拟工单':'任务背景'}}</h3><p>{{l.guide}}</p></div>
      <div v-if="l.code" class="lab-section">
        <div class="row between"><h3>示例代码</h3><button class="plain" @click="copy"><ClipboardCopy/>复制</button></div>
        <pre>{{l.code}}</pre>
      </div>
      <div v-if="l.prerequisite||l.resources.some(r=>r.url)" class="lab-section"><h3>准备与参考</h3><p v-if="l.prerequisite">{{l.prerequisite}}</p>
        <button v-for="r in l.resources.filter(r=>r.url)" :key="r.id" class="link" @click="original(r.url!)"><ExternalLink/>{{r.title}}</button>
      </div>
    </main>
    <aside>
      <div class="stack">
        <template v-if="steps.length">
          <h3>实验步骤</h3>
          <p class="lab-step" v-for="(step,n) in steps" :key="n"><span>{{n+1}}</span>{{step}}</p>
          <hr class="rule">
        </template>
        <h3>输入实验结果</h3>
        <label v-if="l.expected&&!l.expected.includes('\n')" class="muted">{{fieldName?'请输入响应里缺失的字段名':'请填写需要核对的结果'}}，区分大小写
          <input v-model="result" :disabled="busy" maxlength="200000" aria-label="实验结果" @input="revise" :placeholder="fieldName?'字段名':'实际结果'">
        </label>
        <textarea v-else v-model="result" rows="4" :disabled="busy" maxlength="200000" @input="revise" aria-label="实验结果" placeholder="记录脱敏响应、测试结果或实际观察到的现象"></textarea>
        <div class="row between"><h3>{{l.expected?'核对预期结果':'对照完成条件'}}</h3><button :class="{primary:!show}" :disabled="busy||!result.trim()" @click="show=true">核对预期</button></div>
        <div class="check-result" role="status">
          <p v-if="!show">填写实际结果后，与验收条件逐项核对。</p>
          <p v-else-if="priorChanged">原记录与当前预期不同。修改结果后可重新核对，或保留原记录。</p>
          <p v-else-if="!pass" class="error-text">{{fieldName?'字段名与工单不符，请核对错误提示里的字段和大小写。':'输入与课程预期不一致，请检查内容、顺序和大小写。'}}</p>
          <template v-else>
            <strong>{{l.expected?'文字与预期一致，仍需本人验证':'请自行对照实际结果'}}</strong>
            <p>{{l.check||'请检查记录的结果是否符合任务目标。'}}</p>
          </template>
        </div>
        <label v-if="show&&pass" class="row"><input type="checkbox" v-model="checked" :disabled="busy||!result.trim()">我已核对实际结果，标记为完成</label>
        <label>个人复盘<textarea ref="reflectionInput" v-model="reflection" :disabled="busy" maxlength="200000" rows="3" placeholder="哪条证据支持判断？还有哪些条件需要验证？" @input="confirmReset=false"></textarea></label>
        <div v-if="priorChanged&&edited" class="stack">
          <p v-if="confirmReset" role="alert">将放弃本次修改并恢复原记录。需要保留新文字时，请先复制复盘。</p>
          <div class="row wrap">
            <button class="link" v-if="reflection" @click="copyReflection">复制本次复盘</button>
            <button v-if="confirmReset" @click="confirmReset=false">取消</button>
            <button @click="keepOriginal">{{confirmReset?'放弃修改，恢复原记录':'保留原记录'}}</button>
          </div>
        </div>
        <p v-if="error" role="alert" class="error-text">{{error}}</p>
      </div>
      <div class="lab-footer row between wrap">
        <button class="plain" :disabled="busy" @click="emit('back')"><ArrowLeft/>课堂</button>
        <small role="status">{{busy?'正在保存…':edited?'有修改':detail.record.lab?checked?'已保存 · 本人核对':'已保存 · 待自查':'尚未保存'}}</small>
        <button v-if="detail.record.lab" class="link" :disabled="edited||busy" title="使用本节已保存的实验结果和复盘" @click="emit('evidence')">用实验补充证据</button>
        <button :class="{primary:edited&&show&&!priorChanged}" :disabled="busy||!edited||priorChanged" @click="saveLab"><Check/>保存复盘</button>
      </div>
    </aside>
  </div>
</template>
<style scoped>
.ld-lab{display:grid;grid-template-columns:minmax(0,1.28fr) minmax(340px,1fr);flex:1;min-height:0;overflow:hidden}
.ld-lab>main,.ld-lab>aside{overflow:auto;min-width:0;min-height:0;padding:30px clamp(20px,2.5vw,44px)}
.ld-lab h1{font-size:22px;overflow-wrap:anywhere}.ld-lab p{font-size:15px;line-height:1.85;white-space:pre-wrap;overflow-wrap:anywhere}
.ld-lab>main>p{margin:12px 0;color:var(--ui-muted)}
.ld-lab>main .lab-boundary{font-size:14px;line-height:1.75;padding-left:12px;border-left:2px solid var(--ui-accent);margin:15px 0 21px}
.ld-lab .lab-section button.link{white-space:normal;text-align:left;overflow-wrap:anywhere;justify-self:start}
.lab-section{border-top:1px solid var(--ui-line);padding:18px 0;display:grid;gap:12px}
.lab-section code,.lab-section pre{font:14px/1.7 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;padding:14px 16px;border:1px solid var(--ui-line);border-radius:7px;background:var(--nav-bg);min-width:0}
.lab-section code{color:var(--ui-accent);justify-self:start;padding:5px 9px}
.ld-lab>aside{border-left:1px solid var(--ui-line);padding-bottom:0;display:flex;flex-direction:column}
.lab-step{display:flex;gap:10px;align-items:baseline}
.lab-step span{flex:none;font-size:12px;text-align:center;border-radius:50%;background:var(--chosen);color:var(--ui-accent);width:22px;line-height:22px}
.check-result{padding:12px 15px;background:var(--nav-bg);border-radius:6px}
.lab-footer{margin-top:auto;position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:16px 0}
.ld-lab>aside>.stack{padding-bottom:24px;flex:none}
@media(max-width:830px){.ld-lab{display:block;overflow:auto}.ld-lab>main,.ld-lab>aside{overflow:visible;border:0}}
</style>
