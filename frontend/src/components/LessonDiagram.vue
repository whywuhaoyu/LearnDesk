<script setup lang="ts">
import {computed} from 'vue'
import type {Lesson} from '../course'
import {time} from '../course'
const props=defineProps<{lesson:Lesson;elapsed?:number}>()
const short=(s:string,n=18)=>s.length>n?s.slice(0,n)+'…':s
const d=computed(()=>props.lesson.diagram)
</script>
<template>
 <section class="ld-diagram">
   <div class="diagram-head">{{d?'思考练习':lesson.lab?'实验任务':'本节目标'}}　·　{{short(lesson.goal||lesson.title,40)}}</div>
   <div v-if="d" class="diagram-art">
     <span>{{d.left}}</span>
     <div class="diagram-axis"><small>{{d.label}}</small></div>
     <span>{{d.right}}</span>
     <b>?</b>
   </div>
   <div v-else-if="lesson.lab" class="diagram-sample"><b>{{lesson.example||lesson.title}}</b><pre>{{short(lesson.code||lesson.action,165)}}</pre></div>
   <div v-else class="diagram-prompt">{{short(lesson.example||lesson.guide||lesson.title,102)}}</div>
   <div v-if="d" class="diagram-steps"><span>观察</span><span>解释</span><span>核对</span><span>判断</span></div>
   <small class="diagram-time" v-if="elapsed">{{time(elapsed)}}</small>
 </section>
</template>
<style scoped>
.ld-diagram{container-type:inline-size;width:100%;aspect-ratio:16/9;border-radius:7px;border:1px solid var(--ui-line);background:linear-gradient(90deg,var(--grid) 1px,transparent 1px),linear-gradient(var(--grid) 1px,transparent 1px);--grid:color-mix(in srgb,var(--ui-line) 36%,transparent);background-size:28px 28px;position:relative;display:flex;align-items:center;justify-content:center;overflow:hidden}
.diagram-head{position:absolute;top:7%;left:5%;max-width:90%;color:var(--ui-muted);font-size:clamp(12px,1.65cqw,15px);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.diagram-art{width:73%;display:grid;grid-template-columns:minmax(0,1fr) 30% minmax(0,1fr) 9%;align-items:center;margin-bottom:5%}
.diagram-art>span{background:var(--ui-surface);border:1px solid var(--ui-line);border-radius:6px;padding:2cqw .7cqw;font:600 clamp(13px,2.3cqw,23px)/1.5 var(--font-ui);text-align:center;word-break:break-all}
.diagram-art>span:nth-last-child(2){background:var(--ui-control);border-color:var(--ui-accent)}
.diagram-axis{position:relative;height:1px;background:var(--ui-muted)}
.diagram-axis::after{content:"";position:absolute;right:0;top:-4px;border:4px solid transparent;border-right:0;border-left:7px solid var(--ui-muted)}
.diagram-art .diagram-axis small{position:absolute;bottom:6px;width:100%;padding-inline:3px;text-align:center;font-size:clamp(10px,1.55cqw,14px);white-space:normal;overflow-wrap:anywhere}
@container(max-width:400px){
  .diagram-art{width:91%;grid-template-columns:minmax(0,1fr) 34% minmax(0,1fr) 7%}
  .diagram-art>span{font-size:12px;padding:5px 3px;white-space:normal}
  .diagram-time{display:none}
}
@container(max-width:260px){
  .diagram-head{display:none}
  .diagram-art .diagram-axis small{line-height:1.2}
}
.diagram-art>b{color:var(--ui-accent);font-size:6cqw;text-align:right}
.diagram-steps{position:absolute;inset:auto 10% 23%;display:flex;justify-content:space-around;border-top:1px solid var(--ui-line)}
.diagram-steps span{position:absolute;top:-4px;color:var(--ui-muted);text-align:center;font-size:clamp(10px,1.6cqw,14px)}
.diagram-steps span:nth-child(1){left:6%}.diagram-steps span:nth-child(2){left:34%}.diagram-steps span:nth-child(3){left:61%;color:var(--ui-accent)}.diagram-steps span:nth-child(4){right:6%}
.diagram-steps span:before{content:"";display:block;width:7px;height:7px;border-radius:50%;background:currentColor;margin:0 auto 7px}
.diagram-prompt,.diagram-sample{max-width:77%;font-size:clamp(15px,3.15cqw,26px);font-weight:550;line-height:1.8;overflow-wrap:anywhere}
.diagram-sample b{font-size:3.1cqw}.diagram-sample pre{margin-top:12px;white-space:pre-wrap;max-height:23cqw;font:2cqw/1.55 Consolas,monospace;overflow:hidden;color:var(--ui-muted)}
.diagram-time{position:absolute;left:4%;bottom:5%;font:1.75cqw Consolas,monospace;padding:3px 5px;border-radius:4px;background:var(--ui-surface)}
</style>
