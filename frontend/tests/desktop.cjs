const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')

async function test() {
  const origin = process.argv[2]
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'zh-CN' })
    const problems = []
    page.setDefaultTimeout(10000)
    page.on('pageerror', error => problems.push(error.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin === origin || ['data:', 'blob:'].includes(url.protocol)) return route.continue()
      problems.push('出现意外外部请求')
      return route.abort()
    })
    const button = name => page.getByRole('button', { name, exact: typeof name === 'string' }).first()
    const click = name => button(name).click()
    const field = name => page.getByLabel(name, { exact: true }).first()
    const ready = () => page.waitForSelector('.nav-rail button:not(:disabled)')
    const handout = async () => {
      try {
        await page.waitForFunction(() => {
          const layer = document.querySelector('.pdf-text-layer')
          const canvas = document.querySelector('.pdf-paper canvas')
          return layer && layer.getClientRects().length && layer.innerText.trim().length > 20 &&
            canvas && canvas.width > 0 && canvas.height > 0
        }, undefined, { timeout: 25000 })
        await page.locator('.pdf-text-layer span:visible').first().waitFor()
      } catch (error) {
        const state = await page.evaluate(() => ({
          mode: document.querySelector('select[aria-label="本节资料"]')?.selectedOptions[0]?.text,
          page: document.querySelector('[aria-label="当前页码"]')?.value,
          characters: document.querySelector('.pdf-text-layer')?.innerText.length,
          messages: [...document.querySelectorAll('.pdf-placeholder, .pdf-hint, .pdf-no-text, [role=alert]')]
            .map(el => el.innerText?.slice(0, 220)),
        }))
        console.error('示例讲义未就绪', state, problems.slice(-3))
        throw error
      }
    }
    const reload = async () => { await page.reload(); await ready() }
    await page.goto(origin)
    await ready()
    // 第五次切页曾把资料页复用成题库导入页。
    for (const count of [2, 0, 4]) {
      await reload()
      await click('练习')
      for (let k = 0; k < count; k++) {
        await click(['背诵教师', '题库管理', '错题复习', '模拟考试'][k])
        await page.waitForSelector('.mode-strip button[aria-current=true]:not(:first-child)')
      }
      await click('导入题库')
      await button('选择文件并导入题目').waitFor()
      await click('资料')
      await button('教材与技术书').waitFor()
      assert.equal(await button('选择文件并导入题目').count(), 0)
      await click('记录')
      await page.getByText('学习记录', { exact: true }).first().waitFor()
      await click('设置')
      await button('数据与备份').waitFor()
    }
    await click('练习')
    await click('第 5 题')
    await field('我的答案').fill('不应覆盖随堂作答。')
    await click('题库管理')
    await button('新建题库').waitFor()
    await click('自由练习')
    await field('我的答案').waitFor()
    assert.equal(await field('我的答案').inputValue(), '不应覆盖随堂作答。')
    await click('课程')
    await click('课堂手记')
    await page.waitForFunction(() => document.querySelector('select[aria-label="本节资料"]')?.selectedOptions[0].text === '课堂手记')
    await click('退出课堂')
    await click('讲义建议读第 18 页')
    await handout()
    await click('下一页')
    await page.waitForFunction(() => document.querySelector('[aria-label="当前页码"]')?.value === '19')
    await click('保存当前页书签')
    await button('书签 19 页').waitFor()
    await click('退出课堂')
    await click('讲义建议读第 18 页')
    await handout()
    assert.equal(await field('当前页码').inputValue(), '18')
    await click('退出课堂')
    await click('个人书签 第 19 页')
    await handout()
    assert.equal(await field('当前页码').inputValue(), '19')
    await click('退出课堂')
    await click('今天')
    await click('继续学习')
    await page.waitForFunction(() => {
      const video = document.querySelector('video')
      return video && video.readyState >= 2 && Math.abs(video.currentTime - 42) < 2
    })
    await handout()
    await click('笔记')
    await field('笔记内容').fill('先取证，再尝试解释。')
    // 一次可恢复的保存失败。之后继续播放，不应记错最初选择的时间。
    await page.route('**/api/lessons/notes', route => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: '本次未能保存笔记' }),
    }), { times: 1 })
    await click('保存笔记')
    await button('重试保存').waitFor()
    await page.locator('video').evaluate(v => { v.currentTime = 59 })
    await page.waitForFunction(() => document.querySelector('video').currentTime >= 58)
    await click('重试保存')
    await page.locator('.stamp').first().waitFor()
    const saved = await page.evaluate(async () => (await (await fetch('/api/lessons/open-evidence/evidence-02')).json()).record)
    assert.equal(saved.notes.length, 1)
    assert.equal(saved.notes[0].body, '先取证，再尝试解释。')
    assert.equal(saved.notes[0].seconds, 42)
    assert.equal(saved.notes[0].page, 19)
    assert.equal(saved.note_draft, '')
    // 保持进度请求未完成，重现刚点展开时仍能编辑即将卸载的侧栏。
    let resumeProgress
    const progressGate = new Promise(resolve => { resumeProgress = resolve })
    const slowTab = async route => {
      if (route.request().postDataJSON().tab === 'quiz') await progressGate
      await route.continue()
    }
    await page.route('**/api/lessons/progress', slowTab)
    try {
      await click('练习')
      await click('展开作答')
      assert(await field('你的回答').isDisabled())
    } finally {
      resumeProgress()
    }
    const reply = '只知道屏幕没有亮，故障原因还缺少证据。'
    await field('你的回答').fill(reply)
    await page.unroute('**/api/lessons/progress', slowTab)
    assert.equal(await page.locator('.quiz-room:not(.mini) textarea').inputValue(), reply)
    await click('提交答案')
    await click('基本懂')
    await button('已加入复习').waitFor()
    await click('已加入复习')
    await click('加入复习')
    await button('已加入复习').waitFor()
    await click(/^回到原课/)
    await page.waitForSelector('video')
    await page.reload()
    await click('设置')
    await click('数据与备份')
    await click('创建完整备份')
    await button('核对并恢复').waitFor({ timeout: 30000 })
    assert.doesNotMatch(await page.locator('.archive-table').innerText(), /无时间记录|Invalid Date/)
    await click('核对并恢复')
    await button('确认恢复备份').waitFor({ timeout: 30000 })
    await click('确认恢复备份')
    await page.waitForFunction(() => document.querySelectorAll('.archive-row:not(.archive-labels)').length >= 2,
      undefined, { timeout: 30000 })
    await click('今天')
    await button('继续学习').waitFor()
    assert.deepEqual(problems, [])
  } finally {
    await browser.close()
  }
}

test().catch(error => { console.error(error); process.exitCode = 1 })
