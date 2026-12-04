<template>
  <section class="page inspection-page">
    <header class="page-head">
      <div>
        <h2>采购溯源查验单</h2>
        <p class="page-desc">
          按采购订单和批次限定明细查阅。匿名扫码只看对外产地与品种；授权采购员核对样本、
          抽样覆盖与换码关系；验货员在完整查阅权限有效时看完整报告。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="load">
      <label class="filter-item">
        <span>查验单号</span>
        <input v-model="inspectionNo" data-testid="inspection-no" placeholder="例如 INSP-001" />
      </label>
      <label class="filter-item">
        <span>查阅身份</span>
        <select v-model="role" data-testid="inspection-role">
          <option value="anonymous">匿名扫码</option>
          <option value="buyer">授权采购员</option>
          <option value="inspector">验货员</option>
          <option value="warehouse">仓储核证</option>
        </select>
      </label>
      <label v-if="role === 'buyer' || role === 'inspector'" class="filter-item">
        <span>操作人</span>
        <input v-model="actor" data-testid="inspection-actor" placeholder="采购员-甲 / 验货员-何静" />
      </label>
      <button class="btn primary" data-testid="inspection-query" type="submit">按身份查阅</button>
    </form>

    <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>

    <div v-if="view" class="inspection-grid">
      <article class="stat-card">
        <span class="stat-label">查阅视野</span>
        <strong class="stat-value">{{ scopeLabel }}</strong>
      </article>
      <article
        v-for="(value, key) in view.data"
        :key="String(key)"
        class="stat-card"
      >
        <span class="stat-label">{{ key }}</span>
        <strong class="stat-value small">{{ render(value) }}</strong>
      </article>
    </div>

    <section class="pickup-block">
      <h3>今午提货核验</h3>
      <p class="page-desc">系统告知本次仍可凭原查验办理，还是已进入重新签验。</p>
      <div class="page-actions">
        <button class="btn" data-testid="pickup-check" type="button" @click="checkPickupDecision">
          核验提货可否沿用原查验
        </button>
      </div>
      <div v-if="pickup" class="pickup-result" :data-decision="pickup.decision">
        <strong>{{ pickup.decision }}</strong>
        <p>{{ pickup.reason }}</p>
        <ul>
          <li v-for="reason in pickup.reasons" :key="reason">{{ reason }}</li>
        </ul>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import { checkPickup, viewInspection } from '@/api/backend-service'

const inspectionNo = ref('INSP-001')
const role = ref('anonymous')
const actor = ref('')
const errorMessage = ref('')
const view = ref<{ scope: string; data: Record<string, unknown> } | null>(null)
const pickup = ref<{
  decision: string
  reason: string
  reasons: string[]
} | null>(null)

const scopeLabel = computed(() => {
  const labels: Record<string, string> = {
    anonymous: '匿名（仅公开信息）',
    buyer: '授权采购员（无完整报告）',
    inspector: '验货员（完整查阅）',
    warehouse: '仓储核证',
  }
  return labels[view.value?.scope ?? ''] ?? view.value?.scope ?? ''
})

function render(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  if (typeof value === 'boolean') return value ? '是' : '否'
  return String(value)
}

async function load() {
  errorMessage.value = ''
  pickup.value = null
  try {
    view.value = await viewInspection(inspectionNo.value.trim(), {
      role: role.value,
      actor: role.value === 'buyer' || role.value === 'inspector' ? actor.value.trim() : undefined,
    })
  } catch (error) {
    view.value = null
    errorMessage.value = error instanceof Error ? error.message : '查阅失败'
  }
}

async function checkPickupDecision() {
  errorMessage.value = ''
  try {
    pickup.value = await checkPickup(inspectionNo.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提货核验失败'
  }
}

void load()
</script>
