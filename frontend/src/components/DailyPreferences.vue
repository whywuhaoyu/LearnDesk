<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {dailyDisplay,faceOptions,paperOptions} from '../dailyDisplay'

// 阅读器内沿用当前排版和离页保存队列，设置页独立载入同一份个人偏好。
const props=defineProps<{generation:string;compact?:boolean;reader?:ReturnType<typeof dailyDisplay>}>()
const emit=defineEmits<{edit:[]}>()
const {display,style,warning,loadDisplay,saveDisplay,editDisplay,retryDisplay}=props.reader||dailyDisplay(props.generation)
const loading=ref(!props.reader),status=ref('')
let writes=Promise.resolve()
onMounted(async()=>{
  if(!props.reader){await loadDisplay();loading.value=false}
})
function edit(reset=false){
  editDisplay(reset)
  if(props.reader){emit('edit');return}
  status.value='正在保存…'
  const latest=writes=writes.then(saveDisplay).then(()=>{
    if(writes===latest)status.value=warning.value?'':'已保存到本机'
  })
}
defineExpose({flush:()=>writes})
</script>

<template>
  <section class="typesetting" :class="{standalone:!reader}" :style="style" aria-label="每日阅读排版">
    <header v-if="!reader" class="row between wrap">
      <h2>{{compact?'字体与版式':'每日阅读排版'}}</h2><small role="status">{{loading?'正在读取…':status}}</small>
    </header>
    <div v-if="compact" class="quick-display" :inert="loading">
      <div class="option-row"><span><label for="quick-daily-face">正文字体</label><small>用于每日阅读正文</small></span><select id="quick-daily-face" aria-label="正文字体" v-model="display.face" @change="edit()"><option v-for="(v,k) in faceOptions" :key="k" :value="k">{{v}}</option></select></div>
      <div class="option-row">
        <span>版心宽度<small>每行大约显示的字数</small></span>
        <div role="group" aria-label="版心宽度" class="width-options">
          <button v-for="(n,i) in [32,38,44]" :key="n" :aria-pressed="display.width===n"
            @click="display.width=n;edit()">{{['窄','中','宽'][i]}} {{n}} 字</button>
        </div>
      </div>
    </div>
    <div v-else class="display-fields" :inert="loading">
      <label>正文字体<select v-model="display.face" @change="edit()"><option v-for="(v,k) in faceOptions" :key="k" :value="k">{{v}}</option></select></label>
      <label>正文字号<select v-model.number="display.size" @change="edit()"><option v-for="n in [17,18,19,20,21,22,24]" :key="n" :value="n">{{n}} px</option></select></label>
      <label>行距<select v-model.number="display.leading" @change="edit()"><option v-for="n in [1.7,1.8,1.9,2.05,2.2]" :key="n" :value="n">{{n}} 倍</option></select></label>
      <label>段落间距<select v-model.number="display.spacing" @change="edit()"><option :value=".65">紧凑</option><option :value="1.05">标准</option><option :value="1.45">舒展</option></select></label>
      <label>版心宽度<select v-model.number="display.width" @change="edit()"><option v-for="n in [32,38,44]" :key="n" :value="n">每行约 {{n}} 字</option></select></label>
      <label>阅读背景<select v-model="display.paper" @change="edit()"><option v-for="(v,k) in paperOptions" :key="k" :value="k">{{v}}</option></select></label>
    </div>
    <div v-if="!reader&&!compact" class="reading-sample" :data-paper="display.paper">
      <p>月光照进房间时，为什么我们看不清书页上的颜色？</p>
      <p>先记住眼前的现象，再试着寻找能解释它的证据。</p>
    </div>
    <button v-if="!compact" class="plain" :disabled="loading" @click="edit(true)">恢复默认排版</button>
    <small v-if="warning" role="status">{{warning}}<button class="link" @click="retryDisplay()">重试</button></small>
  </section>
</template>

<style scoped>
.typesetting,.display-fields{display:grid;gap:15px;align-content:start;min-width:0}
.typesetting label{display:grid;gap:6px;min-width:0;color:var(--ui-muted);font-size:14px}
.typesetting select{width:100%;max-width:100%}
.standalone{border-top:1px solid var(--ui-line);padding:22px 0 8px}
.standalone .display-fields{grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
.standalone button{justify-self:start}
.standalone h2{font-size:18px;margin:0}
.reading-sample{font:var(--read-size)/var(--read-height) var(--read-face);background:var(--paper,var(--ui-control));padding:20px 24px;border:1px solid var(--ui-line);border-radius:5px}
.reading-sample[data-paper=warm]{background:#f5eddf;color:#432f1c}
.reading-sample[data-paper=white]{background:#fff;color:#252c2b}
.reading-sample[data-paper=night]{background:#192523;color:#d9e3df}
.reading-sample p{max-width:var(--read-width);margin:0 auto;color:inherit;font:inherit}
.reading-sample p+p{margin-top:var(--read-spacing)}
.typesetting:has(.quick-display){border:0;padding:0;gap:0}
.ui .settings-body .quick-display .option-row{display:flex;color:var(--ui-ink);font-size:15px;justify-content:space-between}
.quick-display small{display:block;margin-top:3px}
.quick-display select{width:165px}
.ui .settings-body .quick-display .option-row>.width-options{flex:0 0 auto;display:flex;gap:0;padding:3px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-page)}
.width-options button{font-size:13px;background:transparent;min-height:30px;padding:5px 13px;border-color:transparent;color:var(--ui-muted)}
.width-options button[aria-pressed=true]{background:var(--ui-surface);color:var(--ui-accent);box-shadow:0 1px 3px #0001;border-color:var(--ui-line);font-weight:600}
</style>
