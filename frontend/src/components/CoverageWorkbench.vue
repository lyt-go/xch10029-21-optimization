<template>
  <section class="cw-panel" :data-testid="'coverage-workbench'" :data-mode="mode">
    <header class="cw-head">
      <div>
        <h3 class="cw-title">
          {{ mode === 'drill' ? '覆盖筛选 · 演练补招工作台' : '科普宣传 · 受众批次覆盖筛选' }}
          <span class="cw-version">{{ state?.workspace.filter_version ?? 'coverage-v2' }}</span>
        </h3>
        <p class="cw-sub">
          {{ mode === 'drill'
            ? '优化覆盖筛选：按原活动＋受众编号＋实际接收对象去重，解决受众换批次后补招名单重复；按经核对的演练补招范围单办理真实通知。'
            : '科普宣传受众换批次后，覆盖筛选按活动作用域合并同一受众，跨批次重复名单不再重复补招；与演练通知共用受众关联。' }}
        </p>
      </div>
      <button class="btn cw-reload" data-testid="reload-coverage" type="button" :disabled="loading" @click="reload">
        {{ loading ? '读取中…' : '重新打开名单' }}
      </button>
    </header>

    <p v-if="errorMessage" class="cw-error" role="alert" data-testid="coverage-error">{{ errorMessage }}</p>
    <p v-if="notice" class="cw-notice" role="status" data-testid="coverage-notice">{{ notice }}</p>

    <template v-if="state">
      <!-- 范围单横幅 -->
      <div v-if="mode === 'drill' && state.drill_view.scope_doc" class="cw-scope" data-testid="scope-doc">
        <div class="cw-scope-main">
          <span class="cw-badge ok">已核对 · 两份名单均已核</span>
          <strong>{{ state.drill_view.scope_doc.scope_doc_no }}</strong>
          <span>{{ state.drill_view.scope_doc.title }}</span>
        </div>
        <div class="cw-scope-meta">
          <span>演练：{{ state.drill?.['演练方案'] ?? '鲁甸泥石流紧急疏散演练' }}（{{ state.drill?.['演练日期'] ?? '2026-12-05' }}）</span>
          <span>隐患点：{{ state.drill_view.hazard_point }}</span>
          <span>核对人：{{ state.drill_view.scope_doc.verifier }} · {{ state.drill_view.scope_doc.verified_at }}</span>
          <span>关联科普活动：{{ state.education?.['活动主题'] ?? '泥石流逃生路线与自救互救' }}（{{ state.education?.['关联隐患点'] ?? 'HP-25003' }}）</span>
        </div>
      </div>

      <!-- 规则条 -->
      <div class="cw-rules" data-testid="coverage-rules">
        <article v-for="rule in state.rules" :key="rule.code" class="cw-rule" :title="rule.detail">
          <strong>{{ rule.title }}</strong>
          <span>{{ rule.detail }}</span>
        </article>
      </div>

      <!-- 统计卡片 -->
      <div class="cw-stats">
        <article class="cw-stat" data-testid="stat-scope-total">
          <span>补招范围条目</span><strong>{{ state.stats.scope_entries_total }}</strong>
        </article>
        <article class="cw-stat" data-testid="stat-school-pending">
          <span>学校待办理</span><strong>{{ state.stats.school_pending }}</strong>
        </article>
        <article class="cw-stat" data-testid="stat-resident-notified">
          <span>居民已发通知（保留）</span><strong>{{ state.stats.resident_notified }}</strong>
        </article>
        <article class="cw-stat" data-testid="stat-notifications">
          <span>正式通知台账</span><strong>{{ state.stats.notifications_total }}</strong>
        </article>
        <article class="cw-stat" data-testid="stat-checkins">
          <span>实际签到记录</span><strong>{{ state.stats.checkins_total }}</strong>
        </article>
      </div>

      <!-- ============ 演练模式：覆盖筛选结果 ============ -->
      <template v-if="mode === 'drill'">
        <h4 class="cw-section-title">一、覆盖筛选结果（从未参训 / 从未签到者必须在补招范围里）</h4>
        <div class="cw-groups">
          <section v-for="group in state.drill_view.groups" :key="group.list_id" class="cw-group" :data-testid="`group-${group.list_id}`">
            <header class="cw-group-head">
              <div>
                <h5>{{ group.list_name }}</h5>
                <p>
                  <span v-if="group.teacher">带队老师：{{ group.teacher }}　</span>
                  <span v-if="group.class_name">班级：{{ group.class_name }}　</span>
                  <span v-if="group.village">区域：{{ group.village }}　</span>
                  <span class="cw-badge ok">{{ group.verify_status ?? '已核' }}</span>
                </p>
              </div>
              <div class="cw-group-counts">
                <span>待办 <b data-testid="group-pending">{{ group.pending_count }}</b></span>
                <span>已通知 <b>{{ group.notified_count }}</b></span>
              </div>
            </header>
            <div class="cw-table-scroll">
              <table class="cw-table">
                <thead>
                  <tr>
                    <th>原候补号 / 编号</th><th>姓名</th><th>受众编号</th><th>组别</th>
                    <th>未覆盖依据</th><th>签到核对</th><th>通知状态</th><th>办理车次</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="entry in group.entries" :key="entry.entry_id"
                      :data-testid="`coverage-entry-${entry.entry_id}`"
                      :data-state="entry.coverage_state">
                    <td class="cw-mono">{{ entry.original_wait_no }}</td>
                    <td>{{ entry.name }}</td>
                    <td class="cw-mono">{{ entry.person_code }}</td>
                    <td>{{ entry.group_type }}<span v-if="entry.class_name"> / {{ entry.class_name }}</span></td>
                    <td>{{ entry.never_reason }}</td>
                    <td>
                      <span v-if="entry.coverage.covered_by_checkin" class="cw-badge warn">
                        已签到：{{ entry.coverage.unique_checkins.map((c) => c.checkin_no).join('、') }}
                      </span>
                      <span v-else class="cw-badge muted">无本活动有效签到</span>
                      <div v-if="entry.coverage.merged_duplicate_checkins.length" class="cw-mini">
                        重复签到已合并：{{ entry.coverage.merged_duplicate_checkins.join('、') }}
                      </div>
                      <div v-if="entry.coverage.ignored_checkins.length" class="cw-mini warn-text">
                        跨隐患点签到不互抵：{{ entry.coverage.ignored_checkins.map((c) => `${c.checkin_no}@${c.hazard_point}`).join('、') }}
                      </div>
                    </td>
                    <td>
                      <span v-if="entry.already_notified" class="cw-badge ok">已发 {{ entry.notifications[0]?.notification_no }}</span>
                      <span v-else-if="entry.coverage.covered_by_checkin" class="cw-badge warn">已覆盖·不发通知</span>
                      <span v-else class="cw-badge pending">待补招通知</span>
                      <div v-if="entry.conflict" class="cw-mini warn-text">{{ entry.conflict }}</div>
                    </td>
                    <td>{{ entry.bus_id ?? '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <!-- 已覆盖但不在补招条目里的人（CV-630 等） -->
        <section class="cw-covered" data-testid="covered-outside">
          <h5>已覆盖人员（补签到 / 已参训，两车都不收通知）</h5>
          <div class="cw-chip-row">
            <article v-for="p in state.drill_view.covered_outside_scope" :key="p.person_code"
                     class="cw-chip" :data-testid="`covered-${p.person_code}`">
              <strong>{{ p.name }}</strong>
              <span class="cw-mono">{{ p.person_code }}</span>
              <span class="cw-badge warn">
                {{ p.late_checkins.length ? `补签到 ${p.late_checkins.join('、')}` : `签到 ${p.unique_checkins.join('、')}` }}
                已覆盖
              </span>
              <span class="cw-chip-decision">{{ p.decision }}</span>
            </article>
          </div>
        </section>

        <!-- 签到审计 -->
        <section class="cw-audit" data-testid="checkin-audit">
          <h5>实际签到核对（同一次覆盖重复只计一次 · 跨隐患点不互抵）</h5>
          <div class="cw-audit-grid">
            <div><b>{{ state.checkin_audit.scope_checkin_rows }}</b><span>本活动签到原始行</span></div>
            <div><b>{{ state.checkin_audit.unique_actual_checkins }}</b><span>去重后实际签到</span></div>
            <div>
              <b>{{ state.checkin_audit.merged_duplicates.length }}</b><span>合并重复</span>
              <em v-for="d in state.checkin_audit.merged_duplicates" :key="d.checkin_no" class="cw-mini">{{ d.checkin_no }}（{{ d.name }}）</em>
            </div>
            <div>
              <b>{{ state.checkin_audit.late_checkins.length }}</b><span>晚到补签到</span>
              <em v-for="d in state.checkin_audit.late_checkins" :key="d.checkin_no" class="cw-mini warn-text" :data-testid="`checkin-${d.checkin_no}`">{{ d.checkin_no }} {{ d.name }}</em>
            </div>
            <div>
              <b>{{ state.checkin_audit.cross_hp_ignored.length }}</b><span>跨隐患点剔除</span>
              <em v-for="d in state.checkin_audit.cross_hp_ignored" :key="d.checkin_no" class="cw-mini warn-text">{{ d.checkin_no }}@{{ d.hazard_point }}（{{ d.name }}）</em>
            </div>
          </div>
        </section>

        <!-- 同名防护 -->
        <section v-if="state.name_guards.length" class="cw-guards" data-testid="name-guards">
          <h5>同名群体区分（按原活动与实际接收对象）</h5>
          <div v-for="g in state.name_guards" :key="g.name" class="cw-guard">
            <strong>{{ g.name }}</strong>
            <span>{{ g.rule }}</span>
          </div>
        </section>

        <!-- ============ 车次办理流程 ============ -->
        <h4 class="cw-section-title">二、车次补招办理（先确认本车一次，再打开已排好的下一车继续同一批）</h4>
        <ol class="cw-steps" data-testid="workflow-steps">
          <li :class="{ done: !!bus1?.latest_confirm }">
            <span class="cw-step-no">1</span>确认第一车（本车）：真实收到一名还是余席保留其他用途
          </li>
          <li :class="{ done: schoolBatchDone }">
            <span class="cw-step-no">2</span>打开第二车（后车）：学校三人同一批逐人办理，保留居民两席
          </li>
          <li :class="{ done: !!bus2?.latest_receipt_check }">
            <span class="cw-step-no">3</span>核验第二车实际接收人数及每人原编号
          </li>
        </ol>

        <div class="cw-buses">
          <!-- 第一车 -->
          <article class="cw-bus" :data-testid="`bus-${bus1?.bus_id ?? 'BUS-1'}`" v-if="bus1">
            <header class="cw-bus-head">
              <div>
                <h5>{{ bus1.name }} <span class="cw-alias">{{ bus1.alias }}</span></h5>
                <p>{{ bus1.shift }}　{{ bus1.driver }}　{{ bus1.vehicle_no }}</p>
              </div>
              <span class="cw-badge" :class="bus1.latest_confirm ? 'ok' : 'pending'">
                {{ bus1.latest_confirm ? '本车已确认' : '待确认' }}
              </span>
            </header>

            <div class="cw-seat-row">
              <span>本批核定席位 <b>{{ bus1.accounting.quota }}</b></span>
              <span>已通知占席 <b data-testid="bus1-notified-seats">{{ bus1.accounting.notified_seats }}</b></span>
              <span>余席 <b>{{ bus1.accounting.free_seats }}</b></span>
              <span>其他用途预留 <b>{{ bus1.accounting.hold_seats }}</b></span>
            </div>
            <p v-if="bus1.seat_quota_note" class="cw-mini">{{ bus1.seat_quota_note }}</p>

            <div class="cw-bus-notices" data-testid="bus1-notifications">
              <div v-for="n in bus1.notifications" :key="n.notification_no" class="cw-notice-row"
                   :data-testid="`notification-${n.notification_no}`">
                <div class="cw-notice-top">
                  <strong>{{ n.name }}</strong>
                  <span class="cw-mono">{{ n.original_wait_no }}</span>
                  <span class="cw-badge ok">{{ n.status }}</span>
                </div>
                <div class="cw-notice-meta">
                  <span class="cw-mono">{{ n.notification_no }}</span>
                  <span>{{ n.sent_at }} · {{ n.channel }}</span>
                </div>
                <div class="cw-notice-basis">依据：{{ n.basis['依据单据'] }} {{ n.scope_doc_no }} / {{ n.list_id }} / {{ n.entry_id }}；原补招人 {{ n.basis['原补招人'] }}</div>
              </div>
              <p v-if="!bus1.notifications.length" class="cw-mini">本车暂无正式通知。</p>
            </div>

            <div v-for="h in bus1.seat_holds" :key="h.hold_id" class="cw-hold" data-testid="bus1-seat-hold">
              <span class="cw-badge warn">席位预留 ×{{ h.seats }}</span>
              <strong>{{ h.purpose }}</strong>
              <span class="cw-mono">{{ h.hold_id }}</span>
              <span class="cw-mini">{{ h.note }}</span>
            </div>

            <div v-if="bus1.latest_confirm" class="cw-verdict" data-testid="bus1-verdict">
              <strong>确认结论：{{ findingLabel(bus1.latest_confirm.finding) }}</strong>
              <p>{{ bus1.latest_confirm.conclusion }}</p>
              <p class="cw-mini">核对人 {{ bus1.latest_confirm.operator }} · {{ bus1.latest_confirm.at }} · 记录号 {{ bus1.latest_confirm.verification_id }}</p>
            </div>

            <button class="btn primary cw-action" data-testid="confirm-bus-1" type="button"
                    :disabled="!!bus1.latest_confirm || busyAction === 'confirm'" @click="onConfirmBus1">
              {{ bus1.latest_confirm ? '本车已确认（重开可回查结论）' : busyAction === 'confirm' ? '确认中…' : '确认本车一次' }}
            </button>
          </article>

          <!-- 第二车 -->
          <article class="cw-bus cw-bus-next" :data-testid="`bus-${bus2?.bus_id ?? 'BUS-2'}`" v-if="bus2">
            <header class="cw-bus-head">
              <div>
                <h5>{{ bus2.name }} <span class="cw-alias">{{ bus2.alias }}</span></h5>
                <p>{{ bus2.shift }}　{{ bus2.driver }}　{{ bus2.vehicle_no }}</p>
              </div>
              <span class="cw-badge ok">已排好 · 容量 {{ bus2.seat_capacity }} 已确认</span>
            </header>

            <div class="cw-teacher" data-testid="bus2-teacher">
              <span class="cw-badge ok">带队老师 {{ bus2.escort_teacher }}</span>
              <span>{{ bus2.escort_role }}</span>
              <span>班级：{{ bus2.class_name }}（可整组接收，也可分车逐人回查）</span>
            </div>
            <p class="cw-mini">容量确认：{{ bus2.capacity_confirmed_by }} · {{ bus2.capacity_confirmed_at }}；{{ bus2.note }}</p>

            <!-- 本批学校三人选择 -->
            <div class="cw-pick" data-testid="school-pick">
              <label class="cw-pick-all">
                <input type="checkbox" :checked="allSelected" :disabled="!selectableEntries.length" @change="toggleAll" />
                全选同班三人（同一批补招）
              </label>
              <label v-for="entry in schoolEntries" :key="entry.entry_id" class="cw-pick-item"
                     :data-testid="`pick-${entry.entry_id}`" :class="{ done: !entry.actionable }">
                <input type="checkbox" v-model="selected[entry.entry_id]" :disabled="!entry.actionable" />
                <span class="cw-mono">{{ entry.original_wait_no }}</span>
                <strong>{{ entry.name }}</strong>
                <span class="cw-mini">{{ entry.person_code }}</span>
                <span v-if="!entry.actionable" class="cw-badge ok">{{ entry.notify_state }}{{ entry.notification_no ? ` · ${entry.notification_no}` : '' }}</span>
                <span v-else class="cw-badge pending">待通知</span>
              </label>
            </div>

            <button class="btn primary cw-action cw-big" data-testid="notify-bus-2" type="button"
                    :disabled="!selectedIds.length || busyAction === 'notify'" @click="onNotifyBus2">
              {{ busyAction === 'notify' ? '正在办理真实通知…' : `按所选原编号办理通知到${bus2.name}（${selectedIds.length} 人）` }}
            </button>

            <button class="btn cw-action" data-testid="verify-bus-2" type="button"
                    :disabled="busyAction === 'verify'" @click="onVerifyBus2">
              {{ busyAction === 'verify' ? '核验中…' : '核验后车实际接收与每人原编号' }}
            </button>

            <!-- 后车实收核验结果 -->
            <div v-if="bus2.latest_receipt_check" class="cw-receipt" data-testid="bus2-receipt">
              <h6>后车实收核验（{{ bus2.latest_receipt_check.checked_at }} · {{ bus2.latest_receipt_check.operator }}）</h6>
              <p class="cw-receipt-count">
                实际接收 <b data-testid="bus2-received-count">{{ bus2.latest_receipt_check.actual_received_count }}</b> 名
                / 容量 {{ bus2.latest_receipt_check.capacity }}
                <span class="cw-badge" :class="bus2.latest_receipt_check.within_capacity ? 'ok' : 'warn'">
                  {{ bus2.latest_receipt_check.within_capacity ? '未超员' : '超员' }}
                </span>
              </p>
              <table class="cw-table">
                <thead><tr><th>姓名</th><th>每人原编号</th><th>通知编号</th><th>组别/班级</th></tr></thead>
                <tbody>
                  <tr v-for="p in bus2.latest_receipt_check.persons" :key="p.notification_no"
                      :data-testid="`receipt-${p.person_code}`">
                    <td>{{ p.name }}</td>
                    <td class="cw-mono" data-testid="receipt-original-no">{{ p.original_wait_no }}</td>
                    <td class="cw-mono">{{ p.notification_no }}</td>
                    <td>{{ p.group_type }}<span v-if="p.class_name"> / {{ p.class_name }}</span></td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="cw-bus-notices" data-testid="bus2-notifications">
              <div v-for="n in bus2.notifications" :key="n.notification_no" class="cw-notice-row"
                   :data-testid="`notification-${n.notification_no}`">
                <div class="cw-notice-top">
                  <strong>{{ n.name }}</strong>
                  <span class="cw-mono">{{ n.original_wait_no }}</span>
                  <span class="cw-badge ok">{{ n.status }}</span>
                </div>
                <div class="cw-notice-meta">
                  <span class="cw-mono">{{ n.notification_no }}</span>
                  <span>{{ n.sent_at }} · {{ n.channel }} · 操作人 {{ n.operator }}</span>
                </div>
                <div class="cw-notice-basis">
                  当时用法：{{ n.usage_snapshot['当时用法'] }}
                </div>
                <div v-if="n.waitlist_transfer" class="cw-mini warn-text">
                  候补号转班：{{ n.waitlist_transfer.original_wait_no }} 由 {{ n.waitlist_transfer.from_bus_id }} 转至 {{ n.waitlist_transfer.to_bus_id }}
                </div>
              </div>
              <p v-if="!bus2.notifications.length" class="cw-mini">后车尚未办理通知；先确认本车，再在此继续学校同一批。</p>
            </div>
          </article>
        </div>
      </template>

      <!-- ============ 科普批次覆盖（共用受众关联） ============ -->
      <section class="cw-edu" data-testid="edu-batches">
        <h4 class="cw-section-title">
          {{ mode === 'education' ? '科普宣传受众换批次 · 覆盖筛选去重' : '三、科普宣传受众批次覆盖（与演练通知共用受众关联）' }}
        </h4>
        <template v-if="state.education_view">
          <div class="cw-edu-stats">
            <div class="cw-stat"><span>批次原始名单行</span><strong>{{ state.education_view.raw_rows }}</strong></div>
            <div class="cw-stat"><span>去重后受众</span><strong>{{ state.education_view.unique_persons }}</strong></div>
            <div class="cw-stat"><span>重复行剔除</span><strong class="cw-warn-num">{{ state.education_view.duplicate_rows_removed }}</strong></div>
          </div>
          <p class="cw-edu-note">{{ state.education_view.note }}</p>
          <div class="cw-batch-grid">
            <article v-for="b in state.education_view.batches" :key="b.batch_id" class="cw-batch" :data-testid="`edu-batch-${b.batch_id}`">
              <header>
                <h5>{{ b.batch_name }}</h5>
                <span class="cw-badge muted">{{ b.status }}</span>
              </header>
              <p class="cw-mini">{{ b.audience }} · {{ b.member_count }} 人</p>
              <ul class="cw-member-list">
                <li v-for="m in b.members" :key="`${b.batch_id}-${m.person_code}`">
                  <span class="cw-mono">{{ m.person_code }}</span>{{ m.name }}
                  <em v-if="state.education_view.batch_overlaps.some((o) => o.person_code === m.person_code)"
                      class="cw-badge warn">跨批次重复·已合并</em>
                </li>
              </ul>
            </article>
          </div>
          <div v-for="o in state.education_view.batch_overlaps" :key="o.person_code" class="cw-overlap"
               data-testid="edu-overlap">
            <strong>{{ o.name }}（{{ o.person_code }}）</strong>
            同时属于批次 {{ o.batches.join('、') }}：优化筛选只保留一条受众关联并保留批次轨迹，补招名单不再重复。
            该受众的演练通知（如周桂兰 NTF-DRILL-20261203-001）按演练活动独立留存，不与科普批次互抵。
          </div>
        </template>
      </section>

      <!-- ============ 事件 / 冲突处理时间线 ============ -->
      <section class="cw-events" data-testid="coverage-events">
        <h4 class="cw-section-title">四、通知当时用法与新签到冲突处理留痕（名单重新打开后保留）</h4>
        <ol class="cw-timeline">
          <li v-for="evt in state.events" :key="evt.event_id" :data-testid="`event-${evt.event_id}`" :data-type="evt.type">
            <span class="cw-event-at cw-mono">{{ evt.at }}</span>
            <span class="cw-event-type">{{ eventTypeLabel(evt.type) }}</span>
            <div class="cw-event-body">
              <strong>{{ evt.title }}</strong>
              <p>{{ evt.detail }}</p>
            </div>
          </li>
        </ol>
      </section>
    </template>

    <p v-else-if="loading" class="cw-loading">正在加载覆盖工作台…</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  confirmBus,
  loadCoverageState,
  notifyBus,
  verifyBus,
  type CoverageState,
} from '@/api/coverage'

const props = withDefaults(defineProps<{ mode?: 'drill' | 'education' }>(), { mode: 'drill' })

const state = ref<CoverageState | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const notice = ref('')
const busyAction = ref<'' | 'confirm' | 'notify' | 'verify'>('')
const selected = ref<Record<string, boolean>>({})

const schoolGroup = computed(
  () => state.value?.drill_view.groups.find((g) => g.list_id === 'LIST-DRILL-SCHOOL') ?? null,
)
const schoolEntries = computed(() => schoolGroup.value?.entries ?? [])
const selectableEntries = computed(() => schoolEntries.value.filter((e) => e.actionable))
const selectedIds = computed(() =>
  schoolEntries.value.filter((e) => e.actionable && selected.value[e.entry_id]).map((e) => e.entry_id),
)
const allSelected = computed(
  () => selectableEntries.value.length > 0 && selectableEntries.value.every((e) => selected.value[e.entry_id]),
)
const bus1 = computed(() => state.value?.buses.find((b) => b.bus_id === 'BUS-1') ?? null)
const bus2 = computed(() => state.value?.buses.find((b) => b.bus_id === 'BUS-2') ?? null)
const schoolBatchDone = computed(() => state.value?.school_batch?.status === '已完成')

const EVENT_LABELS: Record<string, string> = {
  notification_sent: '通知发出',
  notification_dedup_skip: '重复拦截',
  batch_completed: '批次完成',
  batch_opened: '批次打开',
  bus_confirmed: '本车确认',
  bus_confirm_replay: '确认回查',
  receipt_verified: '实收核验',
  waitlist_transferred: '候补转班',
  seat_hold: '席位预留',
  bus_arranged: '车次排定',
  scope_verified: '范围单核验',
  late_checkin: '晚到补签',
  checkin_registered: '签到登记',
  filter_optimized: '筛选优化',
  new_checkin_conflict: '签到冲突',
  late_checkin_conflict: '旧通知冲突',
  capacity_block: '席位拦截',
}

function eventTypeLabel(type: string): string {
  return EVENT_LABELS[type] ?? type
}

function findingLabel(finding?: string): string {
  switch (finding) {
    case 'seat_reserved_other_use':
      return '余席保留给其他用途（本车未真实接收学校人员）'
    case 'school_actually_received':
      return '本车真实收到学校补招人员'
    case 'open_seat':
      return '余席空闲未预留'
    default:
      return finding ?? '已确认'
  }
}

function syncSelection() {
  const next: Record<string, boolean> = {}
  for (const entry of schoolEntries.value) {
    next[entry.entry_id] = entry.actionable ? selected.value[entry.entry_id] !== false : false
  }
  selected.value = next
}

function toggleAll() {
  const value = !allSelected.value
  for (const entry of selectableEntries.value) {
    selected.value[entry.entry_id] = value
  }
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    state.value = await loadCoverageState()
    syncSelection()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '覆盖工作台读取失败'
  } finally {
    loading.value = false
  }
}

async function onConfirmBus1() {
  busyAction.value = 'confirm'
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await confirmBus('BUS-1')
    notice.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '本车确认失败'
  } finally {
    busyAction.value = ''
  }
}

async function onNotifyBus2() {
  const ids = selectedIds.value
  if (!ids.length) return
  busyAction.value = 'notify'
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await notifyBus('BUS-2', ids)
    notice.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '后车通知办理失败'
  } finally {
    busyAction.value = ''
  }
}

async function onVerifyBus2() {
  busyAction.value = 'verify'
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await verifyBus('BUS-2')
    notice.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '后车核验失败'
  } finally {
    busyAction.value = ''
  }
}

onMounted(reload)
// 避免未使用告警：props.mode 仅用于模板分支
void props
</script>

<style scoped>
.cw-panel {
  background: #fff;
  border: 1px solid var(--border, #cfdbd5);
  border-radius: 12px;
  padding: 18px 20px;
  margin: 18px 0 22px;
  box-shadow: 0 1px 3px rgb(23 60 50 / 6%);
}
.cw-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.cw-title { margin: 0; font-size: 20px; color: #173c32; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.cw-version { font-size: 11px; font-family: monospace; background: #e6ede7; color: #344e40; border-radius: 999px; padding: 2px 8px; font-weight: 500; }
.cw-sub { margin: 6px 0 0; color: #50665e; font-size: 13px; line-height: 1.7; max-width: 980px; }
.cw-reload { white-space: nowrap; }
.cw-error { background: #fef3f2; border: 1px solid #fecdca; color: #b42318; padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.cw-notice { background: #ecfdf3; border: 1px solid #abefc6; color: #067647; padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.cw-loading { color: #50665e; padding: 24px 0; text-align: center; }

.cw-scope { margin-top: 14px; border: 1px solid #b7d4c4; background: linear-gradient(180deg, #f3f8f4, #eef5f0); border-radius: 10px; padding: 12px 14px; }
.cw-scope-main { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 14px; color: #192e27; }
.cw-scope-main strong.cw-mono, .cw-scope-main strong { font-family: 'IBM Plex Mono', monospace; }
.cw-scope-meta { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 8px; font-size: 12px; color: #50665e; }

.cw-badge { display: inline-block; font-size: 12px; line-height: 1.5; border-radius: 999px; padding: 1px 10px; border: 1px solid transparent; white-space: nowrap; }
.cw-badge.ok { background: #dcfae6; color: #067647; border-color: #abefc6; }
.cw-badge.warn { background: #fef0c7; color: #b54708; border-color: #fde68a; }
.cw-badge.pending { background: #e8eefc; color: #1f4fb0; border-color: #c7d7f7; }
.cw-badge.muted { background: #eef1f0; color: #50665e; border-color: #d8e0db; }

.cw-rules { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 8px; margin: 14px 0; }
.cw-rule { border: 1px solid #e0e8e3; border-radius: 8px; padding: 8px 10px; background: #fbfdfc; }
.cw-rule strong { display: block; font-size: 13px; color: #173c32; margin-bottom: 2px; }
.cw-rule span { font-size: 12px; color: #50665e; line-height: 1.6; }

.cw-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-bottom: 16px; }
.cw-stat { background: #f6f9f7; border: 1px solid #dfe8e2; border-top: 3px solid #708c70; border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 2px; }
.cw-stat span { font-size: 12px; color: #50665e; }
.cw-stat strong { font-size: 24px; font-family: 'IBM Plex Mono', monospace; color: #173c32; }
.cw-warn-num { color: #b54708 !important; }

.cw-section-title { font-size: 16px; color: #173c32; margin: 22px 0 10px; padding-left: 10px; border-left: 4px solid #175849; }
.cw-group { border: 1px solid #dfe8e2; border-radius: 10px; margin-bottom: 12px; overflow: hidden; }
.cw-group-head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 12px 14px; background: #f4f8f5; }
.cw-group-head h5 { margin: 0 0 4px; font-size: 14px; color: #192e27; }
.cw-group-head p { margin: 0; font-size: 12px; color: #50665e; }
.cw-group-counts { display: flex; gap: 14px; font-size: 13px; color: #50665e; align-items: center; }
.cw-group-counts b { font-size: 18px; color: #175849; font-family: monospace; }
.cw-table-scroll { overflow-x: auto; }
.cw-table { width: 100%; border-collapse: collapse; background: #fff; }
.cw-table th, .cw-table td { border-bottom: 1px solid #e4ebe6; padding: 8px 10px; font-size: 12.5px; text-align: left; vertical-align: top; }
.cw-table th { background: #e6ede7; color: #344e40; white-space: nowrap; }
.cw-mono { font-family: 'IBM Plex Mono', ui-monospace, monospace; font-size: 12px; color: #344e40; white-space: nowrap; }
.cw-mini { font-size: 11.5px; color: #50665e; margin-top: 3px; line-height: 1.5; }
.warn-text { color: #b54708; }

.cw-covered { margin: 12px 0; }
.cw-covered h5, .cw-audit h5, .cw-guards h5 { margin: 0 0 8px; font-size: 14px; color: #192e27; }
.cw-chip-row { display: flex; flex-wrap: wrap; gap: 8px; }
.cw-chip { display: flex; flex-direction: column; gap: 3px; border: 1px solid #e6d9b8; background: #fffdf5; border-radius: 8px; padding: 8px 10px; min-width: 200px; flex: 1 1 220px; }
.cw-chip strong { font-size: 13px; }
.cw-chip-decision { font-size: 11.5px; color: #50665e; line-height: 1.5; }

.cw-audit-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.cw-audit-grid > div { background: #f6f9f7; border: 1px solid #dfe8e2; border-radius: 8px; padding: 10px; display: flex; flex-direction: column; gap: 2px; }
.cw-audit-grid b { font-size: 22px; font-family: monospace; color: #175849; }
.cw-audit-grid span { font-size: 12px; color: #50665e; }
.cw-audit-grid em { font-style: normal; }

.cw-guards { margin-top: 12px; display: flex; flex-direction: column; gap: 6px; }
.cw-guard { border-left: 3px solid #ab6e29; background: #fdf8f0; padding: 8px 12px; border-radius: 0 8px 8px 0; font-size: 12.5px; color: #4a3a22; display: flex; gap: 10px; flex-wrap: wrap; }
.cw-guard strong { white-space: nowrap; }

.cw-steps { list-style: none; margin: 0 0 14px; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px; }
.cw-steps li { display: flex; gap: 10px; align-items: flex-start; background: #f6f9f7; border: 1px solid #dfe8e2; border-radius: 10px; padding: 10px 12px; font-size: 13px; color: #50665e; line-height: 1.5; }
.cw-steps li.done { background: #eef7f0; border-color: #b7dcc4; color: #173c32; }
.cw-step-no { flex: none; width: 24px; height: 24px; border-radius: 50%; background: #94a3b8; color: #fff; display: grid; place-items: center; font-weight: 700; font-size: 13px; }
.cw-steps li.done .cw-step-no { background: #175849; }

.cw-buses { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 14px; align-items: start; }
.cw-bus { border: 1px solid #cfdbd5; border-radius: 12px; padding: 14px; background: #fff; }
.cw-bus-next { border-color: #708c70; box-shadow: 0 0 0 1px #708c70 inset; }
.cw-bus-head { display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; margin-bottom: 10px; }
.cw-bus-head h5 { margin: 0; font-size: 16px; color: #173c32; }
.cw-alias { font-size: 12px; color: #50665e; font-weight: 400; }
.cw-bus-head p { margin: 4px 0 0; font-size: 12px; color: #50665e; }
.cw-seat-row { display: flex; flex-wrap: wrap; gap: 8px; background: #f4f8f5; border-radius: 8px; padding: 8px 10px; font-size: 12.5px; color: #344e40; }
.cw-seat-row b { font-family: monospace; font-size: 15px; color: #175849; }
.cw-teacher { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 10px 0 4px; font-size: 12.5px; color: #344e40; }
.cw-bus-notices { margin: 10px 0; display: flex; flex-direction: column; gap: 8px; }
.cw-notice-row { border: 1px solid #e0e8e3; border-radius: 8px; padding: 8px 10px; background: #fbfdfc; }
.cw-notice-top { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.cw-notice-top strong { font-size: 13.5px; }
.cw-notice-meta { display: flex; gap: 10px; flex-wrap: wrap; font-size: 11.5px; color: #50665e; margin-top: 3px; }
.cw-notice-basis { font-size: 11.5px; color: #344e40; margin-top: 3px; line-height: 1.6; }
.cw-hold { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; border: 1px dashed #e0b878; background: #fffdf5; border-radius: 8px; padding: 8px 10px; margin: 8px 0; font-size: 12.5px; }
.cw-verdict { border: 1px solid #abefc6; background: #ecfdf3; border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.cw-verdict strong { color: #067647; font-size: 13.5px; }
.cw-verdict p { margin: 5px 0 0; font-size: 12.5px; line-height: 1.7; color: #192e27; }
.cw-action { width: 100%; margin-top: 8px; min-height: 42px; }
.cw-big { font-size: 14px; }
.cw-pick { border: 1px solid #dfe8e2; border-radius: 8px; padding: 8px 10px; margin: 10px 0 4px; display: flex; flex-direction: column; gap: 6px; }
.cw-pick-all { font-size: 13px; font-weight: 600; color: #173c32; display: flex; gap: 8px; align-items: center; }
.cw-pick-item { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12.5px; padding: 4px 2px; border-top: 1px dashed #e4ebe6; }
.cw-pick-item.done { opacity: 0.75; }
.cw-pick-item input { width: 16px; height: 16px; }
.cw-receipt { margin: 12px 0; border: 1px solid #b7dcc4; border-radius: 10px; padding: 10px 12px; background: #f3faf5; }
.cw-receipt h6 { margin: 0 0 6px; font-size: 13px; color: #173c32; }
.cw-receipt-count { margin: 0 0 8px; font-size: 13.5px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.cw-receipt-count b { font-size: 20px; font-family: monospace; color: #067647; }

.cw-edu-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.cw-edu-note { font-size: 12.5px; color: #50665e; line-height: 1.7; margin: 10px 0; }
.cw-batch-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
.cw-batch { border: 1px solid #dfe8e2; border-radius: 10px; padding: 12px; background: #fbfdfc; }
.cw-batch header { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
.cw-batch h5 { margin: 0; font-size: 14px; color: #173c32; }
.cw-member-list { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.cw-member-list li { font-size: 12.5px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.cw-overlap { margin-top: 10px; border-left: 3px solid #ab6e29; background: #fdf8f0; padding: 8px 12px; border-radius: 0 8px 8px 0; font-size: 12.5px; line-height: 1.7; color: #4a3a22; }

.cw-timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0; border: 1px solid #dfe8e2; border-radius: 10px; overflow: hidden; }
.cw-timeline li { display: grid; grid-template-columns: 130px 96px 1fr; gap: 10px; padding: 10px 14px; border-bottom: 1px solid #eef2f0; background: #fff; align-items: start; }
.cw-timeline li:last-child { border-bottom: 0; }
.cw-timeline li:nth-child(odd) { background: #fafcfb; }
.cw-event-at { font-size: 11.5px; color: #50665e; padding-top: 2px; }
.cw-event-type { font-size: 11px; text-align: center; border-radius: 999px; background: #e6ede7; color: #344e40; padding: 2px 6px; height: fit-content; white-space: nowrap; }
.cw-timeline li[data-type='notification_sent'] .cw-event-type { background: #dcfae6; color: #067647; }
.cw-timeline li[data-type='late_checkin'] .cw-event-type,
.cw-timeline li[data-type='new_checkin_conflict'] .cw-event-type,
.cw-timeline li[data-type='late_checkin_conflict'] .cw-event-type,
.cw-timeline li[data-type='notification_dedup_skip'] .cw-event-type { background: #fef0c7; color: #b54708; }
.cw-event-body strong { font-size: 13px; color: #192e27; }
.cw-event-body p { margin: 3px 0 0; font-size: 12px; color: #50665e; line-height: 1.7; }

@media (max-width: 720px) {
  .cw-panel { padding: 14px; }
  .cw-buses { grid-template-columns: 1fr; }
  .cw-timeline li { grid-template-columns: 1fr; gap: 4px; }
}
</style>
