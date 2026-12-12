<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowLeft,Check,ClipboardCopy,ExternalLink} from 'lucide-vue-next'
import type {Detail,LessonState} from '../course'
import {native} from '../api'
const props=defineProps<{detail:Detail;save:(path:string,changes:Record<string,unknown>)=>Promise<LessonState>}>()
const emit=defineEmits<{back:[];message:[s:string]}>()
const l=props.detail.lesson
const result=ref(props.detail.record.lab?.result||''),reflection=ref(props.detail.record.lab?.reflection||'')
const checked=ref(!!props.detail.record.lab?.completed),busy=ref(false),show=ref(checked.value),error=ref('')
const steps=l.action.split(/[\n。]+/).map(x=>x.trim()).filter(Boolean)
const pass=computed(()=>!l.expected||l.expected.trim()===result.value.trim())
const edited=computed(()=>result.value!==(props.detail.record.lab?.result||'')||reflection.value!==(props.detail.record.lab?.reflection||'')||checked.value!==!!props.detail.record.lab?.completed)
async function flush(){
  if(!edited.value)return
  try{
    await props.save('/labs',{result:result.value,reflection:reflection.value,completed:checked.value&&pass.value})
    error.value=''
  }catch(e){error.value=String(e);throw e}
}
async function saveLab(){
  busy.value=true
  try{await flush();emit('message','实验记录已保存')}catch{}finally{busy.value=false}
}
async function copy(){
  try{await navigator.clipboard.writeText(l.code||'');emit('message','已复制代码片段')}catch{error.value='请选中代码后按 Ctrl+C 复制。'}
}
async function original(url:string){
  if(window.__TAURI__)await native('open_web_link',{url}).catch(e=>error.value=String(e))
  else window.open(url,'_blank','noopener,noreferrer')
}
defineExpose({flush})
</script>
<template>
  <div class="ui ld-lab">
    <main>
      <div class="row between wrap"><h1>{{l.title}}</h1><small class="kicker">技术实战</small></div>
      <p>{{l.goal}}</p>
      <div class="lab-section"><h3>接口与输入</h3><code v-if="l.example">{{l.example}}</code></div>
      <div class="lab-section"><h3>模拟工单</h3><p>{{l.guide}}</p></div>
      <div v-if="l.code" class="lab-section">
        <div class="row between"><h3>示例代码</h3><button class="plain" @click="copy"><ClipboardCopy/>复制</button></div>
        <pre>{{l.code}}</pre>
      </div>
      <div class="lab-section"><h3>本地验证</h3><p>{{l.prerequisite||'请在自己的练习工程中完成操作，然后在右侧记录结果。'}}</p>
        <button v-for="r in l.resources.filter(r=>r.url)" :key="r.id" class="link" @click="original(r.url!)"><ExternalLink/>{{r.title}}</button>
      </div>
    </main>
    <aside>
      <div class="stack">
        <h3>实验步骤</h3>
        <p class="lab-step" v-for="(step,n) in steps" :key="n"><span>{{n+1}}</span>{{step}}</p>
        <hr class="rule">
        <h3>输入实验结果</h3>
        <label v-if="l.expected" class="muted">请输入响应里缺失的字段名，区分大小写
          <input v-model="result" aria-label="实验结果" @input="checked=false;show=false" placeholder="字段名">
        </label>
        <textarea v-else v-model="result" rows="4" @input="checked=false" aria-label="实验结果" placeholder="贴入实际响应、测试结果或自己观察到的现象"></textarea>
        <div class="row between"><h3>核对预期结果</h3><button class="primary" :disabled="!result.trim()" @click="show=true">核对预期</button></div>
        <div class="check-result">
          <p v-if="!show">填写实际结果后，与验收条件逐项核对。</p>
          <p v-else-if="!pass" class="error-text">字段名与工单不符，请核对错误提示里的字段和大小写。</p>
          <p v-else>{{l.check||'请自行检查结果是否符合任务目标。'}}</p>
        </div>
        <label v-if="show&&pass" class="row"><input type="checkbox" v-model="checked" :disabled="!result.trim()">已核对，实验通过</label>
        <label>个人复盘<textarea v-model="reflection" rows="3" placeholder="哪个假设需要调整？还可以补哪条用例？"></textarea></label>
        <p v-if="error" role="alert" class="error-text">{{error}}</p>
      </div>
      <div class="lab-footer row between wrap">
        <button class="plain" @click="emit('back')"><ArrowLeft/>课堂</button>
        <small>{{edited?'有修改':detail.record.lab?'已保存':'尚未保存'}}</small>
        <button :disabled="busy||!edited" @click="saveLab"><Check/>保存复盘</button>
      </div>
    </aside>
  </div>
</template>
<style scoped>
.ld-lab{display:grid;grid-template-columns:minmax(0,1.28fr) minmax(340px,1fr);flex:1;min-height:0;overflow:hidden}
.ld-lab>main,.ld-lab>aside{overflow:auto;min-width:0;min-height:0;padding:30px clamp(20px,2.5vw,44px)}
.ld-lab h1{font-size:22px}.ld-lab p{font-size:14px;line-height:1.9;white-space:pre-wrap;overflow-wrap:anywhere}
.ld-lab>main>p{margin:12px 0;color:var(--ui-muted)}
.lab-section{border-top:1px solid var(--ui-line);padding:18px 0;display:grid;gap:12px}
.lab-section code,.lab-section pre{font:14px/1.7 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;padding:14px 16px;border:1px solid var(--ui-line);border-radius:7px;background:var(--nav-bg);min-width:0}
.lab-section code{color:var(--ui-accent);justify-self:start;padding:5px 9px}
.ld-lab>aside{border-left:1px solid var(--ui-line);padding-bottom:0;display:flex;flex-direction:column}
.lab-step{display:flex;gap:10px;align-items:baseline}
.lab-step span{flex:none;font-size:12px;text-align:center;border-radius:50%;background:var(--chosen);color:var(--ui-accent);width:22px;line-height:22px}
.check-result{padding:12px 15px;background:var(--nav-bg);border-radius:6px}
.lab-footer{margin-top:auto;position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:16px 0}
.ld-lab>aside>.stack{padding-bottom:24px}
@media(max-width:830px){.ld-lab{display:block;overflow:auto}.ld-lab>main,.ld-lab>aside{overflow:visible;border:0}}
</style>
