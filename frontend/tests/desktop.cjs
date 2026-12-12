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
    await click('今天')
    await click('继续学习')
    await page.waitForFunction(() => {
      const video = document.querySelector('video')
      return video && video.readyState >= 2 && Math.abs(video.currentTime - 42) < 2
    })
    await page.waitForSelector('.pdf-text-layer span')
    await click('笔记')
    await field('笔记内容').fill('先取证，再尝试解释。')
    await click('保存笔记')
    await page.locator('.stamp').first().waitFor()
    await click('练习')
    await click('展开作答')
    await field('你的回答').fill('只知道屏幕没有亮，故障原因还缺少证据。')
    await click('提交答案')
    await click('基本懂')
    await button('已加入复习').waitFor()
    await click('已加入复习')
    await click('加入复习')
    await button('已加入复习').waitFor()
    await click(/^回到原课/)
    await page.waitForSelector('video')
    assert.deepEqual(problems, [])
  } finally {
    await browser.close()
  }
}

test().catch(error => { console.error(error); process.exitCode = 1 })
