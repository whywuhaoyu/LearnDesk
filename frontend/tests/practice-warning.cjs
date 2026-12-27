// 在独立 Tauri 示例库模拟明确拒绝、回执不明，原生恢复日志只写入本轮临时目录。
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
module.exports=async function practiceWarning(page,shot=async()=>{},size){
  const read=route=>page.evaluate(async route=>{
    const r=await fetch('/api'+route)
    if(!r.ok)throw Error(route+' '+r.status)
    return r.json()
  },route)
  const start=await read('/bootstrap')
  const root=fs.realpathSync(start.data_root),qa=path.resolve(__dirname,'../../.qa')
  assert.equal(fs.realpathSync(qa),qa)
  assert.match(path.relative(qa,root).split(path.sep).join('/'),/^studio-[a-z0-9-]+\/desktop\/[a-z0-9]+\/data$/)
  const bank='/banks/'+start.selected_bank
  const data=await read(bank)
  assert.equal(start.banks.find(b=>b.id===start.selected_bank)?.title,'人工智能基础 · 单元练习')
  const q=data.questions.find(q=>Number(q.number)===5)
  assert(q&&!data.progress[q.id]?.revision)
  const click=(name,scope=page)=>scope.getByRole('button',{name,exact:true}).first().click()
  await size(1366,768)
  await click('练习')
  await click('第 5 题')
  const input=page.getByLabel('我的答案',{exact:true}).first()
  await input.waitFor()
  const bar=page.locator('.question-bar')
  const alert=bar.getByRole('alert')
  for(const [status,message,answer] of [[400,'保存失败，请勿关闭','第一次保留本页输入'],[503,'未保存，已留本机副本','再次核对事实与假设']]){
    await page.route('**/api/drafts',route=>route.fulfill({status,json:{detail:'模拟练习保存中断'}}),{times:1})
    await input.fill(answer)
    await alert.filter({hasText:message}).waitFor()
    for(const [w,h] of [[1024,768],[830,580]]){
      await size(w,h,1.25)
      assert(await alert.isVisible())
      assert.equal(await input.inputValue(),answer)
      const bounds=await alert.boundingBox()
      assert(bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=w&&bounds.y+bounds.height<=h)
      assert(await bar.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
      const retry=bar.getByRole('button',{name:'重试保存'})
      assert(await retry.evaluate(button=>{
        const range=document.createRange()
        range.selectNodeContents(button)
        const letters=range.getBoundingClientRect(),box=button.getBoundingClientRect()
        const warning=button.previousElementSibling.getBoundingClientRect()
        return button.scrollWidth<=button.clientWidth+1&&letters.left>=box.left-1&&letters.right<=box.right+1&&
          letters.top>=box.top-1&&letters.bottom<=box.bottom+1&&(warning.right<=box.left||warning.bottom<=box.top)
      }),'重试文字不能溢出按钮或覆盖警告')
      await shot('warning-'+status+'-'+w)
    }
    await click('重试保存',bar)
    await alert.waitFor({state:'hidden'})
    assert.equal((await read(bank)).progress[q.id].draft.text,answer)
  }
  assert.equal((await read(bank)).progress[q.id].revision,2)
}
