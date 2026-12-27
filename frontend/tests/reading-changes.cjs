// 仅供本轮 WebView2 的全新合成阅读库。调用方先运行 tests/seed_reading.py，独占 r数字 目录。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { randomUUID } = require('node:crypto')

const day = '2026-01-05'
const title23 = '比较走路用时，起点相同吗？'
const title24 = '平均数变大，结论就变了吗？'
const passage = '这里的关键是，**参加两次考试的可能并不是同一批学生**。即使每个人的分数都没变，只要样本构成发生变化，平均分就可能提高。'
const quote = passage.replaceAll('**', '')
const earlier = '走同一条路的用时也受参与者影响。如果样本构成发生变化，就不能直接比较两次的结果。'
const revised = '新说明更新了记录口径。请改用配对名册核查差异。'

// 先按脚本所在位置推导唯一允许的目录，再比对应用返回的路径。拒绝联接、符号链接和硬链接。
function fixture(dataRoot) {
  const project = path.resolve(__dirname, '../..')
  const batch = path.relative(path.join(project, '.qa'), dataRoot).split(path.sep)[0]
  assert.match(batch, /^studio-[a-z0-9-]{1,50}$/)
  const desktop = path.join(project, '.qa', batch, 'desktop')
  const id = path.basename(path.dirname(dataRoot))
  assert.match(id, /^r\d+$/)
  const root = path.join(desktop, id)
  const data = path.join(root, 'data')
  const source = path.join(root, 'reading-sample')
  assert.equal(dataRoot, data, '必须使用本轮独立的合成库')
  function checked(file, directory = false) {
    const parts = path.relative(project, file).split(path.sep)
    assert.equal(parts[0], '.qa')
    let current = project
    for (const part of parts) {
      current = path.join(current, part)
      const info = fs.lstatSync(current, { bigint: true })
      assert(!info.isSymbolicLink() && fs.realpathSync.native(current) === current, '拒绝经链接或重定向访问合成库')
      if (current !== file || directory) assert(info.isDirectory())
      else {
        assert(info.isFile() && info.nlink === 1n && info.size < 65536n)
        return info
      }
    }
  }
  checked(path.join(data, 'daily'), true)
  checked(path.join(source, '文章'), true)
  for (const name of ['2026-01-02-一段台阶.md', '2026-01-03-021.md', '2026-01-04-022.md']) {
    checked(path.join(source, '文章', name))
  }
  const config = path.join(data, 'daily', 'source.json')
  checked(config)
  const settings = JSON.parse(fs.readFileSync(config, 'utf8'))
  assert.equal(settings.source, source)
  assert.equal(settings.feedback, false)
  const feedback = path.join(data, 'daily', 'feedback')
  const localOnly = () => {
    checked(path.dirname(feedback), true)
    assert.equal(fs.lstatSync(feedback, { throwIfNoEntry: false }), undefined, '关闭反馈时不应产生交付目录')
  }
  localOnly()
  const snapshots = []
  function snapshot(name) {
    const file = path.join(source, name)
    const owner = checked(file)
    const read = () => {
      const now = checked(file)
      assert(now.ino === owner.ino && now.dev === owner.dev)
      return fs.readFileSync(file)
    }
    const original = read()
    const text = original.toString('utf8')
    assert(original.equals(Buffer.from(text)))
    let expected = original
    const write = value => {
      const next = Buffer.from(value)
      assert(read().equals(expected), '合成源被其他进程修改，停止覆盖')
      if (expected.equals(next)) return
      const handle = fs.openSync(file, 'r+')
      try {
        const info = fs.fstatSync(handle, { bigint: true })
        assert(info.ino === owner.ino && info.dev === owner.dev && info.nlink === 1n)
        fs.writeFileSync(handle, next)
        fs.ftruncateSync(handle, next.length)
        expected = next
      } finally {
        fs.closeSync(handle)
      }
      assert(read().equals(next), '合成源写入或恢复结果不一致')
    }
    snapshots.push(() => write(original))
    return { text, write }
  }
  const index = snapshot('00-每日阅读.md')
  const old = snapshot('文章/' + day + '-023.md')
  const paper = snapshot('文章/' + day + '-024.md')
  const log = path.join(source, '01-学习档案.md')
  checked(log)
  const initialLog = fs.readFileSync(log)
  assert(old.text.includes(title23) && paper.text.includes(title24))
  assert.equal(paper.text.split(passage).length, 2)
  assert.equal(index.text.split('| 024 |').length, 2)
  const without24 = index.text.replace(/^\| 2026-01-05 \| 024 \|[^\r\n]+(?:\r?\n|$)/m, '')
  assert(!without24.includes('| 024 |') && without24.includes('| 023 |'))
  function restore() {
    const issues = []
    for (const reset of snapshots.reverse()) {
      try { reset() } catch (error) { issues.push(error) }
    }
    if (issues.length) throw new AggregateError(issues, '未能完整还原隔离阅读源')
    checked(log)
    assert(initialLog.equals(fs.readFileSync(log)), '学习档案被改写')
    localOnly()
  }
  return { source, index, without24, old, paper, restore, localOnly }
}

module.exports = async function readingChanges(page, shot = async () => {}) {
  const origin = new URL(page.url())
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(origin.hostname))
  const api = (route, body) => page.evaluate(async ({ route, body }) => {
    const response = await fetch('/api/' + route, body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    })
    if (!response.ok) throw Error('合成阅读回归请求失败 ' + response.status + ' ' + route.split('?')[0])
    return response.json()
  }, { route, body })
  const { data_root, generation } = await api('bootstrap')
  const { source, index, without24, old, paper, restore, localOnly } = fixture(data_root)
  const catalogue = () => api('daily?history=true')
  const daily = issue => api('daily/' + day + '?issue=' + issue)
  const article = () => daily('024')
  const initial = await catalogue()
  assert.equal(initial.source, source)
  assert.equal(initial.feedback, false)
  assert.equal(initial.generation, generation)
  assert.deepEqual(initial.items.map(row => row.issue), ['024', '023', '022', '021', '001'])
  assert.equal((await api('inquiries?view=any&limit=1')).total, 0, '请为本轮单独生成全新的示例库')
  assert.equal((await article()).revision, 0)
  assert.equal((await daily('023')).revision, 0)
  const mutation = fields => api('inquiries', { generation, requestId: randomUUID(), ...fields })
  const record = row => api('inquiries/' + row.id)
  const home = () => api('inquiries/clues?scope=home')
  const hints = (row, issue) => row.clues.filter(c => c.source.issue === issue)
  const button = (scope, name) => scope.getByRole('button', { name, exact: true })
  const click = (scope, name) => button(scope, name).click()
  const nav = name => click(page.locator('.nav-rail'), name)
  const desk = page.locator('.iq-desk')
  const detail = page.locator('.iq-detail')
  const explore = detail.locator('.iq-explore')
  const dialog = page.locator('dialog.iq-dialog[open]').last()
  const reader = page.locator('.daily-workspace')
  const question = row => detail.getByRole('heading', { name: row.title, exact: true })
  const evidence = title => detail.locator('.iq-evidence').filter({ hasText: title })
  const suggestion = title => explore.locator('.iq-suggestion').filter({ hasText: title })
  async function open(row) {
    await nav('我的问题')
    await desk.locator('[data-inquiry="' + row.id + '"]').click()
    await question(row).waitFor()
  }
  async function manual() {
    await click(detail.locator('.iq-tools'), '带着问题学习')
    await explore.getByLabel('查找相关资料').waitFor()
    await explore.getByText('正在核对文章原段…').waitFor({ state: 'hidden' })
  }
  async function add(row, title) {
    await manual()
    await click(suggestion(title), '加入证据')
    await dialog.getByRole('heading', { name: row.title, exact: true }).waitFor()
    await dialog.getByLabel('和问题的关系').selectOption({ label: '说明前提' })
    await click(dialog, '加入证据')
    await dialog.waitFor({ state: 'hidden' })
    await click(explore, '回到问题')
    await evidence(title).waitFor()
  }
  const privacy = '仅供个人回看的合成标记'
  const titles = ['为什么平均分提高后，还要核对样本构成？', '分组比较时，怎样看出样本差异？', '平均分这三个字在版面上应该怎样对齐？']
  const unexpected = []
  function checkRequest(req) {
    const url = new URL(req.url())
    if (url.origin !== origin.origin && /^https?:$/.test(url.protocol)) unexpected.push('外部网络请求')
    if (/^\/api\/(?:inquiries(?:\/|$)|daily\/\d{4}-\d{2}-\d{2}\/reading$)/.test(url.pathname)) return
    const payload = [req.postData() || '', ...url.searchParams.values()].join('\n')
    if ([privacy, ...titles].some(value => payload.includes(value))) unexpected.push('个人记录进入其他任务')
  }
  page.on('request', checkRequest)
  try {
    // 15–19、32 以索引登记先后模拟新增文章。同一天的两篇分别命中，只有共同词的排版问题不应命中。
    index.write(without24)
    old.write(old.text + '\n## 路程与样本\n\n' + earlier + '\n')
    const create = title => mutation({ action: 'create', title, initial: '等待核对' })
    const a = await create(titles[0])
    const b = await create(titles[1])
    const unrelated = await create(titles[2])
    const explanation = privacy + '，先看两张名单。'
    await mutation({ action: 'explain', id: a.id, revision: a.revision, text: explanation })
    assert.deepEqual((await record(a)).clues.map(c => c.source.quote), [earlier])
    await open(a)
    await suggestion(title23).waitFor()
    assert.equal(await suggestion(title24).count(), 0)
    index.write(index.text)
    const pair = [a.id, b.id].sort()
    for (const row of [a, b]) {
      const doc = await record(row)
      assert.deepEqual(doc.clues.map(c => c.source.issue), ['024', '023'])
      assert(doc.clues.every(c => c.source.date === day && c.level === 'strong'))
      assert.equal(hints(doc, '024')[0].source.quote, quote)
    }
    assert.deepEqual((await record(unrelated)).clues, [])
    // 35 手动探索按角度统计，再切回全部并按真实归档顺序串读。
    await manual()
    await click(explore, '样本构成')
    assert.equal(await suggestion(title23).count(), 0)
    await button(explore, '按归档时间加入 1 条线索').waitFor()
    await click(explore, '不同角度')
    await click(explore, '按归档时间加入 2 条线索')
    await button(suggestion(title24), '已在串读中').waitFor()
    assert.deepEqual((await record(a)).trail.map(s => s.issue), ['023', '024'])
    assert.equal(await explore.getByRole('button', { name: /按归档时间加入/ }).count(), 0)
    await shot('reading-changes-trail')
    await click(explore, '回到问题')

    // 18、30 刷新真实首页，检查同一段对不同问题各一条，且标识不变。
    await nav('今天')
    const banner = page.locator('.daily-banner')
    const homeClue = banner.locator('.iq-clue.home')
    const initialClues = (await home()).items
    assert.deepEqual(initialClues.map(c => c.inquiryId).sort(), pair)
    assert.equal(new Set(initialClues.map(c => c.id)).size, 2)
    await button(homeClue, '另有 1 条线索').waitFor()
    for (let pass = 0; pass < 2; pass++) {
      const [response] = await Promise.all([
        page.waitForResponse(r => {
          const u = new URL(r.url())
          return u.pathname === '/api/inquiries/clues' && u.searchParams.get('scope') === 'home'
        }),
        click(banner, '刷新每日文章')
      ])
      assert(response.ok())
      assert.deepEqual((await response.json()).items.map(c => c.id).sort(), initialClues.map(c => c.id).sort())
      await button(homeClue, '另有 1 条线索').waitFor()
      assert.equal(await homeClue.locator('section').count(), 1)
    }
    await click(homeClue, '另有 1 条线索')
    for (const row of [a, b]) await button(homeClue, row.title).waitFor()
    await shot('reading-changes-home')

    // 64 关闭反馈仍能正式提交三道合成题。答题前不应透露相关问题及论据。
    await banner.locator('.headline').click()
    const articleClue = reader.locator('.iq-clue.reader')
    await articleClue.getByText(/独立尝试三题后/).waitFor()
    assert.equal(await articleClue.locator('section').count(), 0)
    await click(reader.locator('.daily-tabs'), '三道题')
    const quiz = reader.locator('.daily-question')
    for (const answer of ['A', '75', 'B']) {
      if (answer === '75') await quiz.locator('input[inputmode=decimal]').fill(answer)
      else await quiz.locator('.daily-choice').filter({ has: page.locator('input[value="' + answer + '"]') }).click()
      await click(quiz, '提交本题')
      await quiz.getByText(new RegExp('答案 ' + answer + '$')).waitFor()
      if (answer !== 'B') await click(quiz, '下一题')
    }
    await click(reader.locator('.daily-tabs'), '阅读')
    await click(articleClue, '另有 1 条线索')
    await button(articleClue, b.title).waitFor()

    // 20–21 上下文和阅读页位置。仅打开线索，既不加证据，也不改原解释。
    const section = articleClue.locator('section').filter({ hasText: a.title })
    const scroll = () => reader.locator('.daily-page').evaluate(el => el.scrollTop)
    await button(section, '看看这一段').scrollIntoViewIfNeeded()
    const position = await scroll()
    const [seen] = await Promise.all([
      page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/inquiries/clues'),
      click(section, '看看这一段')
    ])
    assert(seen.ok())
    assert.equal(seen.request().postDataJSON().state, 'seen')
    await dialog.locator('.iq-original blockquote').filter({ hasText: quote }).waitFor()
    const context = await dialog.locator('.iq-original').innerText()
    assert(context.indexOf('两份成绩表') >= 0 && context.indexOf('两份成绩表') < context.indexOf(quote))
    assert(context.indexOf('先核对学号') > context.indexOf(quote))
    await shot('reading-changes-context')
    await click(dialog, '关闭原文回查')
    await dialog.waitFor({ state: 'hidden' })
    assert(Math.abs((await scroll()) - position) <= 2, '关闭线索应回到阅读位置')
    assert.equal((await record(a)).evidenceCount, 0)
    assert.equal((await record(a)).current, explanation)
    assert(!(await home()).items.some(c => c.inquiryId === a.id))
    await open(a)
    const answered = await article()
    assert.equal(answered.delivery, 'local')
    assert.equal(answered.feedback, false)
    assert.deepEqual(answered.questions.map(q => q.events.map(e => [e.action, e.correct, e.shared])),
      [[['submit', true, false]], [['submit', true, false]], [['submit', true, false]]])
    localOnly()
    // 置入非零进度和私密笔记，避免仅以空白初始状态验证回查无写入。
    const reading = await api('daily/' + day + '/reading', {
      generation, channel: answered.channel, version: answered.version, revision: answered.revision,
      issue: '024', offset: 137, percent: 32, read: false, unfolded: true, guess: 1,
      note: privacy + '，再看一次学号。', anchor: { section: '先看看名单', block: 2, ratio: 0.3 }
    })
    const state = doc => [doc.revision, doc.offset, doc.percent, doc.anchor, doc.unfolded, doc.read, doc.guess,
      doc.favorite, doc.note, doc.clips, doc.questions, doc.delivery, doc.feedback]
    assert.deepEqual(state(await article()), state(reading))

    // 13–14、32 同一原段分别关联两个问题，两篇同日文章也分别关联到同一问题。
    await add(a, title24)
    await add(a, title23)
    await open(b)
    await add(b, title24)
    const aLinked = await record(a)
    const bLinked = await record(b)
    assert.equal(aLinked.evidenceCount, 2)
    assert.equal(bLinked.evidenceCount, 1)
    assert.deepEqual(aLinked.evidence.map(e => e.source.issue), ['024', '023'])
    const saved = aLinked.evidence[0]
    assert.equal(saved.source.quote, quote)
    assert.deepEqual(saved.source, bLinked.evidence[0].source)
    assert.notEqual(saved.id, bLinked.evidence[0].id)
    const counts = async () => (await catalogue()).items.filter(r => r.date === day).map(r => [r.issue, r.inquiryCount])
    assert.deepEqual(await counts(), [['024', 2], ['023', 1]])
    await click(evidence(title24), '解除关联')
    await evidence(title24).waitFor({ state: 'hidden' })
    assert.equal((await record(b)).evidenceCount, 0)
    assert.deepEqual((await record(a)).evidence, aLinked.evidence)
    assert.deepEqual(await counts(), [['024', 1], ['023', 1]])

    // 27–29 已验证和暂停的问题不主动推荐，重新探索后保留验证记录。关闭全局提醒仍能手动探索。
    const option = async name => {
      await click(detail, '问题选项')
      await click(detail.locator('.iq-actions'), name)
    }
    const verified = await mutation({ id: b.id, revision: (await record(b)).revision, action: 'check',
      text: '核对两份名单', basis: '逐项检查配对结果', verified: true })
    assert.equal(verified.status, 'verified')
    assert.deepEqual((await record(b)).clues, [])
    await open(b)
    await option('重新探索')
    await detail.locator('.iq-title-block').getByText(/正在探索/).waitFor()
    const resumed = await record(b)
    assert.deepEqual(resumed.checks, verified.checks)
    assert.equal(resumed.clues.length, 2)
    await option('暂时放下')
    await detail.locator('.iq-title-block').getByText(/暂时放下/).waitFor()
    assert.deepEqual((await record(b)).clues, [])
    await option('继续探索')
    await detail.locator('.iq-title-block').getByText(/暂时放下/).waitFor({ state: 'hidden' })
    assert.equal((await record(b)).clues.length, 2)
    async function enable(value) {
      await nav('设置')
      await click(page.locator('.settings-switch'), '问题与线索')
      const settings = page.locator('.iq-settings')
      const control = settings.getByRole('switch', { name: '主动寻找问题线索' })
      assert.equal(await control.isChecked(), !value)
      await control.click()
      await settings.getByText('已保存到本机', { exact: true }).waitFor()
      assert.equal(await control.isChecked(), value)
      assert.equal((await home()).preferences.enabled, value)
    }
    await enable(false)
    try {
      assert.deepEqual((await home()).items, [])
      assert.deepEqual((await record(b)).clues, [])
      await open(b)
      assert.equal(await explore.locator('.iq-suggestion').count(), 0)
      await manual()
      await suggestion(title24).waitFor()
      await suggestion(title23).waitFor()
      await shot('reading-changes-manual')
      await click(explore, '回到问题')
    } finally {
      await enable(true)
    }

    // 31 仅移动原句，保留原有证据快照，临时定位后返回同一问题。
    await open(a)
    assert.equal(await detail.locator('.iq-sources').count(),0)
    await click(detail, '展开证据栏')
    await evidence(title24).waitFor()
    const view = async notice => {
      await click(evidence(title24), '查看原文')
      await dialog.locator('.iq-hint').filter({ hasText: notice }).waitFor()
    }
    const close = async () => {
      await click(dialog, '返回')
      await dialog.waitFor({ state: 'hidden' })
    }
    const checkSnapshot = async () => {
      const now = await record(a)
      assert.deepEqual(now.evidence, aLinked.evidence)
      assert.deepEqual(now.versions, aLinked.versions)
      assert.equal(now.revision, aLinked.revision)
    }
    paper.write(paper.text.replace(passage, '修订说明：补充核对范围，原有判断保留在下段。\n\n' + passage))
    assert.notEqual((await article()).contentVersion, saved.source.contentVersion)
    await view('已按原选段重新定位')
    await dialog.locator('.iq-original').getByText(/修订说明/).waitFor()
    await click(dialog, '定位到全文')
    await reader.locator('.reader-strip').filter({ hasText: '临时查阅' }).waitFor()
    await reader.locator('.daily-evidence p').filter({ hasText: quote }).waitFor()
    await page.waitForFunction(() => {
      const block = document.querySelector('.daily-evidence strong')
      const frame = document.querySelector('.daily-page')
      if (!block || !frame) return false
      const p = block.getBoundingClientRect(), view = frame.getBoundingClientRect()
      return p.bottom > view.top && p.top < view.bottom
    })
    await shot('reading-changes-repositioned')
    await click(reader.locator('.daily-tabs'), '我的问题')
    await question(a).waitFor()
    await checkSnapshot()
    assert.deepEqual(state(await article()), state(reading))
    // 33–34 同节重句、严重改写、撤下索引分别处理。一律保留旧引文且不能自动跳到错误位置。
    const unavailable = async (notice, name) => {
      await view(notice)
      assert.equal(await button(dialog, '定位到全文').count(), 0)
      await dialog.locator('blockquote').filter({ hasText: quote }).waitFor()
      if (name) await shot(name)
      await checkSnapshot()
    }
    paper.write(paper.text.replace(passage, passage + '\n\n' + passage))
    await unavailable('原句出现多次')
    await close()
    paper.write(paper.text.replace(passage, revised))
    const revision = hints(await record(a), '024')
    assert.equal(revision.length, 1)
    assert.equal(revision[0].kind, '原文有修订')
    assert.equal(revision[0].source.quote, revised)
    await unavailable('找不到这段原句')
    await dialog.locator('summary').filter({ hasText: '查看当前全文' }).click()
    await dialog.locator('details[open] p').filter({ hasText: revised }).waitFor()
    await shot('reading-changes-rewritten')
    await close()
    paper.write(paper.text)
    index.write(without24)
    await unavailable('原文章暂时无法核对', 'reading-changes-offline')
    assert.equal(await dialog.locator('details').count(), 0)
    await close()
    index.write(index.text)
    await click(evidence(title24), '查看原文')
    await button(dialog, '定位到全文').waitFor()
    await close()
    await checkSnapshot()
    assert.deepEqual(state(await article()), state(reading))
    assert.equal((await daily('023')).revision, 0)
    await nav('今天')
    await banner.locator('.headline').filter({ hasText: title24 }).waitFor()
    // 65 仅核对本次窗口实际发出的请求和本轮交付目录，外部收集任务不在本脚本中执行。
    assert.deepEqual(unexpected, [])
    return { questions: 3, linkedIssues: 2, independentAnswers: 3, feedback: false, checks: [
      '旧文与新归档', '共同词不误推', '首页刷新去重', '跨问题关联与解除', '专题串读', '旧证据回查',
      '移位、重句、改写、离线后恢复', '单题暂停与主动推荐开关', '本机作答无交付'
    ] }
  } finally {
    page.off('request', checkRequest)
    restore()
  }
}
