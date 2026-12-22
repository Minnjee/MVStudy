// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { currentActor, setToken, signOut } from '../platform'
import AssistantPage from './AssistantPage.vue'

let page
const lesson = { case_id: 'edge', title: '边缘检测', version: 3 }
const json = (data, status = 200) => new Response(JSON.stringify(data), { status })
const calls = path => fetch.mock.calls.filter(([url]) => url.startsWith('/api/' + path))
const body = path => JSON.parse(calls(path).at(-1)[1].body)
const teacher = { user_id: 't', role_id: 'teacher', permissions: ['case.read', 'run.create', 'analytics.read'],
  classes: [{ class_id: 'c1', relation: 'teacher' }, { class_id: 'c2', relation: 'teacher' }] }

async function start(teacherMode = false, actor = teacher, overrides = {}) {
  setToken('test-token')
  currentActor.value = actor
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/', component: {} }, { path: '/login', component: {} }, { path: '/assistant', component: AssistantPage },
    { path: '/cases/:caseId/versions/:version', component: {} },
  ] })
  await router.push('/assistant')
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const path = url.split('?')[0].slice(5)
    if (overrides[path]) return overrides[path](init)
    if (path === 'health') return json({ status: 'ok' })
    if (path === 'cases') return json({ items: [lesson] })
    if (path === 'algorithms') return json({ items: [{ algorithm_id: 'edge', algorithm_version: '1', name: '梯度' }] })
    if (path === 'files') return json({ file_id: 'image-1' })
    throw new Error('未预期的请求 ' + url)
  }))
  page = mount(AssistantPage, { attachTo: document.body, props: { teacherMode }, global: { plugins: [router] } })
  await flushPromises()
  return router
}

async function click(label) {
  const button = page.findAll('button').find(b => b.text().includes(label))
  expect(button, label).toBeTruthy()
  await button.trigger('click')
  await flushPromises()
}

afterEach(() => {
  page?.unmount()
  signOut()
  vi.unstubAllGlobals()
})

it.each([true, false])('两入口使用同一静态评审和来源定位 teacher=%s', async mode => {
  await start(mode, teacher, {
    questions: () => json({ status: 'answered', answer: '用于筛选强边缘', citations: [{ material_id: 'm1', locator: '讲义/第2段' }] }),
    reviews: () => json({ review_id: 'r1', rule_version: '1.0', summary: '完成', findings: [
      { id: '1', file: 'submission.py', line_start: 2, title: '未定义', category: 'potential_correctness' },
    ] }),
  })
  await page.get('#course-question').setValue('高阈值的作用？')
  await click('提交问题')
  expect(body('questions')).toEqual({ question: '高阈值的作用？', case_id: 'edge', version: 3 })
  await click('代码评审')
  await page.get('.editor textarea').setValue('x = 1\nprint(y)')
  await page.get('.editor-foot button').trigger('click')
  await flushPromises()
  expect(body('reviews')).toEqual({ source: 'x = 1\nprint(y)', language: 'python' })
  expect(page.get('.review-line-link').text()).toContain('第 2 行')
  expect(page.get('.severity').text()).toContain('潜在正确性问题')
  expect(calls('assistant/turns')).toHaveLength(0)
  await click('课程问答')
  expect(page.text()).toContain('讲义/第2段')
  expect(page.text()).toContain('m1')
  expect(calls('questions')).toHaveLength(1)
  expect(calls('questions')[0][1].headers.get('Authorization')).toBe('Bearer test-token')
  expect(page.text().includes('班级学情')).toBe(!mode)
})

it('只提交一次登记算法，查询进度沿用服务端编号', async () => {
  await start(false, teacher, { 'assistant/turns': init => {
    const status = JSON.parse(init.body).intent === 'run_status'
    return json({ state: status ? 'completed' : 'submitted', result: {
      run_id: 'real-948', status: status ? 'succeeded' : 'queued', outputs: [],
    } })
  } })
  await click('算法运行')
  const input = page.get('input[type=file]')
  Object.defineProperty(input.element, 'files', { value: [new File(['png'], 'test.png', { type: 'image/png' })] })
  await input.trigger('change')
  await click('运行算法')
  expect(body('assistant/turns')).toMatchObject({ intent: 'run', input_file_id: 'image-1',
    case_id: 'edge', version: 3, algorithm_id: 'edge', algorithm_version: '1', params: {} })
  expect(page.text()).toContain('real-948')
  await click('刷新进度')
  expect(body('assistant/turns')).toMatchObject({ intent: 'run_status', run_id: 'real-948' })
  expect(calls('files')).toHaveLength(1)
  expect(page.text()).toContain('已完成')
})

it('学生不能进入教师页', async () => {
  await start(true, { ...teacher, role_id: 'student' })
  expect(page.text()).toContain('无权')
  expect(fetch).not.toHaveBeenCalled()
})

it('按权限展示，探针失败不显示正常', async () => {
  await start(false, { ...teacher, role_id: 'student', permissions: [] }, { health: () => json({}, 503) })
  expect(page.text()).not.toContain('班级学情')
  expect(page.text()).toContain('无权')
  expect(page.text()).toContain('连接失败')
  expect(calls('cases')).toHaveLength(0)
})

it('班级切换清除旧数据，区分 0、无分母和无权', async () => {
  await start(false, teacher, {
    'classes/c1/analytics': () => json({ class_id: 'c1', submitted_pairs: 0, assigned_pairs: 4,
      completion_rate: 0, run_success_rate: null, top_topics: [{ topic: '阈值', count: 2 }], as_of: '2026-12-17T00:00:00Z' }),
    'classes/c2/analytics': () => json({ error: { message: '无权查看此班级' } }, 403),
  })
  await click('班级学情')
  expect(page.text()).toContain('0%')
  expect(page.text()).toContain('暂无数据')
  expect(page.text()).toContain('阈值')
  await page.get('#stats-class').setValue('c2')
  await flushPromises()
  expect(page.text()).not.toContain('阈值')
  expect(page.text()).toContain('无权查看此班级')
})

it('加载中与无可见案例均允许直接评审，切换入口不会请求作业明细', async () => {
  let finish
  await start(false, teacher, { cases: () => new Promise(resolve => { finish = resolve }) })
  expect(page.text()).toContain('正在加载课程')
  await click('代码评审')
  expect(page.get('.editor textarea').isVisible()).toBe(true)
  finish(json({ items: [] }))
  await flushPromises()
  await click('课程问答')
  expect(page.text()).toContain('暂无可用课程')
  expect(calls('submissions')).toHaveLength(0)
})

it('服务端拒绝课程问答后不保留旧引用，账号失效后退出', async () => {
  let expired = false
  await start(false, teacher, { questions: () => expired
    ? json({ error: { message: '请登录' } }, 401)
    : json({ status: 'answered', answer: '回答', citations: [{ material_id: 'abc', locator: '第一章' }] }),
  })
  await page.get('#course-question').setValue('什么是阈值？')
  await click('提交问题')
  expect(page.text()).toContain('第一章')
  expired = true
  await click('提交问题')
  expect(page.text()).not.toContain('第一章')
  expect(page.text()).toContain('登录已失效')
  expect(currentActor.value).toBeNull()
})

it('管理员明确提交班级编号后才查询，修改编号即清空原结果', async () => {
  await start(false, { ...teacher, role_id: 'admin', classes: [] }, {
    'classes/c1/analytics': () => json({ class_id: 'c1', assigned_pairs: 4, submitted_pairs: 2,
      completion_rate: 0.5, run_success_rate: null, top_topics: [], as_of: '2026-12-18T00:00:00Z' }),
  })
  await click('班级学情')
  await page.get('#stats-class').setValue('c1')
  expect(calls('classes')).toHaveLength(0)
  await click('刷新数据')
  expect(page.text()).toContain('50%')
  await page.get('#stats-class').setValue('c2')
  expect(page.text()).not.toContain('50%')
  expect(calls('classes')).toHaveLength(1)
})

it('独立入口拒绝学生拼接作业编号，返回后仍在当前入口', async () => {
  const router = await start(false, { ...teacher, role_id: 'student', permissions: ['case.read'] })
  await router.push('/assistant?submission_id=s1&file_id=f1')
  await flushPromises()
  expect(page.text()).toContain('当前账号无权评审作业')
  expect(calls('submissions')).toHaveLength(0)
  await page.get('.notice a').trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.fullPath).toBe('/assistant')
  expect(page.get('.editor textarea').isVisible()).toBe(true)
})
