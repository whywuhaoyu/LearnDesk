// 仅在项目 .qa 的全新隔离库中模拟开考、核对和交卷回执丢失。无需接入真实题库或桌面窗口。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright-core')

async function exerciseExamReceipts(page, origin, dataRoot) {
  const base = new URL(origin)
  assert.equal(base.protocol, 'http:')
  assert.equal(base.hostname, '127.0.0.1')
  const qa = path.resolve(__dirname, '../../.qa'), root = path.resolve(dataRoot)
  const parts = path.relative(qa, root).split(path.sep)
  assert(parts.length >= 3 && parts.at(-1) === 'data' && parts.every(p => !['', '.', '..'].includes(p)))
  assert(!path.isAbsolute(path.relative(qa, root)))
  for (let i = 0; i <= parts.length; i++) {
    const dir = path.join(qa, ...parts.slice(0, i))
    assert(fs.lstatSync(dir).isDirectory() && !fs.lstatSync(dir).isSymbolicLink())
    assert.equal(fs.realpathSync.native(dir).toLowerCase(), dir.toLowerCase())
  }
  const api = async (url, body) => {
    const target = base.origin + '/api' + url
    const result = body ? await page.request.post(target, {data: body}) : await page.request.get(target)
    assert.equal(result.status(), 200, url + ' 接口状态异常')
    return result.json()
  }
  const boot = await api('/bootstrap')
  assert.equal(boot.data_root.toLowerCase(), root.toLowerCase())
  assert.equal(boot.banks.length, 0, '考试回执测试仅在新建的空白隔离库运行')
  const { generation } = boot
  const bank = await api('/banks', {generation, title: '隔离回执测试'})
  const chapter = '判断依据'
  const question = await api('/questions', {generation, question: {
    bank_id: bank.id, chapter, question_type: 'short_answer',
    title: '要判断样本是否具有代表性，需要核对什么？', reference: '本轮计时期间不可看见的参考答案',
  }})
  const paper = await api('/exams', {generation, request_id: crypto.randomUUID(), config: {
    bank_id: bank.id, question_types: ['short_answer'], chapters: [chapter], count: 1, timing: {multiplier: 5},
  }})
  const exam = '/exams/' + paper.id
  const button = name => page.getByRole('button', {name, exact: true}).first()
  const assertLocked = async () => {
    await page.keyboard.press('Control+k')
    await page.keyboard.press('Control+Shift+q')
    assert.equal(await page.locator('.search-launch,.quick-ask,.mode-strip,.exam-history,[role=dialog]').count(), 0)
    for (const name of ['我的问题', '每日阅读', '资料', '设置']) assert(await button(name).isDisabled())
    assert(!(await page.locator('body').innerText()).includes('本轮计时期间不可看见的参考答案'))
  }
  page.setDefaultTimeout(10000)
  await page.goto(base.origin)
  await button('练习').click()
  await button('模拟考试').click()
  await button('开始考试').waitFor()

  // 请求根本没到服务端时，核对后仍是待开始，不能无故开始计时。
  const startPath = '**/api' + exam + '/start'
  await page.route(startPath, route => route.abort(), {times: 1})
  await button('开始考试').click()
  await page.getByText('已核对这份试卷，尚未开始计时。').waitFor()
  assert.equal((await api(exam)).status, 'prepared')
  await button('全局搜索').waitFor()

  // 开考已生效，故意暂扣成功回执并令第一次只读核对失败。
  let starts = 0, submits = 0, release, signal
  const held = new Promise(resolve => {release = resolve})
  const started = new Promise(resolve => {signal = resolve})
  await page.route(startPath, async route => {
    starts++
    const response = await route.fetch()
    signal(await response.json())
    await held
    await route.abort()
  })
  await page.route('**/api' + exam, route => route.abort(), {times: 1})
  await button('开始考试').click()
  const active = await started
  try {
    assert.equal(active.status, 'active')
    assert.equal(active.items[question.id].question_snapshot.reference, '')
    await assertLocked()
  } finally { release() }
  await button('核对考试状态').waitFor()
  await assertLocked()
  await button('核对考试状态').click()
  const answer = page.getByLabel('考试答案', {exact: true})
  await answer.waitFor()
  await assertLocked()
  assert.equal((await api(exam)).deadline, active.deadline)
  assert.equal(starts, 1)

  const text = '应核对抽样方式和总体构成。'
  await answer.fill(text)
  await page.route('**/api' + exam + '/submit', async route => {
    submits++
    await route.fetch()
    await route.abort()
  })
  await button('交卷').click()
  await page.getByRole('dialog').getByRole('button', {name: '交卷', exact: true}).click()
  await page.getByRole('heading', {name: '考试复盘', exact: true}).waitFor()
  await button('全局搜索').waitFor()
  const finished = await api(exam)
  assert.equal(finished.status, 'submitted')
  assert.equal(finished.deadline, active.deadline)
  assert.equal(finished.items[question.id].answer.text, text)
  assert.equal(submits, 1)
  assert.equal((await api('/exams?bank_id=' + bank.id)).rounds.length, 1)
  console.log('考试回执通过，未送达、开考回执丢失、核对失败再查、交卷回执丢失，原截止时间和答案保持一致。')
}

module.exports = { exerciseExamReceipts }
if (require.main === module) (async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true})
  try {
    const context = await browser.newContext({viewport: {width: 1360, height: 850}})
    await exerciseExamReceipts(await context.newPage(), process.argv[2], process.argv[3])
  } finally { await browser.close() }
})().catch(error => { console.error(error); process.exitCode = 1 })
