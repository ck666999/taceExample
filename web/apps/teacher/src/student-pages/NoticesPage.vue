<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Notice } from "@ejqw/api-client";
import { showToast } from "vant";
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();
const items = ref<Notice[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const detail = ref<Notice | null>(null);
const detailVisible = ref(false);

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.notices.list({ page: page.value, page_size: pageSize.value });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    showToast(error instanceof Error ? error.message : "通知加载失败");
  } finally {
    loading.value = false;
  }
}

async function openDetail(notice: Notice): Promise<void> {
  detail.value = notice;
  detailVisible.value = true;
  if (!notice.is_read) {
    try {
      await api.notices.markRead(notice.id);
      notice.is_read = true;
    } catch {
      // 已读失败不阻断阅读
    }
  }
}

function scopeText(notice: Notice): string {
  if (notice.scope === "GRADE") return `年级 ${notice.grade_code ?? ""}`;
  if (notice.scope === "CLASS") return `班级 ${notice.class_code ?? ""}`;
  return "全校";
}

function formatTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "";
}

function loadMore(): void {
  if (items.value.length >= total.value) return;
  page.value += 1;
  loading.value = true;
  api.notices
    .list({ page: page.value, page_size: pageSize.value })
    .then((data) => {
      items.value = [...items.value, ...data.list];
      total.value = data.total;
    })
    .catch((error: unknown) => {
      showToast(error instanceof Error ? error.message : "加载失败");
    })
    .finally(() => {
      loading.value = false;
    });
}
</script>

<template>
  <div class="page">
    <van-nav-bar title="通知公告" left-text="首页" @click-left="router.push('/s/home')" />
    <div v-if="!loading && !items.length" class="empty">暂无通知</div>
    <van-cell-group inset class="list">
      <van-cell
        v-for="notice in items"
        :key="notice.id"
        :title="notice.title"
        :label="`${scopeText(notice)} · ${formatTime(notice.published_at)}`"
        is-link
        @click="openDetail(notice)"
      >
        <template #value>
          <span v-if="!notice.is_read" class="dot" />
          <span v-else class="read">已读</span>
        </template>
      </van-cell>
    </van-cell-group>
    <div v-if="items.length < total" class="more" @click="loadMore">
      {{ loading ? "加载中..." : "加载更多" }}
    </div>

    <van-popup v-model:show="detailVisible" position="bottom" round :style="{ maxHeight: '80%' }">
      <div v-if="detail" class="detail">
        <div class="detail-title">{{ detail.title }}</div>
        <div class="detail-meta">
          {{ scopeText(detail) }} · {{ formatTime(detail.published_at) }}
          <span v-if="detail.publisher_name"> · {{ detail.publisher_name }}</span>
        </div>
        <div class="detail-content">{{ detail.content }}</div>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.page {
  min-height: 100vh;
  padding-bottom: 24px;
  background: #f7f8fa;
}
.list {
  margin-top: 12px;
}
.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #ee0a24;
}
.read {
  color: #c8c9cc;
  font-size: 12px;
}
.empty {
  padding: 48px 0;
  color: #969799;
  font-size: 13px;
  text-align: center;
}
.more {
  padding: 16px;
  color: #969799;
  font-size: 13px;
  text-align: center;
}
.detail {
  padding: 20px 16px 28px;
}
.detail-title {
  font-size: 18px;
  font-weight: 700;
  color: #323233;
}
.detail-meta {
  margin-top: 8px;
  color: #969799;
  font-size: 12px;
}
.detail-content {
  margin-top: 16px;
  color: #323233;
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-wrap;
}
</style>
