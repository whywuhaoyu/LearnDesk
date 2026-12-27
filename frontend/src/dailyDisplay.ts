import {computed,reactive,ref} from 'vue'
import {api} from './api'

const key='learndesk.daily.display'
const defaults={size:19,leading:1.9,width:38,paper:'auto',face:'serif',spacing:1.05}
export const paperOptions={auto:'跟随应用',white:'自然白',warm:'暖纸',night:'夜读'}
export const faceOptions={sans:'黑体',serif:'宋体',kai:'楷体'}
const fonts={
  sans:'"Segoe UI","Microsoft YaHei","Microsoft YaHei UI",sans-serif',
  serif:'Georgia,"Source Han Serif SC","Noto Serif CJK SC","Songti SC","SimSun",serif',
  kai:'Georgia,"KaiTi","STKaiti","SimSun",serif'
}

/**
 * 阅读排版跟随当前个人库，保存失败时保留本次选择。
 * @param generation 打开阅读器时的数据库代次
 * @return 可选排版、正文样式和偏好读写操作
 * @author why
 * @date 2026/12/26
 */
export function dailyDisplay(generation:string){
  const display=reactive({...defaults}),warning=ref('')
  const style=computed(()=>({'--read-size':display.size+'px','--read-height':display.leading,
    '--read-width':display.width*display.size+'px','--read-spacing':display.spacing+'em',
    '--read-face':fonts[display.face as keyof typeof fonts]||fonts.sans}))
  let unsaved=false
  async function loadDisplay(){
    try{
      const data=await api<{generation:string;items:Record<string,typeof defaults>}>('/preferences')
      if(data.generation!==generation){warning.value='学习库已切换，重新加载后可查看当前排版。';return}
      warning.value=''
      const pref=data.items[key]
      if(!pref||unsaved)return
      if([17,18,19,20,21,22,24].includes(pref.size))display.size=pref.size
      if([1.7,1.8,1.9,2.05,2.2].includes(pref.leading))display.leading=pref.leading
      if([32,38,44].includes(pref.width))display.width=pref.width
      if(Object.hasOwn(paperOptions,pref.paper))display.paper=pref.paper
      if(Object.hasOwn(faceOptions,pref.face))display.face=pref.face
      if([.65,1.05,1.45].includes(pref.spacing))display.spacing=pref.spacing
    }catch{warning.value='未能读取排版设置，暂用默认值。'}
  }
  async function saveDisplay(){
    if(!unsaved)return
    const snapshot={...display}
    try{
      await api('/preferences',{generation,items:{[key]:snapshot}})
      if(JSON.stringify(snapshot)===JSON.stringify(display))unsaved=false
      warning.value=''
    }catch{warning.value='排版仅本次生效。请检查本机服务后重试。'}
  }
  function editDisplay(reset=false){
    if(reset)Object.assign(display,defaults)
    unsaved=true
  }
  const retryDisplay=()=>unsaved?saveDisplay():loadDisplay()
  return {display,style,warning,loadDisplay,saveDisplay,editDisplay,retryDisplay}
}
