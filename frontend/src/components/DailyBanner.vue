<script setup lang="ts">
import InquiryClue from './InquiryClue.vue'
import {ArrowRight,Bookmark,Newspaper,RefreshCw} from 'lucide-vue-next'
import {dailyAction,dailyState,dateLabel,durationLabel,homeTab,nextLabel,target,type DailyIndex,type DailyTarget} from '../daily'
import DailyCover from './DailyCover.vue'
import {computed} from 'vue'
const props=defineProps<{index?:DailyIndex;error:string;loading:boolean;selection?:string}>()
defineEmits<{article:[entry:DailyTarget];history:[];reload:[]}>()
const item=computed(()=>props.index?.items[0])
</script>
<template>
  <section class="daily-banner" aria-label="每日一篇">
    <div class="row between wrap heading">
      <h2 v-if="item" class="folio-no"><span>第 {{item.issue}} 篇</span> · {{dateLabel(item.date)}}</h2>
      <h2 v-else>每日认知拓展</h2>
      <div class="row">
        <small v-if="item">每日阅读</small>
        <button v-if="index?.source" class="compact" aria-label="刷新每日文章" title="刷新每日文章" :disabled="loading" @click="$emit('reload')"><RefreshCw/></button>
        <button v-if="index?.source||error||index?.notice" class="link" @click="$emit('history')">{{index?.source?'往期与记录':'连接每日阅读'}}<ArrowRight/></button>
      </div>
    </div>
    <template v-if="item">
      <div class="feature">
        <DailyCover large :domain="item.domain" :kind="item.cover" :title="item.title" :fields="item.fields" :issue="item.issue"/>
        <div class="grow">
          <div class="row wrap edition">
            <b>{{!error&&!loading&&item.date===index?.today?'今日':'最近一篇'}}</b>
            <span>{{item.fields}}</span>
            <span v-if="item.minutes">{{durationLabel(item.minutes)}}</span>
            <Bookmark v-if="item.favorite" aria-label="已收藏"/>
          </div>
          <button class="plain headline" @click="$emit('article',target(item,'read'))">{{item.title}}</button>
          <p v-if="item.lead&&item.lead!==item.title">{{item.lead}}</p>
          <div class="row wrap read-next">
            <button v-if="selection!==dailyAction(item,homeTab(item))" class="link" @click="$emit('article',target(item,homeTab(item)))">{{nextLabel(item,homeTab(item))}}<ArrowRight/></button>
            <small>{{dailyState(item)}}</small>
          </div>
        </div>
      </div>
      <InquiryClue surface="home" :article="item"/>
      <small v-if="item.date!==index?.today&&!error&&!loading" class="status">今天还没有新文章，以上是最近一次归档。</small>
    </template>
    <div v-else-if="!error&&!index?.notice" class="row empty-edition">
      <Newspaper v-if="loading||index?.source"/><span v-if="loading||index?.source">{{loading?'正在读取归档…':'暂时还没有文章。'}}</span>
      <template v-else>
        <svg class="opening" viewBox="0 0 174 108" fill="none" aria-hidden="true">
          <path d="M7 19h152v81H7z" fill="#91adcc" stroke="#436889" transform="rotate(-3 82 60)"/>
          <path d="M13 11Q50 3 85 17Q125 0 162 12v79q-38-9-77 6-34-15-72-5Z" fill="#fff9ed" stroke="#486885"/>
          <path d="M85 17v80M24 28q22-6 49 4M24 40q23-5 48 4M24 52q23-5 48 4M24 64q23-5 35 1M99 72q25-5 48-4M99 80q17-5 33-4" stroke="#8299aa" stroke-width="1.6"/>
          <circle cx="123" cy="41" r="17" fill="#d7e7de" stroke="#287268"/><ellipse cx="123" cy="41" rx="7" ry="17" stroke="#287268"/>
          <path d="M106 41h34m-29-11q12 7 24 0m-24 22q12-7 24 0" stroke="#287268"/>
          <path d="M58 85v20l6-6 6 6V88Z" fill="#ba733e"/>
        </svg>
        <div class="grow">
          <h3>从一篇文章开始</h3>
          <p>选择本机归档里的「00-每日阅读.md」，就能看往期、做摘录和检验。无需先建课。</p>
          <button class="plain" @click="$emit('history')">连接每日阅读<ArrowRight/></button>
        </div>
      </template>
    </div>
    <div v-if="error||index?.notice" class="row wrap" role="status">
      <span class="muted">{{error||index?.notice}}</span><button class="link" :disabled="loading" @click="$emit('reload')">重新读取</button>
    </div>
  </section>
</template>
<style scoped>
.daily-banner{min-width:0;margin-block:24px;overflow-wrap:anywhere}
.daily-banner .heading{padding-bottom:0}
.daily-banner .heading h2{font-size:15px;letter-spacing:.12em;color:var(--ui-muted)}
.daily-banner .heading h2.folio-no{font:500 14px/1.5 var(--font-ui);letter-spacing:.02em;color:var(--copper)}
.daily-banner .folio-no span{font-weight:600}
.daily-banner .feature{background:var(--paper);border:1px solid var(--ui-line);border-radius:7px;margin-top:10px;padding:clamp(16px,2vw,30px)}
.daily-banner .feature .daily-cover.large{width:clamp(135px,14.6vw,212px);border:1px solid var(--ui-line);align-self:center}
.daily-banner .feature .daily-cover.distribution.large{background:color-mix(in srgb,var(--paper) 76%,#ddc89b)}
.daily-banner .feature p{color:var(--ui-muted);font-size:14px;line-height:1.8}
@media(max-width:1100px){.daily-banner .feature .daily-cover.large{width:108px}}
@media(max-width:695px){.daily-banner .feature .daily-cover.large{width:84px}}
.daily-banner .feature .headline{font-family:Georgia,'Source Han Serif SC',SimSun,serif}
.daily-banner .feature .grow{min-width:0}
.daily-banner h2{font-size:18px;letter-spacing:.04em}
.feature{display:flex;align-items:center;gap:clamp(17px,2vw,30px);padding-block:20px 12px}
.daily-banner .edition{color:var(--ui-muted);font-size:13px;gap:4px 14px}
.edition b{color:var(--ui-accent);font-weight:600}
.daily-banner .headline{display:block;white-space:normal;text-align:left;line-height:1.5;font-size:clamp(21px,1.75vw,29px);font-weight:650;padding:0;margin:8px 0;border:none;text-wrap:pretty}
.daily-banner button.headline:hover{background:none;color:var(--ui-accent)}
.feature p{font-size:15px;line-height:1.8;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.read-next{margin-top:9px}
.daily-banner .link{padding-inline:0}
.daily-banner .status{display:block;margin-top:6px}
.daily-banner .empty-edition{padding-block:24px;color:var(--ui-muted);line-height:1.8;gap:clamp(20px,3vw,45px)}
.empty-edition .opening{width:clamp(112px,13vw,170px);height:auto}
.empty-edition h3{color:var(--ui-ink);font-size:20px}
.empty-edition p{margin:7px 0;max-width:33em}
.empty-edition .plain{padding-left:0;color:var(--ui-accent)}
@media(max-width:740px){.empty-edition .opening{display:none}}
@media(max-width:1100px){.feature{align-items:flex-start}.feature .daily-cover.large{width:102px}}
@media(max-width:695px){.feature{display:block}.feature .daily-cover.large{float:right;margin:0 0 8px 14px;width:76px}}
</style>
