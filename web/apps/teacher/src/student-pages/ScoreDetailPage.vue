<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { MyScore, MyScoreQuestion } from "@ejqw/api-client";
import { showToast } from "vant";
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const examId = Number(route.params.id);
const detail = ref<MyScore | null>(null);
const loading = ref(false);
const error = ref("");

const typeLabels: Record<string, string> = {
  SINGLE: "单选",
  MULTI: "多选",
  JUDGE: "判断",
  FILL: "填空",
  SHORT: "简答",
  CALC: "计算",
};

onMounted(() => {
  void fetchScore();
});

async function fetchScore(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    detail.value = await api.exams.myScore(examId);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "成绩单加载失败";
    showToast(error.value);
  } finally {
    loading.value = false;
  }
}

function typeText(question: MyScoreQuestion): string {
  return typeLabels[question.type] ?? question.type;
}

function rate(question: MyScoreQuestion): number {
  return question.max_score ? Math.round((question.score / question.max_score) * 100) : 0;
}
</script>

<template>
  <div class="shell">
    <van-nav-bar title="成绩单" left-arrow @click-left="router.back()" />
    <div v-if="loading && !detail" class="loading"><van-loading /></div>
    <van-empty v-else-if="error" image="error" :description="error">
      <van-button type="primary" size="small" round @click="fetchScore">重新加载</van-button>
    </van-empty>
    <template v-else-if="detail">
      <div class="summary">
        <div class="exam-name">{{ detail.name }}</div>
        <div class="total">
          <span class="score">{{ detail.total_score }}</span>
          <span class="full">/ {{ detail.full_score }} 分</span>
        </div>
      </div>

      <div class="question-list">
        <van-cell-group
          v-for="question in detail.questions"
          :key="question.question_id"
          inset
          class="question-card"
        >
          <van-cell :title="`第 ${question.sort_no} 题 · ${typeText(question)}`">
            <template #value>
              <span class="q-score">{{ question.score }} / {{ question.max_score }}</span>
            </template>
          </van-cell>
          <van-progress
            :percentage="rate(question)"
            :stroke-width="4"
            :show-pivot="false"
            class="q-progress"
          />
          <div class="q-block">
            <div class="q-label">题干</div>
            <div class="q-text">{{ question.stem || "-" }}</div>
          </div>
          <div class="q-block">
            <div class="q-label">我的作答</div>
            <div class="q-text">{{ question.answer || "未作答" }}</div>
          </div>
          <div class="q-block">
            <div class="q-label">正确答案</div>
            <div class="q-text answer">{{ question.correct_answer || "-" }}</div>
          </div>
          <div v-if="question.analysis" class="q-block">
            <div class="q-label">解析</div>
            <div class="q-text">{{ question.analysis }}</div>
          </div>
        </van-cell-group>
        <van-empty v-if="!detail.questions.length" description="暂无题目明细" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  padding-bottom: 32px;
  background: #f7f8fa;
}
.loading {
  display: flex;
  justify-content: center;
  padding: 48px;
}
.summary {
  padding: 24px 16px;
  margin: 12px 16px 4px;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(135deg, #ff6b6b, #ee0a24);
}
.exam-name {
  font-size: 16px;
  font-weight: 600;
  opacity: 0.92;
}
.total {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 12px;
}
.score {
  font-size: 40px;
  font-weight: 700;
}
.full {
  font-size: 14px;
  opacity: 0.9;
}
.question-list {
  padding-bottom: 16px;
}
.question-card {
  margin-top: 12px;
}
.q-score {
  font-weight: 600;
  color: #ee0a24;
}
.q-progress {
  margin: 0 16px 12px;
}
.q-block {
  padding: 4px 16px 10px;
}
.q-label {
  margin-bottom: 4px;
  color: #969799;
  font-size: 12px;
}
.q-text {
  color: #323233;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
}
.q-text.answer {
  color: #07c160;
  font-weight: 600;
}
</style>
