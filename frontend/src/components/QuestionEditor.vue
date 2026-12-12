<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import AssetPreview from './AssetPreview.vue'
import SourcePreview from './SourcePreview.vue'
import {computed,ref,watch} from 'vue'
import {copy,kinds,type Question} from '../types'
const props=defineProps<{question:Question;candidate?:boolean;generated?:boolean;disabled?:boolean;initialReviewed?:boolean;initialConflict?:boolean;inline?:boolean}>()
const emit=defineEmits<{save:[question:Question,reviewed:boolean,allowConflict:boolean];cancel:[]}>()
const form=ref(copy(props.question)),reviewed=ref(props.initialReviewed||false),conflict=ref(props.initialConflict||false)
watch(()=>props.question,q=>{
  form.value=copy(q)
  reviewed.value=props.initialReviewed??false
  conflict.value=props.initialConflict??false
})
const changed=computed(()=>JSON.stringify(form.value)!==JSON.stringify(props.question))
const tags=computed({get:()=>form.value.tags.map(t=>t==='must'?'必须背':t==='key'?'重点背':t).join('，'),set:(v:string)=>form.value.tags=v.split(/[,，]/).map(s=>s.trim()).filter(Boolean).map(t=>t==='必须背'?'must':t==='重点背'?'key':t)})
const sourcePrefix=computed(()=>form.value.source?.kind==='docx'?'block':form.value.source?.kind==='sheet'?'row':form.value.source?.kind==='text'?'line':'page')
const sourceStart=computed({get:()=>Number(form.value.source?.[`${sourcePrefix.value}_start`]||1),set:(v:number)=>{if(form.value.source)form.value.source[`${sourcePrefix.value}_start`]=v}})
const sourceEnd=computed({get:()=>Number(form.value.source?.[`${sourcePrefix.value}_end`]||1),set:(v:number)=>{if(form.value.source)form.value.source[`${sourcePrefix.value}_end`]=v}})
function typeChanged(){form.value.correct=[];if(form.value.question_type!=='case_analysis')form.value.parts=[];if(['single_choice','multiple_choice'].includes(form.value.question_type)&&!form.value.options.length)form.value.options=['A','B','C','D'].map(id=>({id,text:''}))}
function save(){const q=copy(form.value);if(q.question_type==='case_analysis')q.reference=q.parts.map((p,i)=>'【问题 '+(i+1)+'】\n'+p.reference).join('\n\n');emit('save',q,reviewed.value,conflict.value)}
function addPart(){form.value.parts||=[];form.value.parts.push({id:crypto.randomUUID(),title:'',reference:'',explanation:''})}
defineExpose({changed,snapshot:()=>({question:copy(form.value),reviewed:reviewed.value,allow_conflict:conflict.value}),current:()=>copy(form.value),attach:(path:string)=>{if(!form.value.attachments.includes(path))form.value.attachments.push(path)}})
</script>
<template>
<form class="question-editor" :class="{inlineEdit:inline}" @submit.prevent="save"><fieldset class="question-editor-fields" :disabled="disabled">
  <div class="field-row"><label>题型<AppSelect v-model="form.question_type" label="题型" :options="Object.entries(kinds).map(([value,label])=>({value:value as Question['question_type'],label}))" @change="typeChanged"/></label><label>章节<input v-model="form.chapter" required /></label><label class="narrow">题号<input v-model="form.number" /></label></div>
  <label><span>题干 <span class="required">*</span></span><textarea v-model="form.title" aria-label="题干" rows="4" required :placeholder="generated?'生成的题目草稿，请核对':'题目原文'" /></label>
  <details :open="!!form.material||['essay','case_analysis'].includes(form.question_type)"><summary>{{form.question_type==='essay'?'写作要求':'案例材料'}}</summary><textarea v-model="form.material" rows="7" :placeholder="form.question_type==='essay'?'题目中的写作要求，结合实际项目的论述要点':'案例原文，各小问共用'" /></details>
  <template v-if="form.question_type==='case_analysis'"><section v-for="(part,i) in form.parts" :key="part.id" class="part-editor"><div class="part-editor-head"><b>问题 {{i+1}}</b><button type="button" @click="form.parts.splice(i,1)">移除小问</button></div><label>小问题干<textarea v-model="part.title" rows="3" required/></label><label>本问参考答案<textarea v-model="part.reference" rows="4" :required="!candidate||reviewed"/></label><label>本问解析<textarea v-model="part.explanation" rows="2"/></label></section><button type="button" :disabled="(form.parts?.length||0)>=40" @click="addPart">＋ 添加小问</button></template>
  <div v-if="['single_choice','multiple_choice'].includes(form.question_type)" class="options-editor">
    <div v-if="inline" class="options-label">选项与正确答案<small>勾选正确选项</small></div>
    <label v-for="(option,i) in form.options" :key="i" class="option-edit">
      <template v-if="inline">
        <input v-if="form.question_type==='multiple_choice'" type="checkbox" :aria-label="'正确选项 '+option.id" :value="option.id" v-model="form.correct"/>
        <input v-else type="radio" name="correct-choice" :aria-label="'正确选项 '+option.id" :checked="form.correct.includes(option.id)" @change="form.correct=[option.id]"/>
      </template><input class="narrow" v-model="option.id" aria-label="选项编号"/><input v-model="option.text" required :aria-label="'选项 '+option.id"/><button type="button" class="icon" @click="form.options.splice(i,1);form.correct=form.correct.filter(c=>form.options.some(o=>o.id===c))">移除</button></label>
    <button type="button" @click="form.options.push({id:String.fromCharCode(65+form.options.length),text:''})">＋ 增加选项</button>
    <div v-if="!inline" class="field-row">标准答案 <label v-for="o in form.options" class="inline"><input v-if="form.question_type==='multiple_choice'" type="checkbox" :value="o.id" v-model="form.correct"/><input v-else type="radio" name="correct-choice" :checked="form.correct.includes(o.id)" @change="form.correct=[o.id]"/>{{o.id}}</label></div>
  </div>
  <label v-else-if="form.question_type==='true_false'">标准答案<AppSelect :model-value="form.correct[0]||''" label="标准答案" :options="[{'value':'','label':'请选择'},{'value':'true','label':'正确'},{'value':'false','label':'错误'}] as const" @change="form.correct=[($event.target as HTMLSelectElement).value]"/></label>
  <label v-else-if="form.question_type!=='case_analysis'"><span>{{form.question_type==='essay'?'参考范文':'参考答案'}} <span class="required">*</span></span><textarea aria-label="参考答案" v-model="form.reference" rows="6" :required="!candidate||reviewed" :placeholder="generated?'请对照资料核对生成的参考答案':candidate?'可以先保存为待校对候选':'请填写参考答案'"/></label>
  <label>答案解析<textarea v-model="form.explanation" rows="3" aria-label="答案解析"/></label>
  <details :open="!inline||!!form.source||!!form.source_id||!!form.attachments.length">
    <summary>标签、来源与附件</summary>  <label>来源条目或范文署名<input v-model="form.source_label"/></label><SourcePreview v-if="form.source" :source="form.source" :allow-book-navigation="!!candidate"/>
  <div class="field-row"><label>标签（用逗号分隔）<input v-model="tags" placeholder="必须背，重点背，或自定义标签"/></label><label>稳定来源编号<input v-model="form.source_id" :readonly="form.id.startsWith('legacy:')" placeholder="原资料编号或包内编号"/></label></div>
  <div v-if="form.source&&!form.source.book_id" class="field-row"><label v-if="form.source.kind==='sheet'">来源工作表<input v-model="form.source.sheet"/></label><label>来源起始{{sourcePrefix==='page'?'页':sourcePrefix==='block'?'块':'行'}}<input type="number" min="1" v-model.number="sourceStart"/></label><label>来源结束{{sourcePrefix==='page'?'页':sourcePrefix==='block'?'块':'行'}}<input type="number" :min="sourceStart" v-model.number="sourceEnd"/></label></div>
  <div v-if="form.attachments.length" class="attachment-list"><div v-for="(asset,i) in form.attachments"><AssetPreview :path="asset" :label="'查看附件 '+(i+1)"/><button type="button" @click="form.attachments.splice(i,1)">取消关联</button></div></div>
  </details>
  <template v-if="candidate"><label class="inline"><input type="checkbox" v-model="reviewed"/>{{generated?'我已对照资料核对生成题目及答案':'我已对照原文核对题干、选项及答案'}}</label><label class="inline"><input type="checkbox" v-model="conflict"/>若题干相同但内容不同，确认作为另一道题保留</label></template>
  <div class="editor-actions"><span class="muted">{{inline?(changed?'修改尚未保存':'已保存到本机'):candidate?'候选保存后仍需确认入库':'修改题目会增加版本，历史快照保持原样'}}</span><button type="button" @click="emit('cancel')">{{inline&&form.id?'重置更改':'取消'}}</button><button class="primary" type="submit">{{candidate?'保存校对':inline&&form.id?'保存修改':'保存题目'}}</button></div>
</fieldset></form>
</template>
