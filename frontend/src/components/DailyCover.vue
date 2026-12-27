<script setup lang="ts">
import {computed} from 'vue'
import type {Cover} from '../daily'

const props=defineProps<{kind?:Cover;issue:string;title:string;fields:string;domain?:string;large?:boolean}>()
// 题花只根据归档中明确提供的主题选择。图形均为离线装饰，不作为正文图表或观测资料。
const motifs=[
  ['orbit',/天文|星系|恒星|行星|天体|星空|宇宙|月球|太空|星图|星云|黑洞|日食|月食|太阳系/],
  ['gears',/机械|齿轮|杠杆|发动机|传动|工业设计|工程学|工程技术|制造工艺/],
  ['arch',/建筑|穹顶|拱门|拱桥|桥梁|斗拱|纪念碑|宫殿|空间结构/],
  ['molecule',/化学|分子|原子|离子键|共价键|催化剂|氧化还原|溶液/],
  ['ecosystem',/生态|群落|食物网|食物链|授粉|共生|物种多样性|栖息地/],
  ['leaf',/植物|叶脉|种子|树叶|树木|光合|森林|细胞|生物学|遗传|基因|生物进化|微生物/],
  ['terrain',/地图|地理|等高线|山地|地貌|海拔|地质|板块运动|地层运动|气候/],
  ['vessel',/考古|地层发掘|出土|青铜器|陶器|遗址|陶片/],
  ['chronicle',/历史|史料|编年|文献|人类学|年代|文明史|古代|朝代|史学/],
  ['voice',/语言|语音|音节|音韵|方言|词义|词汇|语法|文字演变|语言学|外语/],
  ['distribution',/平均分|平均数|均值|统计学|统计推断|样本|概率分布|正态分布|对照实验|辛普森悖论/],
  ['logic',/计算机|程序设计|数据结构|算法|机器学习|人工智能|编程|操作系统|软件工程|二进制|逻辑门/],
  ['attention',/认知科学|注意力|记忆|主动回忆|信息加工|神经科学|认知负荷|大脑/],
  ['perception',/心理|感知|知觉|错觉|错视|视觉实验|听觉|情绪|行为科学/],
  ['exchange',/经济|交换|市场价格|供给|需求曲线|供需|市场机制|金融|贸易|博弈论|机会成本/],
  ['society',/社会|群体|集体|投票|个体行为|制度|组织行为|公共选择|人际关系/],
  ['color',/绘画|艺术|美术|色彩|颜料|肖像|构图|美学|雕塑/],
  ['wave',/物理|运动学|力学|引力|波动|干涉|磁场|电磁|光学|波形|振动|摆长/],
  ['geometry',/几何|台阶|层楼|一楼|透视|比例尺|数学|拓扑|概率|微积分|代数|形式逻辑/]
] as const
const scene=computed(()=>{
  if(props.kind==='rings'||props.kind==='sound')return props.kind
  if(/茶叶|茶杯/.test(props.title)&&props.fields?.includes('流体'))return 'tea'
  if(/选票/.test(props.title)&&props.fields?.includes('社会选择'))return 'ballot'
  if(/剪掉一个音/.test(props.title)&&props.fields?.includes('听觉'))return 'sound'
  if(/木头/.test(props.title)&&props.fields?.includes('考古'))return 'rings'
  if(props.domain==='A'&&/星|轨道/.test(props.title+props.fields))return 'orbit'
  for(const text of [props.title,...(props.fields||'').split('×')]){
    const motif=motifs.find(([,pattern])=>pattern.test(text))
    if(motif)return motif[0]
  }
  return 'folio'
})
const bars=[4,5,9,15,23,14,7,12,17,7,4,8,13,21,10,16,11,5,8,17,22,12,6,10,17,14,7,4,2]
const orbitAngle=computed(()=>-18-Number(props.issue)%5*6)
const nodes=[[36,53],[86,28],[141,52],[142,108],[82,127],[34,99],[92,77]]
const relations=[[0,1],[1,2],[2,3],[3,4],[4,5],[5,0],[1,4],[3,5],[2,6],[0,6],[5,6],[1,6],[4,6]]
const ink='#b67443'
</script>
<template>
  <div class="daily-cover" :class="[scene,{large}]" aria-hidden="true">
    <svg viewBox="0 0 180 156" fill="none" stroke="currentColor" stroke-linecap="round">
      <g v-if="scene==='tea'">
        <path d="M147 64 C193 41 175 113 141 106" stroke-width="6"/>
        <path d="M26 50 Q26 131 57 135 Q89 148 121 135 Q151 121 151 50" fill="#efede1" stroke-width="2"/>
        <ellipse cx="88.5" cy="50" rx="62.5" ry="28" fill="#fff9e8" stroke-width="2"/>
        <ellipse cx="89" cy="52" rx="55" ry="21" fill="#d7aa59" stroke="none"/>
        <path d="M42 52 C53 31 152 34 131 58 C113 74 57 62 66 52 Q75 43 107 51" stroke="#fff5c8" stroke-width="2"/>
        <path d="M40 92 Q89 119 137 92 M44 105 Q89 132 133 105" opacity=".6"/>
        <path d="M72 47q-9-5-16 4 12 2 16-4M115 58q-3-9-14-7 4 9 14 7M89 68q-1-9-11-9 2 8 11 9" fill="currentColor"/>
      </g>
      <g v-else-if="scene==='ballot'">
        <g v-for="(row,i) in ['ABC','BCA','CAB']" :key="row" :transform="'translate('+(12+i*53)+' '+(i===1?17:34)+')'">
          <rect width="47" height="100" rx="2" fill="#fffaf2"/>
          <path d="M6 13h35" stroke="#cf8342" stroke-width="4"/>
          <text v-for="(v,j) in row" :key="v" x="16" :y="40+j*23" stroke="none" fill="currentColor" font-size="18">{{v}}</text>
        </g>
      </g>
      <g v-else-if="scene==='sound'">
        <path d="M0 30h180M0 126h180M24 0v156M156 0v156" opacity=".2"/>
        <rect x="67" y="14" width="44" height="128" rx="2" fill="#fff1d8" stroke="none"/>
        <path v-for="(r,j) in bars" :key="j" :d="'M'+(j*6+6)+' '+(78-2*r)+'v'+4*r" :stroke="j>10&&j<18?'#ac6619':'currentColor'" stroke-width="3.5" stroke-linecap="round"/>
      </g>
      <g v-else-if="scene==='rings'" transform="rotate(-26 69 101)">
        <ellipse v-for="k in 17" :key="k" cx="69" cy="101" :rx="k*7.5" :ry="k*6.1" :stroke-width="k===10?4:1"/>
        <path d="M69 101 185 50" stroke-width="3"/>
      </g>
      <g v-else-if="scene==='geometry'" stroke-linejoin="round">
        <path d="M-12 113 129 32 206 76M-9 132 134 50M15 156 151 78M59 161 190 87M2 75l146 85M42 45l143 82M94 15l103 60" opacity=".24" stroke-dasharray="3 4"/>
        <path d="M25 100v20l54 31V130l25-14V96l26-15V61l26-15V25l-54-14-26 15v20L51 60v25Z" fill="#c1d6ea"/>
        <path d="M25 100 79 131l26-15-54-31ZM51 60l54 31 26-15-54-31ZM76 26l54 31 26-15-54-31Z" fill="#f8f4e9"/>
        <path d="M79 131l26-15V91l25-15V57l26-15v46l-77 45v18" fill="#7ea1c4"/>
        <path d="M25 100 79 131M51 60l54 31M76 26l54 31" stroke-width="2"/>
      </g>
      <g v-else-if="scene==='orbit'" :transform="'rotate('+orbitAngle+' 86 78)'">
        <path d="M32 19v10m-5-5h10m94 90v10m-5-5h10M10 92v6m-3-3h6m151-69v6m-3-3h6" opacity=".68"/>
        <ellipse v-for="i in 4" :key="i" cx="82" cy="76" :rx="i*28" :ry="i*16" opacity=".65"/>
        <circle cx="82" cy="76" r="14" fill="#dc8c49" stroke="none"/><circle cx="26" cy="76" r="8" fill="currentColor"/>
        <circle cx="166" cy="76" r="11" fill="#faefd5"/><path d="M5 76h154" stroke-dasharray="3 4"/>
      </g>
      <g v-else-if="scene==='leaf'" transform="rotate(22 90 78)" stroke-width="1.5">
        <path d="M87 134Q0 85 92 6Q170 98 87 134Z" fill="#e8ecd0"/>
        <path d="M93 7Q80 86 92 160M89 63Q68 55 68 36M89 79Q61 66 57 48M88 96Q58 87 53 69M89 115Q57 100 56 92M89 57Q106 50 106 34M88 73Q112 60 114 47M88 94Q112 79 120 61M88 112Q116 92 120 80"/>
      </g>
      <g v-else-if="scene==='terrain'" stroke-linejoin="round">
        <path v-for="i in 13" :key="i" :transform="'translate(97 82) scale('+(i*.106)+')'" d="M-60 7C-72-23-20-15-16-50S62-85 52-34 108 1 41 19 33 75-6 56-54 69-60 7Z" :stroke-width="1.4/(.106*i)"/>
        <path d="M30 125 155 36" stroke="#a95426" stroke-dasharray="4 5" stroke-width="2"/><circle cx="30" cy="125" r="4" fill="#a95426"/>
      </g>
      <g v-else-if="scene==='color'" stroke="none">
        <path d="M16 31 103 12 128 106 40 128Z" fill="#b16d39"/><path d="M60 45 155 29 166 127 75 140Z" fill="#2b6c74"/>
        <path d="M60 45 108 37 128 106 72 120Z" fill="#81584b"/><circle cx="100" cy="84" r="23" fill="#ebc895"/>
      </g>
      <g v-else-if="scene==='vessel'" stroke-width="2">
        <path d="M-5 36Q53 6 98 23T187 9M-4 99Q21 79 83 97T185 88M-8 134Q33 125 68 137T188 123" stroke-width="1" stroke-dasharray="6 5" opacity=".34"/>
        <path d="M69 23Q72 44 58 49Q18 66 73 131V139H107V131Q162 66 122 49Q108 44 111 23Z" fill="#bc7650"/>
        <path d="M67 39Q18 25 45 72M113 39Q162 25 135 72M65 21h50M53 67q37 9 74 0M54 88q36 10 72 0M68 115q22 6 44 0" stroke-width="4"/>
        <path d="m55 76 9 8 9-6 9 8 9-7 9 7 9-8 9 6 8-8"/>
      </g>
      <g v-else-if="scene==='chronicle'" stroke-linejoin="round">
        <path d="M18 124H166M18 132H166M29 119v19m28-19v19m28-19v19m28-19v19m28-19v19" opacity=".42"/>
        <g transform="rotate(-8 93 63)">
          <path d="M29 24H141A12 12 0 0 1 153 36V102H45V40H29A8 8 0 0 1 29 24" fill="#fff5dc" stroke-width="1.8"/>
          <path d="M30 24q15 0 15 16M36 86H139a9 9 0 0 0 14 16H43q-12 0-7-16Z" fill="#e5c597"/>
          <path d="M79 37h50M65 48h64M65 58h64M65 68h40M65 77h26" opacity=".7"/>
          <path d="M113 66h16v15h-16Zm4 4h7v7h-7" :stroke="ink" stroke-width="2.6"/>
        </g>
      </g>
      <g v-else-if="scene==='distribution'" stroke-linejoin="round">
        <g v-if="large" class="folio-grid" stroke-width=".5">
          <path v-for="n in 12" :key="'v'+n" :d="'M'+(n*12+12)+' 28V126v4'" opacity=".16"/>
          <path v-for="n in 7" :key="'h'+n" :d="'M12 '+(n*13+23)+'H168'" opacity=".2"/>
          <path d="M15 128V25M11 126H169M15 50H11M15 76H11M15 102H11M55 126V130M95 126V130M135 126V130" stroke-width=".85"/>
          <path d="M13 18H167M13 21H167M13 138H167M48 141H132" opacity=".55"/>
          <path v-for="n in 24" :key="'s'+n" :d="'M'+(n*2+62)+' 126v-'+Math.round(58*Math.exp(-(((n-6)/14)**2)))" stroke-width="1.15" opacity=".22"/>
        </g>
        <path d="M12 126H168" stroke-width=".55" opacity=".26"/>
        <path d="M12 95H168M12 64H168M90 26V126" stroke-width=".5" stroke-dasharray="1.3 2.5" opacity=".22"/>
        <path d="M16 126C37 126 44 60 69 60S105 126 124 126" fill="currentColor" fill-opacity=".07" stroke-width="1.55"/>
        <path d="M53 126C73 126 84 42 112 42S146 126 166 126" fill="#a15a2d" fill-opacity=".09" stroke="#a15a2d" stroke-width="1.05"/>
        <path d="M69 60V126" stroke-dasharray="1.5 2" stroke-width=".72"/>
        <path d="M112 42V126" stroke="#a15a2d" stroke-dasharray="1.5 2" stroke-width=".72"/>
        <g v-if="large" class="sample-points" fill="currentColor" stroke="none">
          <circle v-for="(item,i) in [[43,108],[51,99],[56,77],[61,90],[69,68],[74,84],[79,93],[83,80]]" :key="i" :cx="item[0]" :cy="item[1]" r="1.5"/>
          <circle v-for="(item,i) in [[97,103],[102,82],[109,69],[112,81],[118,54],[125,102],[133,94],[148,119]]" :key="'b'+i" :cx="item[0]" :cy="item[1]" r="1.5" :fill="ink"/>
        </g>
        <circle cx="69" cy="60" r="1.65" fill="currentColor"/><circle cx="112" cy="42" r="1.65" fill="#a15a2d" stroke="#a15a2d"/>
      </g>
      <g v-else-if="scene==='wave'">
        <path d="M20 20h140M90 20v108M21 90a92 92 0 0 0 138 0" stroke-dasharray="3 4" opacity=".52"/>
        <path d="M10 26h160" stroke-width="3"/>
        <g v-for="(angle,k) in [-43,-25,-8,8,25,43]" :key="angle" :transform="'rotate('+angle+' 90 27)'">
          <path d="M90 27v95" :opacity="k===1?1:.4"/>
          <circle cx="90" cy="121" r="10" :fill="k===1?'#d09152':'#e5edf0'" :opacity="k===1?1:.55" stroke-width="1.5"/>
        </g>
        <circle cx="90" cy="26" r="4" fill="currentColor"/>
      </g>
      <g v-else-if="scene==='perception'">
        <circle cx="59" cy="77" r="30" fill="#f7eedc"/>
        <circle cx="118" cy="77" r="30" fill="#f7eedc"/>
        <path d="m59 47 59 60M59 107l59-60M59 29v98m59-98v98" stroke-dasharray="3 5"/>
        <circle v-for="n in 8" :key="n" cx="59" cy="52" r="4" :transform="'rotate('+45*n+' 59 77)'" fill="currentColor"/>
        <circle v-for="n in 6" :key="'p'+n" cx="118" cy="39" r="14" :transform="'rotate('+(60*n+30)+' 118 77)'" fill="currentColor"/>
        <circle cx="59" cy="77" r="10" :fill="ink" stroke="none"/><circle cx="118" cy="77" r="10" :fill="ink" stroke="none"/>
      </g>
      <g v-else-if="scene==='exchange'" stroke-width="1.7">
        <path d="M16 132H163M90 30v99M67 129l23-33 23 33Z" fill="#f9f2dd"/>
        <path d="m30 55 120-25" stroke-width="4"/>
        <path d="m11 100 19-45 20 45Zm119-25 20-45 19 45Z"/>
        <path d="M8 100h45q-21 32-45 0Zm118-25h46q-24 32-46 0Z" :fill="ink"/>
        <circle cx="90" cy="42" r="8" fill="#fcf5e3"/>
        <path d="M90 21v-8M78 26l-6-5m29 3 5-7" opacity=".6"/>
      </g>
      <g v-else-if="scene==='society'">
        <line v-for="([a,b],i) in relations" :key="i" :x1="nodes[a][0]" :x2="nodes[b][0]" :y1="nodes[a][1]" :y2="nodes[b][1]" opacity=".6" stroke-width="1.5"/>
        <g v-for="([x,y],i) in nodes" :key="'n'+i" :transform="'translate('+x+' '+y+')'">
          <circle r="15" :fill="i===6?'#b97842':'#fbf8ef'"/>
          <circle cy="-4" r="4" :fill="i===6?'#fff':'currentColor'" stroke="none"/>
          <path d="M-8 7Q0-5 8 7" :stroke="i===6?'#fff':'currentColor'" stroke-width="2.5"/>
        </g>
      </g>
      <g v-else-if="scene==='voice'">
        <path d="M23 27H147Q157 27 157 37V93Q157 105 145 105H92L57 128V105H31Q20 105 20 95V37Q20 27 23 27Z" fill="#fff9ea" stroke-width="2"/>
        <path d="M32 66h116" opacity=".25"/>
        <path v-for="(r,k) in bars.slice(4,26)" :key="k" :d="'M'+(37+k*5)+' '+(66-1.2*r)+'v'+2.4*r" :stroke="k<7?ink:'currentColor'" stroke-width="2.8"/>
        <path d="M109 116q23 14 44 0m-37 8q15 8 30 0" :stroke="ink" stroke-width="1.8"/>
      </g>
      <g v-else-if="scene==='gears'" stroke-linejoin="round" stroke-width="2">
        <path d="M6 81h167M64 15v125M135 18v110M78 50h97" stroke-dasharray="4 4" opacity=".43"/>
        <g v-for="(transform,k) in ['translate(64 84) rotate(10)','translate(136 48) scale(.59) rotate(26)']" :key="k" :transform="transform">
          <circle r="43" :fill="k?'#d3975b':'#f8f0d8'"/>
          <path v-for="n in 12" :key="n" d="M-8-42l2-10H6l2 10" :transform="'rotate('+n*30+')'" :fill="k?'#d3975b':'#f8f0d8'"/>
          <circle r="31" stroke-width="1.3"/><circle r="15" fill="currentColor"/><circle r="9" fill="#e3ebee"/>
          <circle v-for="n in 6" :key="'o'+n" cy="-23" r="5" :transform="'rotate('+n*60+')'" fill="currentColor"/>
        </g>
      </g>
      <g v-else-if="scene==='logic'" stroke-width="1.8" stroke-linejoin="round">
        <path d="M91 22V46H45V70M91 46h45v24M45 79v27H22v23m23-23h23v23m68-50v27h-23v23m23-23h23v23"/>
        <circle cx="91" cy="22" r="12" fill="#f9efe0"/>
        <path d="m45 56 18 18-18 18-18-18Zm91 0 18 18-18 18-18-18Z" fill="#a3bed4"/>
        <rect v-for="x in [11,57,102,148]" :key="x" :x="x" y="121" width="22" height="17" rx="2" fill="#f9efe0"/>
        <path d="M91 34V46H45V56M45 92v14H22v15" stroke="#e19954" stroke-width="3.7"/>
        <rect x="11" y="121" width="22" height="17" rx="2" fill="#e19954"/>
      </g>
      <g v-else-if="scene==='molecule'" stroke-width="2.6">
        <path d="m42 53 38-22 38 22v44l-38 22-38-22Zm38-22V7M42 53 16 38m26 59-26 15m64 7v27m38-49 29 18m-29-62 29-18"/>
        <circle cx="80" cy="75" r="24" stroke-dasharray="4 6" stroke-width="1.4"/>
        <circle v-for="n in 6" :key="n" cx="80" cy="31" r="10" :transform="'rotate('+n*60+' 80 75)'" fill="#f6f6ed"/>
        <circle cx="147" cy="35" r="14" fill="#cf8756"/><circle cx="147" cy="115" r="9" fill="#cf8756"/>
      </g>
      <g v-else-if="scene==='attention'" stroke-width="1.3">
        <g v-for="i in 7" :key="i">
          <path :d="'M12 '+(i*19)+'Q68 '+(i*19)+' 96 78'" opacity=".56"/>
          <circle cx="12" :cy="i*19" :r="i===4?6:3" fill="currentColor"/>
        </g>
        <path d="M12 76 96 78l71-26" stroke="#d4914e" stroke-width="4"/>
        <circle cx="96" cy="78" r="41" stroke-dasharray="4 5"/>
        <circle cx="96" cy="78" r="29" fill="#fff4df" stroke-width="2.4"/>
        <path d="M73 78q23-30 46 0-23 30-46 0Z" fill="#dce9e8" stroke-width="2"/>
        <circle cx="96" cy="78" r="9" fill="currentColor"/><circle cx="99" cy="75" r="3" fill="white"/>
        <circle cx="166" cy="52" r="7" fill="#d4914e"/>
      </g>
      <g v-else-if="scene==='ecosystem'" stroke-width="1.6">
        <circle cx="89" cy="79" r="58" stroke-dasharray="3 5"/>
        <path d="M54 130Q105 83 97 27M92 67Q34 69 37 28Q79 32 92 67ZM82 97Q103 47 153 73Q125 111 82 97ZM68 115Q25 117 26 83Q54 87 68 115Z" fill="#e9f0d3"/>
        <path d="m37 28 55 39m-10 30 71-24m-127 10 42 32M100 128q23-5 36-22M90 20Q136 18 151 50" opacity=".55" stroke-dasharray="3 4"/>
        <g transform="translate(122 38) rotate(19)">
          <path d="M0 0Q-27-32-24-8Q-21 7 0 0Q27-32 24-8Q21 7 0 0Z" fill="#fff6df"/>
          <ellipse rx="7" ry="12" fill="#dca04f"/><path d="M-7 0H7m-12 5H5" stroke-width="3"/>
        </g>
      </g>
      <g v-else-if="scene==='arch'" stroke-linejoin="round">
        <path d="M12 16H168M12 132H168M90 6V148M22 79H158" stroke-dasharray="4 3" opacity=".6"/>
        <path d="M29 132V81A61 61 0 0 1 151 81v51h-23V81a38 38 0 1 0-76 0v51Z" fill="#f8efda" stroke-width="2"/>
        <path v-for="n in 9" :key="n" d="M29 81H52" :transform="'rotate('+n*18+' 90 81)'"/>
        <path d="M78 18h24l-6 27H84Z" fill="#b97944"/>
        <path d="M21 132h39v7H21Zm99 0h39v7h-39ZM24 80h33v6H24Zm99 0h33v6h-33Z" fill="currentColor"/>
        <path d="M33 90v38m6-38v38m7-38v38m87-38v38m6-38v38m7-38v38"/>
      </g>
      <g v-else>
        <path d="M16 22h148M16 134h148M28 12v132M152 12v132" opacity=".3"/>
        <text x="90" y="95" fill="currentColor" stroke="none" font-family="Georgia,serif" font-style="italic" :font-size="issue.length>4?34:54" text-anchor="middle">{{issue}}</text>
      </g>
    </svg>
  </div>
</template>
<style scoped>
.daily-cover{width:76px;aspect-ratio:180/156;flex:none;border-radius:5px;overflow:hidden;color:#345e8e;background:#e4edf7}
.daily-cover.orbit,.daily-cover.logic{color:#c5d6e7;background:#203756}
.daily-cover.color,.daily-cover.vessel,.daily-cover.chronicle,.daily-cover.arch{background:#f1e3d0;color:#583929}
.daily-cover.leaf,.daily-cover.terrain,.daily-cover.tea,.daily-cover.ecosystem,.daily-cover.molecule{color:#255452;background:#dfebe4}
.daily-cover.ballot,.daily-cover.society,.daily-cover.perception{color:#313c62;background:#e2e7f5}
.daily-cover.distribution,.daily-cover.folio,.daily-cover.exchange{color:#243b60;background:#f6f1e7}
.daily-cover.distribution{color:var(--ui-accent,#243b60);background:none}
.daily-cover .folio-grid,.daily-banner .daily-cover .sample-points{display:none}
.daily-banner .daily-cover .folio-grid{display:inline}
.daily-cover.wave,.daily-cover.gears,.daily-cover.attention{color:#244a63;background:#e6edef}
.daily-cover.voice{color:#57443f;background:#ebe3d5}
.daily-cover.rings{color:#965622;background:#f8ead1}
.daily-cover.large{width:clamp(119px,12.5vw,196px);border-radius:4px}
.ui .daily-cover svg{display:block;width:100%;height:100%;stroke-width:1}
:root[data-theme=dark] .daily-cover{filter:brightness(.83)}
</style>
